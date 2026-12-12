---
name: world-macro
description: World view for the desk. Covers global economics, central banks, politics and policy (tariffs, sanctions, elections, fiscal), geopolitics and wars, economic forums (G7/G20, OPEC+, Davos, IMF), commodities (oil, gas, gold, copper, food), FX and derivatives positioning, and how each one moves US sectors. Use when the user asks about the world, macro, geopolitics, commodities, FX, or "how does X affect stocks", and as Step 1 of the pre-market brief. Argument `deep` runs the Vibe-Trading swarms (weekly).
---

# World Macro: what's happening out there, and what it does to our stocks

All times **Pacific (PT)**. The user works in PT; US market hours are 6:30am-1:00pm PT.

## 1. Numbers first (deterministic)
```bash
bearproof world
```
Read `$BEARPROOF_HOME/data/macro_latest.json`: mood, signals (rates, curve, USD, yen, yuan, oil, gas, gold,
copper/gold, VIX term structure, SKEW, junk-vs-quality credit, global indices) and `sector_tilt`.
These are the facts. Do not contradict them; explain them.

## 2. The human layer (news, politics, policy)
Vibe-Trading MCP: `get_stock_news` scope `global`; `load_skill` → `global-macro`, `geopolitical-risk`,
`commodity-analysis`, `volatility`, `options-advanced` as needed; `prediction_market` for the odds of
policy events (Fed, elections, tariffs); `get_macro_series` when available. AI-Trader:
`curl -s localhost:8000/api/market-intel/overview` and `/api/market-intel/macro-signals`.
Web search (dated, last 7 days) for each lens:
- **Central banks:** Fed, ECB, BoJ, PBoC, BoE decisions and speeches; next meeting dates.
- **US policy:** tariffs, trade deals, export controls, sanctions, fiscal/debt ceiling, regulation, elections.
- **Geopolitics:** wars and conflicts, shipping lanes (Red Sea, Hormuz, Taiwan Strait), China-US, Russia, Middle East.
- **Forums & cartels:** OPEC+ meetings, G7/G20, IMF/World Bank outlooks, WEF Davos (January), COP.
- **Commodities:** oil/gas supply, gold central-bank buying, copper (China demand), food/weather.
- **FX:** dollar trend, yen carry trade, yuan fixings, EM currency stress.
- **Derivatives:** VIX term structure, put/call and skew, big options expiries (monthly 3rd Friday,
  quarterly "triple witching"), dealer gamma if reported.

## 3. Output: write `$BEARPROOF_HOME/data/world_latest.json`, short and plain English
```json
{"generated_at":"<ISO PT>","headline":"<one sentence: the single thing that matters most this week>",
 "mood":"Calm|Cautious|Stress",
 "themes":[{"title":"Fed hiking into 2027","lens":"Central banks","level":"warn",
            "what":"<1 line, dated, sourced>","so_what":"<1 line: which sectors win/lose and why>",
            "sectors_up":["Financials"],"sectors_down":["Real Estate","Utilities"],"source":"<url>"}],
 "calendar":[{"when_pt":"Wed Dec 16, 11:00am PT","event":"FOMC minutes","why":"<few words>"}],
 "tilt_overrides":{"Energy":1}}
```
Max 6 themes, max 8 calendar items (next 7 days, PT times). `tilt_overrides` only when news clearly
outweighs the price-based tilt (e.g., OPEC cut announced overnight), with the reason in a theme.
`level` is `good`, `warn` or `bad`.

## 4. `deep` mode (weekly, Sunday)
Run Vibe-Trading swarms through the MCP `run_swarm` tool: `macro_rates_fx_desk`, `geopolitical_war_room`,
`commodity_research_team` (each with `{"market":"US"}` or the documented variables; check with
`list_swarm_presets`). Poll `get_swarm_status`. Merge their conclusions into the themes, and save the full
write-up to `$BEARPROOF_HOME/$BEARPROOF_HOME/reports/world/YYYY-MM-DD.md` (≤ 80 lines, PT dates).

Never place orders. Research only.
