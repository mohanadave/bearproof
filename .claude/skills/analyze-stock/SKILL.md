---
name: analyze-stock
description: Full bear-vs-bull debate on ONE stock or ETF the user searched for (any market). Uses its deep-dive dossier, then news, filings, statements and macro, and gives a final BUY / WATCH / AVOID with entry, stop, targets, timeline and size. Use when the user asks "analyze X", "should I buy X", or the dashboard search starts a debate.
---

# Analyze one stock: bear case first

Argument: the ticker (e.g. `NVDA`, `RELIANCE.NS`, `SMH`). Times in **Pacific**.

1. Read `$BEARPROOF_HOME/data/adhoc/<TICKER>.json` (the dossier the dashboard just built). If it is missing or older than
   1 hour, run `bearproof dossier --tickers <TICKER>` and read `$BEARPROOF_HOME/data/dossiers.json`.
2. **Prosecution:** start from every `bad` and `caution` marker. Add news (Vibe-Trading `get_stock_news`, 14 days), filings
   (`get_sec_filings`: 8-K, Form 4), 8 quarters of statements (`get_financial_statements`), and the macro and sector winds from
   `$BEARPROOF_HOME/data/macro_latest.json`. For ETFs: holdings concentration, rates and macro, flows, cost.
3. **Defense:** rebut each point with dated numbers, or concede it.
4. **Verdict** using the same rules as the daily brief: BUY needs conviction ≥ 7, a scorecard ≥ 55, R:R ≥ 2, the market gate
   allowing buys, and no earnings within 5 trading days. Use the dossier `plan` (you may tighten the stop, never widen it).
5. Write `$BEARPROOF_HOME/data/adhoc/debate_<TICKER>.json`:
```json
{"state":"done","ticker":"NVDA","finished_pt":"<ISO PT>","call":"BUY|WATCH|AVOID","conviction":7,
 "one_line":"≤15 words","why":["3 points, ≤8 words, each with a number"],"bear":["≤3: risk: why it lost / or why it won"],
 "buy_zone":[0,0],"stop":0,"t1":0,"t2":0,"eta":"~3-6 wks","shares":0,"kill_switch":"...","trigger":"for WATCH"}
```
Then delete `$BEARPROOF_HOME/data/adhoc/<TICKER>.json` so the next dashboard load picks up the debate. Never place orders.
