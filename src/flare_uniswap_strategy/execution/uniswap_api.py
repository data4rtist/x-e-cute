from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import requests
from web3 import Web3

from flare_uniswap_strategy.config import AppConfig, NATIVE_TOKEN_ADDRESS
from flare_uniswap_strategy.models import (
    ApprovalPayload,
    QuotePayload,
    SwapIntent,
    SwapPayload,
    TxRequest,
)


MIN_SQRT_PRICE = 4295128739
MAX_SQRT_PRICE = 1461446703485210103287273052203988822378723970342
MAX_APPROVAL_AMOUNT = (1 << 256) - 1
V4_DISCOVERY_LOOKBACK_BLOCKS = 1_500_000
V4_DISCOVERY_BLOCK_STEP = 50_000


V4_QUOTER_ABI = [
    {
        "inputs": [
            {
                "components": [
                    {
                        "components": [
                            {"internalType": "address", "name": "currency0", "type": "address"},
                            {"internalType": "address", "name": "currency1", "type": "address"},
                            {"internalType": "uint24", "name": "fee", "type": "uint24"},
                            {"internalType": "int24", "name": "tickSpacing", "type": "int24"},
                            {"internalType": "address", "name": "hooks", "type": "address"},
                        ],
                        "internalType": "struct PoolKey",
                        "name": "poolKey",
                        "type": "tuple",
                    },
                    {"internalType": "bool", "name": "zeroForOne", "type": "bool"},
                    {"internalType": "uint128", "name": "exactAmount", "type": "uint128"},
                    {"internalType": "bytes", "name": "hookData", "type": "bytes"},
                ],
                "internalType": "struct IV4Quoter.QuoteExactSingleParams",
                "name": "params",
                "type": "tuple",
            }
        ],
        "name": "quoteExactInputSingle",
        "outputs": [
            {"internalType": "uint256", "name": "amountOut", "type": "uint256"},
            {"internalType": "uint256", "name": "gasEstimate", "type": "uint256"},
        ],
        "stateMutability": "nonpayable",
        "type": "function",
    }
]


POOL_SWAP_TEST_ABI = [
    {
        "inputs": [
            {
                "components": [
                    {"internalType": "address", "name": "currency0", "type": "address"},
                    {"internalType": "address", "name": "currency1", "type": "address"},
                    {"internalType": "uint24", "name": "fee", "type": "uint24"},
                    {"internalType": "int24", "name": "tickSpacing", "type": "int24"},
                    {"internalType": "address", "name": "hooks", "type": "address"},
                ],
                "internalType": "struct PoolKey",
                "name": "key",
                "type": "tuple",
            },
            {
                "components": [
                    {"internalType": "bool", "name": "zeroForOne", "type": "bool"},
                    {"internalType": "int256", "name": "amountSpecified", "type": "int256"},
                    {"internalType": "uint160", "name": "sqrtPriceLimitX96", "type": "uint160"},
                ],
                "internalType": "struct SwapParams",
                "name": "params",
                "type": "tuple",
            },
            {
                "components": [
                    {"internalType": "bool", "name": "takeClaims", "type": "bool"},
                    {"internalType": "bool", "name": "settleUsingBurn", "type": "bool"},
                ],
                "internalType": "struct PoolSwapTest.TestSettings",
                "name": "testSettings",
                "type": "tuple",
            },
            {"internalType": "bytes", "name": "hookData", "type": "bytes"},
        ],
        "name": "swap",
        "outputs": [{"internalType": "int256", "name": "delta", "type": "int256"}],
        "stateMutability": "payable",
        "type": "function",
    }
]


ERC20_ALLOWANCE_ABI = [
    {
        "constant": True,
        "inputs": [
            {"name": "_owner", "type": "address"},
            {"name": "_spender", "type": "address"},
        ],
        "name": "allowance",
        "outputs": [{"name": "remaining", "type": "uint256"}],
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "_spender", "type": "address"},
            {"name": "_value", "type": "uint256"},
        ],
        "name": "approve",
        "outputs": [{"name": "", "type": "bool"}],
        "type": "function",
    },
]


POOL_MANAGER_INIT_EVENT_ABI = [
    {
        "anonymous": False,
        "inputs": [
            {"indexed": True, "internalType": "bytes32", "name": "id", "type": "bytes32"},
            {"indexed": True, "internalType": "address", "name": "currency0", "type": "address"},
            {"indexed": True, "internalType": "address", "name": "currency1", "type": "address"},
            {"indexed": False, "internalType": "uint24", "name": "fee", "type": "uint24"},
            {"indexed": False, "internalType": "int24", "name": "tickSpacing", "type": "int24"},
            {"indexed": False, "internalType": "address", "name": "hooks", "type": "address"},
            {"indexed": False, "internalType": "uint160", "name": "sqrtPriceX96", "type": "uint160"},
            {"indexed": False, "internalType": "int24", "name": "tick", "type": "int24"},
        ],
        "name": "Initialize",
        "type": "event",
    }
]


def _to_int(value: Any, default: int = 0) -> int:
    if value in (None, ""):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.startswith("0x"):
        return int(value, 16)
    return int(value)


class UniswapApiError(RuntimeError):
    """Raised when a Uniswap execution backend returns an unexpected response."""


@dataclass(frozen=True, slots=True)
class V4PoolKey:
    currency0: str
    currency1: str
    fee: int
    tick_spacing: int
    hooks: str

    def to_contract_dict(self) -> dict[str, Any]:
        return {
            "currency0": Web3.to_checksum_address(self.currency0),
            "currency1": Web3.to_checksum_address(self.currency1),
            "fee": int(self.fee),
            "tickSpacing": int(self.tick_spacing),
            "hooks": Web3.to_checksum_address(self.hooks),
        }

    def to_contract_tuple(self) -> tuple[Any, ...]:
        return (
            Web3.to_checksum_address(self.currency0),
            Web3.to_checksum_address(self.currency1),
            int(self.fee),
            int(self.tick_spacing),
            Web3.to_checksum_address(self.hooks),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency0": self.currency0,
            "currency1": self.currency1,
            "fee": self.fee,
            "tickSpacing": self.tick_spacing,
            "hooks": self.hooks,
        }

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> V4PoolKey:
        return cls(
            currency0=str(payload["currency0"]),
            currency1=str(payload["currency1"]),
            fee=int(payload["fee"]),
            tick_spacing=int(payload["tickSpacing"]),
            hooks=str(payload["hooks"]),
        )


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
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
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
                f"Uniswap API {path} failed with {response.status_code}: {response.text[:400]}"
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
        approval = response.get("approval")
        tx = response.get("approvalTransaction")
        if approval and not tx:
            return ApprovalPayload(approval_required=False, tx_request=None, raw_response=response)
        if not tx:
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
            "protocols": ["V2", "V3", "V4"],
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
        )

    def swap(self, intent: SwapIntent, quote: QuotePayload) -> SwapPayload:
        payload = {
            "quote": quote.raw_quote,
            "urgency": "urgent",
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


class UniswapV4Client:
    def __init__(
        self,
        rpc_url: str,
        native_token_address: str,
        usdc_token_address: str,
        quoter_address: str,
        pool_manager_address: str,
        pool_swap_test_address: str,
        default_pool_key: V4PoolKey,
        timeout_s: int = 30,
    ) -> None:
        self.native_token_address = native_token_address
        self.usdc_token_address = usdc_token_address
        self.quoter_address = Web3.to_checksum_address(quoter_address)
        self.pool_manager_address = Web3.to_checksum_address(pool_manager_address)
        self.pool_swap_test_address = Web3.to_checksum_address(pool_swap_test_address)
        self.default_pool_key = default_pool_key
        self.active_pool_key = default_pool_key
        self.discovered_pool_keys: list[V4PoolKey] | None = None

        self.w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": timeout_s}))
        self.quote_contract = self.w3.eth.contract(address=self.quoter_address, abi=V4_QUOTER_ABI)
        self.pool_swap_test_contract = self.w3.eth.contract(
            address=self.pool_swap_test_address,
            abi=POOL_SWAP_TEST_ABI,
        )
        self.pool_manager_contract = self.w3.eth.contract(
            address=self.pool_manager_address,
            abi=POOL_MANAGER_INIT_EVENT_ABI,
        )

    def check_approval(self, intent: SwapIntent) -> ApprovalPayload:
        self._assert_supported_pair(intent)
        if self._is_native(intent.token_in):
            return ApprovalPayload(approval_required=False, tx_request=None, raw_response={})

        allowance = self._allowance(intent.token_in, intent.swapper, self.pool_swap_test_address)
        if allowance >= intent.amount_in_units:
            return ApprovalPayload(
                approval_required=False,
                tx_request=None,
                raw_response={
                    "allowance": allowance,
                    "spender": self.pool_swap_test_address,
                },
            )

        tx_request = TxRequest(
            to=Web3.to_checksum_address(intent.token_in),
            data=self._encode_approve_data(intent.token_in, self.pool_swap_test_address, MAX_APPROVAL_AMOUNT),
            value=0,
        )
        return ApprovalPayload(
            approval_required=True,
            tx_request=tx_request,
            raw_response={
                "allowance": allowance,
                "spender": self.pool_swap_test_address,
                "approveAmount": MAX_APPROVAL_AMOUNT,
            },
        )

    def quote(self, intent: SwapIntent) -> QuotePayload:
        self._assert_supported_pair(intent)

        errors: list[str] = []
        for pool_key in self._candidate_pool_keys():
            try:
                amount_out_units, gas_estimate = self._quote_pool(intent, pool_key)
            except Exception as exc:  # pragma: no cover - exercised indirectly in live fallback
                errors.append(f"{pool_key.to_dict()} -> {exc}")
                continue
            if amount_out_units <= 0:
                errors.append(f"{pool_key.to_dict()} -> quote amount out was 0")
                continue

            self.active_pool_key = pool_key
            min_amount_out_units = self._apply_slippage(amount_out_units, intent.slippage_bps)
            return QuotePayload(
                request_id=f"v4-{int(time.time())}",
                raw_quote={
                    "poolKey": pool_key.to_dict(),
                    "zeroForOne": self._zero_for_one(intent, pool_key),
                    "backend": "v4_pool_swap_test",
                },
                raw_response={
                    "poolKey": pool_key.to_dict(),
                    "gasEstimate": gas_estimate,
                    "backend": "v4_pool_swap_test",
                },
                amount_in_units=intent.amount_in_units,
                amount_out_units=amount_out_units,
                min_amount_out_units=min_amount_out_units,
                route_type="V4_SINGLE_POOL",
            )

        raise UniswapApiError(
            "No Sepolia v4 ETH/USDC pool produced a quote. "
            + "; ".join(errors[:5])
        )

    def swap(self, intent: SwapIntent, quote: QuotePayload) -> SwapPayload:
        self._assert_supported_pair(intent)
        pool_payload = quote.raw_response.get("poolKey")
        pool_key = (
            V4PoolKey.from_mapping(pool_payload)
            if isinstance(pool_payload, dict)
            else self.active_pool_key
        )
        zero_for_one = self._zero_for_one(intent, pool_key)
        tx_request = TxRequest(
            to=self.pool_swap_test_address,
            data=self._encode_swap_data(intent, pool_key, zero_for_one),
            value=intent.amount_in_units if self._is_native(intent.token_in) else 0,
        )
        return SwapPayload(
            tx_request=tx_request,
            raw_response={
                "poolKey": pool_key.to_dict(),
                "zeroForOne": zero_for_one,
                "backend": "v4_pool_swap_test",
            },
        )

    def _allowance(self, token_address: str, owner: str, spender: str) -> int:
        token = self.w3.eth.contract(
            address=Web3.to_checksum_address(token_address),
            abi=ERC20_ALLOWANCE_ABI,
        )
        return int(
            token.functions.allowance(
                Web3.to_checksum_address(owner),
                Web3.to_checksum_address(spender),
            ).call()
        )

    def _encode_approve_data(self, token_address: str, spender: str, amount: int) -> str:
        token = self.w3.eth.contract(
            address=Web3.to_checksum_address(token_address),
            abi=ERC20_ALLOWANCE_ABI,
        )
        return token.functions.approve(
            Web3.to_checksum_address(spender),
            int(amount),
        )._encode_transaction_data()

    def _encode_swap_data(self, intent: SwapIntent, pool_key: V4PoolKey, zero_for_one: bool) -> str:
        swap_params = (
            zero_for_one,
            -int(intent.amount_in_units),
            self._sqrt_price_limit(zero_for_one),
        )
        settings = (False, False)
        return self.pool_swap_test_contract.functions.swap(
            pool_key.to_contract_tuple(),
            swap_params,
            settings,
            b"",
        )._encode_transaction_data()

    def _quote_pool(self, intent: SwapIntent, pool_key: V4PoolKey) -> tuple[int, int]:
        params = {
            "poolKey": pool_key.to_contract_dict(),
            "zeroForOne": self._zero_for_one(intent, pool_key),
            "exactAmount": int(intent.amount_in_units),
            "hookData": b"",
        }
        amount_out, gas_estimate = self.quote_contract.functions.quoteExactInputSingle(params).call()
        return int(amount_out), int(gas_estimate)

    def _candidate_pool_keys(self) -> list[V4PoolKey]:
        result: list[V4PoolKey] = []
        seen: set[V4PoolKey] = set()
        for candidate in [self.active_pool_key, self.default_pool_key, *self._discover_pool_keys()]:
            if candidate in seen:
                continue
            seen.add(candidate)
            result.append(candidate)
        return result

    def _discover_pool_keys(self) -> list[V4PoolKey]:
        if self.discovered_pool_keys is not None:
            return self.discovered_pool_keys

        latest_block = self.w3.eth.block_number
        from_block = max(0, latest_block - V4_DISCOVERY_LOOKBACK_BLOCKS)
        discovered: list[V4PoolKey] = []
        seen: set[V4PoolKey] = set()

        event = self.pool_manager_contract.events.Initialize()
        for start_block in range(from_block, latest_block + 1, V4_DISCOVERY_BLOCK_STEP):
            end_block = min(start_block + V4_DISCOVERY_BLOCK_STEP - 1, latest_block)
            logs = event.get_logs(from_block=start_block, to_block=end_block)
            for log in logs:
                args = log["args"]
                currencies = {
                    args["currency0"].lower(),
                    args["currency1"].lower(),
                }
                expected = {
                    self.native_token_address.lower(),
                    self.usdc_token_address.lower(),
                }
                if currencies != expected:
                    continue

                pool_key = V4PoolKey(
                    currency0=str(args["currency0"]),
                    currency1=str(args["currency1"]),
                    fee=int(args["fee"]),
                    tick_spacing=int(args["tickSpacing"]),
                    hooks=str(args["hooks"]),
                )
                if pool_key in seen:
                    continue
                seen.add(pool_key)
                discovered.append(pool_key)

        self.discovered_pool_keys = discovered
        return discovered

    def _sqrt_price_limit(self, zero_for_one: bool) -> int:
        if zero_for_one:
            return MIN_SQRT_PRICE + 1
        return MAX_SQRT_PRICE - 1

    def _zero_for_one(self, intent: SwapIntent, pool_key: V4PoolKey) -> bool:
        token_in = intent.token_in.lower()
        token_out = intent.token_out.lower()
        if token_in == pool_key.currency0.lower() and token_out == pool_key.currency1.lower():
            return True
        if token_in == pool_key.currency1.lower() and token_out == pool_key.currency0.lower():
            return False
        raise UniswapApiError(
            f"Intent {intent.token_in}->{intent.token_out} does not match pool {pool_key.to_dict()}"
        )

    def _assert_supported_pair(self, intent: SwapIntent) -> None:
        pair = {intent.token_in.lower(), intent.token_out.lower()}
        expected = {self.native_token_address.lower(), self.usdc_token_address.lower()}
        if pair != expected:
            raise UniswapApiError(
                "Onchain backend only supports the native ETH/USDC Sepolia pair"
            )

    def _is_native(self, token_address: str) -> bool:
        return token_address.lower() == self.native_token_address.lower()

    def _apply_slippage(self, amount_out_units: int, slippage_bps: int) -> int:
        remaining_bps = max(0, 10_000 - slippage_bps)
        return (amount_out_units * remaining_bps) // 10_000


def build_uniswap_client(config: AppConfig):
    backend = (config.execution_backend or "auto").lower()
    if backend not in {"auto", "api", "onchain", "v4"}:
        raise ValueError(f"Unsupported EXECUTION_BACKEND: {config.execution_backend}")

    if backend == "api" and not config.uniswap_api_key:
        raise UniswapApiError("EXECUTION_BACKEND=api requires UNISWAP_API_KEY")

    if backend == "api" or (backend == "auto" and config.uniswap_api_key):
        return UniswapApiClient(
            config.uniswap_api_base_url,
            config.uniswap_api_key,
            timeout_s=config.quote_timeout_s,
        )

    return UniswapV4Client(
        rpc_url=config.sepolia_rpc_url,
        native_token_address=config.native_token_address,
        usdc_token_address=config.usdc_token_address,
        quoter_address=config.sepolia_v4_quoter,
        pool_manager_address=config.sepolia_v4_pool_manager,
        pool_swap_test_address=config.sepolia_v4_pool_swap_test,
        default_pool_key=V4PoolKey(
            currency0=config.native_token_address,
            currency1=config.usdc_token_address,
            fee=config.sepolia_eth_usdc_pool_fee,
            tick_spacing=config.sepolia_eth_usdc_pool_tick_spacing,
            hooks=config.sepolia_eth_usdc_pool_hooks,
        ),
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


def _parse_tx_request(raw_tx: dict[str, Any]) -> TxRequest:
    return TxRequest(
        to=raw_tx["to"],
        data=raw_tx.get("data", "0x"),
        value=_to_int(raw_tx.get("value"), 0),
        gas=_to_int(raw_tx.get("gasLimit") or raw_tx.get("gas"), 0) or None,
        max_fee_per_gas=_to_int(raw_tx.get("maxFeePerGas"), 0) or None,
        max_priority_fee_per_gas=_to_int(raw_tx.get("maxPriorityFeePerGas"), 0) or None,
    )
