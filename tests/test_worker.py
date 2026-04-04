import tempfile
import unittest
from pathlib import Path

from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.models import ExecutionResult, RuntimeState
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


if __name__ == "__main__":
    unittest.main()

