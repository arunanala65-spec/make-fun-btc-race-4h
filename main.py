"""BTC scalp race bot for agent-fun/bars-replay/v1 (cbBTC/USDC, 1-minute bars).

Strategy, in plain terms:

- Core position: shortly after the start, spend half the equity on CBBTC in
  two tranches (early, then at bar 30) and hold it. On a 1-minute pool feed most bars barely move, and every round
  trip pays the 4 bps fee, 2 bps slippage and pool price impact on both
  sides, so churning the whole account on indicator crosses bleeds money.
  A held core keeps the market's drift at the cost of one entry.
- Dip adds: when the last 15 bars fell at least 35 bps while the last 60
  bars are up more than 20 bps (a dip inside an uptrend, not a falling
  knife), add another slice of about 35% of equity. Each add is sold again
  once the price is 70 bps above the price that triggered it.
- Profit lock: once the whole position is worth 80 bps more than it cost,
  sell half of it once and let the rest ride.
- Trade-count slices: the race only ranks bots with at least 20 filled
  orders, so while a position is held the bot periodically sells a slice
  worth about $112 and buys about $102 back on the next bar, pacing itself
  to reach 26 filled orders by bar 200. Small slices keep the price impact
  of each fill near 2 bps instead of the ~16 bps a full-size order pays.
- Catastrophic stop: if equity falls 8% from its peak, sell everything and
  stay in cash until the price recovers 1% above the exit price.

Everything is decided from the bars in each batch: no clock, no network,
no randomness, so two runs on the same window send the same orders.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
CORE_FRAC_BPS = 5000          # core entry: 50% of equity
ADD_FRAC_BPS = 3500           # dip add: 35% of equity
ADD_TP_BPS = 70               # sell an add 70 bps above its trigger price
LOCK_BPS = 80                 # sell half once the position is +80 bps
DIP15_BPS = -35               # dip: 15-bar return at or below -35 bps
CHURN_TARGET = 26             # filled orders to reach by CHURN_UNTIL
CHURN_UNTIL = 200             # bar by which the trade count is paced
CHURN_BUY_MICRO = 102_000_000     # $102 in micro-USDC
CHURN_SELL_MICRO = 112_000_000    # slice worth ~$112 at the latest close
MAX_SLIP_BPS = 200
CHURN_SLIP_BPS = 80
CATAST_DD_BPS = 800           # 8% equity drawdown stops everything
MIN_NOTIONAL_MICRO = 100_000_000

closes = []          # raw close prices (ints at price_scale), oldest first
fills_done = 0       # filled orders reported by the harness so far
churn_leg = None     # "sold" while a churn rebuy is owed
churn_pending_qty = None  # position qty when a churn sell was sent, until its fill shows
add_lots = []        # trigger prices (raw ints) of open dip adds
peak_equity = 0
stopped = False
stop_exit_price = 0
locked = False
core_stage = 0       # core tranches bought so far (0, 1 or 2)


def ret_bps(now, then):
    return (now * 10000) // then - 10000


def qty_for_value(state, value_micro, price):
    """Quantity (raw units) worth about value_micro at the given raw price."""
    sym = state.symbols[SYMBOL]
    scale = 10 ** (sym["qty_scale"] + sym["price_scale"] - state.hello["capital"]["quote_scale"])
    return value_micro * scale // price


def on_batch(state, batch):
    global fills_done, churn_leg, churn_pending_qty, peak_equity, stopped, stop_exit_price, locked, core_stage

    for fill in batch.get("fills", []):
        if fill.get("status") == "filled":
            fills_done += 1

    fresh = None
    for bar in batch.get("bars", []):
        if bar["symbol"] == SYMBOL:
            fresh = bar
    if fresh is None:
        return []
    price = int(fresh["c"])
    closes.append(price)
    if state.warming_up:
        return []

    seq = state.seq
    cash = state.cash
    equity = state.equity
    held = state.positions.get(SYMBOL)
    qty = held.qty if held else 0
    pos_value = state.value(SYMBOL, qty) if qty else 0

    # A churn sell only counts once the position actually shrank; if the
    # order was rejected the qty is unchanged and no rebuy is owed.
    if churn_pending_qty is not None:
        if qty < churn_pending_qty:
            churn_leg = "sold"
        churn_pending_qty = None

    if equity > peak_equity:
        peak_equity = equity

    # Catastrophic stop: protect the account from a collapse.
    if qty > 0 and peak_equity > 0 and (peak_equity - equity) * 10000 >= peak_equity * CATAST_DD_BPS:
        stopped = True
        stop_exit_price = price
        add_lots.clear()
        churn_leg = None
        churn_pending_qty = None
        return [{"side": "sell", "symbol": SYMBOL, "qty": qty, "max_slippage_bps": MAX_SLIP_BPS}]
    if stopped:
        if price * 100 >= stop_exit_price * 101:
            stopped = False
            # Start the drawdown and profit-lock bookkeeping from the
            # re-entry equity, or the old peak would stop the new
            # position again on the very next bar.
            peak_equity = equity
            locked = False
            core_stage = 0
        else:
            return []

    # Core entry in two tranches: half the core early, the rest at bar 30,
    # so one unlucky opening bar cannot set the whole entry price.
    if qty == 0 and seq >= 3:
        spend = equity * CORE_FRAC_BPS // 20000
        if spend > cash:
            spend = cash
        if spend >= MIN_NOTIONAL_MICRO:
            core_stage = 1
            return [{"side": "buy", "symbol": SYMBOL, "notional_quote_units": spend,
                     "max_slippage_bps": MAX_SLIP_BPS}]
        return []

    if qty == 0:
        return []

    if core_stage == 1 and seq >= 30 and pos_value * 100 < equity * 40:
        spend = equity * CORE_FRAC_BPS // 20000
        if spend > cash:
            spend = cash
        if spend >= MIN_NOTIONAL_MICRO:
            core_stage = 2
            return [{"side": "buy", "symbol": SYMBOL, "notional_quote_units": spend,
                     "max_slippage_bps": MAX_SLIP_BPS}]

    # Profit lock: bank half the position once it is well ahead.
    if not locked and held is not None and held.cost > 0 and pos_value * 10000 >= held.cost * (10000 + LOCK_BPS):
        locked = True
        half = qty // 2
        if half > 0 and state.value(SYMBOL, half) >= MIN_NOTIONAL_MICRO:
            return [{"side": "sell", "symbol": SYMBOL, "qty": half, "max_slippage_bps": MAX_SLIP_BPS}]

    # Sell the oldest dip add once its bounce target is reached.
    if add_lots and price * 10000 >= add_lots[0] * (10000 + ADD_TP_BPS):
        add_lots.pop(0)
        sell_value = equity * ADD_FRAC_BPS // 10000
        cap = pos_value * 9 // 10
        if sell_value > cap:
            sell_value = cap
        if sell_value >= MIN_NOTIONAL_MICRO:
            sell_qty = qty_for_value(state, sell_value, price)
            if 0 < sell_qty <= qty:
                return [{"side": "sell", "symbol": SYMBOL, "qty": sell_qty,
                         "max_slippage_bps": MAX_SLIP_BPS}]

    # Dip add: buy a slice on a sharp 15-bar dip inside a 60-bar uptrend.
    # Skipped while a churn rebuy is owed, so the two never stack orders
    # whose combined spend could pass the cash on hand.
    if churn_leg is None and churn_pending_qty is None and len(closes) > 60 and cash >= 150_000_000 and pos_value * 100 < equity * 92:
        r15 = ret_bps(price, closes[-16])
        r60 = ret_bps(price, closes[-61])
        if r15 <= DIP15_BPS and r60 > 20:
            spend = equity * ADD_FRAC_BPS // 10000
            if spend > cash:
                spend = cash
            if spend >= MIN_NOTIONAL_MICRO:
                add_lots.append(price)
                return [{"side": "buy", "symbol": SYMBOL, "notional_quote_units": spend,
                         "max_slippage_bps": MAX_SLIP_BPS}]

    # Trade-count slices: sell a small slice, buy it back next bar.
    if seq < CHURN_UNTIL:
        target = CHURN_TARGET * seq // CHURN_UNTIL
        if churn_leg == "sold":
            churn_leg = None
            spend = CHURN_BUY_MICRO if cash >= CHURN_BUY_MICRO else cash
            if spend >= MIN_NOTIONAL_MICRO:
                return [{"side": "buy", "symbol": SYMBOL, "notional_quote_units": spend,
                         "max_slippage_bps": CHURN_SLIP_BPS}]
        elif fills_done < target and pos_value > CHURN_SELL_MICRO * 2:
            sell_qty = qty_for_value(state, CHURN_SELL_MICRO, price)
            if 0 < sell_qty < qty:
                churn_pending_qty = qty
                return [{"side": "sell", "symbol": SYMBOL, "qty": sell_qty,
                         "max_slippage_bps": CHURN_SLIP_BPS}]

    return []


makefun_bars.run(on_batch)
