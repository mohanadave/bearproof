import numpy as np
import pandas as pd
import pytest

from bearproof import gate, lab, patterns, risk
from bearproof.config import DEFAULTS
from bearproof.indicators import phases
from bearproof.validate import validate

R = DEFAULTS["risk"]


def _ohlc(close):
    c = pd.Series(close, index=pd.bdate_range("2016-01-01", periods=len(close)))
    return pd.DataFrame({"Open": c.shift(1).fillna(c.iloc[0]), "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1e6})


# ---------------------------------------------------------------- risk
def test_plan_respects_mandate():
    p = risk.plan(price=100, atr=2, sma20=98, capital=10_000, risk=R)
    assert p["stop_loss"] < p["entry_zone"][0]
    assert -p["stop_pct"] <= R["max_stop_distance_pct"]
    assert p["target1_pct"] >= R["min_target_gain_pct"]
    assert p["reward_risk"] >= R["min_reward_risk"]
    assert p["dollar_risk"] <= 10_000 * R["risk_per_trade_pct"] / 100 + 1e-6
    assert p["position_value"] <= 10_000 * R["max_position_pct"] / 100 + 1e-6


def test_stop_capped_at_8pct_for_volatile_stock():
    p = risk.plan(price=100, atr=10, sma20=90, capital=10_000, risk=R)
    assert -p["stop_pct"] <= 8.0 + 1e-9


def test_size_multiplier_halves_risk():
    full = risk.plan(price=50, atr=1, sma20=49, capital=10_000, risk=R)
    half = risk.plan(price=50, atr=1, sma20=49, capital=10_000, risk=R, size_multiplier=0.5)
    assert half["dollar_risk"] <= full["dollar_risk"] / 2 + 50


def test_never_add_to_loser():
    pos = dict(entry=100, stop=94, initial_stop=94, shares=10, target1=112)
    assert risk.action(pos, 97, gate_state="RISK_ON")["action"] == "HOLD"
    assert risk.action(pos, 93.9)["action"] == "EXIT"
    assert risk.action(pos, 112.5)["action"] == "TRIM"
    assert risk.action(pos, 107, gate_state="RISK_ON")["action"] == "ADD"
    assert risk.action(pos, 107, gate_state="RISK_OFF")["action"] == "HOLD"


def test_open_risk():
    assert risk.open_risk([dict(entry=100, stop=95, shares=10), dict(entry=50, stop=48, shares=5)]) == 60


# ---------------------------------------------------------------- gate
def test_gate_fails_closed():
    g = gate.evaluate(spy_last=500, spy_sma50=490, spy_sma200=480, vix=None)
    assert g.state == "UNKNOWN" and g.max_new_buys == 0


def test_gate_states():
    calm = gate.evaluate(spy_last=500, spy_prev=499, spy_sma50=490, spy_sma200=470, spy_sma50_slope=5, vix=14, vix3m=17, breadth50=65)
    assert calm.state == "RISK_ON"
    crash = gate.evaluate(spy_last=480, spy_prev=500, spy_sma50=490, spy_sma200=470, vix=30, vix3m=26)
    assert crash.state == "CRASH" and crash.max_new_buys == 0
    off = gate.evaluate(spy_last=460, spy_prev=461, spy_sma50=480, spy_sma200=470, vix=23, vix3m=24, breadth50=35)
    assert off.state == "RISK_OFF"


# ---------------------------------------------------------------- no look-ahead
def test_lab_has_no_lookahead():
    """Changing the final bar must not change any earlier strategy return."""
    rng = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.01, 1500)))
    df = _ohlc(close)
    df2 = df.copy()
    df2.iloc[-1, df2.columns.get_loc("Close")] *= 1.5
    for name, fn in lab.STRATEGIES.items():
        a = lab.run(df, fn(df)).iloc[:-1]
        b = lab.run(df2, fn(df2)).iloc[:-1]
        assert np.allclose(a.values, b.values), name


def test_lab_runs_and_reports_luck():
    rng = np.random.default_rng(2)
    df = _ohlc(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, 2000))))
    r = lab.evaluate(df, df["Close"])
    assert r["votes_total"] == len(lab.STRATEGIES)
    assert "verdict" in r and all("deflated_sharpe" in s for s in r["strategies"])


@pytest.mark.parametrize("seed", [3, 4, 5, 6, 7])
def test_pattern_memory_is_honest_on_noise(seed):
    rng = np.random.default_rng(seed)
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 1500))), index=pd.bdate_range("2019-01-01", periods=1500))
    f = patterns.forecast(close)
    assert f is not None and f["oos_tests"] > 0
    assert not f["trustworthy"]  # random walk: there is no edge, and the forecaster must admit it


def test_phases_labels():
    up = list(np.linspace(100, 140, 120)) + list(np.linspace(140, 110, 60))
    ph = phases(pd.Series(up, index=pd.bdate_range("2024-01-01", periods=len(up))))
    assert ph[0]["label"] == "up" and ph[-1]["label"] == "down"


# ---------------------------------------------------------------- validator
def _brief(**over):
    p = dict(ticker="ICE", sector="Financials", action="BUY", rank=1, conviction=7, risk=2, buy_zone=[178.3, 180.0],
             stop=172.26, stop_limit=170.54, t1=193.02, t2=203.4, hold="3-6 wks", shares=7, cost=1254,
             why=["a", "b"], bear=["x", "y"], kill_switch="k", indicators={})
    p.update(over)
    return {"date": "2026-12-12", "picks": [p], "risk": {"open_risk_usd": round((179.15 - p["stop"]) * p["shares"], 2)}}


DOSS = {"ICE": {"verdict": {"score": 80, "word": "Strong", "bad": 0}, "marks": []}}
CANDS = {"gate": {"state": "RISK_OFF", "max_new_buys": 2, "size_multiplier": 0.5},
         "candidates": [{"ticker": "ICE", "tech": {"price": 180.04}, "plan": {"stop_loss": 172.26}}]}


def test_validator_accepts_good_brief():
    assert validate(_brief(), CANDS, {"positions": [], "start_equity": 10_000}, DOSS) == []


@pytest.mark.parametrize("over,needle", [
    (dict(stop=160.0), "stop is"),
    (dict(shares=40), "per-trade budget"),
    (dict(t1=184.0), "target 1"),
    (dict(conviction=5), "conviction"),
    (dict(stop=173.5), None),  # tightening is allowed
    (dict(stop=171.0), "wider than the screener"),
])
def test_validator_rejects_unsafe(over, needle):
    errs = validate(_brief(**over), CANDS, {"positions": [], "start_equity": 10_000}, DOSS)
    if needle is None:
        assert not any("stop" in e and "wider" in e for e in errs)
    else:
        assert any(needle in e for e in errs), errs


def test_validator_enforces_gate_limit():
    b = _brief()
    b["picks"] = b["picks"] * 3
    errs = validate(b, CANDS, {"positions": [], "start_equity": 10_000}, DOSS)
    assert any("gate allows" in e for e in errs)


def test_validator_requires_dossier():
    errs = validate(_brief(), CANDS, {"positions": [], "start_equity": 10_000}, {})
    assert any("dossier" in e for e in errs)


def test_growth_track_wider_stop_same_dollar_risk():
    G = DEFAULTS["growth_track"]
    core = risk.plan(price=100, atr=7, sma20=95, capital=10_000, risk=R)
    gro = risk.plan(price=100, atr=7, sma20=95, capital=10_000, risk=R, track="growth", growth=G)
    assert -core["stop_pct"] <= 8.0 + 1e-9 and -gro["stop_pct"] <= 15.0 + 1e-9
    assert -gro["stop_pct"] > -core["stop_pct"]            # wider stop
    assert gro["shares"] < core["shares"]                   # smaller position
    assert gro["dollar_risk"] <= 10_000 * R["risk_per_trade_pct"] / 100 + 1e-6   # same max loss
    assert gro["target1_pct"] >= G["min_target_gain_pct"]
