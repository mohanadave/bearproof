import numpy as np
import pandas as pd

from bearproof import edge, research


def _panel(n=900, k=12, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2019-01-01", periods=n)
    c = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, (n, k)), axis=0)), index=idx,
                     columns=[f"S{i}" for i in range(k)])
    return c, c * 1.01, c * 0.99


def test_research_rules_have_no_lookahead():
    c, h, l = _panel()
    full = research.rules(c, h, l)
    cut = 700
    part = research.rules(c.iloc[:cut], h.iloc[:cut], l.iloc[:cut])
    for k, (_, sig) in full.items():
        a = part[k][1].iloc[-40:].fillna(0).values
        b = sig.iloc[cut - 40:cut].fillna(0).values
        assert np.array_equal(a, b), k


def test_portfolio_trades_tomorrow_and_pays_costs():
    c, h, l = _panel()
    ret = c.pct_change()
    sig = (c > c.rolling(50).mean()).astype(float)
    net, w, trades = research.portfolio(sig, ret)
    free, _, _ = research.portfolio(sig, ret, cost_bps=0)
    assert (free - net).sum() > 0 and trades > 0
    # weights today come from yesterday's signal
    assert np.allclose((w > 0).astype(float).values[1:], sig.shift(1).fillna(0).values[1:] * (w.sum(axis=1).values[1:, None] > 0))


def test_random_noise_is_rejected():
    c, h, l = _panel(n=1200, k=30, seed=4)
    r = c.pct_change()
    ew = r.mean(axis=1).fillna(0)
    net, _, _ = research.portfolio(research.rules(c, h, l)["trend_200"][1], r)
    assert research.stats(net, ew)["t_excess"] < 3   # no fake POSITIVE edge on a random walk (cash drag can make it negative)


def test_wilson_interval():
    lo, hi = edge.wilson(0.5, 100)
    assert 0.39 < lo < 0.41 and 0.59 < hi < 0.61
    lo2, hi2 = edge.wilson(0.5, 4)
    assert hi2 - lo2 > hi - lo   # fewer samples, wider range


def test_triple_barrier_first_touch():
    idx = pd.bdate_range("2024-01-01", periods=8)
    up = pd.DataFrame({"Close": [100, 101, 106, 90, 90, 90, 90, 90], "High": [100, 101, 106, 90, 90, 90, 90, 90],
                       "Low": [100, 100, 100, 85, 90, 90, 90, 90]}, index=idx)
    tb = edge.triple_barrier(up, up_pct=5, dn_pct=5, horizon=5)
    assert tb["label"].iloc[0] == 1 and tb["ret"].iloc[0] == 5   # target (day 2) came before the stop (day 3)
