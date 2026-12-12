"""Tested quant math (quant-trading-math / qtmath) applied to our positions. The LLM never does this arithmetic."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import qtmath as qm


def stock_stats(close: pd.Series, position_value: float) -> dict:
    r = close.pct_change().dropna().tail(252)
    if len(r) < 60:
        return {}
    sigma = float(r.std())
    sr = float(qm.risk.sharpe_ratio(r.values))
    return dict(
        daily_vol_pct=round(sigma * 100, 2),
        var95_1d=round(qm.risk.parametric_var(sigma=sigma, value=position_value), 2),
        es95_1d=round(qm.risk.parametric_es(sigma=sigma, value=position_value), 2),
        var95_10d=round(qm.risk.parametric_var(sigma=sigma * math.sqrt(10), value=position_value), 2),
        sharpe_1y=round(sr * math.sqrt(252), 2),
        psr=round(float(qm.research.probabilistic_sharpe_ratio(sr, 0.0, len(r), float(r.skew()), float(r.kurt()) + 3)), 2),
        max_dd_1y_pct=round(-float(qm.risk.max_drawdown((1 + r).cumprod().values)) * 100, 1),
    )


def portfolio_var(closes: dict[str, pd.Series], values: dict[str, float], confidence: float = 0.95) -> dict:
    """Correlated 1-day VaR / ES of a basket, from the last year of daily returns."""
    names = [k for k in values if k in closes and values[k] > 0]
    if not names:
        return {}
    rets = pd.concat({k: closes[k].pct_change() for k in names}, axis=1).dropna().tail(252)
    w = np.array([values[k] for k in names])
    cov = rets.cov().values
    sigma_dollars = float(math.sqrt(w @ cov @ w))
    total = float(w.sum())
    sigma = sigma_dollars / total
    return dict(value=round(total, 2), names=names,
                var95_1d=round(qm.risk.parametric_var(sigma=sigma, value=total, confidence=confidence), 2),
                es95_1d=round(qm.risk.parametric_es(sigma=sigma, value=total, confidence=confidence), 2),
                avg_correlation=round(float(rets.corr().values[np.triu_indices(len(names), 1)].mean()), 2) if len(names) > 1 else None)


def luck_check(n_tested: int) -> dict:
    return dict(stocks_screened=n_tested,
                expected_false_winners=int(round(qm.statistics.expected_false_wins(n_tested))),
                note=f"Scanning {n_tested} stocks makes ~{int(round(n_tested * 0.05))} look great by pure chance. "
                     "Only names that survive the bear debate count.")
