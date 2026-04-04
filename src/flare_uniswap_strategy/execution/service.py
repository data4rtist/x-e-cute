from __future__ import annotations

from decimal import Decimal
from typing import Callable

from flare_uniswap_strategy.config import AppConfig, NATIVE_TOKEN_ADDRESS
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
        return self.execute_intent(intent)

    def execute_signal(self, signal: Signal, state: RuntimeState) -> ExecutionResult:
        if signal.action != "REBALANCE":
            raise ValueError("Only REBALANCE signals can be executed")
        if signal.reference_price is None or signal.target_allocation is None:
            raise ValueError("REBALANCE signal requires reference_price and target_allocation")

        self._apply_signal_context(signal, state)
        plan = self._build_rebalance_plan(signal)
        self._apply_snapshot(plan["snapshot"], state, signal.target_allocation)
        self.journal.append({"event": "rebalance_plan", "plan": self._serialize_plan(plan)})

        if plan["intent"] is None:
            return ExecutionResult(
                tx_hash=None,
                receipt_status="skipped",
                amount_in_units=0,
                amount_out_units=None,
                error=plan["skip_reason"],
            )

        result = self.execute_intent(plan["intent"])
        if result.receipt_status == "confirmed":
            refreshed_snapshot = self._portfolio_snapshot(signal.reference_price)
            self._apply_snapshot(refreshed_snapshot, state, signal.target_allocation)
        return result

    def execute_intent(self, intent: SwapIntent) -> ExecutionResult:
        self.journal.append({"event": "swap_intent", "intent": intent.to_dict()})

        approval_tx_hash: str | None = None
        if intent.token_in.lower() != NATIVE_TOKEN_ADDRESS.lower():
            approval = self.api_client.check_approval(intent)
            self.journal.append({"event": "approval_check", "approval": approval.to_dict()})
            if approval.approval_required and approval.tx_request is not None:
                approval_tx_hash = self.wallet.send_transaction(approval.tx_request)
                self.journal.append(
                    {"event": "approval_submitted", "tx_hash": approval_tx_hash}
                )
                approval_receipt = self.wallet.wait_for_receipt(
                    approval_tx_hash, self.config.receipt_timeout_s
                )
                self.journal.append(
                    {"event": "approval_receipt", "receipt": approval_receipt.to_dict()}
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

        quote = self.api_client.quote(intent)
        self.journal.append({"event": "quote_received", "quote": quote.to_dict()})

        swap_payload = self.api_client.swap(intent, quote)
        tx_hash = self.wallet.send_transaction(swap_payload.tx_request)
        self.journal.append({"event": "tx_submitted", "tx_hash": tx_hash})

        try:
            receipt = self.wallet.wait_for_receipt(tx_hash, self.config.receipt_timeout_s)
        except TimeoutError as exc:
            self.journal.append({"event": "receipt_timeout", "tx_hash": tx_hash, "error": str(exc)})
            return ExecutionResult(
                tx_hash=tx_hash,
                approval_tx_hash=approval_tx_hash,
                receipt_status="timeout",
                amount_in_units=intent.amount_in_units,
                amount_out_units=None,
                error=str(exc),
                explorer_url=self.explorer_url_builder(tx_hash),
            )

        self.journal.append({"event": "receipt_result", "receipt": receipt.to_dict()})
        if receipt.success:
            return ExecutionResult(
                tx_hash=tx_hash,
                approval_tx_hash=approval_tx_hash,
                receipt_status="confirmed",
                amount_in_units=intent.amount_in_units,
                amount_out_units=quote.amount_out_units,
                explorer_url=self.explorer_url_builder(tx_hash),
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

        if abs(delta_allocation) < self._allocation_tolerance():
            plan["skip_reason"] = "within_tolerance"
            return plan

        if abs(delta_value_usdc) < self.config.min_rebalance_trade_usdc:
            plan["skip_reason"] = "below_min_trade"
            return plan

        if delta_value_usdc > 0:
            amount_units = min(
                snapshot["usdc_units"],
                self._usdc_to_units(delta_value_usdc),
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
        tradeable_eth_units = max(0, native_balance_wei - self._gas_reserve_wei())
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
            "gas_reserve_wei": self._gas_reserve_wei(),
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
            "snapshot": {
                "reference_price": str(snapshot["reference_price"]),
                "native_balance_wei": snapshot["native_balance_wei"],
                "tradeable_eth_units": snapshot["tradeable_eth_units"],
                "gas_reserve_wei": snapshot["gas_reserve_wei"],
                "usdc_units": snapshot["usdc_units"],
                "eth_value_usdc": str(snapshot["eth_value_usdc"]),
                "usdc_value_usdc": str(snapshot["usdc_value_usdc"]),
                "portfolio_value_usdc": str(snapshot["portfolio_value_usdc"]),
                "actual_allocation": str(snapshot["actual_allocation"]),
            },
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
