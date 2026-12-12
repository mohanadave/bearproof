"""Local dashboard server: search anything, analyze anything.

    bearproof serve            -> http://localhost:8765

GET /                      the dashboard (rebuilt on each load if data changed)
GET /api/search?q=...      natural-language search over everything we scan + Yahoo symbol lookup
GET /api/analyze?t=NVDA    full deep dive (all strategies, quant, history, financials, news) + recommendation
POST /api/debate?t=NVDA    start the full bear-vs-bull agent debate in the background (Claude Code)
GET /api/debate?t=NVDA     debate status / result
Binds to 127.0.0.1 only. Never places orders.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yfinance as yf

from . import config as C
from .config import DATA, load_config, read_json, write_json

ADHOC = DATA / "adhoc"
_lock = threading.Lock()

# keyword -> what it means, for plain-English queries
INTENTS = {
    "etf": dict(kind="etf"), "fund": dict(kind="etf"), "index": dict(kind="etf"),
    "dividend": dict(set="dividends"), "income": dict(set="dividends"), "yield": dict(set="dividends"),
    "india": dict(set="india"), "indian": dict(set="india"), "nifty": dict(set="india"), "sensex": dict(set="india"),
    "nse": dict(set="india"), "ai": dict(set="ai"), "chip": dict(set="ai", group="Chips"), "chips": dict(set="ai", group="Chips"),
    "semiconductor": dict(set="ai", group="Chips"), "semis": dict(set="ai", group="Chips"),
    "datacenter": dict(set="ai", group="Data-center"), "data": dict(), "power": dict(group="Power"), "nuclear": dict(group="Power"),
    "cloud": dict(set="ai", group="Cloud"), "software": dict(group="software"), "cyber": dict(group="cyber"),
    "growth": dict(track="growth"), "steady": dict(track="growth"), "cheap": dict(sort="value"), "value": dict(sort="value"),
    "safe": dict(sort="risk"), "low risk": dict(sort="risk"), "bank": dict(group="Financ"), "banks": dict(group="Financ"),
    "gold": dict(text="gold"), "silver": dict(text="silver"), "oil": dict(text="oil"), "energy": dict(group="Energ"),
    "health": dict(group="Health"), "healthcare": dict(group="Health"), "pharma": dict(group="Health"), "biotech": dict(text="biotech"),
    "bond": dict(group="Bond"), "bonds": dict(group="Bond"), "treasury": dict(text="treasury"), "reit": dict(group="Real Estate"),
    "tech": dict(group="Tech"), "technology": dict(group="Tech"), "utilities": dict(group="Utilit"), "defense": dict(text="defense"),
}


def _pool() -> list[dict]:
    """Everything we've scanned, normalised to one shape."""
    out, seen = [], set()

    def add(t, name, about, group, kind, market, score=None, extra=None):
        if not t or t in seen:
            return
        seen.add(t)
        out.append(dict(ticker=t, name=name or t, about=about or "", group=group or "", kind=kind, market=market,
                        score=score, **(extra or {})))

    for c in (read_json(DATA / "candidates_latest.json", {}) or {}).get("candidates", []):
        add(c["ticker"], c.get("name"), c.get("about"), c.get("sector"), "stock", "US", c.get("composite"),
            dict(track=c.get("track"), risk=c["plan"]["risk_factor"], pe=(c.get("fund") or {}).get("forwardPE")))
    for c in (read_json(DATA / "theme_ai.json", {}) or {}).get("ranked", []):
        add(c["ticker"], c.get("name"), c.get("about"), "AI · " + c.get("layer", ""), "stock", "US", c.get("score"),
            dict(track=c.get("track"), risk=c["plan"]["risk_factor"], pe=(c.get("fin") or {}).get("fwd_pe"), set="ai"))
    for c in (read_json(DATA / "etfs.json", {}) or {}).get("ranked", []):
        add(c["ticker"], c.get("name"), c.get("about"), c.get("group"), "etf", "US", c.get("score"),
            dict(track=c.get("track"), risk=c["plan"]["risk_factor"]))
    ind = read_json(DATA / "india.json", {}) or {}
    for c in ind.get("ranked", []) + ind.get("etfs", []):
        add(c["ticker"], c.get("name"), c.get("about"), c.get("group"), c.get("kind", "stock"), "India", c.get("score"),
            dict(track=c.get("track"), risk=c["plan"]["risk_factor"], set="india"))
    for c in (read_json(DATA / "dividends_latest.json", {}) or {}).get("ranked", []):
        add(c["ticker"], c.get("name"), c.get("about"), c.get("sector"), "stock", "US", c.get("score"),
            dict(set="dividends", yield_pct=c.get("yield")))
    uni = DATA / "sp500_universe.csv"
    if uni.exists():
        import pandas as pd
        for r in pd.read_csv(uni).itertuples():
            add(r.ticker, r.name, r.industry, r.sector, "stock", "US")
    return out


def search(q: str, limit: int = 12) -> dict:
    q0 = q.strip()
    ql = q0.lower()
    pool = _pool()
    # 1) exact ticker
    exact = [p for p in pool if p["ticker"].lower() in (ql, ql + ".ns")]
    # 2) intents from plain English
    want: dict = {}
    for k, v in INTENTS.items():
        if re.search(rf"\b{re.escape(k)}\b", ql):
            for kk, vv in v.items():
                want.setdefault(kk, vv)
    words = [w for w in re.findall(r"[a-z0-9&\-]+", ql) if w not in INTENTS and len(w) > 2
             and w not in {"the", "best", "top", "stocks", "stock", "show", "me", "with", "and", "for", "good", "buy"}]

    def match(p):
        if want.get("kind") and p["kind"] != want["kind"]:
            return False
        if want.get("set") == "india" and p["market"] != "India":
            return False
        if want.get("set") and want["set"] != "india" and p.get("set") != want["set"] and not (want["set"] == "ai" and "AI" in p["group"]):
            return False
        if want.get("group") and want["group"].lower() not in (p["group"] + " " + p["about"] + " " + p["name"]).lower():
            return False
        if want.get("text") and want["text"] not in (p["name"] + " " + p["about"]).lower():
            return False
        if want.get("track") and p.get("track") != want["track"]:
            return False
        hay = (p["ticker"] + " " + p["name"] + " " + p["about"] + " " + p["group"]).lower()
        return all(w in hay for w in words)

    hits = [p for p in pool if p not in exact and (want or words) and match(p)]
    sort = want.get("sort")
    key = (lambda p: (p.get("pe") or 999)) if sort == "value" else (lambda p: (p.get("risk") or 9)) if sort == "risk" else \
          (lambda p: -(p.get("yield_pct") or 0)) if want.get("set") == "dividends" else (lambda p: -(p.get("score") or 0))
    hits.sort(key=key)
    results = exact + hits
    # 3) Yahoo lookup for anything we don't scan (any stock/ETF worldwide)
    if len(results) < 5 and len(q0) >= 2:
        try:
            for x in (yf.Search(q0, max_results=8).quotes or []):
                sym = x.get("symbol")
                if sym and sym not in {r["ticker"] for r in results} and x.get("quoteType") in ("EQUITY", "ETF"):
                    results.append(dict(ticker=sym, name=x.get("longname") or x.get("shortname") or sym,
                                        about=x.get("industry") or x.get("typeDisp") or "", group=x.get("exchDisp") or "",
                                        kind="etf" if x.get("quoteType") == "ETF" else "stock",
                                        market="India" if sym.endswith((".NS", ".BO")) else "Other", score=None))
        except Exception:
            pass
    understood = ", ".join(f"{k}: {v}" for k, v in want.items())
    return dict(query=q0, understood=understood, results=results[:limit])


def recommendation(d: dict, gate: dict) -> dict:
    """Mechanical call from the deep dive. The full debate (agent) can override it."""
    v, t, p = d["verdict"], d["tech"], d["plan"]
    marks = {m["label"]: m for m in d["marks"]}
    reasons = []
    earnings_soon = marks.get("Next earnings", {}).get("status") == "bad"
    trend_bad = marks.get("Long-term trend", {}).get("status") == "bad"
    if gate.get("max_new_buys", 1) == 0:
        call, reasons = "AVOID", [f"Market gate is {gate.get('state')}: no new buys"]
    elif earnings_soon:
        call, reasons = "WATCH", ["Earnings within a week: wait for the report"]
    elif v["score"] >= 70 and not trend_bad and p["shares"] > 0 and p["reward_risk"] >= 2:
        call = "BUY CANDIDATE"
        reasons = ["Strong scorecard", "Trend intact", "Fits the risk rules"]
    elif v["score"] >= 55:
        call = "WATCH"
        reasons = ["Decent, not convincing"] + (["Long-term trend broken"] if trend_bad else []) + \
                  (["Too pricey per share for the risk budget"] if p["shares"] == 0 else [])
    else:
        call = "AVOID"
        reasons = [f"Weak scorecard ({v['bad']} bad markers)"]
    bad = [m["label"] for m in d["marks"] if m["status"] == "bad"][:3]
    good = [m["label"] for m in d["marks"] if m["status"] == "good"][:3]
    return dict(call=call, reasons=reasons, positives=good, negatives=bad, gate=gate.get("state"),
                note="Mechanical call from the scorecard. Run the full debate for a final verdict.")


def analyze(t: str, force: bool = False) -> dict:
    from . import dossier
    t = t.strip().upper()
    path = ADHOC / f"{re.sub(r'[^A-Z0-9.&^=-]', '', t)}.json"
    cached = read_json(path)
    if cached and not force and time.time() - path.stat().st_mtime < 3600:
        return cached
    cfg = load_config()
    india = t.endswith((".NS", ".BO"))
    src = read_json(DATA / ("india.json" if india else "candidates_latest.json"), {}) or {}
    gate = src.get("gate", {})
    bench = "^NSEI" if india else "SPY"
    from .data import download, frame
    with _lock:
        px = download([t, bench], period="10y")
    b = frame(px, bench)
    if b is None or frame(px, t) is None:
        return dict(error=f"No price history for {t}")
    if india:
        fx = cfg["capital_usd"] * 92
        cfg = dict(cfg, capital_usd=(read_json(DATA / "india.json", {}) or {}).get("capital_inr") or fx)
    d = dossier.build_one(t, px, b["Close"], cfg, gate, None, "Search")
    if d is None:
        return dict(error=f"Not enough history to analyze {t} (needs ~1.5 years)")
    d["currency"] = "₹" if india else "$"
    from . import advice
    d.pop("advice", None); d.pop("reco", None)
    advice.enrich(d, gate)
    if india:
        from .dossier import relabel
        d = relabel(d)
    debate = read_json(ADHOC / f"debate_{t}.json")
    if debate:
        d["debate"] = debate
    ADHOC.mkdir(parents=True, exist_ok=True)
    write_json(path, d)
    return d


def start_debate(t: str) -> dict:
    t = t.strip().upper()
    status = ADHOC / f"debate_{t}.json"
    cur = read_json(status, {})
    if cur.get("state") == "running" and time.time() - cur.get("started", 0) < 1800:
        return cur
    write_json(status, dict(state="running", started=time.time(), ticker=t))
    cfg = load_config()["integrations"]
    log = C.LOGS / f"debate_{t}_{int(time.time())}.log"
    prompt = (f"/analyze-stock {t}")
    subprocess.Popen([cfg.get("claude_cli") or "claude", "-p", prompt, "--permission-mode", "acceptEdits",
                      "--model", cfg.get("claude_model", "claude-opus-5-5")], cwd=C.REPO,
                     stdout=log.open("w"), stderr=subprocess.STDOUT, start_new_session=True)
    return read_json(status)


def start_recalc() -> dict:
    """Re-run screen + AI + ETFs + deep dives with the new settings (background, ~3-5 min)."""
    st = read_json(DATA / "recalc.json", {}) or {}
    if st.get("state") == "running" and time.time() - st.get("started", 0) < 900:
        return st
    exe = str(Path(sys.executable).with_name("bearproof"))
    cmd = f'"{exe}" screen && "{exe}" ai && "{exe}" etfs && "{exe}" dossier --all; echo done'
    write_json(DATA / "recalc.json", dict(state="running", started=time.time()))
    log = C.LOGS / "recalc.log"
    subprocess.Popen(["/bin/zsh", "-c", cmd + f' && "{sys.executable}" -c "import json,time;'
                      f'open(\'{DATA / "recalc.json"}\',\'w\').write(json.dumps(dict(state=\'done\',finished=time.time())))"'],
                     stdout=log.open("w"), stderr=subprocess.STDOUT, start_new_session=True)
    return read_json(DATA / "recalc.json")


def edit_portfolio(q: dict) -> dict:
    """op=add&t=ICE&shares=7&price=179.1[&stop=172.26]  |  op=close&t=ICE&price=193.4"""
    pf = read_json(C.PORTFOLIO_FILE, {"positions": [], "watchlist": [], "closed": []}) or {}
    t = (q.get("t") or "").strip().upper()
    if not t:
        return dict(error="ticker required")
    if q.get("op") == "close":
        price = float(q.get("price") or 0)
        keep = []
        for p in pf.get("positions", []):
            if p["ticker"] == t:
                pf.setdefault("closed", []).append(dict(p, exit=price, closed=C.now_pt().date().isoformat(),
                                                        pl=round((price - p["entry"]) * p["shares"], 2)))
            else:
                keep.append(p)
        pf["positions"] = keep
    else:
        shares, price = float(q.get("shares") or 0), float(q.get("price") or 0)
        if shares <= 0 or price <= 0:
            return dict(error="shares and price must be positive")
        stop = float(q["stop"]) if q.get("stop") else None
        plan = next((w for w in pf.get("watchlist", []) if w["ticker"] == t), {})
        if stop is None:
            stop = plan.get("stop")
        if stop is None:
            d = analyze(t)
            lt = (d.get("longterm") or {}).get("plan") or {}
            stop = lt.get("stop") or (d.get("plan") or {}).get("stop_loss") or round(price * 0.92, 2)
            plan = dict(target1=(d.get("plan") or {}).get("target1"), target2=(d.get("plan") or {}).get("target2"), sector=d.get("sector"))
        pos = dict(ticker=t, shares=shares, entry=price, stop=round(float(stop), 2), initial_stop=round(float(stop), 2),
                   target1=plan.get("target1"), target2=plan.get("target2"), sector=plan.get("sector"),
                   opened=C.now_pt().date().isoformat())
        pf["positions"] = [p for p in pf.get("positions", []) if p["ticker"] != t] + [pos]
    write_json(C.PORTFOLIO_FILE, pf)
    from . import advice
    return advice.portfolio()


class H(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str = "application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, default=str).encode())

    def log_message(self, *a):  # quiet
        pass

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html", "/dashboard"):
                from .dashboard import build
                self._send(200, build().read_bytes(), "text/html; charset=utf-8")
            elif u.path == "/api/search":
                self._json(search(q.get("q", "")))
            elif u.path == "/api/analyze":
                self._json(analyze(q.get("t", ""), force=q.get("force") == "1"))
            elif u.path == "/api/debate":
                self._json(read_json(ADHOC / f"debate_{q.get('t', '').upper()}.json", {"state": "none"}))
            elif u.path == "/api/portfolio":
                from . import advice
                self._json(advice.portfolio())
            elif u.path == "/api/settings":
                cfg = load_config()
                self._json(dict(profile=cfg["profile"], gate_mode=cfg["gate_mode"], capital=cfg["capital_usd"],
                                risk_level=cfg.get("risk_level") or C.LEVEL_OF_PROFILE.get(cfg["profile"], 5.5),
                                levels={str(i): C.risk_from_level(i) for i in range(1, 11)},
                                profiles={k: dict(label=v["label"], note=v["note"]) for k, v in C.PROFILES.items()},
                                gate_modes=C.GATE_MODES, risk=cfg["risk"], recalc=read_json(DATA / "recalc.json", {})))
            elif u.path == "/api/ping":
                self._json({"ok": True})
            else:
                self._send(404, b"not found", "text/plain")
        except Exception as e:
            self._json({"error": str(e)[:300]}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/api/debate" and q.get("t"):
            self._json(start_debate(q["t"]))
        elif u.path == "/api/portfolio":
            self._json(edit_portfolio(q))
        elif u.path == "/api/settings":
            user = read_json(C.CONFIG_FILE, {}) or {}
            if q.get("profile") in C.PROFILES:
                user["profile"] = q["profile"]
            if q.get("risk_level"):
                try:
                    user["risk_level"] = max(1.0, min(10.0, float(q["risk_level"])))
                except ValueError:
                    pass
            if q.get("gate_mode") in C.GATE_MODES:
                user["gate_mode"] = q["gate_mode"]
            if q.get("capital"):
                try:
                    user["capital_usd"] = max(100.0, float(q["capital"]))
                except ValueError:
                    pass
            write_json(C.CONFIG_FILE, user)
            self._json(dict(ok=True, **{k: user.get(k) for k in ("profile", "gate_mode", "capital_usd")}))
        elif u.path == "/api/recalc":
            self._json(start_recalc())
        else:
            self._send(404, b"not found", "text/plain")


def serve(port: int = 8765):
    C.ensure_home()
    ADHOC.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"Bearproof dashboard: http://localhost:{port}", file=sys.stderr)
    srv.serve_forever()
