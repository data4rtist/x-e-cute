from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable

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
        values, decimals, timestamp = self.contract.functions.getFeedsById(
            [self.eth_usd_feed_id]
        ).call()
        if not values:
            raise RuntimeError("FTSO returned no values for ETH/USD")

        scale = Decimal(10) ** int(decimals[0])
        price = Decimal(values[0]) / scale
        if self.use_observation_time:
            ts = self.clock()
        else:
            ts = datetime.fromtimestamp(int(timestamp), tz=timezone.utc)
        return PricePoint(ts=ts, price=price, source="ftso_v2")
