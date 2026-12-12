---
name: market-watch
description: Around-the-clock news and risk sweep for open positions and the watchlist. Checks breaking news, filings, overnight futures, and price vs stops; flags anything that breaks a thesis. Use when the user says "market watch", "check my positions", "any news", or on the scheduled 4-hourly run.
---

# Market Watch (every 4 hours, 24/7)

Goal: catch thesis-breaking news **before** it hits the stop. Be brief. Silence is fine when nothing matters.

1. `bearproof watch` (prices vs stops/targets).
2. Read `$BEARPROOF_HOME/portfolio.json` and the latest `$BEARPROOF_HOME/$BEARPROOF_HOME/reports/premarket/*.md` (kill switches live there).
3. For each position and watchlist name: Vibe-Trading `get_stock_news` (code `TICKER.US`, since the last
   sweep), `get_sec_filings` (new 8-K / Form 4), plus one web search "<TICKER> stock news today".
4. Market-wide: `get_stock_news` scope `global`; web search for "stock futures" (overnight/weekend);
   local `curl -s localhost:8000/api/market-intel/overview` (skip if unavailable).
5. Classify every item: 🔴 thesis-breaking (kill switch hit, guidance cut, downgrade with a real reason,
   lawsuit, exec exit, sector shock) · 🟡 watch · 🟢 supportive. Ignore noise and recycled articles.

Write `$BEARPROOF_HOME/$BEARPROOF_HOME/reports/watch/YYYY-MM-DD_HHMM.md` (≤ 25 lines):
```
# Watch <date time PT> · Market: <futures/indices one line>
🔴 ACTION: TICK: <what happened, source> → <exit / tighten stop to X / cancel entry>
🟡 TICK: <one line>
🟢 TICK: <one line>
Risk: open loss <x>% of capital (limit 5%, hard 10%)
```
If any 🔴 exists: `osascript -e 'display notification "<TICK>: <action>" with title "AI Desk ALERT" sound name "Sosumi"'`.
Never place orders or call `trading_*` tools; recommend, the user decides.
