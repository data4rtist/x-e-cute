from __future__ import annotations

import time
from typing import Any

from eth_account import Account
from web3 import Web3
from web3.exceptions import TransactionNotFound

from flare_uniswap_strategy.models import ReceiptResult, TxRequest


ERC20_ABI = [
    {
        "constant": True,
        "inputs": [{"name": "_owner", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "balance", "type": "uint256"}],
        "type": "function",
    },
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
]


def _coerce_int(value: Any) -> int:
    if value in (None, ""):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.startswith("0x"):
        return int(value, 16)
    return int(value)


class SepoliaWallet:
    def __init__(self, rpc_url: str, private_key: str, chain_id: int) -> None:
        self.w3 = Web3(Web3.HTTPProvider(rpc_url))
        self.account = Account.from_key(private_key)
        self.chain_id = chain_id

    @property
    def address(self) -> str:
        return self.account.address

    def send_transaction(self, tx_request: TxRequest) -> str:
        tx: dict[str, Any] = {
            "from": self.address,
            "to": Web3.to_checksum_address(tx_request.to),
            "data": tx_request.data or "0x",
            "value": int(tx_request.value),
            "chainId": self.chain_id,
            "nonce": self.w3.eth.get_transaction_count(self.address, "pending"),
        }

        if tx_request.gas is not None:
            tx["gas"] = tx_request.gas
        else:
            tx["gas"] = self.w3.eth.estimate_gas(tx)

        max_priority_fee_per_gas = tx_request.max_priority_fee_per_gas
        if max_priority_fee_per_gas is None:
            try:
                max_priority_fee_per_gas = int(self.w3.eth.max_priority_fee)
            except Exception:
                max_priority_fee_per_gas = self.w3.to_wei(2, "gwei")

        max_fee_per_gas = tx_request.max_fee_per_gas
        if max_fee_per_gas is None:
            latest_block = self.w3.eth.get_block("latest")
            base_fee = int(latest_block.get("baseFeePerGas", 0))
            max_fee_per_gas = max_priority_fee_per_gas + (2 * base_fee)

        tx["maxPriorityFeePerGas"] = int(max_priority_fee_per_gas)
        tx["maxFeePerGas"] = int(max_fee_per_gas)

        signed = self.account.sign_transaction(tx)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        return tx_hash.hex()

    def wait_for_receipt(self, tx_hash: str, timeout_s: int) -> ReceiptResult:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                receipt = self.w3.eth.get_transaction_receipt(tx_hash)
            except TransactionNotFound:
                time.sleep(3)
                continue
            status = bool(receipt.get("status", 0))
            return ReceiptResult(
                tx_hash=tx_hash,
                success=status,
                block_number=receipt.get("blockNumber"),
                gas_used=receipt.get("gasUsed"),
                raw_receipt=dict(receipt),
            )
        raise TimeoutError(f"Timed out waiting for receipt {tx_hash}")

    def native_balance_wei(self) -> int:
        return int(self.w3.eth.get_balance(self.address))

    def erc20_balance(self, token_address: str) -> int:
        token = self.w3.eth.contract(address=Web3.to_checksum_address(token_address), abi=ERC20_ABI)
        return int(token.functions.balanceOf(self.address).call())

    def erc20_allowance(self, token_address: str, spender: str) -> int:
        token = self.w3.eth.contract(address=Web3.to_checksum_address(token_address), abi=ERC20_ABI)
        return int(token.functions.allowance(self.address, Web3.to_checksum_address(spender)).call())

