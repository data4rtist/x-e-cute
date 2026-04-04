from __future__ import annotations

from decimal import Decimal
from typing import Callable

from web3 import Web3

from flare_uniswap_strategy.config import AppConfig, NATIVE_TOKEN_ADDRESS
from flare_uniswap_strategy.models import ExecutionResult, RuntimeState, Signal, SwapIntent
from flare_uniswap_strategy.reporting.journal import JsonlJournal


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
        amount_wei = int(self.config.phase0_trade_amount_eth * Decimal(10**18))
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
        if signal.action == "BUY_ETH":
            intent = self._build_buy_intent(signal)
        elif signal.action == "SELL_ETH":
            intent = self._build_sell_intent(state)
        else:
            raise ValueError("HOLD signals must not be executed")

        result = self.execute_intent(intent)
        if result.receipt_status == "confirmed":
            if signal.action == "BUY_ETH":
                state.position = "LONG_ETH"
                if result.amount_out_units is not None:
                    state.metadata["managed_eth_units"] = int(result.amount_out_units)
                state.metadata["managed_usdc_units"] = 0
            else:
                state.position = "FLAT_USDC"
                state.metadata["managed_eth_units"] = 0
                if result.amount_out_units is not None:
                    state.metadata["managed_usdc_units"] = int(result.amount_out_units)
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

    def _build_sell_intent(self, state: RuntimeState) -> SwapIntent:
        amount_wei = int(self.config.phase0_trade_amount_eth * Decimal(10**18))
        available = self.wallet.native_balance_wei()
        managed_amount = int(state.metadata.get("managed_eth_units", 0) or 0)
        sell_amount = min(available, managed_amount) if managed_amount > 0 else min(available, amount_wei)
        if sell_amount <= 0:
            raise RuntimeError("No ETH balance available to sell")
        return SwapIntent(
            token_in=self.config.native_token_address,
            token_out=self.config.usdc_token_address,
            amount_in_units=sell_amount,
            slippage_bps=self.config.slippage_bps,
            chain_id=self.config.sepolia_chain_id,
            swapper=self.wallet.address,
        )

    def _build_buy_intent(self, signal: Signal) -> SwapIntent:
        configured_amount = signal.size_usdc or self.config.strategy_trade_amount_usdc
        amount_units = int(configured_amount * Decimal(10**6))
        available = self.wallet.erc20_balance(self.config.usdc_token_address)
        buy_amount = min(available, amount_units)
        if buy_amount <= 0:
            raise RuntimeError("No USDC balance available to buy ETH")
        return SwapIntent(
            token_in=self.config.usdc_token_address,
            token_out=self.config.native_token_address,
            amount_in_units=buy_amount,
            slippage_bps=self.config.slippage_bps,
            chain_id=self.config.sepolia_chain_id,
            swapper=self.wallet.address,
        )
