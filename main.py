# BTC Ledger bot — conservative multi-timeframe trend follower.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line on stdin per asset per
# 15-minute step, answered with exactly one JSON decision line on stdout before the
# next line is read. Prices are integer strings in pBTC per whole unit; volume is
# always "0". Decisions: {"action":"hold"} | {"action":"buy","pct":N} |
# {"action":"sell","pct":N}, N a whole number 20..100 (percent of total holdings).
# An order fills at the asset's next candle open with a 0.3% fee; an order decided
# on the last step never fills. Score = final BTC x (1 - worst drawdown), so every
# trade must earn back the 0.6% round-trip fee and drawdown is guarded as jealously
# as profit. See STRATEGY.md for the full reasoning.
#
# Pure Python 3.13 standard library, fully deterministic: integer arithmetic only,
# no randomness, no clock, no network, no floats anywhere. The same input always
# produces the same output, byte for byte.
#
# The grader runs `python3 -P -s /bot/main.py` with this directory mounted at /bot.

import json
import sys

STEP_MS = 15 * 60_000          # one step between consecutive candles of an asset
SCALE = 10 ** 12               # pBTC per BTC; quantities are counted in 1e-12 units
START_PBTC = 1_000_000_000_000  # 1.0 BTC of paper money
FEE_NUM = 9970                 # a fill keeps 99.70% after the 0.3% fee
FEE_DEN = 10000

# --- strategy parameters (documented in STRATEGY.md) ---
MA_SHORT = 6                   # 6 closes  = 1.5 h
MA_LONG = 24                   # 24 closes = 6 h
MOM_LOOKBACK = 12              # 12 closes = 3 h
MOM_BUY_BPS = 200              # buy needs +2.00% momentum over 3 h
MOM_SELL_BPS = -80             # momentum at or below -0.80% helps confirm an exit
BUY_PCT = 50                   # target size of each buy, % of total holdings
STOP_LOSS_BPS = 300            # sell all: price 3% below the entry fill
TRAIL_BPS = 400                # sell all: price 4% below the peak since entry
TAKE_PROFIT_BPS = 900          # take half off: price 9% above the entry fill
MAX_NEW_BUY_STEP = 272         # no new entries in the last 16 steps (4 h)
RISK_OFF_DD_BPS = 500          # equity 5% under its peak: liquidate, stop buying
RISK_ON_DD_BPS = 200           # buying resumes only once drawdown is under 2%
COOLDOWN_STEPS = 2             # steps to wait after a sell before re-buying
FALLBACK_STEP = 240            # if no trade has filled by here, force one
FALLBACK_LAST_STEP = 270       # last step at which the forced trade may be placed
FALLBACK_DESPERATE_STEP = 271  # after this, buy regardless of momentum

HOLD = {"action": "hold"}


def value_pbtc(qty, price):
    """BTC value of qty (1e-12 units) at price (pBTC per whole unit), floored."""
    return (qty * price) // SCALE


class AssetState:
    """Everything the bot remembers about one asset: its close history, its
    position, and any order still waiting to fill."""

    __slots__ = ("closes", "qty", "entry", "peak", "pending", "cooldown_until",
                 "took_profit", "step")

    def __init__(self):
        self.closes = []          # close prices, oldest first, as ints
        self.qty = 0              # units held, in 1e-12 units
        self.entry = 0            # fill price of the current position (pBTC)
        self.peak = 0             # highest close since the position opened
        self.pending = None       # (side, t, spend_or_qty, pct) awaiting a fill
        self.cooldown_until = -1  # step index before which no new buy is allowed
        self.took_profit = False  # already banked half of this position
        self.step = 0             # candles seen for this asset


class Ledger:
    """The bot's own mirror of the replay's books, in exact integers, so it
    always knows its BTC balance, its total holdings E, and its equity peak."""

    def __init__(self):
        self.balance = START_PBTC
        self.assets = {}
        self.peak_equity = START_PBTC
        self.trades_filled = 0
        self.pending_spend = 0    # pBTC committed to buys not yet filled
        self.fallback_used = False  # the insurance buy has been placed once

    def asset(self, name):
        st = self.assets.get(name)
        if st is None:
            st = AssetState()
            self.assets[name] = st
        return st

    def equity(self):
        """Total holdings E: BTC balance plus every position at its latest close."""
        total = self.balance
        for st in self.assets.values():
            if st.qty and st.closes:
                total += value_pbtc(st.qty, st.closes[-1])
        return total

    def note_equity(self):
        e = self.equity()
        if e > self.peak_equity:
            self.peak_equity = e
        return e

    def drawdown_bps(self, equity):
        """Current drawdown from the equity peak, in basis points (integer)."""
        if equity >= self.peak_equity:
            return 0
        return (self.peak_equity - equity) * 10000 // self.peak_equity


def ma(closes, n):
    """Integer mean of the last n closes (len(closes) >= n is the caller's job)."""
    return sum(closes[-n:]) // n


def decide(ledger, line):
    """The decision for one candle line. A line that cannot be read is answered
    hold, so the bot stays in lockstep whatever arrives."""
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(c, dict):
        return HOLD
    asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
    if not isinstance(asset, str) or type(t) is not int:
        return HOLD
    if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
            and isinstance(close, str) and close.isascii() and close.isdigit()):
        return HOLD
    if len(open_) > 20 or len(close) > 20:
        return HOLD
    o, k = int(open_), int(close)
    st = ledger.asset(asset)

    # --- settle any order decided on this asset's previous line ---------------
    # It filled at this candle's open only when this is the very next step; a
    # later line means the asset had no candle at the next step and the order
    # was rejected, so nothing changed.
    pending = st.pending
    st.pending = None
    if pending is not None and t == pending[1] + STEP_MS:
        side, _pt, amount, _pct = pending
        if side == "buy":
            qty = (amount * FEE_NUM // FEE_DEN) * SCALE // o if o else 0
            if qty > 0:
                ledger.balance -= amount
                st.qty += qty
                st.entry = o
                st.peak = o
                st.took_profit = False
                ledger.trades_filled += 1
            ledger.pending_spend -= amount
        else:  # sell
            qty = amount if amount < st.qty else st.qty
            if qty > 0 and st.qty > 0:
                proceeds = value_pbtc(qty, o) * FEE_NUM // FEE_DEN
                ledger.balance += proceeds
                st.qty -= qty
                ledger.trades_filled += 1
                if st.qty == 0:
                    st.entry = 0
                    st.peak = 0
                    st.took_profit = False
    elif pending is not None and pending[0] == "buy":
        ledger.pending_spend -= pending[2]

    # --- record the candle, update the equity peak ---------------------------
    st.closes.append(k)
    st.step += 1
    if st.qty:
        if k > st.peak:
            st.peak = k
    equity = ledger.note_equity()
    dd = ledger.drawdown_bps(equity)

    closes = st.closes
    n = len(closes)
    holding = st.qty > 0

    # --- exits first: protect what is held ------------------------------------
    if holding and st.pending is None:
        # Stop-loss: 3% below the entry fill. Trailing stop: 4% below the peak
        # since entry. Trend break: close under the long average. Any of them
        # sells the whole position; a sell larger than the position closes it.
        if (k * 10000 <= st.entry * (10000 - STOP_LOSS_BPS)
                or k * 10000 <= st.peak * (10000 - TRAIL_BPS)
                or (n >= MA_LONG and k < ma(closes, MA_LONG))):
            st.pending = ("sell", t, st.qty, 100)
            st.cooldown_until = st.step + COOLDOWN_STEPS
            return {"action": "sell", "pct": 100}
        # Momentum collapse while the short trend has turned too: also exit.
        if n > MOM_LOOKBACK:
            prev = closes[-1 - MOM_LOOKBACK]
            if k < ma(closes, MA_SHORT) and k * 10000 <= prev * (10000 + MOM_SELL_BPS):
                st.pending = ("sell", t, st.qty, 100)
                st.cooldown_until = st.step + COOLDOWN_STEPS
                return {"action": "sell", "pct": 100}
        # Profit target: bank half the position once it is 9% above entry, then
        # restart the trailing stop from the new level.
        if not st.took_profit and k * 10000 >= st.entry * (10000 + TAKE_PROFIT_BPS):
            pos_value = value_pbtc(st.qty, k)
            pct = pos_value * 50 // equity if equity else 0
            if pct >= 20:
                qty = (equity * pct // 100) * SCALE // k if k else 0
                if qty >= st.qty:
                    qty = st.qty
                if qty > 0:
                    st.pending = ("sell", t, qty, pct)
                    st.took_profit = True
                    st.entry = k
                    st.peak = k
                    return {"action": "sell", "pct": pct}
            else:
                # Position too small to halve in one legal order: close it all.
                st.pending = ("sell", t, st.qty, 100)
                st.cooldown_until = st.step + COOLDOWN_STEPS
                return {"action": "sell", "pct": 100}

    # --- entries: only on a confirmed uptrend, only with room to pay ---------
    if not holding and st.pending is None and st.step <= MAX_NEW_BUY_STEP \
            and st.step > st.cooldown_until and dd < RISK_OFF_DD_BPS:
        buy = False
        if n >= MA_LONG and n > MOM_LOOKBACK:
            ma_s = ma(closes, MA_SHORT)
            ma_l = ma(closes, MA_LONG)
            prev = closes[-1 - MOM_LOOKBACK]
            # Price above both averages, short average above long, 3 h momentum
            # at least +2.00% (well above the 0.6% round-trip fee), candle closed up.
            if k > ma_s and ma_s > ma_l and k * 10000 >= prev * (10000 + MOM_BUY_BPS) \
                    and k > o:
                buy = True
        # Fallback: the minimum bar is one filled trade. If none has filled by
        # step 240, take the strongest-momentum asset available instead of
        # risking a prize-less hold-only run. If even that never fires (a flat
        # or falling market), buy unconditionally from step 271: one small
        # losing trade still beats no trade at all. Placed at most once.
        if not buy and not ledger.fallback_used and ledger.trades_filled == 0 \
                and n > MOM_LOOKBACK:
            if st.step >= FALLBACK_STEP and st.step <= FALLBACK_LAST_STEP:
                prev = closes[-1 - MOM_LOOKBACK]
                if k >= prev:
                    buy = True
            elif st.step >= FALLBACK_DESPERATE_STEP:
                buy = True
        if buy:
            free = ledger.balance - ledger.pending_spend
            pct = BUY_PCT
            affordable = free * 100 // equity if equity else 0
            if affordable < pct:
                pct = affordable
            if pct >= 20:
                spend = equity * pct // 100
                if spend <= free and spend > 0:
                    ledger.pending_spend += spend
                    st.pending = ("buy", t, spend, pct)
                    if ledger.trades_filled == 0 and st.step >= FALLBACK_STEP:
                        ledger.fallback_used = True
                    return {"action": "buy", "pct": pct}

    # --- risk-off: a deep equity drawdown liquidates every position -----------
    if holding and st.pending is None and dd >= RISK_OFF_DD_BPS:
        st.pending = ("sell", t, st.qty, 100)
        st.cooldown_until = st.step + COOLDOWN_STEPS
        return {"action": "sell", "pct": 100}

    return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout, flushed at
    once, until end of input; then exit. Nothing is ever written to stderr."""
    ledger = Ledger()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide(ledger, line), separators=(",", ":")) + "\n")
        out.flush()


main()
