"""Price watcher (no LLM, every 30 min): positions vs stops/targets, watchlist vs entry zones,
portfolio vs loss limits. Unattended, it may only RECOMMEND; it never changes positions."""
from __future__ import annotations

import subprocess
from datetime import datetime

from .config import DATA, PORTFOLIO_FILE, REPORTS, load_config, now_pt, read_json, write_json
from .data import download, frame
from .indicators import atr
from .risk import action, open_risk

ALERTS = REPORTS / "watch" / "alerts.log"


def notify(title: str, msg: str, sound: str = "Glass") -> None:
    ALERTS.parent.mkdir(parents=True, exist_ok=True)
    with ALERTS.open("a") as fh:
        fh.write(f"{now_pt():%Y-%m-%d %H:%M} PT | {title} | {msg}\n")
    try:
        safe = msg.replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{safe}" with title "{title}" sound name "{sound}"'],
                       check=False, timeout=10, capture_output=True)
    except Exception:
        pass


def quotes(tickers: list[str]) -> dict:
    """Latest price incl. pre-market / after-hours, vs the last regular-session close."""
    from zoneinfo import ZoneInfo
    if not tickers:
        return {}
    et = ZoneInfo("America/New_York")
    px = download(tickers, period="5d", interval="5m", max_age_min=5, prepost=True)
    out = {}
    for t in tickers:
        d = frame(px, t)
        if d is None or d.empty:
            continue
        idx = d.index.tz_convert(et) if d.index.tz is not None else d.index.tz_localize("UTC").tz_convert(et)
        mins = idx.hour * 60 + idx.minute
        regular = d[(mins >= 570) & (mins < 960)]
        close = float(regular["Close"].iloc[-1]) if len(regular) else float(d["Close"].iloc[-1])
        last, ts = float(d["Close"].iloc[-1]), idx[-1]
        m = ts.hour * 60 + ts.minute
        session = "pre-market" if m < 570 else "regular" if m < 960 else "after-hours"
        prev = regular[regular.index.tz_convert(et).date < regular.index.tz_convert(et)[-1].date()] if len(regular) else regular
        prev_close = float(prev["Close"].iloc[-1]) if len(prev) else None
        out[t] = dict(last=round(last, 2), close=round(close, 2), session=session,
                      ext_change_pct=round((last / close - 1) * 100, 2) if session != "regular" else None,
                      day_change_pct=round((close / prev_close - 1) * 100, 2) if prev_close else None,
                      at=ts.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%a %-I:%M %p PT"))
    return out


def run() -> dict:
    cfg = load_config()
    pf = read_json(PORTFOLIO_FILE, {"positions": [], "watchlist": [], "start_equity": cfg["capital_usd"]})
    pos, watch = pf.get("positions", []), pf.get("watchlist", [])
    tickers = sorted({p["ticker"] for p in pos + watch})
    gate = (read_json(DATA / "candidates_latest.json", {}) or {}).get("gate", {}).get("state", "UNKNOWN")
    out = dict(checked_at=now_pt().isoformat(timespec="minutes"), positions=[], watchlist=[])
    if tickers:
        intraday = download(tickers, period="5d", interval="15m", max_age_min=10)
        daily = download(tickers, period="3mo", max_age_min=240)
    cap = pf.get("start_equity", cfg["capital_usd"])
    pl = 0.0
    for p in pos:
        d = frame(intraday, p["ticker"]) if tickers else None
        if d is None or d.empty:
            continue
        last = float(d["Close"].iloc[-1])
        dd = frame(daily, p["ticker"])
        a = atr(dd) if dd is not None and len(dd) > 20 else None
        hi10 = float(dd["High"].tail(10).max()) if dd is not None else None
        act = action(p, last, gate_state=gate, atr=a, high_10d=hi10)
        p_pl = (last - p["entry"]) * p["shares"]
        pl += p_pl
        out["positions"].append(dict(ticker=p["ticker"], last=round(last, 2), pl=round(p_pl, 2),
                                     pl_pct=round((last / p["entry"] - 1) * 100, 1), **act))
        if act["action"] == "EXIT":
            notify(f"EXIT {p['ticker']}", f"{p['ticker']} {last:.2f}: {act['why']}", "Sosumi")
        elif act["action"] == "TRIM":
            notify(f"TAKE PROFIT {p['ticker']}", act["why"])
        elif last <= p["stop"] * 1.015:
            notify(f"Near stop {p['ticker']}", f"{p['ticker']} {last:.2f} within 1.5% of stop {p['stop']}")
    for w in watch:
        d = frame(intraday, w["ticker"]) if tickers else None
        if d is None or d.empty:
            continue
        last = float(d["Close"].iloc[-1])
        lo, hi = w.get("entry_zone", [w.get("entry"), w.get("entry")])
        state = "in zone" if lo <= last <= hi else "below stop" if w.get("stop") and last < w["stop"] else \
            "above zone" if last > hi else "below zone"
        out["watchlist"].append(dict(ticker=w["ticker"], status=w.get("status", "BUY"), last=round(last, 2), state=state,
                                     trigger=w.get("trigger")))
        if w.get("status", "BUY") == "BUY" and state == "in zone":
            notify(f"Entry zone {w['ticker']}", f"{w['ticker']} {last:.2f} in buy zone {lo}-{hi}; stop {w.get('stop')}")
        elif state == "below stop":
            notify(f"Setup failed {w['ticker']}", f"{w['ticker']} {last:.2f} below planned stop {w.get('stop')}: do NOT buy")
    R = cfg["risk"]
    loss_pct = -pl / cap * 100 if cap else 0
    out.update(open_pl=round(pl, 2), open_pl_pct=round(-loss_pct, 2), open_risk_usd=open_risk(pos),
               open_risk_pct=round(open_risk(pos) / cap * 100, 2) if cap else 0)
    if loss_pct >= R["hard_portfolio_drawdown_pct"]:
        notify("CIRCUIT BREAKER", f"Open loss {loss_pct:.1f}% ≥ {R['hard_portfolio_drawdown_pct']}%: no new trades, review all.", "Sosumi")
    elif loss_pct >= R["max_total_open_risk_pct"]:
        notify("Loss limit warning", f"Open loss {loss_pct:.1f}% ≥ {R['max_total_open_risk_pct']}%: no new entries.")
    b = read_json(DATA / "brief_latest.json", {}) or {}
    names = {p["ticker"] for p in b.get("picks", [])} | {w["ticker"] for w in b.get("watch", [])} | set(tickers)
    for src in ("theme_ai_brief.json",):
        names |= {p["ticker"] for p in (read_json(DATA / src, {}) or {}).get("picks", [])}
    try:
        out["quotes"] = quotes(sorted(n for n in names if "." not in n))
    except Exception as e:
        out["quotes_error"] = str(e)[:200]
    write_json(DATA / "watch_latest.json", out)
    return out
