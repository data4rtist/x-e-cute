# System Implementation Specification

Status: Draft for implementation  
Scope: Hackathon PoC

## 1. Goal

Build the system in phases.

Phase 0a is not a trading system. It is a TEE runtime proof:

- run inside a Flare FCC extension
- start a long-lived process inside the TEE runtime
- emit heartbeat logs or journal entries

Phase 0b is a standalone execution proof:

- execute one hardcoded `0.001 ETH -> USDC` swap on Ethereum Sepolia through the Uniswap Trading API
- write the result and terminate

Phase 1 combines those pieces:

- run the same hardcoded swap loop from inside the FCC runtime
- retry until one swap confirms successfully, then terminate

Only after that path works do we add data-driven strategy behavior.

## 2. Delivery Phases

### Phase 0a: TEE runtime bring-up

Deliver the minimum system that proves we can run a long-lived process inside FCC.

Included:

- local Docker build for the FCC extension
- tunnel exposure for the extension endpoint
- extension registration on Coston2
- TEE machine registration/testing on Coston2
- FCC runtime boot
- minimal worker or heartbeat loop
- local logging and JSONL heartbeat journal
- clean process shutdown

Explicitly excluded:

- Uniswap integration
- Sepolia wallet use
- any trade execution
- FTSOv2 integration
- bar building
- strategy engine
- Flare-side reporting

### Phase 0b: standalone swap proof

Deliver the minimum execution system without FCC in the loop.

Included:

- one hardcoded `0.001 ETH -> USDC` swap
- Uniswap `/quote` and `/swap`
- Sepolia signing, broadcast, and receipt wait
- local logging and JSONL execution journal
- terminate after one execution attempt completes

Explicitly excluded:

- FCC runtime dependency
- ERC-20 approval flow
- FTSOv2 integration
- bar building
- strategy engine
- dynamic position sizing
- Flare-side reporting
- retry loop inside TEE

### Phase 1: integrated TEE swap loop

Combine Phase 0a and Phase 0b into one FCC-hosted flow.

Included:

- FCC runtime boot
- long-lived worker loop
- one hardcoded `0.001 ETH -> USDC` swap
- reuse of the standalone execution service from Phase 0b
- retry until one swap confirms successfully
- terminate after first confirmed successful swap

Explicitly excluded:

- ERC-20 approval flow
- FTSOv2 integration
- bar building
- strategy engine
- dynamic position sizing
- Flare-side reporting
- HTTP control plane beyond basic process health if needed

### Phase 2: strategy input layer

After Phase 1 works, add:

- FTSOv2 ETH price reads as the raw observation source
- framework-built bar aggregation on closed intervals
- historical warmup before live strategy evaluation starts
- strategy evaluation only on closed bars
- one built-in ETH/USDC breakout strategy
- signal-to-swap translation
- minimal pause/resume and status surfaces

### Phase 3: optional reporting and operator controls

Optional after live execution is stable:

- Coston2 reporting contract integration
- optional FDC `IEVMTransaction` verification flow
- richer health/status endpoints
- config update controls
- emergency stop controls
- diagnostics endpoints

## 3. Package Layout

```text
src/flare_uniswap_strategy/
  config.py
  models.py
  cli.py
  runtime/smoke.py
  runtime/worker.py
  runtime/state.py
  execution/uniswap_api.py
  execution/wallet.py
  execution/service.py
  reporting/journal.py
  data/ftso.py                # phase 2
  data/bars.py                # phase 2
  strategies/base.py          # phase 2
  strategies/breakout.py      # phase 2
  control/api.py              # phase 2
  reporting/flare_reporter.py # phase 3
```

## 4. Shared Components

| Module | Responsibility | Main interface |
| --- | --- | --- |
| `config.py` | Load env/runtime config | `load_config() -> AppConfig` |
| `models.py` | Shared runtime and execution models | `SwapIntent`, `ExecutionResult`, `RuntimeState` |
| `runtime/smoke.py` | Minimal FCC heartbeat loop for Phase 0a | `run_smoke_loop()` |
| `runtime/worker.py` | Loop until one swap succeeds or attempts are exhausted | `run_forever()` |
| `runtime/state.py` | Track attempts, last tx, terminal status | `RuntimeState` |
| `execution/uniswap_api.py` | Call `/quote` and `/swap` for the hardcoded ETH-to-USDC path | `quote()`, `swap()` |
| `execution/wallet.py` | Sign/send txs and wait for receipts on Sepolia | `send_transaction()`, `wait_for_receipt()` |
| `execution/service.py` | Build and execute the hardcoded Phase 0 swap end to end | `execute_phase0_swap() -> ExecutionResult` |
| `reporting/journal.py` | Append JSONL events and trade results | `append(event)` |
| `cli.py` | Start smoke loop, one-shot swap, or integrated loop | `smoke`, `swap-once`, `run`, `dry-run`, `show-config` |

## 5. Core Models

```python
class AppConfig(BaseSettings):
    sepolia_rpc_url: str
    uniswap_api_key: str
    wallet_private_key: str
    usdc_token_address: str
    slippage_bps: int
    quote_timeout_s: int
    receipt_timeout_s: int
    retry_interval_s: int
    max_attempts: int
    journal_path: str
```

FCC/Coston2 registration settings stay in the Phase 0a runbook and starter tooling, not in the Python runtime config.

```python
@dataclass
class SwapIntent:
    token_in: str
    token_out: str
    amount_in_units: int
    slippage_bps: int

@dataclass
class QuotePayload:
    quote_id: str
    route_type: str
    amount_in_units: int
    min_amount_out_units: int

@dataclass
class TxRequest:
    to: str
    data: str
    value: int
    gas: int | None = None
    max_fee_per_gas: int | None = None
    max_priority_fee_per_gas: int | None = None

@dataclass
class SwapPayload:
    tx: TxRequest

@dataclass
class ReceiptResult:
    tx_hash: str
    success: bool

@dataclass
class ExecutionResult:
    tx_hash: str | None
    receipt_status: Literal["confirmed", "failed", "timeout"]
    amount_in_units: int
    amount_out_units: int | None
    error: str | None = None

@dataclass
class RuntimeState:
    phase: Literal["tee_smoke", "swap_once", "integrated_execution", "strategy_live"]
    attempts: int
    status: Literal["idle", "running", "attempting_swap", "waiting_receipt", "succeeded", "failed", "terminated"]
    last_tx_hash: str | None
    last_error: str | None
```

`RuntimeState` is intentionally minimal for Phases 0a, 0b, and 1. Phase 2 can extend it with market and strategy state.

## 6. Amount and Unit Rules

- For Phase 0b and Phase 1, the swap parameters are hardcoded in code:
  native ETH -> USDC, amount `0.001 ETH`.
- ETH -> USDC is used in early phases because native ETH input avoids ERC-20 approval complexity while proving live Uniswap execution.
- `execution/service.py` owns conversion of `0.001 ETH` into wei.
- All execution-facing models use integer base units.
- Native ETH should be represented using the Uniswap-supported native token address convention selected for Sepolia.
- `journal_path` is required so journal writes are deterministic inside local and FCC runs.
- ERC-20 approval handling is intentionally deferred until a later phase that needs non-native token inputs.

## 7. Interface Contracts

```python
class UniswapClient(Protocol):
    def quote(self, intent: SwapIntent) -> QuotePayload: ...
    def swap(self, intent: SwapIntent, quote: QuotePayload) -> SwapPayload: ...

class Wallet(Protocol):
    def address(self) -> str: ...
    def send_transaction(self, tx: TxRequest) -> str: ...
    def wait_for_receipt(self, tx_hash: str, timeout_s: int) -> ReceiptResult: ...

class ExecutionService(Protocol):
    def execute_phase0_swap(self) -> ExecutionResult: ...

class Journal(Protocol):
    def append(self, event: dict) -> None: ...
```

`execution/service.py` owns:

- construction of the hardcoded Phase 0/1 `SwapIntent`
- unit conversion
- nonce-safe send flow
- receipt wait and result mapping

## 8. Phase Flows

### Phase 0a flow

1. Start the FCC extension runtime.
2. Start the smoke loop inside the runtime.
3. Write startup and heartbeat events.
4. Keep the process alive until stopped.

### Phase 0b flow

1. Load config.
2. Build the hardcoded `0.001 ETH -> USDC` `SwapIntent`.
3. Request a quote and swap payload from Uniswap.
4. Sign and broadcast on Sepolia.
5. Wait for receipt.
6. Write the result and exit. A timeout is terminal in Phase 0b and requires operator inspection.

### Phase 1 flow

1. Start the FCC extension runtime.
2. Start the worker inside the runtime.
3. Increment attempt counter.
4. Call the shared Phase 0b execution service.
5. If the swap confirms successfully, write a terminal success record and exit.
6. If it fails or times out, write the error, sleep, and retry until `max_attempts`.

The loop must never place a second trade after a confirmed success.

Retry policy for the PoC:

- Phase 1 retries only when no confirmed success has been observed.
- Pre-broadcast errors and explicit failed receipts are retryable.
- Receipt timeouts are also retryable in Phase 1, with the risk of duplicate economic attempts acceptable for the PoC if a timed-out tx later lands.
- Nonce/balance reconciliation after timeout is out of scope for Doc 2 and handled by operator inspection during the hackathon.

## 9. CLI Surface

Phase 0a command:

- `smoke`: start the FCC heartbeat loop

Phase 0b commands:

- `swap-once`: execute one hardcoded swap attempt
- `dry-run`: build intent and call Uniswap quote flow without broadcasting

Phase 1 command:

- `run`: start the retry loop

General command:

- `show-config`: print resolved non-secret config

`dry-run` may write a journal event, but it never broadcasts. If quote acquisition fails, it exits with an error.

Phase 2 can add minimal `status`, `pause`, and `resume`.

Richer operator controls such as config updates, emergency controls, and diagnostics are explicitly deferred to optional Phase 3.

## 10. Persistence Model

For Phases 0a, 0b, and 1, use one append-only JSONL file for:

- worker start
- heartbeat
- each attempt
- quote received
- tx submitted
- receipt result
- terminal success or terminal failure

Phase 2 may introduce a structured local state store if needed for bar or strategy-state recovery.

## 11. State Machine

Phase 0a:

`idle -> running -> terminated`

Phase 0b:

Success path:

`idle -> attempting_swap -> waiting_receipt -> succeeded -> terminated`

Failure path:

`idle -> attempting_swap -> waiting_receipt -> failed -> terminated`

Phase 1 success path:

`idle -> attempting_swap -> waiting_receipt -> succeeded -> terminated`

Failure path:

`attempting_swap -> failed -> attempting_swap`

Timeout path:

`waiting_receipt -> failed -> attempting_swap`

If `max_attempts` is reached:

`failed -> terminated`

## 12. Testing Scope

Phase 0a tests:

- smoke loop starts and stays alive
- heartbeat events are written
- clean shutdown works

Phase 0b tests:

- hardcoded `0.001 ETH` amount is converted to wei correctly
- quote/swap response mapping
- receipt timeout handling
- one-shot execution writes the terminal journal record

Phase 1 tests:

- retry loop terminates after first confirmed success
- no second swap is attempted after success
- JSONL journal entries for each state transition

Phase 2 tests:

- bar construction
- breakout signal generation
- signal-to-intent translation

Module-to-test mapping:

- `execution/uniswap_api.py`: mocked quote/swap response mapping tests
- `execution/wallet.py`: broadcast, receipt, and timeout tests
- `execution/service.py`: one-shot execution orchestration tests
- `runtime/worker.py`: retry and termination tests
- `reporting/journal.py`: append and write-format tests

## 13. Integration Checklist

Phase 0a:

- Docker image builds successfully
- tunnel exposes the extension endpoint
- extension registration on Coston2 succeeds
- TEE machine registration/testing on Coston2 succeeds
- FCC extension boots locally
- smoke loop starts inside the extension
- heartbeat is visible in logs or journal
- process remains alive until stopped

Phase 0b:

- Uniswap API key is loaded correctly
- Sepolia wallet is funded
- quote request succeeds
- signed transaction is broadcast successfully
- confirmed receipt is observed
- process terminates after recording the result

Phase 1:

- worker loop starts inside the extension
- the shared swap execution service is called from inside FCC
- retries occur after failed attempts
- confirmed receipt is observed from an FCC-hosted run
- process terminates after success

Phase 2:

- FTSOv2 ETH price read succeeds
- closed-bar generation is stable
- strategy signals produce valid swap intents

Optional Phase 3:

- Coston2 reporting path works
- optional FDC verification path works
- richer operator control endpoints behave as expected

## 14. Acceptance Criteria

Phase 0a is complete when:

- the Docker/tunnel/registration path works on Coston2
- the FCC extension runtime starts successfully
- a long-lived process runs inside it
- heartbeat output confirms the runtime stays alive

Phase 0b is complete when:

- one hardcoded `0.001 ETH -> USDC` Sepolia swap can be executed without FCC in the loop
- the result is written to the local journal

Phase 1 is complete when:

- the system runs from inside the FCC extension runtime
- it repeatedly attempts the hardcoded swap
- one attempt completes as a confirmed Sepolia swap
- the result is written to the local journal
- the worker exits after that success

Phase 2 is complete when:

- the hardcoded intent is replaced by strategy-generated intents
- FTSOv2-driven bars are used as the signal source
- the operator can inspect runtime status and pause/resume the worker

Optional Phase 3 is complete when:

- Flare-side reporting is available if needed
- richer operator controls are available if needed
