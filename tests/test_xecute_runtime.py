import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.reporting.journal import JsonlJournal


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "external" / "fce-sign" / "python"))

from app.xecute_runtime import _execute_runtime_mode, _initial_state_for_mode, resolve_runtime_mode  # noqa: E402


class _FakeSwapService:
    def __init__(self, result) -> None:
        self.result = result
        self.calls = 0

    def execute_phase0_swap(self):
        self.calls += 1
        return self.result


class _FakeWorker:
    def __init__(self, config, state, journal) -> None:
        self.config = config
        self.state = state
        self.journal = journal
        self.run_execution_proof_calls = 0

    def run_execution_proof(self, service):
        self.run_execution_proof_calls += 1
        self.state.metadata["worker_service_seen"] = service.__class__.__name__
        return self.state


class XecuteRuntimeTests(unittest.TestCase):
    def test_resolve_runtime_mode_accepts_project_aliases(self) -> None:
        self.assertEqual(resolve_runtime_mode("phase0a"), "smoke")
        self.assertEqual(resolve_runtime_mode("swap_once"), "swap-once")
        self.assertEqual(resolve_runtime_mode("integrated_execution"), "integrated")

    def test_resolve_runtime_mode_rejects_unknown_mode(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported XECUTE_RUNTIME_MODE"):
            resolve_runtime_mode("banana")

    def test_initial_state_for_mode_uses_expected_phase(self) -> None:
        self.assertEqual(_initial_state_for_mode("smoke", "FLAT_USDC").phase, "tee_smoke")
        self.assertEqual(_initial_state_for_mode("swap-once", "FLAT_USDC").phase, "swap_once")
        self.assertEqual(_initial_state_for_mode("integrated", "FLAT_USDC").phase, "integrated_execution")
        self.assertEqual(_initial_state_for_mode("demo", "PARTIAL_ETH").phase, "strategy_demo")

    def test_execute_runtime_mode_runs_smoke_loop(self) -> None:
        config = load_config(env={"SMOKE_INTERVAL_S": "0", "SMOKE_HEARTBEAT_COUNT": "2"}, env_file="missing.env")
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        journal = JsonlJournal(Path(tmpdir.name) / "runtime.jsonl")
        state = _initial_state_for_mode("smoke", "FLAT_USDC")

        with patch("app.xecute_runtime.run_smoke_loop", return_value=state) as run_smoke_loop:
            result = _execute_runtime_mode("smoke", config, state, journal)

        self.assertIs(result, state)
        run_smoke_loop.assert_called_once()
        _, kwargs = run_smoke_loop.call_args
        self.assertEqual(kwargs["interval_s"], 0.0)
        self.assertEqual(kwargs["heartbeat_count"], 2)

    def test_execute_runtime_mode_runs_swap_once_and_records_terminal_event(self) -> None:
        config = load_config(env={"UNISWAP_API_KEY": "key", "SEPOLIA_PRIVATE_KEY": "0xabc"}, env_file="missing.env")
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        journal = JsonlJournal(Path(tmpdir.name) / "runtime.jsonl")
        state = _initial_state_for_mode("swap-once", "FLAT_USDC")
        result_payload = type(
            "ExecutionResultLike",
            (),
            {
                "tx_hash": "0x123",
                "receipt_status": "confirmed",
                "error": None,
                "to_dict": lambda self: {  # noqa: ARG005
                    "tx_hash": "0x123",
                    "receipt_status": "confirmed",
                    "error": None,
                },
            },
        )()
        service = _FakeSwapService(result_payload)

        with patch("app.xecute_runtime.build_execution_service", return_value=service):
            result = _execute_runtime_mode("swap-once", config, state, journal)

        self.assertIs(result, state)
        self.assertEqual(service.calls, 1)
        self.assertEqual(state.last_tx_hash, "0x123")
        self.assertEqual(state.status, "terminated")
        events = journal.read_all()
        self.assertEqual(events[-1]["event"], "fcc_runtime_terminal_result")
        self.assertEqual(events[-1]["mode"], "swap-once")

    def test_execute_runtime_mode_runs_integrated_worker(self) -> None:
        config = load_config(env={"UNISWAP_API_KEY": "key", "SEPOLIA_PRIVATE_KEY": "0xabc"}, env_file="missing.env")
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        journal = JsonlJournal(Path(tmpdir.name) / "runtime.jsonl")
        state = _initial_state_for_mode("integrated", "FLAT_USDC")
        service = object()

        with patch("app.xecute_runtime.build_execution_service", return_value=service), patch(
            "app.xecute_runtime.Worker", _FakeWorker
        ):
            result = _execute_runtime_mode("integrated", config, state, journal)

        self.assertIs(result, state)
        self.assertEqual(state.metadata["worker_service_seen"], "object")


if __name__ == "__main__":
    unittest.main()
