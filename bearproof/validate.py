"""Brief validator. The agent's brief is parsed and checked against the mandate before the
user ever sees it. Failures go back to the agent, which must fix and re-run until it passes.

    bearproof validate          -> exit 0 if the brief is safe, 1 with a list of problems
"""
from __future__ import annotations

from .config import DATA, PORTFOLIO_FILE, load_config, read_json
from .risk import open_risk

REQUIRED = ["ticker", "sector", "action", "conviction", "risk", "buy_zone", "stop", "stop_limit", "t1", "t2",
            "hold", "shares", "why", "bear", "kill_switch", "indicators"]


def validate(brief: dict | None = None, candidates: dict | None = None, portfolio: dict | None = None,
             dossiers: dict | None = None) -> list[str]:
    cfg = load_config()
    R, cap = cfg["risk"], cfg["capital_usd"]
    brief = brief if brief is not None else read_json(DATA / "brief_latest.json")
    candidates = candidates if candidates is not None else read_json(DATA / "candidates_latest.json", {})
    portfolio = portfolio if portfolio is not None else read_json(PORTFOLIO_FILE, {"positions": []})
    errs: list[str] = []
    if not brief:
        return ["brief_latest.json is missing or not valid JSON"]
    gate = (candidates or {}).get("gate", {})
    plans = {c["ticker"]: c for c in (candidates or {}).get("candidates", [])}
    for src in ("theme_ai.json", "etfs.json"):
        for c in (read_json(DATA / src, {}) or {}).get("ranked", []):
            plans.setdefault(c["ticker"], c)
    G = cfg["growth_track"]
    dossiers = {d["ticker"]: d for d in (read_json(DATA / "dossiers.json", {}) or {}).get("dossiers", [])} if dossiers is None else dossiers
    growth_buys = 0
    buys = [p for p in brief.get("picks", []) if p.get("action") == "BUY"]

    # market gate
    max_buys = gate.get("max_new_buys")
    if max_buys is not None and len(buys) > max_buys:
        errs.append(f"{len(buys)} BUYs but the {gate.get('state')} gate allows {max_buys}; drop the weakest")
    positions = portfolio.get("positions", [])
    equity = portfolio.get("start_equity", cap)
    if len(positions) + len(buys) > R["max_positions"]:
        errs.append(f"positions after today {len(positions) + len(buys)} > max {R['max_positions']}")

    per_sector: dict[str, int] = {}
    for p in positions:
        per_sector[p.get("sector", "?")] = per_sector.get(p.get("sector", "?"), 0) + 1
    new_risk = 0.0
    for p in buys:
        t = p.get("ticker", "?")
        missing = [k for k in REQUIRED if k not in p]
        if missing:
            errs.append(f"{t}: missing fields {missing}")
            continue
        lo, hi = p["buy_zone"]
        entry = (lo + hi) / 2
        stop = p["stop"]
        if not (stop < lo <= hi):
            errs.append(f"{t}: stop {stop} must sit below the buy zone {lo}-{hi}")
            continue
        growth = p.get("track") == "growth"
        c0 = plans.get(t) or {}
        if growth:
            growth_buys += 1
            if c0 and c0.get("track") != "growth":
                errs.append(f"{t}: marked growth track but the engine didn't qualify it (needs a steady 2-yr climb)")
        max_stop = G["max_stop_distance_pct"] if growth else R["max_stop_distance_pct"]
        min_gain = G["min_target_gain_pct"] if growth else R["min_target_gain_pct"]
        stop_pct = (entry - stop) / entry * 100
        if stop_pct > max_stop + 0.05:
            errs.append(f"{t}: stop is {stop_pct:.1f}% away (max {max_stop}%{' on the growth track' if growth else ''})")
        if p["stop_limit"] > stop:
            errs.append(f"{t}: stop-limit {p['stop_limit']} must be at or below the stop {stop}")
        gain = (p["t1"] / entry - 1) * 100
        rr = (p["t1"] - entry) / (entry - stop) if entry > stop else 0
        if gain < min_gain - 0.05:
            errs.append(f"{t}: target 1 is only +{gain:.1f}% (min +{min_gain}%)")
        if rr < R["min_reward_risk"] - 0.05:
            errs.append(f"{t}: reward:risk {rr:.2f} < {R['min_reward_risk']}")
        if p["t2"] <= p["t1"]:
            errs.append(f"{t}: target 2 must be above target 1")
        if p["risk"] > R["max_risk_factor"]:
            errs.append(f"{t}: risk factor {p['risk']} > max {R['max_risk_factor']}")
        if p["conviction"] < 7:
            errs.append(f"{t}: BUY needs conviction ≥ 7 (has {p['conviction']}); make it WATCH")
        dollar_risk = (entry - stop) * p["shares"]
        budget = cap * R["risk_per_trade_pct"] / 100 * (gate.get("size_multiplier") or 1)
        if dollar_risk > budget * 1.05:
            errs.append(f"{t}: risks ${dollar_risk:.0f} > per-trade budget ${budget:.0f}; cut shares")
        if p["shares"] * entry > cap * R["max_position_pct"] / 100 * 1.01:
            errs.append(f"{t}: position ${p['shares']*entry:,.0f} > {R['max_position_pct']}% of capital")
        if p["shares"] <= 0:
            errs.append(f"{t}: 0 shares; cannot BUY")
        per_sector[p["sector"]] = per_sector.get(p["sector"], 0) + 1
        if len(p.get("why", [])) < 2 or len(p.get("bear", [])) < 2:
            errs.append(f"{t}: needs ≥2 'why' and ≥2 'bear' bullets (each with evidence)")
        dz = dossiers.get(t)
        if dz is None:
            errs.append(f"{t}: no deep-dive dossier. Run `bearproof dossier --all` before recommending")
        else:
            v = dz["verdict"]
            if v["score"] < 55:
                errs.append(f"{t}: deep-dive scorecard is {v['word']} ({v['score']}/100, {v['bad']} bad markers); needs ≥55 to BUY")
            du = (dz.get("advice") or {}).get("dual") or {}
            if du and "BUY" not in (du.get("short", {}).get("word"), du.get("long", {}).get("word")):
                errs.append(f"{t}: neither the 2-6 week edge test nor the 6-24 month case says BUY "
                            f"(short {du['short']['word']}, long {du['long']['word']}); make it WATCH")
            if any(m["label"] == "Next earnings" and m["status"] == "bad" for m in dz["marks"]):
                errs.append(f"{t}: earnings within a week (dossier); no new BUY")
        c = plans.get(t)
        if c is None and dz is not None:   # screener moved on, but the deep dive has fresh numbers
            c = dict(tech=dz["tech"], plan=dz["plan"], track=dz.get("track"))
        if c is None:
            errs.append(f"{t}: not in today's candidates and no dossier; numbers can't be verified")
        else:
            sp = c["plan"]["stop_loss"]
            if stop < sp - 0.01:
                errs.append(f"{t}: stop {stop} is wider than the screener's {sp}; stops may only be tightened")
            if abs(c["tech"]["price"] - hi) / hi > 0.03:
                errs.append(f"{t}: buy zone top {hi} is >3% from the last price {c['tech']['price']}")
        new_risk += dollar_risk
    if growth_buys > G["max_positions"]:
        errs.append(f"{growth_buys} growth-track buys > max {G['max_positions']}")
    for s, n in per_sector.items():
        if n > R["max_per_sector"]:
            errs.append(f"{n} positions in {s} (max {R['max_per_sector']})")

    total = open_risk(positions) + new_risk
    limit = equity * R["max_total_open_risk_pct"] / 100
    if total > limit + 0.5:
        errs.append(f"total open risk ${total:.0f} > {R['max_total_open_risk_pct']}% limit ${limit:.0f}")
    rk = brief.get("risk", {})
    if rk and abs(rk.get("open_risk_usd", total) - total) > max(5, total * 0.05):
        errs.append(f"risk.open_risk_usd {rk.get('open_risk_usd')} doesn't match the computed ${total:.2f}")
    dd = portfolio.get("drawdown_pct", 0)
    if dd >= R["hard_portfolio_drawdown_pct"] and buys:
        errs.append(f"portfolio is down {dd}% ≥ circuit breaker {R['hard_portfolio_drawdown_pct']}%: no BUYs allowed")
    return errs
