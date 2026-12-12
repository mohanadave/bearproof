# Bearproof

**An agentic stock-research desk that tries to kill every trade before it lets one through.**

Every morning before the US open, Bearproof scans all 11 sectors of the S&P 500, reads the world
(rates, dollar, FX, oil, gas, gold, copper, volatility, credit, foreign markets, politics and policy),
then makes AI analysts **argue against** each candidate using news, SEC filings, financial statements,
technicals and backtests. Only stocks that survive the bear case become a short, ranked buy list. Each
pick comes with an entry zone, stop-loss and stop-limit, two targets, hold period, risk factor and
position size, under a mandate that caps total loss at 5% of capital (10% hard circuit breaker).

It also ranks high-dividend stocks by how *safe* the dividend is, watches your positions around the
clock, and keeps score of its own calls.

> Research software, not financial advice. Bearproof never places orders.

## How it works

```
 4:30 AM PT   bearproof ai ─► AI-stack layers + ~50 AI names
 5:00 AM PT ─┐
             ▼
  bearproof world ──► macro signals + sector tilt (−2…+2)
  bearproof screen ─► 503 stocks ─► filters ─► 60 shortlist ─► 15 candidates
                       │  technicals · fundamentals · market gate · risk plan
                       │  quant stats (VaR/ES, PSR) · market phase · pattern memory
                       └─ strategy lab: 10 classic strategies, unseen data, luck-adjusted
             ▼
  Claude Code /premarket-brief
     1. PROSECUTION  bear agents: news, filings, insider sales, guidance, lawsuits
     2. DEFENSE      every bear point rebutted with dated evidence, or it loses
     3. VERDICT      BUY (≥7/10) · WATCH (with trigger) · REJECT (one line)
     4. RISK GATE    1% per trade × gate size · ≤5% total · ≤2 per sector
     5. VALIDATE     `bearproof validate` rejects unsafe briefs → agent repairs → repeat
             ▼
  dashboard · desktop notification · ledger (track record)

 every 30 min  bearproof watch     stops, targets, entry zones, loss limits
 every 4 h     /market-watch       thesis-breaking news, filings, futures
 1:30 PM PT    bearproof ledger    score what actually happened
 Sunday 2 PM   /weekly-review      deep world swarms, dividend red-team, position review
```

**The market gate** (fail-closed): `RISK_ON` 100% size, up to 4 buys · `NEUTRAL` 75%, 3 · `CAUTION` 50%, 2 ·
`RISK_OFF` 50%, 2 low-beta leaders · `CRASH` and `UNKNOWN` no new buys.

## Install

```bash
git clone https://github.com/<you>/bearproof && cd bearproof
python3.11 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/bearproof setup --capital 10000 \
    --vibe-trading ../Vibe-Trading --ai-trader ../AI-Trader   # both optional
.venv/bin/bearproof world && .venv/bin/bearproof screen && .venv/bin/bearproof dividends
.venv/bin/bearproof dashboard --open
```

- **Claude Code** runs the agent skills from this folder (`claude` → `/premarket-brief`). `setup` writes
  `.mcp.json` for the [Vibe-Trading](https://github.com/HKUDS/Vibe-Trading) research tools and the
  [quant-trading-math](https://github.com/51bodila/quant-trading-math) MCP server.
- **Schedules (macOS):** `bearproof schedule install`, with `status` and `uninstall`. Times follow the Mac's
  clock and are written for Pacific time.
- **Your trades:** `bearproof fill ICE 7 179.10` · `bearproof close ICE 193.40`.

## Commands

| Command | What it does |
|---|---|
| `bearproof world` | Rates, curve, USD and FX, oil, gas, gold, copper/gold, VIX term structure, credit, global indices → signals + sector tilt |
| `bearproof screen` | Full scan + risk plans + quant + pattern memory + strategy lab |
| `bearproof ai` | AI & Tech radar: chips, chip equipment, data centers, power, cloud, AI software. Layer heat ("where to go"), statement health, news tone, lab votes |
| `bearproof dividends` | Safety-adjusted dividend ranking (FCF payout, cuts, streak, traps) |
| `bearproof watch` | Price check: EXIT / TRIM / HOLD / ADD recommendations, loss-limit alarms |
| `bearproof validate` | Checks the brief against the mandate; non-zero exit lists the problems |
| `bearproof ledger record\|score` | Track record: target-first vs stop-first, best/worst excursion, by conviction |
| `bearproof dashboard --open` | One clean page: Today · Dividends · World · Track record · Screener |
| `bearproof research --market us,india` | Strategy lab: every rule on the whole market, 70/30 split, costs, t>3, shuffle test, trial log, then the verifier |
| `bearproof serve` | Dashboard at http://localhost:8765 with natural-language search; analyze any stock/ETF on demand, optional full agent debate |
| `bearproof run <skill>` | Headless Claude Code run (used by schedules) |

## The rules it lives by

Read **[docs/KNOWLEDGE.md](docs/KNOWLEDGE.md)**: the values, hard truths about trading edges, backtest
hygiene, risk mechanics, strategy library, world-to-sector map and dividend-trap rules, with credit to
the twelve projects they came from ([CREDITS.md](CREDITS.md)).

## The AI team (`.claude/agents/`)

scout · regime · quant · skeptic · risk · auditor · verifier: one job each, one line each can never cross, and no agent grades its own work.
Skills: `/premarket-brief`, `/market-watch`, `/ai-radar`, `/india-desk`, `/world-macro`, `/dividend-income`, `/analyze-stock`, `/weekly-review`, `/research-night`.

## Development

```bash
.venv/bin/pytest -q      # includes no-look-ahead, fail-closed gate, validator and honesty tests
```

Layout: `bearproof/` (engine) · `.claude/skills/` (agent workflows) · `docs/` · `tests/`. Runtime data lives in
`~/.bearproof` (override with `BEARPROOF_HOME`) and is never committed.

MIT licensed.
