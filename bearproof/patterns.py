"""Pattern memory: 'what happened the last times the chart looked like this?'

An instance-based (k-nearest-neighbour) analog forecaster. The recent 10-day path of
volatility-scaled returns is matched against every past window of the same stock; the
forward 10-day outcomes of the closest matches give a median move and a likely range.
Each memory is weighted by closeness AND by its own track record (how well that memory's
neighbourhood predicted direction out-of-sample), so unreliable patterns fade.

Honesty rules: strictly no look-ahead (a window's outcome is only usable once it is fully
in the past), and we always report the forecaster's own out-of-sample hit rate, versus the naive
"always guess the usual direction" baseline, counting overlapping outcomes as one. If it
can't beat that with statistical confidence, the dashboard says it is not reliable.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WIN, FWD, K = 10, 10, 25


def _features(close: pd.Series) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    c = close.dropna().values.astype(float)
    r = np.diff(np.log(c))
    vol = pd.Series(r).rolling(60, min_periods=20).std().bfill().values
    z = r / np.where(vol > 0, vol, np.nan)
    n = len(z) - WIN + 1
    X = np.lib.stride_tricks.sliding_window_view(z, WIN)          # window ending at return index i+WIN-1
    end_px = c[WIN:WIN + n]                                          # close at the end of each window
    fwd_ret = np.full(n, np.nan)
    fwd_hi = np.full(n, np.nan)
    fwd_lo = np.full(n, np.nan)
    for i in range(n):
        j = WIN + i
        if j + FWD < len(c):
            seg = c[j + 1:j + 1 + FWD]
            fwd_ret[i] = seg[-1] / c[j] - 1
            fwd_hi[i] = seg.max() / c[j] - 1
            fwd_lo[i] = seg.min() / c[j] - 1
    return X, fwd_ret, fwd_hi, fwd_lo


def _predict(X, fwd_ret, fwd_hi, fwd_lo, rel, t: int):
    """Forecast for window t using only windows whose outcome finished before t."""
    usable = np.arange(0, max(0, t - FWD))
    usable = usable[~np.isnan(fwd_ret[usable]) & ~np.isnan(X[usable]).any(axis=1)]
    if len(usable) < 100 or np.isnan(X[t]).any():
        return None
    d = np.sqrt(((X[usable] - X[t]) ** 2).sum(axis=1))
    nn = usable[np.argsort(d)[:K]]
    w = 1 / (np.sort(d)[:K] + 1e-6) * rel[nn]
    w = w / w.sum()
    return dict(ret=float((w * fwd_ret[nn]).sum()), hi=float(np.quantile(fwd_hi[nn], 0.7)),
                lo=float(np.quantile(fwd_lo[nn], 0.3)), nn=nn)


def forecast(close: pd.Series, oos_days: int = 750) -> dict | None:
    if close.dropna().shape[0] < 400:
        return None
    X, fr, fh, fl = _features(close)
    n = len(X)
    rel = np.ones(n)
    hits, tested, ups = 0, 0, 0
    start = max(150, n - oos_days - FWD)
    # walk forward: predict, then (once the outcome is known) score and update memory reliability
    pending = []
    for t in range(start, n):
        p = _predict(X, fr, fh, fl, rel, t)
        if p is not None and not np.isnan(fr[t]):
            pending.append((t, p))
        while pending and pending[0][0] + FWD < t:
            tt, pp = pending.pop(0)
            ok = np.sign(pp["ret"]) == np.sign(fr[tt])
            hits += int(ok)
            tested += 1
            ups += int(fr[tt] > 0)
            # memories that pointed the right way gain weight, wrong ones lose it
            right = np.sign(fr[pp["nn"]]) == np.sign(fr[tt])
            rel[pp["nn"]] = np.clip(rel[pp["nn"]] * np.where(right, 1.05, 0.95), 0.2, 5)
    now = _predict(X, fr, fh, fl, rel, n - 1)
    if now is None:
        return None
    hit = hits / tested if tested else None
    # Overlapping 10-day outcomes are not independent: ~1 independent test per FWD days.
    # And it must beat the naive "always guess the usual direction" baseline, not 50%.
    n_eff = tested / FWD
    base = max(ups / tested, 1 - ups / tested) if tested else 0.5
    z = (hit - base) / np.sqrt(base * (1 - base) / n_eff) if tested and 0 < base < 1 and n_eff > 0 else 0.0
    return dict(horizon_days=FWD, median_move_pct=round(now["ret"] * 100, 1),
                likely_high_pct=round(now["hi"] * 100, 1), likely_low_pct=round(now["lo"] * 100, 1),
                oos_hit_rate=round(hit, 2) if hit is not None else None, naive_hit_rate=round(base, 2),
                oos_tests=tested, independent_tests=int(n_eff), edge_z=round(float(z), 2),
                trustworthy=bool(n_eff >= 30 and z > 1.65))
