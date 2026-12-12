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


def load_config() -> dict:
    user = {}
    if CONFIG_FILE.exists():
        user = json.loads(CONFIG_FILE.read_text())
    return _merge(DEFAULTS, user)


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
