## 1. Objective

Build a **Python 3.10-compatible**, **testnet-first**, **developer-facing** framework for running an **autonomous ETH-centric trading strategy** inside a **Flare FCC extension** and executing real swaps through the **Uniswap Trading API** on **Ethereum Sepolia**.

---

## 2. Locked POC decisions

### 2.1 Runtime and language
- **Compatibility baseline:** Python **3.10.x** for robustness
- **CI matrix:** Python 3.10 + the actual interpreter version present in the FCC runtime image
- **Runtime model:** the FCC extension process starts:
  1. the normal FCC HTTP server
  2. one background worker thread for autonomous trading
- **No external orchestration bot** is part of the hot path

### 2.2 Chains
- **Execution chain:** Ethereum Sepolia
- **Control / data / optional verification chain:** Flare Coston2

### 2.3 Market and assets
This POC is **ETH-centric**, not literally “ETH-only” in the accounting sense.

The strategy trades a **single risk asset**:
- **ETH**

Against a **single quote/cash asset**:
- configurable `QUOTE_ASSET`
- default preference order is an allowlist determined during testnet preflight
- first candidate can be USDC, but the final quote asset is whichever allowlisted asset has a stable, repeatable, live quote route on Sepolia

### 2.4 Position model
Only two position states exist:
- `FLAT_CASH`
- `LONG_ETH`

No:
- shorting
- leverage
- LP positions
- options
- multi-asset portfolio logic
- rebalancing across many tokens

### 2.5 Strategy model
The POC ships with **one canonical strategy**:
- **intraday breakout on ETH/USD from Flare FTSO**

Two parameter profiles are supported:

#### Realistic profile
A cleaner, less noisy breakout suitable for “this is a real strategy skeleton”.

#### Demo-aggressive profile
A tighter breakout window and lower threshold intended to increase the chance of trades over a short demo window on testnet.

**Important:** demo-aggressive mode exists to improve the probability of generating real transactions during the hackathon. It is not presented as a backtested or production-grade strategy.

### 2.6 Execution model
The worker loop:
- wakes autonomously inside the FCC runtime
- reads Flare data
- evaluates the strategy
- executes through the Uniswap Trading API when conditions are met

Control handlers are used only for:
- status
- pause/resume
- config update
- emergency controls
- optional key import / maintenance

### 2.7 Hot-path policy
- do **not** update canonical position state on tx broadcast
- update canonical position state only after **confirmed receipt**
- persist enough state to survive restart without duplicate trade emission

---

## 3. What this POC is and is not

### It is
- a reusable **framework**
- a secure-runtime **autonomous trading skeleton**
- an ETH-centric **strategy runtime**
- a Flare + Uniswap **reference architecture**
- a testnet-usable foundation other developers can clone and extend

### It is not
- a production trading system
- a high-frequency system
- a portfolio optimizer
- a profit-maximizing quant product
- a no-trust, no-centralization architecture

---

## 4. Architectural principles

1. **The app lives inside the FCC runtime.**
   The autonomous trading loop is part of the TEE-hosted application.

2. **No duplicated hot-path orchestration outside the runtime.**
   External tooling may configure or observe, but not drive each trade cycle.

3. **ETH is the only risk asset in the MVP.**
   This cuts complexity while still demonstrating real directional strategy logic.

4. **Quote/cash asset is implementation-configurable.**
   The framework remains realistic and reusable because testnet liquidity can vary.

5. **State machine before side effects.**
   No mutation of canonical position until approval / swap lifecycle reaches confirmed success.

6. **Feed freshness, not just wall-clock sleep, drives evaluation.**
   The worker should react to new FTSO data rather than evaluating blindly on fixed time only.

7. **Handlers enqueue commands; worker owns trading state.**
   This simplifies concurrency and testing.

8. **Everything important is testable in isolation first.**
   Live testnet work comes only after deterministic modules are green.

---

## 5. High-level system architecture

## 5.1 Core planes

### A. Secure runtime plane (inside FCC extension)
Contains:
- strategy engine
- market history / indicators
- risk policy
- execution orchestrator
- nonce / signing management
- runtime worker
- status/control endpoints
- persistence

### B. Execution plane (Ethereum Sepolia)
Contains:
- funded execution wallet
- approval transactions (when needed)
- swap transactions via Uniswap API-generated transaction data
- receipt reconciliation

### C. Flare plane (Coston2)
Contains:
- FTSO signal source
- optional control/provenance contract
- optional FDC verification/reporting

### D. Developer plane
Contains:
- CLI
- config
- runbook
- integration scripts
- tests
- logs / diagnostics

---

## 6. Concrete architecture components

## 6.1 Core domain models

**Path**
- `framework/core/models.py`
- `framework/core/enums.py`
- `framework/core/errors.py`

**Responsibilities**
Define all shared payloads and state transitions.

**Required models**
- `MarketSnapshot`
- `PriceTick`
- `StrategyConfig`
- `StrategyState`
- `IndicatorState`
- `StrategyOutcome`
- `PositionState`
- `ExecutionIntent`
- `ApprovalRequirement`
- `QuotePlan`
- `SwapPlan`
- `TxLifecycleState`
- `TxRecord`
- `RuntimeCommand`
- `RuntimeSnapshot`
- `HealthStatus`

**Key design rule**
Canonical types are serializable and versioned.

**Tests**
- schema validation
- serialization round-trip
- invalid enum/state rejection
- backward compatibility for persisted snapshots

---

## 6.2 Market history and indicator state

**Path**
- `framework/market/history.py`
- `framework/market/buffer.py`
- `framework/signals/indicators.py`

**Responsibilities**
- maintain rolling price windows
- maintain indicator state
- support warmup after restart
- avoid recomputing entire history each tick

**Data stored**
- last N normalized ETH/USD observations
- last processed FTSO block / timestamp
- rolling high / low
- rolling mean / volatility if needed

**Tests**
- warmup correctness
- ring buffer boundaries
- restart + restored history consistency
- off-by-one breakout window tests

---

## 6.3 Strategy abstraction

**Path**
- `framework/strategy/base.py`
- `framework/strategy/registry.py`
- `framework/strategy/context.py`
- `strategies/breakout.py`

**Responsibilities**
Define how strategy logic is written and evaluated.

**Required interface**
```python
class Strategy(Protocol):
    def initialize(self, config: StrategyConfig) -> StrategyState: ...
    def evaluate(
        self,
        snapshot: MarketSnapshot,
        history: "MarketHistory",
        state: StrategyState,
        position: PositionState,
    ) -> StrategyOutcome: ...
```

**StrategyOutcome**
Must contain:
- signal (`BUY_ETH`, `SELL_ETH`, `NO_ACTION`)
- desired target position
- updated strategy state
- human-readable reason
- optional metrics (breakout level, lookback high/low, etc.)

**POC strategy**
`BreakoutStrategy`
- enter `LONG_ETH` when price breaks above rolling breakout level
- exit to `FLAT_CASH` when price breaks below rolling exit level or fails a protective rule
- include cooldown

**Profiles**
- `realistic_breakout`
- `demo_breakout`

**Tests**
- deterministic replay tests
- no duplicate transition on same tick
- cooldown enforcement
- profile-specific expected behavior

---

## 6.4 Risk and execution policy

**Path**
- `framework/risk/policy.py`
- `framework/risk/checks.py`

**Responsibilities**
Prevent noisy or unsafe execution.

**Required policies**
- minimum notional
- maximum notional
- cooldown after confirmed trade
- maximum quote age
- maximum pending transaction count
- stale feed guard
- pause / kill switch
- duplicate trade suppression
- balance sanity checks

**Tests**
- stale feed rejection
- cooldown rejection
- kill-switch hard stop
- insufficient balance rejection
- duplicate pending-intent rejection

---

## 6.5 Flare data adapter

**Path**
- `framework/flare/rpc.py`
- `framework/flare/ftso.py`
- `framework/flare/feed_ids.py`

**Responsibilities**
- read FTSO ETH/USD data from Coston2
- normalize decimals
- expose feed freshness and block progression

**Interface**
```python
class MarketDataProvider(Protocol):
    def latest_snapshot(self) -> MarketSnapshot: ...
```

**Design rule**
The worker evaluates primarily on:
- new FTSO timestamp
- or new block-derived freshness marker

Not on blind fixed-interval polling alone.

**Tests**
- feed ID derivation
- decimal normalization
- stale data detection
- retry/backoff
- repeated same snapshot suppression

---

## 6.6 Wallet and key management

**Path**
- `framework/wallet/key_provider.py`
- `framework/wallet/sepolia_signer.py`
- `framework/wallet/nonces.py`

**Responsibilities**
- load signing key
- derive public address
- sign approval/swap transactions
- manage pending nonce tracking

**Supported key providers**
- `EnvKeyProvider` for local development
- `FCCEncryptedKeyProvider` for FCC hackathon path

**Design rule**
Do not let two concurrent execution paths consume the same nonce lane.

**Tests**
- address derivation
- signing vectors
- nonce persistence
- concurrent nonce access lock tests

---

## 6.7 Uniswap API adapter

**Path**
- `framework/uniswap/client.py`
- `framework/uniswap/models.py`
- `framework/uniswap/translator.py`

**Responsibilities**
- call `/check_approval`
- call `/quote`
- call `/swap`
- convert responses into internal plans

**Non-goals for MVP**
- no `/order`
- no UniswapX as the primary path
- no cross-chain bridging

**Key design rule**
The adapter should never directly mutate trading state.
It only returns typed plans/results.

**Tests**
- auth header inclusion
- request-shape validation
- response parsing
- retryable vs terminal error classification
- unsupported route handling

---

## 6.8 Approval module

**Path**
- `framework/execution/approval.py`

**Why it exists**
The POC is ETH-centric, but it is not approval-free:
- moving from `LONG_ETH` to `FLAT_CASH` may use native ETH as input and avoid ERC-20 approval
- moving from `FLAT_CASH` back to `LONG_ETH` requires approval for the quote/cash ERC-20 input

**Responsibilities**
- determine if approval is required
- submit approval tx if required
- track approval status as part of execution lifecycle
- avoid redundant approvals

**State**
- `NOT_REQUIRED`
- `REQUIRED`
- `SUBMITTED`
- `CONFIRMED`
- `FAILED`

**Tests**
- no-approval path for native ETH sell leg
- approval-required path for cash-to-ETH leg
- duplicate approval suppression
- approval receipt reconciliation

---

## 6.9 Execution planner, executor, and reconciler

**Path**
- `framework/execution/planner.py`
- `framework/execution/executor.py`
- `framework/execution/broadcaster.py`
- `framework/execution/reconciler.py`
- `framework/execution/receipts.py`

**Responsibilities**
Turn a strategy outcome into real chain activity.

**Lifecycle**
1. strategy emits `StrategyOutcome`
2. planner creates `ExecutionIntent`
3. approval module determines whether approval is needed
4. if needed, submit/confirm approval
5. request quote
6. validate quote with risk policy
7. request swap transaction data
8. sign transaction
9. broadcast transaction
10. poll receipt / reconcile status
11. update canonical position only on confirmed success

**Required tx lifecycle states**
- `IDLE`
- `INTENT_READY`
- `APPROVAL_REQUIRED`
- `APPROVAL_SUBMITTED`
- `APPROVAL_CONFIRMED`
- `QUOTE_OBTAINED`
- `SWAP_SUBMITTED`
- `SWAP_PENDING`
- `CONFIRMED`
- `FAILED`
- `UNKNOWN`

**Design rule**
`PositionState` changes only on `CONFIRMED`.

**Tests**
- happy path without approval
- happy path with approval
- quote expired path
- broadcast failure path
- pending receipt timeout path
- recovery from `UNKNOWN` state
- no double-position update

---

## 6.10 Runtime state store and persistence

**Path**
- `framework/runtime/state.py`
- `framework/runtime/store.py`
- `framework/runtime/snapshot.py`

**Responsibilities**
Persist everything necessary for safe restart.

**Storage choice**
- primary: SQLite
- optional export: JSON snapshot for debugging

**Must persist**
- active config
- strategy state
- market history summary / warmup state
- current canonical position
- last processed FTSO timestamp/block
- pending tx records
- last confirmed tx hash
- pause state
- last heartbeat
- health state
- current profile (`realistic_breakout` vs `demo_breakout`)

**Operational requirement**
The FCC deployment must mount a persistent volume or otherwise preserve the SQLite store across restarts.

**Tests**
- restart persistence
- corruption recovery
- migration/version tests
- pending tx recovery tests

---

## 6.11 Runtime worker and command queue

**Path**
- `framework/runtime/worker.py`
- `framework/runtime/commands.py`
- `framework/runtime/clock.py`

**Responsibilities**
- autonomous long-lived loop
- command intake
- heartbeat
- feed polling
- strategy evaluation
- execution dispatch

**Concurrency model**
- one background worker thread
- one command queue
- handlers enqueue commands
- worker is the single writer of canonical trading state
- status endpoint reads a read-safe snapshot

**Commands**
- `pause`
- `resume`
- `update_config`
- `switch_profile`
- `close_position`
- `reload_quote_asset`
- `status_refresh`

**Worker cadence**
- small sleep interval for liveness
- evaluate only on fresh FTSO data or explicit command
- execution critical section guarded by lock

**Tests**
- start/stop lifecycle
- single-worker guard
- command queue ordering
- pause/resume
- heartbeat update
- exception isolation
- no deadlock under concurrent handler calls

---

## 6.12 FCC control surface

**Path**
- `extension/main.py`
- `app/handlers.py`
- `framework/fcc/control.py`

**Responsibilities**
- bootstrap runtime
- start background worker
- expose status/control handlers
- keep FCC server responsive

**Handlers**
- `get_status`
- `pause`
- `resume`
- `update_config`
- `switch_profile`
- `close_position`
- `import_key` (if used)

**Design rule**
Handlers do not directly run trading logic and do not directly mutate canonical trading state outside the command path.

**Tests**
- handler registration
- response shape
- command enqueue correctness
- status reflects live runtime snapshot

---

## 6.13 Flare control / provenance contract

**Path**
- `contracts/StrategyControl.sol`

**Purpose**
Recommended for stronger Flare alignment, but not part of the per-tick hot path.

**Stores**
- deployment metadata
- strategy identifier
- runtime status checkpoint
- last confirmed trade tx hash
- optional verification result
- operator / owner permissions

**Tests**
- access control
- event emission
- status write correctness

---

## 6.14 Optional verification module

**Path**
- `framework/flare/fdc.py`

**Responsibilities**
- build attestation request payloads
- submit/report verification for Sepolia tx
- write verification result into runtime state and/or contract

**MVP stance**
Optional but desirable.
Do not block trading MVP on FDC completion.

**Tests**
- payload construction
- chain/source ID mapping
- mocked response parsing
- live verification smoke test if feasible

---

## 6.15 CLI and developer tooling

**Path**
- `framework/cli.py`
- `framework/config.py`
- `framework/templates/`

**Commands**
- `init`
- `validate-config`
- `doctor`
- `run-local`
- `run-fcc`
- `status`
- `pause`
- `resume`
- `switch-profile`
- `preflight-pair`
- `report-last-trade`

**Critical helper**
`preflight-pair`
- checks configured quote-asset allowlist
- requests live quotes on Sepolia
- selects the first routeable quote asset
- writes the chosen asset into config

**Tests**
- config parsing
- missing secret diagnostics
- CLI smoke tests
- preflight selection logic with mocks

---

## 7. POC-specific simplifications

## 7.1 ETH-centric trading definition
The strategy only makes directional decisions about ETH.
Operationally, the framework rotates between:
- ETH exposure
- a single quote/cash token

This keeps the demo meaningful while sharply reducing scope.

## 7.2 Demo strategy profile
To maximize the probability of visible autonomous trades during the hackathon:
- use short breakout windows
- use small thresholds
- use short cooldowns
- use tiny testnet notionals

This should be clearly labeled as:
- **demo profile**
- **not backtested**
- **not a profitability claim**

## 7.3 Cash asset preflight
Do not hardcode a Sepolia quote asset too early.
Instead:
- maintain a small allowlist
- preflight live quotes
- lock in the first routeable asset for the demo environment

---

## 8. Revised repository structure

```text
repo/
├── app/
│   ├── handlers.py
│   ├── config.py
│   ├── abi.py
│   └── crypto.py
├── extension/
│   └── main.py
├── framework/
│   ├── cli.py
│   ├── config.py
│   ├── core/
│   ├── market/
│   ├── strategy/
│   ├── signals/
│   ├── risk/
│   ├── flare/
│   ├── wallet/
│   ├── uniswap/
│   ├── execution/
│   ├── runtime/
│   └── fcc/
├── strategies/
│   └── breakout.py
├── contracts/
│   └── StrategyControl.sol
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── live/
│   ├── e2e/
│   └── fixtures/
├── scripts/
│   ├── preflight_pair.py
│   ├── deploy_coston2.sh
│   ├── run_sepolia_trade.py
│   └── verify_trade_on_flare.py
├── docs/
│   ├── architecture.md
│   ├── operations.md
│   ├── adoption.md
│   └── runbook.md
├── .env.example
├── pyproject.toml
├── Makefile
└── README.md
```

---

## 9. Detailed testing plan

## 9.1 Test layers

### Layer A — Pure unit tests
No RPC, no HTTP, no chains.

Targets:
- core models
- history
- indicators
- breakout strategy
- risk rules
- tx lifecycle transitions

### Layer B — Adapter unit tests with mocks
Mock HTTP and RPC.

Targets:
- Uniswap adapter
- Flare adapter
- wallet signer
- state store
- command queue
- FCC handlers

### Layer C — Local integration tests
Real composition with local doubles.

Targets:
- worker + mocked feed + mocked Uniswap
- restart and persistence
- command handling
- approval + swap lifecycle
- reconciler behavior

### Layer D — Live testnet integration
Real Sepolia + Coston2.

Targets:
- FTSO read from Coston2
- Uniswap quote on Sepolia
- approval flow if needed
- live swap
- FCC runtime liveness
- optional FDC reporting

### Layer E — Demo acceptance tests
Scripted, repeatable demo run.

Targets:
- start FCC runtime
- autonomous worker runs
- at least one live trade produced
- tx hash visible in status output
- restart does not instantly duplicate trade

---

## 9.2 Module-by-module testing

| Module | Unit tests | Integration tests | Acceptance gate |
|---|---|---|---|
| Core models | validation, serialization, versioning | persisted snapshot compatibility | model schema stable |
| Market history | ring buffer, warmup, replay | restart recovery | history survives restart |
| Breakout strategy | signal correctness, cooldown, duplicate suppression | replay fixture runs | expected transitions match fixtures |
| Risk policy | stale feed, min/max notional, kill switch | combined with executor | unsafe trade always rejected |
| Flare adapter | feed parsing, freshness, scaling | live Coston2 ETH/USD read | normalized snapshot returned |
| Wallet/signer | signing vectors, nonce persistence | live Sepolia send smoke | signed tx valid |
| Uniswap adapter | auth, request shape, parsing | live quote on Sepolia | usable quote plan returned |
| Approval module | required/not required branching | live approval path if quote asset is ERC-20 | approval state reconciles correctly |
| Executor | plan → sign → broadcast logic | mocked + live path | correct success/failure classification |
| Reconciler | pending/confirmed/failed/unknown transitions | live receipt polling | canonical position updates only on confirmed |
| State store | persistence, migration, corruption recovery | restart with pending tx | restart safe |
| Worker | cadence, queue handling, exception isolation | full local loop | no duplicate worker, no deadlock |
| FCC control | command enqueue, status shape | live handler against running extension | controls remain responsive |
| Flare contract | access control, status writes | Coston2 deployment | metadata/status can be written |
| CLI | parsing, doctor, preflight pair selection | scripted runbook commands | new user can reach running state |

---

## 9.3 Required end-to-end scenarios

### E2E-1: deterministic local replay
- replay fixed ETH price series
- confirm breakout signals
- confirm no network side effects

### E2E-2: live Sepolia preflight
- run `preflight-pair`
- select quote asset from allowlist
- store chosen asset in config

### E2E-3: live Sepolia buy path
- from `FLAT_CASH` to `LONG_ETH`
- exercise approval path if quote asset is ERC-20
- confirm receipt
- confirm canonical position becomes `LONG_ETH`

### E2E-4: live Sepolia sell path
- from `LONG_ETH` to `FLAT_CASH`
- confirm no unnecessary approval logic is triggered for native ETH input
- confirm receipt
- confirm canonical position becomes `FLAT_CASH`

### E2E-5: FCC autonomous runtime
- deploy/register FCC extension
- start extension
- confirm heartbeats advance without per-tick external triggers
- status endpoint remains responsive

### E2E-6: FCC + Flare data + live autonomous trade
- worker reads live FTSO data
- breakout threshold is met under chosen profile
- worker submits live Sepolia trade
- tx hash persists to state

### E2E-7: restart resilience
- stop extension while idle or with pending tx record
- restart extension
- confirm state restores cleanly
- confirm no immediate duplicate trade

### E2E-8: optional Flare reporting / FDC
- report or verify the confirmed Sepolia trade
- write proof/result to Coston2 contract or runtime state

---

## 10. Phased mini development roadmap

## Phase 0 — Toolchain and environment hardening
**Goal**
Create a reliable engineering baseline.

**Deliverables**
- Python 3.10-compatible project scaffold
- CI on Python 3.10
- additional CI job mirroring FCC container interpreter
- linting, typing, test tooling
- `.env.example`
- README bootstrap

**Milestone M0**
Repo builds and tests cleanly locally and in CI.

---

## Phase 1 — Deterministic strategy core
**Goal**
Finish the pure-Python domain before touching live chains.

**Deliverables**
- core models
- market history
- breakout strategy
- strategy profiles
- risk policy
- deterministic fixtures

**Milestone M1**
Strategy produces stable, predictable outcomes on replayed ETH price sequences.

---

## Phase 2 — Execution state machine and local integration
**Goal**
Make the execution engine correct before going live.

**Deliverables**
- wallet signer
- approval module
- execution planner
- tx lifecycle/reconciler
- persistence
- mocked local integration tests

**Milestone M2**
The engine correctly handles:
- no-trade
- approval-required trade
- swap-success
- swap-failure
- restart recovery

---

## Phase 3 — Live Sepolia execution preflight
**Goal**
Prove real chain execution outside FCC first.

**Deliverables**
- Uniswap API adapter
- `preflight-pair` tool
- one-off local trade harness
- live quote + trade smoke tests

**Milestone M3**
A tiny live Sepolia trade succeeds and a confirmed tx hash is persisted.

---

## Phase 4 — Flare data and control surface
**Goal**
Wire in Flare-native data and optional onchain provenance.

**Deliverables**
- FTSO adapter
- live Coston2 ETH/USD read
- minimal `StrategyControl.sol`
- Foundry tests
- deploy script

**Milestone M4**
Framework can read live FTSO data and write status metadata to Coston2.

---

## Phase 5 — FCC autonomous runtime
**Goal**
Move the app into the FCC runtime.

**Deliverables**
- worker bootstrap in `extension/main.py`
- command queue
- FCC handlers
- SQLite-backed persistence in runtime
- runtime snapshots

**Milestone M5**
A running FCC extension autonomously processes live feed updates and remains responsive to control commands.

---

## Phase 6 — Full autonomous cross-chain path
**Goal**
Produce the actual bounty-worthy end-to-end behavior.

**Deliverables**
- FTSO-driven breakout worker
- live Uniswap execution from inside FCC
- state persistence and receipt reconciliation
- runbook for autonomous trade demo

**Milestone M6**
At least one live Sepolia trade is executed autonomously from inside the FCC runtime and is visible through status tooling.

---

## Phase 7 — Optional verification and framework polish
**Goal**
Increase robustness and make the repo adoptable.

**Deliverables**
- optional FDC/reporting path
- better logs/metrics
- `doctor`
- adoption quickstart
- strategy template
- demo scripts

**Milestone M7**
Another developer can clone, configure, preflight, and run the framework with minimal code changes.

---

## 11. Acceptance criteria for the POC

The POC is considered done when all of the following are true:

1. The app starts inside the FCC runtime and launches a background worker automatically.
2. The worker uses live Flare ETH/USD data.
3. The breakout strategy evaluates without an external orchestration bot.
4. A quote asset is selected through a preflight routeability check.
5. The worker can execute a real Sepolia trade through the Uniswap Trading API.
6. Canonical position state updates only after confirmed receipt.
7. Restarting the extension does not immediately cause duplicate execution.
8. Status output exposes heartbeat, latest signal, last trade tx hash, and health.
9. The repo is usable by another developer in a reasonable setup window.

---

## 12. Immediate implementation priorities

If engineering starts now, build in this exact order:

1. `core`
2. `market/history`
3. `signals`
4. `strategy/breakout`
5. `risk`
6. `runtime/store`
7. `wallet`
8. `execution/approval`
9. `uniswap`
10. `execution/reconciler`
11. `flare/ftso`
12. `runtime/worker`
13. `fcc/control`
14. `contracts`
15. `flare/fdc` (optional)
16. CLI and docs

---

## 13. Open questions to validate with Flare team

1. Best-practice way to persist SQLite state in the FCC deployment.
2. Whether they prefer:
   - fully autonomous background worker
   - or autonomous worker plus periodic control/report callbacks.
3. Whether direct proxy/API-key flows should be exposed in the demo at all.
4. Whether stronger bounty alignment comes from:
   - reporting status on Flare
   - or verifying Sepolia trades back into Flare.
5. Whether there are preferred examples for background-thread lifecycle management inside the extension runtime.

---

## 14. Short product description

A Python framework for autonomous ETH trading strategies running in Flare’s secure runtime and executing through Uniswap on Sepolia.
