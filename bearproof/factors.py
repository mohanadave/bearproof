"""Proven factors: effects documented in decades of academic research and replications.

Each factor returns: label, value, status (good / warn / bad), the research finding in one line,
and which horizon it informs (short = 2-6 weeks, long = 6 months-2 years).
Thresholds are the conventional ones from the literature, applied to this one company.
"""
from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np
import pandas as pd
import yfinance as yf


def _get(df, names, col=0):
    if df is None or df.empty:
        return None
    for n in names:
        if n in df.index:
            try:
                v = df.loc[n].iloc[col]
                return None if pd.isna(v) else float(v)
            except (IndexError, KeyError):
                return None
    return None


def F(key, label, value, status, why, horizon):
    return dict(key=key, label=label, value=value, status=status, why=why, horizon=horizon)


def piotroski(inc, bs, cf) -> tuple[int | None, list[str]]:
    """9-point F-score (Piotroski 2000). Needs two annual reports."""
    ni0, ni1 = _get(inc, ["Net Income"]), _get(inc, ["Net Income"], 1)
    ta0, ta1, ta2 = _get(bs, ["Total Assets"]), _get(bs, ["Total Assets"], 1), _get(bs, ["Total Assets"], 2)
    cfo0 = _get(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])
    if None in (ni0, ni1, ta0, ta1, cfo0) or not ta0 or not ta1:
        return None, []
    passed = []
    roa0, roa1 = ni0 / ta0, ni1 / ta1
    if roa0 > 0: passed.append("profitable")
    if cfo0 > 0: passed.append("positive cash flow")
    if roa0 > roa1: passed.append("returns improving")
    if cfo0 > ni0: passed.append("cash beats earnings")
    ltd0, ltd1 = _get(bs, ["Long Term Debt"]) or 0, _get(bs, ["Long Term Debt"], 1) or 0
    if ltd0 / ta0 <= ltd1 / ta1: passed.append("debt falling")
    ca0, cl0 = _get(bs, ["Current Assets"]), _get(bs, ["Current Liabilities"])
    ca1, cl1 = _get(bs, ["Current Assets"], 1), _get(bs, ["Current Liabilities"], 1)
    if None not in (ca0, cl0, ca1, cl1) and cl0 and cl1 and ca0 / cl0 > ca1 / cl1: passed.append("liquidity improving")
    sh0 = _get(bs, ["Ordinary Shares Number", "Share Issued"])
    sh1 = _get(bs, ["Ordinary Shares Number", "Share Issued"], 1)
    if sh0 and sh1 and sh0 <= sh1 * 1.005: passed.append("no dilution")
    rev0, rev1 = _get(inc, ["Total Revenue"]), _get(inc, ["Total Revenue"], 1)
    gp0, gp1 = _get(inc, ["Gross Profit"]), _get(inc, ["Gross Profit"], 1)
    if None not in (rev0, rev1, gp0, gp1) and rev0 and rev1 and gp0 / rev0 > gp1 / rev1: passed.append("margins improving")
    if rev0 and rev1 and ta2 and rev0 / ta0 > rev1 / ta1: passed.append("using assets better")
    return len(passed), passed


def evaluate(tk: str, close: pd.Series, tech: dict, fin: dict, sector: str | None) -> list[dict]:
    t = yf.Ticker(tk)
    out: list[dict] = []
    try:
        info = t.info or {}
    except Exception:
        info = {}
    try:
        inc, bs, cf = t.income_stmt, t.balance_sheet, t.cashflow
    except Exception:
        inc = bs = cf = None
    is_fin = (sector or "").lower().startswith("financ") or info.get("quoteType") == "ETF"
    etf = info.get("quoteType") == "ETF"

    # ---------------- short-horizon factors
    c = close.dropna()
    if len(c) > 253:
        m = (float(c.iloc[-22]) / float(c.iloc[-253]) - 1) * 100
        out.append(F("momentum", "Momentum (12-1 mo)", f"{m:+.0f}%", "good" if m > 10 else "bad" if m < -10 else "warn",
                     "Past 12-month winners (skipping last month) tend to keep winning for months.", "short"))
    sur = [s for s in fin.get("surprises", []) if s.get("surprise_pct") is not None]
    if sur and not etf:
        s0 = sur[0]
        try:
            since = c[c.index.date >= datetime.fromisoformat(s0["date"]).date()]
            drift = (float(since.iloc[-1]) / float(since.iloc[0]) - 1) * 100 if len(since) > 1 else 0.0
            age = (date.today() - datetime.fromisoformat(s0["date"]).date()).days
        except Exception:
            drift, age = 0.0, 999
        st = "good" if s0["surprise_pct"] > 2 and drift > 0 and age <= 75 else "bad" if s0["surprise_pct"] < -2 and age <= 75 else "warn"
        out.append(F("pead", "Post-earnings drift", f"{s0['surprise_pct']:+.0f}% surprise, {drift:+.0f}% since",
                     st, "After an earnings beat, prices tend to keep drifting up for ~60 days (and down after a miss).", "short"))
    rv = fin.get("revisions_90d") or {}
    if rv.get("up", 0) + rv.get("down", 0) >= 2:
        net = rv["up"] - rv["down"]
        out.append(F("revisions", "Analyst revisions (90 days)", f"{rv['up']} up / {rv['down']} down",
                     "good" if net >= 2 else "bad" if net <= -2 else "warn", "Upgrades and estimate raises predict the next 1-3 months.", "short"))
    sf = info.get("shortPercentOfFloat")
    if sf is not None and not etf:
        out.append(F("short_interest", "Short interest", f"{sf * 100:.1f}% of float", "bad" if sf > 0.10 else "good" if sf < 0.03 else "warn",
                     "Heavily shorted stocks tend to underperform; informed sellers are often right.", "short"))

    # ---------------- both
    vol = float(c.pct_change().tail(252).std() * math.sqrt(252) * 100) if len(c) > 60 else None
    if vol is not None:
        out.append(F("low_vol", "Volatility", f"{vol:.0f}% a year", "good" if vol < 25 else "bad" if vol > 50 else "warn",
                     "Calmer stocks have delivered better risk-adjusted returns than wild ones (low-volatility anomaly).", "both"))

    if etf:
        return out

    # ---------------- long-horizon factors
    fs, passed = piotroski(inc, bs, cf)
    if fs is not None:
        out.append(F("fscore", "Piotroski F-score", f"{fs} / 9", "good" if fs >= 7 else "bad" if fs <= 3 else "warn",
                     "9 accounting health tests; high scorers have beaten low scorers by a wide margin. "
                     + ("Passes: " + ", ".join(passed[:4]) + ("…" if len(passed) > 4 else "") if passed else ""), "long"))
    ta = _get(bs, ["Total Assets"])
    if not is_fin and ta:
        wc = (_get(bs, ["Current Assets"]) or 0) - (_get(bs, ["Current Liabilities"]) or 0)
        re_ = _get(bs, ["Retained Earnings"]) or 0
        ebit = _get(inc, ["EBIT", "Operating Income"]) or 0
        tl = _get(bs, ["Total Liabilities Net Minority Interest", "Total Liab"]) or 0
        sales = _get(inc, ["Total Revenue"]) or 0
        mve = info.get("marketCap") or 0
        if tl:
            z = 1.2 * wc / ta + 1.4 * re_ / ta + 3.3 * ebit / ta + 0.6 * mve / tl + 1.0 * sales / ta
            out.append(F("altman", "Altman Z-score", f"{z:.1f}", "good" if z > 2.99 else "bad" if z < 1.81 else "warn",
                         "Bankruptcy-risk model: above 3 is safe, below 1.8 is the distress zone.", "long"))
    gp = _get(inc, ["Gross Profit"])
    if gp is not None and ta and not is_fin:
        gpa = gp / ta
        out.append(F("gross_prof", "Gross profitability", f"{gpa:.2f}", "good" if gpa > 0.33 else "bad" if gpa < 0.10 else "warn",
                     "Gross profit ÷ assets: more profitable firms earn higher future returns (Novy-Marx).", "long"))
    ni, cfo = _get(inc, ["Net Income"]), _get(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])
    if ni is not None and cfo is not None and ta:
        acc = (ni - cfo) / ta
        out.append(F("accruals", "Earnings quality", "cash-backed" if acc < 0 else f"accruals {acc * 100:.0f}% of assets",
                     "good" if acc < 0 else "bad" if acc > 0.10 else "warn",
                     "Profits backed by real cash beat accounting-driven profits (Sloan accruals anomaly).", "long"))
    sh0 = _get(bs, ["Ordinary Shares Number", "Share Issued"])
    sh1 = _get(bs, ["Ordinary Shares Number", "Share Issued"], 1)
    if sh0 and sh1:
        iss = (sh0 / sh1 - 1) * 100
        out.append(F("issuance", "Share count", ("buying back " if iss < 0 else "diluting ") + f"{abs(iss):.1f}%/yr",
                     "good" if iss < -1 else "bad" if iss > 3 else "warn",
                     "Companies that shrink their share count outperform; heavy issuers underperform.", "long"))
    ta1 = _get(bs, ["Total Assets"], 1)
    if ta and ta1 and not is_fin:
        ag = (ta / ta1 - 1) * 100
        out.append(F("asset_growth", "Asset growth", f"{ag:+.0f}%/yr", "bad" if ag > 30 else "good" if 0 <= ag <= 15 else "warn",
                     "Firms that grow their balance sheet aggressively tend to deliver lower future returns.", "long"))
    mc = info.get("marketCap")
    fcf = _get(cf, ["Free Cash Flow"])
    if mc and fcf is not None:
        fy = fcf / mc * 100
        out.append(F("fcf_yield", "Free-cash-flow yield", f"{fy:.1f}%", "good" if fy > 5 else "bad" if fy < 1 else "warn",
                     "Cheap on cash flow beats expensive over multi-year periods (value effect).", "long"))
    pe = info.get("trailingPE")
    if pe and pe > 0:
        ey = 100 / pe
        out.append(F("earn_yield", "Earnings yield", f"{ey:.1f}%", "good" if ey > 6 else "bad" if ey < 2 else "warn",
                     "Earnings ÷ price; higher yields have historically beaten lower ones.", "long"))
    return out


def summarize(fs: list[dict], horizon: str) -> dict:
    rel = [f for f in fs if f["horizon"] in (horizon, "both")]
    g = sum(f["status"] == "good" for f in rel)
    b = sum(f["status"] == "bad" for f in rel)
    n = len(rel)
    return dict(good=g, bad=b, total=n, score=round((g - b) / n * 50 + 50) if n else 50)
