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
    try:
        du = d["advice"]["dual"] = dual(d, gate, owned)
        if not owned:
            sw, lw = du["short"]["word"], du["long"]["word"]
            cur = d.get("currency", "$")
            ltp = (d.get("longterm") or {}).get("plan") or {}
            if sw == "BUY":
                if d["advice"]["word"] != "BUY":   # proven swing edge outranks an older judgement call
                    d["advice"].update(word="BUY", tone="good", hold=hold_period(d)[0],
                                       line=f"Proven short-term edge: buy {cur}{d['plan']['entry_zone'][0]:,.2f}–{cur}{d['plan']['entry_zone'][1]:,.2f}.",
                                       steps=strategy(d, "BUY"))
            elif lw == "BUY":
                d["advice"].update(word="BUY", tone="good", hold="12–24 mo",
                                   line="Long-term buy: build the position slowly; not a short-term trade.",
                                   steps=[dict(title="Build slowly", text=ltp.get("approach", "Buy in 3 parts over 4–8 weeks.")),
                                          dict(title="Cap the loss", text=f"Exit on a weekly close below {cur}{ltp.get('stop', 0):,.2f} "
                                               f"({ltp.get('stop_pct', 0)}%). Size {ltp.get('shares', 0)} shares so the worst case is ≈ {cur}{ltp.get('dollar_risk', 0):,.0f}."),
                                          dict(title="Hold", text=f"12–24 months. 12-month target {cur}{ltp.get('target_12m', 0):,.2f} "
                                               f"({ltp.get('target_12m_pct', 0):+.0f}%). Review after every earnings report.")])
            elif d["advice"]["word"] == "BUY":
                d["advice"].update(word="WAIT", tone="warn", line="Looks good, but the edge isn't statistically proven yet. Wait for confirmation.")
    except Exception as e:
        d["advice"]["dual_error"] = str(e)[:120]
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


# ------------------------------------------------------------------ two horizons
def _m(d, label):
    s = _mark(d, label).get("status")
    return {"good": 1.0, "warn": 0.5, "bad": 0.0}.get(s)


def _avg(parts):
    num = sum(w * v for w, v in parts if v is not None)
    den = sum(w for w, v in parts if v is not None)
    return num / den if den else 0.5


def dual(d: dict, gate: dict, owned: dict | None = None) -> dict:
    """Separate decisions for a 2-6 week swing and a 6-month-to-2-year hold."""
    from . import factors as fx
    cur = d.get("currency", "$")
    p, t, lt = d["plan"], d["tech"], d.get("longterm") or {}
    hz = {h["months"]: h for h in lt.get("horizons") or []}
    F = d.get("factors") or []
    fs_short, fs_long = fx.summarize(F, "short"), fx.summarize(F, "long")
    lb = d.get("lab") or {}
    pat = d.get("pattern") or {}
    news = {"+": 1.0, "0": 0.5, "−": 0.0}.get((d.get("news") or {}).get("tone"), 0.5)

    # ---- short: 2-6 weeks
    s = _avg([(1.5, _m(d, "Long-term trend")), (1.0, _m(d, "Beating the market")), (0.8, _m(d, "Short-term heat (RSI)")),
              (1.2, lb.get("votes_long", 0) / max(lb.get("votes_total", 1), 1) if lb else None),
              (0.8, (1.0 if pat.get("median_move_pct", 0) > 0 else 0.0) if pat.get("trustworthy") else None),
              (1.5, fs_short["score"] / 100 if fs_short["total"] else None), (0.5, news),
              (1.0, hz[3]["score"] / 100 if 3 in hz else None)])
    blockers = []
    if gate.get("max_new_buys", 1) == 0:
        blockers.append(f"market gate {gate.get('state')}")
    if _mark(d, "Next earnings").get("status") == "bad":
        blockers.append("earnings within a week")
    if p["shares"] == 0:
        blockers.append("too pricey per share for your risk budget")
    es = (d.get("edge") or {}).get("short") or {}
    sw = "BUY" if s >= 0.65 and not blockers else "WAIT" if s >= 0.48 or blockers and s >= 0.65 else "IGNORE"
    if sw == "BUY" and not es.get("proven"):
        sw = "WAIT"
        blockers.append(f"edge not proven: average trade {es.get('ev_lo', 0):+.1f}% to {es.get('ev_hi', 0):+.1f}% (must stay above 0)"
                        if es else "no history to prove an edge")
    short_pos = [f["label"] for f in F if f["horizon"] in ("short", "both") and f["status"] == "good"]
    short_neg = [f["label"] for f in F if f["horizon"] in ("short", "both") and f["status"] == "bad"]
    if _m(d, "Long-term trend") == 1: short_pos.insert(0, "Uptrend")
    if _m(d, "Long-term trend") == 0: short_neg.insert(0, "Trend broken")
    eta = p.get("est_hold", "")
    if sw == "BUY":
        sline = f"Swing buy {cur}{p['entry_zone'][0]:,.2f}–{p['entry_zone'][1]:,.2f} · target {cur}{p['target1']:,.2f} (+{p['target1_pct']}%) · stop {cur}{p['stop_loss']:,.2f}"
    elif sw == "WAIT":
        sline = ("Wait: " + ", ".join(blockers)) if blockers else "Setup not ready. Wait for strength (close above resistance) or a pullback that holds."
    else:
        sline = "Not a trade right now: " + (", ".join(short_neg[:3]).lower() or "weak momentum") + "."

    # ---- long: 6 months - 2 years
    l = _avg([(1.6, _avg([(1, hz[m]["score"] / 100) for m in (6, 9, 12, 24) if m in hz]) if hz else None),
              (1.6, fs_long["score"] / 100 if fs_long["total"] else None),
              (0.6, d["verdict"]["score"] / 100),
              (0.6, max(0, min(1, ((lt.get("sentiment") or {}).get("target_upside_pct") or 0) / 30 + 0.4))
               if (lt.get("sentiment") or {}).get("target_upside_pct") is not None else None)])
    el = (d.get("edge") or {}).get("long") or {}
    lw = "BUY" if l >= 0.63 and gate.get("state") != "CRASH" else "WAIT" if l >= 0.47 else "IGNORE"
    if lw == "BUY" and fs_long["total"] >= 4 and fs_long["score"] < 55:   # research-backed factors must agree
        lw = "WAIT"
    long_note = ""
    if lw == "BUY" and el and el.get("p_beat_hi", 100) < 50:   # history clearly says it lags: veto
        lw = "WAIT"
        long_note = f"Historically lags the S&P (only {el.get('p_beat_lo')}–{el.get('p_beat_hi')}% chance to beat it). "
    long_pos = [f["label"] for f in F if f["horizon"] in ("long", "both") and f["status"] == "good"]
    long_neg = [f["label"] for f in F if f["horizon"] in ("long", "both") and f["status"] == "bad"]
    ltp = lt.get("plan") or {}
    if lw == "BUY":
        lline = (f"Build a position in 3 parts over 4–8 weeks · weekly stop {cur}{ltp.get('stop', 0):,.2f} · "
                 f"12-mo target {cur}{ltp.get('target_12m', 0):,.2f} ({ltp.get('target_12m_pct', 0):+.0f}%)")
    elif lw == "WAIT":
        lline = long_note + "Decent case, but not proven strong enough. Revisit after the next earnings report."
    else:
        lline = "Not a long-term hold: " + (", ".join(long_neg[:3]).lower() or "weak fundamentals") + "."
    if owned:
        sw = {"BUY": "HOLD", "WAIT": "HOLD", "IGNORE": "TIGHTEN"}[sw]
        lw = {"BUY": "KEEP", "WAIT": "REVIEW", "IGNORE": "EXIT"}[lw]
        sline = {"HOLD": "Keep the swing stop in place.", "TIGHTEN": "Momentum faded: raise the stop to protect gains."}[sw]
        lline = {"KEEP": "Long-term case intact: keep holding.", "REVIEW": "Mixed: reassess after next earnings.",
                 "EXIT": "Long-term case weak: exit on strength."}[lw]
    tone = lambda w: "good" if w in ("BUY", "HOLD", "KEEP") else "warn" if w in ("WAIT", "REVIEW", "TIGHTEN") else "bad"
    return dict(
        short=dict(word=sw, tone=tone(sw), score=round(s * 100), window="2–6 weeks", line=sline,
                   eta=eta, pos=short_pos[:3], neg=short_neg[:3], blockers=blockers, edge=es),
        long=dict(word=lw, tone=tone(lw), score=round(l * 100), window="6 months – 2 years", line=lline,
                  pos=long_pos[:3], neg=long_neg[:3], edge=el),
        factor_scores=dict(short=fs_short, long=fs_long))
