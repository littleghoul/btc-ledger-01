# Strategy

## Goal

Score = final BTC x (1 - worst drawdown). So the bot must do two things at
once: grow the BTC balance, and never give much of it back. A pure
buy-and-hold grows in an uptrend but rides every dip down; a twitchy trader
pays the 0.3% fee on every round trip and bleeds out. This bot is deliberately
slow to enter, slow to exit, and small in size.

## Rules

The bot tracks, per asset (ETH, SOL, RAY), the closes, a 96-bar (24h) EMA of
the closes, and the highest close since it entered a position. It also mirrors
the ledger exactly (BTC balance, quantities, pending orders, total holdings)
so its position sizing uses the same numbers the harness uses.

- **Enter** (flat only): the close is above the 96-bar EMA **and** the
  24-bar (6h) momentum is above +1.2%. Buy up to 34% of total holdings
  (about a third per asset, so all three can be held at once).
- **Exit** (in a position): the close falls below the 96-bar EMA **and**
  the 24-bar momentum turns below -1.2%. Sell the whole position.
- **Stop-loss**: if the close falls 5% below the position's peak close,
  sell the whole position.
- **Portfolio guard**: if total holdings fall 5% below their peak, sell
  every position.

Fills happen at the next candle's open, so every signal is one bar late by
construction; the momentum filter is what keeps that lag from being noise.
The bot makes about 5 trades per 288-step window on the practice data, so
fees stay small.

## Why these numbers

Tuned on the practice window (2026-12-01 to 2026-12-04) with an exact local
replay of the ledger rules. The 24h EMA plus a 1.2% momentum bar was the
robust region: 225 of 768 nearby parameter sets scored above 1.04 BTC, so
the result is not a sharp peak fitted to one window. Shorter EMAs (8h and
below) whipsawed on 15-minute noise and paid the fee too often; a 5% stop
and a 5% portfolio guard never fired on the practice window, they are there
for a downtrend in the final window, where the bot's job is to stay in BTC
and protect the score's (1 - drawdown) factor.

## Practice result

Practice window (2026-12-01 to 2026-12-04, 288 steps, all three assets up
7-10% against BTC): final 1.0748 BTC, worst drawdown 1.96%, score
1.0538 BTC, 5 filled trades, 0 rejected decisions. Two runs give
byte-identical decisions.
