from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal


def _serialize_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (bytes, bytearray)):
        return "0x" + bytes(value).hex()
    if hasattr(value, "hex") and callable(value.hex):
        try:
            return value.hex()
        except TypeError:
            pass
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    if isinstance(value, tuple):
        return [_serialize_value(item) for item in value]
    if isinstance(value, Mapping):
        return {key: _serialize_value(item) for key, item in value.items()}
    return value


@dataclass(slots=True)
class PricePoint:
    ts: datetime
    price: Decimal
    source: str

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class Bar:
    open_ts: datetime
    close_ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class Signal:
    action: Literal["REBALANCE", "HOLD"]
    reason: str
    target_allocation: Decimal | None = None
    reference_price: Decimal | None = None
    channel_low: Decimal | None = None
    channel_mid: Decimal | None = None
    channel_high: Decimal | None = None

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class SwapIntent:
    token_in: str
    token_out: str
    amount_in_units: int
    slippage_bps: int
    chain_id: int
    swapper: str

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class TxRequest:
    to: str
    data: str
    value: int
    gas: int | None = None
    max_fee_per_gas: int | None = None
    max_priority_fee_per_gas: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class QuotePayload:
    request_id: str
    raw_quote: dict[str, Any]
    raw_response: dict[str, Any]
    amount_in_units: int
    amount_out_units: int
    min_amount_out_units: int
    route_type: str
    tx_failure_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class ApprovalPayload:
    approval_required: bool
    tx_request: TxRequest | None
    raw_response: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class SwapPayload:
    tx_request: TxRequest
    raw_response: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class ReceiptResult:
    tx_hash: str
    success: bool
    block_number: int | None = None
    gas_used: int | None = None
    raw_receipt: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class ExecutionResult:
    tx_hash: str | None
    receipt_status: Literal["confirmed", "failed", "timeout", "skipped"]
    amount_in_units: int
    amount_out_units: int | None
    error: str | None = None
    approval_tx_hash: str | None = None
    explorer_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))


@dataclass(slots=True)
class RuntimeState:
    phase: Literal["tee_smoke", "swap_once", "integrated_execution", "strategy_live", "strategy_demo"]
    status: Literal["idle", "running", "attempting_swap", "waiting_receipt", "succeeded", "failed", "terminated"]
    attempts: int = 0
    paused: bool = False
    position: Literal["FLAT_USDC", "PARTIAL_ETH", "LONG_ETH"] = "FLAT_USDC"
    last_signal: str | None = None
    last_tx_hash: str | None = None
    last_error: str | None = None
    last_bar_close_ts: datetime | None = None
    warmup_complete: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _serialize_value(asdict(self))
