# Strategy: Conservative Multi-Timeframe Trend Following

## The game in one paragraph

The bot starts with 1.0 BTC of paper money and trades ETH, SOL and RAY against
BTC on 288 fifteen-minute candles (11–14 Dec 2026). Every trade pays a 0.3% fee
and fills at the next candle's open, so a round trip costs ~0.6% before it makes
anything. The score is **final BTC × (1 − worst drawdown)**, so a trade that
earns 2% but costs 5% of drawdown on the way is a bad trade. This bot is built
around that product: it only trades when the expected move clears the fee with
margin, it sizes so that no single asset can sink the account, and it exits
mechanically the moment the trend that justified the entry is gone.

## What the bot sees

One JSON candle line per asset per step, in the order ETH, SOL, RAY. Prices are
integer strings in pBTC per whole unit; volume is always `"0"` and is ignored.
The bot keeps, per asset, the full history of closes it has received, and it
keeps its own ledger: BTC balance, quantity held per asset, entry fill price,
highest close since entry, and any order still waiting to fill. Nothing else is
remembered, because nothing else is sent — there is no server state beyond the
candle lines. All arithmetic is exact integer math on pBTC; no floats, no
randomness, no clock, no network. The same input always yields the same output.

## Entry — buy only a confirmed uptrend

A buy is considered only when **all** of these hold for that asset's candle:

1. **Warm-up done** — at least 24 closes seen (6 hours), so both moving
   averages exist.
2. **Price above the short average** — close > MA(6 closes, 1.5 h).
3. **Short average above the long average** — MA(6) > MA(24 closes, 6 h).
   The trend must be confirmed on two timeframes, not one lucky candle.
4. **Momentum clears the fee with margin** — close is at least **+2.00%**
   above the close 12 steps (3 h) ago. A round trip costs ~0.6%; the sweep
   over the practice window and synthetic regimes showed +0.80% lets too much
   noise through, while +2.00% keeps only moves with room to pay the fee
   several times over.
5. **Candle closed up** — close > open of the same candle.
6. **No position, no pending order, no cooldown** — 2 steps must pass after a
   sell before the same asset can be re-bought, to stop whipsaw churn.
7. **Room to pay** — the spend must fit the free BTC balance after pending
   buys are reserved; the bot never sends an order the replay would reject
   for insufficient funds.
8. **No deep drawdown** — buying stops while total equity is 5% or more under
   its peak (see Risk below).
9. **Not too late** — no new entries after step 272 (the last 4 hours), when
   there is no time left for a trend to pay.

**Sizing: 50% of total holdings** (`pct = 50`) per buy, capped by what the free
balance affords (never below the 20% legal minimum). Three assets at 50% would
be 150% of holdings, so the affordability cap is what keeps the second and
third buys honest — the bot never goes all-in on one asset and never
over-commits the account. Position sizing is the drawdown control: a 10%
adverse move in one asset costs the account ~5%, not 10%.

## Exit — sell the moment the story breaks

Exits are checked before entries on every candle, in this order:

1. **Stop-loss — 3% below the entry fill.** The thesis was wrong; get out whole.
2. **Trailing stop — 4% below the highest close since entry.** Winners are
   allowed to run, but never allowed to give back more than 4% from their best.
3. **Trend break — close below MA(24).** The 6-hour trend that justified the
   entry is gone; exit whole, even if the stop-loss has not triggered.
4. **Momentum collapse — 3 h momentum at or below −0.80% while the close is
   under MA(6).** A sharp short-term reversal that the long average has not
   caught yet. The extra short-average condition keeps ordinary pullbacks
   inside an intact uptrend from triggering an exit.
5. **Profit target — 9% above the entry fill.** Bank **half** the position
   (the sell `pct` is computed from the position's share of total holdings, so
   it really is half the position), then restart the entry and the trailing
   stop from the new level. If the position is too small to halve in one legal
   order (under 20% of holdings), close it all instead.

Every exit sells 100% of the position except the profit target. A sell that
asks for more than the position holds closes the whole position, so exits can
never strand a dust position.

## Risk — the drawdown half of the score

- The bot tracks its own equity (BTC balance + positions at latest closes)
  and its peak. While equity sits **5% or more under its peak**, it liquidates
  every position and refuses new buys; buying resumes only once the drawdown
  is back under 2%. This is the direct defence of the `(1 − D)` factor.
- No leverage, no shorting, no martingale: position size is a fixed fraction
  of holdings, so losses shrink the next trade instead of doubling it.
- **Sideways markets:** when price chops between the averages with no
  momentum, no entry condition fires and the bot simply holds BTC. Holding
  BTC scores 1.0 × (1 − 0) = 1.0 with zero drawdown; a churned account scores
  less. Doing nothing is a valid, often best, answer.

## The minimum bar — at least one filled trade

An entry with no filled trade takes no prize even if it would have scored
highest. If **no trade has filled by step 240** and an asset's 3 h momentum is
non-negative, the bot buys it (50% of holdings, affordability-capped) rather
than risk a prize-less hold-only run. If even that never fires — a flat or
falling market — it buys unconditionally from step 271, so a fill is still
guaranteed before the window ends. The insurance buy is placed at most once,
and only the first asset line that qualifies takes it. In practice the trend
rules trade long before this; the fallback is insurance, not the strategy.

## Determinism

Two runs on the same candles produce byte-identical action logs: every decision
is a pure function of the candle lines received so far, computed with integer
arithmetic only. There is no randomness to seed, no time read, no network
access, no dictionary-order dependence (per-asset state lives in a keyed dict
but is only ever read by that asset's own line), and no output on stderr.
