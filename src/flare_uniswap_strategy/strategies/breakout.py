from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from flare_uniswap_strategy.models import Bar, RuntimeState, Signal
from flare_uniswap_strategy.strategies.base import Strategy


class BreakoutStrategy(Strategy):
    def __init__(self, lookback_bars: int, threshold_bps: int, trade_amount_usdc: Decimal) -> None:
        self.lookback_bars = lookback_bars
        self.threshold_bps = Decimal(threshold_bps) / Decimal(10_000)
        self.trade_amount_usdc = trade_amount_usdc

    def on_bar(self, bar: Bar, prior_bars: Sequence[Bar], state: RuntimeState) -> Signal:
        if len(prior_bars) < self.lookback_bars:
            return Signal(action="HOLD", reason="warmup")

        window = list(prior_bars[-self.lookback_bars :])
        highest_high = max(item.high for item in window)
        lowest_low = min(item.low for item in window)

        if state.position == "FLAT_USDC":
            trigger = highest_high * (Decimal(1) - self.threshold_bps)
            if bar.close >= trigger:
                return Signal(
                    action="BUY_ETH",
                    reason="breakout_entry",
                    size_usdc=self.trade_amount_usdc,
                )
            return Signal(action="HOLD", reason="no_entry")

        trigger = lowest_low * (Decimal(1) + self.threshold_bps)
        if bar.close <= trigger:
            return Signal(action="SELL_ETH", reason="breakout_exit")
        return Signal(action="HOLD", reason="no_exit")

