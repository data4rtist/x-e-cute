
# Implementation Specification
## Flare TEE × Uniswap Trading API Strategy Framework (Testnet MVP)

### 1. Document purpose

This document defines the implementation architecture for a reusable Python framework that lets a trader:

1. define a strategy in Python,
2. run that strategy inside a Flare TEE extension,
3. execute trades through the Uniswap Trading API on an EVM execution chain,
4. verify and record execution back on Flare.

The document is written for a hackathon-quality MVP that is still clean enough to become a reusable SDK/framework.

---

### 2. Product definition

**Working product statement**

A Python framework for deploying verifiable systematic trading strategies into Flare TEE Extensions, using Flare-native data for signal generation and the Uniswap Trading API for execution.

**Who it is for**

- quant / systematic traders,
- strategy developers,
- hackathon builders,
- protocol teams that want secure offchain execution with onchain-visible verification.

**What a new adopter should be able to do**

A new user should be able to:

1. clone the repository,
2. install dependencies,
3. set environment variables,
4. import a Sepolia private key into the TEE,
5. choose a built-in strategy or add a custom strategy,
6. trigger a strategy run,
7. get a real Sepolia trade and a Flare-side record of the execution.

---

### 3. Scope and non-goals

### In scope for MVP

- Python-first framework
- Flare TEE extension on Coston2
- minimal Flare smart contract control plane
- Ethereum Sepolia execution wallet
- Uniswap Trading API integration using `/check_approval`, `/quote`, and `/swap`
- strategy signals driven by FTSOv2
- Flare-side execution verification path using FDC `IEVMTransaction`
- CLI-first UX
- reusable abstractions for strategy, data, execution, signing, and verification
- strong test coverage for core logic

### Explicitly out of scope for MVP

- UniswapX as the default path
- mainnet deployment
- vault shares / ERC-4626 / pooled user deposits
- Smart Accounts as a core feature
- high-frequency execution
- production-grade secret delivery UX
- fully trustless execution claims
- multi-chain execution backends beyond Sepolia

### Reason for this scope

This scope is the smallest architecture that:
- remains technically coherent,
- matches the Uniswap bounty exactly,
- matches the Flare bounty materially rather than cosmetically,
- is testnet-deployable,
- is reusable by other builders.

---

### 4. Verified architectural constraints

1. **Execution must be testnet-first.** The execution chain will be **Ethereum Sepolia**.
2. **UniswapX is not the MVP execution path.** The framework must force **CLASSIC** routing on testnet.
3. **Flare must be substantive.** Flare is not just “where the code happens to run”; it must be the control, signing, data, and verification layer.
4. **Python is the primary implementation language.**
5. **No custom smart contract is required on the execution chain.** We will trade from a TEE-controlled EOA on Sepolia.
6. **A minimal smart contract is required on Flare** because the FCC model is instruction-driven from Flare contracts.
7. **The framework must be reusable.** Strategy logic must be a clean extension point, not embedded in demo code.

---

### 5. Canonical deployment topology

## 5.1 Networks

**Control / attestation chain**
- Flare **Coston2**

**Execution chain**
- Ethereum **Sepolia**

**Hosted API dependency**
- Uniswap Trading API

## 5.2 Why this exact pairing

This pairing is mandatory for the MVP because:

- the Uniswap Trading API supports Ethereum Sepolia,
- UniswapX is chain-restricted and therefore not the safe testnet centerpiece,
- Flare FDC `IEVMTransaction` supports both `testFLR` (Coston2) and `testETH` (Ethereum Sepolia),
- the official Flare TEE starter is geared around Coston2 test workflows.

---

### 6. High-level architecture

```text
                +------------------------------------+
                |         User / CLI / SDK           |
                |  create strategy / trigger run     |
                +------------------+-----------------+
                                   |
                                   v
                +------------------------------------+
                |    Flare Coston2 Control Plane     |
                | StrategyController.sol             |
                | - stores config hash               |
                | - emits instruction events         |
                | - records execution metadata       |
                | - stores verification status       |
                +------------------+-----------------+
                                   |
                        relayed instructions
                                   |
                                   v
                +------------------------------------+
                |      Flare TEE Extension           |
                | Python runtime in FCC/FCE          |
                | - loads strategy config            |
                | - reads FTSO data                  |
                | - computes signal                  |
                | - calls Uniswap API               |
                | - signs and sends Sepolia tx       |
                | - returns signed result            |
                +--------+---------------+-----------+
                         |               |
                         |               |
                         v               v
       +------------------------+    +------------------------+
       |  Uniswap Trading API   |    | Ethereum Sepolia RPC   |
       | quote / approval /     |    | sign + broadcast +     |
       | swap transaction build |    | receipt tracking       |
       +------------------------+    +------------------------+
                         |
                         v
                +------------------------------------+
                |  Sepolia execution wallet (EOA)    |
                |  funds held off-Flare, key in TEE  |
                +------------------------------------+

After execution:
- tx hash is returned to Flare-side record store
- FDC `IEVMTransaction` verifies the Sepolia tx on Coston2
- final status becomes VERIFIED on Flare
```

---

### 7. Core architectural principle

The framework is split into **three planes**:

## 7.1 Control plane (Flare)
Handles:
- strategy registration,
- instruction emission,
- execution record anchoring,
- verification state.

## 7.2 Secure execution plane (TEE)
Handles:
- strategy evaluation,
- key custody,
- transaction signing,
- API interaction,
- execution result signing.

## 7.3 Settlement plane (Sepolia)
Handles:
- actual asset balances,
- approvals,
- swaps,
- receipts and final execution.

This separation is intentional:
- Flare gives us verifiable control and proof surfaces.
- The TEE gives us secure offchain logic and signing.
- Uniswap gives us execution and liquidity.

---

### 8. Component specification

## 8.1 Python package: `flare_uniswap_strategy`

This is the reusable SDK/framework package.

**Responsibility**
- shared business logic,
- strategy abstractions,
- config models,
- data adapters,
- execution adapters,
- verification adapters,
- CLI commands.

**Frameworks**
- Python 3.12
- `pydantic` for schema and settings validation
- `httpx` for HTTP clients
- `web3.py` for EVM RPC interaction
- `typer` for CLI
- `tenacity` for retries
- standard `logging` with structured JSON formatting
- `pytest` + `hypothesis` for tests
- `ruff` + `mypy` for lint/type safety

**Packaging**
- `pyproject.toml`
- locked dependencies
- editable install supported
- one-command local installation script

---

## 8.2 Flare TEE extension runtime

This is the Python implementation inside the official Flare extension starter.

**Responsibility**
- receive a run instruction,
- resolve strategy and config,
- fetch current data inputs,
- invoke strategy,
- call the execution adapter,
- return a signed result payload.

**Implementation rule**
The TEE runtime must be **thin**.
All business logic must live in the shared Python package, so the TEE handler is only an adapter layer.

**Why**
This keeps the code reusable by:
- local simulations,
- unit tests,
- future non-TEE runners,
- future managed services.

---

## 8.3 Flare smart contracts

We use **one minimal control contract** plus an optional verification helper contract.

### A. `StrategyController.sol`
Primary onchain control contract.

**Responsibilities**
- register/update strategy metadata
- map strategy IDs to config hashes
- emit `RunStrategy` instruction events
- record latest execution results
- expose read methods for UI/CLI inspection

**Stored state**
- strategy owner
- strategy config hash
- selected extension ID
- expected execution chain ID
- execution wallet address
- latest run ID
- latest tx hash
- latest result hash
- latest status

**Status model**
- `REGISTERED`
- `RUN_REQUESTED`
- `EXECUTED`
- `VERIFIED`
- `FAILED`

### B. `ExecutionVerifier.sol` (optional but recommended)
Helper contract for consuming FDC proofs and marking a run as verified.

**Responsibilities**
- request verification for a Sepolia tx hash
- accept FDC proof result
- mark the corresponding strategy run as verified
- store proof digest / attestation reference

**Contract design rule**
Keep contracts deliberately thin. The protocol logic belongs in Python and the TEE, not in Solidity.

---

## 8.4 Strategy engine

### Core abstraction

```python
class Strategy(Protocol):
    def generate_decision(self, ctx: StrategyContext) -> Decision:
        ...
```

### Required properties of a strategy
A strategy must be:
- deterministic given its inputs,
- side-effect free until execution,
- serializable by config,
- testable outside the TEE.

### MVP built-in strategies
- moving-average crossover
- naive breakout

### Context object must include
- recent FTSO price window
- current wallet balances
- current open approvals state
- current chain IDs
- strategy configuration
- current run ID / timestamp

### Decision object must include
- action: `BUY`, `SELL`, `HOLD`
- token pair
- amount mode: fixed / percentage / target allocation
- amount value
- max slippage bps
- max gas cap
- rationale string
- decision hash inputs

---

## 8.5 Market data adapter

### Abstraction

```python
class MarketDataProvider(Protocol):
    def get_price_window(self, feed_id: str, n: int) -> list[PricePoint]:
        ...
```

### MVP implementation
`FlareFtsoProvider`

**Responsibilities**
- fetch current and historical observations from FTSOv2
- normalize data into strategy-friendly time series
- expose deterministic feed metadata
- fail closed if insufficient history is available

### Design rule
The strategy layer must never speak directly to onchain contracts.
All chain reads go through provider adapters.

---

## 8.6 Execution adapter

### Abstraction

```python
class ExecutionProvider(Protocol):
    def prepare(self, decision: Decision, ctx: ExecutionContext) -> ExecutionPlan:
        ...
    def execute(self, plan: ExecutionPlan) -> ExecutionReceipt:
        ...
```

### MVP implementation
`UniswapTradingApiExecutor`

**Responsibilities**
- preflight approval requirements
- request a quote
- validate routing type
- build an unsigned swap transaction
- sign the transaction using the TEE signer
- broadcast via Sepolia RPC
- track receipt
- return normalized execution receipt

### Hard execution rules
- testnet mode must only accept `CLASSIC` routing
- reject `DUTCH_V2`, `DUTCH_V3`, `PRIORITY`
- validate returned transaction data is present
- validate chain ID equals configured execution chain
- require explicit max slippage
- require explicit min trade size
- reject on insufficient balance
- reject on gas cap breach

### Why `/swap` and not `/order`
Because the MVP must be reliable on testnet and reusable by adopters without large order-size or chain-support constraints.

---

## 8.7 Signer / key custody abstraction

### Abstraction

```python
class Signer(Protocol):
    def address(self) -> str:
        ...
    def sign_transaction(self, tx: dict) -> SignedTx:
        ...
    def sign_message(self, payload: bytes) -> Signature:
        ...
```

### MVP implementation
`TeeManagedSigner`

**Responsibilities**
- hold the execution private key inside the TEE
- sign approval and swap transactions
- sign result payloads returned to Flare
- expose the derived wallet address for config validation

### Security rule
The raw private key must never be exposed to application code outside the TEE after import.

### Practical hackathon key-import mode
- key encrypted and imported using the starter flow

### Preferred longer-term mode
- direct offchain secret delivery to the proxy / extension path

---

## 8.8 Verification adapter

### Abstraction

```python
class VerificationProvider(Protocol):
    def request_verification(self, tx_hash: str, chain_ref: str) -> VerificationRequest:
        ...
    def finalize_verification(self, request: VerificationRequest) -> VerificationResult:
        ...
```

### MVP implementation
`FlareFdcEvmTxVerifier`

**Responsibilities**
- submit or coordinate FDC `IEVMTransaction` attestation for a Sepolia tx
- poll or wait for proof availability
- write verification status back to the Flare contract
- normalize proof outcome into framework events

### Design goal
A strategy run is not “complete” until it has:
1. a Sepolia tx hash, and
2. a Flare-side verification record.

---

## 8.9 CLI and operator UX

The CLI is the primary interface for adopters.

### Required commands
- `framework init`
- `framework doctor`
- `framework deploy-flare`
- `framework register-extension`
- `framework register-tee`
- `framework import-key`
- `framework create-strategy`
- `framework run-step`
- `framework verify-execution`
- `framework status`
- `framework logs`
- `framework example ma-crossover`

### UX requirements
- every command prints next-step guidance
- every command supports `--json`
- all failures include actionable remediation
- config validation happens before network calls
- dry-run mode exists for all mutating commands where possible

---

### 9. Repository structure

```text
repo/
├─ pyproject.toml
├─ README.md
├─ .env.example
├─ configs/
│  ├─ strategy.example.toml
│  └─ networks.example.toml
├─ src/flare_uniswap_strategy/
│  ├─ config/
│  ├─ cli/
│  ├─ domain/
│  │  ├─ models.py
│  │  ├─ strategy.py
│  │  ├─ decision.py
│  │  └─ events.py
│  ├─ strategies/
│  │  ├─ ma_crossover.py
│  │  └─ breakout.py
│  ├─ data/
│  │  └─ flare_ftso.py
│  ├─ execution/
│  │  ├─ uniswap_api.py
│  │  ├─ tx_validation.py
│  │  └─ broadcaster.py
│  ├─ signing/
│  │  └─ tee_signer.py
│  ├─ verification/
│  │  └─ flare_fdc.py
│  ├─ flare/
│  │  ├─ controller_client.py
│  │  └─ contract_bindings.py
│  ├─ persistence/
│  │  ├─ run_store.py
│  │  └─ sqlite_store.py
│  └─ utils/
├─ tests/
│  ├─ unit/
│  ├─ integration/
│  ├─ property/
│  └─ e2e/
├─ contracts/
│  ├─ StrategyController.sol
│  └─ ExecutionVerifier.sol
├─ flare-extension/
│  ├─ python/
│  │  ├─ app/
│  │  │  └─ handlers.py
│  │  └─ tests/
│  ├─ config/
│  ├─ docker-compose.yaml
│  └─ go-tools/
└─ examples/
   ├─ ma_crossover_testnet.toml
   └─ breakout_testnet.toml
```

### Structural rule
The reusable package lives in `src/`.
The TEE extension imports from `src/`; it does not duplicate logic.

---

### 10. Main interaction flows

## 10.1 Setup flow

1. user clones repo
2. user installs Python package
3. user fills `.env`
4. user deploys Flare controller contract
5. user registers extension
6. user starts extension stack
7. user registers TEE machine
8. user imports execution key
9. user creates strategy config
10. user runs first strategy step

## 10.2 Strategy execution flow

1. CLI calls `requestRun(strategy_id)` on `StrategyController`
2. Flare emits instruction event
3. relayers forward instruction to TEE
4. TEE loads config and wallet metadata
5. TEE queries FTSO data and Sepolia balances
6. `Strategy.generate_decision()` returns action
7. if `HOLD`: signed no-op result returned
8. if trade action:
   - call `/check_approval`
   - call `/quote`
   - validate routing == `CLASSIC`
   - call `/swap`
   - sign tx
   - broadcast tx
   - wait for receipt / confirmation threshold
9. TEE returns signed result payload to proxy
10. operator/CLI records execution on Flare
11. verifier requests FDC proof for Sepolia tx
12. verified status is written back on Flare

## 10.3 Custom strategy author flow

1. subclass / implement `Strategy`
2. declare config schema
3. register strategy entrypoint
4. write unit tests with fixture windows
5. run local dry-run
6. run testnet strategy step through CLI

---

### 11. Configuration model

## 11.1 Environment variables

Required:
- `UNISWAP_API_KEY`
- `FLARE_RPC_URL`
- `SEPOLIA_RPC_URL`
- `FLARE_PRIVATE_KEY` (operator/deployer only)
- `TEE_IMPORT_KEY_MATERIAL` or equivalent import path
- `EXPECTED_EXECUTION_ADDRESS`
- `LOG_LEVEL`

Optional:
- `UNISWAP_BASE_URL`
- `MAX_RETRIES`
- `REQUEST_TIMEOUT_SECONDS`
- `DEFAULT_CONFIRMATIONS`
- `DIRECT_PROXY_API_KEY` (future / direct mode)

## 11.2 Strategy config file

Example fields:
- `strategy_id`
- `strategy_type`
- `feed_id`
- `token_in`
- `token_out`
- `execution_chain_id`
- `lookback_short`
- `lookback_long`
- `trade_size_pct`
- `min_trade_usd`
- `max_slippage_bps`
- `max_gas_wei`
- `cooldown_seconds`
- `routing_policy = "CLASSIC_ONLY"`
- `verification_required = true`

### Config rule
All configs must be:
- schema validated,
- hashable,
- serializable,
- safe to display except secrets.

---

### 12. Robustness requirements

## 12.1 Idempotency

Every strategy run must have a unique `run_id`.

A repeated `run_id` must:
- not re-broadcast a transaction,
- instead return the existing result if one exists.

## 12.2 Fail-closed behavior

The system must not trade when:
- FTSO data window is incomplete,
- quote routing is not allowed,
- chain ID mismatches config,
- tx data is empty,
- approval status is unknown,
- gas exceeds configured cap,
- slippage exceeds configured cap,
- balance check fails,
- verification request cannot be formed.

## 12.3 Retry behavior

Automatic retries allowed only for:
- HTTP timeouts,
- 429 / 5xx from Uniswap API,
- transient RPC errors,
- temporary proxy unavailability.

No automatic retries for:
- validation failures,
- insufficient balance,
- unsupported routing,
- signature mismatch,
- config errors.

## 12.4 Receipt handling

A run transitions to `EXECUTED` only after a transaction hash exists and receipt polling confirms inclusion.

A run transitions to `VERIFIED` only after Flare-side verification is persisted.

## 12.5 Nonce safety

The broadcaster must:
- fetch current nonce from Sepolia RPC,
- lock nonce usage per wallet,
- store pending tx metadata,
- detect “replacement underpriced” / nonce collisions,
- surface recovery instructions.

---

### 13. Security model

## 13.1 Trust assumptions

This system is **hybrid**, not fully trustless.

It depends on:
- Flare TEE infrastructure,
- Uniswap-hosted Trading API,
- external RPC providers,
- TEE operator correctness within the attested model.

## 13.2 Secret handling

### MVP
Use the official hackathon key import flow.

### Preferred post-MVP
Use direct offchain secret delivery and keep encrypted secrets off public chain state.

## 13.3 Logging rules

Never log:
- private keys,
- raw signed tx payloads unless explicitly debug-redacted,
- API keys,
- full approval signatures,
- plaintext secret import material.

Always log:
- run ID,
- strategy ID,
- chain ID,
- action,
- tx hash,
- failure class,
- retry count.

## 13.4 Supply chain / reproducibility

- pin Python dependencies
- pin Docker image digests where possible
- keep extension runtime reproducible
- record contract addresses and ABI versions
- validate chain IDs at startup

---

### 14. Testing strategy

## 14.1 Unit tests

Target:
- strategy signal logic
- config validation
- amount sizing
- slippage guardrails
- tx validation
- result hashing
- idempotency logic

## 14.2 Property tests

Use `hypothesis` for invariants such as:
- no negative trade sizes
- hold signal never emits tx
- no trade above configured max position
- strategy with insufficient history always fails closed
- config hash is stable under key ordering

## 14.3 Contract tests

Use Foundry for:
- registration flow
- run request event emission
- execution state transitions
- verification status transitions
- access control

## 14.4 Integration tests

Mock:
- Uniswap API responses
- Sepolia RPC responses
- FTSO reads
- proxy result payloads

Validate:
- `/check_approval` -> `/quote` -> `/swap` flow
- quote validation
- tx signing and broadcast path
- receipt normalization
- verification request formation

## 14.5 End-to-end tests

One real-network smoke test on:
- Coston2
- Ethereum Sepolia

This test must prove:
- strategy instruction emitted,
- TEE handles request,
- Sepolia tx executed,
- tx hash recorded,
- verification written back on Flare.

## 14.6 CI requirements

Every pull request must run:
- formatting
- lint
- type checking
- unit tests
- property tests
- contract tests
- selected integration tests

E2E may run on demand or nightly.

---

### 15. Developer experience requirements

## 15.1 New adopter path

The README must support a true 15-minute first run:
1. install
2. configure env
3. start stack
4. import key
5. run sample strategy

## 15.2 Examples

Ship at least:
- MA crossover example
- breakout example
- hold/no-trade example
- mocked local dry-run notebook or CLI transcript

## 15.3 Extensibility

A new adopter should only need to:
- implement the `Strategy` interface,
- add config schema,
- register the strategy in the CLI registry.

They should not need to edit:
- execution adapter
- TEE transport
- Flare verification code
- contract code
unless they want advanced custom behavior.

---

### 16. Observability and operations

## Required observability outputs
- structured logs
- per-run trace ID
- persisted run journal
- execution status table
- last successful run timestamp
- last verified tx hash
- error summary by class

## Health checks
- Flare RPC reachable
- Sepolia RPC reachable
- Uniswap API reachable
- proxy reachable
- extension registered
- expected wallet address matches signer
- FTSO feed resolvable

Expose via:
- `framework doctor`
- `framework status`

---

### 17. MVP implementation phases

## Phase 1: foundation
- repo scaffold
- config models
- CLI skeleton
- strategy abstractions
- logging / test harness

## Phase 2: Flare control plane
- controller contract
- deployment scripts
- contract client bindings
- strategy registration flow

## Phase 3: TEE runtime
- Python handler adapter
- key import flow
- run instruction path
- signed result payload

## Phase 4: execution backend
- Uniswap API client
- Sepolia broadcaster
- receipt polling
- guardrails

## Phase 5: data + verification
- FTSO adapter
- FDC verification flow
- status write-back to Flare

## Phase 6: polish
- examples
- README
- demo script
- smoke test
- demo video script

---

### 18. Acceptance criteria

The MVP is complete when all of the following are true:

1. A user can install the framework and run a sample strategy without editing core code.
2. Strategy logic runs in a Flare TEE extension on Coston2.
3. The strategy uses Flare-native price/time-series data.
4. A real Sepolia swap is executed through the Uniswap Trading API.
5. The Sepolia tx is signed using a key held in the TEE.
6. The tx hash is recorded back into the Flare-side control plane.
7. An FDC verification record is produced for that tx.
8. At least one custom strategy can be added by implementing a clean Python interface.
9. The repo includes setup docs, examples, tests, and a smoke-test path.
10. The demo can be shown end-to-end in under 3 minutes.

---

### 19. Bounty compliance checklist

## Uniswap
- valid API key required and used for core functionality
- real onchain execution on testnet
- public repo
- clear README
- setup instructions
- demo video
- submit developer feedback form

## Flare
- built primarily around TEE Extensions
- offchain logic runs inside TEE
- secure signing is central
- result becomes usable from Flare
- FTSO is integrated
- FDC is integrated

---

### 20. Deliberate design decisions

### We are not building a vault token
Reason: it adds major complexity without improving dual-bounty fit.

### We are not using UniswapX in the MVP
Reason: wrong chain constraints for testnet-first shipping.

### We are not making Smart Accounts mandatory
Reason: they are a worthwhile stretch goal, but not necessary to satisfy the main Flare track.

### We are making the TEE runtime thin
Reason: the framework must remain reusable outside one demo extension.

### We are using a TEE-controlled EOA on Sepolia
Reason: it keeps execution simple, testnet-safe, and aligned with the Uniswap API model.

---

### 21. Stretch goals after MVP

- Smart Accounts trigger path for strategy actions
- multiple execution backends
- additional strategy templates
- web dashboard
- scheduled run orchestrator
- portfolio-level risk engine
- direct secret import UX
- mainnet hardening
- multi-strategy account support

---

### 22. Final architectural verdict

This architecture is the correct implementation target because it is:

- **bounty-compliant**
- **Python-first**
- **testnet-deployable**
- **reusable by third parties**
- **minimal enough to ship**
- **strong enough to tell a compelling story**

The most important rule is:

> **Flare is the secure strategy runtime, data layer, and verification layer; Uniswap is the execution venue.**

If we keep that boundary clean, the framework will be coherent, demoable, and easy for others to adopt.
