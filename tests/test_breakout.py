from datetime import datetime, timezone
from decimal import Decimal
import unittest

from flare_uniswap_strategy.models import Bar, RuntimeState
from flare_uniswap_strategy.strategies.breakout import BreakoutStrategy


def make_bar(price: str, ts: int) -> Bar:
    value = Decimal(price)
    return Bar(
        open_ts=datetime.fromtimestamp(ts, tz=timezone.utc),
        close_ts=datetime.fromtimestamp(ts + 5, tz=timezone.utc),
        open=value,
        high=value,
        low=value,
        close=value,
    )


class BreakoutStrategyTests(unittest.TestCase):
    def test_returns_warmup_before_lookback(self) -> None:
        strategy = BreakoutStrategy(lookback_bars=2)
        state = RuntimeState(phase="strategy_live", status="running")
        signal = strategy.on_bar(make_bar("100", 0), [make_bar("100", 0)], state)
        self.assertEqual(signal.action, "HOLD")
        self.assertEqual(signal.reason, "warmup")

    def test_target_allocation_is_zero_below_midpoint(self) -> None:
        strategy = BreakoutStrategy(lookback_bars=2)
        state = RuntimeState(phase="strategy_live", status="running")
        signal = strategy.on_bar(
            make_bar("100", 20),
            [make_bar("100", 0), make_bar("110", 5)],
            state,
        )
        self.assertEqual(signal.action, "REBALANCE")
        self.assertEqual(signal.target_allocation, Decimal("0"))
        self.assertEqual(signal.channel_mid, Decimal("105"))

    def test_target_allocation_scales_linearly_in_upper_half(self) -> None:
        strategy = BreakoutStrategy(lookback_bars=2)
        state = RuntimeState(phase="strategy_live", status="running")
        signal = strategy.on_bar(
            make_bar("107.5", 20),
            [make_bar("100", 0), make_bar("110", 5)],
            state,
        )
        self.assertEqual(signal.action, "REBALANCE")
        self.assertEqual(signal.target_allocation, Decimal("0.5"))

    def test_target_allocation_caps_at_one_above_upper_band(self) -> None:
        strategy = BreakoutStrategy(lookback_bars=2)
        state = RuntimeState(phase="strategy_live", status="running")
        signal = strategy.on_bar(
            make_bar("115", 20),
            [make_bar("100", 0), make_bar("110", 5)],
            state,
        )
        self.assertEqual(signal.action, "REBALANCE")
        self.assertEqual(signal.target_allocation, Decimal("1"))


if __name__ == "__main__":
    unittest.main()
