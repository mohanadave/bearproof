"""Paths, defaults and the risk mandate. One source of truth for every number the desk enforces."""
from __future__ import annotations

import copy
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PT = ZoneInfo(os.environ.get("BEARPROOF_TZ", "America/Los_Angeles"))
ET = ZoneInfo("America/New_York")

HOME = Path(os.environ.get("BEARPROOF_HOME", Path.home() / ".bearproof")).expanduser()
DATA = HOME / "data"
CACHE = HOME / "cache"
REPORTS = HOME / "reports"
LOGS = HOME / "logs"
CONFIG_FILE = HOME / "config.json"
PORTFOLIO_FILE = HOME / "portfolio.json"
LEDGER_FILE = HOME / "ledger.jsonl"
DASHBOARD_FILE = HOME / "dashboard.html"
REPO = Path(__file__).resolve().parent.parent

DEFAULTS: dict = {
    "capital_usd": 10000,
    "market": "US",
    "universe": "sp500",
    "extra_tickers": [],
    "risk": {
        "risk_per_trade_pct": 1.0,          # loss if one stop is hit
        "max_total_open_risk_pct": 5.0,     # loss if EVERY stop is hit at once
        "hard_portfolio_drawdown_pct": 10.0,  # circuit breaker: no new trades
        "max_position_pct": 20.0,
        "max_positions": 8,
        "max_per_sector": 2,
        "atr_stop_multiple": 2.0,
        "max_stop_distance_pct": 8.0,
        "min_stop_distance_pct": 3.0,
        "min_target_gain_pct": 5.0,
        "min_reward_risk": 2.0,
        "max_risk_factor": 7.0,
        "max_atr_pct": 4.5,
        "avoid_earnings_within_days": 5,
    },
    # Growth track: steady multi-year compounders that swing hard day to day (typical of AI/tech leaders).
    # Wider stop so normal noise doesn't shake us out, SMALLER position so a stop-out still costs only
    # risk_per_trade_pct of capital. Portfolio limits (5% total risk, 10% breaker) are unchanged.
    "growth_track": {
        "max_atr_pct": 9.0, "atr_stop_multiple": 2.5, "max_stop_distance_pct": 15.0, "min_target_gain_pct": 10.0,
        "min_r2_2y": 0.60, "min_cagr_2y_pct": 20.0, "max_positions": 3,
    },
    "screen": {"technical_shortlist": 60, "final_candidates": 15, "min_price": 10,
               "min_avg_dollar_volume": 50_000_000},
    "dividends": {"min_yield_pct": 2.5, "deep_check": 45, "top": 20},
    "integrations": {
        "vibe_trading_dir": "", "ai_trader_dir": "", "claude_cli": "claude",
        "claude_model": "claude-opus-5-5",
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


PROFILES = {
    # Every profile keeps the 10% hard circuit breaker; only how fast you get there changes.
    "conservative": dict(label="Conservative", risk=dict(risk_per_trade_pct=0.5, max_total_open_risk_pct=3.0, max_positions=6,
                         max_stop_distance_pct=6.0, max_risk_factor=5.0), growth_track=dict(max_positions=1),
                         note="Half-size trades, tight stops, max 3% at risk. For capital you can't afford to lose."),
    "balanced": dict(label="Balanced", risk={}, growth_track={},
                     note="1% risk per trade, max 5% at risk, stops ≤ 8%. The default."),
    "aggressive": dict(label="Aggressive", risk=dict(risk_per_trade_pct=1.5, max_total_open_risk_pct=8.0, max_positions=10,
                       max_stop_distance_pct=10.0, max_risk_factor=8.0, max_per_sector=3), growth_track=dict(max_positions=4),
                       note="1.5% per trade, max 8% at risk, wider stops. Bigger swings; still capped by the 10% breaker."),
}
GATE_MODES = {
    "auto": "Follow the market gate (recommended).",
    "defensive": "Always defensive: half size, max 2 new buys, whatever the market does.",
    "bold": "One notch bolder in shaky markets. Never overrides crash or missing data.",
}


def risk_from_level(level: float) -> dict:
    """Risk tolerance slider 1 (very careful) .. 10 (very bold). The 10% hard breaker never moves."""
    x = (max(1.0, min(10.0, float(level))) - 1) / 9
    lerp = lambda a, b: round(a + (b - a) * x, 2)
    return dict(risk_per_trade_pct=lerp(0.25, 1.5), max_total_open_risk_pct=lerp(2.0, 8.0),
                max_stop_distance_pct=lerp(5.0, 12.0), max_positions=int(round(lerp(4, 12))),
                max_risk_factor=lerp(4.5, 8.5), max_per_sector=2 if x < 0.7 else 3)


LEVEL_OF_PROFILE = {"conservative": 3, "balanced": 5.5, "aggressive": 8.5}


def load_config() -> dict:
    user = {}
    if CONFIG_FILE.exists():
        user = json.loads(CONFIG_FILE.read_text())
    cfg = _merge(DEFAULTS, user)
    if cfg.get("risk_level") is not None:
        cfg["risk"] = dict(cfg["risk"], **risk_from_level(cfg["risk_level"]))
        cfg["growth_track"] = dict(cfg["growth_track"], max_positions=1 if cfg["risk_level"] < 4 else 3 if cfg["risk_level"] < 8 else 4)
    else:
        prof = PROFILES.get(cfg.get("profile", "balanced"), PROFILES["balanced"])
        cfg["risk"] = dict(cfg["risk"], **prof["risk"])
        cfg["growth_track"] = dict(cfg["growth_track"], **prof["growth_track"])
    cfg.setdefault("profile", "balanced")
    cfg.setdefault("gate_mode", "auto")
    return cfg


def ensure_home() -> None:
    for d in (HOME, DATA, CACHE, REPORTS / "premarket", REPORTS / "watch", REPORTS / "world", LOGS):
        d.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text(json.dumps({"capital_usd": DEFAULTS["capital_usd"]}, indent=2))
    if not PORTFOLIO_FILE.exists():
        PORTFOLIO_FILE.write_text(json.dumps(
            {"start_equity": load_config()["capital_usd"], "positions": [], "watchlist": [], "closed": []}, indent=2))


def now_pt() -> datetime:
    return datetime.now(PT)


def stamp() -> str:
    return now_pt().isoformat(timespec="minutes")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def write_json(path: Path, obj) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, default=str))
    tmp.replace(path)  # atomic: the dashboard never reads a half-written file
    return path
