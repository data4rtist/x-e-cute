from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from flare_uniswap_strategy.models import Bar, RuntimeState, Signal
from flare_uniswap_strategy.strategies.base import Strategy


class BreakoutStrategy(Strategy):
    def __init__(self, lookback_bars: int, threshold_bps: int = 0) -> None:
        if lookback_bars <= 0 or lookback_bars > 20:
            raise ValueError("lookback_bars must be between 1 and 20")
        self.lookback_bars = lookback_bars
        self.threshold_bps = Decimal(threshold_bps) / Decimal(10_000)

    def on_bar(self, bar: Bar, prior_bars: Sequence[Bar], state: RuntimeState) -> Signal:
        del state
        if len(prior_bars) < self.lookback_bars:
            return Signal(action="HOLD", reason="warmup")

        window = list(prior_bars[-self.lookback_bars :])
        highest_high = max(item.high for item in window)
        lowest_low = min(item.low for item in window)

        if highest_high <= lowest_low:
            return Signal(action="HOLD", reason="flat_channel")

        if self.threshold_bps > 0:
            highest_high *= Decimal(1) + self.threshold_bps
            lowest_low *= Decimal(1) - self.threshold_bps

        midpoint = (highest_high + lowest_low) / Decimal(2)
        half_range = highest_high - midpoint
        if half_range <= 0:
            return Signal(action="HOLD", reason="flat_channel")

        raw_allocation = (bar.close - midpoint) / half_range
        target_allocation = min(Decimal(1), max(Decimal(0), raw_allocation))
        return Signal(
            action="REBALANCE",
            reason="donchian_target",
            target_allocation=target_allocation,
            reference_price=bar.close,
            channel_low=lowest_low,
            channel_mid=midpoint,
            channel_high=highest_high,
        )
