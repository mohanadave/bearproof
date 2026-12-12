"""Risk engine: per-trade plan, portfolio risk budget, and position actions.

Actions (applied by the human, never automatically):
  EXIT  stop or kill-switch hit            TRIM  target 1 hit -> sell half, stop to breakeven
  HOLD  nothing to do                      ADD   only on a WINNER, never on a loser
"""
from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np


def plan(price: float, atr: float, sma20: float, capital: float, risk: dict, *, size_multiplier: float = 1.0,
         atr_mult: float | None = None, beta: float = 1.0, rsi: float = 50.0, max_dd_6m: float = 0.0,
         earnings_date: str | None = None, debt_to_equity: float | None = None, track: str = "core",
         growth: dict | None = None) -> dict:
    if track == "growth" and growth:
        risk = dict(risk, atr_stop_multiple=growth["atr_stop_multiple"], max_stop_distance_pct=growth["max_stop_distance_pct"],
                    min_target_gain_pct=growth["min_target_gain_pct"])
    atr_mult = atr_mult or risk["atr_stop_multiple"]
    entry_hi = round(price, 2)
    entry_lo = round(max(price - 0.5 * atr, sma20 if sma20 < price else price - 0.5 * atr), 2)
    entry = round((entry_hi + entry_lo) / 2, 2)
    dist = min(max(atr_mult * atr, entry * risk["min_stop_distance_pct"] / 100), entry * risk["max_stop_distance_pct"] / 100)
    stop = round(entry - dist, 2)
    r = entry - stop
    t1 = round(max(entry + risk["min_reward_risk"] * r, entry * (1 + risk["min_target_gain_pct"] / 100)), 2)
    t2 = round(entry + 3.5 * r, 2)
    budget = capital * risk["risk_per_trade_pct"] / 100 * size_multiplier
    shares = math.floor(budget / r) if r > 0 else 0
    shares = max(0, min(shares, math.floor(capital * risk["max_position_pct"] / 100 / entry)))
    days = max(5, round((t1 - entry) / (0.25 * atr))) if atr else None

    rf = 1.0
    # volatility raises risk, but for the growth track the smaller size already absorbs it
    rf += float(np.clip((atr / price * 100 - 1.5) * (0.6 if track == "growth" else 1.2), 0, 3.5))
    rf += float(np.clip(((beta or 1) - 1.0) * 1.5, 0, 2))
    rf += float(np.clip((-max_dd_6m - 15) / 10, 0, 1.5))
    rf += 1.0 if rsi > 70 else 0
    earn_flag = None
    if earnings_date:
        try:
            dte = (datetime.fromisoformat(str(earnings_date)[:10]).date() - date.today()).days
            if 0 <= dte <= 30:
                earn_flag = f"earnings in {dte}d ({str(earnings_date)[:10]})"
                rf += 2.0 if dte <= risk["avoid_earnings_within_days"] else 1.0
        except ValueError:
            pass
    rf += 0.5 if debt_to_equity and debt_to_equity > 200 else 0
    return dict(
        entry_zone=[entry_lo, entry_hi], entry=entry, stop_loss=stop, stop_limit=round(stop * 0.99, 2),
        stop_pct=round(-r / entry * 100, 1), target1=t1, target1_pct=round((t1 / entry - 1) * 100, 1),
        target2=t2, target2_pct=round((t2 / entry - 1) * 100, 1), reward_risk=round((t1 - entry) / r, 2) if r else 0,
        shares=shares, position_value=round(shares * entry, 2), position_pct=round(shares * entry / capital * 100, 1),
        dollar_risk=round(shares * r, 2), budget=round(budget, 2),
        est_hold=f"{days}-{days * 2} trading days" if days else "n/a",
        risk_factor=round(float(np.clip(rf, 1, 10)), 1), earnings_flag=earn_flag,
        trail_rule="At T1 sell half and move stop to entry; trail the rest 2×ATR under the 10-day high.",
        track=track,
    )


def open_risk(positions: list[dict]) -> float:
    """Dollars lost if every open position hits its current stop."""
    return round(sum(max(0.0, (p["entry"] - p["stop"]) * p["shares"]) for p in positions), 2)


def action(pos: dict, last: float, *, gate_state: str = "NEUTRAL", atr: float | None = None,
           high_10d: float | None = None) -> dict:
    entry, stop, shares = pos["entry"], pos["stop"], pos["shares"]
    r = entry - pos.get("initial_stop", stop) or 1e-9
    if last <= stop:
        return dict(action="EXIT", why=f"price {last:.2f} at/below stop {stop}")
    if pos.get("kill_switch_hit"):
        return dict(action="EXIT", why="kill switch triggered")
    if pos.get("target2") and last >= pos["target2"]:
        return dict(action="TRIM", why=f"T2 {pos['target2']} reached: take more profit, trail the rest")
    if pos.get("target1") and last >= pos["target1"] and not pos.get("trimmed"):
        return dict(action="TRIM", why=f"T1 {pos['target1']} reached: sell {shares // 2} sh, stop -> {entry}")
    new_stop = None
    if pos.get("trimmed") and atr and high_10d:
        trail = round(high_10d - 2 * atr, 2)
        if trail > stop:
            new_stop = trail
    if last >= entry + r and gate_state in ("RISK_ON", "NEUTRAL") and not pos.get("added"):
        return dict(action="ADD", why="winner up 1R in a healthy market: may add up to half the original size",
                    new_stop=new_stop)
    out = dict(action="HOLD", why="inside plan")
    if new_stop:
        out.update(why=f"raise trailing stop to {new_stop}", new_stop=new_stop)
    return out
