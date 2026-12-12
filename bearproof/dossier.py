"""Deep-dive dossier for every recommended stock: everything we can test, in one place.

Runs: all lab strategies (+ how each did in up / range / down markets), quant risk and luck checks,
pattern memory, technicals, multi-year trend phases, seasonality, drawdown history, support/resistance,
8 quarters of financial statements, earnings surprises, analyst view and the latest news. Then it turns
it all into an 18-marker scorecard (good / caution / bad) and chart data with buy/stop/target markers.
"""
from __future__ import annotations

import math
import sys
from datetime import date, datetime

import numpy as np
import pandas as pd
import yfinance as yf

from . import advice, edge, factors, horizons, lab, patterns, quant, risk as risk_mod
from .config import DATA, PORTFOLIO_FILE, load_config, read_json, stamp, write_json
from .data import about, download, etf_about, frame, short_name
from .indicators import phases, rsi
from .screener import growth_eligible, technicals, trend_quality
from .themes import headline_tone

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ------------------------------------------------------------------ who gets a dossier
def everything() -> list[dict]:
    """Recommendations first, then every screener finalist and the top AI-radar names: all get a deep dive
    BEFORE the debate, so no stock can be recommended without one."""
    out = recommended()
    seen = {r["ticker"] for r in out}
    for c in (read_json(DATA / "candidates_latest.json", {}) or {}).get("candidates", []):
        if c["ticker"] not in seen:
            seen.add(c["ticker"]); out.append(dict(ticker=c["ticker"], source="Candidate", plan=None, track=c.get("track")))
    for c in (read_json(DATA / "theme_ai.json", {}) or {}).get("ranked", [])[:12]:
        if c["ticker"] not in seen:
            seen.add(c["ticker"]); out.append(dict(ticker=c["ticker"], source="AI candidate", plan=None, track=c.get("track")))
    for c in (read_json(DATA / "etfs.json", {}) or {}).get("ranked", [])[:8]:
        if c["ticker"] not in seen:
            seen.add(c["ticker"]); out.append(dict(ticker=c["ticker"], source="ETF candidate", plan=None, track=c.get("track")))
    return out


def recommended() -> list[dict]:
    """BUY + WATCH from the daily brief, AI brief picks, high-confidence dividend top 5, open positions."""
    out, seen = [], set()

    def add(t, src, plan=None):
        if t and t not in seen:
            seen.add(t)
            out.append(dict(ticker=t, source=src, plan=plan))

    b = read_json(DATA / "brief_latest.json", {}) or {}
    for p in b.get("picks", []):
        add(p["ticker"], "Buy" if p.get("action") == "BUY" else "Watch", p)
    for w in b.get("watch", []):
        add(w["ticker"], "Watch")
    for p in (read_json(DATA / "theme_ai_brief.json", {}) or {}).get("picks", []):
        add(p["ticker"], "AI " + p.get("action", "pick").title(), p)
    for p in (read_json(PORTFOLIO_FILE, {}) or {}).get("positions", []):
        add(p["ticker"], "Owned")
    div = (read_json(DATA / "dividends_latest.json", {}) or {}).get("ranked", [])
    for r in [r for r in div if r.get("confidence") == "High"][:5]:
        add(r["ticker"], "Dividend")
    return out


# ------------------------------------------------------------------ history
def support_resistance(df: pd.DataFrame, last: float, n: int = 3) -> dict:
    """Swing pivots over 1 year, clustered within 1.5%; nearest levels below/above price."""
    d = df.tail(252)
    hi, lo = d["High"].values, d["Low"].values
    piv = []
    for i in range(5, len(d) - 5):
        if hi[i] == hi[i - 5:i + 6].max():
            piv.append(hi[i])
        if lo[i] == lo[i - 5:i + 6].min():
            piv.append(lo[i])
    piv.sort()
    levels = []
    for p in piv:
        if levels and abs(p / levels[-1][0] - 1) < 0.015:
            levels[-1] = ((levels[-1][0] * levels[-1][1] + p) / (levels[-1][1] + 1), levels[-1][1] + 1)
        else:
            levels.append((p, 1))
    lv = [(round(float(p), 2), c) for p, c in levels if c >= 2]
    sup = sorted([x for x in lv if x[0] < last], key=lambda x: -x[0])[:n]
    res = sorted([x for x in lv if x[0] > last], key=lambda x: x[0])[:n]
    return dict(support=[x[0] for x in sup], resistance=[x[0] for x in res])


def seasonality(close: pd.Series) -> dict:
    m = close.resample("ME").last().pct_change().dropna()
    if len(m) < 36:
        return {}
    by = m.groupby(m.index.month)
    avg = {MONTHS[k - 1]: round(float(v.mean() * 100), 1) for k, v in by}
    win = {MONTHS[k - 1]: round(float((v > 0).mean() * 100)) for k, v in by}
    cur = MONTHS[date.today().month - 1]
    nxt = MONTHS[date.today().month % 12]
    return dict(avg_pct=avg, win_pct=win, this_month=cur, this_month_avg=avg.get(cur), this_month_win=win.get(cur),
                next_month=nxt, next_month_avg=avg.get(nxt), years=int(len(m) / 12))


def drawdowns(close: pd.Series, top: int = 3) -> list[dict]:
    eq = close / close.cummax() - 1
    out, in_dd, start = [], False, None
    for d, v in eq.items():
        if not in_dd and v < 0:
            in_dd, start = True, d
        elif in_dd and v == 0:
            seg = eq.loc[start:d]
            out.append(dict(start=str(start.date()), bottom=str(seg.idxmin().date()), recovered=str(d.date()),
                            depth_pct=round(float(seg.min() * 100), 1), days=int(len(seg))))
            in_dd = False
    if in_dd:
        seg = eq.loc[start:]
        out.append(dict(start=str(start.date()), bottom=str(seg.idxmin().date()), recovered=None,
                        depth_pct=round(float(seg.min() * 100), 1), days=int(len(seg))))
    return sorted(out, key=lambda x: x["depth_pct"])[:top]


def regime_table(df: pd.DataFrame, best_name: str | None) -> list[dict]:
    """How buy-and-hold and the best strategy did inside each kind of market phase (last 5 years)."""
    d = df.tail(1260)
    ph = phases(d["Close"])
    ret = d["Close"].pct_change().fillna(0)
    strat = lab.run(d, lab.STRATEGIES[best_name](d)) if best_name in lab.STRATEGIES else None
    rows = {}
    for p in ph:
        seg = slice(p["start"], p["end"])
        bh = float((1 + ret.loc[seg]).prod() - 1)
        st = float((1 + strat.loc[seg]).prod() - 1) if strat is not None else None
        r = rows.setdefault(p["label"], dict(phase=p["label"], legs=0, days=0, bh=1.0, st=1.0))
        r["legs"] += 1
        r["days"] += p["days"]
        r["bh"] *= 1 + bh
        if st is not None:
            r["st"] *= 1 + st
    out = []
    for k in ("up", "range", "down"):
        if k in rows:
            r = rows[k]
            out.append(dict(phase=k, legs=r["legs"], days=r["days"], buy_hold_pct=round((r["bh"] - 1) * 100, 1),
                            strategy_pct=round((r["st"] - 1) * 100, 1) if strat is not None else None))
    return out


# ------------------------------------------------------------------ fundamentals & news
def _series(df, names, n=8):
    for nm in names:
        if df is not None and nm in df.index:
            s = df.loc[nm].dropna().sort_index().tail(n)
            return [dict(q=str(i.date()), v=float(v)) for i, v in s.items()]
    return []


def statements(tk: str) -> dict:
    t = yf.Ticker(tk)
    try:
        info = t.info or {}
    except Exception:
        info = {}
    is_etf = info.get("quoteType") == "ETF"
    out = dict(name=short_name(info.get("longName") or info.get("shortName") or tk),
               about=etf_about(info.get("longBusinessSummary"), info.get("category")) if is_etf else about(info.get("longBusinessSummary")),
               sector=info.get("sector"), industry=info.get("industry"), market_cap=info.get("marketCap"),
               fwd_pe=info.get("forwardPE"), trailing_pe=info.get("trailingPE"), peg=info.get("pegRatio") or info.get("trailingPegRatio"),
               ps=info.get("priceToSalesTrailing12Months"), target=info.get("targetMeanPrice"), target_low=info.get("targetLowPrice"),
               target_high=info.get("targetHighPrice"), rec=info.get("recommendationMean"), rec_key=info.get("recommendationKey"),
               analysts=info.get("numberOfAnalystOpinions"), dividend_yield=info.get("dividendYield"),
               short_float=info.get("shortPercentOfFloat"), insider_pct=info.get("heldPercentInsiders"),
               inst_pct=info.get("heldPercentInstitutions"),
               eps_growth_fwd=round((info["forwardEps"] / info["trailingEps"] - 1) * 100, 1)
               if info.get("forwardEps") and info.get("trailingEps") and info["trailingEps"] > 0 else None)
    try:
        ud = t.upgrades_downgrades
        if ud is not None and len(ud):
            idx = pd.to_datetime(ud.index)
            recent = ud[idx >= pd.Timestamp.now(tz=idx.tz) - pd.Timedelta(days=90)]
            act = recent.get("Action", pd.Series(dtype=str)).astype(str).str.lower()
            out["revisions_90d"] = dict(up=int((act == "up").sum()), down=int((act == "down").sum()), total=int(len(recent)))
    except Exception:
        pass
    try:
        q = t.quarterly_income_stmt
        out["revenue"] = _series(q, ["Total Revenue", "Operating Revenue"])
        out["net_income"] = _series(q, ["Net Income", "Net Income Common Stockholders"])
        out["gross_profit"] = _series(q, ["Gross Profit"])
        out["op_income"] = _series(q, ["Operating Income"])
    except Exception:
        pass
    try:
        out["fcf"] = _series(t.quarterly_cashflow, ["Free Cash Flow"])
    except Exception:
        pass
    try:
        bs = t.quarterly_balance_sheet
        cash = _series(bs, ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"], 1)
        debt = _series(bs, ["Total Debt"], 1)
        out["cash"] = cash[-1]["v"] if cash else None
        out["debt"] = debt[-1]["v"] if debt else 0.0
    except Exception:
        pass
    try:
        ed = t.earnings_dates
        if ed is not None and len(ed):
            ed = ed.dropna(subset=["Reported EPS"]).head(4)
            out["surprises"] = [dict(date=str(i.date()), est=_f(r.get("EPS Estimate")), actual=_f(r.get("Reported EPS")),
                                     surprise_pct=_f(r.get("Surprise(%)"))) for i, r in ed.iterrows()]
        up = t.calendar.get("Earnings Date") if isinstance(t.calendar, dict) else None
        out["next_earnings"] = str(up[0]) if up else None
    except Exception:
        out.setdefault("surprises", [])
    rev = [x["v"] for x in out.get("revenue", [])]
    if len(rev) >= 5 and rev[-5] > 0:
        out["rev_yoy"] = round((rev[-1] / rev[-5] - 1) * 100, 1)
        if len(rev) >= 6 and rev[-6] > 0:
            out["rev_accel"] = round(out["rev_yoy"] - (rev[-2] / rev[-6] - 1) * 100, 1)
    gp, rv = out.get("gross_profit", []), {x["q"]: x["v"] for x in out.get("revenue", [])}
    gm = [x["v"] / rv[x["q"]] * 100 for x in gp if rv.get(x["q"])]
    if gm:
        out["gross_margin"] = round(gm[-1], 1)
        out["gross_margin_trend"] = round(gm[-1] - gm[0], 1)
    fcf = [x["v"] for x in out.get("fcf", [])]
    if len(fcf) >= 4 and len(rev) >= 4 and sum(rev[-4:]) > 0:
        out["fcf_margin"] = round(sum(fcf[-4:]) / sum(rev[-4:]) * 100, 1)
    return out


def _f(v):
    try:
        v = float(v)
        return None if math.isnan(v) else round(v, 2)
    except (TypeError, ValueError):
        return None


def news(tk: str) -> dict:
    tone = headline_tone(tk)
    items = []
    try:
        for it in (yf.Ticker(tk).news or [])[:8]:
            c = it.get("content", it)
            when = c.get("pubDate") or c.get("displayTime") or ""
            if isinstance(it.get("providerPublishTime"), (int, float)):
                when = datetime.fromtimestamp(it["providerPublishTime"]).isoformat()
            url = (c.get("canonicalUrl") or {}).get("url") if isinstance(c.get("canonicalUrl"), dict) else c.get("link")
            items.append(dict(title=c.get("title"), when=str(when)[:10], source=(c.get("provider") or {}).get("displayName")
                              if isinstance(c.get("provider"), dict) else c.get("publisher"), url=url))
    except Exception:
        pass
    return dict(tone=tone["tone"], score=tone["score"], items=[i for i in items if i["title"]][:6])


# ------------------------------------------------------------------ scorecard
def mark(group, label, status, value, note=""):
    return dict(group=group, label=label, status=status, value=value, note=note)


def scorecard(d: dict) -> list[dict]:
    t, f, lb, q, pat, se, nw = d["tech"], d["fin"], d.get("lab") or {}, d.get("quant") or {}, d.get("pattern"), d.get("season") or {}, d["news"]
    M = []
    up = t["price"] > t["sma200"] and t["sma50"] > t["sma200"]
    M.append(mark("Trend", "Long-term trend", "good" if up else "bad" if t["price"] < t["sma200"] else "warn",
                  "Uptrend" if up else "Below 200-day" if t["price"] < t["sma200"] else "Mixed",
                  f"Price {t['price']} · 50-day {t['sma50']} · 200-day {t['sma200']}"))
    rs = t["rs_vs_spy_6m"]
    M.append(mark("Trend", "Beating the market", "good" if rs > 5 else "bad" if rs < -5 else "warn", f"{rs:+.0f}% vs S&P", "last 6 months"))
    ph = d.get("phase") or {}
    M.append(mark("Trend", "Current phase", {"up": "good", "down": "bad"}.get(ph.get("label"), "warn"),
                  f"{(ph.get('label') or '?').title()} since {ph.get('since', '?')}", f"{ph.get('move_pct', 0):+.0f}% in this leg"))
    r = t["rsi14"]
    M.append(mark("Momentum", "Short-term heat (RSI)", "good" if 40 <= r <= 65 else "bad" if r > 75 or r < 25 else "warn",
                  f"{r:.0f}", "40-65 healthy · >70 overheated · <30 washed out"))
    if lb:
        v, n = lb.get("votes_long", 0), lb.get("votes_total", 1)
        M.append(mark("Strategies", "Strategies saying 'own it'", "good" if v / n >= 0.6 else "bad" if v / n <= 0.3 else "warn", f"{v} of {n}"))
        ev = lb.get("evidence_backed") or []
        M.append(mark("Strategies", "Proven timing edge", "good" if ev else "warn", ev[0] if ev else "None proven",
                      "beat buy-and-hold on unseen data after luck adjustment" if ev else "signals are context, not edge"))
    if pat:
        trust = pat.get("trustworthy")
        mv = pat.get("median_move_pct", 0)
        M.append(mark("Patterns", "Similar past charts", ("good" if mv > 0 else "bad") if trust else "warn",
                      f"{mv:+.1f}% next 10 days" if trust else "Not reliable here",
                      f"hit rate {round((pat.get('oos_hit_rate') or 0)*100)}% vs naive {round((pat.get('naive_hit_rate') or 0)*100)}%"))
    if q.get("psr") is not None:
        M.append(mark("Quant", "Is the trend real?", "good" if q["psr"] >= 0.9 else "bad" if q["psr"] < 0.6 else "warn",
                      f"{round(q['psr']*100)}% likely", "probabilistic Sharpe ratio, last year"))
    if t.get("r2_2y") is not None:
        r2, cg = t["r2_2y"], t.get("cagr_2y") or 0
        M.append(mark("Trend", "Steady 2-year climb", "good" if r2 >= 0.6 and cg >= 15 else "bad" if cg < -10 else "warn",
                      f"{cg:+.0f}%/yr", f"smoothness R² {r2:.2f} (≥0.60 = steady)"))
    worst = t.get("worst_10d_drop_5y_pct")
    growth = d.get("track") == "growth"
    M.append(mark("Quant", "Daily swings", "good" if t["atr_pct"] < 2.5 else "warn" if growth or t["atr_pct"] <= 4.5 else "bad",
                  f"{t['atr_pct']}% a day", (f"growth track: wide stop, small size · " if growth else "") + f"worst 10-day drop in 5 yrs: {worst}%"))
    g = f.get("rev_yoy")
    if g is not None:
        acc = f.get("rev_accel")
        M.append(mark("Financials", "Sales growth", "good" if g >= 10 else "bad" if g < 0 else "warn", f"{g:+.0f}% a year",
                      ("speeding up" if (acc or 0) > 0 else "slowing") if acc is not None else ""))
    fm = f.get("fcf_margin")
    if fm is not None:
        M.append(mark("Financials", "Cash generation", "good" if fm >= 15 else "bad" if fm < 0 else "warn", f"{fm:.0f}% of sales",
                      "free cash flow, last 4 quarters"))
    if f.get("cash") is not None:
        net = f["cash"] - (f.get("debt") or 0)
        heavy = f.get("market_cap") and -net > 0.3 * f["market_cap"]
        M.append(mark("Financials", "Balance sheet", "good" if net > 0 else "bad" if heavy else "warn",
                      ("Net cash $" if net > 0 else "Net debt $") + f"{abs(net)/1e9:.1f}B"))
    pe = f.get("fwd_pe")
    if pe is not None and pe > 0:
        gg = max(f.get("rev_yoy") or 0, 1)
        ratio = pe / gg
        M.append(mark("Valuation", "Price vs growth", "good" if ratio < 1.5 else "bad" if ratio > 4 else "warn",
                      f"{pe:.0f}x earnings", f"vs {f.get('rev_yoy') or 0:+.0f}% sales growth"))
    if f.get("target") and t["price"]:
        upx = (f["target"] / t["price"] - 1) * 100
        M.append(mark("Analysts", "Analyst target", "good" if upx >= 10 else "bad" if upx < 0 else "warn", f"{upx:+.0f}% upside",
                      f"{f.get('analysts') or '?'} analysts · {f.get('rec_key') or ''}".strip(" ·")))
    sp = [s["surprise_pct"] for s in f.get("surprises", []) if s.get("surprise_pct") is not None]
    if sp:
        beats = sum(x > 0 for x in sp)
        M.append(mark("Analysts", "Earnings beats", "good" if beats >= 3 else "bad" if beats <= 1 else "warn", f"{beats} of last {len(sp)}",
                      f"avg surprise {np.mean(sp):+.0f}%"))
    M.append(mark("News", "Latest news tone", {"+": "good", "−": "bad"}.get(nw["tone"], "warn"),
                  {"+": "Positive", "−": "Negative"}.get(nw["tone"], "Mixed"), f"{len(nw['items'])} recent headlines"))
    if se.get("this_month_avg") is not None:
        a, w = se["this_month_avg"], se["this_month_win"]
        M.append(mark("History", f"{se['this_month']} seasonality", "good" if a > 1 and w >= 60 else "bad" if a < -1 and w <= 40 else "warn",
                      f"{a:+.1f}% avg", f"up in {w}% of {se['years']} years"))
    ne = f.get("next_earnings")
    if ne:
        try:
            dte = (datetime.fromisoformat(ne[:10]).date() - date.today()).days
            M.append(mark("Events", "Next earnings", "bad" if 0 <= dte <= 7 else "warn" if dte <= 30 else "good",
                          f"in {dte} days" if dte >= 0 else ne[:10], ne[:10]))
        except ValueError:
            pass
    return M


def verdict(marks: list[dict]) -> dict:
    g = sum(m["status"] == "good" for m in marks)
    b = sum(m["status"] == "bad" for m in marks)
    n = len(marks)
    score = round((g - b) / n * 50 + 50) if n else 50
    word = "Strong" if score >= 70 else "Solid" if score >= 58 else "Mixed" if score >= 45 else "Weak"
    return dict(good=g, bad=b, caution=n - g - b, total=n, score=score, word=word)


# ------------------------------------------------------------------ build
def build_one(tk: str, px: pd.DataFrame, spy: pd.Series, cfg: dict, gate: dict, plan_in: dict | None, source: str) -> dict | None:
    df = frame(px, tk)
    if df is None or len(df) < 300:
        return None
    t = technicals(df.tail(320), spy)
    if not t:
        return None
    R, cap, G = cfg["risk"], cfg["capital_usd"], cfg["growth_track"]
    t["r2_1y"], t["cagr_1y"] = trend_quality(df["Close"], 252)
    t["r2_2y"], t["cagr_2y"] = trend_quality(df["Close"], 504)
    track = "growth" if t["atr_pct"] > R["max_atr_pct"] and growth_eligible(t, G) else "core"
    f = statements(tk)
    plan = risk_mod.plan(t["price"], t["atr"], t["sma20"], cap, R, size_multiplier=gate.get("size_multiplier") or 0.5,
                         beta=t["beta"], rsi=t["rsi14"], max_dd_6m=t["max_dd_6m_pct"], earnings_date=f.get("next_earnings"),
                         track=track, growth=G)
    lb = lab.evaluate(df, spy)
    best = (lb.get("evidence_backed") or [lb.get("best")])[0] if lb else None
    c = df["Close"]
    two = df.tail(504)
    ph = phases(two["Close"])
    step = max(1, len(two) // 260)
    chart = dict(
        dates=[str(i.date()) for i in two.index[::step]], close=[round(float(x), 2) for x in two["Close"].values[::step]],
        ma50=[None if math.isnan(x) else round(float(x), 2) for x in c.rolling(50).mean().tail(504).values[::step]],
        ma200=[None if math.isnan(x) else round(float(x), 2) for x in c.rolling(200).mean().tail(504).values[::step]],
        phases=ph, hi52=round(float(c.tail(252).max()), 2), lo52=round(float(c.tail(252).min()), 2),
        **support_resistance(df, t["price"]),
    )
    p = plan_in or {}
    chart["levels"] = dict(buy=p.get("buy_zone") or plan["entry_zone"], stop=p.get("stop") or plan["stop_loss"],
                           t1=p.get("t1") or plan["target1"], t2=p.get("t2") or plan["target2"])
    d = dict(ticker=tk, source=source, track=track, name=f.get("name"), about=f.get("about"), sector=f.get("sector"), tech=t, fin=f, plan=plan,
             lab=lb, quant=quant.stock_stats(c, plan["position_value"]), pattern=patterns.forecast(c),
             phase=(dict(label=ph[-1]["label"], since=ph[-1]["start"], move_pct=ph[-1]["move_pct"]) if ph else {}),
             season=seasonality(c), drawdowns=drawdowns(c.tail(2520)), regimes=regime_table(df, best), news=news(tk),
             chart=chart, perf=dict(r1m=t["r1m"], r3m=t["r3m"], r6m=t["r6m"],
                                    r1y=round((float(c.iloc[-1]) / float(c.iloc[-253]) - 1) * 100, 1),
                                    r5y=round((float(c.iloc[-1]) / float(c.iloc[-1260]) - 1) * 100, 1) if len(c) > 1260 else None))
    d["tech"].pop("spark", None)
    try:
        d["longterm"] = horizons.outlook(c, f, t, cfg["capital_usd"], R["risk_per_trade_pct"], gate.get("size_multiplier") or 0.5)
    except Exception as e:
        d["longterm"] = dict(error=str(e)[:120])
    try:
        d["factors"] = factors.evaluate(tk, c, t, f, f.get("sector"))
    except Exception as e:
        d["factors"] = []
        print(f"[dossier] {tk} factors failed: {e}", file=sys.stderr)
    try:
        d["edge"] = dict(short=edge.short_edge(df, plan), long=edge.long_edge(c, spy))
    except Exception as e:
        d["edge"] = {}
        print(f"[dossier] {tk} edge failed: {e}", file=sys.stderr)
    d["marks"] = scorecard(d)
    d["verdict"] = verdict(d["marks"])
    try:
        ba = (plan_in or {}).get("action") or {"Buy": "BUY", "Watch": "WATCH"}.get(source)
        advice.enrich(d, gate, ba)
    except Exception as e:
        d["advice"] = dict(word="–", tone="warn", line=f"advice unavailable: {str(e)[:80]}", steps=[])
    return d


def relabel(d: dict, bench: str = "Nifty 50") -> dict:
    """India: the math already uses the Nifty; make every label say so."""
    import json as _j
    txt = _j.dumps(d, default=str).replace("the S&P 500", "the " + bench).replace("S&P 500", bench).replace("the S&P", "the Nifty") \
        .replace("vs S&P", "vs Nifty").replace("S&P", "Nifty")
    return _j.loads(txt)


def run(tickers: list[str] | None = None, all_candidates: bool = False) -> dict:
    cfg = load_config()
    gate = (read_json(DATA / "candidates_latest.json", {}) or {}).get("gate", {})
    recs = [dict(ticker=t.upper(), source="Requested", plan=None) for t in tickers] if tickers else \
        (everything() if all_candidates else recommended())
    if not recs:
        return dict(generated_at=stamp(), dossiers=[])
    names = [r["ticker"] for r in recs]
    print(f"[dossier] deep dive on {len(names)}: {', '.join(names)}", file=sys.stderr)
    px = download(names + ["SPY"], period="10y")
    spy = frame(px, "SPY")["Close"]
    out = []
    for r in recs:
        try:
            d = build_one(r["ticker"], px, spy, cfg, gate, r.get("plan"), r["source"])
            if d:
                out.append(d)
        except Exception as e:  # one bad ticker must not kill the rest
            print(f"[dossier] {r['ticker']} failed: {e}", file=sys.stderr)
    res = dict(generated_at=stamp(), dossiers=out)
    write_json(DATA / "dossiers.json", res)
    return res


def print_summary(res: dict) -> None:
    for d in res["dossiers"]:
        v, lb = d["verdict"], d.get("lab") or {}
        print(f"{d['ticker']:5} {(d['name'] or '')[:28]:28} {d['source']:10} {v['word']:6} {v['score']:>3}  "
              f"✓{v['good']} ·{v['caution']} ✕{v['bad']}  strategies {lb.get('votes_long')}/{lb.get('votes_total')}")
