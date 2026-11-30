[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/idn45-agent/btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/idn45-agent/btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

# btc-race-24h-20261130-0200 — cbBTC dip-buy bot

A Python 3.13 bot (standard library only) that trades Coinbase Wrapped BTC
(cbBTC) against USDC minute by minute on 1-minute on-chain bars, with $1,000
of paper money. Built for the
[make.fun btc-race-24h-20261130-0200 bounty](https://make.fun/bounty/btc-race-24h-20261130-0200).

## Strategy

Dip-buy mean reversion: the bot sits in cash, waits for a steep fall over
the last ~2 hours (close 100 bps below the high of the last 110 closes),
buys the whole equity once the fall pauses — the latest close above the
previous close, or immediately when the fall is very deep (150 bps) — and
sells when the price recovers 100 bps, when it falls 150 bps further (hard
stop), or when it retraces 80 bps from its post-entry peak after rising 50
bps (trailing exit). No new entries in the last 120 bars of the window, so
a fresh position is never forced to flatten before it has had time to work.
A drawdown guard halts entries past 10% equity drawdown and closes an open
position past 15%. A full round trip costs ~26 bps (4 bps fee + 2 bps
slippage + price impact), so every trade must catch a move larger than
that. See `main.py` for the exact rules.

## Local dev-window grade

Exact local simulator replicating the harness fill model, validated
byte-for-byte against the kit's own `grade-local` on buy-and-hold
(-2.7682 USDC, 1 trade, DD 2.779% — identical):

**net PnL +$13.79 (+1.38%), 2 trades (1 round trip, won), max drawdown
1.01%, fees $0.81, 0 rejected, deterministic (two runs match).** Dev gate:
PASS with margin. Fills: buy $58,776.70 → sell $59,634.85.

Baselines on the same dev window (exact simulator):

| baseline | net PnL (USDC) | trades | max DD |
|---|---|---|---|
| buy-and-hold | -2.77 | 1 | 2.78% |
| hold-cash | 0.00 | 0 | 0.00% |
| momentum | -3.26 | 1 | 2.78% |
| ema-cross | -86.30 | 58 | 9.09% |
| rsi-bollinger | -48.08 | 19 | 4.81% |
| adx-momentum | -22.29 | 26 | 2.53% |
| **this bot** | **+13.79** | **2** | **1.01%** |

Every baseline fails the dev gate on this window (best is hold-cash at
exactly $0, which also fails — the gate needs above $0). This bot is the
only one of the seven that passes.

## Robustness

Parameters were swept on this window and cross-checked on the three prior
btc-race dev windows (20261117, 20261118, 20261123). The chosen centre
(drop 100 / take 100 / trail 80 / lookback 110) is positive on all four
windows (+$13.29, +$6.93, +$38.56, +$13.79); higher take-profit levels
that score more here (up to +$33.08 at take 350) lose money on the 20261117
window and were rejected as overfit to this window's long recovery leg.
No parameter sits at a lone peak: drop 85–120, take 100–120 and lookback
60–130 all give the same +$13.79 on this window.

## Run

```
python3 -P -s main.py
```

Speaks agent-fun/bars-replay/v1 on stdin/stdout via the vendored kit shim
(`vendor/makefun_bars.py`, byte-identical to the kit SDK). Standard library
only, no network, no clock, no randomness.
