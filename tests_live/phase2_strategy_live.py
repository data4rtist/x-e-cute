from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import requests

from flare_uniswap_strategy.cli import build_execution_service
from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.control.api import ControlApiServer
from flare_uniswap_strategy.data.bars import FixedIntervalBarBuilder
from flare_uniswap_strategy.data.ftso import FtsoV2DataSource
from flare_uniswap_strategy.models import PricePoint, RuntimeState
from flare_uniswap_strategy.reporting.journal import JsonlJournal
from flare_uniswap_strategy.runtime.worker import Worker
from flare_uniswap_strategy.strategies.breakout import BreakoutStrategy


@dataclass(slots=True)
class ReplayDataSource:
    points: list[PricePoint]
    index: int = 0

    def get_latest_eth_usd(self) -> PricePoint:
        if self.index < len(self.points):
            point = self.points[self.index]
            self.index += 1
            return point
        return self.points[-1]


def _build_replay_points(
    anchor: PricePoint,
    interval_s: int,
    deltas: list[str],
    source: str,
) -> list[PricePoint]:
    base_ts = anchor.ts.replace(microsecond=0)
    return [
        PricePoint(
            ts=base_ts + timedelta(seconds=index * interval_s),
            price=anchor.price + Decimal(delta),
            source=source,
        )
        for index, delta in enumerate(deltas)
    ]


def _latest_strategy_result(journal: JsonlJournal) -> dict:
    events = journal.read_all()
    results = [event["result"] for event in events if event["event"] == "strategy_execution"]
    if not results:
        raise RuntimeError("No strategy_execution event found in journal")
    return results[-1]


def _validate_control_api() -> dict:
    state = RuntimeState(phase="strategy_live", status="running")
    server = ControlApiServer(state, port=0)
    server.start()
    try:
        health = requests.get(f"{server.url}/health", timeout=5).json()
        status = requests.get(f"{server.url}/status", timeout=5).json()
        paused = requests.post(f"{server.url}/pause", timeout=5).json()
        resumed = requests.post(f"{server.url}/resume", timeout=5).json()
        return {
            "health": health,
            "status_phase": status["phase"],
            "pause": paused,
            "resume": resumed,
        }
    finally:
        server.stop()


def _run_strategy_case(
    config,
    replay_points: list[PricePoint],
    journal_name: str,
    initial_position: str,
    metadata: dict | None = None,
) -> tuple[RuntimeState, dict]:
    journal = JsonlJournal(Path("logs") / journal_name)
    service = build_execution_service(config, journal)
    worker = Worker(
        config,
        RuntimeState(
            phase="strategy_live",
            status="idle",
            position=initial_position,
            metadata=metadata or {},
        ),
        journal,
    )
    final_state = worker.run_strategy_loop(
        ReplayDataSource(replay_points),
        FixedIntervalBarBuilder(config.bar_interval_s),
        BreakoutStrategy(
            config.breakout_lookback_bars,
            config.breakout_threshold_bps,
            config.strategy_trade_amount_usdc,
        ),
        service,
        max_closed_bars=4,
    )
    return final_state, _latest_strategy_result(journal)


def main() -> int:
    config = load_config()
    if not config.sepolia_private_key:
        raise RuntimeError("SEPOLIA_PRIVATE_KEY is required")
    if not config.flare_coston2_private_key:
        raise RuntimeError("FLARE_COSTON2_PRIVATE_KEY is required")

    control_api = _validate_control_api()
    ftso = FtsoV2DataSource(
        config.flare_coston2_rpc_url,
        config.ftso_v2_address,
        config.ftso_eth_usd_feed_id,
    )
    anchor = ftso.get_latest_eth_usd()

    buy_points = _build_replay_points(
        anchor,
        config.bar_interval_s,
        ["-3", "-2", "-1", "0", "1"],
        "ftso_replay_buy",
    )
    buy_state, buy_result = _run_strategy_case(
        config,
        buy_points,
        "phase2_strategy_buy.jsonl",
        initial_position="FLAT_USDC",
    )

    managed_eth_units = int(buy_state.metadata.get("managed_eth_units", 0) or 0)
    if managed_eth_units <= 0:
        raise RuntimeError("Buy run did not record managed_eth_units")

    sell_points = _build_replay_points(
        anchor,
        config.bar_interval_s,
        ["3", "2", "1", "0", "-1"],
        "ftso_replay_sell",
    )
    sell_state, sell_result = _run_strategy_case(
        config,
        sell_points,
        "phase2_strategy_sell.jsonl",
        initial_position="LONG_ETH",
        metadata={"managed_eth_units": managed_eth_units},
    )

    summary = {
        "anchor_price": str(anchor.price),
        "anchor_ts": anchor.ts.isoformat(),
        "control_api": control_api,
        "buy": {
            "state": buy_state.to_dict(),
            "result": buy_result,
        },
        "sell": {
            "state": sell_state.to_dict(),
            "result": sell_result,
        },
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
