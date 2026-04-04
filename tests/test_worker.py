from datetime import datetime, timezone
from decimal import Decimal
import json
import tempfile
import unittest
from pathlib import Path

from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.data.bars import FixedIntervalBarBuilder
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


class FakeDemoExecutionService:
    def __init__(self) -> None:
        self.calls = []

    def execute_demo_swap(self, side, state, reference_price):
        self.calls.append({"side": side, "reference_price": str(reference_price)})
        if side == "BUY_ETH":
            state.metadata["demo_inventory_eth_units"] = 321
            state.metadata["demo_next_side"] = "SELL_ETH"
        else:
            state.metadata["demo_inventory_eth_units"] = 0
            state.metadata["demo_next_side"] = "BUY_ETH"
        state.metadata["portfolio_value_usdc"] = Decimal("11.25")
        state.metadata["eth_value_usdc"] = Decimal("1.25")
        state.metadata["usdc_value_usdc"] = Decimal("10.00")
        state.metadata["tradeable_eth_units"] = 321
        state.metadata["usdc_units"] = 10_000_000
        state.position = "PARTIAL_ETH"
        return ExecutionResult(
            tx_hash=f"0x{side.lower()}",
            receipt_status="confirmed",
            amount_in_units=1_000_000,
            amount_out_units=321 if side == "BUY_ETH" else 1_001_000,
        )


class RaisingStrategyExecutionService:
    def __init__(self) -> None:
        self.calls = 0

    def execute_signal(self, signal, state):
        del signal, state
        self.calls += 1
        raise RuntimeError("boom")


class FakeDataSource:
    def get_latest_eth_usd(self):
        return PricePoint(
            ts=datetime(2026, 1, 1, tzinfo=timezone.utc),
            price=Decimal("2050"),
            source="fake",
        )


class FakeHistoricalDataSource:
    def __init__(self) -> None:
        self.history_seconds_requested = None
        self.latest_calls = 0

    def get_recent_eth_usd_history(self, history_seconds: int):
        self.history_seconds_requested = history_seconds
        return [
            PricePoint(ts=datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc), price=Decimal("2000"), source="history"),
            PricePoint(ts=datetime(2026, 1, 1, 0, 0, 5, tzinfo=timezone.utc), price=Decimal("2010"), source="history"),
            PricePoint(ts=datetime(2026, 1, 1, 0, 0, 10, tzinfo=timezone.utc), price=Decimal("2020"), source="history"),
        ]

    def get_latest_eth_usd(self):
        self.latest_calls += 1
        return PricePoint(
            ts=datetime(2026, 1, 1, 0, 0, 15, tzinfo=timezone.utc),
            price=Decimal("2030"),
            source="live",
        )


class SequentialDataSource:
    def __init__(self, points):
        self.points = list(points)
        self.index = 0

    def get_latest_eth_usd(self):
        point = self.points[min(self.index, len(self.points) - 1)]
        self.index += 1
        return point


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


class WarmupAwareStrategy:
    def __init__(self) -> None:
        self.prior_bars_seen = None

    def on_bar(self, bar, prior_bars, state):
        del bar, state
        self.prior_bars_seen = len(prior_bars)
        if len(prior_bars) < 2:
            return Signal(action="HOLD", reason="warmup")
        return Signal(
            action="REBALANCE",
            reason="history_ready",
            target_allocation=Decimal("0.5"),
            reference_price=Decimal("2030"),
            channel_low=Decimal("2000"),
            channel_mid=Decimal("2010"),
            channel_high=Decimal("2020"),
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

    def test_strategy_loop_prefills_history_before_first_live_bar(self) -> None:
        config = load_config(
            env={"BAR_INTERVAL_S": "5", "BREAKOUT_LOOKBACK_BARS": "2"},
            env_file="missing.env",
        )
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        journal_path = Path(tmpdir.name) / "runtime.jsonl"
        journal = JsonlJournal(journal_path)
        state = RuntimeState(phase="strategy_live", status="idle")
        worker = Worker(config, state, journal, logger=FakeLogger())
        data_source = FakeHistoricalDataSource()
        strategy = WarmupAwareStrategy()

        final_state = worker.run_strategy_loop(
            data_source,
            FixedIntervalBarBuilder(config.bar_interval_s),
            strategy,
            FakeStrategyExecutionService(),
            max_closed_bars=1,
        )

        self.assertEqual(final_state.status, "terminated")
        self.assertTrue(final_state.warmup_complete)
        self.assertEqual(strategy.prior_bars_seen, 2)
        self.assertEqual(data_source.history_seconds_requested, 20)
        events = [json.loads(line)["event"] for line in journal_path.read_text().splitlines()]
        self.assertIn("history_warmup_loaded", events)

    def test_strategy_loop_catches_execution_exceptions(self) -> None:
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
            RaisingStrategyExecutionService(),
            max_closed_bars=1,
        )
        self.assertEqual(final_state.status, "terminated")
        events = journal.read_all()
        event_names = [event["event"] for event in events]
        self.assertIn("strategy_execution_exception", event_names)
        strategy_execution = next(event for event in events if event["event"] == "strategy_execution")
        self.assertEqual(strategy_execution["result"]["receipt_status"], "failed")

    def test_demo_loop_trades_on_configured_interval(self) -> None:
        config = load_config(
            env={
                "BAR_INTERVAL_S": "5",
                "DEMO_TRADE_INTERVAL_BARS": "6",
                "DEMO_TRADE_SIZE_USDC": "1.0",
            },
            env_file="missing.env",
        )
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        journal = JsonlJournal(Path(tmpdir.name) / "runtime.jsonl")
        logger = FakeLogger()
        state = RuntimeState(phase="strategy_demo", status="idle")
        worker = Worker(config, state, journal, logger=logger)
        data_source = SequentialDataSource(
            [
                PricePoint(
                    ts=datetime(2026, 1, 1, 0, 0, index * 5, tzinfo=timezone.utc),
                    price=Decimal("2050") + Decimal(index),
                    source="live_ftso",
                )
                for index in range(7)
            ]
        )
        result_state = worker.run_demo_loop(
            data_source,
            FixedIntervalBarBuilder(config.bar_interval_s),
            FakeDemoExecutionService(),
            max_closed_bars=6,
        )
        self.assertEqual(result_state.status, "terminated")
        self.assertEqual(result_state.last_signal, "BUY_ETH")
        self.assertEqual(result_state.metadata["demo_next_side"], "SELL_ETH")
        strategy_logs = [record for record in logger.records if record.startswith("strategy_status ")]
        self.assertEqual(len(strategy_logs), 6)
        payload = json.loads(strategy_logs[-1][len("strategy_status ") :])
        self.assertEqual(payload["mode"], "demo")
        self.assertEqual(payload["decision_action"], "BUY_ETH")
        self.assertEqual(payload["decision_reason"], "demo_force_trade")
        self.assertEqual(payload["oracle_source"], "live_ftso")
        self.assertEqual(payload["execution_status"], "confirmed")
        self.assertEqual(payload["demo_trade_interval_bars"], 6)


if __name__ == "__main__":
    unittest.main()
