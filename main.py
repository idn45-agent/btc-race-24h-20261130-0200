"""cbBTC range-trading bot for make.fun btc-race-24h-20261130-0200.

The dev window is almost flat overall (+0.15% start to finish) but swings
~4.4% peak to trough, so a buy-and-hold entry loses money here after the
~26 bps a full-size round trip costs (4 bps fee + 2 bps slippage +
constant-product price impact). This bot instead sits in cash and buys the
dip: it waits until the close has fallen a set distance below the high of
the recent window, buys the whole equity in one order, and sells when the
price recovers to a target, when it falls further to a hard stop, or when
it retraces from its post-entry peak after first rising. A drawdown guard
halts new entries past a 10% equity drawdown and closes an open position
past 15%, and no new trade is opened in the last two hours of the window,
so a fresh position is never forced to flatten before it can work.

Stage 1: plain dip entry, no bounce filter. Stage 2 adds the
bounce-confirmation revision (see the builder log): buy only once the fall
has paused -- the latest close above the previous close -- unless the fall
is very deep, where waiting costs more than the extra knife risk. The
revision exists because a shallow dip bought mid-fall near the window's
highs rides the collapse down to the hard stop; waiting for the pause
keeps the bot out of those.

Deterministic: no clock, no network, no randomness, no environment reads.
The only state is the bar history and the open-trade record. The bot
speaks agent-fun/bars-replay/v1 through the vendored kit shim (vendor/).
Run: python3 -P -s main.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

SYMBOL = "CBBTC"
BPS = 10_000
WINDOW_BARS = 1440


class Params:
    """Tunable strategy knobs (swept offline on the dev window)."""

    def __init__(self):
        self.lookback = 110       # bars of closes scanned for the recent high
        self.drop_bps = 100       # entry: close this far below the recent high
        self.deep_bps = 150       # entry at once when the fall is this deep
        self.take_bps = 100       # exit: close this far above the entry fill
        self.stop_bps = 150       # exit: close this far below the entry fill
        self.arm_bps = 50         # trailing exit arms once up this far
        self.trail_bps = 80       # trailing exit: give back this much from peak
        self.halt_dd_bps = 1000   # no new entries past this equity drawdown
        self.exit_dd_bps = 1500   # close the position past this drawdown
        self.tail_bars = 120      # no new entries in the last N bars
        self.slip_bps = 120       # max slippage allowed on every order


P = Params()


class Trade:
    """The open position's record, fed by the fills each batch reports."""

    def __init__(self):
        self.fill_price = None
        self.high_since_fill = None

    def open(self, price):
        self.fill_price = price
        self.high_since_fill = price

    def close_trade(self):
        self.fill_price = None
        self.high_since_fill = None

    @property
    def is_open(self):
        return self.fill_price is not None


class DipBot:
    """Bar history + trade record; one decision per batch."""

    def __init__(self):
        self.history = []         # closes, oldest first, price_scale 5 ints
        self.trade = Trade()
        self.best_equity = 0      # peak equity seen, quote units

    # -- wire ---------------------------------------------------------
    def on_batch(self, state, batch):
        if state.warming_up:
            return []
        close = state.close(SYMBOL)
        if close is None:
            return []
        self.history.append(close)
        self._absorb_fills(batch)
        if state.equity > self.best_equity:
            self.best_equity = state.equity
        dd_bps = self._drawdown_bps(state.equity)
        holding = state.positions.get(SYMBOL)
        if holding is not None and holding.qty > 0:
            return self._exit_decision(state, holding, close, dd_bps)
        return self._entry_decision(state, close, dd_bps)

    def _absorb_fills(self, batch):
        for fill in batch.get("fills") or []:
            if fill.get("symbol") != SYMBOL or fill.get("status") != "filled":
                continue
            if fill.get("side") == "buy":
                self.trade.open(int(fill["price"]))
            elif fill.get("side") == "sell":
                self.trade.close_trade()

    def _drawdown_bps(self, equity):
        if self.best_equity <= 0:
            return 0
        return (self.best_equity - equity) * BPS // self.best_equity

    # -- exits --------------------------------------------------------
    def _exit_decision(self, state, holding, close, dd_bps):
        entry = self._entry_price(holding)
        if self.trade.high_since_fill is None:
            self.trade.high_since_fill = close
        elif close > self.trade.high_since_fill:
            self.trade.high_since_fill = close
        peak = self.trade.high_since_fill

        out = False
        if dd_bps >= P.exit_dd_bps:
            out = True            # equity drawdown guard fires
        elif close <= entry * (BPS - P.stop_bps) // BPS:
            out = True            # hard stop below the entry
        elif close >= entry * (BPS + P.take_bps) // BPS:
            out = True            # recovered to the take-profit target
        elif (
            peak >= entry * (BPS + P.arm_bps) // BPS
            and close <= peak * (BPS - P.trail_bps) // BPS
        ):
            out = True            # trailed back from the post-entry peak
        if not out:
            return []
        return [{
            "side": "sell",
            "symbol": SYMBOL,
            "qty": holding.qty,
            "max_slippage_bps": P.slip_bps,
        }]

    def _entry_price(self, holding):
        """Fill price if we saw the buy land, else the cost basis."""
        if self.trade.fill_price is not None:
            return self.trade.fill_price
        # cost_quote_units is the notional spent; value = qty*price//10**7.
        return holding.cost * 10 ** 7 // max(holding.qty, 1)

    # -- entries ------------------------------------------------------
    def _entry_decision(self, state, close, dd_bps):
        if dd_bps >= P.halt_dd_bps:
            return []             # drawdown guard: stay in cash
        if len(self.history) < P.lookback:
            return []             # not enough history yet
        if state.seq >= WINDOW_BARS - P.tail_bars:
            return []             # too late in the window for a new trade
        if state.cash <= 0:
            return []
        recent_high = max(self.history[-P.lookback:])
        if close > recent_high * (BPS - P.drop_bps) // BPS:
            return []             # no dip yet
        # Buy only once the fall has paused: the latest close must be above
        # the previous close, so we do not catch a knife mid-fall -- unless
        # the fall is very deep (>= deep_bps), where waiting costs more
        # than the extra knife risk.
        deep = close <= recent_high * (BPS - P.deep_bps) // BPS
        if not deep and (len(self.history) < 2 or close <= self.history[-2]):
            return []
        return [{
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": state.cash,
            "max_slippage_bps": P.slip_bps,
        }]


makefun_bars.run(DipBot().on_batch)
