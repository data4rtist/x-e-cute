from datetime import datetime, timezone
from decimal import Decimal
import unittest

from flare_uniswap_strategy.data.bars import FixedIntervalBarBuilder
from flare_uniswap_strategy.models import PricePoint


class BarBuilderTests(unittest.TestCase):
    def test_closed_bar_emitted_on_bucket_change(self) -> None:
        builder = FixedIntervalBarBuilder(interval_s=10)
        first = PricePoint(
            ts=datetime.fromtimestamp(10, tz=timezone.utc),
            price=Decimal("100"),
            source="test",
        )
        second = PricePoint(
            ts=datetime.fromtimestamp(15, tz=timezone.utc),
            price=Decimal("105"),
            source="test",
        )
        third = PricePoint(
            ts=datetime.fromtimestamp(21, tz=timezone.utc),
            price=Decimal("99"),
            source="test",
        )

        self.assertIsNone(builder.update(first))
        self.assertIsNone(builder.update(second))
        closed = builder.update(third)

        self.assertIsNotNone(closed)
        assert closed is not None
        self.assertEqual(closed.open, Decimal("100"))
        self.assertEqual(closed.high, Decimal("105"))
        self.assertEqual(closed.low, Decimal("100"))
        self.assertEqual(closed.close, Decimal("105"))


if __name__ == "__main__":
    unittest.main()

