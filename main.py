#!/usr/bin/env python3
"""BTC Ledger trading bot: trend following with drawdown control.

Reads one JSON candle line per asset on stdin, answers exactly one JSON
decision per line on stdout. Pure Python 3.13 standard library.

Protocol (agent-fun/btc-ledger/v1):
  in:  {"asset":"ETH"|"SOL"|"RAY","t":<close ms>,"open":"..","high":"..",
        "low":"..","close":"..","volume":"0"}   (prices: pBTC integer strings)
  out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
       N a whole number 20..100, percent of total holdings.

Score = final BTC * (1 - worst drawdown). Fills happen at the next candle's
open with a 0.3% fee. The bot is fully deterministic: fixed parameters, no
clock, no unseeded randomness; the same input lines always give the same
answers.
"""

import json
import sys

ASSETS = ("ETH", "SOL", "RAY")
PBTC = 10 ** 12
START_PBTC = PBTC

# --- Strategy parameters (tuned on the practice window 2026-12-01..04) ---
FAST = 8        # fast EMA length in 15-minute bars (2h); unused when USE_FAST is off
SLOW = 96       # slow EMA length in 15-minute bars (24h): the trend filter
MOM_N = 24      # momentum lookback in bars (6h)
MOM_THR = 0.012  # momentum threshold to enter a trend (+1.2% over MOM_N bars)
TARGET_FRAC = 0.34  # target share of total holdings per asset (about 1/3)
STOP_PCT = 0.05     # per-asset stop: sell if close falls 5% below position peak
MAX_DD = 0.05       # portfolio guard: sell everything if equity drops 5% off peak
USE_FAST = False    # enter on close > slow EMA (not on a fast/slow cross)
EXIT_FAST = False   # exit only on the slow trend turning, not on momentum alone


def _value(qty, price):
    return (qty * price) // PBTC


def _after_fee(x):
    return (x * 9970) // 10000


class Bot:
    def __init__(self, fast=FAST, slow=SLOW, mom_n=MOM_N, mom_thr=MOM_THR,
                 target_frac=TARGET_FRAC, stop_pct=STOP_PCT, max_dd=MAX_DD,
                 use_fast=USE_FAST, exit_fast=EXIT_FAST):
        self.fast = fast
        self.slow = slow
        self.mom_n = mom_n
        self.mom_thr = mom_thr
        self.target_frac = target_frac
        self.stop_pct = stop_pct
        self.max_dd = max_dd
        self.use_fast = use_fast
        self.exit_fast = exit_fast
        self.alpha_f = 2.0 / (fast + 1)
        self.alpha_s = 2.0 / (slow + 1)
        # per-asset market state
        self.hist = {a: [] for a in ASSETS}      # closes as floats
        self.ema_f = {}
        self.ema_s = {}
        self.peak = {}        # highest close since entering a position
        # portfolio state, mirroring the harness ledger exactly
        self.btc = START_PBTC
        self.qty = {a: 0 for a in ASSETS}
        self.latest = {}
        self.pending = []     # (asset, side, amount) in decision order
        self.equity_peak = START_PBTC

    # -- ledger mirror ---------------------------------------------------
    def _apply_fills(self, asset, open_price):
        """Apply this asset's pending orders at this candle's open."""
        kept = []
        for (a, side, amount) in self.pending:
            if a != asset:
                kept.append((a, side, amount))
                continue
            if side == "buy":
                q = (_after_fee(amount) * PBTC) // open_price
                if q == 0:
                    continue  # zero_qty: rejected, takes no BTC
                self.btc -= amount
                self.qty[asset] += q
            else:  # sell
                gross = _value(amount, open_price)
                self.btc += _after_fee(gross)
                self.qty[asset] -= amount
        self.pending = kept

    def _equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += _value(q, self.latest[a])
        return e

    def _pending_buy_spend(self):
        return sum(amount for (_, side, amount) in self.pending if side == "buy")

    def _pending_sell_qty(self, asset):
        return sum(amount for (a, side, amount) in self.pending
                   if side == "sell" and a == asset)

    # -- signals ---------------------------------------------------------
    def _bullish(self, asset):
        h = self.hist[asset]
        if len(h) < self.slow or len(h) <= self.mom_n:
            return False
        if self.use_fast:
            if self.ema_f[asset] <= self.ema_s[asset]:
                return False
        elif h[-1] <= self.ema_s[asset]:
            return False
        mom = h[-1] / h[-1 - self.mom_n] - 1.0
        return mom > self.mom_thr

    def _bearish(self, asset):
        h = self.hist[asset]
        if len(h) < self.slow or len(h) <= self.mom_n:
            return False
        if self.use_fast:
            if self.ema_f[asset] >= self.ema_s[asset]:
                return False
        elif h[-1] >= self.ema_s[asset]:
            return False
        mom = h[-1] / h[-1 - self.mom_n] - 1.0
        return mom < -self.mom_thr

    # -- one line --------------------------------------------------------
    def on_line(self, line):
        # Defensive: a line the harness never sends (unknown asset, missing
        # or malformed price) must degrade to a hold, never crash the run:
        # exiting early fails the whole run, a hold costs nothing.
        asset = line.get("asset") if isinstance(line, dict) else None
        if asset not in ASSETS:
            return '{"action":"hold"}'
        try:
            open_price = int(line["open"])
            close = int(line["close"])
        except (KeyError, TypeError, ValueError):
            return '{"action":"hold"}'
        if open_price <= 0 or close <= 0:
            return '{"action":"hold"}'
        self._apply_fills(asset, open_price)
        self.latest[asset] = close
        c = float(close)
        self.hist[asset].append(c)
        if asset in self.ema_f:
            self.ema_f[asset] = self.alpha_f * c + (1.0 - self.alpha_f) * self.ema_f[asset]
            self.ema_s[asset] = self.alpha_s * c + (1.0 - self.alpha_s) * self.ema_s[asset]
        else:
            self.ema_f[asset] = c
            self.ema_s[asset] = c

        equity = self._equity()
        if equity > self.equity_peak:
            self.equity_peak = equity

        in_pos = self.qty[asset] > 0
        if in_pos and close > self.peak.get(asset, 0):
            self.peak[asset] = close

        # Portfolio drawdown guard: liquidate everything.
        if equity < self.equity_peak * (1.0 - self.max_dd):
            if in_pos:
                return self._sell(asset, 100, equity, close)
            return '{"action":"hold"}'

        if in_pos:
            # per-asset stop-loss off the position peak
            if close < self.peak[asset] * (1.0 - self.stop_pct):
                return self._sell(asset, 100, equity, close)
            # trend turned down: exit (fast exit: momentum alone suffices)
            if self.exit_fast:
                h = self.hist[asset]
                if len(h) > self.mom_n and h[-1] / h[-1 - self.mom_n] - 1.0 < -self.mom_thr:
                    return self._sell(asset, 100, equity, close)
            if self._bearish(asset):
                return self._sell(asset, 100, equity, close)
            return '{"action":"hold"}'

        # flat: enter on a confirmed uptrend
        if self._bullish(asset):
            return self._buy(asset, equity, close)
        return '{"action":"hold"}'

    def _buy(self, asset, equity, close):
        pos_value = _value(self.qty[asset], close)
        target = int(equity * self.target_frac)
        need = target - pos_value
        if need <= 0:
            return '{"action":"hold"}'
        pct = -(-need * 100 // equity)  # ceil
        if pct < 20:
            pct = 20
        if pct > 100:
            pct = 100
        # never spend more BTC than is free (balance less pending buys)
        free = self.btc - self._pending_buy_spend()
        while pct >= 20:
            spend = (equity * pct) // 100
            if spend <= free:
                break
            pct -= 1
        if pct < 20:
            return '{"action":"hold"}'
        spend = (equity * pct) // 100
        self.pending.append((asset, "buy", spend))
        # The stop-loss trails the current position's peak: reset it to the
        # entry close, so a previous position's higher peak cannot trigger
        # an immediate stop the moment this one fills.
        self.peak[asset] = close
        return json.dumps({"action": "buy", "pct": pct}, separators=(",", ":"))

    def _sell(self, asset, pct, equity, close):
        left = self.qty[asset] - self._pending_sell_qty(asset)
        if left <= 0:
            return '{"action":"hold"}'
        want = (equity * pct) // 100
        q = (want * PBTC) // close
        if q <= 0:
            return '{"action":"hold"}'
        if q > left:
            q = left
        self.pending.append((asset, "sell", q))
        return json.dumps({"action": "sell", "pct": pct}, separators=(",", ":"))


def main():
    bot = Bot()
    out = sys.stdout
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            line = json.loads(raw)
        except ValueError:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        try:
            answer = bot.on_line(line)
        except Exception:
            # Backstop: any unexpected failure in one decision must not kill
            # the run (exiting early fails it); answer hold and carry on.
            # Nothing is printed, so stderr stays empty.
            answer = '{"action":"hold"}'
        out.write(answer + "\n")
        out.flush()


if __name__ == "__main__":
    main()
