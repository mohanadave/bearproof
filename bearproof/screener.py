"""Daily deterministic scan: all S&P 500 sectors -> ~15 candidates with every number the
agents need (technicals, fundamentals, risk plan, quant stats, phase, pattern memory, lab).
The LLM never invents these numbers; it attacks them."""
from __future__ import annotations

import sys
import time

import numpy as np
import pandas as pd
import yfinance as yf

from . import gate as gate_mod
from . import lab, patterns, quant, risk as risk_mod
from .config import DATA, load_config, read_json, stamp, write_json
from .data import about, short_name, download, frame, load_universe
from .indicators import atr, current_phase, macd_hist, pct, rsi

SECTOR_ETF = {
    "Information Technology": "XLK", "Health Care": "XLV", "Financials": "XLF",
    "Consumer Discretionary": "XLY", "Communication Services": "XLC", "Industrials": "XLI",
    "Consumer Staples": "XLP", "Energy": "XLE", "Utilities": "XLU", "Real Estate": "XLRE", "Materials": "XLB",
}


def technicals(df: pd.DataFrame, spy: pd.Series) -> dict | None:
    df = df.dropna()
    if len(df) < 260:
        return None
    c = df["Close"]
    last = float(c.iloc[-1])
    sma20, sma50, sma200 = (float(c.rolling(n).mean().iloc[-1]) for n in (20, 50, 200))
    a = atr(df)
    vol20, vol50 = float(df["Volume"].tail(20).mean()), float(df["Volume"].tail(50).mean())
    spy_al = spy.reindex(c.index).ffill()
    rets = c.pct_change().tail(252)
    spy_rets = spy_al.pct_change().tail(252)
    ret = {k: round(pct(last, float(c.iloc[-n])), 1) for k, n in (("r1m", 21), ("r3m", 63), ("r6m", 126))}
    worst10 = float((c / c.shift(10) - 1).tail(1260).min() * 100)
    return dict(
        price=round(last, 2), sma20=round(sma20, 2), sma50=round(sma50, 2), sma200=round(sma200, 2),
        sma50_slope_pct=round(pct(sma50, float(c.rolling(50).mean().iloc[-21])), 2),
        atr=round(a, 2), atr_pct=round(a / last * 100, 2), rsi14=round(rsi(c), 1), macd_hist=round(macd_hist(c), 3),
        vol_ratio_20_50=round(vol20 / vol50, 2) if vol50 else None, avg_dollar_vol=round(vol20 * last),
        off_52w_high_pct=round(pct(last, float(c.tail(252).max())), 1),
        rs_vs_spy_3m=round(ret["r3m"] - pct(float(spy_al.iloc[-1]), float(spy_al.iloc[-63])), 1),
        rs_vs_spy_6m=round(ret["r6m"] - pct(float(spy_al.iloc[-1]), float(spy_al.iloc[-126])), 1),
        max_dd_6m_pct=round(float(((c.tail(126) / c.tail(126).cummax()) - 1).min() * 100), 1),
        worst_10d_drop_5y_pct=round(worst10, 1),  # real tail, because normal-curve VaR understates crashes
        beta=round(float(rets.cov(spy_rets) / spy_rets.var()), 2) if spy_rets.var() else 1.0,
        swing_low_20=round(float(df["Low"].tail(20).min()), 2),
        above_50d=last > sma50, spark=[round(float(x), 2) for x in c.tail(90)], **ret,
    )


def trend_quality(close: pd.Series, days: int) -> tuple[float | None, float | None]:
    """R² and annualised growth of a straight line through log price: how STEADY the climb has been."""
    c = close.dropna().tail(days)
    if len(c) < days * 0.9:
        return None, None
    y = np.log(c.values)
    x = np.arange(len(y))
    slope, icpt = np.polyfit(x, y, 1)
    fit = slope * x + icpt
    r2 = 1 - ((y - fit) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    return round(float(r2), 2), round(float((np.exp(slope * 252) - 1) * 100), 1)


def growth_eligible(t: dict, G: dict) -> bool:
    return (t.get("r2_2y") or 0) >= G["min_r2_2y"] and (t.get("cagr_2y") or 0) >= G["min_cagr_2y_pct"] \
        and t["atr_pct"] <= G["max_atr_pct"]


def technical_score(t: dict) -> float:
    s = 0.0
    s += 15 if t["price"] > t["sma200"] else 0
    s += 10 if t["sma50"] > t["sma200"] else 0
    s += 8 if t["price"] > t["sma50"] else 0
    s += 7 if t["sma50_slope_pct"] > 0 else 0
    s += np.clip(t["rs_vs_spy_6m"], -20, 40) / 40 * 15
    s += np.clip(t["rs_vs_spy_3m"], -15, 25) / 25 * 10
    r = t["rsi14"]
    s += 10 if 45 <= r <= 65 else 5 if 40 <= r <= 70 else -5 if r > 75 else 0
    s += 5 if t["macd_hist"] > 0 else 0
    s += 5 if (t["vol_ratio_20_50"] or 0) >= 1.0 else 0
    s += 5 if -12 <= t["off_52w_high_pct"] <= -2 else 2 if t["off_52w_high_pct"] > -2 else 0
    steady = (t.get("r2_2y") or 0) >= 0.6 and (t.get("cagr_2y") or 0) > 15
    s -= max(0, t["atr_pct"] - 3) * (1.5 if steady else 4)   # a steady compounder's daily noise matters less
    s -= max(0, -t["max_dd_6m_pct"] - 25) * (0.25 if steady else 0.5)
    if steady:
        s += (t["r2_2y"] - 0.6) * 25 + min(t["cagr_2y"], 60) / 60 * 8
    return round(float(np.clip(s, 0, 100)), 1)


FUND_KEYS = ["trailingPE", "forwardPE", "pegRatio", "priceToSalesTrailing12Months", "revenueGrowth", "earningsGrowth",
             "profitMargins", "operatingMargins", "grossMargins", "returnOnEquity", "debtToEquity", "currentRatio",
             "freeCashflow", "operatingCashflow", "marketCap", "recommendationMean", "numberOfAnalystOpinions",
             "targetMeanPrice", "shortPercentOfFloat", "heldPercentInstitutions", "dividendYield"]


def fundamentals(tk: str) -> dict:
    t = yf.Ticker(tk)
    try:
        info = t.info or {}
    except Exception:
        info = {}
    f = {k: info.get(k) for k in FUND_KEYS}
    f["long_name"] = info.get("longName") or info.get("shortName")
    f["about"] = about(info.get("longBusinessSummary"))
    f["earnings_date"] = None
    try:
        cal = t.calendar
        ed = cal.get("Earnings Date") if isinstance(cal, dict) else None
        if ed:
            f["earnings_date"] = str(ed[0])
    except Exception:
        pass
    return f


def fundamental_score(f: dict, price: float) -> tuple[float, list[str]]:
    s, flags = 50.0, []
    g = f.get("revenueGrowth")
    if g is not None:
        s += np.clip(g * 100, -20, 30) * 0.6
        if g < -0.02: flags.append(f"revenue shrinking {g*100:.0f}% y/y")
    eg = f.get("earningsGrowth")
    if eg is not None:
        s += np.clip(eg * 100, -30, 40) * 0.3
        if eg < -0.1: flags.append(f"earnings down {eg*100:.0f}% y/y")
    pm = f.get("profitMargins")
    if pm is not None:
        s += np.clip(pm * 100, -10, 30) * 0.4
        if pm < 0: flags.append("unprofitable")
    roe = f.get("returnOnEquity")
    if roe is not None:
        s += np.clip(roe * 100, -10, 35) * 0.2
    de = f.get("debtToEquity")
    if de is not None and de > 200:
        s -= 8; flags.append(f"high leverage D/E {de:.0f}%")
    fcf = f.get("freeCashflow")
    if fcf is not None and fcf < 0:
        s -= 8; flags.append("negative free cash flow")
    fpe = f.get("forwardPE")
    if fpe is not None:
        if fpe <= 0: s -= 5
        elif fpe > 45: s -= 8; flags.append(f"rich valuation fwd P/E {fpe:.0f}")
        elif fpe < 20: s += 5
    rm = f.get("recommendationMean")
    if rm is not None:
        s += (3 - rm) * 4
    tgt = f.get("targetMeanPrice")
    if tgt and price:
        up = (tgt / price - 1) * 100
        s += np.clip(up, -15, 30) * 0.3
        if up < 0: flags.append(f"above analyst mean target ({up:.0f}%)")
    sp = f.get("shortPercentOfFloat")
    if sp and sp > 0.10:
        flags.append(f"high short interest {sp*100:.0f}% of float")
    return round(float(np.clip(s, 0, 100)), 1), flags


def market_gate(px: pd.DataFrame, breadth50: float, breadth200: float) -> gate_mod.Gate:
    spy = frame(px, "SPY")
    vix = frame(px, "^VIX")
    vix3 = frame(px, "^VIX3M")
    if spy is None or vix is None or len(spy) < 220:
        return gate_mod.evaluate()
    c = spy["Close"]
    s50 = c.rolling(50).mean()
    return gate_mod.evaluate(
        spy_last=float(c.iloc[-1]), spy_prev=float(c.iloc[-2]), spy_sma50=float(s50.iloc[-1]),
        spy_sma200=float(c.rolling(200).mean().iloc[-1]), spy_sma50_slope=float(s50.iloc[-1] - s50.iloc[-21]),
        vix=float(vix["Close"].iloc[-1]), vix3m=float(vix3["Close"].iloc[-1]) if vix3 is not None else None,
        breadth50=breadth50, breadth200=breadth200)


def run(limit: int | None = None, tickers: list[str] | None = None, deep: bool = True) -> dict:
    cfg = load_config()
    R, S, G, cap = cfg["risk"], cfg["screen"], cfg["growth_track"], cfg["capital_usd"]
    uni = load_universe(cfg.get("extra_tickers"))
    if tickers:
        uni = uni[uni.ticker.isin([t.upper() for t in tickers])]
    if limit:
        uni = uni.head(limit)
    names = uni.ticker.tolist()
    print(f"[screen] downloading {len(names)} tickers + benchmarks…", file=sys.stderr)
    px = download(names + ["SPY", "^VIX", "^VIX3M", *SECTOR_ETF.values()], period="10y")
    spy = frame(px, "SPY")["Close"]

    rows, above50, above200, counted = [], 0, 0, 0
    meta = uni.set_index("ticker").to_dict("index")
    for tk in names:
        df = frame(px, tk)
        if df is None:
            continue
        t = technicals(df.tail(320), spy)
        if not t:
            continue
        t["r2_1y"], t["cagr_1y"] = trend_quality(df["Close"], 252)
        t["r2_2y"], t["cagr_2y"] = trend_quality(df["Close"], 504)
        counted += 1
        above50 += t["price"] > t["sma50"]
        above200 += t["price"] > t["sma200"]
        if t["price"] < S["min_price"] or t["avg_dollar_vol"] < S["min_avg_dollar_volume"]:
            continue
        track = "core"
        if t["atr_pct"] > R["max_atr_pct"]:
            if not growth_eligible(t, G):
                continue   # jumpy AND not a steady compounder: skip
            track = "growth"
        rows.append(dict(ticker=tk, name=meta[tk].get("name"), sector=meta[tk].get("sector"), tech=t, track=track,
                         tech_score=technical_score(t), phase=current_phase(df["Close"].tail(504))))
    breadth50 = round(above50 / counted * 100, 1) if counted else None
    breadth200 = round(above200 / counted * 100, 1) if counted else None
    g = market_gate(px, breadth50, breadth200)
    g = gate_mod.Gate(**{k: v for k, v in gate_mod.apply_mode(g.to_dict(), cfg.get("gate_mode")).items()
                        if k in gate_mod.Gate.__dataclass_fields__})

    sectors = {}
    for name, etf in SECTOR_ETF.items():
        d = frame(px, etf)
        if d is None:
            continue
        c = d["Close"]
        sectors[name] = dict(etf=etf, r1m=round(pct(c.iloc[-1], c.iloc[-21]), 1), r3m=round(pct(c.iloc[-1], c.iloc[-63]), 1),
                             above_200d=bool(c.iloc[-1] > c.rolling(200).mean().iloc[-1]))
    macro = read_json(DATA / "macro_latest.json", {}) or {}
    world = read_json(DATA / "world_latest.json", {}) or {}
    tilt = dict(macro.get("sector_tilt", {}))
    for k, v in (world.get("tilt_overrides") or {}).items():
        tilt[k] = v

    rows.sort(key=lambda r: r["tech_score"], reverse=True)
    short, per = [], {}
    for r in rows:
        if per.get(r["sector"], 0) >= 8:
            continue
        per[r["sector"]] = per.get(r["sector"], 0) + 1
        short.append(r)
        if len(short) >= S["technical_shortlist"]:
            break

    print(f"[screen] {len(rows)} passed filters, gate {g.state}; fundamentals for {len(short)}…", file=sys.stderr)
    for r in short:
        t = r["tech"]
        f = fundamentals(r["ticker"])
        fs, flags = fundamental_score(f, t["price"])
        r["fund"], r["fund_score"], r["red_flags"] = f, fs, flags
        r["name"] = short_name(f.get("long_name") or r.get("name"))
        r["about"] = f.get("about") or r.get("industry", "")
        r["plan"] = risk_mod.plan(t["price"], t["atr"], t["sma20"], cap, R, size_multiplier=g.size_multiplier or 0.5,
                                  beta=t["beta"], rsi=t["rsi14"], max_dd_6m=t["max_dd_6m_pct"],
                                  earnings_date=f.get("earnings_date"), debt_to_equity=f.get("debtToEquity"),
                                  track=r["track"], growth=G)
        sec = sectors.get(r["sector"], {})
        bonus = (5 if sec.get("above_200d") else -5) + 3 * tilt.get(r["sector"], 0)
        r["composite"] = round(0.5 * r["tech_score"] + 0.4 * fs + bonus - 2 * max(0, r["plan"]["risk_factor"] - 6), 1)
        if t["rsi14"] > 75: flags.append(f"overbought RSI {t['rsi14']}")
        if t["price"] < t["sma200"]: flags.append("below 200-day MA")
        if r["plan"]["earnings_flag"]: flags.append(r["plan"]["earnings_flag"])
        if r["plan"]["shares"] == 0: flags.append("too pricey per share for the risk budget")
        if r["track"] == "growth":
            flags.append(f"growth track: wide {abs(r['plan']['stop_pct'])}% stop, small size")
        time.sleep(0.15)

    short.sort(key=lambda r: r["composite"], reverse=True)
    final, per = [], {}
    for r in short:
        if per.get(r["sector"], 0) >= 3:
            continue
        per[r["sector"]] = per.get(r["sector"], 0) + 1
        final.append(r)
        if len(final) >= S["final_candidates"]:
            break

    if deep:
        print(f"[screen] quant + pattern memory + strategy lab for {len(final)} finalists…", file=sys.stderr)
        for r in final:
            df = frame(px, r["ticker"])
            r["quant"] = quant.stock_stats(df["Close"], r["plan"]["position_value"])
            r["pattern"] = patterns.forecast(df["Close"])
            r["lab"] = lab.evaluate(df, spy)
            if r["quant"].get("psr") is not None and r["quant"]["psr"] < 0.8:
                r["red_flags"].append(f"momentum may be luck (PSR {r['quant']['psr']})")

    out = dict(generated_at=stamp(), capital_usd=cap, risk_rules=R, gate=g.to_dict(),
               breadth=dict(above_50d_pct=breadth50, above_200d_pct=breadth200, counted=counted),
               sectors=sectors, sector_tilt=tilt, universe_size=len(names), passed_filters=len(rows),
               luck_check=quant.luck_check(len(names)), candidates=final,
               bench=[{k: r[k] for k in ("ticker", "sector", "composite")} for r in short])
    write_json(DATA / "candidates_latest.json", out)
    write_json(DATA / f"candidates_{out['generated_at'][:10]}.json", out)
    return out


def print_table(out: dict) -> None:
    g = out["gate"]
    print(f"Gate: {g['state']} (size ×{g['size_multiplier']}, max {g['max_new_buys']} new buys) · "
          f"breadth {out['breadth']['above_50d_pct']}% > 50d · {'; '.join(g['reasons'])}")
    print(f"{'#':>2} {'TICK':6} {'SECTOR':22} {'COMP':>5} {'RISK':>4} {'ENTRY':>8} {'STOP':>8} {'T1':>8} {'VOTES':>5}  VERDICT / FLAGS")
    for i, r in enumerate(out["candidates"], 1):
        p, lb = r["plan"], r.get("lab") or {}
        votes = f"{lb.get('votes_long', '-')}/{lb.get('votes_total', '-')}"
        print(f"{i:>2} {r['ticker']:6} {str(r['sector'])[:22]:22} {r['composite']:>5} {p['risk_factor']:>4} {p['entry']:>8} "
              f"{p['stop_loss']:>8} {p['target1']:>8} {votes:>5}  {'; '.join(r['red_flags'])[:70]}")
