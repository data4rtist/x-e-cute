from datetime import datetime, timezone
from decimal import Decimal
import json
import tempfile
import unittest
from pathlib import Path

from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.models import Bar, ExecutionResult, PricePoint, RuntimeState, Signal
from flare_uniswap_strategy.reporting.journal import JsonlJournal
from flare_uniswap_strategy.runtime.worker import Worker


class FakeExecutionService:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def execute_phase0_swap(self):
        response = self.responses[self.calls]
        self.calls += 1
        return response


class FakeStrategyExecutionService:
    def execute_signal(self, signal, state):
        state.metadata["target_allocation"] = signal.target_allocation
        state.metadata["actual_allocation"] = Decimal("0.25")
        state.metadata["portfolio_value_usdc"] = Decimal("12.50")
        state.metadata["eth_value_usdc"] = Decimal("3.125")
        state.metadata["usdc_value_usdc"] = Decimal("9.375")
        state.metadata["tradeable_eth_units"] = 123
        state.metadata["usdc_units"] = 9_375_000
        state.position = "PARTIAL_ETH"
        return ExecutionResult(
            tx_hash=None,
            receipt_status="skipped",
            amount_in_units=0,
            amount_out_units=None,
            error="within_tolerance",
        )


class FakeDataSource:
    def get_latest_eth_usd(self):
        return PricePoint(
            ts=datetime(2026, 1, 1, tzinfo=timezone.utc),
            price=Decimal("2050"),
            source="fake",
        )


class FakeBarBuilder:
    def __init__(self, closed_bar: Bar) -> None:
        self.closed_bar = closed_bar
        self.closed_bars = []
        self.calls = 0

    def update(self, _price):
        if self.calls > 0:
            return None
        self.calls += 1
        self.closed_bars.append(self.closed_bar)
        return self.closed_bar


class FakeStrategy:
    def on_bar(self, bar, prior_bars, state):
        del bar, prior_bars, state
        return Signal(
            action="REBALANCE",
            reason="donchian_target",
            target_allocation=Decimal("0.4"),
            reference_price=Decimal("2050"),
            channel_low=Decimal("2000"),
            channel_mid=Decimal("2025"),
            channel_high=Decimal("2050"),
        )


class FakeLogger:
    def __init__(self) -> None:
        self.records = []

    def info(self, message, *args) -> None:
        self.records.append(message % args if args else message)


class WorkerTests(unittest.TestCase):
    def test_retry_until_success(self) -> None:
        config = load_config(env={"MAX_ATTEMPTS": "3", "RETRY_INTERVAL_S": "0"}, env_file="missing.env")
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        journal = JsonlJournal(Path(tmpdir.name) / "runtime.jsonl")
        state = RuntimeState(phase="integrated_execution", status="idle")
        worker = Worker(config, state, journal)
        service = FakeExecutionService(
            [
                ExecutionResult("0x1", "failed", 1, None, error="boom"),
                ExecutionResult("0x2", "confirmed", 1, 2),
            ]
        )
        result_state = worker.run_execution_proof(service)
        self.assertEqual(result_state.attempts, 2)
        self.assertEqual(result_state.last_tx_hash, "0x2")
        self.assertEqual(service.calls, 2)

    def test_strategy_loop_logs_status_snapshot(self) -> None:
        config = load_config(env={"BAR_INTERVAL_S": "5"}, env_file="missing.env")
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        journal = JsonlJournal(Path(tmpdir.name) / "runtime.jsonl")
        logger = FakeLogger()
        state = RuntimeState(phase="strategy_live", status="idle")
        worker = Worker(config, state, journal, logger=logger)
        closed_bar = Bar(
            open_ts=datetime(2026, 1, 1, tzinfo=timezone.utc),
            close_ts=datetime(2026, 1, 1, 0, 0, 5, tzinfo=timezone.utc),
            open=Decimal("2040"),
            high=Decimal("2050"),
            low=Decimal("2035"),
            close=Decimal("2050"),
        )
        final_state = worker.run_strategy_loop(
            FakeDataSource(),
            FakeBarBuilder(closed_bar),
            FakeStrategy(),
            FakeStrategyExecutionService(),
            max_closed_bars=1,
        )
        self.assertEqual(final_state.status, "terminated")
        strategy_logs = [record for record in logger.records if record.startswith("strategy_status ")]
        self.assertEqual(len(strategy_logs), 1)
        payload = json.loads(strategy_logs[0][len("strategy_status ") :])
        self.assertEqual(payload["closed_bar_count"], 1)
        self.assertEqual(payload["signal_action"], "REBALANCE")
        self.assertEqual(payload["signal_reason"], "donchian_target")
        self.assertEqual(payload["target_allocation"], "0.4")
        self.assertEqual(payload["actual_allocation"], "0.25")
        self.assertEqual(payload["position"], "PARTIAL_ETH")
        self.assertEqual(payload["execution_status"], "skipped")
        self.assertEqual(payload["execution_error"], "within_tolerance")


if __name__ == "__main__":
    unittest.main()
