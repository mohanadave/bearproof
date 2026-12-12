"""AI & Tech radar: the whole AI build-out, layer by layer.

For ~50 companies across chips, chip equipment, data-center hardware, power, cloud/AI platforms and AI
software it computes: trend + pattern + strategy-lab signals, quarterly financial health (sales growth and
acceleration, margins, cash flow, net cash), simple headline tone, and a risk plan. It then ranks the
LAYERS by momentum and fundamentals to answer "where in AI is the money going?".

Headline tone is a deliberately simple word count; the agent reads the actual news (skill: ai-radar).
"""
from __future__ import annotations

import math
import sys
import time

import numpy as np
import pandas as pd
import yfinance as yf

from . import lab, patterns, quant, risk as risk_mod
from .config import DATA, load_config, read_json, stamp, write_json
from .data import about, download, frame, short_name
from .indicators import current_phase
from .screener import growth_eligible, technical_score, technicals, trend_quality

LAYERS = {
    "Chips": ["NVDA", "AMD", "AVGO", "TSM", "MRVL", "ARM", "QCOM", "MU", "INTC"],
    "Chip equipment & design": ["ASML", "AMAT", "LRCX", "KLAC", "SNPS", "CDNS"],
    "Data-center hardware & networking": ["ANET", "VRT", "SMCI", "DELL", "CSCO", "CIEN", "COHR", "EQIX", "DLR"],
    "Power for AI": ["CEG", "VST", "NRG", "GEV", "ETN", "NEE", "CCJ", "OKLO"],
    "Cloud & AI platforms": ["MSFT", "GOOGL", "AMZN", "META", "ORCL", "IBM"],
    "AI software": ["PLTR", "NOW", "CRM", "SNOW", "CRWD", "PANW", "DDOG", "ADBE"],
}
LAYER_ROLE = {
    "Chips": "the brains: GPUs, custom AI chips, memory",
    "Chip equipment & design": "the machines and software that make chips",
    "Data-center hardware & networking": "servers, cooling, switches, optics, data-center buildings",
    "Power for AI": "electricity for data centers: nuclear, gas, grid gear",
    "Cloud & AI platforms": "the big spenders that rent AI to everyone",
    "AI software": "apps and tools that sell AI to businesses",
}

POS = {"beat", "beats", "raises", "raised", "upgrade", "upgraded", "record", "surge", "surges", "soars", "jumps", "rally",
       "strong", "growth", "wins", "win", "partnership", "deal", "expands", "outperform", "buy", "bullish", "boost", "tops"}
NEG = {"miss", "misses", "cut", "cuts", "downgrade", "downgraded", "probe", "lawsuit", "falls", "plunge", "plunges", "drops",
       "slump", "weak", "warns", "warning", "delay", "delays", "ban", "export", "restrictions", "tariff", "tariffs", "bearish",
       "sell", "investigation", "recall", "layoffs", "short"}


def headline_tone(tk: str) -> dict:
    try:
        items = yf.Ticker(tk).news or []
    except Exception:
        items = []
    titles = []
    for it in items[:15]:
        c = it.get("content", it)
        t = c.get("title") or ""
        if t:
            titles.append(t)
    score = 0
    for t in titles:
        words = set(w.strip(".,:;!?'\"()").lower() for w in t.split())
        score += len(words & POS) - len(words & NEG)
    tone = "+" if score >= 2 else "−" if score <= -2 else "0"
    return dict(tone=tone, score=score, headlines=titles[:3], count=len(titles))


def _row(df: pd.DataFrame, names: list[str]) -> pd.Series | None:
    for n in names:
        if df is not None and n in df.index:
            return df.loc[n].dropna()
    return None


def financials(tk: str) -> dict:
    """Quarterly statement health: growth, acceleration, margins, cash flow, balance sheet."""
    t = yf.Ticker(tk)
    out: dict = {}
    try:
        info = t.info or {}
    except Exception:
        info = {}
    out.update(name=short_name(info.get("longName") or info.get("shortName") or tk), about=about(info.get("longBusinessSummary")),
               market_cap=info.get("marketCap"), fwd_pe=info.get("forwardPE"), ps=info.get("priceToSalesTrailing12Months"),
               target=info.get("targetMeanPrice"), rec=info.get("recommendationMean"), earnings_date=None,
               sector=info.get("sector"))
    try:
        cal = t.calendar
        ed = cal.get("Earnings Date") if isinstance(cal, dict) else None
        out["earnings_date"] = str(ed[0]) if ed else None
    except Exception:
        pass
    try:
        inc = t.quarterly_income_stmt
        rev = _row(inc, ["Total Revenue", "Operating Revenue"])
        gp = _row(inc, ["Gross Profit"])
        op = _row(inc, ["Operating Income"])
        if rev is not None:
            rev = rev.sort_index()
            rev = rev[rev > 0]
        if rev is not None and len(rev) >= 5:
            yoy = rev.iloc[-1] / rev.iloc[-5] - 1
            prev_yoy = rev.iloc[-2] / rev.iloc[-6] - 1 if len(rev) >= 6 else None
            out["rev_growth_yoy"] = round(float(yoy) * 100, 1)
            out["rev_accel_pts"] = round(float(yoy - prev_yoy) * 100, 1) if prev_yoy is not None else None
            out["rev_ttm"] = float(rev.iloc[-4:].sum())
        if rev is not None and gp is not None:
            g = (gp.sort_index() / rev.reindex(gp.sort_index().index)).dropna()
            if len(g) >= 2:
                out["gross_margin"] = round(float(g.iloc[-1]) * 100, 1)
                out["gross_margin_change_pts"] = round(float(g.iloc[-1] - g.iloc[0]) * 100, 1)
        if rev is not None and op is not None:
            o = (op.sort_index() / rev.reindex(op.sort_index().index)).dropna()
            if len(o):
                out["op_margin"] = round(float(o.iloc[-1]) * 100, 1)
    except Exception:
        pass
    try:
        cf = t.quarterly_cashflow
        fcf = _row(cf, ["Free Cash Flow"])
        if fcf is not None and len(fcf) >= 4:
            ttm = float(fcf.sort_index().iloc[-4:].sum())
            out["fcf_ttm"] = ttm
            if out.get("rev_ttm"):
                out["fcf_margin"] = round(ttm / out["rev_ttm"] * 100, 1)
        capex = _row(cf, ["Capital Expenditure"])
        if capex is not None and len(capex) >= 5:
            c = capex.sort_index().abs()
            out["capex_growth_yoy"] = round(float(c.iloc[-1] / c.iloc[-5] - 1) * 100, 1) if c.iloc[-5] else None
    except Exception:
        pass
    try:
        bs = t.quarterly_balance_sheet
        cash = _row(bs, ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"])
        debt = _row(bs, ["Total Debt"])
        if cash is not None:
            out["net_cash"] = float(cash.sort_index().iloc[-1] - (debt.sort_index().iloc[-1] if debt is not None and len(debt) else 0))
    except Exception:
        pass
    return out


def health_score(f: dict) -> tuple[float, list[str], list[str]]:
    s, pros, cons = 50.0, [], []
    g = f.get("rev_growth_yoy")
    if g is not None:
        s += float(np.clip(g, -20, 60)) * 0.5
        if g >= 20: pros.append(f"Sales up {g:.0f}%")
        if g < 0: cons.append(f"Sales down {abs(g):.0f}%")
    a = f.get("rev_accel_pts")
    if a is not None:
        s += float(np.clip(a, -10, 10))
        if a >= 3: pros.append("Growth speeding up")
        if a <= -5: cons.append("Growth slowing")
    gm = f.get("gross_margin_change_pts")
    if gm is not None:
        s += float(np.clip(gm, -5, 5))
        if gm <= -3: cons.append("Margins shrinking")
    fm = f.get("fcf_margin")
    if fm is not None:
        s += float(np.clip(fm, -20, 40)) * 0.3
        if fm >= 20: pros.append(f"Keeps {fm:.0f}¢ cash per $1 of sales")
        if fm < 0: cons.append("Burning cash")
    nc = f.get("net_cash")
    if nc is not None:
        if nc > 0: s += 4; pros.append("More cash than debt")
        elif f.get("market_cap") and -nc > 0.3 * f["market_cap"]: s -= 6; cons.append("Heavy debt")
    pe = f.get("fwd_pe")
    if pe is not None and pe > 60: s -= 8; cons.append(f"Very pricey ({pe:.0f}x earnings)")
    if pe is not None and pe <= 0: s -= 4; cons.append("Not yet profitable")
    return round(float(np.clip(s, 0, 100)), 1), pros, cons


def run(deep: bool = True) -> dict:
    cfg = load_config()
    R, cap = cfg["risk"], cfg["capital_usd"]
    gate = (read_json(DATA / "candidates_latest.json", {}) or {}).get("gate", {})
    mult = gate.get("size_multiplier") or 0.5
    tickers = [t for ts in LAYERS.values() for t in ts]
    layer_of = {t: l for l, ts in LAYERS.items() for t in ts}
    print(f"[ai] downloading {len(tickers)} AI-stack names…", file=sys.stderr)
    px = download(tickers + ["SPY", "SMH", "QQQ"], period="10y")
    spy = frame(px, "SPY")["Close"]
    rows = []
    for tk in tickers:
        df = frame(px, tk)
        if df is None or len(df) < 300:
            continue
        t = technicals(df.tail(320), spy)
        if not t:
            continue
        t["r2_1y"], t["cagr_1y"] = trend_quality(df["Close"], 252)
        t["r2_2y"], t["cagr_2y"] = trend_quality(df["Close"], 504)
        G = cfg["growth_track"]
        track = "growth" if t["atr_pct"] > R["max_atr_pct"] and growth_eligible(t, G) else "core"
        f = financials(tk)
        hs, pros, cons = health_score(f)
        news = headline_tone(tk)
        plan = risk_mod.plan(t["price"], t["atr"], t["sma20"], cap, R, size_multiplier=mult, beta=t["beta"], rsi=t["rsi14"],
                             max_dd_6m=t["max_dd_6m_pct"], earnings_date=f.get("earnings_date"), track=track, growth=G)
        r = dict(ticker=tk, track=track, layer=layer_of[tk], name=f.get("name"), about=f.get("about"), tech=t, tech_score=technical_score(t),
                 fin=f, health=hs, pros=pros, cons=cons, news=news, plan=plan, phase=current_phase(df["Close"].tail(504)))
        if deep:
            r["lab"] = lab.evaluate(df, spy)
            r["pattern"] = patterns.forecast(df["Close"])
            r["quant"] = quant.stock_stats(df["Close"], plan["position_value"])
        news_adj = {"+": 3, "0": 0, "−": -4}[news["tone"]]
        r["score"] = round(0.45 * r["tech_score"] + 0.45 * hs + news_adj - 2 * max(0, plan["risk_factor"] - 6), 1)
        flags = list(cons)
        if plan["earnings_flag"]: flags.append(plan["earnings_flag"])
        if track == "growth":
            flags.append(f"growth track: steady {t['cagr_2y']:.0f}%/yr climb, wide stop + small size")
        elif t["atr_pct"] > R["max_atr_pct"]:
            flags.append(f"very jumpy ({t['atr_pct']}% a day), not steady enough for the growth track")
        if t["price"] < t["sma200"]: flags.append("below its 200-day trend")
        if t["rsi14"] > 75: flags.append("overheated short-term")
        r["flags"] = flags
        rows.append(r)
        time.sleep(0.1)

    layers = []
    for name in LAYERS:
        g = [r for r in rows if r["layer"] == name]
        if not g:
            continue
        mom = float(np.mean([r["tech"]["rs_vs_spy_3m"] for r in g]))
        above = float(np.mean([r["tech"]["price"] > r["tech"]["sma50"] for r in g]) * 100)
        health = float(np.mean([r["health"] for r in g]))
        growth = float(np.nanmean([r["fin"].get("rev_growth_yoy", np.nan) for r in g]))
        heat = 0.5 * np.clip(mom, -30, 30) / 30 * 50 + 0.25 * (above - 50) + 0.25 * (health - 50)
        layers.append(dict(layer=name, role=LAYER_ROLE[name], names=len(g), vs_spy_3m=round(mom, 1), above_50d_pct=round(above),
                           health=round(health), avg_sales_growth=round(growth, 1) if not math.isnan(growth) else None,
                           heat=round(float(heat), 1)))
    layers.sort(key=lambda x: x["heat"], reverse=True)
    for l in layers:
        l["call"] = "Overweight" if l["heat"] >= 8 else "Underweight" if l["heat"] <= -8 else "Neutral"

    hyper = [r for r in rows if r["layer"] == "Cloud & AI platforms" and r["fin"].get("capex_growth_yoy") is not None]
    capex = round(float(np.median([r["fin"]["capex_growth_yoy"] for r in hyper])), 1) if hyper else None
    rows.sort(key=lambda r: r["score"], reverse=True)
    smh = frame(px, "SMH")
    out = dict(generated_at=stamp(), gate=gate, layers=layers, hyperscaler_capex_growth=capex,
               semis_etf=dict(ticker="SMH", vs_spy_3m=technicals(smh.tail(320), spy)["rs_vs_spy_3m"]) if smh is not None else None,
               ranked=rows)
    write_json(DATA / "theme_ai.json", out)
    return out


def print_table(out: dict) -> None:
    print(f"Hyperscaler capex growth (median y/y): {out['hyperscaler_capex_growth']}%")
    print("WHERE THE MONEY IS GOING (AI layers):")
    for l in out["layers"]:
        print(f"  {l['call']:11} {l['layer']:34} heat {l['heat']:>6}  vs S&P 3m {l['vs_spy_3m']:+.1f}%  above 50d {l['above_50d_pct']}%  health {l['health']}")
    print(f"\n{'#':>2} {'TICK':5} {'LAYER':28} {'SCORE':>5} {'HLTH':>4} {'NEWS':>4} {'VOTES':>5}  FLAGS")
    for i, r in enumerate(out["ranked"][:20], 1):
        lb = r.get("lab") or {}
        print(f"{i:>2} {r['ticker']:5} {r['layer'][:28]:28} {r['score']:>5} {r['health']:>4} {r['news']['tone']:>4} "
              f"{str(lb.get('votes_long', '-')) + '/' + str(lb.get('votes_total', '-')):>5}  {'; '.join(r['flags'])[:60]}")
