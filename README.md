# BTC Ledger Bot

![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)
![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/littleghoul/btc-ledger-01/rank.svg)
![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/littleghoul/btc-ledger-01/reward.svg)

[u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4 on make.fun](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for the BTC Ledger bounty. It starts with 1.0 BTC of paper
money and trades ETH, SOL and RAY against BTC on 15-minute candles, answering
one decision per candle line. See [STRATEGY.md](STRATEGY.md) for how it decides.

## Run

```sh
python3 main.py < candles.ndjson > decisions.ndjson
```

Pure Python 3.13 standard library, no dependencies, no network. Reads JSON
candle lines on stdin (`{"asset","t","open","high","low","close","volume"}`),
writes exactly one JSON decision per line on stdout
(`{"action":"hold"}` or `{"action":"buy","pct":N}` /
`{"action":"sell","pct":N}`, N a whole number 20..100).

## Practice result

On the practice window (2026-12-01 to 2026-12-04, 288 steps): final
1.0748 BTC, worst drawdown 1.96%, score 1.0538 BTC, 5 filled trades.
