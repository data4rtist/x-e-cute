from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable

from web3 import Web3

from flare_uniswap_strategy.models import PricePoint


FTSO_V2_ABI = [
    {
        "inputs": [{"internalType": "bytes21[]", "name": "_feedIds", "type": "bytes21[]"}],
        "name": "getFeedsById",
        "outputs": [
            {"internalType": "uint256[]", "name": "_feedValues", "type": "uint256[]"},
            {"internalType": "int8[]", "name": "_decimals", "type": "int8[]"},
            {"internalType": "uint64", "name": "_timestamp", "type": "uint64"},
        ],
        "stateMutability": "view",
        "type": "function",
    }
]


class FtsoV2DataSource:
    def __init__(
        self,
        rpc_url: str,
        contract_address: str,
        eth_usd_feed_id: str,
        use_observation_time: bool = False,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.w3 = Web3(Web3.HTTPProvider(rpc_url))
        self.contract = self.w3.eth.contract(
            address=Web3.to_checksum_address(contract_address),
            abi=FTSO_V2_ABI,
        )
        self.eth_usd_feed_id = eth_usd_feed_id
        self.use_observation_time = use_observation_time
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def get_latest_eth_usd(self) -> PricePoint:
        values, decimals, timestamp = self._read_feed()
        price = self._price_from_response(values, decimals)
        if self.use_observation_time:
            ts = self.clock()
        else:
            ts = datetime.fromtimestamp(int(timestamp), tz=timezone.utc)
        return PricePoint(ts=ts, price=price, source="ftso_v2")

    def get_recent_eth_usd_history(self, history_seconds: int) -> list[PricePoint]:
        latest_block = self.w3.eth.get_block("latest")
        latest_timestamp = int(latest_block["timestamp"])
        start_timestamp = latest_timestamp - max(history_seconds, 0)
        blocks = self._blocks_covering_window(int(latest_block["number"]), start_timestamp)

        points: list[PricePoint] = []
        for block in blocks:
            values, decimals, _ = self._read_feed(block_identifier=int(block["number"]))
            price = self._price_from_response(values, decimals)
            points.append(
                PricePoint(
                    ts=datetime.fromtimestamp(int(block["timestamp"]), tz=timezone.utc),
                    price=price,
                    source="ftso_v2_history",
                )
            )
        return points

    def _read_feed(self, block_identifier: int | str = "latest") -> tuple[list[Any], list[Any], int]:
        values, decimals, timestamp = self.contract.functions.getFeedsById(
            [self.eth_usd_feed_id]
        ).call(block_identifier=block_identifier)
        return values, decimals, int(timestamp)

    def _price_from_response(self, values: list[Any], decimals: list[Any]) -> Decimal:
        if not values:
            raise RuntimeError("FTSO returned no values for ETH/USD")
        scale = Decimal(10) ** int(decimals[0])
        return Decimal(values[0]) / scale

    def _blocks_covering_window(self, latest_block_number: int, start_timestamp: int) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        block_number = latest_block_number
        while block_number >= 0:
            block = self.w3.eth.get_block(block_number)
            blocks.append(block)
            if int(block["timestamp"]) <= start_timestamp:
                break
            block_number -= 1
        blocks.reverse()
        return blocks
