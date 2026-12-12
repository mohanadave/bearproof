---
name: dividend-income
description: Ranked, confidence-scored list of high-dividend stocks for steady income. Attacks every dividend first (cut risk, yield traps, debt, payout from cash flow), then keeps only payers whose dividend is well covered and growing. Use when the user asks about dividends, income stocks, passive income, yield, or on the weekly Sunday run.
---

# Dividend Income: high yield, but only if the dividend is safe

The #1 way to lose money in dividend stocks is a **yield trap**: a high yield caused by a falling
price just before a dividend cut. So we try to prove the dividend will be CUT, and rank what survives.

## 1. Data (deterministic)
```bash
bearproof dividends
```
Read `$BEARPROOF_HOME/data/dividends_latest.json`: the top 20 with yield, payout ratios (EPS and free cash flow),
10-year cut count, raise streak, 5-year dividend growth, debt, trend, stop, shares and annual income.
Also read `$BEARPROOF_HOME/data/macro_latest.json`: rates matter most here. Rising 10-year yields pull down
REITs, utilities and other bond-like stocks.

## 2. Prosecution: "this dividend gets cut"
For the top ~12, via subagents (3-4 tickers each), using Vibe-Trading `get_financial_statements`
(8 quarters: FCF, dividends paid, debt, interest coverage), `get_sec_filings` (10-Q liquidity section,
8-K), `get_stock_news` and web search ("<TICKER> dividend cut risk", credit rating changes):
- FCF payout above 100%, or rising while FCF falls? Debt maturities they can't refinance cheaply?
- Credit rating downgrade or outlook negative? Management hedging on the dividend on calls?
- Business in structural decline (shrinking revenue for 3+ years)?
- REITs: FFO/AFFO payout above 90%; occupancy falling; tenant bankruptcies.
- Price down a lot while yield jumps (market pricing in a cut).
**Disqualify:** a cut is likely within 12 months, or FCF doesn't cover the dividend with no clear fix.

## 3. Defense
Rebut each point with numbers: coverage, multi-year raise history (company IR page for streaks over
10 years: the data only goes back 11 years), guidance, balance sheet. Note the next ex-dividend date
(you must own shares the day BEFORE it to get paid).

## 4. Output: `$BEARPROOF_HOME/data/dividends_brief.json`, plus a section in the daily brief on Mondays
```json
{"generated_at":"<ISO PT>","picks":[{"ticker":"VZ","rank":1,"confidence":"High","conf_score":8,
  "yield":5.9,"income_per_1000":58.7,"safety":"Covered 1.7x by FCF; 19 yrs of raises",
  "why":["<≤3 short bullets with numbers+source>"],"bear":"<the strongest cut argument and why it lost>",
  "buy_below":45.0,"stop":41.2,"ex_div":"2027-01-09","hold":"12+ months (income)","tax":"qualified"}],
 "avoid":[{"ticker":"PFE","reason":"pays 246% of earnings; FCF coverage <1x"}]}
```
- **Risk rules still apply:** 1% of capital at risk per name (stop ≤ 8% below entry), max 20% per
  position, max 2 per sector, and these count toward the 5% total open-risk budget. A dividend never
  justifies ignoring the stop.
- Tax line: REIT and MLP dividends are mostly non-qualified (taxed as ordinary income) and fit IRAs
  best; most other US dividends are "qualified" if held 60+ days around the ex-date.
- Prefer a mix: a few 3-4% payers growing fast plus a few 5-7% steady payers. That beats chasing 9%+.

Not financial advice. Never place orders.
