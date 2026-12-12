"""Generic market scanner, used for US ETFs and India (indices, ETFs, Nifty 50 stocks).

Same honesty and risk rules as the main screener: technicals vs the local benchmark, steadiness
(growth track), all lab strategies, quant, pattern memory, a risk plan in local currency, news tone,
and (for stocks) quarterly financial health. Groups are ranked by "heat" to show where to go.
"""
from __future__ import annotations

import sys
import time

import numpy as np
import pandas as pd
import yfinance as yf

from . import gate as gate_mod
from . import lab, patterns, quant, risk as risk_mod
from .config import DATA, load_config, read_json, stamp, write_json
from .data import about, download, etf_about, frame, short_name
from .indicators import current_phase
from .screener import growth_eligible, technical_score, technicals, trend_quality
from .themes import financials, headline_tone, health_score

# ------------------------------------------------------------------ universes
US_ETFS = {
    "Broad US market": ["SPY", "QQQ", "IWM", "DIA", "VTI", "RSP"],
    "US sectors": ["XLK", "XLV", "XLF", "XLY", "XLC", "XLI", "XLP", "XLE", "XLU", "XLRE", "XLB"],
    "Themes": ["SMH", "SOXX", "IGV", "CIBR", "XBI", "ITA", "PAVE", "URA", "ICLN", "GDX", "COPX", "BOTZ"],
    "Bonds": ["SHY", "IEF", "TLT", "TIP", "LQD", "HYG", "AGG"],
    "Commodities": ["GLD", "SLV", "USO", "UNG", "DBA", "DBC"],
    "International": ["EFA", "EEM", "VGK", "EWJ", "INDA", "FXI", "EWZ", "EWT", "EWY"],
    "Dividend & income": ["SCHD", "VYM", "DVY", "NOBL", "JEPI", "JEPQ"],
    "Factors": ["MTUM", "QUAL", "USMV", "VLUE", "SPLV"],
}
ETF_ROLE = {
    "Broad US market": "the whole market in one ticker", "US sectors": "one slice of the economy",
    "Themes": "a trend: chips, cyber, defense, uranium…", "Bonds": "safety and income; moves with interest rates",
    "Commodities": "gold, oil and raw materials", "International": "markets outside the US",
    "Dividend & income": "steady payers and option-income funds", "Factors": "momentum, quality, low-volatility tilts",
}

INDIA_INDICES = {"^BSESN": "Sensex", "^NSEI": "Nifty 50", "^NSEBANK": "Bank Nifty", "^CNXIT": "Nifty IT",
                 "^INDIAVIX": "India VIX", "INR=X": "USD/INR"}
INDIA_ETFS = ["NIFTYBEES.NS", "BANKBEES.NS", "JUNIORBEES.NS", "ITBEES.NS", "GOLDBEES.NS", "SILVERBEES.NS",
              "MON100.NS", "CPSEETF.NS", "PSUBNKBEES.NS", "PHARMABEES.NS", "MOM100.NS"]
NIFTY50 = ["RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "BHARTIARTL", "INFY", "SBIN", "LT", "ITC", "HINDUNILVR",
           "BAJFINANCE", "KOTAKBANK", "HCLTECH", "AXISBANK", "MARUTI", "SUNPHARMA", "M&M", "ULTRACEMCO", "TITAN", "NTPC",
           "ONGC", "TMPV", "ADANIENT", "ADANIPORTS", "POWERGRID", "BAJAJFINSV", "ASIANPAINT", "WIPRO", "NESTLEIND",
           "COALINDIA", "JSWSTEEL", "TATASTEEL", "GRASIM", "TECHM", "HINDALCO", "EICHERMOT", "CIPLA", "SBILIFE", "HDFCLIFE",
           "DRREDDY", "BAJAJ-AUTO", "BEL", "TRENT", "SHRIRAMFIN", "APOLLOHOSP", "TATACONSUM", "HEROMOTOCO", "INDUSINDBK",
           "JIOFIN", "ETERNAL"]


NIFTY_NEXT50 = ["ABB", "ADANIENSOL", "ADANIGREEN", "ADANIPOWER", "AMBUJACEM", "BAJAJHLDNG", "BANKBARODA", "BHEL", "BOSCHLTD",
                "BPCL", "BRITANNIA", "CANBK", "CHOLAFIN", "DABUR", "DIVISLAB", "DLF", "DMART", "GAIL", "GODREJCP", "HAL", "HAVELLS",
                "HINDZINC", "ICICIGI", "ICICIPRULI", "INDHOTEL", "INDIGO", "IOC", "IRFC", "JINDALSTEL", "JSWENERGY", "LICI", "LODHA",
                "LTIM", "MOTHERSON", "NAUKRI", "PFC", "PIDILITIND", "PNB", "RECLTD", "SHREECEM", "SIEMENS", "SOLARINDS", "TATAPOWER",
                "TORNTPHARM", "TVSMOTOR", "UNIONBANK", "UNITDSPL", "VBL", "VEDL", "ZYDUSLIFE"]


# ------------------------------------------------------------------ helpers
def _etf_info(tk: str) -> dict:
    try:
        i = yf.Ticker(tk).info or {}
    except Exception:
        i = {}
    er = i.get("netExpenseRatio") or i.get("annualReportExpenseRatio")
    if er is not None and er > 0.05:   # some feeds report percent, some fraction
        er = er / 100
    y = i.get("yield") or i.get("dividendYield") or i.get("trailingAnnualDividendYield")
    if y is not None and y > 1:
        y = y / 100
    return dict(name=short_name(i.get("longName") or i.get("shortName") or tk),
                about=etf_about(i.get("longBusinessSummary"), i.get("category"), i.get("longName")),
                expense_pct=round(er * 100, 2) if er is not None else None, yield_pct=round(y * 100, 2) if y else None,
                aum=i.get("totalAssets"), category=i.get("category"), sector=i.get("sector"))


def _gate_for(px: pd.DataFrame, bench: str, vix_sym: str | None, breadth50: float | None, vix_scale: float = 1.0) -> dict:
    b = frame(px, bench)
    v = frame(px, vix_sym) if vix_sym else None
    if b is None or len(b) < 220:
        return gate_mod.evaluate().to_dict()
    c = b["Close"]
    s50 = c.rolling(50).mean()
    vix = float(v["Close"].iloc[-1]) * vix_scale if v is not None and len(v) else None
    return gate_mod.evaluate(spy_last=float(c.iloc[-1]), spy_prev=float(c.iloc[-2]), spy_sma50=float(s50.iloc[-1]),
                             spy_sma200=float(c.rolling(200).mean().iloc[-1]), spy_sma50_slope=float(s50.iloc[-1] - s50.iloc[-21]),
                             vix=vix, breadth50=breadth50).to_dict()


def scan(groups: dict[str, list[str]], *, bench: str, capital: float, kind: str, gate: dict, extra: list[str] = (),
         deep: bool = True, role: dict | None = None) -> tuple[list[dict], list[dict], pd.DataFrame]:
    cfg = load_config()
    R, G = cfg["risk"], cfg["growth_track"]
    mult = gate.get("size_multiplier") or 0.5
    tickers = [t for ts in groups.values() for t in ts]
    group_of = {t: g for g, ts in groups.items() for t in ts}
    px = download(tickers + [bench, *extra], period="10y")
    bc = frame(px, bench)["Close"]
    rows = []
    for tk in tickers:
        df = frame(px, tk)
        if df is None or len(df) < 300:
            continue
        t = technicals(df.tail(320), bc)
        if not t:
            continue
        t["r2_1y"], t["cagr_1y"] = trend_quality(df["Close"], 252)
        t["r2_2y"], t["cagr_2y"] = trend_quality(df["Close"], 504)
        track = "growth" if t["atr_pct"] > R["max_atr_pct"] and growth_eligible(t, G) else "core"
        if kind == "etf":
            info = _etf_info(tk)
            hs, pros, cons = None, [], []
            if info.get("expense_pct") is not None:
                (pros if info["expense_pct"] <= 0.2 else cons if info["expense_pct"] > 0.6 else []).append(
                    f"{'Low' if info['expense_pct'] <= 0.2 else 'High'} cost: {info['expense_pct']}% a year")
            if info.get("yield_pct") and info["yield_pct"] >= 3:
                pros.append(f"Pays {info['yield_pct']:.1f}% a year")
        else:
            info = financials(tk)
            hs, pros, cons = health_score(info)
        if t["price"] > t["sma200"] and t["sma50"] > t["sma200"]:
            pros.insert(0, "In a long-term uptrend")
        if t["rs_vs_spy_6m"] > 5:
            pros.append(f"Beating its market by {t['rs_vs_spy_6m']:.0f}% (6 mo)")
        if (t.get("r2_2y") or 0) >= 0.6 and (t.get("cagr_2y") or 0) > 10:
            pros.append(f"Steady climb: {t['cagr_2y']:.0f}% a year for 2 yrs")
        news = headline_tone(tk) if kind == "stock" else dict(tone="0", score=0, headlines=[], count=0)
        plan = risk_mod.plan(t["price"], t["atr"], t["sma20"], capital, R, size_multiplier=mult, beta=t["beta"], rsi=t["rsi14"],
                             max_dd_6m=t["max_dd_6m_pct"], earnings_date=info.get("earnings_date"), track=track, growth=G)
        r = dict(ticker=tk, group=group_of[tk], kind=kind, track=track, name=info.get("name") or tk, about=info.get("about"),
                 tech=t, info=info, health=hs, pros=pros[:4], cons=cons, news=news, plan=plan,
                 phase=current_phase(df["Close"].tail(504)))
        if deep:
            r["lab"] = lab.evaluate(df, bc)
            r["pattern"] = patterns.forecast(df["Close"])
            r["quant"] = quant.stock_stats(df["Close"], plan["position_value"])
        steady = min(max(((t.get("r2_2y") or 0) - 0.3) * 60, 0), 25)
        votes = (r.get("lab") or {}).get("votes_long", 0) / max((r.get("lab") or {}).get("votes_total", 1), 1) * 15
        base = 0.55 * r["tech_score"] if "tech_score" in r else 0.55 * technical_score(t)
        quality = (hs - 50) * 0.3 if hs is not None else (5 if (info.get("expense_pct") or 1) <= 0.2 else 0)
        news_adj = {"+": 3, "0": 0, "−": -4}[news["tone"]]
        r["score"] = round(base + steady + votes + quality + news_adj - 2 * max(0, plan["risk_factor"] - 6), 1)
        flags = list(cons)
        if plan.get("earnings_flag"): flags.append(plan["earnings_flag"])
        if t["price"] < t["sma200"]: flags.append("below its 200-day trend")
        if t["rsi14"] > 75: flags.append("overheated short-term")
        if track == "growth": flags.append("growth track: wide stop, small size")
        r["flags"] = flags
        rows.append(r)
        time.sleep(0.05)
    out_groups = []
    for g in groups:
        gg = [r for r in rows if r["group"] == g]
        if not gg:
            continue
        mom = float(np.mean([r["tech"]["rs_vs_spy_3m"] for r in gg]))
        above = float(np.mean([r["tech"]["price"] > r["tech"]["sma50"] for r in gg]) * 100)
        heat = 0.6 * np.clip(mom, -30, 30) / 30 * 50 + 0.4 * (above - 50)
        out_groups.append(dict(group=g, role=(role or {}).get(g, ""), names=len(gg), vs_bench_3m=round(mom, 1),
                               above_50d_pct=round(above), heat=round(float(heat), 1),
                               leader=max(gg, key=lambda r: r["score"])["ticker"]))
    out_groups.sort(key=lambda x: x["heat"], reverse=True)
    for g in out_groups:
        g["call"] = "Overweight" if g["heat"] >= 8 else "Underweight" if g["heat"] <= -8 else "Neutral"
    rows.sort(key=lambda r: r["score"], reverse=True)
    return rows, out_groups, px


# ------------------------------------------------------------------ US ETFs
def run_etfs(deep: bool = True) -> dict:
    cfg = load_config()
    gate = (read_json(DATA / "candidates_latest.json", {}) or {}).get("gate", {})
    print("[etf] scanning US ETFs…", file=sys.stderr)
    rows, groups, _ = scan(US_ETFS, bench="SPY", capital=cfg["capital_usd"], kind="etf", gate=gate, deep=deep, role=ETF_ROLE)
    out = dict(generated_at=stamp(), gate=gate, currency="$", groups=groups, ranked=rows)
    write_json(DATA / "etfs.json", out)
    return out


# ------------------------------------------------------------------ India
def run_india(deep: bool = True) -> dict:
    cfg = load_config()
    print("[india] scanning Nifty 50, Indian ETFs and indices…", file=sys.stderr)
    px_idx = download(list(INDIA_INDICES) + ["^NSEI"], period="2y", max_age_min=60)
    fx = frame(px_idx, "INR=X")
    usdinr = float(fx["Close"].iloc[-1]) if fx is not None and len(fx) else 85.0
    cap_inr = (cfg.get("india") or {}).get("capital_inr") or round(cfg["capital_usd"] * usdinr, -3)
    stocks = [f"{s}.NS" for s in NIFTY50 + NIFTY_NEXT50]
    # breadth + gate first (fail closed), then the full scan with that gate
    px_b = download(stocks + ["^NSEI", "^INDIAVIX"], period="2y", max_age_min=120)
    above = [float(frame(px_b, s)["Close"].iloc[-1] > frame(px_b, s)["Close"].rolling(50).mean().iloc[-1])
             for s in stocks if frame(px_b, s) is not None and len(frame(px_b, s)) > 60]
    breadth = round(sum(above) / len(above) * 100, 1) if above else None
    # India VIX runs ~25% higher than US VIX at similar stress; scale so the same thresholds apply
    gate = _gate_for(px_b, "^NSEI", "^INDIAVIX", breadth, vix_scale=0.8)
    gate["reasons"] = [r.replace("S&P", "Nifty").replace("VIX", "India VIX") for r in gate.get("reasons", [])]
    rows_s, _, _ = scan({"Nifty 100 stocks": stocks}, bench="^NSEI", capital=cap_inr, kind="stock", gate=gate, deep=deep)
    rows_e, _, _ = scan({"Indian ETFs": INDIA_ETFS}, bench="^NSEI", capital=cap_inr, kind="etf", gate=gate, deep=deep)
    # sector groups from company info, for the "where to go" view
    sectors: dict[str, list] = {}
    for r in rows_s:
        sectors.setdefault(r["info"].get("sector") or "Other", []).append(r)
    groups = []
    for s, gg in sectors.items():
        mom = float(np.mean([r["tech"]["rs_vs_spy_3m"] for r in gg]))
        up = float(np.mean([r["tech"]["price"] > r["tech"]["sma50"] for r in gg]) * 100)
        heat = 0.6 * np.clip(mom, -30, 30) / 30 * 50 + 0.4 * (up - 50)
        groups.append(dict(group=s, names=len(gg), vs_bench_3m=round(mom, 1), above_50d_pct=round(up), heat=round(float(heat), 1),
                           leader=max(gg, key=lambda r: r["score"])["ticker"],
                           call="Overweight" if heat >= 8 else "Underweight" if heat <= -8 else "Neutral"))
    groups.sort(key=lambda g: g["heat"], reverse=True)
    for r in rows_s:
        r["group"] = r["info"].get("sector") or "Other"
    indices = []
    for sym, name in INDIA_INDICES.items():
        d = frame(px_idx, sym)
        if d is None or len(d) < 30:
            continue
        c = d["Close"]
        indices.append(dict(symbol=sym, name=name, last=round(float(c.iloc[-1]), 2), d1=round(float(c.iloc[-1] / c.iloc[-2] - 1) * 100, 2),
                            m1=round(float(c.iloc[-1] / c.iloc[-22] - 1) * 100, 1), y1=round(float(c.iloc[-1] / c.iloc[0] - 1) * 100, 1)
                            if len(c) > 240 else None, above_200d=bool(len(c) > 200 and c.iloc[-1] > c.rolling(200).mean().iloc[-1]),
                            spark=[round(float(x), 2) for x in c.tail(120)]))
    out = dict(generated_at=stamp(), gate=gate, currency="₹", capital_inr=cap_inr, usdinr=round(usdinr, 2), breadth50=breadth,
               indices=indices, groups=groups, ranked=rows_s, etfs=rows_e,
               hours_pt="Mon–Fri 7:45 PM – 2:00 AM PT (9:15 AM – 3:30 PM IST)")
    write_json(DATA / "india.json", out)
    # full deep dives (strategies, edge test, proven factors, horizons, verdicts) for the best names
    try:
        from . import dossier
        top = [r["ticker"] for r in rows_s[:12]] + [r["ticker"] for r in rows_e[:4]]
        pxd = download(top + ["^NSEI"], period="10y")
        bench = frame(pxd, "^NSEI")["Close"]
        cfg_inr = dict(cfg, capital_usd=cap_inr)
        ds = []
        for tk in top:
            try:
                d = dossier.build_one(tk, pxd, bench, cfg_inr, gate, None, "India ETF" if tk in INDIA_ETFS else "India")
                if d:
                    d["currency"] = "₹"
                    ds.append(dossier.relabel(d))
            except Exception as e:
                print(f"[india] dossier {tk} failed: {e}", file=sys.stderr)
        write_json(DATA / "dossiers_india.json", dict(generated_at=stamp(), dossiers=ds))
    except Exception as e:
        print(f"[india] dossiers failed: {e}", file=sys.stderr)
    return out


def print_table(out: dict, title: str) -> None:
    g = out.get("gate", {})
    print(f"{title} · gate {g.get('state')} (size ×{g.get('size_multiplier')}) · {'; '.join(g.get('reasons', []))[:100]}")
    for x in out["groups"][:10]:
        print(f"  {x['call']:11} {x['group'][:30]:30} heat {x['heat']:>6}  vs bench 3m {x['vs_bench_3m']:+.1f}%  leader {x['leader']}")
    for i, r in enumerate(out["ranked"][:12], 1):
        lb = r.get("lab") or {}
        print(f"{i:>2} {r['ticker']:14} {(r['name'] or '')[:26]:26} {r['score']:>5}  {r['track']:6} votes {lb.get('votes_long')}/{lb.get('votes_total')}"
              f"  {'; '.join(r['flags'])[:50]}")
