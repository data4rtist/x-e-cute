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
    sepolia_rpc_url: str = SEPOLIA_RPC_URL
    flare_coston2_rpc_url: str = FLARE_COSTON2_RPC_URL
    uniswap_api_base_url: str = UNISWAP_API_BASE_URL
    native_token_address: str = NATIVE_TOKEN_ADDRESS
    usdc_token_address: str = SEPOLIA_USDC_ADDRESS
    sepolia_chain_id: int = 11155111
    flare_coston2_chain_id: int = 114
    ftso_v2_address: str = FTSO_V2_ADDRESS
    ftso_eth_usd_feed_id: str = ETH_USD_FEED_ID
    slippage_bps: int = 100
    quote_timeout_s: int = 30
    receipt_timeout_s: int = 180
    retry_interval_s: int = 15
    max_attempts: int = 3
    gas_reserve_eth: Decimal = Decimal("0.001")
    journal_path: str = "logs/runtime.jsonl"
    smoke_interval_s: float = 1.0
    smoke_heartbeat_count: int = 0
    phase0_trade_amount_eth: Decimal = Decimal("0.001")
    min_rebalance_trade_usdc: Decimal = Decimal("1.0")
    allocation_tolerance_bps: int = 500
    bar_interval_s: int = 5
    breakout_lookback_bars: int = 20
    breakout_threshold_bps: int = 0
    demo_trade_interval_bars: int = 6
    demo_trade_size_usdc: Decimal = Decimal("1.0")
    demo_initial_side: str = "BUY_ETH"
    initial_position: str = "FLAT_USDC"
    control_host: str = "127.0.0.1"
    control_port: int = 8787

    def redacted_dict(self) -> dict[str, object]:
        data = {
            "sepolia_rpc_url": self.sepolia_rpc_url,
            "flare_coston2_rpc_url": self.flare_coston2_rpc_url,
            "uniswap_api_base_url": self.uniswap_api_base_url,
            "uniswap_api_key_present": bool(self.uniswap_api_key),
            "sepolia_private_key_present": bool(self.sepolia_private_key),
            "flare_coston2_private_key_present": bool(self.flare_coston2_private_key),
            "usdc_token_address": self.usdc_token_address,
            "slippage_bps": self.slippage_bps,
            "quote_timeout_s": self.quote_timeout_s,
            "receipt_timeout_s": self.receipt_timeout_s,
            "retry_interval_s": self.retry_interval_s,
            "max_attempts": self.max_attempts,
            "gas_reserve_eth": str(self.gas_reserve_eth),
            "journal_path": self.journal_path,
            "smoke_interval_s": self.smoke_interval_s,
            "smoke_heartbeat_count": self.smoke_heartbeat_count,
            "phase0_trade_amount_eth": str(self.phase0_trade_amount_eth),
            "min_rebalance_trade_usdc": str(self.min_rebalance_trade_usdc),
            "allocation_tolerance_bps": self.allocation_tolerance_bps,
            "bar_interval_s": self.bar_interval_s,
            "breakout_lookback_bars": self.breakout_lookback_bars,
            "breakout_threshold_bps": self.breakout_threshold_bps,
            "demo_trade_interval_bars": self.demo_trade_interval_bars,
            "demo_trade_size_usdc": str(self.demo_trade_size_usdc),
            "demo_initial_side": self.demo_initial_side,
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
        sepolia_rpc_url=merged.get("SEPOLIA_RPC_URL", SEPOLIA_RPC_URL),
        flare_coston2_rpc_url=merged.get("FLARE_COSTON2_RPC_URL", FLARE_COSTON2_RPC_URL),
        uniswap_api_base_url=merged.get("UNISWAP_API_BASE_URL", UNISWAP_API_BASE_URL),
        native_token_address=merged.get("NATIVE_TOKEN_ADDRESS", NATIVE_TOKEN_ADDRESS),
        usdc_token_address=merged.get("SEPOLIA_USDC_ADDRESS", SEPOLIA_USDC_ADDRESS),
        sepolia_chain_id=_coerce_int(merged.get("SEPOLIA_CHAIN_ID"), 11155111),
        flare_coston2_chain_id=_coerce_int(merged.get("FLARE_COSTON2_CHAIN_ID"), 114),
        ftso_v2_address=merged.get("FTSO_V2_ADDRESS", FTSO_V2_ADDRESS),
        ftso_eth_usd_feed_id=merged.get("FTSO_ETH_USD_FEED_ID", ETH_USD_FEED_ID),
        slippage_bps=_coerce_int(merged.get("SLIPPAGE_BPS"), 100),
        quote_timeout_s=_coerce_int(merged.get("QUOTE_TIMEOUT_S"), 30),
        receipt_timeout_s=_coerce_int(merged.get("RECEIPT_TIMEOUT_S"), 180),
        retry_interval_s=_coerce_int(merged.get("RETRY_INTERVAL_S"), 15),
        max_attempts=_coerce_int(merged.get("MAX_ATTEMPTS"), 3),
        gas_reserve_eth=_coerce_decimal(merged.get("GAS_RESERVE_ETH"), "0.001"),
        journal_path=merged.get("JOURNAL_PATH", "logs/runtime.jsonl"),
        smoke_interval_s=_coerce_float(merged.get("SMOKE_INTERVAL_S"), 1.0),
        smoke_heartbeat_count=_coerce_int(merged.get("SMOKE_HEARTBEAT_COUNT"), 0),
        phase0_trade_amount_eth=_coerce_decimal(merged.get("PHASE0_TRADE_AMOUNT_ETH"), "0.001"),
        min_rebalance_trade_usdc=_coerce_decimal(merged.get("MIN_REBALANCE_TRADE_USDC"), "1.0"),
        allocation_tolerance_bps=_coerce_int(merged.get("ALLOCATION_TOLERANCE_BPS"), 500),
        bar_interval_s=_coerce_int(merged.get("BAR_INTERVAL_S"), 5),
        breakout_lookback_bars=_coerce_int(merged.get("BREAKOUT_LOOKBACK_BARS"), 20),
        breakout_threshold_bps=_coerce_int(merged.get("BREAKOUT_THRESHOLD_BPS"), 0),
        demo_trade_interval_bars=_coerce_int(merged.get("DEMO_TRADE_INTERVAL_BARS"), 6),
        demo_trade_size_usdc=_coerce_decimal(merged.get("DEMO_TRADE_SIZE_USDC"), "1.0"),
        demo_initial_side=merged.get("DEMO_INITIAL_SIDE", "BUY_ETH"),
        initial_position=merged.get("INITIAL_POSITION", "FLAT_USDC"),
        control_host=merged.get("CONTROL_HOST", "127.0.0.1"),
        control_port=_coerce_int(merged.get("CONTROL_PORT"), 8787),
    )
