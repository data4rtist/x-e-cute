# Component-Level Build Specification

Status: Draft for implementation  
Scope: Hackathon PoC  
Depends on: `docs/design_spec.md`, `docs/system_implementation_spec.md`

## 1. Purpose

This document defines the module-by-module build plan for the framework.

It sits below the system implementation spec and answers:

- which modules are built in which phase
- what each module is responsible for in that phase
- what tests are required before a phase is considered complete
- what acceptance criteria must be met before moving forward

This document is intentionally practical. Early phases are narrow on purpose.

## 2. Planning Rules

- Phase `0a` proves FCC/Coston2 deployment and a long-lived process in the TEE.
- Phase `0b` proves one standalone live swap on Sepolia through Uniswap.
- Phase `0-review` is an internal learning gate between `0b` and `1`. It may change later phase contracts.
- Phase `1` combines the proven Phase `0a` and `0b` pieces inside FCC.
- Phase `2` adds strategy, market data, and continuous ETH/USDC allocation rebalancing.
- Phase `3` is optional and adds Flare-side reporting plus richer operator controls.

Do not generalize Phase `0a` or `0b` beyond what is needed to prove deployment and execution.

- Implementation is strictly sequential. Do not start a later phase before the current phase passes its tests and live validation.
- Every phase must end with both automated checks and live evidence.
- If live validation fails, stop and fix the current phase. Do not continue by assumption.
- The goal is a proven working PoC, not a theoretically complete codebase.
- Build only against the real execution path defined in `docs/design_spec.md` and `docs/system_implementation_spec.md`.
- The intended end state is the real end-to-end PoC: local Docker build, local deployment, tunnel exposure, FCC/Coston2 registration and TEE validation, then live Sepolia execution where the phase requires it.
- Do not replace blocked infrastructure steps with shortcuts. If the real path is not working yet, the phase remains incomplete.

## 3. Validation Integrity Rules

- No cheating is allowed in phase validation or evidence collection.
- Mocked, stubbed, replayed, hardcoded, hand-crafted, or manually edited outputs do not count as live validation.
- Unit tests and mocked integration tests are allowed only in the required test suite. They never satisfy phase acceptance on their own.
- `dry-run`, fixture playback, fake success flags, bypass switches, local-only stand-ins, or manually submitted evidence cannot be used to claim completion of a live phase.
- Logs, journals, transaction hashes, explorer links, tunnel behavior, FCC registration state, and receipt outcomes must come from the real execution path for that phase.
- Evidence must be produced by the same code path the operator will actually run, not by a separate demo-only or validation-only path.
- If a dependency is unstable or unavailable, document the failure and repair the real path. Do not simulate success to move forward.

## 4. Execution Protocol For Implementer LLM

Follow this loop for every phase:

1. Read the current phase section in Doc 2 and this document.
2. Implement only the modules in scope for that phase, and keep them on the documented real execution path.
3. Run the required tests for touched modules.
4. Run the phase live validation steps.
5. Record evidence before moving on.
6. If any test or live check fails, stop and repair the current phase.
7. Only then start the next phase.

Required evidence package per phase:

- short implementation summary
- tests run and whether they passed
- log file or journal path
- transaction hash and explorer link for any live swap phase
- note of any deviations discovered during live deployment
- explicit note that the evidence came from the real phase code path and not from mocks, fixtures, or dry-run behavior

The implementer must treat a phase as incomplete until the evidence package exists.

## 5. Phase 0 Learning Gate

After successful completion of Phase `0a` and `0b`, pause before Phase `1`.

This is an internal review gate inside Phase `0`, not a separate product milestone.

Questions to answer:

- Was the FCC extension lifecycle stable enough for a long-lived worker?
- Did Docker, tunnel, registration, and TEE testing behave as expected on Coston2?
- Were Sepolia quote latency, receipt latency, and gas behavior within usable bounds?
- Did JSONL logging provide enough observability for debugging?
- Were the chosen timeout and retry values realistic in live conditions?

Changes explicitly allowed after Phase `0-review`:

- config schema changes
- journal schema changes
- retry interval and timeout changes
- runtime state shape changes
- `execution/uniswap_api.py` and `execution/service.py` contract changes
- CLI surface changes
- Phase `1` and Phase `2` task reordering

Changes not allowed without revisiting Doc 1:

- removing FCC as the secure runtime
- removing Uniswap Trading API as the execution path
- removing Ethereum Sepolia as the execution chain
- removing FTSOv2 as the strategy data source

Required outputs from Phase `0-review`:

- short lessons-learned note
- explicit list of changes to later phases, if any
- freeze of the interfaces reused in Phase `1`

## 6. Phase Roadmap

### Phase 0a: FCC runtime bring-up

Objective:
- prove deployment and runtime shape on FCC/Coston2

Modules in scope:
- `config.py`
- `cli.py`
- `runtime/smoke.py`
- `runtime/state.py`
- `reporting/journal.py`

Implementation tasks:
- load only the config needed for smoke mode
- start a long-lived heartbeat process inside the FCC runtime
- write heartbeat events to logs and JSONL
- verify local Docker build, tunnel exposure, extension registration, and TEE testing

Required tests:
- smoke loop start/stop
- heartbeat journal append
- config parse for smoke mode

Acceptance:
- Docker, tunnel, registration, and TEE testing work on the Coston2 workflow
- extension boots on Coston2 workflow
- heartbeat stays alive in the TEE runtime
- shutdown is clean and observable
- acceptance is based on the actual FCC/Coston2 workflow, not a local mock of the runtime or registration steps

Required evidence:
- heartbeat log or journal output
- Coston2 deployment/registration notes
- command log showing the extension remained alive in the TEE workflow
- tunnel and runtime evidence produced from the real local deployment path

### Phase 0b: standalone Uniswap swap proof

Objective:
- prove one real `0.001 ETH -> USDC` Sepolia swap without FCC in the loop

Modules in scope:
- `config.py`
- `models.py`
- `cli.py`
- `execution/uniswap_api.py`
- `execution/wallet.py`
- `execution/service.py`
- `reporting/journal.py`

Implementation tasks:
- build a hardcoded `0.001 ETH -> USDC` intent in code
- call Uniswap `/quote` and `/swap`
- sign and broadcast through Sepolia RPC
- wait for receipt and write a terminal execution record

Required tests:
- ETH-to-wei conversion
- quote response mapping
- swap tx mapping
- receipt success/failure/timeout handling
- one-shot journal output

Acceptance:
- one confirmed Sepolia swap succeeds
- journal contains request, tx submission, and terminal result
- timeout behavior is explicit and operator-visible
- the confirmed swap, receipt, and journal evidence come from the real Uniswap-to-Sepolia execution path, not a dry-run or mocked wallet path

Required evidence:
- Sepolia tx hash
- public explorer link for the confirmed swap
- journal snippet showing terminal result
- note confirming the tx hash and journal came from the same execution run

### Phase 0-review: learnings and contract freeze

Objective:
- absorb live deployment learnings before integrating the pieces

Modules in scope:
- all Phase `0a` and `0b` modules

Implementation tasks:
- record live findings
- revise later-phase contracts if needed
- freeze the Phase `1` reuse interfaces

Required tests:
- rerun all Phase `0a` and `0b` tests after any post-review changes

Acceptance:
- later phases are updated from real deployment findings, not only local assumptions
- no contract freeze or later-phase signoff is allowed based on simulated deployment outcomes

Required evidence:
- lessons-learned note
- explicit approved changes for later phases, if any

### Phase 1: integrated FCC execution loop

Objective:
- run the proven Phase `0b` execution path from inside FCC with bounded retries

Modules in scope:
- `config.py`
- `models.py`
- `cli.py`
- `runtime/worker.py`
- `runtime/state.py`
- `execution/uniswap_api.py`
- `execution/wallet.py`
- `execution/service.py`
- `reporting/journal.py`

Implementation tasks:
- start worker inside FCC runtime
- call the shared Phase `0b` execution service
- add bounded retry behavior
- exit immediately after first confirmed success

Required tests:
- worker retry behavior
- no second trade after confirmed success
- journal records each attempt
- retry behavior for pre-broadcast error, failed receipt, and timeout

Acceptance:
- integrated run works from inside FCC
- worker can repeatedly attempt the hardcoded swap until success or stop condition
- one attempt can confirm successfully on Sepolia
- journal records the terminal result
- worker exits after first confirmed success
- completion requires the worker, FCC runtime, and Sepolia execution to be exercised together on the real integrated path

Required evidence:
- logs showing the worker ran inside FCC
- Sepolia tx hash from the FCC-hosted run
- public explorer link for the confirmed swap
- journal showing retries if any and terminal success
- proof that the FCC-hosted run used the shared execution service rather than a phase-specific shortcut path

### Phase 2: strategy-capable trading runtime

Objective:
- replace the hardcoded swap with a live ETH/USDC Donchian allocation strategy

Modules in scope:
- `config.py`
- `models.py`
- `cli.py`
- `runtime/worker.py`
- `runtime/state.py`
- `execution/uniswap_api.py`
- `execution/wallet.py`
- `execution/service.py`
- `data/ftso.py`
- `data/bars.py`
- `strategies/base.py`
- `strategies/breakout.py`
- `control/api.py`
- `reporting/journal.py`

Implementation tasks:
- read raw ETH observations from FTSOv2
- build closed bars with warmup before live decisions
- implement a single built-in Donchian allocation strategy on 5-second bars
- extend execution from the hardcoded swap to allocation-based ETH/USDC rebalancing
- keep a fixed ETH gas reserve outside tradeable capital so idle capital remains mostly in USDC
- add `/check_approval` for USDC-input rebalances that increase ETH allocation
- keep ETH-input rebalance handling for reducing ETH allocation back toward USDC
- map target allocations to swap intents
- expose minimal status, pause, and resume controls

Required tests:
- FTSOv2 mapping
- bar close logic and warmup handling
- Donchian allocation signal generation
- USDC-input rebalance path with approval
- ETH-input rebalance path without approval
- allocation-to-intent mapping
- pause/resume behavior

Acceptance:
- strategy acts only on closed bars after warmup
- FTSOv2-driven bars are the live signal source
- hardcoded intents are replaced by strategy-generated rebalance intents
- system can continuously rebalance between mostly-USDC and ETH exposure while preserving the ETH gas reserve
- operator can inspect minimal status and pause/resume execution
- acceptance must be based on the real FTSOv2-to-strategy-to-execution path, not synthetic bars or manually injected signals presented as live behavior

Required evidence:
- log or journal proof of warmup before live evaluation
- journal entries showing allocation decisions on closed bars
- at least one live tx hash produced by strategy-driven execution
- public explorer link for the live strategy-driven swap

### Phase 3: optional reporting and operator controls

Objective:
- add optional Flare-side reporting and richer control surfaces

Modules in scope:
- `control/api.py`
- `reporting/flare_reporter.py`
- `reporting/journal.py`
- `runtime/state.py`

Implementation tasks:
- report trade records to Flare-side infrastructure
- add optional FDC verification support
- add richer health, diagnostics, config update, and emergency control endpoints

Required tests:
- reporter request mapping
- optional verification request construction
- control endpoint behavior

Acceptance:
- reporting and richer operator controls work without breaking the Phase `2` trading loop

Required evidence:
- reporter output or tx/report reference
- control endpoint validation notes

## 7. Module Build Matrix

| Module | First phase | Build contract | Key tests | Exit condition |
| --- | --- | --- | --- | --- |
| `config.py` | `0a` | Start narrow, add only phase-needed config, expand after `0-review` | env parsing, defaults, secret redaction | all active commands resolve config cleanly |
| `models.py` | `0b` | Hold shared typed data only; extend in `2` for market and strategy models | serialization, field validation | models cover all active phase inputs/outputs |
| `cli.py` | `0a` | `smoke`, `swap-once`, `run`, `dry-run`, later `status/pause/resume` | command dispatch, error codes | each phase can be exercised from CLI |
| `runtime/smoke.py` | `0a` | Long-lived heartbeat process only | start, loop, shutdown | stable heartbeat in FCC |
| `runtime/worker.py` | `1` | Integrate proven execution path, later strategy loop | retry, stop on success | worker matches active phase loop contract |
| `runtime/state.py` | `0a` | Minimal early-phase state, expanded in `2` | state transition tests | state is sufficient for observability and control |
| `execution/uniswap_api.py` | `0b` | Start with `/quote` + `/swap`, add `/check_approval` in `2` | response mapping, error mapping | request/response mapping works in tests and on the real live flow |
| `execution/wallet.py` | `0b` | Sign, broadcast, wait for receipt | send, receipt, timeout | tx lifecycle works on Sepolia |
| `execution/service.py` | `0b` | Own intent construction, unit conversion, orchestration; expand to allocation rebalancing in `2` | one-shot flow, failure mapping | one module owns execution orchestration cleanly |
| `reporting/journal.py` | `0a` | Append-only JSONL for early phases | append, flush, schema shape | journal is readable and sufficient for debugging |
| `data/ftso.py` | `2` | Read raw ETH observations only | mapping, stale-data handling | valid price observations reach the bar builder |
| `data/bars.py` | `2` | Turn observations into closed bars with warmup | bar close logic, warmup count | strategy sees only closed warmed-up bars |
| `strategies/base.py` | `2` | Define one strategy contract | contract conformance tests | built-in strategy can plug into runtime cleanly |
| `strategies/breakout.py` | `2` | One built-in ETH/USDC Donchian allocation strategy | signal tests, edge cases | deterministic signals from test fixtures |
| `control/api.py` | `2` | Minimal status/pause/resume first, richer endpoints in `3` | endpoint tests, pause/resume | operator can inspect and control the loop |
| `reporting/flare_reporter.py` | `3` | Optional Flare-side trade reporting and verification hooks | request mapping, retry/error handling | reporting is additive and does not block trading |

## 8. Module Notes

### `config.py`

- Keep phase-specific fields behind one config object, but do not require later-phase fields in early phases.
- `0-review` may rename or split fields based on live deployment findings.

### `execution/uniswap_api.py`

- Phase `0b` and `1` remain intentionally fixed to `0.001 ETH -> USDC`.
- Do not make this generic until Phase `2`.
- Phase `2` is where `/check_approval` is added for USDC-input swaps.

### `execution/service.py`

- This is the main seam between early-phase proof code and the later strategy system.
- Freeze the early-phase execution contract after `0-review`, then extend it in Phase `2` rather than replacing it.
- Do not add a demo-only execution branch that bypasses the real quote, signing, broadcast, or receipt path for acceptance runs.

### `runtime/worker.py`

- Phase `1` reuses the live-proven one-shot execution path.
- Phase `2` replaces the hardcoded trigger with data-driven signals, not the worker ownership model.
- The worker must call the real execution service used by the standalone proof, not an alternate fake-success path used only inside FCC.

## 9. Cross-Phase Test Strategy

- Unit tests cover mapping, state transitions, and deterministic strategy behavior.
- Mocked integration tests cover Uniswap client, wallet, and control surfaces.
- Live tests are phase-gated:
  Phase `0a` proves FCC deployment.
  Phase `0b` proves Sepolia swap execution.
  Phase `1` proves integrated execution from inside FCC.
- Mocked tests protect code quality, but they never replace the real deployment, tunnel, FCC, Uniswap, RPC, or receipt path required for phase completion.
- Live validation must use the documented production-intended path for that phase end to end.
- No phase is complete until both tests and live evidence are recorded.
- After `0-review`, rerun all earlier tests before starting Phase `1`.

## 10. Final Exit Criteria

The module roadmap is complete when:

- every Phase `0a`, `0b`, `1`, and `2` acceptance criterion from Doc 2 is satisfied
- each module listed in the build matrix has been implemented in its first owning phase
- Phase `0-review` has either frozen the later contracts or explicitly revised them
- every required evidence package has been produced
- the Phase `2` system can run the intended ETH/USDC continuous allocation strategy end to end on the real documented path
- the end-to-end PoC has been demonstrated through the real local deployment and tunnel-based FCC workflow defined in the docs, with no mocked or fabricated substitute used to claim completion

Phase `3` remains optional.
