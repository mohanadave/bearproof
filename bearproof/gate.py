"""Market temperature gate. Decides how much risk the desk may take today.

Fail-closed: if a key input is missing the state is UNKNOWN and no new buys are allowed.
A broken data feed must never look like a calm market.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

# state -> (size multiplier, max new buys, plain-English rule)
POLICY = {
    "RISK_ON":  (1.00, 4, "Healthy market: normal size, up to 4 new buys."),
    "NEUTRAL":  (0.75, 3, "Mixed market: 3/4 size, up to 3 new buys."),
    "CAUTION":  (0.50, 2, "Shaky market: half size, up to 2 new buys, strongest names only."),
    "RISK_OFF": (0.50, 2, "Defensive: half size, max 2 low-beta leaders, protect what we have."),
    "CRASH":    (0.00, 0, "Crash conditions: no new buys. Manage stops only."),
    "UNKNOWN":  (0.00, 0, "Data missing: no new buys until the feed is back."),
}


@dataclass
class Gate:
    state: str
    size_multiplier: float
    max_new_buys: int
    rule: str
    reasons: list
    inputs: dict

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate(spy_last=None, spy_prev=None, spy_sma50=None, spy_sma200=None, spy_sma50_slope=None,
             vix=None, vix3m=None, breadth50=None, breadth200=None) -> Gate:
    inputs = {k: v for k, v in locals().items()}
    reasons: list[str] = []

    def done(state):
        m, n, rule = POLICY[state]
        return Gate(state, m, n, rule, reasons, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in inputs.items()})

    if None in (spy_last, spy_sma50, spy_sma200, vix):
        reasons.append("missing SPY/VIX inputs")
        return done("UNKNOWN")

    spy_1d = (spy_last / spy_prev - 1) * 100 if spy_prev else 0.0
    inverted = vix3m is not None and vix > vix3m

    # crash first
    if spy_1d <= -3.0:
        reasons.append(f"S&P fell {spy_1d:.1f}% in one day")
    if vix >= 35:
        reasons.append(f"VIX {vix:.0f} ≥ 35")
    if inverted and vix >= 28:
        reasons.append("volatility curve inverted with VIX ≥ 28")
    if reasons:
        return done("CRASH")

    below200, below50 = spy_last < spy_sma200, spy_last < spy_sma50
    weak_breadth = breadth50 is not None and breadth50 < 40
    if below200:
        reasons.append("S&P below its 200-day average")
    if vix > 25:
        reasons.append(f"VIX {vix:.1f} > 25")
    if weak_breadth:
        reasons.append(f"only {breadth50:.0f}% of stocks above their 50-day")
    if inverted:
        reasons.append("near-term fear above long-term (VIX curve inverted)")
    if below200 and (vix > 20 or weak_breadth or inverted):
        return done("RISK_OFF")
    if vix > 28:
        return done("RISK_OFF")

    if below50:
        reasons.append("S&P below its 50-day average")
    if vix > 20:
        reasons.append(f"VIX {vix:.1f} > 20")
    if breadth50 is not None and breadth50 < 50:
        reasons.append(f"breadth {breadth50:.0f}% < 50%")
    if below200 or below50 or vix > 20 or inverted or (breadth50 is not None and breadth50 < 50):
        return done("CAUTION")

    trending = spy_sma50 > spy_sma200 and (spy_sma50_slope or 0) > 0
    if trending and vix < 20 and (breadth50 is None or breadth50 >= 55):
        reasons.append("S&P above rising 50-day and 200-day, VIX calm, broad participation")
        return done("RISK_ON")
    reasons.append("no stress, but trend/breadth not convincing")
    return done("NEUTRAL")


ORDER = ["RISK_ON", "NEUTRAL", "CAUTION", "RISK_OFF", "CRASH", "UNKNOWN"]


def apply_mode(g: dict, mode: str) -> dict:
    """User override: 'defensive' never sizes above RISK_OFF; 'bold' relaxes one notch, but CRASH/UNKNOWN stay closed."""
    if not g or mode in (None, "auto"):
        return g
    state = g.get("state", "UNKNOWN")
    new = state
    if mode == "defensive" and ORDER.index(state) < ORDER.index("RISK_OFF"):
        new = "RISK_OFF"
    elif mode == "bold" and state in ("CAUTION", "RISK_OFF"):
        new = ORDER[ORDER.index(state) - 1]
    if new == state:
        return dict(g, mode=mode)
    m, n, rule = POLICY[new]
    return dict(g, state=new, size_multiplier=m, max_new_buys=n, rule=rule + f" (your '{mode}' setting; market says {state})",
                market_state=state, mode=mode)
