import unittest

from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.execution.uniswap_api import (
    FORCED_UNISWAP_PROTOCOLS,
    UniswapApiClient,
    UniswapApiError,
    build_uniswap_client,
)
from flare_uniswap_strategy.models import QuotePayload, SwapIntent


class _FakeUniswapApiClient(UniswapApiClient):
    def __init__(self) -> None:
        super().__init__("https://example.invalid", "key", timeout_s=1)
        self.responses: dict[str, dict] = {}

    def _post(self, path: str, payload: dict) -> dict:
        self.last_call = {"path": path, "payload": payload}
        return self.responses[path]


class UniswapClientSelectionTests(unittest.TestCase):
    def test_build_client_requires_api_key(self) -> None:
        config = load_config(env={}, env_file="missing.env")
        with self.assertRaisesRegex(UniswapApiError, "UNISWAP_API_KEY"):
            build_uniswap_client(config)

    def test_build_client_returns_api_client(self) -> None:
        config = load_config(env={"UNISWAP_API_KEY": "key"}, env_file="missing.env")
        client = build_uniswap_client(config)
        self.assertIsInstance(client, UniswapApiClient)


class UniswapApiClientTests(unittest.TestCase):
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
        client = _FakeUniswapApiClient()
        approval = client.check_approval(
            self.make_intent(
                "0x0000000000000000000000000000000000000000",
                "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238",
                10**15,
            )
        )
        self.assertFalse(approval.approval_required)
        self.assertIsNone(approval.tx_request)

    def test_check_approval_maps_transaction_request(self) -> None:
        client = _FakeUniswapApiClient()
        client.responses["/check_approval"] = {
            "approvalTransaction": {
                "to": "0x0000000000000000000000000000000000000001",
                "data": "0x01",
                "value": "0x0",
                "gasLimit": "0x5208",
            }
        }
        approval = client.check_approval(
            self.make_intent(
                "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238",
                "0x0000000000000000000000000000000000000000",
                1_000_000,
            )
        )
        self.assertTrue(approval.approval_required)
        self.assertEqual(approval.tx_request.to, "0x0000000000000000000000000000000000000001")
        self.assertEqual(approval.tx_request.gas, 21000)

    def test_check_approval_maps_approval_field(self) -> None:
        client = _FakeUniswapApiClient()
        client.responses["/check_approval"] = {
            "approval": {
                "to": "0x0000000000000000000000000000000000000003",
                "data": "0x03",
                "value": "0x0",
                "gasLimit": "0x5208",
            }
        }
        approval = client.check_approval(
            self.make_intent(
                "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238",
                "0x0000000000000000000000000000000000000000",
                1_000_000,
            )
        )
        self.assertTrue(approval.approval_required)
        self.assertEqual(approval.tx_request.to, "0x0000000000000000000000000000000000000003")

    def test_quote_maps_response(self) -> None:
        client = _FakeUniswapApiClient()
        client.responses["/quote"] = {
            "requestId": "req-1",
            "routing": "CLASSIC",
            "quote": {
                "output": {"amount": "456"},
                "aggregatedOutputs": [{"minAmount": "450"}],
                "txFailureReasons": ["SIMULATION_ERROR"],
            },
        }
        quote = client.quote(
            self.make_intent(
                "0x0000000000000000000000000000000000000000",
                "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238",
                10**15,
            )
        )
        self.assertEqual(quote.request_id, "req-1")
        self.assertEqual(quote.amount_out_units, 456)
        self.assertEqual(quote.min_amount_out_units, 450)
        self.assertEqual(quote.tx_failure_reasons, ["SIMULATION_ERROR"])
        self.assertEqual(client.last_call["path"], "/quote")
        self.assertEqual(client.last_call["payload"]["protocols"], FORCED_UNISWAP_PROTOCOLS)
        self.assertEqual(client.last_call["payload"]["routingPreference"], "BEST_PRICE")

    def test_headers_disable_permit2(self) -> None:
        client = _FakeUniswapApiClient()
        headers = client._headers()
        self.assertEqual(headers["x-permit2-disabled"], "true")
        self.assertEqual(headers["x-universal-router-version"], "2.0")

    def test_swap_maps_response(self) -> None:
        client = _FakeUniswapApiClient()
        client.responses["/swap"] = {
            "swap": {
                "to": "0x0000000000000000000000000000000000000002",
                "data": "0x02",
                "value": "0x0",
                "gasLimit": "0x5208",
                "maxFeePerGas": "0x3b9aca00",
                "maxPriorityFeePerGas": "0x77359400",
            }
        }

        payload = client.swap(
            self.make_intent(
                "0x0000000000000000000000000000000000000000",
                "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238",
                10**15,
            ),
            QuotePayload(
                request_id="req-1",
                raw_quote={"route": True},
                raw_response={},
                amount_in_units=10**15,
                amount_out_units=456,
                min_amount_out_units=450,
                route_type="CLASSIC",
            ),
        )
        self.assertEqual(payload.tx_request.to, "0x0000000000000000000000000000000000000002")
        self.assertEqual(payload.tx_request.gas, 21000)
        self.assertEqual(payload.tx_request.max_fee_per_gas, 1000000000)


if __name__ == "__main__":
    unittest.main()
