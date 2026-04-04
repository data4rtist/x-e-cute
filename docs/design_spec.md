# Flare × Uniswap Strategy Framework — Design Document (Doc 1)

Version: 1.1  
Status: Draft / Approved for transition to Doc 2  
Project type: ETHGlobal Cannes 2026 hackathon POC  
Primary language target: Python 3.10 compatibility baseline

---

## 1. Document purpose

This document defines the **high-level design** for a developer-facing framework that runs an autonomous **ETH/USDC directional trading strategy** inside a **Flare Confidential Compute (FCC)** runtime and executes real swaps through the **Uniswap Trading API** on a supported EVM testnet.

This is **Doc 1** in a three-document stack:

1. **Design Document** — purpose, problem, architecture, stack, trust model, boundaries.
2. **System Implementation Specification** — phased engineering plan, module boundaries, test strategy, acceptance criteria.
3. **Component-Level Build Specifications** — exact interfaces, schemas, method signatures, and per-component implementation contracts.

This document intentionally stays above function-level design.

---

## 2. Executive summary

The project is a **Python framework for TEE-hosted automated ETH/USDC trading strategies**. It combines:

- **Flare FCC** as the secure runtime and control/verifiability layer [R6]
- **Flare FTSOv2** as the native decentralized price feed for signal generation [R7]
- **Uniswap Trading API** as the trade routing and transaction-building layer, using a required Uniswap API key [R1][R3]
- **Ethereum Sepolia** as the execution network for real testnet swaps [R4]
- **Flare Coston2** as the Flare-side test environment for FCC and optional verification/reporting [R6][R9][R12]

The resulting product is not just a one-off bot. It is intended to be a **reusable framework** that another developer can clone, configure with a wallet and API key, and use to run an ETH/USDC strategy in the same architecture.

---

## 3. Problem statement

Most automated strategy prototypes in crypto fall into one of two weak patterns:

1. A normal offchain bot with hot keys on an ordinary server.
2. A fully onchain design that is hard to evolve and poorly suited to richer strategy logic.

This project addresses the gap between those extremes.

It aims to provide:

- a **secure runtime** for offchain strategy logic through Flare FCC [R6]
- a **native decentralized price source** through FTSOv2 [R7]
- a **practical execution venue** through the Uniswap Trading API [R3][R5]
- a **testnet-first reusable developer workflow** aligned with the current ETHGlobal Cannes partner bounties [R1][R2]

---

## 4. Product vision

### 4.1 One-line vision

A Python framework for deploying secure, attestable ETH/USDC trading strategies on Flare with Uniswap execution.

### 4.2 What the framework does

The framework hosts strategy logic inside a Flare FCC extension, continuously evaluates Flare-native ETH price data, and submits real **ETH/USDC** swaps using Uniswap’s Trading API when the strategy emits an execution signal. [R3][R6][R7]

### 4.3 Why it is more than a demo bot

The value is in the combination of:

- **protected execution context** in a TEE-backed runtime [R6][R10]
- **known code identity** via FCC code versions tied to reproducible Docker image hashes [R6]
- **portable strategy scaffolding** for other developers
- **real API-key-backed Uniswap integration**, which is explicitly required by the Uniswap bounty [R1]

---

## 5. Target users

### 5.1 Primary user

A technically capable developer or trader who wants to run an automated **ETH/USDC directional strategy** without building:

- market data ingestion
- secure runtime plumbing
- Uniswap API integration
- runtime controls
- persistence and recovery behavior

from scratch.

### 5.2 Secondary user

A hackathon judge, mentor, or future contributor evaluating whether the framework is:

- technically coherent
- meaningfully aligned with Flare and Uniswap
- reusable beyond the original team

---

## 6. Design goals

### 6.1 Goals

1. **Run autonomous strategy logic inside the FCC runtime** rather than in an external hot-path bot.
2. **Use Uniswap Trading API as a core execution dependency**, satisfying the bounty’s requirement for a valid API key and core API usage. [R1][R3]
3. **Use Flare infrastructure substantively**, especially FCC and FTSOv2, with optional FDC verification. [R2][R6][R7][R8]
4. **Be testnet-first**, with real onchain execution on Ethereum Sepolia and Flare-side operation on Coston2. [R1][R4][R9][R12]
5. **Be reusable as a framework**, not just a single hardcoded script.
6. **Be simple enough to ship during a hackathon**.

### 6.2 Non-goals

This POC is **not** intended to be:

- a production HFT system
- a multi-asset portfolio engine
- a vault protocol with public deposits
- a solver network
- a trustless fully onchain trading system
- a full strategy marketplace in v1

---

## 7. Scope of the POC

### 7.1 Included

- **ETH/USDC directional** strategy logic
- autonomous runtime inside FCC
- Flare FTSOv2 price-driven signals [R7]
- Uniswap Trading API quote + swap flow [R3][R5]
- real execution on Ethereum Sepolia [R4]
- Python 3.10-compatible developer framework
- control and observability surface for the runtime

### 7.2 Excluded from v1

- UniswapX-first execution path on testnet
- public vault deposits
- Smart Accounts as a core requirement
- sophisticated portfolio/risk analytics
- multi-user hosted SaaS operations

The Uniswap docs currently support Ethereum Sepolia for swapping, while UniswapX support remains restricted to mainnet/Base/Arbitrum combinations, making classic swap flow the safer testnet-first path. [R4]

---

## 8. Bounty alignment

### 8.1 Uniswap alignment

The Uniswap Cannes 2026 bounty requires projects to integrate the **Uniswap API with a valid API key** for core functionality, and explicitly lists trading applications, agent-based systems, and automated strategies as acceptable categories. It also accepts real onchain execution on **testnet and/or mainnet**, and does not require a UI. [R1]

This design aligns by making the Trading API part of the hot path for:

- route generation
- transaction building
- live swap execution [R3][R5]

### 8.2 Flare alignment

The Flare Cannes 2026 bounty centers on **TEE Extensions and/or Smart Accounts**, with emphasis on attested offchain logic, secure execution, and signed results. [R2]

This design aligns by making the framework’s primary runtime a **Flare Compute Extension** and by using Flare-native data as a core signal source. FCC is explicitly designed for secure offchain computation, cross-chain signing, and custom compute extensions that run arbitrary computations in TEE machines. [R6]

### 8.3 Why this is a valid dual-bounty story

The system is intentionally split into two complementary layers:

- **Flare**: secure runtime, strategy hosting, Flare-native data, optional verification [R6][R7][R8]
- **Uniswap**: liquidity access and transaction-building API for execution [R1][R3][R5]

---

## 9. System context and top-level architecture

### 9.1 Context

At a high level, the system has four planes:

1. **Secure runtime plane** — the FCC-hosted application.
2. **Execution plane** — Ethereum Sepolia wallet + Uniswap API execution.
3. **Flare data/control plane** — FTSOv2 and optional Flare-side control/verification.
4. **Developer plane** — CLI, configuration, setup, logs, packaging.

### 9.2 Architecture diagram

```mermaid
flowchart LR
    A[Developer / Operator] --> B[Framework CLI & Config]
    B --> C[FCC Extension Runtime\nPython worker + control server]
    C --> D[Flare FTSOv2]
    C --> E[Uniswap Trading API]
    C --> F[Execution Wallet on Ethereum Sepolia]
    C --> G[Optional Flare Coston2 control/provenance]
    G --> H[Optional FDC verification]
```

### 9.3 Core idea

The **application lives inside the FCC runtime**. Flare is not just a wake-up mechanism; it is the environment in which the strategy is hosted and the place from which native market data is consumed. Uniswap is the execution venue, not the host runtime. [R3][R6][R7]

---

## 10. Major components

### 10.1 FCC extension runtime

This is the main application container.

It is responsible for:

- running the autonomous strategy loop
- maintaining runtime state
- exposing control/status handlers
- coordinating signing and execution steps

FCC organizes applications as **Flare Compute Extensions (FCEs)**. Each extension is defined by supported code versions, where each code version is a reproducible Docker image hash, plus registered TEE machines running that code version. [R6]

### 10.2 TEE machine and proxy

FCC deployments have two main runtime components:

- a **TEE machine** inside a confidential VM, not publicly accessible [R6]
- a **TEE proxy**, the public-facing ingress component, which manages action queues and serves as the outside interface [R6][R10][R11]

Flare’s tee-node repo describes the TEE node as a secure server running inside a TEE and designed to run behind a proxy. [R10]

### 10.3 Autonomous strategy worker

The POC assumes the extension container runs a **long-lived autonomous worker** alongside the normal FCC extension server.

This assumption is based on direct guidance from the Flare team and is treated as an explicit design assumption because the public FCC overview is primarily instruction-driven. Publicly, FCC is documented around smart-contract-issued instructions relayed to TEE machines, but the hackathon starter shows the extension as a normal long-lived process, and the project will use that runtime shape for the autonomous loop. [R6][R12]

### 10.4 Market data layer

The market data source is **FTSOv2**.

FTSOv2 is an enshrined oracle on Flare that provides decentralized data feeds, with block-latency updates at roughly **1.8 seconds**, around **100 independent data providers** per feed, and access to historical data. [R7]

This makes FTSOv2 a better design fit than a random centralized market-data API for the POC’s signal layer.

### 10.5 Strategy engine

The strategy layer consumes ETH price snapshots, maintains rolling strategy state, and decides whether the system should:

- stay in **FLAT_USDC**
- enter **LONG_ETH** from USDC
- exit **LONG_ETH** back to USDC

For the POC, strategy scope is intentionally narrow: **one ETH/USDC intraday breakout strategy** with realistic and demo-aggressive parameter presets.

### 10.6 Execution engine

The execution layer uses the **Uniswap Trading API**. Uniswap describes it as a quote-generation and transaction-building service; the API handles route optimization, gas estimation, and transaction encoding, while the application handles signing, broadcasting, nonce management, and error handling. All requests require a valid Uniswap API key. [R3][R5]

This component is responsible for:

- checking approvals when needed
- requesting quotes
- building swap transactions
- broadcasting transactions via RPC
- reconciling receipts

### 10.7 Execution wallet

A funded wallet on **Ethereum Sepolia** holds **ETH and USDC** and signs transactions. Ethereum Sepolia is listed by Uniswap as a supported testnet for swapping, and native tokens can be addressed using the zero address. [R4]

### 10.8 Optional verification layer

Flare’s **FDC** and `IEVMTransaction` interface provide a path for optional cross-chain verification of Sepolia transactions from Flare-side contracts. `IEVMTransaction` supports `testETH` (Ethereum Sepolia) and `testFLR` (Coston2) on testnet. [R8][R9]

This is not required for the MVP hot path, but it strengthens the Flare-side story.

### 10.9 Developer toolkit

The project is delivered as a developer framework, not a single script.

That means the developer surface includes:

- package installation
- configuration
- a CLI or scripted entrypoints
- example strategy presets
- runbook and setup docs

---

## 11. High-level operating model

### 11.1 Runtime behavior

At runtime, the system behaves as follows:

1. Start the FCC extension runtime.
2. Start the autonomous worker inside the same runtime.
3. Poll or subscribe to fresh Flare-side market state.
4. Evaluate strategy state.
5. When a signal exists, request a Uniswap quote and transaction build.
6. Sign and broadcast on Ethereum Sepolia.
7. Observe receipts and update canonical state only after confirmation.
8. Continue the loop.

### 11.2 Control model

The hot path is autonomous.

Control handlers exist for:

- health/status
- pause/resume
- config updates
- emergency controls
- diagnostics

They are not intended to drive every trade cycle.

### 11.3 Data-driven cadence

The preferred cadence source is **fresh FTSOv2 feed progression**, not a blind constant timer, because FTSOv2 updates with each new Flare block. [R7]

---

## 12. Why use a TEE here?

The value of FCC is not that it magically makes the strategy profitable. The value is that it improves the **trust model** of the runtime.

### 12.1 Key isolation story

A normal bot often runs with a hot key on an ordinary server. FCC’s design gives a stronger story for sensitive execution contexts because TEE machines provide hardware-isolated execution and secure private-key handling. [R6]

### 12.2 Code identity story

FCC binds extensions to **supported code versions**, which are reproducible Docker image hashes. Registered TEE machines prove they run those code versions through attestation. [R6]

That supports a stronger claim than “trust this VPS.”

### 12.3 Attestable execution story

FCC is designed so data and computation results signed by a registered TEE identity can be trusted and verified onchain. [R6]

### 12.4 Honest limitation

This does **not** make the whole system trustless.

The system still depends on:

- Uniswap’s hosted Trading API for quote/transaction-building [R3]
- Sepolia RPC infrastructure [R5]
- Flare FCC runtime availability and setup [R6][R12]
- operator deployment choices

So the right claim is:

> TEE-secured and attestable execution, not fully decentralized trading.

---

## 13. Trust model and boundaries

### 13.1 What is trusted less than a normal bot

The design reduces trust in the **server operator’s ordinary environment** by placing sensitive logic in the FCC runtime. [R6]

### 13.2 What is still trusted

The design still trusts, to varying degrees:

- Uniswap API availability and correct quote/transaction construction [R3][R5]
- execution-chain liveness and RPC correctness [R5]
- Flare FCC environment and its current maturity [R6][R12]
- the developer’s own framework code

### 13.3 Security boundary summary

- **Inside secure runtime**: strategy logic, runtime controls, sensitive execution context
- **Outside secure runtime**: Uniswap API, Sepolia chain, public RPC, developer workstation, optional offchain ops

---

## 14. Technology stack

### 14.1 Language and runtime

- Python 3.10 compatibility baseline (project decision)
- Docker-based FCC extension packaging [R6][R12]

### 14.2 Flare stack

- FCC / FCE runtime [R6]
- FTSOv2 market data [R7]
- optional FDC / `IEVMTransaction` verification [R8][R9]
- Coston2 testnet for Flare-side deployment/testing [R9][R12]

### 14.3 Uniswap stack

- Uniswap Trading API [R3]
- valid Uniswap Developer Platform API key [R1][R3]
- swap flow through `/check_approval`, `/quote`, and `/swap` as needed [R5]

### 14.4 Execution stack

- Ethereum Sepolia wallet [R4]
- Sepolia RPC provider [R5]
- transaction signing and broadcasting in the application [R5]

### 14.5 Developer stack

- local Docker
- FCC starter/scaffold workflow on Coston2 [R12]
- CLI tooling and reproducible setup scripts

---

## 15. Deployment model

### 15.1 Design-level deployment shape

At design level, deployment means:

- packaging the extension as a Docker image
- associating the extension with a reproducible code version hash [R6]
- running the runtime behind the Flare proxy model [R6][R10]
- connecting it to Uniswap and Sepolia

### 15.2 FCC-specific deployment facts that matter to design

FCC defines supported code versions as **hashes of Docker images running in the confidential VM**. TEE machines register against supported code versions with onchain attestation. [R6]

The current Flare hackathon starter for FCC is the `fce-sign` example, which supports Python, local Docker execution, tunnel exposure, extension registration, and TEE registration/testing on **Coston2**. [R12]

At the hackathon-workflow level, the practical shape is **local Docker + tunnel + Coston2 registration/testing**, not a production confidential-VM rollout.

### 15.3 Current maturity caveat

Flare’s FCC overview still says the product is in final stages of development and **not yet publicly available**, even though the testnet starter flow and repos are already public. [R6][R12]

That means this project should be described as a **testnet hackathon deployment**, not as a production launch.

---

## 16. Key design decisions

### 16.1 Why Ethereum Sepolia

Ethereum Sepolia is supported by Uniswap for swapping, and Flare’s `IEVMTransaction` attestation supports `testETH`, making it the cleanest testnet pairing with Coston2. [R4][R9]

### 16.2 Why classic swap flow, not UniswapX-first

UniswapX support is more restricted by chain and quote-size rules, while normal swap flow works cleanly on Sepolia. [R4]

### 16.3 Why ETH/USDC scope

ETH/USDC directional exposure is enough to demonstrate:

- real signal logic
- real Uniswap execution
- real autonomous operation
- reusability as a framework

without adding the complexity of a full portfolio system.

### 16.4 Why no public vault in v1

A vault adds user accounting, smart-contract security, and product complexity that is unnecessary for the first proof of execution.

---

## 17. Out-of-scope alternatives considered

### 17.1 Pure Uniswap-only bot

Simpler, but weaker Flare story and weaker secure-runtime narrative.

### 17.2 Fully onchain strategy execution

Cleaner from a DeFi purity perspective, but much worse fit for richer strategy logic and not aligned with the intended use of FCC. [R6]

### 17.3 Smart Accounts as a core requirement

Interesting, but not necessary for the first POC. The Flare bounty allows TEE Extensions and/or Smart Accounts; this POC chooses TEE Extensions as the primary surface. [R2]

---

## 18. Main risks and assumptions

### 18.1 Assumptions

1. The FCC extension container can safely host a long-lived autonomous worker thread/process for the POC.
2. The hackathon deployment path on Coston2 is sufficient for a working demo. [R12]
3. Suitable Sepolia **ETH/USDC** liquidity exists for the chosen trade size; quotes will be checked dynamically. Uniswap explicitly recommends requesting a quote first because liquidity is not guaranteed for any arbitrary pair/size. [R4]

### 18.2 Risks

1. FCC environment setup is still relatively early and may be operationally rough. [R6][R12]
2. Testnet **ETH/USDC** liquidity may constrain trade size and cadence. [R4]
3. The design is hybrid, not fully decentralized, which requires honest framing.
4. Demo-aggressive strategy settings may create trades that are more illustrative than financially meaningful.

---

## 19. Success criteria for Doc 1

This design document is complete when the team agrees on:

- the product category: **framework**, not just bot
- the scope: **ETH/USDC autonomous strategy POC**
- the architecture: **FCC runtime + FTSOv2 + Uniswap Trading API + Sepolia**
- the deployment shape: **testnet-first hackathon deployment**
- the trust model and honest limitations
- the boundary between Doc 1 and Doc 2

---

## 20. What moves to Doc 2

The following are intentionally deferred to the **System Implementation Specification**:

- phased roadmap
- module decomposition
- runtime command model
- persistence model
- state machines
- test plan
- Sepolia/Coston2 integration checklist
- milestone acceptance criteria

---

## References

**[R1]** ETHGlobal Cannes 2026 — Uniswap Foundation prize page: https://ethglobal.com/events/cannes2026/prizes/uniswap-foundation  
**[R2]** ETHGlobal Cannes 2026 — Flare prize page: https://ethglobal.com/events/cannes2026/prizes/flare  
**[R3]** Uniswap Trading API overview: https://docs.uniswap.org/api/trading/overview  
**[R4]** Uniswap Supported Chains & Tokens: https://api-docs.uniswap.org/guides/supported_chains  
**[R5]** Uniswap API Integration Guide: https://api-docs.uniswap.org/guides/integration_guide  
**[R6]** Flare Confidential Compute overview: https://dev.flare.network/fcc/overview  
**[R7]** Flare FTSOv2 overview: https://dev.flare.network/ftso/overview  
**[R8]** Flare Data Connector overview: https://dev.flare.network/fdc/overview  
**[R9]** Flare `IEVMTransaction` reference: https://dev.flare.network/fdc/reference/IEVMTransaction  
**[R10]** Flare `tee-node` repository: https://github.com/flare-foundation/tee-node  
**[R11]** Flare `tee-proxy` repository: https://github.com/flare-foundation/tee-proxy  
**[R12]** Flare `fce-sign` hackathon starter: https://github.com/flare-foundation/fce-sign
