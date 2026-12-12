"""Statistical edge: does THIS trade plan have a provable edge on THIS stock?

Short term (triple-barrier method, López de Prado, "Advances in Financial Machine Learning"):
  replay the exact plan (buy at the close, stop at -stop%, target at +target%, time limit N days) on every
  historical day that looked like today. Each replay ends at the first barrier touched:
  target (+1), stop (-1, assumed first if both touch the same day), or time-out (actual return).
  -> average return per trade after costs with a 95% confidence interval, chance of profit (Wilson
     interval), how often the target / stop / time limit ends the trade, and the Kelly fraction.
  The plan only counts as a PROVEN EDGE if the LOWER bound of the average return is above zero.

Long term: probability of beating the S&P 500 over 12 months from similar past setups, with a
  Wilson interval. One stock has only ~10 independent years, so this can rarely PROVE an edge alone;
  long-term calls lean on factors proven across thousands of stocks, and this test acts as a veto
  when the stock has clearly lagged (upper bound below 50%).

Overlapping windows are not independent; intervals use n_eff = n / horizon (deliberately conservative).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import qtmath as qm

COST_PCT = 0.10  # round-trip commission + slippage, in %


def wilson(p: float, n: float, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def _state(close: pd.Series) -> pd.DataFrame:
    sma200 = close.rolling(200).mean()
    dd = close / close.rolling(252).max() - 1
    mom = close.shift(21) / close.shift(252) - 1
    return pd.DataFrame({
        "above200": close > sma200,
        "dd": pd.cut(dd, [-1, -0.25, -0.10, 0.001], labels=["deep", "pullback", "near-high"]),
        "mom": mom > 0,
    }).dropna()


def triple_barrier(df: pd.DataFrame, up_pct: float, dn_pct: float, horizon: int) -> pd.DataFrame:
    c, h, l = df["Close"].values, df["High"].values, df["Low"].values
    n = len(c)
    out = np.full(n, np.nan)
    ret = np.full(n, np.nan)
    for i in range(n - horizon):
        e = c[i]
        up, dn = e * (1 + up_pct / 100), e * (1 - dn_pct / 100)
        res, r = 0, (c[i + horizon] / e - 1) * 100
        for j in range(i + 1, i + horizon + 1):
            hit_dn, hit_up = l[j] <= dn, h[j] >= up
            if hit_dn:            # conservative: a stop on the same bar as the target counts as a loss
                res, r = -1, -dn_pct
                break
            if hit_up:
                res, r = 1, up_pct
                break
        out[i], ret[i] = res, r
    return pd.DataFrame({"label": out, "ret": ret}, index=df.index)


def short_edge(df: pd.DataFrame, plan: dict, days: int | None = None) -> dict | None:
    import re
    if days is None:   # use the plan's own time limit (upper end of its estimated hold), 20-60 trading days
        m = re.search(r"(\d+)\s*-\s*(\d+)", str(plan.get("est_hold", "")))
        days = int(min(60, max(20, int(m.group(2)) if m else 30)))
    df = df.dropna(subset=["Close", "High", "Low"]).tail(2520)
    if len(df) < 500:
        return None
    up, dn = float(plan["target1_pct"]), float(abs(plan["stop_pct"]))
    tb = triple_barrier(df, up, dn, days).dropna()
    st = _state(df["Close"]).reindex(tb.index).dropna()
    now = _state(df["Close"]).iloc[-1]
    sim = st[(st["above200"] == now["above200"]) & (st["dd"] == now["dd"]) & (st["mom"] == now["mom"])].index
    scope = "days like today (trend, distance from high, momentum)"
    if len(sim) < days * 4:
        sim = st[(st["above200"] == now["above200"]) & (st["dd"] == now["dd"])].index
        scope = "days with the same trend and distance from high"
    if len(sim) < days * 3:
        sim, scope = tb.index, "all days (too few similar setups)"
    s = tb.loc[sim]
    n = len(s)
    p_win, p_loss = float((s["label"] == 1).mean()), float((s["label"] == -1).mean())
    p_to = 1 - p_win - p_loss
    avg_to = float(s.loc[s["label"] == 0, "ret"].mean()) if p_to > 0 else 0.0
    r = s["ret"] - COST_PCT                      # every replay's real outcome, time-outs included, after costs
    n_eff = max(2.0, n / days)
    ev = float(r.mean())
    se = float(r.std(ddof=1)) / math.sqrt(n_eff)
    ev_lo, ev_hi = ev - 1.96 * se, ev + 1.96 * se
    p_profit = float((r > 0).mean())
    lo, hi = wilson(p_profit, n_eff)
    wins, losses = r[r > 0], -r[r <= 0]
    b = float(wins.mean() / losses.mean()) if len(wins) and len(losses) and losses.mean() > 0 else up / dn
    kelly = float(qm.risk.kelly_bet_fraction(p_profit, b)) if hasattr(qm.risk, "kelly_bet_fraction") else p_profit - (1 - p_profit) / b
    base_r = tb["ret"] - COST_PCT
    proven = ev_lo > 0
    return dict(horizon_days=days, scope=scope, samples=n, independent=int(n_eff),
                p_target=round(p_win * 100), p_stop=round(p_loss * 100), p_timeout=round(p_to * 100),
                p_profit=round(p_profit * 100), p_profit_lo=round(lo * 100), p_profit_hi=round(hi * 100),
                ev_pct=round(ev, 2), ev_lo=round(ev_lo, 2), ev_hi=round(ev_hi, 2), win_loss_ratio=round(b, 2),
                base_ev_pct=round(float(base_r.mean()), 2), kelly=round(max(0.0, kelly), 3),
                half_kelly_pct=round(max(0.0, kelly) * 50, 1), proven=bool(proven),
                verdict=("Proven edge" if proven else "Positive but unproven" if ev > 0 else "No edge"))


def long_edge(close: pd.Series, spy: pd.Series, days: int = 252) -> dict | None:
    c = close.dropna().tail(2770)
    sp = spy.reindex(c.index).ffill()
    if len(c) < days + 300:
        return None
    rel = (c.shift(-days) / c) - (sp.shift(-days) / sp)
    st = _state(c).reindex(rel.dropna().index).dropna()
    now = _state(c).iloc[-1]
    sim = st[(st["above200"] == now["above200"]) & (st["dd"] == now["dd"])].index
    scope = "setups like today (trend + distance from high)"
    if len(sim) < days * 2:
        sim, scope = st.index, "all days (too few similar setups)"
    r = rel.loc[sim].dropna()
    n_eff = max(1.0, len(r) / days)
    p = float((r > 0).mean())
    lo, hi = wilson(p, n_eff)
    return dict(horizon_days=days, scope=scope, samples=int(len(r)), independent=int(n_eff),
                p_beat=round(p * 100), p_beat_lo=round(lo * 100), p_beat_hi=round(hi * 100),
                median_excess_pct=round(float(r.median() * 100), 1), proven=bool(lo > 0.5),
                verdict="Beats the S&P (proven)" if lo > 0.5 else "Lags the S&P" if hi < 0.5 else "History inconclusive")
