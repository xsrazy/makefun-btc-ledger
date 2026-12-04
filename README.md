# makefun-btc-ledger

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/xsrazy/makefun-btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/xsrazy/makefun-btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A conservative trend-following trading bot for make.fun's "BTC Ledger" bounty: it starts with 1.0 BTC of paper money, trades ETH, SOL and RAY against BTC on 15-minute candles, and is scored on final BTC × (1 − worst drawdown). It buys only confirmed multi-timeframe uptrends (price above 1.5 h and 6 h averages, 3 h momentum ≥ +2%), sizes at 50% of holdings, and exits on stop-loss, trailing stop, trend break or a 9% profit target. See [STRATEGY.md](STRATEGY.md) for the full rules.

## Run it

```sh
python3 main.py < candles.ndjson
```

The bot reads one JSON candle per line on stdin and answers each line with exactly one JSON decision (`hold`, `buy` or `sell` with a `pct` of 20–100) on stdout, before the next line is read. Python 3.13 standard library only, no dependencies, fully deterministic.

---

<sub>Entered on [make.fun](https://make.fun/?ref=vt8phga2&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
