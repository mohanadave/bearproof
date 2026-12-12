---
name: weekly-review
description: Sunday review. Runs the deep world view (Vibe-Trading macro, geopolitics and commodity swarms), refreshes and red-teams the dividend income list, scores the track record, and checks every open position's thesis. Use on the Sunday 2pm PT schedule or when the user asks for a weekly review.
---

# Weekly Review (Sunday, PT)

1. **World, deep:** follow `world-macro` with argument `deep`. Write `$BEARPROOF_HOME/data/world_latest.json` and
   `$BEARPROOF_HOME/reports/world/YYYY-MM-DD.md`. Include next week's calendar in PT.
2. **Dividends:** follow `dividend-income` end to end. Write `$BEARPROOF_HOME/data/dividends_brief.json`.
3. **Track record:** `bearproof ledger score`. In 3 lines: what worked, what failed, and whether conviction
   scores separate winners from losers yet (only claim it with ≥ 30 resolved calls).
4. **Positions:** for each open position, re-run a short bear case (news, filings, price vs plan). Recommend
   HOLD / TRIM / EXIT / raise stop. Stops are only ever raised, never lowered.
5. Write `$BEARPROOF_HOME/reports/weekly/YYYY-MM-DD.md` (≤ 60 lines, plain English), then `bearproof dashboard` and
   `osascript -e 'display notification "Weekly review ready" with title "Bearproof"'`.

Never place orders.
