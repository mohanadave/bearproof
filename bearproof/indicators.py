"""Plain technical indicators + a rule-based market-phase segmenter (up / range / down)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def pct(a, b) -> float:
    return float((a / b - 1) * 100) if b else float("nan")


def rsi(close: pd.Series, n: int = 14) -> float:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return float(100 - 100 / (1 + rs.iloc[-1]))


def atr(df: pd.DataFrame, n: int = 14) -> float:
    h, l, c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1 / n, adjust=False).mean().iloc[-1])


def macd_hist(close: pd.Series) -> float:
    m = close.ewm(span=12).mean() - close.ewm(span=26).mean()
    return float((m - m.ewm(span=9).mean()).iloc[-1])


def phases(close: pd.Series, reversal: float = 0.10, trend: float = 0.15) -> list[dict]:
    """Zig-zag segmentation: a pivot forms after a `reversal` move against the leg.
    Legs moving >= `trend` are 'up'/'down', anything smaller is 'range'.
    Purely backward-looking up to each pivot; the final leg is the current phase."""
    c = close.dropna()
    if len(c) < 30:
        return []
    vals = c.values
    pivots, d, ext = [0], 0, 0
    for i in range(1, len(vals)):
        if d == 0:  # wait for the first decisive move away from the start
            if vals[i] >= vals[0] * (1 + reversal):
                d, ext = 1, i
            elif vals[i] <= vals[0] * (1 - reversal):
                d, ext = -1, i
        elif d == 1:
            if vals[i] > vals[ext]:
                ext = i
            elif vals[i] <= vals[ext] * (1 - reversal):
                pivots.append(ext)
                d, ext = -1, i
        else:
            if vals[i] < vals[ext]:
                ext = i
            elif vals[i] >= vals[ext] * (1 + reversal):
                pivots.append(ext)
                d, ext = 1, i
    if pivots[-1] != len(vals) - 1:
        pivots.append(len(vals) - 1)
    out = []
    for a, b in zip(pivots[:-1], pivots[1:]):
        move = vals[b] / vals[a] - 1
        label = "up" if move >= trend else "down" if move <= -trend else "range"
        out.append(dict(start=str(c.index[a].date()), end=str(c.index[b].date()),
                        move_pct=round(move * 100, 1), days=int(b - a), label=label))
    return out


def current_phase(close: pd.Series) -> dict:
    ph = phases(close)
    if not ph:
        return {"label": "unknown"}
    last = ph[-1]
    return {"label": last["label"], "since": last["start"], "move_pct": last["move_pct"], "days": last["days"]}
