from __future__ import annotations

import logging
import os
import threading
from typing import Any

from flare_uniswap_strategy.cli import build_execution_service
from flare_uniswap_strategy.config import load_config
from flare_uniswap_strategy.control.api import ControlApiServer
from flare_uniswap_strategy.data.bars import FixedIntervalBarBuilder
from flare_uniswap_strategy.data.ftso import FtsoV2DataSource
from flare_uniswap_strategy.models import RuntimeState
from flare_uniswap_strategy.reporting.journal import JsonlJournal
from flare_uniswap_strategy.runtime.smoke import run_smoke_loop
from flare_uniswap_strategy.runtime.worker import Worker
from flare_uniswap_strategy.strategies.breakout import BreakoutStrategy


logger = logging.getLogger(__name__)

SUPPORTED_RUNTIME_MODES = frozenset({"smoke", "swap-once", "integrated", "strategy", "demo"})
RUNTIME_MODE_ALIASES = {
    "integrated_execution": "integrated",
    "phase1": "integrated",
    "phase0a": "smoke",
    "phase0b": "swap-once",
    "smoke_loop": "smoke",
    "strategy_live": "strategy",
    "strategy_demo": "demo",
    "swap_once": "swap-once",
    "swaponce": "swap-once",
}

_runtime_thread: threading.Thread | None = None
_runtime_state: RuntimeState | None = None
_runtime_error: str | None = None
_runtime_started = False
_runtime_mode: str | None = None


def runtime_enabled_from_env() -> bool:
    return os.environ.get("ENABLE_XECUTE_RUNTIME", "1").lower() not in {"0", "false", "no"}


def control_api_enabled_from_env() -> bool:
    return os.environ.get("XECUTE_WITH_CONTROL_API", "1").lower() not in {"0", "false", "no"}


def resolve_runtime_mode(value: str | None) -> str:
    candidate = (value or "integrated").strip().lower()
    mode = RUNTIME_MODE_ALIASES.get(candidate, candidate)
    if mode not in SUPPORTED_RUNTIME_MODES:
        supported = ", ".join(sorted(SUPPORTED_RUNTIME_MODES))
        raise ValueError(f"Unsupported XECUTE_RUNTIME_MODE={value!r}; expected one of: {supported}")
    return mode


def start_xecute_runtime() -> None:
    global _runtime_mode, _runtime_started
    if _runtime_started:
        return
    _runtime_started = True

    if not runtime_enabled_from_env():
        logger.info("x-e-cute runtime disabled by ENABLE_XECUTE_RUNTIME")
        return

    _runtime_mode = resolve_runtime_mode(os.environ.get("XECUTE_RUNTIME_MODE", "integrated"))

    global _runtime_thread
    _runtime_thread = threading.Thread(
        target=_run_runtime_mode,
        args=(_runtime_mode,),
        name=f"xecute-runtime-{_runtime_mode}",
        daemon=True,
    )
    _runtime_thread.start()
    logger.info("x-e-cute runtime thread started in %s mode", _runtime_mode)


def get_runtime_snapshot() -> dict[str, Any]:
    return {
        "enabled": runtime_enabled_from_env(),
        "mode": _runtime_mode,
        "thread_alive": _runtime_thread.is_alive() if _runtime_thread is not None else False,
        "error": _runtime_error,
        "state": _runtime_state.to_dict() if _runtime_state is not None else None,
    }


def _run_runtime_mode(mode: str) -> None:
    global _runtime_state, _runtime_error
    api_server: ControlApiServer | None = None
    try:
        config = load_config(env_file="missing.env")
        journal = JsonlJournal(config.journal_path)
        state = _initial_state_for_mode(mode, config.initial_position)
        state.metadata["runtime_mode"] = mode
        _runtime_state = state

        logger.info(
            "starting x-e-cute runtime: mode=%s journal=%s bar_interval=%s lookback=%s",
            mode,
            config.journal_path,
            config.bar_interval_s,
            config.breakout_lookback_bars,
        )

        if control_api_enabled_from_env():
            api_server = ControlApiServer(state, host=config.control_host, port=config.control_port)
            api_server.start()
            logger.info("x-e-cute control API started at %s", api_server.url)

        _execute_runtime_mode(mode, config, state, journal)
    except Exception as exc:
        _runtime_error = str(exc)
        logger.exception("x-e-cute runtime crashed")
    finally:
        if api_server is not None:
            api_server.stop()


def _initial_state_for_mode(mode: str, initial_position: str) -> RuntimeState:
    if mode == "smoke":
        return RuntimeState(phase="tee_smoke", status="idle")
    if mode == "swap-once":
        return RuntimeState(phase="swap_once", status="idle")
    if mode == "integrated":
        return RuntimeState(phase="integrated_execution", status="idle")
    if mode == "demo":
        return RuntimeState(phase="strategy_demo", status="idle", position=initial_position)
    return RuntimeState(phase="strategy_live", status="idle", position=initial_position)


def _execute_runtime_mode(mode: str, config, state: RuntimeState, journal: JsonlJournal) -> RuntimeState:
    if mode == "smoke":
        return run_smoke_loop(
            state,
            journal,
            interval_s=config.smoke_interval_s,
            heartbeat_count=config.smoke_heartbeat_count,
            logger=logger,
        )

    service = build_execution_service(config, journal)
    if mode == "swap-once":
        result = service.execute_phase0_swap()
        state.last_tx_hash = result.tx_hash
        if result.receipt_status == "confirmed":
            state.status = "succeeded"
            state.last_error = None
        else:
            state.status = "failed"
            state.last_error = result.error or result.receipt_status
        journal.append(
            {
                "event": "fcc_runtime_terminal_result",
                "mode": mode,
                "result": result.to_dict(),
                "state": state.to_dict(),
            }
        )
        state.status = "terminated"
        return state

    worker = Worker(config, state, journal)
    if mode == "integrated":
        return worker.run_execution_proof(service)

    data_source = FtsoV2DataSource(
        config.flare_coston2_rpc_url,
        config.ftso_v2_address,
        config.ftso_eth_usd_feed_id,
        use_observation_time=True,
    )
    bar_builder = FixedIntervalBarBuilder(config.bar_interval_s)
    if mode == "demo":
        return worker.run_demo_loop(
            data_source,
            bar_builder,
            service,
            max_closed_bars=None,
        )

    strategy = BreakoutStrategy(
        config.breakout_lookback_bars,
        config.breakout_threshold_bps,
    )
    return worker.run_strategy_loop(
        data_source,
        bar_builder,
        strategy,
        service,
        max_closed_bars=None,
    )
