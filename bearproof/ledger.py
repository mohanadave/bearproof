"""Track record. Every BUY/WATCH call is logged with its plan; later we score what really
happened (target first? stop first? best/worst excursion) so the desk learns whether its
conviction scores mean anything. Fewer than 30 resolved calls = 'not enough evidence yet'."""
from __future__ import annotations

import json
from datetime import date

import pandas as pd

from .config import DATA, LEDGER_FILE, read_json, stamp, write_json
from .data import download, frame

MIN_SAMPLES = 30
HORIZON = 30  # trading days before an unresolved call is closed at market


def _load() -> list[dict]:
    if not LEDGER_FILE.exists():
        return []
    return [json.loads(l) for l in LEDGER_FILE.read_text().splitlines() if l.strip()]


def record(brief: dict | None = None) -> int:
    brief = brief or read_json(DATA / "brief_latest.json")
    if not brief:
        return 0
    rows = _load()
    seen = {(r["date"], r["ticker"], r["action"]) for r in rows}
    n = 0
    with LEDGER_FILE.open("a") as fh:
        for p in brief.get("picks", []):
            key = (brief["date"], p["ticker"], p["action"])
            if key in seen or p.get("action") != "BUY":
                continue
            lo, hi = p["buy_zone"]
            fh.write(json.dumps(dict(date=brief["date"], ticker=p["ticker"], action=p["action"],
                                     conviction=p.get("conviction"), risk=p.get("risk"), entry=round((lo + hi) / 2, 2),
                                     zone=[lo, hi], stop=p["stop"], t1=p["t1"], sector=p.get("sector"))) + "\n")
            n += 1
    return n


def score() -> dict:
    rows = _load()
    if not rows:
        out = dict(generated_at=stamp(), calls=0, resolved=0, enough=False, rows=[])
        write_json(DATA / "ledger_stats.json", out)
        return out
    px = download(sorted({r["ticker"] for r in rows}), period="1y", max_age_min=120)
    scored = []
    for r in rows:
        df = frame(px, r["ticker"])
        if df is None:
            continue
        after = df[df.index.date > date.fromisoformat(r["date"])]
        filled = after[(after["Low"] <= r["zone"][1])]
        res = dict(r, status="pending", filled=not filled.empty)
        if filled.empty:
            res["status"] = "never filled" if len(after) > 5 else "pending"
            scored.append(res)
            continue
        live = after.loc[filled.index[0]:].head(HORIZON)
        hit_stop = live.index[live["Low"] <= r["stop"]]
        hit_t1 = live.index[live["High"] >= r["t1"]]
        first_stop = hit_stop[0] if len(hit_stop) else None
        first_t1 = hit_t1[0] if len(hit_t1) else None
        e = r["entry"]
        res.update(mfe_pct=round((live["High"].max() / e - 1) * 100, 1), mae_pct=round((live["Low"].min() / e - 1) * 100, 1),
                   days=len(live))
        if first_t1 is not None and (first_stop is None or first_t1 < first_stop):
            res.update(status="target hit", ret_pct=round((r["t1"] / e - 1) * 100, 1))
        elif first_stop is not None:
            res.update(status="stopped", ret_pct=round((r["stop"] / e - 1) * 100, 1))
        elif len(live) >= HORIZON:
            res.update(status="timed out", ret_pct=round((float(live["Close"].iloc[-1]) / e - 1) * 100, 1))
        else:
            res.update(status="open", ret_pct=round((float(live["Close"].iloc[-1]) / e - 1) * 100, 1))
        scored.append(res)
    done = [s for s in scored if s["status"] in ("target hit", "stopped", "timed out")]
    by_conv = {}
    for s in done:
        b = "8-10" if (s.get("conviction") or 0) >= 8 else "7"
        by_conv.setdefault(b, []).append(s)
    out = dict(
        generated_at=stamp(), calls=len(scored), resolved=len(done), enough=len(done) >= MIN_SAMPLES,
        win_rate=round(sum(s["status"] == "target hit" for s in done) / len(done) * 100, 1) if done else None,
        avg_ret_pct=round(sum(s.get("ret_pct", 0) for s in done) / len(done), 2) if done else None,
        by_conviction={k: dict(n=len(v), win_rate=round(sum(x["status"] == "target hit" for x in v) / len(v) * 100, 1))
                       for k, v in by_conv.items()},
        rows=sorted(scored, key=lambda s: s["date"], reverse=True)[:50],
    )
    write_json(DATA / "ledger_stats.json", out)
    return out
