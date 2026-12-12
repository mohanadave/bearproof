"""Strategy research lab: test every rule on the WHOLE market, the way a quant desk does.

Pipeline (each stage can say no):  DATA -> RULE -> BACKTEST -> TRIAL LOG -> VERIFIER -> PLAYBOOK

Rules of the lab (non-negotiable):
  * Universe-wide: a rule runs on every stock at once (S&P 500 or Nifty 100), equal weight across the stocks it
    holds, so a test has thousands of trades instead of a handful.
  * No peeking: positions use yesterday's signal (shift 1). The verifier truncates the data and re-checks.
  * Costs: 10 bps per side on every change in holdings (turnover).
  * Split by time: the first 70% is the exam, the last 30% stays untouched until one final test.
  * The bar: t-stat > 3 on the first 70% (vs the equal-weight market), the untouched 30% must also beat the
    market (t > 1.5, same sign), and 100+ trades. Every trial is logged; the Deflated Sharpe Ratio uses the total
    number of trials ever run, so the bar rises the more ideas we try.
  * Permutation gate: rules that pass the t-stat bar are re-run on 100 shuffled histories (same daily moves,
    every real pattern destroyed). p must be < 1%: noise must almost never do as well.
  * Regimes: calm / ranging / nervous / free fall on the market index, confirmed after 3 days in a row.
    One accepted rule per regime becomes the playbook; free fall opens nothing new.
Known bias, stated plainly: the universe is TODAY's index members (survivorship), which flatters long rules.
"""
from __future__ import annotations

import csv
import math
import sys
from datetime import datetime

import numpy as np
import pandas as pd
import qtmath as qm

from .config import DATA, REPORTS, read_json, stamp, write_json
from .data import download, frame, load_universe

COST_BPS = 10
TRIALS = REPORTS / "trials.csv"


# ------------------------------------------------------------------ panel helpers (vectorised over all stocks)
def _rsi(c: pd.DataFrame, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def _hold(entry: pd.DataFrame, exit_: pd.DataFrame) -> pd.DataFrame:
    e, x = entry.fillna(False).to_numpy(bool), exit_.fillna(False).to_numpy(bool)
    out = np.zeros(e.shape)
    pos = np.zeros(e.shape[1])
    for i in range(e.shape[0]):
        pos = np.where((pos == 0) & e[i], 1.0, np.where((pos == 1) & x[i], 0.0, pos))
        out[i] = pos
    return pd.DataFrame(out, index=entry.index, columns=entry.columns)


def _monthly_rank(score: pd.DataFrame, top: float) -> pd.DataFrame:
    """Hold the top fraction by score, re-picked on the first trading day of each month."""
    month = score.index.to_period("M")
    first = ~pd.Series(month, index=score.index).duplicated()
    picks = (score.rank(axis=1, pct=True) >= 1 - top).astype(float)
    picks[score.isna()] = np.nan
    sig = picks[first.values].reindex(score.index).ffill().fillna(0.0)
    return sig


def rules(c: pd.DataFrame, h: pd.DataFrame, l: pd.DataFrame) -> dict[str, tuple[str, pd.DataFrame]]:
    sma50, sma200 = c.rolling(50).mean(), c.rolling(200).mean()
    vol20 = c.pct_change().rolling(20).std()
    mom121 = c.shift(21) / c.shift(252) - 1
    hi252 = c.rolling(252).max()
    r = _rsi(c)
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    z = (c - mid) / sd
    return {
        "trend_200": ("Own stocks above their 200-day average", (c > sma200).astype(float)),
        "golden_cross": ("Own stocks whose 50-day is above their 200-day", (sma50 > sma200).astype(float)),
        "ts_momentum": ("Own stocks with positive 12-1 month return", (mom121 > 0).astype(float)),
        "xs_momentum_top20": ("Monthly: own the top 20% by 12-1 month momentum", _monthly_rank(mom121, 0.2)),
        "low_vol_top20": ("Monthly: own the calmest 20% (low-volatility anomaly)", _monthly_rank(-c.pct_change().rolling(252).std(), 0.2)),
        "near_52w_high": ("Own stocks within 5% of their 52-week high and above the 200-day", ((c >= hi252 * 0.95) & (c > sma200)).astype(float)),
        "rsi_pullback": ("Buy RSI<35 dips in uptrends, sell when RSI>60", _hold((r < 35) & (c > sma200), (r > 60) | (c < sma200 * 0.95))),
        "zscore_dip": ("Buy 1.5-sigma dips in uptrends, sell at the 20-day mean", _hold((z < -1.5) & (c > sma200), z > 0)),
        "donchian_55_20": ("Buy 55-day highs, sell 20-day lows (turtle)", _hold(c >= h.rolling(55).max().shift(1), c <= l.rolling(20).min().shift(1))),
        "calm_uptrend": ("Own uptrends while volatility is below its 1-year median", ((c > sma200) & (vol20 < vol20.rolling(252).median())).astype(float)),
    }


def portfolio(sig: pd.DataFrame, ret: pd.DataFrame, cost_bps: float = COST_BPS) -> tuple[pd.Series, pd.Series, int]:
    """Equal weight across held names, positions from YESTERDAY's signal, costs on turnover."""
    pos = sig.shift(1).fillna(0.0)
    n = pos.sum(axis=1)
    w = pos.div(n.replace(0, np.nan), axis=0).fillna(0.0)
    gross = (w * ret.fillna(0.0)).sum(axis=1)
    turnover = w.diff().abs().sum(axis=1).fillna(w.abs().sum(axis=1))
    net = gross - turnover * cost_bps / 1e4
    trades = int(((pos.diff() > 0).sum().sum()))
    return net, w, trades


def stats(r: pd.Series, bench: pd.Series) -> dict:
    r = r.dropna()
    ex = (r - bench.reindex(r.index).fillna(0.0))
    n = len(r)
    if n < 60 or r.std() == 0:
        return dict(n=n)
    yrs = n / 252
    eq = (1 + r).cumprod()
    t = float(ex.mean() / ex.std() * math.sqrt(n)) if ex.std() > 0 else 0.0
    return dict(n=n, cagr=round(float(eq.iloc[-1] ** (1 / yrs) - 1) * 100, 1), vol=round(float(r.std() * math.sqrt(252)) * 100, 1),
                sharpe=round(float(r.mean() / r.std() * math.sqrt(252)), 2),
                max_dd=round(-float(qm.risk.max_drawdown(eq.values)) * 100, 1),
                excess_ann=round(float(ex.mean() * 252) * 100, 1), t_excess=round(t, 2),
                sr_daily=float(r.mean() / r.std()), skew=float(r.skew()), kurt=float(r.kurt()) + 3)


# ------------------------------------------------------------------ regimes
def regimes(index_close: pd.Series, vix: pd.Series | None = None, confirm: int = 3) -> pd.Series:
    """calm / ranging / nervous / free_fall, from data before each bar, confirmed after `confirm` days."""
    c = index_close.dropna()
    sma200 = c.rolling(200).mean()
    vol = c.pct_change().rolling(20).std() * math.sqrt(252) * 100
    v = vix.reindex(c.index).ffill() if vix is not None else vol
    dd = c / c.rolling(252).max() - 1
    raw = pd.Series("ranging", index=c.index)
    raw[(c > sma200 * 1.02) & (v < 20)] = "calm"
    raw[(v >= 22) | ((c < sma200) & (dd > -0.10))] = "nervous"
    raw[(c < sma200) & (dd <= -0.10) & (v >= 25)] = "free_fall"
    raw = raw.shift(1)                     # decided with yesterday's data
    out, cur, streak, cand = [], None, 0, None
    for x in raw.fillna("ranging").values:
        if x == cand:
            streak += 1
        else:
            cand, streak = x, 1
        if cur is None or (streak >= confirm and cand != cur):
            cur = cand
        out.append(cur)
    return pd.Series(out, index=c.index)


def permutation_p(rule_key: str, c: pd.DataFrame, h: pd.DataFrame, l: pd.DataFrame, n_perm: int = 100,
                  n_stocks: int = 80, seed: int = 11) -> dict:
    """Shuffle the ORDER of trading days (the same shuffle for every stock, so cross-stock correlation survives)
    and rebuild prices. Every time-series pattern is destroyed; daily-move statistics are kept.
    p = share of shuffled histories where the rule's excess Sharpe >= the real one."""
    rng = np.random.default_rng(seed)
    cols = rng.choice(c.columns, size=min(n_stocks, len(c.columns)), replace=False)
    cc, hh, ll = c[cols].dropna(axis=0, how="all"), h[cols], l[cols]
    hh, ll = hh.reindex(cc.index), ll.reindex(cc.index)

    def score(c_, h_, l_):
        r = c_.pct_change()
        net, _, _ = portfolio(rules(c_, h_, l_)[rule_key][1], r)
        ex = net - r.mean(axis=1).fillna(0.0)
        return float(ex.mean() / ex.std() * math.sqrt(252)) if ex.std() > 0 else 0.0

    real = score(cc, hh, ll)
    lr = np.log(cc).diff().iloc[1:]
    up = (np.log(hh) - np.log(cc)).iloc[1:]
    dn = (np.log(ll) - np.log(cc)).iloc[1:]
    start = np.log(cc.iloc[0])
    beat = 0
    for _ in range(n_perm):
        order = rng.permutation(len(lr))
        lp = lr.iloc[order].fillna(0.0).cumsum() + start
        cp = np.exp(lp)
        cp.index = lr.index
        hp = np.exp(lp + up.iloc[order].fillna(0.0).values)
        lp_ = np.exp(lp + dn.iloc[order].fillna(0.0).values)
        hp.index = lp_.index = lr.index
        mask = cc.iloc[1:].isna()          # keep listing gaps where they were
        cp, hp, lp_ = cp.mask(mask), hp.mask(mask), lp_.mask(mask)
        if score(cp, hp, lp_) >= real:
            beat += 1
    return dict(real_excess_sharpe=round(real, 2), permutations=n_perm, beat=beat, p_value=round((beat + 1) / (n_perm + 1), 3))


# ------------------------------------------------------------------ trial log
def _log_trial(row: dict) -> None:
    TRIALS.parent.mkdir(parents=True, exist_ok=True)
    new = not TRIALS.exists()
    with TRIALS.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def trial_count() -> int:
    if not TRIALS.exists():
        return 0
    return max(0, sum(1 for _ in TRIALS.open()) - 1)


# ------------------------------------------------------------------ run
UNIVERSES = {
    "us": dict(bench="SPY", vix="^VIX", label="S&P 500"),
    "india": dict(bench="^NSEI", vix="^INDIAVIX", label="Nifty 100"),
}


def panel(market: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Series, pd.Series | None, list[str]]:
    U = UNIVERSES[market]
    if market == "us":
        tickers = load_universe().ticker.tolist()
    else:
        from .markets import NIFTY50, NIFTY_NEXT50
        tickers = [f"{s}.NS" for s in NIFTY50 + NIFTY_NEXT50]
    px = download(tickers + [U["bench"], U["vix"]], period="10y", max_age_min=720)
    closes, highs, lows = {}, {}, {}
    for t in tickers:
        d = frame(px, t)
        if d is None or len(d) < 600:
            continue
        closes[t], highs[t], lows[t] = d["Close"], d["High"], d["Low"]
    c = pd.DataFrame(closes).sort_index()
    h = pd.DataFrame(highs).reindex(c.index)
    l = pd.DataFrame(lows).reindex(c.index)
    bench = frame(px, U["bench"])["Close"].reindex(c.index).ffill()
    vx = frame(px, U["vix"])
    vix = vx["Close"].reindex(c.index).ffill() if vx is not None else None
    return c, h, l, bench, vix, list(c.columns)


def run(market: str = "us") -> dict:
    print(f"[research] building {UNIVERSES[market]['label']} panel…", file=sys.stderr)
    c, h, l, bench, vix, names = panel(market)
    ret = c.pct_change()
    ew = ret.mean(axis=1).fillna(0.0)                      # equal-weight market: the honest benchmark
    cut = c.index[int(len(c) * 0.7)]
    reg = regimes(bench, vix)
    R = rules(c, h, l)
    prior = trial_count()
    results = []
    for key, (desc, sig) in R.items():
        net, w, trades = portfolio(sig, ret)
        tr, te = net[net.index < cut], net[net.index >= cut]
        s_tr, s_te, s_all = stats(tr, ew), stats(te, ew), stats(net, ew)
        by_reg = {}
        for g in ("calm", "ranging", "nervous", "free_fall"):
            m = reg.reindex(net.index) == g
            if m.sum() > 60:
                rr, bb = net[m], ew[m]
                by_reg[g] = dict(days=int(m.sum()), ann_ret=round(float(rr.mean() * 252) * 100, 1),
                                 excess=round(float((rr - bb).mean() * 252) * 100, 1),
                                 sharpe=round(float(rr.mean() / rr.std() * math.sqrt(252)), 2) if rr.std() > 0 else 0)
        results.append(dict(key=key, rule=desc, trades=trades, train=s_tr, test=s_te, full=s_all, regimes=by_reg,
                            exposure=round(float((w.sum(axis=1) > 0).mean()) * 100)))
    # deflated Sharpe against EVERY trial ever run (this batch + history)
    n_trials = prior + len(results)
    srs = np.array([r["full"].get("sr_daily", 0) for r in results])
    sr_std = float(srs.std()) or 1e-6
    for r in results:
        f = r["full"]
        try:
            r["deflated_sharpe"] = round(float(qm.research.deflated_sharpe_ratio(f["sr_daily"], max(n_trials, 2), sr_std, f["n"],
                                                                                 f["skew"], f["kurt"])), 3)
        except Exception:
            r["deflated_sharpe"] = None
        reasons = []
        perm = None
        if r["train"].get("t_excess", 0) > 2:          # only worth the compute for real candidates
            print(f"[research] permutation test: {r['key']}…", file=sys.stderr)
            perm = permutation_p(r["key"], c, h, l)
            if perm["p_value"] >= 0.01:
                reasons.append(f"permutation p={perm['p_value']} (noise did as well {perm['beat']}/{perm['permutations']} times)")
        r["permutation"] = perm
        if r["trades"] < 100: reasons.append(f"only {r['trades']} trades")
        if r["train"].get("t_excess", 0) <= 3: reasons.append(f"train t-stat {r['train'].get('t_excess')} ≤ 3")
        if r["test"].get("t_excess", 0) <= 1.5: reasons.append(f"untouched 30% t-stat {r['test'].get('t_excess')} ≤ 1.5")
        if (r["train"].get("excess_ann", 0) > 0) != (r["test"].get("excess_ann", 0) > 0): reasons.append("flips sign out of sample")
        if (r["deflated_sharpe"] or 0) < 0.95: reasons.append(f"deflated Sharpe {r['deflated_sharpe']} < 0.95 after {n_trials} trials")
        r["verdict"] = "ACCEPTED" if not reasons else "REJECTED"
        r["reasons"] = reasons
        for k in ("train", "test", "full"):
            for x in ("sr_daily", "skew", "kurt"):
                r[k].pop(x, None)
        _log_trial(dict(when=stamp(), market=market, rule=r["key"], trades=r["trades"], train_t=r["train"].get("t_excess"),
                        test_t=r["test"].get("t_excess"), test_excess=r["test"].get("excess_ann"),
                        deflated_sharpe=r["deflated_sharpe"], perm_p=(perm or {}).get("p_value"),
                        verdict=r["verdict"], reasons="; ".join(reasons)))
    # playbook: best accepted rule per regime by in-regime Sharpe; free fall opens nothing
    playbook = {}
    for g in ("calm", "ranging", "nervous"):
        cands = [r for r in results if r["verdict"] == "ACCEPTED" and g in r["regimes"]]
        best = max(cands, key=lambda r: r["regimes"][g]["sharpe"], default=None)
        playbook[g] = dict(rule=best["key"], desc=best["rule"], sharpe=best["regimes"][g]["sharpe"]) if best else None
    playbook["free_fall"] = dict(rule=None, desc="Open nothing new. Manage exits only.")
    now_reg = reg.iloc[-1]
    ewst = stats(ew, ew * 0)
    out = dict(generated_at=stamp(), market=market, universe=UNIVERSES[market]["label"], stocks=len(names),
               period=f"{c.index[0].date()} → {c.index[-1].date()}", split=str(cut.date()), cost_bps=COST_BPS,
               trials_total=n_trials, regime_now=now_reg, regime_history=reg.tail(60).value_counts().to_dict(),
               benchmark=dict(cagr=ewst.get("cagr"), sharpe=ewst.get("sharpe"), max_dd=ewst.get("max_dd")),
               results=sorted(results, key=lambda r: (r["verdict"] != "ACCEPTED", -(r["test"].get("t_excess") or 0))),
               playbook=playbook, bias_note="Universe is today's index members (survivorship bias flatters long-only rules).")
    write_json(DATA / f"research_{market}.json", out)
    return out


def print_table(out: dict) -> None:
    print(f"{out['universe']} · {out['stocks']} stocks · {out['period']} · split {out['split']} · costs {out['cost_bps']}bps/side · "
          f"{out['trials_total']} trials logged · regime now: {out['regime_now']}")
    print(f"{'RULE':20} {'TRADES':>7} {'TRAIN t':>8} {'TEST t':>7} {'TEST exc%':>9} {'DSR':>6}  VERDICT")
    for r in out["results"]:
        print(f"{r['key']:20} {r['trades']:>7} {r['train'].get('t_excess', '-'):>8} {r['test'].get('t_excess', '-'):>7} "
              f"{r['test'].get('excess_ann', '-'):>9} {str(r['deflated_sharpe']):>6}  {r['verdict']}  {'; '.join(r['reasons'])[:70]}")
    print("PLAYBOOK:", {k: (v or {}).get("rule") for k, v in out["playbook"].items()})
