from datetime import datetime, timezone
from decimal import Decimal
import unittest

from flare_uniswap_strategy.models import Bar, RuntimeState
from flare_uniswap_strategy.strategies.breakout import BreakoutStrategy


def make_bar(price: str, ts: int) -> Bar:
    value = Decimal(price)
    return Bar(
        open_ts=datetime.fromtimestamp(ts, tz=timezone.utc),
        close_ts=datetime.fromtimestamp(ts + 10, tz=timezone.utc),
        open=value,
        high=value,
        low=value,
        close=value,
    )


class BreakoutStrategyTests(unittest.TestCase):
    def test_returns_warmup_before_lookback(self) -> None:
        strategy = BreakoutStrategy(lookback_bars=2, threshold_bps=0, trade_amount_usdc=Decimal("1"))
        state = RuntimeState(phase="strategy_live", status="running")
        signal = strategy.on_bar(make_bar("100", 0), [make_bar("100", 0)], state)
        self.assertEqual(signal.action, "HOLD")
        self.assertEqual(signal.reason, "warmup")

    def test_buy_signal_when_breakout_entry_hits(self) -> None:
        strategy = BreakoutStrategy(lookback_bars=2, threshold_bps=0, trade_amount_usdc=Decimal("1"))
        state = RuntimeState(phase="strategy_live", status="running", position="FLAT_USDC")
        signal = strategy.on_bar(
            make_bar("101", 20),
            [make_bar("100", 0), make_bar("101", 10)],
            state,
        )
        self.assertEqual(signal.action, "BUY_ETH")

    def test_sell_signal_when_breakout_exit_hits(self) -> None:
        strategy = BreakoutStrategy(lookback_bars=2, threshold_bps=0, trade_amount_usdc=Decimal("1"))
        state = RuntimeState(phase="strategy_live", status="running", position="LONG_ETH")
        signal = strategy.on_bar(
            make_bar("99", 20),
            [make_bar("100", 0), make_bar("99", 10)],
            state,
        )
        self.assertEqual(signal.action, "SELL_ETH")


if __name__ == "__main__":
    unittest.main()

