from decimal import Decimal
import tempfile
import unittest
from pathlib import Path

from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.execution.service import ExecutionService
from flare_uniswap_strategy.models import (
    ApprovalPayload,
    ExecutionResult,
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

    def check_approval(self, _intent):
        if not self.approval_required:
            return ApprovalPayload(False, None, {})
        return ApprovalPayload(
            True,
            TxRequest(to="0x0000000000000000000000000000000000000001", data="0x01", value=0),
            {"approval": True},
        )

    def quote(self, intent):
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
                "STRATEGY_TRADE_AMOUNT_USDC": "1.0",
            },
            env_file="missing.env",
        )
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        journal = JsonlJournal(Path(tempdir.name) / "runtime.jsonl")
        return ExecutionService(config, FakeApiClient(), FakeWallet(), journal), journal

    def test_phase0_intent_uses_wei_amount(self) -> None:
        service, _ = self.make_service()
        intent = service.build_phase0_intent()
        self.assertEqual(intent.amount_in_units, 10**15)

    def test_phase0_execution_success(self) -> None:
        service, journal = self.make_service()
        result = service.execute_phase0_swap()
        self.assertEqual(result.receipt_status, "confirmed")
        self.assertIsNotNone(result.tx_hash)
        self.assertGreaterEqual(len(journal.read_all()), 4)

    def test_buy_signal_uses_usdc_balance(self) -> None:
        service, _ = self.make_service()
        state = RuntimeState(phase="strategy_live", status="running")
        result = service.execute_signal(Signal("BUY_ETH", "entry", Decimal("1")), state)
        self.assertEqual(result.receipt_status, "confirmed")
        self.assertEqual(state.position, "LONG_ETH")
        self.assertEqual(state.metadata["managed_eth_units"], 123)

    def test_buy_signal_runs_approval_when_needed(self) -> None:
        service, _ = self.make_service()
        service.api_client.approval_required = True
        state = RuntimeState(phase="strategy_live", status="running")
        result = service.execute_signal(Signal("BUY_ETH", "entry", Decimal("1")), state)
        self.assertEqual(result.receipt_status, "confirmed")
        self.assertEqual(result.approval_tx_hash, "0xtx1")
        self.assertEqual(result.tx_hash, "0xtx2")

    def test_sell_signal_updates_position(self) -> None:
        service, _ = self.make_service()
        state = RuntimeState(phase="strategy_live", status="running", position="LONG_ETH")
        result = service.execute_signal(Signal("SELL_ETH", "exit"), state)
        self.assertEqual(result.receipt_status, "confirmed")
        self.assertEqual(state.position, "FLAT_USDC")

    def test_sell_signal_uses_managed_eth_position_when_present(self) -> None:
        service, journal = self.make_service()
        state = RuntimeState(
            phase="strategy_live",
            status="running",
            position="LONG_ETH",
            metadata={"managed_eth_units": 42},
        )
        result = service.execute_signal(Signal("SELL_ETH", "exit"), state)
        self.assertEqual(result.receipt_status, "confirmed")
        events = journal.read_all()
        intent_event = next(event for event in events if event["event"] == "swap_intent")
        self.assertEqual(intent_event["intent"]["amount_in_units"], 42)
        self.assertEqual(state.metadata["managed_eth_units"], 0)


if __name__ == "__main__":
    unittest.main()
