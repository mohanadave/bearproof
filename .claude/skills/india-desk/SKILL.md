---
name: india-desk
description: Indian market desk covering Sensex, Nifty, Bank Nifty, India VIX, the rupee, Indian ETFs (NIFTYBEES, BANKBEES, GOLDBEES and others) and all Nifty 50 stocks. Bear-first debate with news, financial statements, technicals and strategies, then a ranked list with entry, stop, targets and size in rupees. Use when the user asks about India, Sensex, Nifty, NSE/BSE stocks or Indian ETFs; scheduled at 6:30 PM PT before India opens.
---

# India Desk (plans in ₹; India trades 7:45 PM – 2:00 AM PT)

1. `bearproof india`, then read `$BEARPROOF_HOME/data/india.json`: `gate` (Nifty trend, India VIX, Nifty 50
   breadth; fail-closed), `indices`, `groups` (sector heat: where to go), `ranked` (Nifty 50 stocks) and `etfs`.
2. India context (≤ 6 bullets, dated): RBI policy and inflation, FII/DII flows, rupee, crude oil (India imports most of
   its oil, so cheap oil helps India), US tariffs and trade, monsoon or budget if relevant, results season. Use Vibe-Trading
   `get_stock_news` (code `RELIANCE.NS` style, or scope global), `get_financial_statements`, and web search.
3. Prosecution, then defense, on the top ~8 stocks plus 2 ETFs, exactly as in the US brief: promoter pledging, related-party
   deals, governance, debt, slowing growth, valuation versus growth, results within 5 days.
4. Risk: same mandate. The ₹ capital is `capital_inr`: 1% risk per trade × the gate's size multiplier, ≤ 5% total, stops
   ≤ 8% (growth track ≤ 15%), ≤ 2 per sector.
5. Write `$BEARPROOF_HOME/data/india_brief.json`, using the dashboard text rules (full names, ≤10-word `about`, 3 short `why`):
   `{"generated_at","headline","picks":[{ticker,name,about,kind:"stock|etf",action:"BUY|WATCH",conviction,risk,buy_zone,stop,
   stop_limit,t1,t2,hold,shares,why,bear,kill_switch,trigger}],"avoid":[{ticker,name,reason}]}`.
   Then run `bearproof dashboard`.

Not financial advice. Never place orders.
