# The Bearproof Book: knowledge, strategies, values

What twelve open-source trading projects learned, often the hard way, condensed into the rules
this desk runs on. Each idea names where it came from. All code here is original; see `CREDITS.md`.

---

## 1. Values (what we will not compromise)

1. **Capital first, returns second.** A 50% loss needs a 100% gain to recover. We size so that
   being wrong is survivable: 1% of capital at risk per trade, ≤ 5% at risk across all trades, and a
   hard stop on new trading if the account is down 10%.
2. **Guilty until proven innocent.** Every stock starts with the bear case. A buy has to *win* a
   debate with evidence, not merely avoid losing one. "No trade" is a legitimate answer.
   *(investment-committee debate: Vibe-Trading; three-camp trial: WyckoffTradingAgent)*
3. **The model talks, the code counts.** LLMs are bad at arithmetic. Every price, stop, size,
   VaR, Sharpe and backtest number comes from tested code; the agent only reasons about them.
   *(llm-agent-trader; quant-trading-math MCP)*
4. **Fail closed.** Missing data is treated as danger, never as calm. An unknown market state
   allows zero new buys. *(WyckoffTradingAgent's UNKNOWN gate)*
5. **The machine recommends, the human decides.** Unattended jobs may alert, recommend, and
   suggest raising a stop. They never buy, sell or move money. *(WyckoffTradingAgent's approval
   queue; Vibe-Trading's mandate gate)*
6. **Measure ourselves.** Every call is logged and scored against what actually happened. Until 30
   calls have resolved, we don't claim the system works. *(WyckoffTradingAgent signal feedback loop;
   Vibe-Trading thesis reviews)*

## 2. Hard truths about edges

- **Most published edges are weak.** Across 4,843 replicated papers, the median Sharpe ratio is
  0.37 and only 48% are statistically significant on their own data. *(awesome-systematic-trading)*
- **A lot of "alpha" is just market exposure.** The median published strategy has a beta of
  +0.17. Strip it out and the information ratio falls to 0.21. Always report beta and alpha
  separately, and always compare with buy-and-hold. *(awesome-systematic-trading; llm-agent-trader)*
- **Proving an edge takes years.** You need about `(1.96 / Sharpe)²` years of data to show a
  Sharpe is real; Sharpe 0.4 takes ~24 years. Short backtests prove little. *(awesome-systematic-trading;
  quant-trading-math `periods_for_t_stat`)*
- **Search creates fake winners.** Test 20 ideas at 5% significance and there is a 64% chance at
  least one "works" by luck. Scanning 500 stocks makes ~25 look great by chance. We correct with the
  Deflated Sharpe Ratio and Benjamini-Hochberg false-discovery control.
  *(quant-trading-math; QuantDinger Factor Lab)*
- **Small edges compound when you survive.** "We're right 50.75% of the time… but 100% right
  50.75% of the time." Renaissance needed survival and repetition, not certainty. *(quant-trading,
  quoting Robert Mercer)*
- **Correlation is not causation.** Oil and petro-currencies move together until they don't.
  Treat macro links as hypotheses with sector context, not mechanical rules. *(quant-trading, Oil Money)*
- **Normal-curve risk models understate crashes.** Monte Carlo and parametric VaR assume calm
  tails; real drawdowns are deeper. We show the stock's *actual* worst 10-day drop next to VaR.
  *(quant-trading, Monte Carlo project)*

## 3. Backtest hygiene (non-negotiable)

| Rule | Why | Source |
|---|---|---|
| Signal on today's close, trade tomorrow | Reading the bar you trade on inflates every result | trading-terminal, llm-agent-trader |
| No future data in any feature (`shift(-N)` banned) | The backtest looks superb and live trading looks nothing like it | trading-terminal validator |
| Enough warm-up bars for every indicator | Indicators are NaN live, so the bot silently never trades | trading-terminal |
| Costs on every position change | A strategy that trades a lot can be profitable gross and a loser net | QuantDinger, vnpy |
| Judge only unseen data (holdout / walk-forward) | In-sample fit is not evidence | QuantDinger, vnpy, Vibe-Trading Research Lab |
| Always vs buy-and-hold, with drawdown | Beating cash isn't the bar; beating simply holding is | llm-agent-trader |
| Label market phases (up / range / down) | A strategy that only wins in uptrends is a bull-market bet | llm-agent-trader |
| Snapshot the data you decided on | Re-runs must reproduce; network ≠ compute | WyckoffTradingAgent |

## 4. Risk mechanics we use

- **Position size = risk budget ÷ stop distance.** Never "buy $X worth"; buy the share count where
  hitting the stop costs exactly 1% (less in weak markets). *(classic; quant-trading-math Kelly as a ceiling)*
- **Stops from volatility, capped.** 2× ATR, at least 3% and at most 8% away. Stops can be
  tightened to real support but never widened. *(trading-terminal "stops are leverage-scaled"
  lesson; our mandate)*
- **Stop-limit, and gap honesty.** A stop-limit can be skipped on a gap; we say so for volatile names.
- **Scale out.** At target 1 sell half and move the stop to breakeven; trail the rest at 2×ATR under
  the 10-day high. The trade then can't turn into a loss. *(PowerTrader_AI trailing profit; classic)*
- **Never add to a loser.** Adding is allowed only to a winner up ≥ 1R in a healthy market.
  *(WyckoffTradingAgent: loss add-ons downgraded to HOLD)*
- **Five actions only:** EXIT · TRIM · HOLD · ADD (winners) · and NEW BUY through the full debate.
  *(WyckoffTradingAgent OMS)*
- **Market temperature gate:** RISK_ON → NEUTRAL → CAUTION → RISK_OFF → CRASH (and UNKNOWN). Size and
  the number of new buys shrink as stress rises: trend, VIX and its term structure, and breadth.
  *(WyckoffTradingAgent water-temperature gate)*
- **Diversify by what actually co-moves:** ≤ 2 names per sector, portfolio VaR from real
  correlations. *(quant-trading-math; ai_quant_trade portfolio policies)*

## 5. The strategy library (`bearproof/lab.py`)

Classic, public rules, each written fresh and judged honestly on unseen data:

| Strategy | Idea | Lineage |
|---|---|---|
| Trend (above 200-day) | Own it while it's above its long average | time-series momentum |
| Golden cross 50/200 | Medium trend above long trend | classic |
| 12-1 month momentum | Past winners keep winning (skip the last month) | Jegadeesh & Titman; awesome-systematic-trading |
| MACD crossover | Short momentum above its signal | quant-trading |
| RSI pullback in uptrend | Buy oversold dips only inside uptrends | quant-trading RSI pattern |
| Bollinger dip in uptrend | Buy 2σ below the mean, exit at the mean | quant-trading Bollinger pattern |
| Donchian breakout 55/20 | Turtle-style breakouts | classic; vnpy CTA |
| Heikin-Ashi trend | Smoothed candles, 3 green to enter | quant-trading |
| Near 52-week high | Leaders near highs keep leading | George & Hwang; awesome-systematic-trading |
| Awesome oscillator | Midpoint momentum, 5 vs 34 | quant-trading |

The lab reports how many are **long today** (a simple confluence vote), which beat buy-and-hold on
unseen data, and whether that survives luck adjustment. Usually none do, and the lab says so.

**Pattern memory (`bearproof/patterns.py`):** a k-nearest-neighbour "analog" forecaster. It finds
past moments when the chart looked like today and shows what happened next, weighting each memory by
how reliable it has been. It always reports its own out-of-sample hit rate and is ignored when that is
no better than a coin flip. *(PowerTrader_AI's instance-based predictor with reliability weighting;
we reject its no-stop-loss philosophy)*

## 6. Reading the world (`bearproof/world.py` + `world-macro` skill)

| If… | Usually… | Sectors |
|---|---|---|
| 10-yr yield rises fast | Bond-like stocks fall, banks' margins improve | ⬇ REITs, Utilities, long-duration Tech · ⬆ Financials |
| Yield curve inverted | Recession warning | ⬆ Staples, Health Care · ⬇ Banks |
| Dollar strengthens | Overseas profits shrink in dollars; EM and gold pressured | ⬇ Tech, Staples, Materials |
| Yen surges | Carry-trade unwind: funds sell winners to repay yen loans | ⬇ high-momentum Tech |
| Oil spikes | Producers win; transport and consumers pay | ⬆ Energy · ⬇ Discretionary, Industrials |
| Gas spikes | Power and chemical costs jump | ⬇ Utilities, Chemicals |
| Gold rises, copper lags | Fear and slowdown | ⬆ Miners, defensives · ⬇ cyclicals |
| VIX above VIX 3-month | Acute stress | cut size; no new risk |
| Junk bonds lag quality bonds | Credit stress | ⬇ leveraged companies |

Politics, policy and geopolitics (central banks, tariffs, sanctions, elections, wars and shipping
lanes, OPEC+, G7/G20, Davos, IMF) are added daily by the agent from dated sources, with prediction-market
odds where available. *(Vibe-Trading global-macro / geopolitical-risk / commodity skills and swarms;
AI-Trader market-intel)*

## 7. Dividends without the trap (`bearproof/dividends.py`)

- Yield alone is a lie detector test the market already ran: a 10% yield usually means the market
  expects a cut. Our score caps yield's reward above ~7.5% and penalizes it above 9%.
- Safety beats size: payout from **free cash flow** (not just earnings), debt, no cuts in 10 years,
  raise streak, dividend growth.
- REITs and utilities are judged on cash flow, and their dividends are mostly taxed as ordinary
  income; most other US dividends are "qualified" if held 60+ days around the ex-date.
- Dividend names still get stops and count toward the 5% risk budget. A dividend never justifies
  riding a broken stock down. *(PowerTrader_AI's idea of routing profits into a long-term bucket
  inspires the income sleeve)*

## 8. Operating the desk

- Times are Pacific. US market: 6:30 AM – 1:00 PM PT. Brief at 5:00 AM PT on weekdays.
- Check the dashboard, not the logs. If a brief fails validation it isn't shown.
- Tell the desk your real fills (`bearproof fill ICE 7 179.10`) so stops and targets are tracked.
- Read the track record monthly. If high conviction doesn't beat low conviction after 30+ calls,
  the debate isn't adding value. Change the process, not the stops.


## 9. The research lab: how strategies earn trust (`bearproof research`)

Pipeline: DATA → RULE → BACKTEST → TRIAL LOG → VERIFIER → PLAYBOOK. Each stage can say no.

| Gate | Rule |
|---|---|
| Whole market | Every rule runs on every stock at once (S&P 500 / Nifty 100), equal weight: thousands of trades, not a handful |
| No peeking | Positions use yesterday's signal; the verifier truncates the data and re-checks |
| Costs | 10 bps per side on every change in holdings |
| Split | Tune on the first 70%; the last 30% is used once, for the final test |
| The bar | t > 3 on the 70% (vs the equal-weight market), t > 1.5 on the untouched 30%, 100+ trades |
| Shuffle test | 100 shuffled histories (same daily moves, patterns destroyed); p < 1% |
| Luck | Deflated Sharpe ≥ 0.95 counting every trial ever logged in `trials.csv` (the bar rises with every idea tried) |
| Verifier | Never edits. Checks no-peeking, an independent re-run, costs, reproducibility, and that reported numbers match |
| Regimes | calm / ranging / nervous / free fall on the index, confirmed after 3 days; one accepted rule per regime; free fall opens nothing |

**First results (Dec 2026):** all 10 classic timing rules were rejected on both the S&P 500 and the Nifty 100. None beat simply
owning every stock equally after costs on unseen data. The code checks were clean, so these are real rejections. Part of it is
cash drag: a rule that sits out part of the time loses to a rising market. Consequence for the desk: short-term swing calls
need a proven per-stock edge (`edge.py`, triple-barrier), and the main edge is long-term ownership of high-quality, fairly
priced businesses, chosen with research-proven factors. *Credit: the trial-log, verifier, regime-playbook and permutation-gate
ideas come from public write-ups on AI research desks (Roan / @RohOnChain); López de Prado for triple-barrier labelling and
deflated Sharpe.*

Known limits, stated plainly: the universe is today's index members (survivorship bias flatters long-only rules); fundamentals
are current snapshots, not point-in-time; free data (Yahoo) can have gaps.
