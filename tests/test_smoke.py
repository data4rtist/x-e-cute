import tempfile
import unittest
from pathlib import Path

from flare_uniswap_strategy.models import RuntimeState
from flare_uniswap_strategy.reporting.journal import JsonlJournal
from flare_uniswap_strategy.runtime.smoke import run_smoke_loop


class SmokeTests(unittest.TestCase):
    def test_smoke_loop_writes_heartbeats_and_terminates(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        journal = JsonlJournal(Path(tmpdir.name) / "runtime.jsonl")
        state = RuntimeState(phase="tee_smoke", status="idle")

        result = run_smoke_loop(state, journal, interval_s=0, heartbeat_count=2)
        self.assertEqual(result.status, "terminated")

        events = journal.read_all()
        self.assertEqual(events[0]["event"], "worker_start")
        self.assertEqual(events[1]["event"], "heartbeat")
        self.assertEqual(events[2]["event"], "heartbeat")
        self.assertEqual(events[3]["event"], "worker_terminated")


if __name__ == "__main__":
    unittest.main()
