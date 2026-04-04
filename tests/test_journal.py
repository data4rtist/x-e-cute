import tempfile
import unittest
from pathlib import Path

from flare_uniswap_strategy.reporting.journal import JsonlJournal


class JournalTests(unittest.TestCase):
    def test_append_and_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "runtime.jsonl"
            journal = JsonlJournal(path)
            journal.append({"event": "heartbeat", "count": 1})
            journal.append({"event": "heartbeat", "count": 2})

            events = journal.read_all()
            self.assertEqual(len(events), 2)
            self.assertEqual(events[0]["event"], "heartbeat")
            self.assertEqual(events[1]["count"], 2)


if __name__ == "__main__":
    unittest.main()

