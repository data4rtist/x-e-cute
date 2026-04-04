from __future__ import annotations

import logging
import time

from flare_uniswap_strategy.models import RuntimeState
from flare_uniswap_strategy.reporting.journal import JsonlJournal


def run_smoke_loop(
    state: RuntimeState,
    journal: JsonlJournal,
    interval_s: float,
    heartbeat_count: int = 0,
    logger: logging.Logger | None = None,
) -> RuntimeState:
    log = logger or logging.getLogger(__name__)
    state.status = "running"
    journal.append({"event": "worker_start", "state": state.to_dict()})

    emitted = 0
    try:
        while heartbeat_count <= 0 or emitted < heartbeat_count:
            emitted += 1
            payload = {
                "event": "heartbeat",
                "count": emitted,
                "state": state.to_dict(),
            }
            journal.append(payload)
            log.info("heartbeat %s", emitted)
            time.sleep(interval_s)
    finally:
        state.status = "terminated"
        journal.append({"event": "worker_terminated", "state": state.to_dict()})
    return state

