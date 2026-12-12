#!/usr/bin/env python3
"""Dividend income engine: ranks S&P 500 dividend payers by a confidence score
that balances YIELD against SAFETY (will the dividend keep coming and growing?).

Score (0-100) =  yield (sweet spot 3-7%, traps above ~9% penalised)     25
               + safety: earnings payout, FCF payout, leverage            35
               + reliability: no cuts in 10y, growth streak, 5y CAGR      25
               + price health: trend, drawdown, volatility                15
Yield-trap guard: yield far above its own 5y average or price down >25% in a year.
Output: ~/.bearproof/data/dividends_latest.json
"""
from __future__ import annotations

import math
import sys
import time
from datetime import datetime

import numpy as np
import pandas as pd
import yfinance as yf

from .config import DATA, PT, load_config, read_json, stamp, write_json
from .data import about, short_name, download, frame, load_universe
from .indicators import atr

OUT = DATA / "dividends_latest.json"
PASS_THROUGH = {"Real Estate", "Utilities"}  # REITs/utilities: judge on FCF/FFO, not EPS payout


def annual_divs(div: pd.Series) -> pd.Series:
    div = div[div > 0]
    if div.empty:
        return div
    yearly = div.groupby(div.index.year).sum()
    return yearly[yearly.index < datetime.now().year]  # complete years only


def history_stats(div: pd.Series, cut_threshold: float = 0.05) -> dict:
    """cut_threshold: a calendar-year drop bigger than this counts as a cut. US payers are steady (5%);
    Indian companies pay irregular interim/final/special dividends, so only a >25% drop is a real cut there."""
    y = annual_divs(div)
    if len(y) < 3:
        return dict(years=len(y), cuts_10y=None, streak=0, cagr5=None)
    last10 = y.tail(11)
    cuts = int(((last10.pct_change() < -cut_threshold)).sum())  # >5% drop in a calendar year
    streak = 0
    for a, b in zip(y.values[::-1][1:], y.values[::-1][:-1]):
        if b >= a * 0.999:
            streak += 1
        else:
            break
    cagr5 = (y.iloc[-1] / y.iloc[-6]) ** (1 / 5) - 1 if len(y) >= 6 and y.iloc[-6] > 0 else None
    return dict(years=len(y), cuts_10y=cuts, streak=streak, cagr5=round(cagr5 * 100, 1) if cagr5 is not None else None)


def deep(tk: str) -> dict:
    t = yf.Ticker(tk)
    try:
        info = t.info or {}
    except Exception:
        info = {}
    fcf_payout = None
    try:
        cf = t.cashflow
        fcf = cf.loc["Free Cash Flow"].iloc[0]
        paid = abs(cf.loc["Cash Dividends Paid"].iloc[0])
        fcf_payout = round(paid / fcf * 100, 1) if fcf and fcf > 0 else 999.0
    except Exception:
        pass
    ex = info.get("exDividendDate")
    return dict(
        payout_eps=round(info["payoutRatio"] * 100, 1) if info.get("payoutRatio") is not None else None,
        payout_fcf=fcf_payout, debt_to_equity=info.get("debtToEquity"),
        avg_yield_5y=info.get("fiveYearAvgDividendYield"),
        ex_div_date=datetime.fromtimestamp(ex, PT).date().isoformat() if isinstance(ex, (int, float)) else None,
        rev_growth=round(info["revenueGrowth"] * 100, 1) if info.get("revenueGrowth") is not None else None,
        fwd_pe=info.get("forwardPE"), analyst_target=info.get("targetMeanPrice"), sector=info.get("sector"),
        name=short_name(info.get("longName") or info.get("shortName")), about=about(info.get("longBusinessSummary")),
    )


def score(r: dict) -> tuple[float, list[str], list[str]]:
    pros, cons = [], []
    y = r["yield"]
    # 1) yield, 25 pts: ramps to 25 at 6%, flat to 7.5%, decays after (trap territory)
    ys = 25 * min(y, 6) / 6 if y <= 7.5 else max(0, 25 - (y - 7.5) * 6)
    if y >= 4: pros.append(f"yield {y:.1f}%")
    if y > 9: cons.append(f"yield {y:.1f}% looks like a trap")

    # 2) safety, 35 pts
    ss = 35.0
    pe, pf = r.get("payout_eps"), r.get("payout_fcf")
    pass_through = r["sector"] in PASS_THROUGH
    if not pass_through and pe is not None:
        if pe > 100: ss -= 15; cons.append(f"pays out {pe:.0f}% of earnings")
        elif pe > 75: ss -= 7; cons.append(f"payout {pe:.0f}% of earnings (high)")
        elif pe < 60: pros.append(f"payout only {pe:.0f}% of earnings")
    if pf is not None:
        if pf > 120: ss -= 15; cons.append("dividend not covered by free cash flow" if pf < 999 else "negative free cash flow")
        elif pf > 90 and not pass_through: ss -= 7; cons.append(f"uses {pf:.0f}% of free cash flow")
        elif pf < 70: pros.append(f"covered {100/pf:.1f}x by free cash flow" if pf > 0 else "covered by FCF")
    de = r.get("debt_to_equity")
    if de is not None and de > (300 if pass_through else 200):
        ss -= 6; cons.append(f"high debt (D/E {de:.0f}%)")

    # 3) reliability, 25 pts
    rs = 0.0
    cuts, streak, cagr = r.get("cuts_10y"), r.get("streak", 0), r.get("cagr5")
    if cuts == 0: rs += 10
    elif cuts: cons.append(f"cut dividend {cuts}x in 10 yrs")
    rs += min(streak, 25) / 25 * 10
    if streak >= 10: pros.append(f"{'10+' if streak >= r.get('years', 99) - 1 else streak} straight years without a cut-back")
    if cagr is not None:
        rs += float(np.clip(cagr, 0, 10)) / 10 * 5
        if cagr >= 6: pros.append(f"dividend growing {cagr:.0f}%/yr")
        if cagr < 0: cons.append("dividend shrank over 5 yrs")

    # 4) price health, 15 pts
    ph = 15.0
    if r["price"] < r["sma200"]: ph -= 6; cons.append("below 200-day average")
    if r["r12m"] < -25: ph -= 6; cons.append(f"price down {r['r12m']:.0f}% in a year")
    ph -= max(0, r["atr_pct"] - 2.5) * 3

    # yield-trap guard
    avg5 = r.get("avg_yield_5y")
    if avg5 and y > avg5 * 1.6 and r["r12m"] < -15:
        ss -= 10; cons.append(f"yield {y:.1f}% vs 5y avg {avg5:.1f}%: market doubts it")

    total = ys + max(0, ss) + rs + max(0, ph)
    return round(float(np.clip(total, 0, 100)), 1), pros, cons


def run(market: str = "us") -> dict:
    CFG = load_config()
    RISK = CFG["risk"]
    MIN_YIELD, DEEP_N, TOP_N = (CFG["dividends"][k] for k in ("min_yield_pct", "deep_check", "top"))
    if market == "india":
        from .markets import NIFTY50, NIFTY_NEXT50
        tickers = [f"{s}.NS" for s in NIFTY50 + NIFTY_NEXT50]
        meta = {t: dict(name=t.replace(".NS", ""), sector="Other") for t in tickers}
        MIN_YIELD = 1.8   # Indian yields run lower; 1.8%+ is genuinely high there
        cap_inr = (read_json(DATA / "india.json", {}) or {}).get("capital_inr")
        CFG = dict(CFG, capital_usd=cap_inr or CFG["capital_usd"] * 92)
    else:
        uni = load_universe(CFG.get("extra_tickers"))
        tickers = uni.ticker.tolist()
        meta = uni.set_index("ticker").to_dict("index")
    print(f"[div] downloading 11y price+dividend history for {len(tickers)}…", file=sys.stderr)
    px = download(tickers, period="11y", actions=True, adjust=False, max_age_min=720)
    base = []
    for tk in tickers:
        df = frame(px, tk)
        if df is None:
            continue
        if len(df) < 260:
            continue
        c = df["Close"]
        last = float(c.iloc[-1])
        div = df["Dividends"].fillna(0)
        ttm = float(div[div.index >= div.index[-1] - pd.Timedelta(days=365)].sum())
        yld = ttm / last * 100 if last else 0
        if yld < MIN_YIELD:
            continue
        h = history_stats(div, 0.25 if market == "india" else 0.05)
        base.append(dict(ticker=tk, name=meta[tk]["name"], sector=meta[tk]["sector"], price=round(last, 2),
                         yield_=round(yld, 2), div_ttm=round(ttm, 3), sma200=round(float(c.rolling(200).mean().iloc[-1]), 2),
                         r12m=round((last / float(c.iloc[-253]) - 1) * 100, 1),
                         atr=round(atr(df.tail(60)), 2), **h))
    for b in base:
        b["yield"] = b.pop("yield_")
        b["atr_pct"] = round(b["atr"] / b["price"] * 100, 2)
    # pre-rank on yield x reliability so the expensive deep fetch goes to plausible names
    base.sort(key=lambda b: b["yield"] * (1 + min(b["streak"], 20) / 20) * (0.5 if (b["cuts_10y"] or 0) > 1 else 1), reverse=True)
    pool = base[:DEEP_N]
    print(f"[div] {len(base)} pay ≥{MIN_YIELD}%; deep-checking {len(pool)}…", file=sys.stderr)

    cap = CFG["capital_usd"]
    for r in pool:
        info = deep(r["ticker"])
        r.update({k: v for k, v in info.items() if k != "name" or v})
        if market == "india" and info.get("sector"):
            r["sector"] = info["sector"]
        r["score"], r["pros"], r["cons"] = score(r)
        # long-hold risk plan: same capital rules, wider ATR multiple, hard 8% cap
        stop_dist = min(max(2.5 * r["atr"], r["price"] * 0.05), r["price"] * RISK["max_stop_distance_pct"] / 100)
        r["stop"] = round(r["price"] - stop_dist, 2)
        risk_dollars = cap * RISK["risk_per_trade_pct"] / 100
        shares = min(math.floor(risk_dollars / stop_dist), math.floor(cap * RISK["max_position_pct"] / 100 / r["price"]))
        r["shares"] = max(shares, 0)
        r["annual_income"] = round(r["shares"] * r["div_ttm"], 2)
        r["income_per_1000"] = round(1000 * r["yield"] / 100, 2)
        r["confidence"] = "High" if r["score"] >= 75 and r.get("cuts_10y") == 0 and not any("trap" in c or "not covered" in c for c in r["cons"]) \
            else "Medium" if r["score"] >= 60 else "Low"
        time.sleep(0.15)

    pool.sort(key=lambda r: r["score"], reverse=True)
    ranked, per = [], {}
    for r in pool:  # diversity: max 4 per sector
        if per.get(r["sector"], 0) >= 4:
            continue
        per[r["sector"]] = per.get(r["sector"], 0) + 1
        ranked.append(r)
        if len(ranked) >= TOP_N:
            break
    out = dict(generated_at=stamp(), market=market, currency="₹" if market == "india" else "$", universe=len(tickers),
               payers_over_min=len(base), min_yield=MIN_YIELD, ranked=ranked)
    write_json(OUT if market == "us" else DATA / "dividends_india.json", out)
    return out


def print_table(out: dict) -> None:
    ranked = out["ranked"]

    print(f"{'#':>2} {'TICK':6} {'SECTOR':22} {'SCORE':>5} {'CONF':6} {'YIELD':>6} {'PAYOUT':>7} {'FCF%':>6} {'STREAK':>6} {'CUTS':>4}")
    for i, r in enumerate(ranked, 1):
        print(f"{i:>2} {r['ticker']:6} {r['sector'][:22]:22} {r['score']:>5} {r['confidence']:6} {r['yield']:>5}% "
              f"{str(r.get('payout_eps')):>7} {str(r.get('payout_fcf')):>6} {r['streak']:>6} {str(r['cuts_10y']):>4}")
