#!/usr/bin/env python3
"""World engine: rates, dollar/FX, commodities, global equities, volatility/derivatives
and credit -> plain-English signals + a sector tilt (-2..+2) for all 11 GICS sectors.

Deterministic numbers only. The LLM adds the political / policy / geopolitical layer
on top (skill: world-macro) and writes data/world_latest.json.
Output: ~/.bearproof/data/macro_latest.json
"""
from __future__ import annotations

from .config import DATA, stamp, write_json
from .data import download, frame

OUT = DATA / "macro_latest.json"

# symbol: (name, group, unit)
SERIES = {
    "^IRX": ("US 3-mo yield", "Rates", "%"), "^TNX": ("US 10-yr yield", "Rates", "%"),
    "^TYX": ("US 30-yr yield", "Rates", "%"),
    "DX-Y.NYB": ("US Dollar index", "FX", ""), "EURUSD=X": ("EUR/USD", "FX", ""),
    "JPY=X": ("USD/JPY", "FX", ""), "CNY=X": ("USD/CNY", "FX", ""), "GBPUSD=X": ("GBP/USD", "FX", ""),
    "MXN=X": ("USD/MXN", "FX", ""), "INR=X": ("USD/INR", "FX", ""),
    "CL=F": ("Crude oil (WTI)", "Commodities", "$"), "BZ=F": ("Brent oil", "Commodities", "$"),
    "NG=F": ("Natural gas", "Commodities", "$"), "GC=F": ("Gold", "Commodities", "$"),
    "SI=F": ("Silver", "Commodities", "$"), "HG=F": ("Copper", "Commodities", "$"),
    "ZW=F": ("Wheat", "Commodities", "¢"),
    "^VIX": ("VIX (1-mo fear)", "Volatility", ""), "^VIX3M": ("VIX 3-mo", "Volatility", ""),
    "^SKEW": ("CBOE Skew (crash hedging)", "Volatility", ""),
    "HYG": ("High-yield bonds", "Credit", "$"), "LQD": ("Investment-grade bonds", "Credit", "$"),
    "TLT": ("Long Treasuries", "Credit", "$"),
    "SPY": ("S&P 500", "Global equities", "$"), "^STOXX50E": ("Europe Stoxx 50", "Global equities", ""),
    "^N225": ("Japan Nikkei", "Global equities", ""), "^HSI": ("Hong Kong Hang Seng", "Global equities", ""),
    "000001.SS": ("China Shanghai", "Global equities", ""), "EEM": ("Emerging markets", "Global equities", "$"),
    "BTC-USD": ("Bitcoin", "Global equities", "$"),
}
SECTORS = ["Information Technology", "Health Care", "Financials", "Consumer Discretionary",
           "Communication Services", "Industrials", "Consumer Staples", "Energy", "Utilities",
           "Real Estate", "Materials"]


def chg(s, n):
    return float((s.iloc[-1] / s.iloc[-1 - n] - 1) * 100) if len(s) > n else None


def build() -> dict:
    px = download(list(SERIES), period="6mo", max_age_min=30)
    m = {}
    for sym, (name, group, unit) in SERIES.items():
        d = frame(px, sym)
        if d is None:
            continue
        s = d["Close"].dropna()
        if len(s) < 25:
            continue
        rate = group == "Rates"
        last = float(s.iloc[-1])
        m[sym] = dict(name=name, group=group, unit=unit, last=round(last, 3 if "=X" in sym else 2),
                      d1=round(chg(s, 1), 2), w1=round(chg(s, 5), 2), m1=round(chg(s, 21), 2),
                      # for yields the meaningful change is in percentage points
                      w1_pts=round(last - float(s.iloc[-6]), 2) if rate else None,
                      m1_pts=round(last - float(s.iloc[-22]), 2) if rate else None,
                      above_50d=bool(last > s.rolling(50).mean().iloc[-1]),
                      spark=[round(float(x), 3) for x in s.tail(60)])

    tilt = {s: 0.0 for s in SECTORS}
    why = {s: [] for s in SECTORS}
    signals = []

    def nudge(sectors, amt, reason):
        for s in sectors:
            tilt[s] += amt
            why[s].append(("+" if amt > 0 else "−") + " " + reason)

    def sig(level, title, impact):
        signals.append(dict(level=level, title=title, impact=impact))

    g = lambda k, f="m1": (m.get(k) or {}).get(f)

    # ---- rates
    tnx_m = g("^TNX", "m1_pts")
    if tnx_m is not None and abs(tnx_m) >= 0.15:
        up = tnx_m > 0
        sig("warn" if up else "good", f"10-yr yield {'up' if up else 'down'} {abs(tnx_m):.2f} pts in a month ({g('^TNX','last')}%)",
            "Higher rates hurt REITs, utilities and expensive growth stocks; help bank margins." if up else
            "Falling rates help REITs, utilities, homebuilders and growth stocks.")
        nudge(["Real Estate", "Utilities"], -1 if up else 1, f"10y {tnx_m:+.2f}pts")
        nudge(["Information Technology"], -0.5 if up else 0.5, f"10y {tnx_m:+.2f}pts")
        nudge(["Financials"], 0.5 if up else -0.5, f"10y {tnx_m:+.2f}pts")
    if g("^TNX", "last") is not None and g("^IRX", "last") is not None:
        curve = g("^TNX", "last") - g("^IRX", "last")
        if curve < 0:
            sig("warn", f"Yield curve inverted ({curve:+.2f} pts, 10y minus 3m)",
                "Historically a recession warning; favors defensives (Staples, Health Care).")
            nudge(["Consumer Staples", "Health Care"], 0.5, "inverted curve")
            nudge(["Financials"], -0.5, "inverted curve squeezes banks")

    # ---- dollar & FX
    dxy = g("DX-Y.NYB")
    if dxy is not None and abs(dxy) >= 1.5:
        up = dxy > 0
        sig("warn" if up else "good", f"US dollar {'stronger' if up else 'weaker'} {dxy:+.1f}% in a month",
            "Strong dollar cuts overseas profits of big US tech/staples, pressures gold and emerging markets." if up else
            "Weak dollar boosts US multinationals' overseas profits, gold, commodities and emerging markets.")
        nudge(["Information Technology", "Consumer Staples", "Materials"], -0.5 if up else 0.5, f"USD {dxy:+.1f}%")
    jpy_w = g("JPY=X", "w1")
    if jpy_w is not None and jpy_w <= -2.5:
        sig("bad", f"Yen surging (USD/JPY {jpy_w:+.1f}% in a week)",
            "Risk of a 'carry-trade unwind': funds sell stocks to repay yen loans. Can hit high-momentum tech hard.")
        nudge(["Information Technology"], -0.5, "yen carry unwind risk")
    cny_m = g("CNY=X")
    if cny_m is not None and cny_m >= 1.5:
        sig("warn", f"Chinese yuan weakening ({cny_m:+.1f}% vs USD in a month)",
            "Signals China stress or trade tension; hurts US firms selling into China (chips, luxury, materials).")
        nudge(["Information Technology", "Materials"], -0.5, "yuan weakness")

    # ---- commodities
    oil = g("CL=F")
    if oil is not None and abs(oil) >= 8:
        up = oil > 0
        sig("warn" if up else "good", f"Oil {'up' if up else 'down'} {abs(oil):.0f}% in a month (${g('CL=F','last')})",
            "Pricier oil helps energy producers, hurts airlines, transport and consumer spending, and feeds inflation." if up else
            "Cheaper oil hurts energy producers; helps airlines, transport and consumers; eases inflation.")
        nudge(["Energy"], 1 if up else -1, f"oil {oil:+.0f}%")
        nudge(["Consumer Discretionary", "Industrials"], -0.5 if up else 0.5, f"oil {oil:+.0f}%")
    ng = g("NG=F")
    if ng is not None and abs(ng) >= 15:
        up = ng > 0
        sig("warn", f"Natural gas {'up' if up else 'down'} {abs(ng):.0f}% in a month",
            "Gas spikes raise power and fertilizer costs (utilities, chemicals); help gas producers." if up else
            "Gas collapse hurts gas producers; lowers input costs for utilities and chemicals.")
        nudge(["Utilities"], -0.5 if up else 0.5, f"nat gas {ng:+.0f}%")
    gold = g("GC=F")
    if gold is not None and abs(gold) >= 4:
        up = gold > 0
        sig("warn" if up else "neutral", f"Gold {'up' if up else 'down'} {abs(gold):.1f}% in a month (${g('GC=F','last'):,.0f})",
            "Gold rising = investors buying safety (fear, falling real rates, geopolitical risk); helps miners." if up else
            "Gold falling = less fear or rising real rates.")
        nudge(["Materials"], 0.5 if up else -0.5, f"gold {gold:+.1f}%")
    cu, au = g("HG=F"), gold
    if cu is not None and au is not None and abs(cu - au) >= 5:
        growth = cu > au
        sig("good" if growth else "warn", f"Copper {'beating' if growth else 'lagging'} gold by {abs(cu-au):.0f} pts",
            "Copper/gold up = markets pricing stronger global growth (good for industrials, materials, cyclicals)." if growth else
            "Copper/gold down = markets pricing a growth slowdown (favor defensives).")
        nudge(["Industrials", "Materials"], 0.5 if growth else -0.5, "copper/gold")
        nudge(["Consumer Staples", "Utilities"], -0.25 if growth else 0.5, "copper/gold")

    # ---- volatility / derivatives
    vix, vix3 = g("^VIX", "last"), g("^VIX3M", "last")
    if vix and vix3:
        if vix > vix3:
            sig("bad", f"Volatility curve inverted (VIX {vix:.1f} > 3-mo {vix3:.1f})",
                "Options traders are paying more for near-term protection than long-term: acute stress. Cut size, widen nothing.")
        elif vix > 20:
            sig("warn", f"VIX elevated at {vix:.1f}", "Bigger daily swings; stops get hit more often. Smaller positions.")
        else:
            sig("good", f"VIX calm at {vix:.1f}", "Normal volatility; standard sizing.")
    skew = g("^SKEW", "last")
    if skew and skew > 145:
        sig("warn", f"Crash-hedging demand high (SKEW {skew:.0f})", "Big money is buying far out-of-the-money puts.")

    # ---- credit
    hyg, lqd = g("HYG"), g("LQD")
    if hyg is not None and lqd is not None and hyg - lqd <= -1.5:
        sig("bad", f"Junk bonds lagging quality bonds ({hyg-lqd:+.1f} pts in a month)",
            "Credit stress: lenders demanding more to fund risky companies. Avoid high-debt stocks.")
        nudge(["Consumer Discretionary", "Real Estate"], -0.5, "credit stress")

    # ---- global equities
    weak = [m[k]["name"] for k in ("^STOXX50E", "^N225", "^HSI", "000001.SS", "EEM") if k in m and (m[k]["m1"] or 0) <= -5]
    if weak:
        sig("warn", "Weak abroad: " + ", ".join(weak) + " down 5%+ in a month",
            "Global selling can spill into US multinationals.")

    tilt = {k: max(-2, min(2, round(v * 2) / 2)) for k, v in tilt.items()}
    vix_m = g("^VIX", "last") or 0
    mood = "Stress" if any(s["level"] == "bad" for s in signals) else "Cautious" if vix_m > 20 else "Calm"
    out = dict(generated_at=stamp(), mood=mood, signals=signals,
               sector_tilt=tilt, sector_why=why, series=m)
    write_json(OUT, out)
    return out
