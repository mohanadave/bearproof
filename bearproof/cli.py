"""bearproof command line. Every deterministic step the agents rely on is a command here."""
from __future__ import annotations

import argparse
import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from . import config as C


def _rebuild():
    from .dashboard import build
    try:
        build()
    except Exception as e:  # never let a dashboard bug break a pipeline step
        print(f"[warn] dashboard rebuild failed: {e}", file=sys.stderr)


def cmd_setup(a):
    C.ensure_home()
    cfg = C.load_config()
    if a.capital:
        user = C.read_json(C.CONFIG_FILE, {})
        user["capital_usd"] = a.capital
        C.write_json(C.CONFIG_FILE, user)
        pf = C.read_json(C.PORTFOLIO_FILE, {})
        pf["start_equity"] = a.capital
        C.write_json(C.PORTFOLIO_FILE, pf)
    integ = cfg["integrations"]
    vt = Path(a.vibe_trading or integ.get("vibe_trading_dir") or "")
    servers = {}
    vt_mcp = vt / ".venv/bin/vibe-trading-mcp" if str(vt) else None
    if vt_mcp and vt_mcp.exists():
        servers["vibe-trading"] = {"command": str(vt_mcp), "env": {"VIBE_TRADING_ALLOWED_RUN_ROOTS": str(C.REPORTS)}}
    elif shutil.which("vibe-trading-mcp"):
        servers["vibe-trading"] = {"command": shutil.which("vibe-trading-mcp"), "env": {"VIBE_TRADING_ALLOWED_RUN_ROOTS": str(C.REPORTS)}}
    qm = Path(sys.executable).with_name("qtmath-mcp")
    if qm.exists():
        servers["quant-math"] = {"command": str(qm)}
    mcp = C.REPO / ".mcp.json"
    mcp.write_text(json.dumps({"mcpServers": servers}, indent=2))
    user = C.read_json(C.CONFIG_FILE, {})
    user.setdefault("integrations", {})
    if a.vibe_trading:
        user["integrations"]["vibe_trading_dir"] = str(Path(a.vibe_trading).resolve())
    if a.ai_trader:
        user["integrations"]["ai_trader_dir"] = str(Path(a.ai_trader).resolve())
    C.write_json(C.CONFIG_FILE, user)
    print(f"home: {C.HOME}\nmcp servers: {', '.join(servers) or 'none found'} -> {mcp}")


def cmd_world(a):
    from . import world
    o = world.build()
    print(f"World mood: {o['mood']}  ({o['generated_at']} PT)")
    for s in o["signals"]:
        print(f"  [{s['level']:7}] {s['title']}\n            → {s['impact']}")
    _rebuild()


def cmd_screen(a):
    from . import screener
    out = screener.run(limit=a.limit, tickers=a.tickers.split(",") if a.tickers else None, deep=not a.fast)
    screener.print_table(out)
    print(f"\nSaved → {C.DATA / 'candidates_latest.json'}")
    _rebuild()


def cmd_dividends(a):
    from . import dividends
    out = dividends.run(a.market)
    dividends.print_table(out)
    _rebuild()


def cmd_ai(a):
    from . import themes
    out = themes.run(deep=not a.fast)
    themes.print_table(out)
    _rebuild()


def cmd_etfs(a):
    from . import markets
    markets.print_table(markets.run_etfs(deep=not a.fast), "US ETFs")
    _rebuild()


def cmd_india(a):
    from . import markets
    out = markets.run_india(deep=not a.fast)
    markets.print_table(out, f"India (capital ₹{out['capital_inr']:,.0f}, USD/INR {out['usdinr']})")
    from . import dividends
    dividends.print_table(dividends.run("india"))
    _rebuild()


def cmd_research(a):
    from . import research, verify
    for m in a.market.split(","):
        out = research.run(m)
        research.print_table(out)
        v = verify.run(m)
        print("VERIFIER:", {x["rule"]: (x["verifier"], x["failed"]) for x in v.get("results", [])})
    _rebuild()


def cmd_dossier(a):
    from . import dossier
    res = dossier.run(a.tickers.split(",") if a.tickers else None, all_candidates=a.all)
    dossier.print_summary(res)
    _rebuild()


def cmd_watch(a):
    from . import watcher
    o = watcher.run()
    print(json.dumps({k: o[k] for k in ("checked_at", "open_pl", "open_risk_pct")}, default=str))
    for p in o["positions"]:
        print(f"  {p['ticker']}: {p['last']} ({p['pl_pct']:+.1f}%) → {p['action']}: {p['why']}")
    _rebuild()


def cmd_validate(a):
    from .validate import validate
    errs = validate()
    if errs:
        print("BRIEF REJECTED. Fix these and re-run `bearproof validate`:")
        for e in errs:
            print(f"  ✕ {e}")
        sys.exit(1)
    print("✓ brief passes every risk rule")


def cmd_ledger(a):
    from . import ledger
    if a.action == "record":
        print(f"recorded {ledger.record()} new calls")
    s = ledger.score()
    print(f"calls {s['calls']} · resolved {s['resolved']} · win rate {s.get('win_rate')}% · enough evidence: {s['enough']}")
    _rebuild()


def cmd_fill(a):
    """Record a real fill: copies stop/targets from the watchlist plan."""
    pf = C.read_json(C.PORTFOLIO_FILE, {"positions": [], "watchlist": []})
    plan = next((w for w in pf.get("watchlist", []) if w["ticker"] == a.ticker.upper()), {})
    stop = a.stop or plan.get("stop")
    if stop is None:
        sys.exit("no planned stop for this ticker: pass --stop")
    pos = dict(ticker=a.ticker.upper(), shares=a.shares, entry=a.price, stop=stop, initial_stop=stop,
               target1=a.t1 or plan.get("target1"), target2=plan.get("target2"), sector=plan.get("sector"),
               opened=C.now_pt().date().isoformat())
    pf["positions"] = [p for p in pf.get("positions", []) if p["ticker"] != pos["ticker"]] + [pos]
    C.write_json(C.PORTFOLIO_FILE, pf)
    print(f"tracking {pos}")
    _rebuild()


def cmd_close(a):
    pf = C.read_json(C.PORTFOLIO_FILE, {})
    keep, closed = [], pf.setdefault("closed", [])
    for p in pf.get("positions", []):
        if p["ticker"] == a.ticker.upper():
            closed.append(dict(p, exit=a.price, closed=C.now_pt().date().isoformat(),
                               pl=round((a.price - p["entry"]) * p["shares"], 2)))
        else:
            keep.append(p)
    pf["positions"] = keep
    C.write_json(C.PORTFOLIO_FILE, pf)
    print(f"closed {a.ticker.upper()} at {a.price}")
    _rebuild()


def cmd_serve(a):
    from .server import serve
    serve(a.port)


def cmd_dashboard(a):
    from .dashboard import build
    p = build()
    print(p)
    if a.open:
        subprocess.run(["open", str(p)], check=False)


def cmd_paths(a):
    print(json.dumps({"home": str(C.HOME), "data": str(C.DATA), "reports": str(C.REPORTS), "portfolio": str(C.PORTFOLIO_FILE),
                      "dashboard": str(C.DASHBOARD_FILE), "repo": str(C.REPO)}, indent=2))


def cmd_run(a):
    """Run a skill headless through Claude Code (what the schedules call)."""
    cfg = C.load_config()["integrations"]
    C.LOGS.mkdir(parents=True, exist_ok=True)
    log = C.LOGS / f"{a.skill}_{C.now_pt():%Y-%m-%d_%H%M}.log"
    env = dict(os.environ, PATH=f"{Path(sys.executable).parent}:{Path.home()/'.local/bin'}:/opt/homebrew/bin:/usr/bin:/bin")
    with log.open("w") as fh:
        rc = subprocess.run([cfg.get("claude_cli") or "claude", "-p", f"/{a.skill} {' '.join(a.args)}".strip(),
                             "--permission-mode", "acceptEdits", "--model", cfg.get("claude_model", "claude-opus-5-5")],
                            cwd=C.REPO, stdout=fh, stderr=subprocess.STDOUT, env=env).returncode
    _rebuild()
    print(f"exit {rc} · log {log}")
    sys.exit(rc)


JOBS = {
    # label: (args, schedule) -- launchd uses the Mac's local clock; times below assume Pacific.
    "premarket": (["run", "premarket-brief"], {"StartCalendarInterval": [{"Weekday": d, "Hour": 5, "Minute": 0} for d in range(1, 6)]}),
    "newswatch": (["run", "market-watch"], {"StartInterval": 4 * 3600}),
    "pricewatch": (["watch"], {"StartInterval": 1800, "RunAtLoad": True}),
    "world": (["world"], {"StartInterval": 3600}),
    "ai": (["ai"], {"StartCalendarInterval": [{"Weekday": d, "Hour": 4, "Minute": 30} for d in range(1, 6)]}),
    "etfs": (["etfs"], {"StartCalendarInterval": [{"Weekday": d, "Hour": 4, "Minute": 40} for d in range(1, 6)]}),
    # India opens 7:45 PM PT (Sun-Thu evenings in PT = Mon-Fri in India)
    "india": (["india"], {"StartCalendarInterval": [{"Weekday": d, "Hour": 18, "Minute": 30} for d in (0, 1, 2, 3, 4)]}),
    "ledger": (["ledger", "score"], {"StartCalendarInterval": [{"Weekday": d, "Hour": 13, "Minute": 30} for d in range(1, 6)]}),
    "research": (["research", "--market", "us,india"], {"StartCalendarInterval": [{"Weekday": 0, "Hour": 22, "Minute": 0}]}),
    "weekly": (["run", "weekly-review"], {"StartCalendarInterval": [{"Weekday": 0, "Hour": 14, "Minute": 0}]}),
}


def cmd_schedule(a):
    agents = Path.home() / "Library/LaunchAgents"
    uid = os.getuid()
    exe = Path(sys.executable).with_name("bearproof")
    cfg = C.load_config()["integrations"]
    services = {"dashboard": ([str(exe), "serve"], C.REPO)}
    if cfg.get("vibe_trading_dir"):
        vt = Path(cfg["vibe_trading_dir"])
        services["vibe-ui"] = ([str(vt / ".venv/bin/vibe-trading"), "serve", "--port", "8899"], vt)
    if cfg.get("ai_trader_dir"):
        at = Path(cfg["ai_trader_dir"])
        for name, script in (("aitrader-api", "main.py"), ("aitrader-worker", "worker.py")):
            services[name] = ([str(at / ".venv/bin/python"), script], at / "service/server")
    labels = [f"com.bearproof.{k}" for k in list(JOBS) + list(services)]
    if a.action == "status":
        out = subprocess.run(["launchctl", "list"], capture_output=True, text=True).stdout
        for l in labels:
            line = next((x for x in out.splitlines() if x.endswith(l)), None)
            print(f"{'●' if line else '○'} {l}  {line.split()[:2] if line else 'not loaded'}")
        return
    import time
    for l in labels:
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{l}"], capture_output=True)
        (agents / f"{l}.plist").unlink(missing_ok=True)
    # bootout is asynchronous for running KeepAlive services; wait until each is really gone
    for _ in range(40):
        alive = [l for l in labels if subprocess.run(["launchctl", "print", f"gui/{uid}/{l}"], capture_output=True).returncode == 0]
        if not alive:
            break
        time.sleep(0.5)
    if a.action == "uninstall":
        print("removed all bearproof schedules")
        return
    C.LOGS.mkdir(parents=True, exist_ok=True)
    items = {k: ([str(exe), *args], C.REPO, sched) for k, (args, sched) in JOBS.items()}
    items.update({k: (argv, cwd, {"KeepAlive": True, "RunAtLoad": True}) for k, (argv, cwd) in services.items()})
    for k, (argv, cwd, sched) in items.items():
        label = f"com.bearproof.{k}"
        pl = dict(Label=label, ProgramArguments=argv, WorkingDirectory=str(cwd),
                  StandardOutPath=str(C.LOGS / f"{k}.out"), StandardErrorPath=str(C.LOGS / f"{k}.err"),
                  EnvironmentVariables={"BEARPROOF_HOME": str(C.HOME)}, **sched)
        path = agents / f"{label}.plist"
        with path.open("wb") as fh:
            plistlib.dump(pl, fh)
        for attempt in range(3):  # retry once or twice if launchd is still settling
            r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], capture_output=True, text=True)
            if r.returncode == 0:
                break
            time.sleep(2)
        print(f"{'loaded' if r.returncode == 0 else 'FAILED'} {label} {r.stderr.strip()}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="bearproof", description="Every stock is guilty until proven innocent.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup", help="create ~/.bearproof, config, and .mcp.json")
    s.add_argument("--capital", type=float)
    s.add_argument("--vibe-trading", help="path to a Vibe-Trading checkout with .venv")
    s.add_argument("--ai-trader", help="path to an AI-Trader checkout with .venv")
    s.set_defaults(f=cmd_setup)
    sub.add_parser("world", help="rates, FX, commodities, vol, credit -> sector tilt").set_defaults(f=cmd_world)
    s = sub.add_parser("screen", help="scan the S&P 500 -> candidates with risk plans")
    s.add_argument("--limit", type=int)
    s.add_argument("--tickers")
    s.add_argument("--fast", action="store_true", help="skip pattern memory + strategy lab")
    s.set_defaults(f=cmd_screen)
    s = sub.add_parser("dividends", help="rank dividend payers by safety-adjusted confidence")
    s.add_argument("--market", default="us", choices=["us", "india"]); s.set_defaults(f=cmd_dividends)
    s = sub.add_parser("ai", help="AI & Tech radar: chips, equipment, data centers, power, cloud, software")
    s.add_argument("--fast", action="store_true")
    s.set_defaults(f=cmd_ai)
    s = sub.add_parser("etfs", help="US ETFs: broad, sectors, themes, bonds, commodities, international, income, factors")
    s.add_argument("--fast", action="store_true"); s.set_defaults(f=cmd_etfs)
    s = sub.add_parser("india", help="India: Sensex/Nifty, Indian ETFs, Nifty 50 stocks (plans in ₹)")
    s.add_argument("--fast", action="store_true"); s.set_defaults(f=cmd_india)
    s = sub.add_parser("research", help="test every strategy on the whole market (70/30, costs, t>3, trial log) + verifier")
    s.add_argument("--market", default="us", help="us, india or us,india"); s.set_defaults(f=cmd_research)
    s = sub.add_parser("dossier", help="deep dive on every recommended stock (all strategies, quant, history, financials, news)")
    s.add_argument("--tickers")
    s.add_argument("--all", action="store_true", help="every screener finalist + top AI names (run before the debate)")
    s.set_defaults(f=cmd_dossier)
    sub.add_parser("watch", help="positions vs stops/targets, watchlist vs zones").set_defaults(f=cmd_watch)
    sub.add_parser("validate", help="check today's brief against the risk mandate").set_defaults(f=cmd_validate)
    s = sub.add_parser("ledger", help="record / score the track record")
    s.add_argument("action", choices=["record", "score"])
    s.set_defaults(f=cmd_ledger)
    s = sub.add_parser("fill", help="record a real buy")
    s.add_argument("ticker"); s.add_argument("shares", type=int); s.add_argument("price", type=float)
    s.add_argument("--stop", type=float); s.add_argument("--t1", type=float)
    s.set_defaults(f=cmd_fill)
    s = sub.add_parser("close", help="record a real sell")
    s.add_argument("ticker"); s.add_argument("price", type=float)
    s.set_defaults(f=cmd_close)
    s = sub.add_parser("serve", help="dashboard + search + on-demand analysis at http://localhost:8765")
    s.add_argument("--port", type=int, default=8765); s.set_defaults(f=cmd_serve)
    s = sub.add_parser("dashboard", help="rebuild the dashboard")
    s.add_argument("--open", action="store_true")
    s.set_defaults(f=cmd_dashboard)
    sub.add_parser("paths", help="print data locations").set_defaults(f=cmd_paths)
    s = sub.add_parser("run", help="run a skill headless via Claude Code")
    s.add_argument("skill"); s.add_argument("args", nargs="*")
    s.set_defaults(f=cmd_run)
    s = sub.add_parser("schedule", help="install / uninstall / status of launchd jobs")
    s.add_argument("action", choices=["install", "uninstall", "status"])
    s.set_defaults(f=cmd_schedule)
    a = p.parse_args(argv)
    C.ensure_home()
    a.f(a)


if __name__ == "__main__":
    main()
