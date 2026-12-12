"""Long-term outlook: 3 / 6 / 9 / 12 / 24 months.

For each horizon we report two kinds of evidence and blend them:
  1. History of THIS stock: forward returns from every day of the last ~10 years (base rate) and from
     days that looked like today (same trend state + similar distance from the 52-week high).
     Overlapping windows are not independent, so we also report an honest "independent samples" count.
  2. Business and sentiment: sales growth, cash generation, valuation vs growth, expected earnings growth,
     analyst target and recent upgrades/downgrades.
Short horizons lean on trend and momentum; long horizons lean on the business and valuation.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

HORIZONS = [(3, 63), (6, 126), (9, 189), (12, 252), (24, 504)]


def _fwd(close: pd.Series, days: int) -> pd.Series:
    return (close.shift(-days) / close - 1).dropna()


def _state(close: pd.Series) -> pd.DataFrame:
    sma200 = close.rolling(200).mean()
    hi52 = close.rolling(252).max()
    dd = close / hi52 - 1
    bucket = pd.cut(dd, [-1, -0.40, -0.25, -0.10, 0.001], labels=["40%+ off high", "25-40% off high", "10-25% off high", "near high"])
    return pd.DataFrame({"above200": close > sma200, "bucket": bucket}).dropna()


def _stats(r: pd.Series, days: int) -> dict | None:
    if len(r) < 40:
        return None
    return dict(n_days=int(len(r)), independent=max(1, int(len(r) / days)),
                win_pct=round(float((r > 0).mean() * 100)), median_pct=round(float(r.median() * 100), 1),
                bad_pct=round(float(r.quantile(0.10) * 100), 1), good_pct=round(float(r.quantile(0.90) * 100), 1))


def outlook(close: pd.Series, fin: dict, tech: dict, capital: float, risk_pct: float, size_mult: float = 1.0) -> dict:
    close = close.dropna()
    st = _state(close)
    now = st.iloc[-1] if len(st) else None
    last = float(close.iloc[-1])
    hi52 = float(close.tail(252).max())
    sma200 = float(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else None
    mom12_1 = float(close.iloc[-22] / close.iloc[-253] - 1) * 100 if len(close) > 253 else None

    # ---------- business / sentiment inputs (0..1 scores, None if unknown)
    g = fin.get("rev_yoy")
    biz = None if g is None else float(np.clip((g + 5) / 35, 0, 1))
    fm = fin.get("fcf_margin")
    cash = None if fm is None else float(np.clip((fm + 5) / 30, 0, 1))
    pe = fin.get("fwd_pe")
    val = None
    if pe and pe > 0:
        val = float(np.clip(1 - (pe / max(g or 1, 1) - 1) / 4, 0, 1))
    up = (fin["target"] / last - 1) * 100 if fin.get("target") and last else None
    analyst = None if up is None else float(np.clip((up + 10) / 40, 0, 1))
    revs = fin.get("revisions_90d") or {}
    rev_score = None
    if revs.get("up", 0) + revs.get("down", 0) >= 2:
        rev_score = revs["up"] / (revs["up"] + revs["down"])
    eg = fin.get("eps_growth_fwd")
    earn = None if eg is None else float(np.clip((eg + 10) / 40, 0, 1))
    trend = 1.0 if tech["price"] > tech["sma200"] and tech["sma50"] > tech["sma200"] else 0.0 if tech["price"] < tech["sma200"] else 0.5
    mom = None if mom12_1 is None else float(np.clip((mom12_1 + 20) / 60, 0, 1))

    def blend(parts):
        num = sum(w * v for w, v in parts if v is not None)
        den = sum(w for w, v in parts if v is not None)
        return num / den if den else 0.5

    rows = []
    for months, days in HORIZONS:
        base = _stats(_fwd(close, days), days)
        cond = None
        label = None
        if now is not None:
            f = _fwd(close, days)
            s = st.reindex(f.index).dropna()
            same = s[(s["above200"] == now["above200"]) & (s["bucket"] == now["bucket"])].index
            cond = _stats(f.loc[same], days)
            label = f"{'above' if now['above200'] else 'below'} 200-day, {now['bucket']}"
            if cond is None:   # loosen: same distance from high only
                same = s[s["bucket"] == now["bucket"]].index
                cond = _stats(f.loc[same], days)
                label = str(now["bucket"])
        trusted = cond is not None and cond["independent"] >= 3
        if cond is not None:
            cond["trusted"] = trusted
        hist = cond if trusted else base       # one or two past episodes are anecdotes, not evidence
        hist_score = None if hist is None else float(np.clip((hist["win_pct"] - 40) / 40, 0, 1))
        w_short = {3: 1.0, 6: 0.8, 9: 0.5, 12: 0.35, 24: 0.2}[months]
        w_long = 1 - w_short
        score = blend([(1.0, hist_score), (w_short * 1.2, trend), (w_short, mom), (w_short * 0.6, rev_score),
                       (w_long * 1.2, biz), (w_long, cash), (w_long, val), (w_long * 0.8, analyst), (w_long * 0.8, earn),
                       (w_long * 0.5, rev_score)])
        lean = "Positive" if score >= 0.62 else "Negative" if score <= 0.42 else "Neutral"
        drivers = []
        if w_short >= 0.5:
            drivers.append("trend up" if trend == 1 else "trend broken" if trend == 0 else "trend mixed")
            if mom is not None:
                drivers.append(f"12-mo momentum {mom12_1:+.0f}%")
        else:
            if g is not None: drivers.append(f"sales {g:+.0f}%/yr")
            if up is not None and months >= 12: drivers.append(f"analysts {up:+.0f}%")
            if pe: drivers.append(f"{pe:.0f}x earnings")
        rows.append(dict(months=months, lean=lean, score=round(score * 100), base=base, similar=cond, similar_label=label,
                         drivers=drivers[:3]))

    # ---------- long-term plan: wider weekly stop, smaller size, same max loss
    wk = close.resample("W-FRI").last()
    ma40w = float(wk.rolling(40).mean().iloc[-1]) if len(wk) >= 40 else sma200
    lt_stop = min(ma40w * 0.95 if ma40w and ma40w < last else last * 0.80, last * 0.88)
    lt_stop = max(lt_stop, last * 0.75)          # never more than 25% away
    stop_pct = (lt_stop / last - 1) * 100
    budget = capital * risk_pct / 100 * size_mult
    shares = int(budget / (last - lt_stop)) if last > lt_stop else 0
    shares = min(shares, int(capital * 0.20 / last))
    t12 = fin.get("target") or (last * (1 + (rows[3]["similar"] or rows[3]["base"] or {"median_pct": 10})["median_pct"] / 100))
    plan = dict(approach="Buy in 3 equal parts over 4–8 weeks (or on dips toward the 200-day); never add after a weekly close below the stop.",
                stop=round(lt_stop, 2), stop_pct=round(stop_pct, 1), stop_rule="Exit on a WEEKLY close below the stop (ignores daily noise).",
                shares=shares, value=round(shares * last, 2), dollar_risk=round(shares * (last - lt_stop), 2),
                target_12m=round(float(t12), 2), target_12m_pct=round((float(t12) / last - 1) * 100, 1),
                review="Re-check every quarter after earnings; the thesis breaks if sales growth or cash flow turn negative.")
    sentiment = dict(
        analyst_consensus=fin.get("rec_key"), analysts=fin.get("analysts"), target_upside_pct=round(up, 1) if up is not None else None,
        revisions_90d=revs, eps_growth_fwd_pct=round(eg, 1) if eg is not None else None,
        institutions_pct=round(fin["inst_pct"] * 100) if fin.get("inst_pct") else None,
        short_float_pct=round(fin["short_float"] * 100, 1) if fin.get("short_float") else None,
        off_high_pct=round((last / hi52 - 1) * 100, 1), five_year_cagr_pct=round(((last / float(close.iloc[-1260])) ** (1 / 5) - 1) * 100, 1)
        if len(close) > 1260 else None,
    )
    twelve = rows[3]
    sim, base12 = twelve.get("similar"), twelve.get("base")
    if sim and sim.get("trusted"):
        hist_txt = (f"After setups like today ({twelve['similar_label']}), it gained {sim['win_pct']}% of the time over a year "
                    f"(typical {sim['median_pct']:+.0f}%).")
    elif base12:
        hist_txt = (f"Over 10 years, holding a year gained {base12['win_pct']}% of the time (typical {base12['median_pct']:+.0f}%)."
                    + (f" Only {sim['independent']} past setup(s) like today: too few to trust." if sim else ""))
    else:
        hist_txt = ""
    if revs.get("down", 0) >= 3 and revs.get("down", 0) > 2 * revs.get("up", 0):
        hist_txt += f" Caution: {revs['down']} analyst downgrades vs {revs['up']} upgrades in 90 days."
    summary = f"{twelve['lean']} over 12 months. " + hist_txt
    return dict(horizons=rows, plan=plan, sentiment=sentiment, summary=summary,
                caveat="History shows base rates, not promises. Similar-setup samples overlap; 'independent' counts them honestly.")
