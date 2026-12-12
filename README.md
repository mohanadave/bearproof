<p align="center">
  <img src="docs/bear.svg" width="88" alt="Bearproof bear">
</p>

<h1 align="center">Bearproof</h1>
<p align="center"><b>A stock research desk that tries to kill every trade before it lets one through.</b><br>
US & India · stocks & ETFs · runs on your Mac · never places orders</p>

---

## What it does

**Every morning, before the market opens**
- Scans all S&P 500 stocks, ~60 US ETFs and the Nifty 100
- Argues *against* every candidate first: news, filings, financials, charts
- Gives a short buy list: **where to buy, where to stop, where to take profit, how long to hold**

**For any stock you search**
- One clear verdict: **Buy · Wait · Skip** (or **Hold · Trim · Sell** if you own it)
- Two separate calls: **short term (2–6 weeks)** and **long term (6 months–2 years)**
- 3 simple steps: how to buy with the least risk, how long to hold, when to sell

**Proof, not opinions**
- Every trade plan is replayed on 10 years of history, and it only says "Buy" if the edge is statistically real
- 12 research-proven factors (momentum, earnings quality, value, financial health…)
- A **strategy lab** that tests ideas on the whole market and rejects the lucky ones

**Protects your money**
- Risk slider: from very careful to bold
- Every pick has a stop-loss and a position size
- Max 1% lost per trade, 5% at risk overall, hard stop at 10%
- A market safety switch that cuts size when the market gets scary

**Also**
- 🇮🇳 India desk: Sensex, Nifty, Indian ETFs, Nifty 100 stocks, prices in ₹
- 💰 Dividend stocks ranked by how *safe* the dividend is (US & India)
- 🤖 AI & tech radar: chips, data centers, AI power, cloud
- 🌍 World view: rates, dollar, oil, gold and what each means for sectors
- 📈 My portfolio: add your holdings to get hold/trim/sell and overall risk
- 🔔 Watches prices every 30 min and alerts you on your Mac
- 🧾 Keeps score of its own calls (track record)

---

## Install

**You need:** a Mac, Python 3.11+, and [Claude Code](https://claude.com/claude-code) (for the AI research parts).

**1. Download**
```bash
git clone https://github.com/<your-username>/bearproof.git
cd bearproof
```

**2. Install**
```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

**3. Set up** (use your own starting capital)
```bash
.venv/bin/bearproof setup --capital 10000
```

**4. Run the first scan** (takes ~3 minutes)
```bash
.venv/bin/bearproof world
.venv/bin/bearproof screen
.venv/bin/bearproof dividends
```

**5. Open the dashboard**
```bash
.venv/bin/bearproof serve
```
Then go to **http://localhost:8765**

**6. Make it run by itself** (optional, recommended)
```bash
.venv/bin/bearproof schedule install
```
This runs the morning brief at 5 AM, watches prices every 30 minutes and keeps the dashboard always on.
Your Mac needs to be awake. To stop it: `.venv/bin/bearproof schedule uninstall`

---

## Everyday use

| You want to… | Do this |
|---|---|
| See today's picks | Open http://localhost:8765 |
| Check any stock | Click **Research** and type a name |
| Track what you own | **My portfolio** → add holding |
| Change how much risk you take | **Risk settings** in the sidebar |
| Run the AI morning brief yourself | `claude` in this folder, then `/premarket-brief` |

---

## Good to know

- **Research tool, not financial advice.** It never places orders.
- Uses free market data (Yahoo Finance). An optional [Alpha Vantage](https://www.alphavantage.co) key adds more news.
- Your data stays on your Mac in `~/.bearproof`.
- Times are Pacific. Change with `BEARPROOF_TZ`.

<details>
<summary><b>For developers</b></summary>

```bash
.venv/bin/pytest -q                              # tests
.venv/bin/bearproof --help                       # all commands
.venv/bin/bearproof research --market us,india   # strategy lab
```
- How it thinks: [docs/KNOWLEDGE.md](docs/KNOWLEDGE.md)
- Credits and licenses: [CREDITS.md](CREDITS.md)
- AI team: `.claude/agents/` · workflows: `.claude/skills/`
- Optional research tools: install [Vibe-Trading](https://github.com/HKUDS/Vibe-Trading) and run `bearproof setup --vibe-trading <path>`
</details>

MIT License
