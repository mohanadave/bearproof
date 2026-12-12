---
name: research-night
description: The weekly strategy factory. Scout ideas, turn each into one rule, test it on the whole US and Indian market with the strict gates, verify, and report a table of verdicts. Use on Sunday night or when the user asks to research or test strategies.
---

# Research night: find, test, and mostly reject

Pipeline: SCOUT → QUANT → LAB → VERIFIER → AUDITOR. Each stage can say no. Use the subagents in `.claude/agents/`.

1. **Regime:** ask `regime` for today's regime in the US and India.
2. **Ideas:** ask `scout` for up to 5 new rule ideas, each with its edge family and who is on the other side.
   Good families for stocks: post-earnings drift, momentum variants, quality and value tilts, volatility-managed exposure,
   seasonality (turn of month, pre-holiday).
3. **Rules:** ask `quant` to add each idea as ONE rule in `bearproof/research.py::rules()` (no look-ahead), then run
   `bearproof research --market us,india`.
4. **Skeptic:** ask `skeptic` to attack any rule that passed: one-setting spikes (re-run with ±30% parameters: a real edge is a
   plateau), too few independent trades, survivorship (today's index members only), crowded or arbitraged-away effects.
5. **Verify:** ask `verifier`. Only [ACCEPTED] rules may enter the regime playbook.
6. **Report:** write `$BEARPROOF_HOME/reports/research/YYYY-MM-DD.md`: one table with every rule tested tonight, trades, t (70%),
   t (30%), shuffle p, luck-adjusted %, verdict and reason. **Rejected rules stay in the table.** Then `bearproof dashboard`.

The bar (the lab enforces it): t > 3 on the 70%, the untouched 30% also positive (t > 1.5), 100+ trades, shuffle p < 1%, and deflated
Sharpe ≥ 0.95 counting every trial ever run. Promotion path for any accepted rule: backtest → untouched 30% → 30 days paper
(the ledger) → small size → full size. Every rung is signed by the user. Agents recommend; they never promote.
Never place orders. Never invent a number.
