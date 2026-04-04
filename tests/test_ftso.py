from datetime import datetime, timezone
from decimal import Decimal
import unittest

from flare_uniswap_strategy.data.ftso import FtsoV2DataSource


class _FakeCall:
    def call(self):
        return ([1234567], [5], 1700000000)


class _FakeFunctions:
    def getFeedsById(self, _feed_ids):
        return _FakeCall()


class _FakeContract:
    functions = _FakeFunctions()


class FtsoTests(unittest.TestCase):
    def test_maps_contract_response_to_price_point(self) -> None:
        source = object.__new__(FtsoV2DataSource)
        source.contract = _FakeContract()
        source.eth_usd_feed_id = "0xfeed"
        point = source.get_latest_eth_usd()
        self.assertEqual(point.price, Decimal("12.34567"))
        self.assertEqual(point.ts, datetime.fromtimestamp(1700000000, tz=timezone.utc))


if __name__ == "__main__":
    unittest.main()

