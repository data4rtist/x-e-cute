from datetime import datetime, timezone
from decimal import Decimal
import unittest

from flare_uniswap_strategy.data.ftso import FtsoV2DataSource


class _FakeCall:
    def __init__(self, responses):
        self.responses = responses

    def call(self, block_identifier="latest"):
        return self.responses[block_identifier]


class _FakeFunctions:
    def __init__(self, responses):
        self.responses = responses

    def getFeedsById(self, _feed_ids):
        return _FakeCall(self.responses)


class _FakeContract:
    def __init__(self, responses):
        self.functions = _FakeFunctions(responses)


class _FakeEth:
    def __init__(self, blocks):
        self.blocks = blocks

    def get_block(self, block_identifier):
        if block_identifier == "latest":
            return self.blocks[max(self.blocks)]
        return self.blocks[block_identifier]


class _FakeWeb3:
    def __init__(self, blocks):
        self.eth = _FakeEth(blocks)


class FtsoTests(unittest.TestCase):
    def test_maps_contract_response_to_price_point(self) -> None:
        source = object.__new__(FtsoV2DataSource)
        source.contract = _FakeContract({"latest": ([1234567], [5], 1700000000)})
        source.eth_usd_feed_id = "0xfeed"
        source.use_observation_time = False
        point = source.get_latest_eth_usd()
        self.assertEqual(point.price, Decimal("12.34567"))
        self.assertEqual(point.ts, datetime.fromtimestamp(1700000000, tz=timezone.utc))

    def test_can_use_observation_time_for_bar_sampling(self) -> None:
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        source = object.__new__(FtsoV2DataSource)
        source.contract = _FakeContract({"latest": ([1234567], [5], 1700000000)})
        source.eth_usd_feed_id = "0xfeed"
        source.use_observation_time = True
        source.clock = lambda: now
        point = source.get_latest_eth_usd()
        self.assertEqual(point.ts, now)

    def test_can_read_recent_history_from_prior_blocks(self) -> None:
        source = object.__new__(FtsoV2DataSource)
        source.contract = _FakeContract(
            {
                "latest": ([102500], [2], 25),
                0: ([100000], [2], 10),
                1: ([101000], [2], 15),
                2: ([102500], [2], 25),
            }
        )
        source.eth_usd_feed_id = "0xfeed"
        source.w3 = _FakeWeb3(
            {
                0: {"number": 0, "timestamp": 10},
                1: {"number": 1, "timestamp": 15},
                2: {"number": 2, "timestamp": 25},
            }
        )
        history = source.get_recent_eth_usd_history(12)
        self.assertEqual(len(history), 3)
        self.assertEqual(history[0].price, Decimal("1000"))
        self.assertEqual(history[1].price, Decimal("1010"))
        self.assertEqual(history[2].price, Decimal("1025"))
        self.assertEqual(history[0].ts, datetime.fromtimestamp(10, tz=timezone.utc))
        self.assertEqual(history[-1].source, "ftso_v2_history")


if __name__ == "__main__":
    unittest.main()
