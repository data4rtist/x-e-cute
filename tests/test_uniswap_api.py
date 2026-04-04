import unittest
from web3 import Web3

from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.execution.uniswap_api import (
    UniswapApiClient,
    UniswapV4Client,
    V4PoolKey,
    build_uniswap_client,
)
from flare_uniswap_strategy.models import QuotePayload, SwapIntent


class UniswapClientSelectionTests(unittest.TestCase):
    def test_auto_backend_prefers_trading_api_when_key_exists(self) -> None:
        config = load_config(
            env={
                "UNISWAP_API_KEY": "key",
            },
            env_file="missing.env",
        )
        client = build_uniswap_client(config)
        self.assertIsInstance(client, UniswapApiClient)

    def test_auto_backend_falls_back_to_onchain_without_key(self) -> None:
        config = load_config(env={}, env_file="missing.env")
        client = build_uniswap_client(config)
        self.assertIsInstance(client, UniswapV4Client)


class UniswapV4ClientTests(unittest.TestCase):
    def make_client(self) -> UniswapV4Client:
        config = load_config(env={}, env_file="missing.env")
        client = build_uniswap_client(config)
        self.assertIsInstance(client, UniswapV4Client)
        return client

    def make_intent(self, token_in: str, token_out: str, amount: int) -> SwapIntent:
        return SwapIntent(
            token_in=token_in,
            token_out=token_out,
            amount_in_units=amount,
            slippage_bps=100,
            chain_id=11155111,
            swapper="0x0000000000000000000000000000000000000abc",
        )

    def test_native_input_never_requires_approval(self) -> None:
        client = self.make_client()
        approval = client.check_approval(
            self.make_intent(client.native_token_address, client.usdc_token_address, 10**15)
        )
        self.assertFalse(approval.approval_required)
        self.assertIsNone(approval.tx_request)

    def test_erc20_input_builds_approval_when_allowance_is_short(self) -> None:
        client = self.make_client()
        client._allowance = lambda *_args: 0
        client._encode_approve_data = lambda *_args: "0xdeadbeef"

        approval = client.check_approval(
            self.make_intent(client.usdc_token_address, client.native_token_address, 1_000_000)
        )
        self.assertTrue(approval.approval_required)
        self.assertEqual(
            approval.tx_request.to,
            Web3.to_checksum_address(client.usdc_token_address),
        )
        self.assertEqual(approval.tx_request.data, "0xdeadbeef")

    def test_quote_uses_fallback_pool_when_default_fails(self) -> None:
        client = self.make_client()
        fallback_pool = V4PoolKey(
            currency0=client.native_token_address,
            currency1=client.usdc_token_address,
            fee=500,
            tick_spacing=10,
            hooks="0x0000000000000000000000000000000000000000",
        )
        client.discovered_pool_keys = [fallback_pool]
        attempts: list[V4PoolKey] = []

        def fake_quote(intent: SwapIntent, pool_key: V4PoolKey) -> tuple[int, int]:
            attempts.append(pool_key)
            if pool_key == client.default_pool_key:
                raise RuntimeError("no liquidity")
            return 123_456, 210_000

        client._quote_pool = fake_quote
        quote = client.quote(
            self.make_intent(client.native_token_address, client.usdc_token_address, 10**15)
        )
        self.assertEqual(attempts, [client.default_pool_key, fallback_pool])
        self.assertEqual(quote.amount_out_units, 123_456)
        self.assertEqual(quote.min_amount_out_units, 122_221)
        self.assertEqual(client.active_pool_key, fallback_pool)

    def test_swap_builds_pool_swap_test_tx_request(self) -> None:
        client = self.make_client()
        client._encode_swap_data = lambda *_args: "0xswap"
        pool_key = V4PoolKey(
            currency0=client.native_token_address,
            currency1=client.usdc_token_address,
            fee=3000,
            tick_spacing=60,
            hooks="0x43af75a107BfAF92a3dFAbCD093Eb7f5651a4880",
        )
        quote = QuotePayload(
            request_id="v4-1",
            raw_quote={},
            raw_response={"poolKey": pool_key.to_dict()},
            amount_in_units=10**15,
            amount_out_units=999_000,
            min_amount_out_units=990_000,
            route_type="V4_SINGLE_POOL",
        )
        swap = client.swap(
            self.make_intent(client.native_token_address, client.usdc_token_address, 10**15),
            quote,
        )
        self.assertEqual(swap.tx_request.to, client.pool_swap_test_address)
        self.assertEqual(swap.tx_request.value, 10**15)
        self.assertEqual(swap.tx_request.data, "0xswap")
        self.assertTrue(swap.raw_response["zeroForOne"])


if __name__ == "__main__":
    unittest.main()
