"""Builds one self-contained HTML dashboard from the desk's data files."""
from __future__ import annotations

import json
from pathlib import Path

from ..config import DASHBOARD_FILE, DATA, PORTFOLIO_FILE, REPORTS, load_config, read_json, stamp

TEMPLATE = Path(__file__).with_name("template.html")


def _merge_dossiers() -> dict:
    us = read_json(DATA / "dossiers.json", {}) or {}
    ind = read_json(DATA / "dossiers_india.json", {}) or {}
    seen, ds = set(), []
    for d in (us.get("dossiers") or []) + (ind.get("dossiers") or []):
        if d["ticker"] not in seen:
            seen.add(d["ticker"]); ds.append(d)
    return dict(generated_at=us.get("generated_at") or ind.get("generated_at"), dossiers=ds)


def build(out: Path = DASHBOARD_FILE) -> Path:
    alerts_log = REPORTS / "watch" / "alerts.log"
    alerts = alerts_log.read_text().strip().splitlines()[-12:][::-1] if alerts_log.exists() else []
    data = dict(
        built_at=stamp(), capital=load_config()["capital_usd"],
        candidates=read_json(DATA / "candidates_latest.json"), brief=read_json(DATA / "brief_latest.json"),
        macro=read_json(DATA / "macro_latest.json"), world=read_json(DATA / "world_latest.json"),
        dividends=read_json(DATA / "dividends_latest.json"), dividends_brief=read_json(DATA / "dividends_brief.json"),
        watch=read_json(DATA / "watch_latest.json"), portfolio=read_json(PORTFOLIO_FILE),
        ledger=read_json(DATA / "ledger_stats.json"), alerts=alerts,
        theme_ai=read_json(DATA / "theme_ai.json"), theme_ai_brief=read_json(DATA / "theme_ai_brief.json"),
        dossiers=_merge_dossiers(),
        dividends_india=read_json(DATA / "dividends_india.json"),
        research_us=read_json(DATA / "research_us.json"), research_india=read_json(DATA / "research_india.json"),
        etfs=read_json(DATA / "etfs.json"), etfs_brief=read_json(DATA / "etfs_brief.json"),
        india=read_json(DATA / "india.json"), india_brief=read_json(DATA / "india_brief.json"),
    )
    # drop bulky fields the page doesn't use
    for c in (data["candidates"] or {}).get("candidates", []):
        c.get("fund", {}).pop("operatingCashflow", None)
    payload = json.dumps(data, default=str).replace("</", "<\\/")
    html = TEMPLATE.read_text().replace("/*__DATA__*/{}", payload, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(html)
    tmp.replace(out)
    return out
