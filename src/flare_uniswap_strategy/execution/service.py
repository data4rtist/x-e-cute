from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable
from uuid import uuid4

from flare_uniswap_strategy.config import AppConfig, NATIVE_TOKEN_ADDRESS
from flare_uniswap_strategy.execution.uniswap_api import (
    FORCED_UNISWAP_PROTOCOLS,
    UniswapApiError,
)
from flare_uniswap_strategy.models import ExecutionResult, RuntimeState, Signal, SwapIntent
from flare_uniswap_strategy.reporting.journal import JsonlJournal


WEI_PER_ETH = Decimal(10**18)
USDC_BASE_UNITS = Decimal(10**6)


class ExecutionService:
    def __init__(
        self,
        config: AppConfig,
        api_client,
        wallet,
        journal: JsonlJournal,
        explorer_url_builder: Callable[[str], str] | None = None,
    ) -> None:
        self.config = config
        self.api_client = api_client
        self.wallet = wallet
        self.journal = journal
        self.explorer_url_builder = explorer_url_builder or (
            lambda tx_hash: f"https://sepolia.etherscan.io/tx/{tx_hash}"
        )

    def build_phase0_intent(self) -> SwapIntent:
        configured_amount_wei = self._eth_to_wei(self.config.phase0_trade_amount_eth)
        amount_wei = min(configured_amount_wei, self._tradeable_native_balance_wei())
        if amount_wei <= 0:
            raise RuntimeError("No ETH balance available beyond gas reserve")
        return SwapIntent(
            token_in=self.config.native_token_address,
            token_out=self.config.usdc_token_address,
            amount_in_units=amount_wei,
            slippage_bps=self.config.slippage_bps,
            chain_id=self.config.sepolia_chain_id,
            swapper=self.wallet.address,
        )

    def dry_run_phase0_quote(self) -> dict:
        intent = self.build_phase0_intent()
        quote = self.api_client.quote(intent)
        self.journal.append(
            {
                "event": "dry_run_quote",
                "intent": intent.to_dict(),
                "quote": quote.to_dict(),
            }
        )
        return quote.to_dict()

    def execute_phase0_swap(self) -> ExecutionResult:
        intent = self.build_phase0_intent()
        return self.execute_intent(intent, trace_id=self._new_trace_id(), origin="phase0_swap")

    def build_demo_buy_intent(self) -> SwapIntent:
        amount_units = min(
            self._usdc_to_units(self.config.demo_trade_size_usdc),
            self.wallet.erc20_balance(self.config.usdc_token_address),
        )
        if amount_units <= 0:
            raise RuntimeError("No USDC balance available for demo buy")
        return SwapIntent(
            token_in=self.config.usdc_token_address,
            token_out=self.config.native_token_address,
            amount_in_units=amount_units,
            slippage_bps=self.config.slippage_bps,
            chain_id=self.config.sepolia_chain_id,
            swapper=self.wallet.address,
        )

    def build_demo_sell_intent(self, state: RuntimeState) -> SwapIntent:
        inventory_units = int(state.metadata.get("demo_inventory_eth_units", 0) or 0)
        amount_units = min(inventory_units, self._tradeable_native_balance_wei())
        if amount_units <= 0:
            raise RuntimeError("No demo ETH inventory available for demo sell")
        return SwapIntent(
            token_in=self.config.native_token_address,
            token_out=self.config.usdc_token_address,
            amount_in_units=amount_units,
            slippage_bps=self.config.slippage_bps,
            chain_id=self.config.sepolia_chain_id,
            swapper=self.wallet.address,
        )

    def execute_demo_swap(
        self,
        side: str,
        state: RuntimeState,
        *,
        reference_price: Decimal,
    ) -> ExecutionResult:
        if side == "BUY_ETH":
            intent = self.build_demo_buy_intent()
        elif side == "SELL_ETH":
            intent = self.build_demo_sell_intent(state)
        else:
            raise ValueError(f"Unsupported demo side: {side}")

        result = self.execute_intent(
            intent,
            trace_id=self._new_trace_id(),
            origin=f"demo_{side.lower()}",
        )
        if result.receipt_status == "confirmed":
            if side == "BUY_ETH":
                state.metadata["demo_inventory_eth_units"] = int(result.amount_out_units or 0)
                state.metadata["demo_next_side"] = "SELL_ETH"
            else:
                remaining_inventory = max(
                    0,
                    int(state.metadata.get("demo_inventory_eth_units", 0) or 0) - intent.amount_in_units,
                )
                state.metadata["demo_inventory_eth_units"] = remaining_inventory
                state.metadata["demo_next_side"] = "BUY_ETH"
        snapshot = self._portfolio_snapshot(reference_price)
        self._apply_snapshot(snapshot, state, None)
        return result

    def execute_signal(self, signal: Signal, state: RuntimeState) -> ExecutionResult:
        if signal.action != "REBALANCE":
            raise ValueError("Only REBALANCE signals can be executed")
        if signal.reference_price is None or signal.target_allocation is None:
            raise ValueError("REBALANCE signal requires reference_price and target_allocation")

        trace_id = self._new_trace_id()
        self._trace_event(
            trace_id,
            "signal_received",
            "started",
            input_payload={
                "signal": signal.to_dict(),
                "state_before": state.to_dict(),
            },
        )
        self._apply_signal_context(signal, state)
        plan = self._build_rebalance_plan(signal)
        self._apply_snapshot(plan["snapshot"], state, signal.target_allocation)
        self.journal.append({"event": "rebalance_plan", "plan": self._serialize_plan(plan)})
        self._trace_event(
            trace_id,
            "rebalance_plan",
            "completed",
            input_payload={"signal": signal.to_dict()},
            processed_payload={
                "delta_allocation": self._stringify_decimal(plan["delta_allocation"]),
                "delta_value_usdc": self._stringify_decimal(plan["delta_value_usdc"]),
                "side": plan["side"],
                "skip_reason": plan["skip_reason"],
            },
            output_payload={
                "intent": plan["intent"].to_dict() if plan["intent"] is not None else None,
                "snapshot": self._serialize_snapshot(plan["snapshot"]),
            },
        )

        if plan["intent"] is None:
            result = ExecutionResult(
                tx_hash=None,
                receipt_status="skipped",
                amount_in_units=0,
                amount_out_units=None,
                error=plan["skip_reason"],
            )
            self._trace_event(
                trace_id,
                "signal_execution",
                "skipped",
                output_payload=result.to_dict(),
            )
            return result

        result = self.execute_intent(plan["intent"], trace_id=trace_id, origin="strategy_signal")
        if result.receipt_status == "confirmed":
            refreshed_snapshot = self._portfolio_snapshot(signal.reference_price)
            self._apply_snapshot(refreshed_snapshot, state, signal.target_allocation)
            self._trace_event(
                trace_id,
                "portfolio_refresh",
                "completed",
                output_payload=self._serialize_snapshot(refreshed_snapshot),
            )
        self._trace_event(
            trace_id,
            "signal_execution",
            "completed" if result.receipt_status == "confirmed" else result.receipt_status,
            output_payload=result.to_dict(),
        )
        return result

    def execute_intent(
        self,
        intent: SwapIntent,
        *,
        trace_id: str | None = None,
        origin: str = "direct_intent",
    ) -> ExecutionResult:
        trace_id = trace_id or self._new_trace_id()
        self.journal.append({"event": "swap_intent", "intent": intent.to_dict()})
        self._trace_event(
            trace_id,
            "intent_received",
            "started",
            input_payload={"origin": origin, "intent": intent.to_dict()},
        )

        approval_tx_hash: str | None = None
        tx_hash: str | None = None
        quote = None
        stage = "intent_validation"
        try:
            self._ensure_native_intent_respects_reserve(intent)
            if intent.token_in.lower() != NATIVE_TOKEN_ADDRESS.lower():
                stage = "approval_check"
                self._trace_event(
                    trace_id,
                    "approval_check",
                    "started",
                    input_payload=self._approval_request_payload(intent),
                )
                approval = self.api_client.check_approval(intent)
                self.journal.append({"event": "approval_check", "approval": approval.to_dict()})
                self._trace_event(
                    trace_id,
                    "approval_check",
                    "completed",
                    output_payload=approval.to_dict(),
                )
                if approval.approval_required and approval.tx_request is not None:
                    stage = "approval_submit"
                    self._ensure_sufficient_native_balance("approval", approval.tx_request)
                    self._trace_event(
                        trace_id,
                        "approval_submit",
                        "started",
                        input_payload=self._tx_request_summary(approval.tx_request),
                    )
                    approval_tx_hash = self.wallet.send_transaction(approval.tx_request)
                    self.journal.append(
                        {"event": "approval_submitted", "tx_hash": approval_tx_hash}
                    )
                    self._trace_event(
                        trace_id,
                        "approval_submit",
                        "completed",
                        output_payload={"tx_hash": approval_tx_hash},
                    )
                    stage = "approval_receipt"
                    self._trace_event(
                        trace_id,
                        "approval_receipt",
                        "started",
                        input_payload={"tx_hash": approval_tx_hash, "timeout_s": self.config.receipt_timeout_s},
                    )
                    approval_receipt = self.wallet.wait_for_receipt(
                        approval_tx_hash, self.config.receipt_timeout_s
                    )
                    self.journal.append(
                        {"event": "approval_receipt", "receipt": approval_receipt.to_dict()}
                    )
                    self._trace_event(
                        trace_id,
                        "approval_receipt",
                        "completed" if approval_receipt.success else "failed",
                        output_payload=approval_receipt.to_dict(),
                    )
                    if not approval_receipt.success:
                        return ExecutionResult(
                            tx_hash=approval_tx_hash,
                            approval_tx_hash=approval_tx_hash,
                            receipt_status="failed",
                            amount_in_units=intent.amount_in_units,
                            amount_out_units=None,
                            error="approval transaction failed",
                            explorer_url=self.explorer_url_builder(approval_tx_hash),
                        )

            stage = "quote"
            self._trace_event(
                trace_id,
                "quote",
                "started",
                input_payload=self._quote_request_payload(intent),
            )
            quote = self.api_client.quote(intent)
            self.journal.append({"event": "quote_received", "quote": quote.to_dict()})
            self._trace_event(
                trace_id,
                "quote",
                "completed",
                output_payload=self._quote_summary(quote),
            )
            if quote.tx_failure_reasons:
                error = f"quote_tx_failure_reasons: {', '.join(quote.tx_failure_reasons)}"
                self.journal.append({"event": "quote_rejected", "error": error})
                self._trace_event(
                    trace_id,
                    "quote",
                    "failed",
                    processed_payload={"reason": "tx_failure_reasons"},
                    output_payload=self._quote_summary(quote),
                    error=error,
                )
                return ExecutionResult(
                    tx_hash=None,
                    approval_tx_hash=approval_tx_hash,
                    receipt_status="failed",
                    amount_in_units=intent.amount_in_units,
                    amount_out_units=quote.amount_out_units,
                    error=error,
                )

            stage = "swap"
            swap_request = self._swap_request_payload(quote)
            self._trace_event(
                trace_id,
                "swap_build",
                "started",
                input_payload=swap_request,
            )
            swap_payload = self.api_client.swap(intent, quote)
            self._trace_event(
                trace_id,
                "swap_build",
                "completed",
                output_payload={
                    "tx_request": self._tx_request_summary(swap_payload.tx_request),
                    "request_id": quote.request_id,
                },
            )
            stage = "broadcast"
            self._ensure_sufficient_native_balance("broadcast", swap_payload.tx_request, intent=intent)
            self._trace_event(
                trace_id,
                "broadcast",
                "started",
                input_payload=self._tx_request_summary(swap_payload.tx_request),
            )
            tx_hash = self.wallet.send_transaction(swap_payload.tx_request)
            self.journal.append({"event": "tx_submitted", "tx_hash": tx_hash})
            self._trace_event(
                trace_id,
                "broadcast",
                "completed",
                output_payload={"tx_hash": tx_hash},
            )

            stage = "receipt"
            self._trace_event(
                trace_id,
                "receipt",
                "started",
                input_payload={"tx_hash": tx_hash, "timeout_s": self.config.receipt_timeout_s},
            )
            receipt = self.wallet.wait_for_receipt(tx_hash, self.config.receipt_timeout_s)
        except TimeoutError as exc:
            self.journal.append({"event": "receipt_timeout", "tx_hash": tx_hash, "error": str(exc)})
            self._trace_event(
                trace_id,
                "receipt",
                "timeout",
                input_payload={"tx_hash": tx_hash},
                error=str(exc),
            )
            return ExecutionResult(
                tx_hash=tx_hash,
                approval_tx_hash=approval_tx_hash,
                receipt_status="timeout",
                amount_in_units=intent.amount_in_units,
                amount_out_units=None,
                error=str(exc),
                explorer_url=self.explorer_url_builder(tx_hash),
            )
        except Exception as exc:
            self.journal.append(
                {
                    "event": "execution_error",
                    "stage": stage,
                    "error": str(exc),
                    "tx_hash": tx_hash,
                }
            )
            self._trace_event(
                trace_id,
                stage if stage != "swap" else "swap_build",
                "failed",
                input_payload={"tx_hash": tx_hash},
                error=self._format_exception(exc),
            )
            return ExecutionResult(
                tx_hash=tx_hash,
                approval_tx_hash=approval_tx_hash,
                receipt_status="failed",
                amount_in_units=intent.amount_in_units,
                amount_out_units=quote.amount_out_units if quote is not None else None,
                error=f"{stage}: {exc}",
                explorer_url=self.explorer_url_builder(tx_hash) if tx_hash else None,
            )

        self.journal.append({"event": "receipt_result", "receipt": receipt.to_dict()})
        if receipt.success:
            self._trace_event(
                trace_id,
                "receipt",
                "confirmed",
                output_payload=receipt.to_dict(),
            )
            return ExecutionResult(
                tx_hash=tx_hash,
                approval_tx_hash=approval_tx_hash,
                receipt_status="confirmed",
                amount_in_units=intent.amount_in_units,
                amount_out_units=quote.amount_out_units,
                explorer_url=self.explorer_url_builder(tx_hash),
            )
        self._trace_event(
            trace_id,
            "receipt",
            "failed",
            output_payload=receipt.to_dict(),
            error="swap receipt status was 0",
        )
        return ExecutionResult(
            tx_hash=tx_hash,
            approval_tx_hash=approval_tx_hash,
            receipt_status="failed",
            amount_in_units=intent.amount_in_units,
            amount_out_units=None,
            error="swap receipt status was 0",
            explorer_url=self.explorer_url_builder(tx_hash),
        )

    def _new_trace_id(self) -> str:
        return f"trace-{datetime.now(timezone.utc).strftime('%H%M%S')}-{uuid4().hex[:8]}"

    def _trace_event(
        self,
        trace_id: str,
        stage: str,
        status: str,
        *,
        input_payload: dict | None = None,
        processed_payload: dict | None = None,
        output_payload: dict | None = None,
        error: str | None = None,
    ) -> None:
        payload: dict[str, object] = {
            "event": "execution_trace",
            "trace_id": trace_id,
            "stage": stage,
            "status": status,
        }
        if input_payload is not None:
            payload["input"] = input_payload
        if processed_payload is not None:
            payload["processed"] = processed_payload
        if output_payload is not None:
            payload["output"] = output_payload
        if error is not None:
            payload["error"] = error
        self.journal.append(payload)

    def _approval_request_payload(self, intent: SwapIntent) -> dict[str, object]:
        return {
            "chainId": intent.chain_id,
            "token": intent.token_in,
            "amount": str(intent.amount_in_units),
            "walletAddress": intent.swapper,
        }

    def _quote_request_payload(self, intent: SwapIntent) -> dict[str, object]:
        return {
            "type": "EXACT_INPUT",
            "amount": str(intent.amount_in_units),
            "tokenInChainId": intent.chain_id,
            "tokenOutChainId": intent.chain_id,
            "tokenIn": intent.token_in,
            "tokenOut": intent.token_out,
            "swapper": intent.swapper,
            "generatePermitAsTransaction": False,
            "slippageTolerance": intent.slippage_bps / 100,
            "routingPreference": "BEST_PRICE",
            "protocols": list(FORCED_UNISWAP_PROTOCOLS),
            "urgency": "urgent",
        }

    def _swap_request_payload(self, quote) -> dict[str, object]:
        return {
            "quote_request_id": quote.request_id,
            "urgency": "urgent",
            "refreshGasPrice": True,
            "simulateTransaction": True,
            "route_type": quote.route_type,
            "tx_failure_reasons": list(quote.tx_failure_reasons),
        }

    def _quote_summary(self, quote) -> dict[str, object]:
        raw_quote = quote.raw_quote
        route = raw_quote.get("route") or []
        route_legs = []
        if route:
            for leg in route[0][:3]:
                if isinstance(leg, dict):
                    route_legs.append(
                        {
                            "type": leg.get("type"),
                            "fee": leg.get("fee"),
                            "tokenIn": (leg.get("tokenIn") or {}).get("symbol"),
                            "tokenOut": (leg.get("tokenOut") or {}).get("symbol"),
                            "address": leg.get("address"),
                        }
                    )
        return {
            "request_id": quote.request_id,
            "quote_id": raw_quote.get("quoteId"),
            "amount_in_units": quote.amount_in_units,
            "amount_out_units": quote.amount_out_units,
            "min_amount_out_units": quote.min_amount_out_units,
            "route_type": quote.route_type,
            "tx_failure_reasons": list(quote.tx_failure_reasons),
            "gas_fee": raw_quote.get("gasFee"),
            "gas_fee_usd": raw_quote.get("gasFeeUSD"),
            "price_impact": raw_quote.get("priceImpact"),
            "route_legs": route_legs,
        }

    def _tx_request_summary(self, tx_request) -> dict[str, object]:
        return {
            "to": tx_request.to,
            "value": tx_request.value,
            "gas": tx_request.gas,
            "max_fee_per_gas": tx_request.max_fee_per_gas,
            "max_priority_fee_per_gas": tx_request.max_priority_fee_per_gas,
            "data_prefix": (tx_request.data or "0x")[:18],
        }

    def _format_exception(self, exc: Exception) -> str:
        if isinstance(exc, UniswapApiError):
            detail = str(exc)
            if exc.status_code is not None:
                detail = f"{detail} [status={exc.status_code}]"
            if exc.response_text:
                detail = f"{detail} response={exc.response_text[:300]}"
            return detail
        return str(exc)

    def _stringify_decimal(self, value) -> str | None:
        if value is None:
            return None
        return str(value)

    def _apply_signal_context(self, signal: Signal, state: RuntimeState) -> None:
        state.metadata["reference_price"] = signal.reference_price
        state.metadata["target_allocation"] = signal.target_allocation
        state.metadata["channel_low"] = signal.channel_low
        state.metadata["channel_mid"] = signal.channel_mid
        state.metadata["channel_high"] = signal.channel_high

    def _build_rebalance_plan(self, signal: Signal) -> dict[str, object]:
        reference_price = signal.reference_price or Decimal(0)
        if reference_price <= 0:
            raise RuntimeError("Reference price must be positive for rebalancing")

        target_allocation = self._clamp_allocation(signal.target_allocation or Decimal(0))
        snapshot = self._portfolio_snapshot(reference_price)
        actual_allocation = snapshot["actual_allocation"]
        portfolio_value_usdc = snapshot["portfolio_value_usdc"]
        delta_allocation = target_allocation - actual_allocation
        delta_value_usdc = portfolio_value_usdc * delta_allocation
        gas_top_up_usdc_units = self._gas_top_up_usdc_units(snapshot, reference_price)

        plan: dict[str, object] = {
            "snapshot": snapshot,
            "target_allocation": target_allocation,
            "delta_allocation": delta_allocation,
            "delta_value_usdc": delta_value_usdc,
            "side": None,
            "intent": None,
            "skip_reason": None,
        }

        if portfolio_value_usdc <= 0:
            plan["skip_reason"] = "empty_portfolio"
            return plan

        if delta_value_usdc <= 0 and gas_top_up_usdc_units > 0:
            plan["side"] = "BUY_ETH_FOR_GAS"
            plan["intent"] = SwapIntent(
                token_in=self.config.usdc_token_address,
                token_out=self.config.native_token_address,
                amount_in_units=min(snapshot["usdc_units"], gas_top_up_usdc_units),
                slippage_bps=self.config.slippage_bps,
                chain_id=self.config.sepolia_chain_id,
                swapper=self.wallet.address,
            )
            return plan

        if abs(delta_allocation) < self._allocation_tolerance() and gas_top_up_usdc_units <= 0:
            plan["skip_reason"] = "within_tolerance"
            return plan

        if abs(delta_value_usdc) < self.config.min_rebalance_trade_usdc and gas_top_up_usdc_units <= 0:
            plan["skip_reason"] = "below_min_trade"
            return plan

        if delta_value_usdc > 0:
            amount_units = min(
                snapshot["usdc_units"],
                max(self._usdc_to_units(delta_value_usdc), gas_top_up_usdc_units),
            )
            if amount_units <= 0:
                plan["skip_reason"] = "insufficient_usdc"
                return plan
            if self._usdc_from_units(amount_units) < self.config.min_rebalance_trade_usdc:
                plan["skip_reason"] = "below_min_trade"
                return plan
            plan["side"] = "BUY_ETH"
            plan["intent"] = SwapIntent(
                token_in=self.config.usdc_token_address,
                token_out=self.config.native_token_address,
                amount_in_units=amount_units,
                slippage_bps=self.config.slippage_bps,
                chain_id=self.config.sepolia_chain_id,
                swapper=self.wallet.address,
            )
            return plan

        amount_wei = min(
            snapshot["tradeable_eth_units"],
            self._eth_to_wei(abs(delta_value_usdc) / reference_price),
        )
        if amount_wei <= 0:
            plan["skip_reason"] = "insufficient_eth"
            return plan
        if self._eth_value_usdc(amount_wei, reference_price) < self.config.min_rebalance_trade_usdc:
            plan["skip_reason"] = "below_min_trade"
            return plan
        plan["side"] = "SELL_ETH"
        plan["intent"] = SwapIntent(
            token_in=self.config.native_token_address,
            token_out=self.config.usdc_token_address,
            amount_in_units=amount_wei,
            slippage_bps=self.config.slippage_bps,
            chain_id=self.config.sepolia_chain_id,
            swapper=self.wallet.address,
        )
        return plan

    def _portfolio_snapshot(self, reference_price: Decimal) -> dict[str, object]:
        native_balance_wei = self.wallet.native_balance_wei()
        gas_reserve_wei = self._gas_reserve_wei()
        tradeable_eth_units = max(0, native_balance_wei - gas_reserve_wei)
        gas_deficit_wei = max(0, gas_reserve_wei - native_balance_wei)
        usdc_units = self.wallet.erc20_balance(self.config.usdc_token_address)
        eth_value_usdc = self._eth_value_usdc(tradeable_eth_units, reference_price)
        usdc_value_usdc = self._usdc_from_units(usdc_units)
        portfolio_value_usdc = eth_value_usdc + usdc_value_usdc
        actual_allocation = (
            Decimal(0) if portfolio_value_usdc <= 0 else eth_value_usdc / portfolio_value_usdc
        )
        return {
            "reference_price": reference_price,
            "native_balance_wei": native_balance_wei,
            "tradeable_eth_units": tradeable_eth_units,
            "gas_reserve_wei": gas_reserve_wei,
            "gas_deficit_wei": gas_deficit_wei,
            "usdc_units": usdc_units,
            "eth_value_usdc": eth_value_usdc,
            "usdc_value_usdc": usdc_value_usdc,
            "portfolio_value_usdc": portfolio_value_usdc,
            "actual_allocation": actual_allocation,
        }

    def _apply_snapshot(
        self,
        snapshot: dict[str, object],
        state: RuntimeState,
        target_allocation: Decimal | None,
    ) -> None:
        actual_allocation = Decimal(snapshot["actual_allocation"])
        state.metadata["gas_reserve_wei"] = snapshot["gas_reserve_wei"]
        state.metadata["gas_deficit_wei"] = snapshot["gas_deficit_wei"]
        state.metadata["tradeable_eth_units"] = snapshot["tradeable_eth_units"]
        state.metadata["managed_eth_units"] = snapshot["tradeable_eth_units"]
        state.metadata["native_balance_wei"] = snapshot["native_balance_wei"]
        state.metadata["usdc_units"] = snapshot["usdc_units"]
        state.metadata["managed_usdc_units"] = snapshot["usdc_units"]
        state.metadata["eth_value_usdc"] = snapshot["eth_value_usdc"]
        state.metadata["usdc_value_usdc"] = snapshot["usdc_value_usdc"]
        state.metadata["portfolio_value_usdc"] = snapshot["portfolio_value_usdc"]
        state.metadata["actual_allocation"] = actual_allocation
        if target_allocation is not None:
            state.metadata["target_allocation"] = target_allocation

        if actual_allocation <= Decimal("0.01"):
            state.position = "FLAT_USDC"
        elif actual_allocation >= Decimal("0.99"):
            state.position = "LONG_ETH"
        else:
            state.position = "PARTIAL_ETH"

    def _serialize_plan(self, plan: dict[str, object]) -> dict[str, object]:
        snapshot = plan["snapshot"]
        assert isinstance(snapshot, dict)
        intent = plan["intent"]
        return {
            "target_allocation": str(plan["target_allocation"]),
            "delta_allocation": str(plan["delta_allocation"]),
            "delta_value_usdc": str(plan["delta_value_usdc"]),
            "side": plan["side"],
            "skip_reason": plan["skip_reason"],
            "intent": intent.to_dict() if isinstance(intent, SwapIntent) else None,
            "snapshot": self._serialize_snapshot(snapshot),
        }

    def _serialize_snapshot(self, snapshot: dict[str, object]) -> dict[str, object]:
        return {
            "reference_price": str(snapshot["reference_price"]),
            "native_balance_wei": snapshot["native_balance_wei"],
            "tradeable_eth_units": snapshot["tradeable_eth_units"],
            "gas_reserve_wei": snapshot["gas_reserve_wei"],
            "gas_deficit_wei": snapshot["gas_deficit_wei"],
            "usdc_units": snapshot["usdc_units"],
            "eth_value_usdc": str(snapshot["eth_value_usdc"]),
            "usdc_value_usdc": str(snapshot["usdc_value_usdc"]),
            "portfolio_value_usdc": str(snapshot["portfolio_value_usdc"]),
            "actual_allocation": str(snapshot["actual_allocation"]),
        }

    def _eth_to_wei(self, amount_eth: Decimal) -> int:
        return int(amount_eth * WEI_PER_ETH)

    def _usdc_to_units(self, amount_usdc: Decimal) -> int:
        return int(amount_usdc * USDC_BASE_UNITS)

    def _usdc_from_units(self, amount_units: int) -> Decimal:
        return Decimal(amount_units) / USDC_BASE_UNITS

    def _eth_value_usdc(self, amount_wei: int, reference_price: Decimal) -> Decimal:
        return (Decimal(amount_wei) / WEI_PER_ETH) * reference_price

    def _gas_reserve_wei(self) -> int:
        return self._eth_to_wei(self.config.gas_reserve_eth)

    def _tradeable_native_balance_wei(self) -> int:
        return max(0, self.wallet.native_balance_wei() - self._gas_reserve_wei())

    def _allocation_tolerance(self) -> Decimal:
        return Decimal(self.config.allocation_tolerance_bps) / Decimal(10_000)

    def _clamp_allocation(self, value: Decimal) -> Decimal:
        return min(Decimal(1), max(Decimal(0), value))

    def _ensure_native_intent_respects_reserve(self, intent: SwapIntent) -> None:
        if intent.token_in.lower() != self.config.native_token_address.lower():
            return

        tradeable_wei = self._tradeable_native_balance_wei()
        if intent.amount_in_units > tradeable_wei:
            raise RuntimeError(
                "native-input swap exceeds tradeable balance: "
                f"intent {intent.amount_in_units} wei, max {tradeable_wei} wei after gas reserve"
            )

    def _ensure_sufficient_native_balance(self, stage: str, tx_request, *, intent: SwapIntent | None = None) -> None:
        required_wei = self._native_cost_upper_bound_wei(tx_request, intent=intent)
        available_wei = self.wallet.native_balance_wei()
        if available_wei < required_wei:
            raise RuntimeError(
                f"insufficient native balance for {stage}: require {required_wei} wei, have {available_wei} wei"
            )

    def _gas_top_up_usdc_units(self, snapshot: dict[str, object], reference_price: Decimal) -> int:
        gas_deficit_wei = int(snapshot["gas_deficit_wei"])
        if gas_deficit_wei <= 0:
            return 0

        usdc_units = int(snapshot["usdc_units"])
        if usdc_units <= 0:
            return 0

        gas_deficit_value_usdc = self._eth_value_usdc(gas_deficit_wei, reference_price)
        target_value_usdc = max(self.config.min_rebalance_trade_usdc, gas_deficit_value_usdc)
        return min(usdc_units, self._usdc_to_units(target_value_usdc))

    def _native_cost_upper_bound_wei(self, tx_request, *, intent: SwapIntent | None = None) -> int:
        gas_limit = tx_request.gas
        if gas_limit is None or int(gas_limit) <= 0:
            raise RuntimeError("transaction missing gas limit")

        max_fee_per_gas = tx_request.max_fee_per_gas
        if max_fee_per_gas is None or int(max_fee_per_gas) <= 0:
            raise RuntimeError("transaction missing max fee per gas")

        value_wei = int(tx_request.value)
        gas_cost_wei = int(gas_limit) * int(max_fee_per_gas)
        if intent is not None and intent.token_in.lower() == self.config.native_token_address.lower():
            expected_value_wei = int(intent.amount_in_units)
            if value_wei != expected_value_wei:
                raise RuntimeError(
                    "native-input swap tx value mismatch: "
                    f"expected {expected_value_wei} wei, got {value_wei} wei"
                )
            return value_wei + gas_cost_wei + self._gas_reserve_wei()
        return value_wei + gas_cost_wei
