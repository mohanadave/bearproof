"""Plain-English verdicts and strategies, for beginners and pros alike.

verdict(d)  -> one word + one line:  BUY / WAIT / IGNORE   (not owned)
                                      HOLD / TRIM / SELL    (owned)
strategy(d) -> 3 points: how to buy with minimal loss, how long to hold, when to take profit or exit.
portfolio() -> analysis of the user's real holdings.
Everything is computed from the dossier numbers; nothing is invented.
"""
from __future__ import annotations

import math

from .config import DATA, PORTFOLIO_FILE, load_config, read_json
from .risk import action as pos_action
from .risk import open_risk


def _mark(d, label):
    return next((m for m in d.get("marks", []) if m["label"] == label), {})


def mechanical(d: dict, gate: dict) -> dict:
    v, p = d["verdict"], d["plan"]
    earnings_soon = _mark(d, "Next earnings").get("status") == "bad"
    trend_bad = _mark(d, "Long-term trend").get("status") == "bad"
    if gate.get("max_new_buys", 1) == 0:
        return dict(call="AVOID", reasons=[f"Market gate is {gate.get('state')}: no new buys"])
    if earnings_soon:
        return dict(call="WATCH", reasons=["Earnings within a week: wait for the report"])
    if v["score"] >= 70 and not trend_bad and p["shares"] > 0 and p["reward_risk"] >= 2:
        return dict(call="BUY CANDIDATE", reasons=["Strong scorecard", "Trend intact", "Fits the risk rules"])
    if v["score"] >= 55:
        return dict(call="WATCH", reasons=["Decent, not convincing"] + (["Long-term trend broken"] if trend_bad else []))
    return dict(call="AVOID", reasons=[f"Weak scorecard ({v['bad']} bad markers)"])


def hold_period(d: dict) -> tuple[str, str]:
    """From the 3/6/9/12/24-month leans: (short label, sentence)."""
    lt = d.get("longterm") or {}
    hs = lt.get("horizons") or []
    lean = {h["months"]: h["lean"] for h in hs}
    if not lean:
        return "3–6 wks", "Swing trade: aim for target 1 in about 3–6 weeks."
    pos = [m for m in (3, 6, 9, 12, 24) if lean.get(m) == "Positive"]
    if lean.get(12) == "Positive" and lean.get(24) == "Positive":
        start = "now" if lean.get(3) == "Positive" else "after it stabilises"
        return "12–24 mo", f"Long-term hold: 12–24 months (best case builds {start}); review after every earnings report."
    if lean.get(12) == "Positive":
        return "9–12 mo", "Medium-term hold: about 9–12 months, then reassess."
    if lean.get(6) == "Positive":
        return "3–6 mo", "Hold about 3–6 months; the longer-term picture is less clear."
    if lean.get(3) == "Positive":
        return "6–10 wks", "Short trade only: take profits within ~2 months; not a long-term hold."
    return "–", "No holding period looks favourable right now."


def verdict(d: dict, gate: dict, owned: dict | None = None, brief_action: str | None = None) -> dict:
    cur = d.get("currency", "$")
    last = d["tech"]["price"]
    hold_short, _ = hold_period(d)
    if owned:
        a = pos_action(owned, last, gate_state=gate.get("state", "NEUTRAL"))
        if a["action"] == "EXIT":
            return dict(word="SELL", tone="bad", line=f"Sell: {a['why']}.", hold=None)
        if a["action"] == "TRIM":
            return dict(word="TRIM", tone="good", line=f"Take some profit: {a['why']}.", hold=hold_short)
        lt12 = ((d.get("longterm") or {}).get("horizons") or [{}] * 4)[3].get("lean")
        if d["verdict"]["score"] < 45 and lt12 == "Negative":
            return dict(word="SELL", tone="bad", line="Weak on every horizon: consider selling on the next bounce.", hold=None)
        return dict(word="HOLD", tone="good" if d["verdict"]["score"] >= 58 else "warn",
                    line=f"Keep holding ({hold_short}); stop stays at {cur}{owned['stop']}.", hold=hold_short)
    m = d.get("reco") or mechanical(d, gate)
    call = "BUY" if brief_action == "BUY" else "WAIT" if brief_action in ("WATCH", "Watch") else \
        {"BUY CANDIDATE": "BUY", "WATCH": "WAIT"}.get(m["call"], "IGNORE")
    lean = {h["months"]: h["lean"] for h in ((d.get("longterm") or {}).get("horizons") or [])}
    if call == "IGNORE" and lean.get(12) == "Positive" and lean.get(24) == "Positive" and d["verdict"]["score"] >= 45:
        return dict(word="WAIT", tone="warn", hold="12–24 mo",
                    line="Avoid short term (trend broken), but the 1–2 year case is strong. Wait for it to stabilise, then buy in parts.")
    if call == "BUY":
        line = f"Buy between {cur}{d['plan']['entry_zone'][0]:,.2f} and {cur}{d['plan']['entry_zone'][1]:,.2f}; hold {hold_short}."
        tone = "good"
    elif call == "WAIT":
        line = "Good company, wrong moment. Wait for the trigger below."
        tone = "warn"
    else:
        line = "; ".join(m.get("reasons", [])) or "Not worth the risk right now."
        line = line[0].upper() + line[1:] + "."
        tone = "bad"
    return dict(word=call, tone=tone, line=line, hold=hold_short if call != "IGNORE" else None)


def strategy(d: dict, word: str, owned: dict | None = None) -> list[dict]:
    """Three plain steps. Minimal-loss mindset: staged entry, hard stop, take profit in parts."""
    cur = d.get("currency", "$")
    p, t, lt = d["plan"], d["tech"], d.get("longterm") or {}
    ltp = lt.get("plan") or {}
    lo, hi = p["entry_zone"]
    sup = (d.get("chart") or {}).get("support") or []
    dip = next((s for s in sup if s < lo and s > p["stop_loss"]), round(t.get("sma50") or lo * 0.97, 2))
    if dip >= lo or dip <= p["stop_loss"]:
        dip = round((lo + p["stop_loss"]) / 2, 2)
    _, hold_txt = hold_period(d)
    res = (d.get("chart") or {}).get("resistance") or []
    if owned:
        steps = [
            dict(title="Protect", text=f"Keep a stop-limit at {cur}{owned['stop']} (limit {cur}{owned['stop'] * 0.99:,.2f}). "
                                       "Only ever raise it, never lower it."),
            dict(title="How long", text=hold_txt),
            dict(title="Take profit", text=f"Sell half near {cur}{owned.get('target1') or p['target1']:,.2f}, move the stop to your entry, "
                                           "and let the rest run with a trailing stop."),
        ]
        return steps
    if word == "BUY":
        risk_usd = p["dollar_risk"]
        return [
            dict(title="Buy in two parts", text=f"Half now between {cur}{lo:,.2f}–{cur}{hi:,.2f}, half on a dip near {cur}{dip:,.2f}. "
                                                f"Total {p['shares']} shares. Use limit orders; never chase above {cur}{hi:,.2f}."),
            dict(title="Cap the loss", text=f"Place a stop-limit at {cur}{p['stop_loss']:,.2f} ({p['stop_pct']}%) right after buying. "
                                            f"Worst case ≈ {cur}{risk_usd:,.0f}, about {risk_usd / max(load_config()['capital_usd'], 1) * 100:.1f}% of your capital."),
            dict(title="Hold & exit", text=f"{hold_txt} Sell half at {cur}{p['target1']:,.2f} (+{p['target1_pct']}%), "
                                           f"move the stop to break-even, trail the rest toward {cur}{p['target2']:,.2f}."),
        ]
    if word == "WAIT":
        trig = f"a close back above the 200-day ({cur}{t['sma200']:,.2f})" if t["price"] < t["sma200"] else \
            f"a pullback toward {cur}{dip:,.2f} that holds" if t["rsi14"] > 65 else \
            f"a close above {cur}{res[0]:,.2f} (resistance)" if res else f"a close above {cur}{hi * 1.02:,.2f}"
        return [
            dict(title="Buy only if", text=f"You see {trig}."),
            dict(title="Then", text=f"Start with half size; stop-limit {cur}{p['stop_loss']:,.2f}. Long-term buyers can use the weekly stop "
                                    f"{cur}{ltp.get('stop', p['stop_loss']):,.2f} with a smaller position."),
            dict(title="Horizon", text=hold_txt),
        ]
    why_not = [m["label"].lower() for m in d.get("marks", []) if m["status"] == "bad"][:3]
    return [
        dict(title="Why not now", text=("Red flags: " + ", ".join(why_not) + ".") if why_not else "The evidence is too weak or mixed."),
        dict(title="What would change it", text=f"A close back above the 200-day ({cur}{t['sma200']:,.2f}) with improving earnings "
                                                "estimates, or a fresh strong scorecard."),
        dict(title="Long-term view", text=hold_txt if hold_txt != "No holding period looks favourable right now." else
             "Nothing favourable on any horizon right now. Revisit after the next earnings report."),
    ]


def enrich(d: dict, gate: dict, brief_action: str | None = None) -> dict:
    pf = read_json(PORTFOLIO_FILE, {}) or {}
    owned = next((p for p in pf.get("positions", []) if p["ticker"] == d["ticker"]), None)
    d["reco"] = d.get("reco") or mechanical(d, gate)
    v = verdict(d, gate, owned, brief_action)
    d["advice"] = dict(v, owned=bool(owned), steps=strategy(d, v["word"], owned))
    return d


# ------------------------------------------------------------------ holdings analysis
def portfolio() -> dict:
    from . import quant
    from .data import download, frame
    from .watcher import quotes

    cfg = load_config()
    pf = read_json(PORTFOLIO_FILE, {"positions": []}) or {"positions": []}
    pos = pf.get("positions", [])
    cap = pf.get("start_equity", cfg["capital_usd"])
    gate = (read_json(DATA / "candidates_latest.json", {}) or {}).get("gate", {})
    if not pos:
        return dict(empty=True, capital=cap, gate=gate)
    tick = [p["ticker"] for p in pos]
    q = quotes([t for t in tick if "." not in t])
    px = download(tick, period="2y", max_age_min=60)
    dossiers = {d["ticker"]: d for d in (read_json(DATA / "dossiers.json", {}) or {}).get("dossiers", [])}
    for f in (DATA / "adhoc").glob("*.json") if (DATA / "adhoc").exists() else []:
        if not f.name.startswith("debate_"):
            dd = read_json(f)
            if dd and dd.get("ticker"):
                dossiers.setdefault(dd["ticker"], dd)
    rows, total, cost, closes, values = [], 0.0, 0.0, {}, {}
    for p in pos:
        df = frame(px, p["ticker"])
        last = (q.get(p["ticker"]) or {}).get("last") or (float(df["Close"].iloc[-1]) if df is not None else p["entry"])
        val, basis = last * p["shares"], p["entry"] * p["shares"]
        total += val
        cost += basis
        if df is not None:
            closes[p["ticker"]] = df["Close"]
            values[p["ticker"]] = val
        a = pos_action(p, last, gate_state=gate.get("state", "NEUTRAL"))
        dz = dossiers.get(p["ticker"])
        hold = hold_period(dz)[0] if dz else None
        rows.append(dict(ticker=p["ticker"], name=(dz or {}).get("name") or p["ticker"], sector=p.get("sector") or (dz or {}).get("sector") or "Other",
                         shares=p["shares"], entry=p["entry"], last=round(last, 2), value=round(val, 2), pl=round(val - basis, 2),
                         pl_pct=round((last / p["entry"] - 1) * 100, 1), stop=p["stop"], target1=p.get("target1"),
                         action=a["action"], why=a["why"], hold=hold, score=(dz or {}).get("verdict", {}).get("score"),
                         lean12=(((dz or {}).get("longterm") or {}).get("horizons") or [{}] * 4)[3].get("lean"),
                         quote=q.get(p["ticker"]), has_dossier=bool(dz)))
    for r in rows:
        r["weight_pct"] = round(r["value"] / total * 100, 1) if total else 0
    sectors: dict[str, float] = {}
    for r in rows:
        sectors[r["sector"]] = sectors.get(r["sector"], 0) + r["weight_pct"]
    risk_usd = open_risk(pos)
    var = quant.portfolio_var(closes, values) if len(values) else {}
    tips = []
    for r in rows:
        if r["action"] == "EXIT": tips.append(f"Sell {r['ticker']}: {r['why']}.")
        elif r["action"] == "TRIM": tips.append(f"Take partial profit on {r['ticker']}: {r['why']}.")
        if r["weight_pct"] > 25: tips.append(f"{r['ticker']} is {r['weight_pct']:.0f}% of the portfolio; consider trimming below 20%.")
        if r["lean12"] == "Negative" and r["action"] == "HOLD": tips.append(f"{r['ticker']}: the 12-month outlook turned negative; tighten the stop.")
        if not r["has_dossier"]: tips.append(f"{r['ticker']}: no deep dive yet; search it to analyze.")
    for s, w in sectors.items():
        if w > 40: tips.append(f"{w:.0f}% in {s}: one bad sector day hits hard; diversify.")
    if risk_usd / cap * 100 > cfg["risk"]["max_total_open_risk_pct"]:
        tips.append(f"Worst-case loss {risk_usd / cap * 100:.1f}% exceeds your {cfg['risk']['max_total_open_risk_pct']}% limit: raise stops or trim.")
    if var.get("avg_correlation") and var["avg_correlation"] > 0.6:
        tips.append(f"Holdings move together (avg correlation {var['avg_correlation']}); they will fall together too.")
    if not tips:
        tips.append("Everything is inside the plan. Nothing to do.")
    return dict(empty=False, capital=cap, gate=gate, value=round(total, 2), cost=round(cost, 2), pl=round(total - cost, 2),
                pl_pct=round((total / cost - 1) * 100, 2) if cost else 0, open_risk_usd=risk_usd,
                open_risk_pct=round(risk_usd / cap * 100, 2), limit_pct=cfg["risk"]["max_total_open_risk_pct"],
                cash_est=round(cap - cost, 2), positions=rows, sectors=dict(sorted(sectors.items(), key=lambda x: -x[1])),
                var=var, tips=tips)
