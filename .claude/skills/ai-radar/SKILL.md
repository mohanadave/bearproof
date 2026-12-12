---
name: ai-radar
description: AI & Tech radar. Covers the whole AI build-out (chips, chip equipment, data-center hardware and networking, power for AI, cloud platforms, AI software). Ranks where the money is flowing by layer, red-teams the top AI stocks with news, quarterly statements, patterns and quant strategies, and gives a short buy/watch list with entries, stops, targets and risk. Use when the user asks about AI, tech, semiconductors, chips, data centers, AI power, Nvidia-type stocks, or "where to go in AI"; also runs inside the daily pre-market brief.
---

# AI & Tech Radar: where in AI, and which names survive the bear case

AI stocks are the most crowded trade in the market. Assume the good news is priced in until proven otherwise.
Times are **Pacific**.

## 1. Data (deterministic)
`bearproof ai` (already run at 4:30 AM PT on weekdays; re-run if older than 12 h). Read `$BEARPROOF_HOME/data/theme_ai.json`:
- `layers`: heat, vs S&P, breadth, health, and an Overweight/Neutral/Underweight call per AI layer.
- `hyperscaler_capex_growth`: are the big spenders (MSFT, GOOGL, AMZN, META, ORCL) still raising AI capex?
  This is the fuel for chips, networking and power. Falling capex growth means the cycle is turning.
- `ranked`: per stock `tech`, `fin` (sales growth and acceleration, margins, free-cash margin, net cash,
  capex), `health`, `news` (simple headline tone), `lab` (strategy votes and verdict), `pattern`, `quant`, `plan`.

## 2. Where to go (layer call)
For each layer, 1 line: overweight / neutral / underweight and why (momentum, breadth, earnings health, capex
cycle, news). Check the cross-currents: export controls and China, tariffs, power and grid limits, interest
rates (long-duration tech is rate-sensitive), and memory pricing. Use world-macro signals.

## 3. Prosecution, then defense (top ~8 names from the hottest layers)
Same rules as the pre-market brief, plus AI-specific attacks (subagents, 2-3 names each):
- **Valuation vs growth:** forward P/E or price/sales against sales growth. Is growth *slowing* while the price
  assumes it speeds up?
- **Customer concentration:** how much revenue comes from 2-3 hyperscalers? Any capex cut talk?
- **Supply chain and policy:** export restrictions, TSMC capacity, HBM supply, tariffs, antitrust.
- **Statements (Vibe-Trading `get_financial_statements`, 8 quarters):** inventory building faster than sales,
  receivables stretching, gross margin peaking, stock-based pay diluting holders, capex outrunning cash flow.
- **News (`get_stock_news`, last 14 days) and filings (`get_sec_filings`: 8-K, Form 4 insider selling).**
- **Patterns:** parabolic runs (RSI > 75, > 30% above the 200-day) usually mean-revert; `lab` votes; trust `pattern`
  only if `trustworthy`.
Defense must rebut each point with dated numbers. Disqualify: earnings within 5 trading days, or export-ban
exposure without a quantified hit. Jumpy names with a steady 2-year climb are on the **growth track** (`track:
"growth"` in the data): a wide stop of up to 15%, a small position, the same 1% dollar risk. Recommend them on the evidence
and set `"track":"growth"` on the pick. Names that are jumpy *and* not steady stay out. Every pick needs a dossier
(`bearproof dossier --all`), and you should cite its scorecard.

## 4. Output: `$BEARPROOF_HOME/data/theme_ai_brief.json` (dashboard text rules: short, plain, full names)
```json
{"generated_at":"<ISO PT>","headline":"≤15 words: where AI money is going now",
 "layers":[{"layer":"Power for AI","call":"Overweight","why":"≤12 words"}],
 "picks":[{"ticker":"AVGO","name":"Broadcom","about":"≤10 words","action":"BUY|WATCH","conviction":7,"risk":5,
   "buy_zone":[0,0],"stop":0,"stop_limit":0,"t1":0,"t2":0,"hold":"3-6 wks","shares":0,
   "why":["3 points, ≤8 words, each with a number"],"bear":["≤2: risk: why it's OK"],"kill_switch":"...",
   "trigger":"for WATCH only"}],
 "avoid":[{"ticker":"SMCI","name":"Super Micro Computer","reason":"≤10 words"}]}
```
AI BUYs count toward the same daily limits as the main brief (gate max buys, ≤ 2 per sector, 5% total risk).
Technology is one sector, so usually at most 2 AI buys in total. Prefer spreading across layers: one chip name plus one power name, not two chip names.

Never place orders.
