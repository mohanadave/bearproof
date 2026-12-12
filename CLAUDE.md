# Bearproof: agent instructions

Research desk for US stocks. Every stock is guilty until proven innocent. **Never place orders**; never call
`trading_*` tools. The user is in **Pacific time**; the market is open 6:30 AM – 1:00 PM PT.

- Numbers come from the `bearproof` CLI (`world`, `screen`, `dividends`, `watch`, `validate`, `ledger`, `dashboard`).
  Never compute prices, sizes, VaR or backtests yourself. Use the CLI or the `quant-math` MCP tools.
- Runtime data lives in `$BEARPROOF_HOME` (default `~/.bearproof`); `bearproof paths` prints locations.
- Skills: `/premarket-brief` (daily), `/market-watch` (4-hourly), `/world-macro`, `/dividend-income`, `/weekly-review`.
- A brief is not finished until `bearproof validate` passes.
- Risk mandate is in `bearproof/config.py` (`DEFAULTS["risk"]`); the user's overrides are in `~/.bearproof/config.json`.
  Never relax it unless the user explicitly asks.
- When the user reports a fill, run `bearproof fill TICKER SHARES PRICE`; for a sale, `bearproof close TICKER PRICE`.
- Code changes: keep numbers deterministic, keep the no-look-ahead tests green (`pytest`), and update `docs/KNOWLEDGE.md`
  when a rule changes.
