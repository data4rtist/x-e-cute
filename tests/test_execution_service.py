from decimal import Decimal
import tempfile
import unittest
from pathlib import Path

from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.execution.service import ExecutionService
from flare_uniswap_strategy.execution.uniswap_api import UniswapApiError
from flare_uniswap_strategy.models import (
    ApprovalPayload,
    QuotePayload,
    ReceiptResult,
    RuntimeState,
    Signal,
    SwapPayload,
    TxRequest,
)
from flare_uniswap_strategy.reporting.journal import JsonlJournal


class FakeApiClient:
    def __init__(self) -> None:
        self.approval_required = False
        self.quote_failure = None
        self.swap_failure = None

    def check_approval(self, _intent):
        if not self.approval_required:
            return ApprovalPayload(False, None, {})
        return ApprovalPayload(
            True,
            TxRequest(to="0x0000000000000000000000000000000000000001", data="0x01", value=0),
            {"approval": True},
        )

    def quote(self, intent):
        if self.quote_failure is not None:
            raise self.quote_failure
        return QuotePayload(
            request_id="req-1",
            raw_quote={"input": {"amount": str(intent.amount_in_units)}, "output": {"amount": "123"}},
            raw_response={"requestId": "req-1"},
            amount_in_units=intent.amount_in_units,
            amount_out_units=123,
            min_amount_out_units=120,
            route_type="CLASSIC",
        )

    def swap(self, _intent, _quote):
        if self.swap_failure is not None:
            raise self.swap_failure
        return SwapPayload(
            tx_request=TxRequest(
                to="0x0000000000000000000000000000000000000002",
                data="0x02",
                value=0,
                gas=21000,
                max_fee_per_gas=1,
                max_priority_fee_per_gas=1,
            ),
            raw_response={"swap": True},
        )


class FakeWallet:
    def __init__(self) -> None:
        self.address = "0x0000000000000000000000000000000000000abc"
        self.balance_wei = 10**18
        self.usdc_balance = 2_000_000
        self.receipt_success = True
        self.tx_counter = 0

    def send_transaction(self, _tx):
        self.tx_counter += 1
        return f"0xtx{self.tx_counter}"

    def wait_for_receipt(self, tx_hash, _timeout_s):
        if tx_hash == "timeout":
            raise TimeoutError("boom")
        return ReceiptResult(tx_hash=tx_hash, success=self.receipt_success)

    def native_balance_wei(self):
        return self.balance_wei

    def erc20_balance(self, _token):
        return self.usdc_balance


class ExecutionServiceTests(unittest.TestCase):
    def make_service(self):
        config = load_config(
            env={
                "SEPOLIA_PRIVATE_KEY": "0xabc",
                "UNISWAP_API_KEY": "key",
                "PHASE0_TRADE_AMOUNT_ETH": "0.001",
                "GAS_RESERVE_ETH": "0.001",
                "MIN_REBALANCE_TRADE_USDC": "0.50",
                "ALLOCATION_TOLERANCE_BPS": "100",
                "DEMO_TRADE_SIZE_USDC": "1.0",
            },
            env_file="missing.env",
        )
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        journal = JsonlJournal(Path(tempdir.name) / "runtime.jsonl")
        return ExecutionService(config, FakeApiClient(), FakeWallet(), journal), journal

    def test_phase0_intent_respects_gas_reserve(self) -> None:
        service, _ = self.make_service()
        service.wallet.balance_wei = 2 * 10**15
        intent = service.build_phase0_intent()
        self.assertEqual(intent.amount_in_units, 10**15)

    def test_phase0_intent_fails_when_only_reserve_remains(self) -> None:
        service, _ = self.make_service()
        service.wallet.balance_wei = 10**15
        with self.assertRaisesRegex(RuntimeError, "gas reserve"):
            service.build_phase0_intent()

    def test_phase0_execution_success(self) -> None:
        service, journal = self.make_service()
        result = service.execute_phase0_swap()
        self.assertEqual(result.receipt_status, "confirmed")
        self.assertIsNotNone(result.tx_hash)
        self.assertGreaterEqual(len(journal.read_all()), 4)

    def test_demo_buy_intent_uses_configured_small_usdc_size(self) -> None:
        service, _ = self.make_service()
        service.wallet.usdc_balance = 5_000_000
        intent = service.build_demo_buy_intent()
        self.assertEqual(intent.token_in, service.config.usdc_token_address)
        self.assertEqual(intent.amount_in_units, 1_000_000)

    def test_demo_sell_intent_uses_demo_inventory_capped_by_tradeable_eth(self) -> None:
        service, _ = self.make_service()
        service.wallet.balance_wei = 2 * 10**15
        state = RuntimeState(phase="strategy_demo", status="running")
        state.metadata["demo_inventory_eth_units"] = 2 * 10**15
        intent = service.build_demo_sell_intent(state)
        self.assertEqual(intent.token_in, service.config.native_token_address)
        self.assertEqual(intent.amount_in_units, 10**15)

    def test_execute_demo_buy_updates_inventory_and_next_side(self) -> None:
        service, _ = self.make_service()
        state = RuntimeState(phase="strategy_demo", status="running")
        result = service.execute_demo_swap("BUY_ETH", state, reference_price=Decimal("2000"))
        self.assertEqual(result.receipt_status, "confirmed")
        self.assertEqual(state.metadata["demo_inventory_eth_units"], 123)
        self.assertEqual(state.metadata["demo_next_side"], "SELL_ETH")

    def test_execute_demo_sell_rotates_back_to_buy(self) -> None:
        service, _ = self.make_service()
        service.wallet.balance_wei = 2 * 10**15
        state = RuntimeState(phase="strategy_demo", status="running")
        state.metadata["demo_inventory_eth_units"] = 10**15
        result = service.execute_demo_swap("SELL_ETH", state, reference_price=Decimal("2000"))
        self.assertEqual(result.receipt_status, "confirmed")
        self.assertEqual(state.metadata["demo_inventory_eth_units"], 0)
        self.assertEqual(state.metadata["demo_next_side"], "BUY_ETH")

    def test_rebalance_signal_buys_eth_with_usdc(self) -> None:
        service, journal = self.make_service()
        service.wallet.balance_wei = 10**15
        service.wallet.usdc_balance = 2_000_000
        state = RuntimeState(phase="strategy_live", status="running")
        result = service.execute_signal(
            Signal("REBALANCE", "target", target_allocation=Decimal("1"), reference_price=Decimal("2000")),
            state,
        )
        self.assertEqual(result.receipt_status, "confirmed")
        events = journal.read_all()
        intent_event = next(event for event in events if event["event"] == "swap_intent")
        self.assertEqual(intent_event["intent"]["token_in"], service.config.usdc_token_address)
        self.assertEqual(intent_event["intent"]["amount_in_units"], 2_000_000)

    def test_rebalance_signal_runs_approval_when_needed(self) -> None:
        service, _ = self.make_service()
        service.wallet.balance_wei = 10**15
        service.wallet.usdc_balance = 2_000_000
        service.api_client.approval_required = True
        state = RuntimeState(phase="strategy_live", status="running")
        result = service.execute_signal(
            Signal("REBALANCE", "target", target_allocation=Decimal("1"), reference_price=Decimal("2000")),
            state,
        )
        self.assertEqual(result.receipt_status, "confirmed")
        self.assertEqual(result.approval_tx_hash, "0xtx1")
        self.assertEqual(result.tx_hash, "0xtx2")

    def test_rebalance_signal_sells_only_tradeable_eth(self) -> None:
        service, journal = self.make_service()
        service.wallet.balance_wei = 2 * 10**15
        service.wallet.usdc_balance = 0
        state = RuntimeState(phase="strategy_live", status="running", position="LONG_ETH")
        result = service.execute_signal(
            Signal("REBALANCE", "target", target_allocation=Decimal("0"), reference_price=Decimal("2000")),
            state,
        )
        self.assertEqual(result.receipt_status, "confirmed")
        events = journal.read_all()
        intent_event = next(event for event in events if event["event"] == "swap_intent")
        self.assertEqual(intent_event["intent"]["token_in"], service.config.native_token_address)
        self.assertEqual(intent_event["intent"]["amount_in_units"], 10**15)

    def test_rebalance_signal_skips_when_within_tolerance(self) -> None:
        service, journal = self.make_service()
        service.wallet.balance_wei = 15 * 10**14
        service.wallet.usdc_balance = 1_000_000
        state = RuntimeState(phase="strategy_live", status="running")
        result = service.execute_signal(
            Signal(
                "REBALANCE",
                "target",
                target_allocation=Decimal("0.505"),
                reference_price=Decimal("2000"),
            ),
            state,
        )
        self.assertEqual(result.receipt_status, "skipped")
        plan_event = next(event for event in journal.read_all() if event["event"] == "rebalance_plan")
        self.assertEqual(plan_event["plan"]["skip_reason"], "within_tolerance")

    def test_rebalance_signal_fails_gracefully_when_quote_is_unusable(self) -> None:
        service, journal = self.make_service()
        service.wallet.balance_wei = 10**15
        service.wallet.usdc_balance = 2_000_000
        service.api_client.quote_failure = UniswapApiError("quote: SIMULATION_ERROR")
        state = RuntimeState(phase="strategy_live", status="running")
        result = service.execute_signal(
            Signal("REBALANCE", "target", target_allocation=Decimal("1"), reference_price=Decimal("2000")),
            state,
        )
        self.assertEqual(result.receipt_status, "failed")
        self.assertIn("quote", result.error)
        error_event = next(event for event in journal.read_all() if event["event"] == "execution_error")
        self.assertEqual(error_event["stage"], "quote")

    def test_rebalance_signal_fails_gracefully_when_swap_build_fails(self) -> None:
        service, journal = self.make_service()
        service.wallet.balance_wei = 10**15
        service.wallet.usdc_balance = 2_000_000
        service.api_client.swap_failure = UniswapApiError("swap: FAILED_TO_ESTIMATE_GAS")
        state = RuntimeState(phase="strategy_live", status="running")
        result = service.execute_signal(
            Signal("REBALANCE", "target", target_allocation=Decimal("1"), reference_price=Decimal("2000")),
            state,
        )
        self.assertEqual(result.receipt_status, "failed")
        self.assertIn("swap", result.error)
        error_event = next(event for event in journal.read_all() if event["event"] == "execution_error")
        self.assertEqual(error_event["stage"], "swap")


if __name__ == "__main__":
    unittest.main()
