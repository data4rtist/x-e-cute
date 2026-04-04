# Flare × Uniswap Strategy Framework — Design Document (Doc 1)

Version: final human edited
Status: Approved  
Project type: ETHGlobal Cannes 2026 hackathon POC  
Primary language target: Python 3.10 compatibility baseline

---

## 1. Document purpose

This document defines the **high-level design** for a developer-facing 
framework that runs an autonomous **ETH/USDC directional trading strategy** 
inside a **Flare Confidential Compute (FCC)** runtime and executes real 
swaps through the **Uniswap Trading API** on a supported EVM testnet.

This is **Doc 1** in a three-document stack:

1. **Design Document** — purpose, problem, architecture, stack, trust model, boundaries.
2. **System Implementation Specification** — phased engineering plan, module boundaries, test strategy, acceptance criteria.
3. **Component-Level Build Specifications** — exact interfaces, schemas, method signatures, and per-component implementation contracts.

This document intentionally stays above function-level design.

---

## 2. Executive summary

The project is a **Python framework for TEE-hosted automated ETH/USDC trading 
strategies**. It combines:

- **Flare FCC** as the secure runtime and control/verifiability layer [R5]
- **Flare FTSOv2** as the native decentralized price feed for signal generation [R6]
- **Uniswap Trading API** as the trade routing and transaction-building layer, using a required Uniswap API key [R1][R2]
- **Ethereum Sepolia** as the execution network for real testnet swaps [R3]
- **Flare Coston2** as the Flare-side test environment for FCC and optional verification/reporting [R5][R8][R11]

It is intended to be a **reusable framework** that another quant can clone, 
configure with a wallet and API key, and use to run an ETH/USDC strategy in 
the same architecture.

## 3. Why?

In DeFi, it is necessary to read private keys into a runtime environment to 
sign transactions for trade execution. Using Flare TEEs we can obtain higher
security guarantees that protect against sniffing attacks in regular cloud
infrastructure.

## 4. Product vision

The framework hosts strategy logic inside a Flare FCC extension, continuously 
evaluates Flare-native ETH price data, and submits real **ETH/USDC** swaps 
using Uniswap’s Trading API when the strategy emits an execution signal. 

## 5. Scope of the POC

### 5.1 Included

- **ETH/USDC directional** strategy logic
- autonomous runtime inside FCC
- Flare FTSOv2 price-driven signals [R6]
- Uniswap Trading API quote + swap flow [R2][R4]
- real execution on Ethereum Sepolia [R3]
- Python 3.10-compatible developer framework
- control and observability surface for the runtime

### 5.2 Excluded from v1

- UniswapX-first execution path on testnet
- public vault deposits
- Smart Accounts as a core requirement
- sophisticated portfolio/risk analytics
- multi-user hosted SaaS operations

The Uniswap docs currently support Ethereum Sepolia for swapping, while 
UniswapX support remains restricted to mainnet/Base/Arbitrum combinations, 
making classic swap flow the safer testnet-first path. [R3]

## 6. System context and top-level architecture

### 6.1 Context

At a high level, the system has four planes:

1. **Secure runtime plane** — the FCC-hosted application.
2. **Execution plane** — Ethereum Sepolia wallet + Uniswap API execution.
3. **Flare data/control plane** — FTSOv2 and optional Flare-side control/verification.
4. **Developer plane** — CLI, configuration, setup, logs, packaging.

### 6.2 Architecture diagram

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

## 7. Major components

### 7.1 FCC extension runtime

This is the main application container.

It is responsible for:

- running the autonomous strategy loop
- maintaining runtime state
- exposing control/status handlers
- coordinating signing and execution steps

FCC organizes applications as **Flare Compute Extensions (FCEs)**. 
Each extension is defined by supported code versions, where each code version 
is a reproducible Docker image hash, plus registered TEE machines running that 
code version. [R5]

### 7.2 TEE machine and proxy

FCC deployments have two main runtime components:

- a **TEE machine** inside a confidential VM, not publicly accessible [R5]
- a **TEE proxy**, the public-facing ingress component, which manages action 
queues and serves as the outside interface [R5][R9][R10]

Flare’s tee-node repo describes the TEE node as a secure server running inside 
a TEE and designed to run behind a proxy. [R9]

### 7.3 Autonomous strategy worker

The POC assumes the extension container runs a **long-lived autonomous worker** 
alongside the normal FCC extension server.

This assumption is based on direct guidance from the Flare team and is treated 
as an explicit design assumption because the public FCC overview is primarily 
instruction-driven. Publicly, FCC is documented around smart-contract-issued 
instructions relayed to TEE machines, but the hackathon starter shows the extension as a normal long-lived process, and the project will use that runtime shape for the autonomous loop. [R5][R11]

### 7.4 Market data layer

The market data source is **FTSOv2**.

FTSOv2 is an enshrined oracle on Flare that provides decentralized data feeds, 
with block-latency updates at roughly **1.8 seconds**, around **100 independent 
data providers** per feed, and access to historical data. [R6]

This makes FTSOv2 a better design fit than a random centralized market-data API
for the POC’s signal layer.

### 7.5 Strategy engine

The strategy layer consumes ETH price snapshots, maintains rolling strategy state, and decides whether the system should:

- stay in **FLAT_USDC**
- enter **LONG_ETH** from USDC
- exit **LONG_ETH** back to USDC

For the POC, strategy scope is intentionally narrow: **one ETH/USDC intraday 
breakout strategy** with demo-aggressive parameter presets to showcase 
execution. A profitable strategy would only be possible in-scope with lower
frequency execution that would defeat the purpose of this PoC to showcase it.

### 7.6 Execution engine

The execution layer uses the **Uniswap Trading API**. Uniswap describes it as 
a quote-generation and transaction-building service; 
the API handles route optimization, gas estimation, and transaction encoding, 
while the application handles signing, broadcasting, nonce management, and 
error handling. All requests require a valid Uniswap API key. [R2][R4]

This component is responsible for:

- checking approvals when needed
- requesting quotes
- building swap transactions
- broadcasting transactions via RPC
- reconciling receipts

### 7.7 Execution wallet

A funded wallet on **Ethereum Sepolia** holds **ETH and USDC** and signs 
transactions. Ethereum Sepolia is listed by Uniswap as a supported testnet for
swapping, and native tokens can be addressed using the zero address. [R3]

### 7.8 Optional verification layer

Flare’s **FDC** and `IEVMTransaction` interface provide a path for optional cross-chain verification of Sepolia transactions from Flare-side contracts. `IEVMTransaction` supports `testETH` (Ethereum Sepolia) and `testFLR` (Coston2) on testnet. [R7][R8]

This is not required for the MVP hot path, but it strengthens the Flare-side story.

### 7.9 Developer toolkit

The project is delivered as a developer framework, not a single script.

That means the developer surface includes:

- package installation
- configuration
- a CLI or scripted entrypoints
- example strategy presets
- runbook and setup docs

---

## 8. High-level operating model

### 8.1 Runtime behavior

At runtime, the system behaves as follows:

1. Start the FCC extension runtime.
2. Start the autonomous worker inside the same runtime.
3. Poll or subscribe to fresh Flare-side market state.
4. Evaluate strategy state.
5. When a signal exists, request a Uniswap quote and transaction build.
6. Sign and broadcast on Ethereum Sepolia.
7. Observe receipts and update canonical state only after confirmation.
8. Continue the loop.

### 8.2 Control model

The hot path is autonomous.

Control handlers exist for:

- health/status
- pause/resume
- config updates
- emergency controls
- diagnostics

They are not intended to drive every trade cycle.

### 8.3 Data-driven cadence

The runtime uses fresh FTSOv2 observations as the source price stream, but 
strategy evaluation is driven by the framework’s configured interval cadence. 
Raw Flare price updates are mapped into time-bounded bars, and the strategy 
acts only on closed intervals using the latest valid price at or before each 
bar close.

## 9. Technology stack

### 9.1 Language and runtime

- Python 3.10 compatibility baseline (project decision)
- Docker-based FCC extension packaging [R5][R11]

### 9.2 Flare stack

- FCC / FCE runtime [R5]
- FTSOv2 market data [R6]
- FDC / `IEVMTransaction` verification [R7][R8]
- Coston2 testnet for Flare-side deployment/testing [R8][R11]

### 9.3 Uniswap stack

- Uniswap Trading API [R2]
- valid Uniswap Developer Platform API key [R1][R2]
- swap flow through `/check_approval`, `/quote`, and `/swap` as needed [R4]

### 9.4 Execution stack

- Ethereum Sepolia wallet [R3]
- Sepolia RPC provider [R4]
- transaction signing and broadcasting in the application [R4]

### 9.5 Developer stack

- local Docker
- FCC starter/scaffold workflow on Coston2 [R11]
- CLI tooling and reproducible setup scripts

---

## 10. Deployment model

### 10.1 Design-level deployment shape

At design level, deployment means:

- packaging the extension as a Docker image
- associating the extension with a reproducible code version hash [R5]
- running the runtime behind the Flare proxy model [R5][R9]
- connecting it to Uniswap and Sepolia

### 10.2 FCC-specific deployment facts that matter to design

FCC defines supported code versions as **hashes of Docker images running in the confidential VM**. TEE machines register against supported code versions with onchain attestation. [R5]

The current Flare hackathon starter for FCC is the `fce-sign` example, which supports Python, local Docker execution, tunnel exposure, extension registration, and TEE registration/testing on **Coston2**. [R11]

At the hackathon-workflow level, the practical shape is **local Docker + tunnel + Coston2 registration/testing**, not a production confidential-VM rollout.

## 11. What moves to Doc 2

The following are intentionally deferred to the **System Implementation 
Specification**:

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
**[R2]** Uniswap Trading API overview: https://docs.uniswap.org/api/trading/overview  
**[R3]** Uniswap Supported Chains & Tokens: https://api-docs.uniswap.org/guides/supported_chains  
**[R4]** Uniswap API Integration Guide: https://api-docs.uniswap.org/guides/integration_guide  
**[R5]** Flare Confidential Compute overview: https://dev.flare.network/fcc/overview  
**[R6]** Flare FTSOv2 overview: https://dev.flare.network/ftso/overview  
**[R7]** Flare Data Connector overview: https://dev.flare.network/fdc/overview  
**[R8]** Flare `IEVMTransaction` reference: https://dev.flare.network/fdc/reference/IEVMTransaction  
**[R9]** Flare `tee-node` repository: https://github.com/flare-foundation/tee-node  
**[R10]** Flare `tee-proxy` repository: https://github.com/flare-foundation/tee-proxy  
**[R11]** Flare `fce-sign` hackathon starter: https://github.com/flare-foundation/fce-sign