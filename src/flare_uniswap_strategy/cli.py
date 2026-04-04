from __future__ import annotations

import argparse
import json
import logging
from typing import Any

from flare_uniswap_strategy.config import AppConfig, load_config
from flare_uniswap_strategy.control.api import ControlApiServer
from flare_uniswap_strategy.data.bars import FixedIntervalBarBuilder
from flare_uniswap_strategy.data.ftso import FtsoV2DataSource
from flare_uniswap_strategy.execution.service import ExecutionService
from flare_uniswap_strategy.execution.uniswap_api import build_uniswap_client
from flare_uniswap_strategy.execution.wallet import SepoliaWallet
from flare_uniswap_strategy.models import RuntimeState
from flare_uniswap_strategy.reporting.journal import JsonlJournal
from flare_uniswap_strategy.runtime.smoke import run_smoke_loop
from flare_uniswap_strategy.runtime.worker import Worker
from flare_uniswap_strategy.strategies.breakout import BreakoutStrategy


def build_execution_service(config: AppConfig, journal: JsonlJournal) -> ExecutionService:
    if not config.sepolia_private_key:
        raise RuntimeError("SEPOLIA_PRIVATE_KEY is required")
    wallet = SepoliaWallet(config.sepolia_rpc_url, config.sepolia_private_key, config.sepolia_chain_id)
    api_client = build_uniswap_client(config)
    return ExecutionService(config, api_client, wallet, journal)


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)

    smoke_parser = subparsers.add_parser("smoke")
    smoke_parser.add_argument("--heartbeat-count", type=int, default=None)

    subparsers.add_parser("swap-once")
    subparsers.add_parser("dry-run")
    subparsers.add_parser("show-config")

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--phase", choices=["integrated", "strategy", "demo"], default="integrated")
    run_parser.add_argument("--bars", type=int, default=None)
    run_parser.add_argument("--with-control-api", action="store_true")

    args = parser.parse_args(argv)
    config = load_config()
    journal = JsonlJournal(config.journal_path)

    if args.command == "show-config":
        _print_json(config.redacted_dict())
        return 0

    if args.command == "smoke":
        state = RuntimeState(phase="tee_smoke", status="idle")
        count = args.heartbeat_count if args.heartbeat_count is not None else config.smoke_heartbeat_count
        run_smoke_loop(state, journal, interval_s=config.smoke_interval_s, heartbeat_count=count)
        return 0

    if args.command == "dry-run":
        service = build_execution_service(config, journal)
        _print_json(service.dry_run_phase0_quote())
        return 0

    if args.command == "swap-once":
        service = build_execution_service(config, journal)
        result = service.execute_phase0_swap()
        _print_json(result.to_dict())
        return 0 if result.receipt_status == "confirmed" else 1

    if args.command == "run":
        if args.phase == "integrated":
            state = RuntimeState(phase="integrated_execution", status="idle")
            worker = Worker(config, state, journal)
            service = build_execution_service(config, journal)
            result_state = worker.run_execution_proof(service)
            _print_json(result_state.to_dict())
            return 0 if result_state.last_error is None else 1

        runtime_phase = "strategy_live" if args.phase == "strategy" else "strategy_demo"
        state = RuntimeState(phase=runtime_phase, status="idle", position=config.initial_position)
        api_server = None
        if args.with_control_api:
            api_server = ControlApiServer(state, host=config.control_host, port=config.control_port)
            api_server.start()

        try:
            worker = Worker(config, state, journal)
            service = build_execution_service(config, journal)
            data_source = FtsoV2DataSource(
                config.flare_coston2_rpc_url,
                config.ftso_v2_address,
                config.ftso_eth_usd_feed_id,
                use_observation_time=True,
            )
            bar_builder = FixedIntervalBarBuilder(config.bar_interval_s)
            if args.phase == "strategy":
                strategy = BreakoutStrategy(
                    config.breakout_lookback_bars,
                    config.breakout_threshold_bps,
                )
                result_state = worker.run_strategy_loop(
                    data_source,
                    bar_builder,
                    strategy,
                    service,
                    max_closed_bars=args.bars,
                )
            else:
                result_state = worker.run_demo_loop(
                    data_source,
                    bar_builder,
                    service,
                    max_closed_bars=args.bars,
                )
            _print_json(result_state.to_dict())
            return 0
        finally:
            if api_server is not None:
                api_server.stop()

    raise AssertionError("unreachable")


if __name__ == "__main__":
    raise SystemExit(main())
