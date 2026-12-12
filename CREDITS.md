# Credits

Bearproof is original code. It stands on ideas from these projects; none of their source code is copied.
Two are used as installed tools, never vendored.

| Project | License | How Bearproof uses it |
|---|---|---|
| [HKUDS/Vibe-Trading](https://github.com/HKUDS/Vibe-Trading) | MIT | Optional dependency: MCP research tools (news, SEC filings, statements, options), debate swarms, web UI |
| [HKUDS/AI-Trader](https://github.com/HKUDS/AI-Trader) | no license file | Optional local service only (market-intel news feed). No code reused |
| [51bodila/quant-trading-math](https://github.com/51bodila/quant-trading-math) | MIT | Dependency: tested VaR/ES, Sharpe, PSR, deflated Sharpe, false-win math; MCP server |
| [YoungCan-Wang/WyckoffTradingAgent](https://github.com/YoungCan-Wang/WyckoffTradingAgent) | AGPL-3.0 | Ideas only: fail-closed market gate, EXIT/TRIM/HOLD actions, no loss add-ons, approval-only automation, signal feedback loop |
| [Superior-Trade/trading-terminal](https://github.com/Superior-Trade/trading-terminal) | Apache-2.0 | Idea: validate-and-repair loop before anything reaches the user |
| [jason8745/llm-agent-trader](https://github.com/jason8745/llm-agent-trader) | MIT | Ideas: deterministic numbers, buy-and-hold comparison, market-phase segmentation, next-bar fills |
| [garagesteve1155/PowerTrader_AI](https://github.com/garagesteve1155/PowerTrader_AI) | Apache-2.0 | Idea: instance-based pattern memory with reliability weighting; profits-to-long-term bucket |
| [charliedream1/ai_quant_trade](https://github.com/charliedream1/ai_quant_trade) | Apache-2.0 | Ideas: risk-manager / portfolio-policy structure |
| [paperswithbacktest/awesome-systematic-trading](https://github.com/paperswithbacktest/awesome-systematic-trading) | n/a (list) | Knowledge: replication statistics on published strategies |
| [je-suis-tm/quant-trading](https://github.com/je-suis-tm/quant-trading) | Apache-2.0 | Knowledge: classic indicator strategies; Monte Carlo and correlation-vs-causation cautions |
| [OpenByteInc/QuantDinger](https://github.com/OpenByteInc/QuantDinger) | Apache-2.0 | Ideas: false-discovery control, walk-forward + blind holdout, cost stress |
| [vnpy/vnpy](https://github.com/vnpy/vnpy) | MIT | Ideas: event-driven separation of strategy and engine, CTA breakout family |

Strategy rules in `bearproof/lab.py` are classic public-domain techniques written from their published definitions.
