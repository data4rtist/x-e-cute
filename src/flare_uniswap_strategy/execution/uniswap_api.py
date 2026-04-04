from __future__ import annotations

import time
from typing import Any

import requests

from flare_uniswap_strategy.config import AppConfig, NATIVE_TOKEN_ADDRESS
from flare_uniswap_strategy.models import (
    ApprovalPayload,
    QuotePayload,
    SwapIntent,
    SwapPayload,
    TxRequest,
)

FORCED_UNISWAP_PROTOCOLS = ["V3"]


def _to_int(value: Any, default: int = 0) -> int:
    if value in (None, ""):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.startswith("0x"):
        return int(value, 16)
    return int(value)


class UniswapApiError(RuntimeError):
    """Raised when the Uniswap Trading API returns an unexpected response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        response_text: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response_text = response_text


class UniswapApiClient:
    def __init__(self, base_url: str, api_key: str | None, timeout_s: int = 30) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.session = requests.Session()

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise UniswapApiError("UNISWAP_API_KEY is required for live swap requests")
        return {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            # This bot uses explicit approval transactions instead of Permit2 signatures.
            "x-permit2-disabled": "true",
            "x-universal-router-version": "2.0",
        }

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self.session.post(
            f"{self.base_url}/{path.lstrip('/')}",
            json=payload,
            headers=self._headers(),
            timeout=self.timeout_s,
        )
        if response.status_code >= 400:
            raise UniswapApiError(
                f"Uniswap API {path} failed with {response.status_code}: {response.text[:400]}",
                status_code=response.status_code,
                response_text=response.text[:4000],
            )
        data = response.json()
        if not isinstance(data, dict):
            raise UniswapApiError(f"Uniswap API {path} returned non-object JSON")
        return data

    def check_approval(self, intent: SwapIntent) -> ApprovalPayload:
        if intent.token_in.lower() == NATIVE_TOKEN_ADDRESS.lower():
            return ApprovalPayload(approval_required=False, tx_request=None, raw_response={})

        payload = {
            "chainId": intent.chain_id,
            "token": intent.token_in,
            "amount": str(intent.amount_in_units),
            "walletAddress": intent.swapper,
        }
        response = self._post("/check_approval", payload)
        tx = response.get("approvalTransaction") or response.get("approval")
        if not isinstance(tx, dict):
            return ApprovalPayload(approval_required=False, tx_request=None, raw_response=response)
        return ApprovalPayload(
            approval_required=True,
            tx_request=_parse_tx_request(tx),
            raw_response=response,
        )

    def quote(self, intent: SwapIntent) -> QuotePayload:
        payload = {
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
            "protocols": FORCED_UNISWAP_PROTOCOLS,
            "urgency": "urgent",
        }
        response = self._post("/quote", payload)
        quote = response.get("quote")
        if not isinstance(quote, dict):
            raise UniswapApiError("Quote response missing quote object")

        amount_out_units = _extract_amount_out(quote)
        min_amount_out_units = _extract_min_amount_out(quote, amount_out_units)
        request_id = response.get("requestId") or quote.get("quoteId") or f"quote-{int(time.time())}"
        return QuotePayload(
            request_id=request_id,
            raw_quote=quote,
            raw_response=response,
            amount_in_units=intent.amount_in_units,
            amount_out_units=amount_out_units,
            min_amount_out_units=min_amount_out_units,
            route_type=str(response.get("routing", "CLASSIC")),
            tx_failure_reasons=_extract_tx_failure_reasons(quote),
        )

    def swap(self, intent: SwapIntent, quote: QuotePayload) -> SwapPayload:
        payload = {
            "quote": quote.raw_quote,
            "urgency": "urgent",
            "refreshGasPrice": True,
            "simulateTransaction": True,
            "deadline": int(time.time()) + 600,
        }
        response = self._post("/swap", payload)
        swap = response.get("swap")
        if not isinstance(swap, dict):
            raise UniswapApiError("Swap response missing swap object")
        return SwapPayload(
            tx_request=_parse_tx_request(swap),
            raw_response=response,
        )


def build_uniswap_client(config: AppConfig) -> UniswapApiClient:
    if not config.uniswap_api_key:
        raise UniswapApiError("UNISWAP_API_KEY is required")
    return UniswapApiClient(
        config.uniswap_api_base_url,
        config.uniswap_api_key,
        timeout_s=config.quote_timeout_s,
    )


def _extract_amount_out(quote: dict[str, Any]) -> int:
    if quote.get("output") and isinstance(quote["output"], dict):
        return _to_int(quote["output"].get("amount"))
    outputs = quote.get("outputs") or quote.get("aggregatedOutputs") or []
    if outputs:
        output = outputs[0]
        if isinstance(output, dict):
            return _to_int(output.get("amount") or output.get("startAmount") or output.get("endAmount"))
    return 0


def _extract_min_amount_out(quote: dict[str, Any], default: int) -> int:
    outputs = quote.get("aggregatedOutputs") or quote.get("outputs") or []
    if outputs:
        output = outputs[0]
        if isinstance(output, dict):
            min_amount = output.get("minAmount")
            if min_amount not in (None, ""):
                return _to_int(min_amount)
    return default


def _extract_tx_failure_reasons(quote: dict[str, Any]) -> list[str]:
    reasons = quote.get("txFailureReasons") or []
    if not isinstance(reasons, list):
        return []
    return [str(reason) for reason in reasons if reason not in (None, "")]


def _parse_tx_request(raw_tx: dict[str, Any]) -> TxRequest:
    return TxRequest(
        to=raw_tx["to"],
        data=raw_tx.get("data", "0x"),
        value=_to_int(raw_tx.get("value"), 0),
        gas=_to_int(raw_tx.get("gasLimit") or raw_tx.get("gas"), 0) or None,
        max_fee_per_gas=_to_int(raw_tx.get("maxFeePerGas"), 0) or None,
        max_priority_fee_per_gas=_to_int(raw_tx.get("maxPriorityFeePerGas"), 0) or None,
    )
