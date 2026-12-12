---
name: premarket-brief
description: Daily pre-market stock pick brief. Screens all S&P 500 sectors, red-teams every candidate with a bear case FIRST, makes the bull case prove itself with evidence (news, filings, financial statements, technicals, trends), then outputs a ranked buy list with entry, stop-loss/stop-limit, targets, hold period, risk factor and position size under our capital-protection rules. Use when the user says "premarket", "daily brief", "what should I buy", "run the desk", or on the scheduled morning run.
---

# Pre-Market Brief: bear first, buy only what survives

Your job is to **find reasons NOT to buy**, then buy only the names whose evidence beats the bear case.
"No trade today" is a valid, often correct, output. Never invent numbers; every claim cites a source
(tool name + date, filing, or URL). Arguments: `deep` → also run the Vibe-Trading `investment_committee`
swarm on the top 2 finalists (slow, ~20-40 min).

## Step 0: Data (deterministic, do not skip)
```bash
bearproof world && bearproof screen && bearproof ai && bearproof etfs && bearproof dossier --all
```
`dossier --all` builds a deep dive for **every** finalist and top AI name **before** the debate:
all 14 strategies, quant, pattern memory, trend phases, seasonality, drawdowns, regime behavior,
8 quarters of statements, earnings surprises, analysts and latest news, scored as ~19 good/caution/bad
markers (`$BEARPROOF_HOME/data/dossiers.json`). Start every prosecution from the dossier's **bad** and
**caution** markers. The validator refuses a BUY without a dossier or with a scorecard under 55/100.
All times you write are **Pacific (PT)**. The user is in PT; the market opens 6:30am PT and closes 1:00pm PT.
Read `$BEARPROOF_HOME/data/candidates_latest.json`. It holds: market `regime` (RISK-ON/CAUTIOUS/RISK-OFF + size
multiplier), sector ETF returns, and ~15 candidates with `tech`, `fund`, `red_flags`, and a mechanical `plan`
(entry zone, stop_loss, stop_limit, target1/2, R:R, shares, risk_factor 1-10, est_hold).
Also read `$BEARPROOF_HOME/portfolio.json` (open positions count against risk budget) and `$BEARPROOF_HOME/config.json`.

## Step 1: World context (10 min max)
Follow the `world-macro` skill steps 1-3 (not `deep`): run `bearproof world` **before** the screener (its
sector tilt feeds the screener score), add the news, politics, geopolitics, commodities, FX and
derivatives layer, and write `$BEARPROOF_HOME/data/world_latest.json`. In the brief: the headline, plus 3 bullets max
on which sectors have tailwinds or headwinds and why. A candidate in a sector with a `bad`
world theme against it needs an explicit rebuttal in Step 3.

## Step 1a: ETFs compete too
`$BEARPROOF_HOME/data/etfs.json` ranks ~60 US ETFs (broad, sectors, themes, bonds, commodities, international, income,
factors) with the same plans and checks. An ETF can be a BUY. It's often the better choice when a sector or theme is strong
but single names are too jumpy or face company-specific risk. For ETFs the bear case attacks: what's inside (top
holdings, concentration), rates and macro, flows, cost (expense ratio) and whether the trend is broad (`above_50d`).
No earnings rule for ETFs. Put `"kind":"etf"` on ETF picks.

## Step 1b: AI & Tech radar
Run the `ai-radar` skill steps 1-4 (light: top 5 names). Its BUYs compete with the main candidates for the same
gate slots and risk budget; pick the best overall, not one of each.

## Step 2: PROSECUTION (bear case first, for every candidate)
Run in parallel: spawn subagents (Agent tool), 3-4 tickers each, with this brief:
> "You are a short-seller. For each ticker, build the strongest evidence-based case that it will FALL or
> underperform over the next 1-8 weeks. Use Vibe-Trading MCP tools: `get_stock_news` (code `TICKER.US`, last
> 30 days), `get_sec_filings` (recent 8-K/10-Q/Form 4 insider selling), `get_financial_statements` /
> `get_fundamentals` (revenue/margin/FCF trend over 4-8 quarters, debt, dilution), `technical_indicators`,
> `pattern_recognition`, `get_options_chain` (skew/IV if useful), plus web search for lawsuits, guidance
> cuts, downgrades, competitive threats. Start from the screener `red_flags`. Return per ticker: top 3 bear
> points each with source+date, any HARD DISQUALIFIER, and bear_score 0-10."

**Hard disqualifiers (auto-reject):** earnings within 5 trading days; accounting/fraud/SEC probe; guidance
cut in the last 30 days; price below 200-day MA in a RISK-OFF regime; pending binary event (FDA, ruling,
M&A vote) inside the hold window; heavy insider selling (>1% of shares in 90d) without plan explanation;
reward:risk < 2; stop distance > 8%.

## Step 3: DEFENSE (bull rebuttal for survivors only)
For each survivor, rebut **each** bear point with **specific evidence**: a dated news item, a statement
line (e.g. "FCF $4.1B TTM up 18% y/y, 10-Q 2026-10-30"), a technical level, analyst revisions, sector flow.
A rebuttal without data counts as a loss. Also name the catalyst for the move inside the hold window.

## Step 4: VERDICT (judge)
Score each point won/lost. Conviction 1-10 = how decisively the defense beat the prosecution.
- **BUY**: conviction ≥ 7, no disqualifier, R:R ≥ 2, risk_factor ≤ 7.
- **WATCH**: conviction 5-6, or good setup but price outside entry zone. Give the trigger.
- **REJECT**: everything else. Give a one-line reason.

## Step 3b: Two horizons and proven math
Each dossier has `advice.dual`: a **short-term (2-6 weeks)** call gated by a triple-barrier replay of the exact plan on
similar past days (BUY only if the 95% lower bound of the average trade is above 0), and a **long-term (6-24 months)** call
from research-proven factors (momentum, post-earnings drift, revisions, short interest, Piotroski, Altman Z, gross
profitability, accruals, issuance, asset growth, value, low volatility) plus the 3-24-month history. A BUY needs at least
one of the two to say BUY (the validator enforces this). Say which horizon the buy is for, and use that horizon's plan:
the swing plan for short-term, the long-term plan (staged entry, weekly stop) for long-term. Short-term edges are rare;
"no proven swing edge, long-term buy" is a normal and honest outcome.

## Step 4a: Growth track (steady compounders that swing hard)
Candidates with `track: "growth"` climbed steadily for 2 years (smoothness R² ≥ 0.60, ≥ 20%/yr) despite big daily
swings, which is typical of AI and tech leaders. Their plan already uses a wider stop (up to 15%), a smaller position (same
1% dollar risk) and targets of at least +10%. Put `"track":"growth"` on such picks. Max 3 growth-track positions. Don't rule
them out for being "jumpy"; rule them out only on evidence (broken trend, slowing growth, valuation versus growth).

## Step 4b: Quant check (quant-trading-math MCP, `quant-math`)
Each candidate also has `phase` (up/range/down leg), `pattern` (pattern memory: what similar charts did
next, with its own out-of-sample hit rate; ignore it when `trustworthy` is false) and `lab` (10 classic
strategies backtested on unseen data, luck-adjusted; `votes_long` = how many are long today). A pick whose
`lab.verdict` says no rule beats buy-and-hold is fine; it just means timing signals are context, not edge.
Each candidate has a `quant` block from the screener (daily vol, 95% 1-day/10-day VaR and ES of the
position, 1y Sharpe, PSR = probability the Sharpe is real, 1y max drawdown). For the BUYs, also call the
`quant-math` MCP tools (never do the math in your head) for: the **portfolio** VaR/ES of all BUYs together
(using their correlation from `technical_indicators`/prices), and a sanity check on position size. Mark a
pick "luck risk" when PSR < 0.80. Remember `luck_check`: ~25 of 500 stocks look great by chance.

## Step 5: RISK GATE (non-negotiable)
Use the screener `plan` numbers (`$BEARPROOF_HOME` defaults to `~/.bearproof`; `bearproof paths` prints every location). You may tighten a stop to a real support level, but never widen it
beyond 8% or below the ATR stop. Then enforce:
- Risk per trade = 1% of capital × regime multiplier (already in `plan.shares`).
- **Total open risk (existing positions + new BUYs, if every stop hits) ≤ 5% of capital.** Drop the
  lowest-conviction BUYs until it fits. That is how we cap loss at 5% even in the worst case. The 10%
  hard drawdown limit is the absolute circuit breaker: if portfolio is down ≥ 10%, output NO NEW TRADES.
- Max 2 names per sector, max 8 positions, max 20% of capital per position.
- RISK-OFF regime: max 2 new BUYs; CAUTIOUS: max 3.
- Gap risk: stops can gap through. Say so for any name with risk_factor ≥ 6.

## Step 6: Output
Write `$BEARPROOF_HOME/$BEARPROOF_HOME/reports/premarket/YYYY-MM-DD.md` using EXACTLY this format, short and plain-English:

```
# Pre-Market Brief: <Day, Mon DD YYYY>
**Market:** <REGIME> · VIX <x> · SPY vs 200d <+/-x%> · Size today: <x>% of normal
**Today in one line:** <plain English>
**Sector winds:** ⬆ <sectors> · ⬇ <sectors>

## ✅ BUY (ranked)
| # | Stock | Buy zone | Stop (stop-limit) | Target 1 / 2 | Hold | Shares ($) | Risk |
|---|---|---|---|---|---|---|---|
| 1 | TICK (Sector) | 100-102 | 94.5 (93.6) -7% | 110 +9% / 118 +16% | 2-4 wks | 15 ($1,520) | 4/10 |

### 1. TICK: conviction 8/10
**Why buy (3 bullets, each with a number + source):**
**Bear case we checked & why it lost (2-3 bullets):**
**Kill switch:** <exact event/price that invalidates the thesis besides the stop>
**Daily indicators:** Trend ✅/❌ (price>50d>200d) · RSI <x> · vs SPY 6m <+x%> · Rev growth <x%> ·
Fwd P/E <x> · Analyst upside <x%> · News tone <+/0/-> · Next earnings <date>

## 👀 WATCH (trigger to buy)
- TICK: buy only if <trigger>. Reason: <one line>

## ❌ REJECTED (one line each)
- TICK: <reason>

## 🛡 Risk check
Open risk if all stops hit: $<x> = <x>% of capital (limit 5%) · Positions after today: <n>/8
**Rules:** Enter only inside buy zone · Place stop-limit at entry · At T1 sell half, move stop to breakeven
· Trail rest 2×ATR · Exit on kill switch · No averaging down.
```

Also write **`$BEARPROOF_HOME/data/brief_latest.json`** (the dashboard renders it). **Dashboard text rules:**
full company name; `about` = what the company does in ≤ 10 plain words a 12-year-old understands;
`why` = exactly 3 points, ≤ 8 words each, each with a number; `one_line` ≤ 15 words; no jargon (say
"cash flow", not "FCF"; "moves less than the market", not "beta 0.17"). Detail belongs in the markdown report.
```json
{"date":"YYYY-MM-DD","for_session":"Mon Dec 14","generated_at_pt":"<ISO PT>","one_line":"...",
 "picks":[{"ticker":"ICE","name":"Intercontinental Exchange","about":"Owns the NYSE and runs trading, clearing and market data","sector":"Financials","action":"BUY","rank":1,"conviction":7,"risk":2,
   "buy_zone":[178.31,180.04],"stop":172.26,"stop_limit":170.54,"t1":193.02,"t2":203.40,"hold":"3-6 wks",
   "shares":7,"cost":1254,"why":["Sales up 15% with record cash flow","≤3 bullets, ≤8 words, each with a number"],"bear":["≤2 bullets, ≤10 words: risk: why it's OK"],
   "kill_switch":"...","indicators":{"trend":true,"rsi":58.9,"vs_spy_6m":35.0,"rev_growth":14.7,
   "fwd_pe":20.2,"analyst_upside":10.6,"news_tone":"+","next_earnings":"2027-02-04"}}],
 "watch":[{"ticker":"NDAQ","name":"Nasdaq","about":"≤8 words","trigger":"Wait for a dip to 106–108","reason":"..."}],
 "rejected":[{"ticker":"V","name":"Visa","reason":"≤10 words"}],
 "risk":{"open_risk_usd":97.24,"open_risk_pct":0.97,"limit_pct":5,"positions_after":2,"max_positions":8},
 "gaps":["..."]}
```

## Step 7: VALIDATE (repair loop, mandatory)
Run `bearproof validate`. If it prints ✕ problems, fix the brief JSON (and the markdown to match) and run it
again, until it prints ✓. Never hand the user a brief that fails validation. Then `bearproof ledger record`
so today's BUYs enter the track record.

Then update `$BEARPROOF_HOME/portfolio.json` → replace `watchlist` with today's BUY + WATCH names
(ticker, entry_zone, entry, stop, target1, target2, shares). Never modify `positions` (the user
records actual fills). Finally run `bearproof dashboard` and:
`osascript -e 'display notification "Brief ready: <n> BUY, <n> WATCH" with title "AI Desk"'`

## Ground rules
- Not financial advice; this is a research tool. Never place orders. Never call `trading_*` tools.
- Prefer primary sources (SEC filings, company releases) over opinion articles.
- If data is missing or stale, say so in the report rather than guessing.
- Keep the report under ~120 lines. Minimal, scannable, no fluff.
