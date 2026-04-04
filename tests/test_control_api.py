import json
import unittest

from flare_uniswap_strategy.control.api import ControlApiServer
from flare_uniswap_strategy.models import RuntimeState


class ControlApiTests(unittest.TestCase):
    def test_health_status_pause_resume(self) -> None:
        state = RuntimeState(phase="strategy_live", status="running")
        server = object.__new__(ControlApiServer)
        server.state = state

        status, payload = server.handle_get("/health")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])

        status, payload = server.handle_get("/status")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "running")

        status, payload = server.handle_post("/pause")
        self.assertEqual(status, 200)
        self.assertTrue(payload["paused"])
        self.assertTrue(state.paused)

        status, payload = server.handle_post("/resume")
        self.assertEqual(status, 200)
        self.assertFalse(payload["paused"])
        self.assertFalse(state.paused)


if __name__ == "__main__":
    unittest.main()
