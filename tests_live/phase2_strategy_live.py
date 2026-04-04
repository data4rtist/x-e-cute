from __future__ import annotations

import json
import os
from pathlib import Path

import requests

from flare_uniswap_strategy.cli import build_execution_service
from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.control.api import ControlApiServer
from flare_uniswap_strategy.data.bars import FixedIntervalBarBuilder
from flare_uniswap_strategy.data.ftso import FtsoV2DataSource
from flare_uniswap_strategy.models import RuntimeState
from flare_uniswap_strategy.reporting.journal import JsonlJournal
from flare_uniswap_strategy.runtime.worker import Worker
from flare_uniswap_strategy.strategies.breakout import BreakoutStrategy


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


def _preflight_execution_connector(service) -> dict:
    quote = service.dry_run_phase0_quote()
    return {
        "wallet_address": service.wallet.address,
        "native_balance_wei": service.wallet.native_balance_wei(),
        "usdc_balance": service.wallet.erc20_balance(service.config.usdc_token_address),
        "dry_run_quote": quote,
    }


def _latest_execution_results(journal: JsonlJournal) -> list[dict]:
    return [event["result"] for event in journal.read_all() if event["event"] == "strategy_execution"]


def main() -> int:
    config = load_config()
    if not config.sepolia_private_key:
        raise RuntimeError("SEPOLIA_PRIVATE_KEY is required")
    if not config.flare_coston2_private_key:
        raise RuntimeError("FLARE_COSTON2_PRIVATE_KEY is required")
    if not config.uniswap_api_key:
        raise RuntimeError("UNISWAP_API_KEY is required for live strategy execution")

    journal = JsonlJournal(Path("logs") / "phase2_strategy_live.jsonl")
    service = build_execution_service(config, journal)
    control_api = _validate_control_api()
    execution_preflight = _preflight_execution_connector(service)

    state = RuntimeState(phase="strategy_live", status="idle", position=config.initial_position)
    worker = Worker(config, state, journal)
    data_source = FtsoV2DataSource(
        config.flare_coston2_rpc_url,
        config.ftso_v2_address,
        config.ftso_eth_usd_feed_id,
        use_observation_time=True,
    )
    bar_builder = FixedIntervalBarBuilder(config.bar_interval_s)
    strategy = BreakoutStrategy(
        config.breakout_lookback_bars,
        config.breakout_threshold_bps,
    )
    max_closed_bars = int(
        os.environ.get(
            "LIVE_MAX_CLOSED_BARS",
            str(config.breakout_lookback_bars + 12),
        )
    )
    final_state = worker.run_strategy_loop(
        data_source,
        bar_builder,
        strategy,
        service,
        max_closed_bars=max_closed_bars,
    )

    results = _latest_execution_results(journal)
    summary = {
        "control_api": control_api,
        "execution_preflight": execution_preflight,
        "max_closed_bars": max_closed_bars,
        "execution_count": len(results),
        "latest_execution": results[-1] if results else None,
        "final_state": final_state.to_dict(),
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
