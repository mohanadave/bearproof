"""Strategy lab: classic, published rule-based strategies run honestly on one stock.

Honesty rules (learned the hard way across the quant community):
  * Signal on today's close, position from tomorrow (shifted) -> no look-ahead.
  * Costs on every position change (default 0.10% round-trip-ish per change).
  * Judge ONLY the holdout (last 30% of history); the first 70% is just context.
  * Always vs buy-and-hold, and report beta: much "edge" is just market exposure.
  * Luck-adjust: with N strategies tried, the best one looks good by chance, so we use the
    Deflated Sharpe Ratio and Benjamini-Hochberg false-discovery control (qtmath).
Output per stock: each strategy's holdout stats, how many strategies are long *today*
("votes"), and a one-line verdict.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import qtmath as qm

COST = 0.0010  # per unit of position change (commission + slippage)


# ------------------------------------------------------------------ strategies
# each returns a 0/1 target position series computed from data up to each close
def s_trend_200(df):
    c = df["Close"]
    return (c > c.rolling(200).mean()).astype(float)


def s_golden_cross(df):
    c = df["Close"]
    return (c.rolling(50).mean() > c.rolling(200).mean()).astype(float)


def s_momentum_12_1(df):
    c = df["Close"]
    mom = c.shift(21) / c.shift(252) - 1  # 12-month return skipping the last month
    return (mom > 0).astype(float)


def s_macd(df):
    c = df["Close"]
    m = c.ewm(span=12).mean() - c.ewm(span=26).mean()
    return (m > m.ewm(span=9).mean()).astype(float)


def _rsi_series(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def _hold_until(entry: pd.Series, exit_: pd.Series) -> pd.Series:
    pos, out = 0.0, []
    for e, x in zip(entry.astype("boolean").fillna(False).to_numpy(bool), exit_.astype("boolean").fillna(False).to_numpy(bool)):
        if pos == 0 and e:
            pos = 1.0
        elif pos == 1 and x:
            pos = 0.0
        out.append(pos)
    return pd.Series(out, index=entry.index)


def s_rsi_pullback(df):
    """Buy oversold dips (RSI<35) only inside a long-term uptrend; sell on recovery."""
    c = df["Close"]
    r = _rsi_series(c)
    up = c > c.rolling(200).mean()
    return _hold_until((r < 35) & up, (r > 60) | (c < c.rolling(200).mean() * 0.95))


def s_bollinger_reversion(df):
    c = df["Close"]
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    up = c > c.rolling(200).mean()
    return _hold_until((c < mid - 2 * sd) & up, c > mid)


def s_donchian_breakout(df):
    """Turtle-style: buy a 55-day high, exit on a 20-day low."""
    c = df["Close"]
    return _hold_until(c >= df["High"].rolling(55).max().shift(1), c <= df["Low"].rolling(20).min().shift(1))


def s_heikin_ashi(df):
    ha_c = (df["Open"] + df["High"] + df["Low"] + df["Close"]) / 4
    vals = ha_c.to_numpy(dtype=float, copy=True)
    o = ((df["Open"] + df["Close"]) / 2).to_numpy(dtype=float, copy=True)
    for i in range(1, len(vals)):
        o[i] = (o[i - 1] + vals[i - 1]) / 2
    bull = pd.Series(vals > o, index=df.index)
    b1, b2 = bull.shift(1, fill_value=False), bull.shift(2, fill_value=False)
    return _hold_until(bull & b1 & b2, ~bull & ~b1)


def s_near_52w_high(df):
    """52-week-high anchoring (George & Hwang): leaders near highs tend to keep leading."""
    c = df["Close"]
    return ((c >= c.rolling(252).max() * 0.95) & (c > c.rolling(200).mean())).astype(float)


def s_awesome_oscillator(df):
    mp = (df["High"] + df["Low"]) / 2
    ao = mp.rolling(5).mean() - mp.rolling(34).mean()
    return (ao > 0).astype(float)


def s_zscore_reversion(df):
    """Buy a stretched dip (1.5 standard deviations under the 20-day mean) inside an uptrend."""
    c = df["Close"]
    z = (c - c.rolling(20).mean()) / c.rolling(20).std()
    return _hold_until((z < -1.5) & (c > c.rolling(200).mean()), z > 0)


def s_calm_uptrend(df):
    """Low-volatility anomaly as a timing filter: own it in uptrends while it is calmer than usual."""
    c = df["Close"]
    vol = c.pct_change().rolling(20).std()
    return ((c > c.rolling(200).mean()) & (vol < vol.rolling(252).median())).astype(float)


def s_turn_of_month(df):
    """Turn-of-the-month effect: last trading day of a month through the 3rd of the next."""
    idx = df.index
    month = pd.Series(idx.to_period("M"), index=idx)
    pos = month.groupby(month).cumcount()
    size = month.map(month.value_counts())
    # decide today for tomorrow: hold if tomorrow is last day or first 3 days of a month
    nxt_pos, nxt_size = pos.shift(-1), size.shift(-1)
    tom = ((nxt_pos <= 2) | (nxt_pos == nxt_size - 1)).fillna(False)
    # the calendar is known in advance, so using tomorrow's date is not look-ahead in prices
    return tom.astype(float)


def s_keltner_breakout(df):
    c = df["Close"]
    ema = c.ewm(span=20).mean()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - c.shift()).abs(), (df["Low"] - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
    return _hold_until(c > ema + 2 * atr, c < ema)


STRATEGIES = {
    "Trend (above 200-day)": s_trend_200,
    "Golden cross 50/200": s_golden_cross,
    "12-1 month momentum": s_momentum_12_1,
    "MACD crossover": s_macd,
    "RSI pullback in uptrend": s_rsi_pullback,
    "Bollinger dip in uptrend": s_bollinger_reversion,
    "Donchian breakout 55/20": s_donchian_breakout,
    "Heikin-Ashi trend": s_heikin_ashi,
    "Near 52-week high": s_near_52w_high,
    "Awesome oscillator": s_awesome_oscillator,
    "Z-score dip in uptrend": s_zscore_reversion,
    "Calm uptrend (low volatility)": s_calm_uptrend,
    "Turn-of-month seasonality": s_turn_of_month,
    "Keltner breakout": s_keltner_breakout,
}


# ------------------------------------------------------------------ engine
def run(df: pd.DataFrame, target: pd.Series) -> pd.Series:
    """Daily strategy returns: yesterday's target position x today's return, minus costs."""
    ret = df["Close"].pct_change().fillna(0)
    pos = target.shift(1).fillna(0)  # decided at yesterday's close -> no look-ahead
    cost = pos.diff().abs().fillna(0) * COST
    return pos * ret - cost


def stats(r: pd.Series, bench: pd.Series | None = None) -> dict:
    r = r.dropna()
    if len(r) < 60 or r.std() == 0:
        return dict(sharpe=0.0, cagr=0.0, max_dd=0.0, n=len(r))
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    sr_d = float(r.mean() / r.std())
    out = dict(sharpe=round(sr_d * math.sqrt(252), 2), cagr=round((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
               max_dd=round(-float(qm.risk.max_drawdown(eq.values)) * 100, 1), n=len(r), sr_daily=sr_d,
               p_value=float(qm.statistics.sharpe_p_value(sr_d, len(r), two_sided=False)),
               skew=float(r.skew()), kurt=float(r.kurt()) + 3)
    if bench is not None:
        b = bench.reindex(r.index).fillna(0)
        if b.var() > 0:
            beta = float(r.cov(b) / b.var())
            out["beta"] = round(beta, 2)
            out["alpha_ann"] = round(float((r - beta * b).mean() * 252 * 100), 1)
    return out


def _bh(pvals: list[float], q: float = 0.10) -> list[bool]:
    """Benjamini-Hochberg: which discoveries survive a 10% false-discovery rate."""
    m = len(pvals)
    order = np.argsort(pvals)
    passed = np.zeros(m, bool)
    k_max = -1
    for rank, i in enumerate(order, 1):
        if pvals[i] <= q * rank / m:
            k_max = rank
    if k_max > 0:
        passed[order[:k_max]] = True
    return passed.tolist()


def evaluate(df: pd.DataFrame, spy_close: pd.Series | None = None, holdout: float = 0.30) -> dict:
    df = df.dropna(subset=["Close"])
    if len(df) < 800:
        return {}
    cut = int(len(df) * (1 - holdout))
    hold_idx = df.index[cut:]
    bh_r = df["Close"].pct_change().fillna(0)
    spy_r = spy_close.pct_change().reindex(df.index).fillna(0) if spy_close is not None else None
    bh = stats(bh_r.loc[hold_idx], spy_r.loc[hold_idx] if spy_r is not None else None)

    rows, votes = [], 0
    for name, fn in STRATEGIES.items():
        try:
            target = fn(df).reindex(df.index).fillna(0).astype(float)
        except Exception as exc:  # one broken rule must not sink the whole lab
            rows.append(dict(strategy=name, error=str(exc)[:120], sharpe=0.0, max_dd=0.0, n=0, long_now=False,
                             beats_buy_hold=False, exposure_pct=0, p_value=1.0))
            continue
        r = run(df, target).loc[hold_idx]
        st = stats(r, spy_r.loc[hold_idx] if spy_r is not None else None)
        st["exposure_pct"] = round(float(target.shift(1).loc[hold_idx].mean()) * 100)
        st["long_now"] = bool(target.iloc[-1] > 0)
        votes += int(st["long_now"])
        st["beats_buy_hold"] = st["sharpe"] > bh["sharpe"] and st["max_dd"] > bh["max_dd"]
        rows.append(dict(strategy=name, **st))

    n = len(rows)
    srs = np.array([x.get("sr_daily", 0) for x in rows])
    sr_std = float(srs.std()) or 1e-6
    for x in rows:
        try:
            x["deflated_sharpe"] = round(float(qm.research.deflated_sharpe_ratio(
                x.get("sr_daily", 0), n, sr_std, x["n"], x.get("skew", 0), x.get("kurt", 3))), 2)
        except Exception:
            x["deflated_sharpe"] = None
    pv = [x["p_value"] if x.get("p_value") is not None else 1.0 for x in rows]
    for x, ok in zip(rows, _bh(pv)):
        x["survives_fdr"] = ok
    for x in rows:
        for k in ("sr_daily", "skew", "kurt"):
            x.pop(k, None)

    real = [x for x in rows if x["beats_buy_hold"] and (x["deflated_sharpe"] or 0) >= 0.90]
    best = max(rows, key=lambda x: x["sharpe"])
    if real:
        top = max(real, key=lambda x: x["sharpe"])
        verdict = (f"'{top['strategy']}' beat buy-and-hold on unseen data with luck-adjusted confidence "
                   f"{top['deflated_sharpe']:.0%}; it is {'LONG' if top['long_now'] else 'FLAT'} today.")
    else:
        verdict = ("No timing rule reliably beat simply holding this stock on unseen data after luck adjustment; "
                   "treat signals as context, not edge.")
    return dict(holdout_start=str(hold_idx[0].date()), buy_hold=bh, strategies=rows, votes_long=votes,
                votes_total=n, best=best["strategy"], evidence_backed=[x["strategy"] for x in real], verdict=verdict)
