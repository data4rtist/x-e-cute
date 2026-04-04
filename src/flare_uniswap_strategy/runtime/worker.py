from __future__ import annotations

import logging
import time
from collections.abc import Sequence

from flare_uniswap_strategy.config import AppConfig
from flare_uniswap_strategy.models import Bar, RuntimeState
from flare_uniswap_strategy.reporting.journal import JsonlJournal


class Worker:
    def __init__(
        self,
        config: AppConfig,
        state: RuntimeState,
        journal: JsonlJournal,
        logger: logging.Logger | None = None,
    ) -> None:
        self.config = config
        self.state = state
        self.journal = journal
        self.logger = logger or logging.getLogger(__name__)

    def run_execution_proof(self, execution_service) -> RuntimeState:
        self.state.phase = "integrated_execution"
        self.state.status = "running"
        self.journal.append({"event": "worker_start", "state": self.state.to_dict()})

        while self.state.attempts < self.config.max_attempts:
            self.state.attempts += 1
            self.state.status = "attempting_swap"
            self.journal.append(
                {"event": "attempt_start", "attempt": self.state.attempts, "state": self.state.to_dict()}
            )
            result = execution_service.execute_phase0_swap()
            self.state.last_tx_hash = result.tx_hash
            if result.receipt_status == "confirmed":
                self.state.status = "succeeded"
                self.journal.append({"event": "terminal_success", "result": result.to_dict()})
                self.state.status = "terminated"
                return self.state

            self.state.status = "failed"
            self.state.last_error = result.error or result.receipt_status
            self.journal.append({"event": "attempt_failed", "result": result.to_dict()})
            if self.state.attempts >= self.config.max_attempts:
                break
            time.sleep(self.config.retry_interval_s)

        self.state.status = "terminated"
        self.journal.append({"event": "terminal_failure", "state": self.state.to_dict()})
        return self.state

    def run_strategy_loop(
        self,
        data_source,
        bar_builder,
        strategy,
        execution_service,
        max_closed_bars: int | None = None,
    ) -> RuntimeState:
        self.state.phase = "strategy_live"
        self.state.status = "running"
        self.journal.append({"event": "strategy_worker_start", "state": self.state.to_dict()})

        closed_bar_count = 0
        while True:
            if self.state.paused:
                time.sleep(1)
                continue

            price = data_source.get_latest_eth_usd()
            closed_bar = bar_builder.update(price)
            if closed_bar is None:
                time.sleep(1)
                continue

            closed_bar_count += 1
            self.state.last_bar_close_ts = closed_bar.close_ts
            self.journal.append({"event": "closed_bar", "bar": closed_bar.to_dict()})

            signal = strategy.on_bar(closed_bar, bar_builder.closed_bars[:-1], self.state)
            self.state.last_signal = signal.action
            self.state.warmup_complete = signal.reason != "warmup"
            self.journal.append({"event": "signal", "signal": signal.to_dict()})

            if signal.action != "HOLD":
                result = execution_service.execute_signal(signal, self.state)
                self.state.last_tx_hash = result.tx_hash
                self.journal.append({"event": "strategy_execution", "result": result.to_dict()})

            if max_closed_bars is not None and closed_bar_count >= max_closed_bars:
                self.state.status = "terminated"
                self.journal.append({"event": "strategy_worker_terminated", "state": self.state.to_dict()})
                return self.state

            time.sleep(1)


def latest_bars(bars: Sequence[Bar], count: int) -> list[Bar]:
    return list(bars[-count:])

