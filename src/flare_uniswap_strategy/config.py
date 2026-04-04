from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Mapping


DEFAULT_ENV_FILE = ".env.local"
NATIVE_TOKEN_ADDRESS = "0x0000000000000000000000000000000000000000"
SEPOLIA_USDC_ADDRESS = "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238"
FLARE_COSTON2_RPC_URL = "https://coston2-api.flare.network/ext/C/rpc"
SEPOLIA_RPC_URL = "https://ethereum-sepolia-rpc.publicnode.com"
UNISWAP_API_BASE_URL = "https://trade-api.gateway.uniswap.org/v1"
SEPOLIA_V4_POOL_MANAGER = "0xE03A1074c86CFeDd5C142C4F04F1a1536e203543"
SEPOLIA_V4_QUOTER = "0x61b3f2011a92d183c7dbadbda940a7555ccf9227"
SEPOLIA_V4_POOL_SWAP_TEST = "0x9b6b46e2c869aa39918db7f52f5557fe577b6eee"
SEPOLIA_ETH_USDC_POOL_FEE = 3000
SEPOLIA_ETH_USDC_POOL_TICK_SPACING = 60
SEPOLIA_ETH_USDC_POOL_HOOKS = "0x43af75a107BfAF92a3dFAbCD093Eb7f5651a4880"
ETH_USD_FEED_ID = "0x014554482f55534400000000000000000000000000"
# Used in Flare's read-feeds-offchain examples for Coston2.
FTSO_V2_ADDRESS = "0x3d893C53D9e8056135C26C8c638B76C8b60Df726"


def _read_env_file(path: str | Path) -> dict[str, str]:
    file_path = Path(path)
    if not file_path.exists():
        return {}

    result: dict[str, str] = {}
    for raw_line in file_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip()
    return result


def _coerce_int(value: str | None, default: int) -> int:
    if value in (None, ""):
        return default
    return int(value)


def _coerce_float(value: str | None, default: float) -> float:
    if value in (None, ""):
        return default
    return float(value)


def _coerce_decimal(value: str | None, default: str) -> Decimal:
    if value in (None, ""):
        return Decimal(default)
    return Decimal(value)


@dataclass(slots=True)
class AppConfig:
    sepolia_private_key: str | None
    flare_coston2_private_key: str | None
    uniswap_api_key: str | None
    execution_backend: str = "auto"
    sepolia_rpc_url: str = SEPOLIA_RPC_URL
    flare_coston2_rpc_url: str = FLARE_COSTON2_RPC_URL
    uniswap_api_base_url: str = UNISWAP_API_BASE_URL
    native_token_address: str = NATIVE_TOKEN_ADDRESS
    usdc_token_address: str = SEPOLIA_USDC_ADDRESS
    sepolia_v4_pool_manager: str = SEPOLIA_V4_POOL_MANAGER
    sepolia_v4_quoter: str = SEPOLIA_V4_QUOTER
    sepolia_v4_pool_swap_test: str = SEPOLIA_V4_POOL_SWAP_TEST
    sepolia_eth_usdc_pool_fee: int = SEPOLIA_ETH_USDC_POOL_FEE
    sepolia_eth_usdc_pool_tick_spacing: int = SEPOLIA_ETH_USDC_POOL_TICK_SPACING
    sepolia_eth_usdc_pool_hooks: str = SEPOLIA_ETH_USDC_POOL_HOOKS
    sepolia_chain_id: int = 11155111
    flare_coston2_chain_id: int = 114
    ftso_v2_address: str = FTSO_V2_ADDRESS
    ftso_eth_usd_feed_id: str = ETH_USD_FEED_ID
    slippage_bps: int = 100
    quote_timeout_s: int = 30
    receipt_timeout_s: int = 180
    retry_interval_s: int = 15
    max_attempts: int = 3
    journal_path: str = "logs/runtime.jsonl"
    smoke_interval_s: float = 1.0
    smoke_heartbeat_count: int = 0
    phase0_trade_amount_eth: Decimal = Decimal("0.001")
    strategy_trade_amount_usdc: Decimal = Decimal("1.0")
    bar_interval_s: int = 10
    breakout_lookback_bars: int = 3
    breakout_threshold_bps: int = 0
    initial_position: str = "FLAT_USDC"
    control_host: str = "127.0.0.1"
    control_port: int = 8787

    def redacted_dict(self) -> dict[str, object]:
        data = {
            "execution_backend": self.execution_backend,
            "sepolia_rpc_url": self.sepolia_rpc_url,
            "flare_coston2_rpc_url": self.flare_coston2_rpc_url,
            "uniswap_api_base_url": self.uniswap_api_base_url,
            "uniswap_api_key_present": bool(self.uniswap_api_key),
            "sepolia_private_key_present": bool(self.sepolia_private_key),
            "flare_coston2_private_key_present": bool(self.flare_coston2_private_key),
            "usdc_token_address": self.usdc_token_address,
            "sepolia_v4_pool_manager": self.sepolia_v4_pool_manager,
            "sepolia_v4_quoter": self.sepolia_v4_quoter,
            "sepolia_v4_pool_swap_test": self.sepolia_v4_pool_swap_test,
            "sepolia_eth_usdc_pool_fee": self.sepolia_eth_usdc_pool_fee,
            "sepolia_eth_usdc_pool_tick_spacing": self.sepolia_eth_usdc_pool_tick_spacing,
            "sepolia_eth_usdc_pool_hooks": self.sepolia_eth_usdc_pool_hooks,
            "slippage_bps": self.slippage_bps,
            "quote_timeout_s": self.quote_timeout_s,
            "receipt_timeout_s": self.receipt_timeout_s,
            "retry_interval_s": self.retry_interval_s,
            "max_attempts": self.max_attempts,
            "journal_path": self.journal_path,
            "smoke_interval_s": self.smoke_interval_s,
            "smoke_heartbeat_count": self.smoke_heartbeat_count,
            "phase0_trade_amount_eth": str(self.phase0_trade_amount_eth),
            "strategy_trade_amount_usdc": str(self.strategy_trade_amount_usdc),
            "bar_interval_s": self.bar_interval_s,
            "breakout_lookback_bars": self.breakout_lookback_bars,
            "breakout_threshold_bps": self.breakout_threshold_bps,
            "initial_position": self.initial_position,
            "control_host": self.control_host,
            "control_port": self.control_port,
            "ftso_v2_address": self.ftso_v2_address,
            "ftso_eth_usd_feed_id": self.ftso_eth_usd_feed_id,
        }
        return data


def load_config(
    env: Mapping[str, str] | None = None,
    env_file: str | Path = DEFAULT_ENV_FILE,
) -> AppConfig:
    file_values = _read_env_file(env_file)
    merged: dict[str, str] = dict(file_values)
    merged.update(os.environ)
    if env is not None:
        merged.update(env)

    return AppConfig(
        sepolia_private_key=merged.get("SEPOLIA_PRIVATE_KEY"),
        flare_coston2_private_key=merged.get("FLARE_COSTON2_PRIVATE_KEY"),
        uniswap_api_key=merged.get("UNISWAP_API_KEY"),
        execution_backend=merged.get("EXECUTION_BACKEND", "auto"),
        sepolia_rpc_url=merged.get("SEPOLIA_RPC_URL", SEPOLIA_RPC_URL),
        flare_coston2_rpc_url=merged.get("FLARE_COSTON2_RPC_URL", FLARE_COSTON2_RPC_URL),
        uniswap_api_base_url=merged.get("UNISWAP_API_BASE_URL", UNISWAP_API_BASE_URL),
        native_token_address=merged.get("NATIVE_TOKEN_ADDRESS", NATIVE_TOKEN_ADDRESS),
        usdc_token_address=merged.get("SEPOLIA_USDC_ADDRESS", SEPOLIA_USDC_ADDRESS),
        sepolia_v4_pool_manager=merged.get("SEPOLIA_V4_POOL_MANAGER", SEPOLIA_V4_POOL_MANAGER),
        sepolia_v4_quoter=merged.get("SEPOLIA_V4_QUOTER", SEPOLIA_V4_QUOTER),
        sepolia_v4_pool_swap_test=merged.get("SEPOLIA_V4_POOL_SWAP_TEST", SEPOLIA_V4_POOL_SWAP_TEST),
        sepolia_eth_usdc_pool_fee=_coerce_int(
            merged.get("SEPOLIA_ETH_USDC_POOL_FEE"), SEPOLIA_ETH_USDC_POOL_FEE
        ),
        sepolia_eth_usdc_pool_tick_spacing=_coerce_int(
            merged.get("SEPOLIA_ETH_USDC_POOL_TICK_SPACING"), SEPOLIA_ETH_USDC_POOL_TICK_SPACING
        ),
        sepolia_eth_usdc_pool_hooks=merged.get("SEPOLIA_ETH_USDC_POOL_HOOKS", SEPOLIA_ETH_USDC_POOL_HOOKS),
        sepolia_chain_id=_coerce_int(merged.get("SEPOLIA_CHAIN_ID"), 11155111),
        flare_coston2_chain_id=_coerce_int(merged.get("FLARE_COSTON2_CHAIN_ID"), 114),
        ftso_v2_address=merged.get("FTSO_V2_ADDRESS", FTSO_V2_ADDRESS),
        ftso_eth_usd_feed_id=merged.get("FTSO_ETH_USD_FEED_ID", ETH_USD_FEED_ID),
        slippage_bps=_coerce_int(merged.get("SLIPPAGE_BPS"), 100),
        quote_timeout_s=_coerce_int(merged.get("QUOTE_TIMEOUT_S"), 30),
        receipt_timeout_s=_coerce_int(merged.get("RECEIPT_TIMEOUT_S"), 180),
        retry_interval_s=_coerce_int(merged.get("RETRY_INTERVAL_S"), 15),
        max_attempts=_coerce_int(merged.get("MAX_ATTEMPTS"), 3),
        journal_path=merged.get("JOURNAL_PATH", "logs/runtime.jsonl"),
        smoke_interval_s=_coerce_float(merged.get("SMOKE_INTERVAL_S"), 1.0),
        smoke_heartbeat_count=_coerce_int(merged.get("SMOKE_HEARTBEAT_COUNT"), 0),
        phase0_trade_amount_eth=_coerce_decimal(merged.get("PHASE0_TRADE_AMOUNT_ETH"), "0.001"),
        strategy_trade_amount_usdc=_coerce_decimal(merged.get("STRATEGY_TRADE_AMOUNT_USDC"), "1.0"),
        bar_interval_s=_coerce_int(merged.get("BAR_INTERVAL_S"), 10),
        breakout_lookback_bars=_coerce_int(merged.get("BREAKOUT_LOOKBACK_BARS"), 3),
        breakout_threshold_bps=_coerce_int(merged.get("BREAKOUT_THRESHOLD_BPS"), 0),
        initial_position=merged.get("INITIAL_POSITION", "FLAT_USDC"),
        control_host=merged.get("CONTROL_HOST", "127.0.0.1"),
        control_port=_coerce_int(merged.get("CONTROL_PORT"), 8787),
    )
