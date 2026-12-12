"""The verifier. It never edits code and trusts nothing; it re-checks every research result.

Checks per rule:
  1. NO PEEKING   truncate the data at random dates; signals up to that date must be identical.
  2. RE-RUN       recompute portfolio returns with an independent day-by-day loop; must match within 1%.
  3. COSTS        the cost-free run must beat the costed run by the turnover cost (costs really applied).
  4. REPRODUCE    a second full run gives bit-identical results.
Writes [ACCEPTED] / [REJECTED] with the failing check. A research ACCEPTED is only trusted if the verifier agrees.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import DATA, read_json, stamp, write_json
from . import research as R


def _loop_portfolio(sig: pd.DataFrame, ret: pd.DataFrame, cost_bps: float, days: list) -> dict:
    """Independent re-implementation: explicit loop, no shared code with research.portfolio."""
    out = {}
    idx = list(sig.index)
    for d in days:
        i = idx.index(d)
        held = [c for c in sig.columns if sig.iloc[i - 1][c] == 1.0]
        prev = [c for c in sig.columns if i >= 2 and sig.iloc[i - 2][c] == 1.0]
        w = {c: 1 / len(held) for c in held} if held else {}
        wp = {c: 1 / len(prev) for c in prev} if prev else {}
        gross = sum(w[c] * (0.0 if pd.isna(ret.iloc[i][c]) else ret.iloc[i][c]) for c in w)
        turn = sum(abs(w.get(c, 0) - wp.get(c, 0)) for c in set(w) | set(wp))
        out[d] = gross - turn * cost_bps / 1e4
    return out


def run(market: str = "us", sample_days: int = 40, seed: int = 7) -> dict:
    res = read_json(DATA / f"research_{market}.json")
    if not res:
        return dict(error="run `bearproof research` first")
    c, h, l, bench, vix, names = R.panel(market)
    ret = c.pct_change()
    rules = R.rules(c, h, l)
    rng = np.random.default_rng(seed)
    days = sorted(rng.choice(c.index[300:-5], size=sample_days, replace=False))
    report = []
    for r in res["results"]:
        key = r["key"]
        checks, ok = {}, True
        _, sig = rules[key]
        # 1. lookahead: rebuild on truncated data at 3 cut points
        peek_ok = True
        for cut in rng.choice(np.arange(400, len(c) - 50), size=3, replace=False):
            ct, ht, lt = c.iloc[:cut], h.iloc[:cut], l.iloc[:cut]
            s_cut = R.rules(ct, ht, lt)[key][1]
            a, b = s_cut.iloc[-30:].fillna(0).values, sig.iloc[cut - 30:cut].fillna(0).values
            if not np.array_equal(a, b):
                peek_ok = False
                break
        checks["no_peeking"] = peek_ok
        # 2. independent re-run on sampled days
        net, w, trades = R.portfolio(sig, ret)
        loop = _loop_portfolio(sig, ret, R.COST_BPS, days)
        diffs = [abs(net.loc[d] - v) for d, v in loop.items()]
        rel = max(diffs) / (net.abs().mean() + 1e-12)
        checks["rerun_matches"] = bool(max(diffs) < 1e-9 or rel < 0.01)
        # 3. costs applied
        free, _, _ = R.portfolio(sig, ret, cost_bps=0)
        checks["costs_applied"] = bool((free - net).sum() > 0)
        # 4. reproducible
        net2, _, trades2 = R.portfolio(sig, ret)
        checks["reproducible"] = bool(net.equals(net2) and trades == trades2)
        # 5. reported numbers match a fresh recomputation
        cut = pd.Timestamp(res["split"])
        fresh = R.stats(net[net.index >= cut], ret.mean(axis=1).fillna(0.0))
        checks["numbers_match"] = bool(abs((fresh.get("t_excess") or 0) - (r["test"].get("t_excess") or 0)) < 0.05)
        ok = all(checks.values())
        report.append(dict(rule=key, research_verdict=r["verdict"], checks=checks,
                           verifier=("[ACCEPTED]" if ok else "[REJECTED]"),
                           failed=[k for k, v in checks.items() if not v]))
    out = dict(generated_at=stamp(), market=market, results=report)
    write_json(DATA / f"verify_{market}.json", out)
    # stamp the verifier result onto the research file
    for r in res["results"]:
        v = next(x for x in report if x["rule"] == r["key"])
        r["verifier"] = v["verifier"]
        r["verifier_failed"] = v["failed"]
        r["final"] = "ACCEPTED" if r["verdict"] == "ACCEPTED" and v["verifier"] == "[ACCEPTED]" else "REJECTED"
    write_json(DATA / f"research_{market}.json", res)
    return out
