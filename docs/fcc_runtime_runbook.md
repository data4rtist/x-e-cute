# FCC Runtime Runbook

This runbook uses the bundled Flare hackathon starter in `external/fce-sign` and boots the `x-e-cute` runtime inside the Python extension container.

## What This Covers

- local Docker build of the Flare FCC extension stack
- optional Cloudflare tunnel from the local stack
- Coston2 extension and TEE registration
- `x-e-cute` runtime execution inside the extension container
- Uniswap Trading API swap flow on Sepolia through the shared execution service

## Current Shape

The extension still exposes the upstream signing-demo handlers for the hackathon registration and test tooling. `x-e-cute` runs alongside that extension server as a long-lived worker inside the same FCC container.

That means:

- FCC deployment, proxying, tunnel exposure, and TEE registration use the Flare starter flow
- swap execution comes from `x-e-cute`, not from the signing-demo handler path

## Submission Framing

This repo should be presented as a reproducible local FCC/TEE demo, not as a
claim that testnet strategy performance is meaningful.

Why:

- Coston2 and Sepolia are suitable for proving containerized execution,
  tunneling, registration, instruction flow, API integration, and onchain test
  transactions
- they are not a trustworthy environment for evaluating trading quality, pool
  quality, or strategy edge
- testnet liquidity and testnet pricing conditions are too artificial to make a
  "run the full strategy and judge the output" demo a strong submission story

So the intended demo story is:

- Flare proof: local FCC stack, tunnel, extension registration, TEE registration, and the official `run-test`
- Uniswap proof: real Sepolia transaction hashes produced from inside the FCC container
- Reproducible reviewer demo: `demo` or `swap-once`, both of which are easy to rerun from a fresh checkout

The `strategy` mode remains in the repo for completeness, but it is not the
recommended primary demo mode for reviewers.

## Prerequisites

- Docker
- Go 1.23+ for `external/fce-sign/go/tools`
- Foundry for the contract deployment step
- a funded Coston2 wallet for extension registration
- a funded Ethereum Sepolia wallet for swap execution
- a Uniswap Developer API key

## 1. Configure Environment

Copy the example environment and fill in the required values:

```bash
cd external/fce-sign
cp .env.example .env
cp config/proxy/extension_proxy.toml.example config/proxy/extension_proxy.toml
```

Minimum `x-e-cute` runtime settings in `.env`:

- `LANGUAGE=python`
- `ENABLE_XECUTE_RUNTIME=1`
- `XECUTE_RUNTIME_MODE=integrated`
- `SEPOLIA_PRIVATE_KEY`
- `UNISWAP_API_KEY`

Recommended proof modes:

- Phase 0a FCC smoke proof: `XECUTE_RUNTIME_MODE=smoke`
- Phase 0b standalone-like execution inside FCC container: `XECUTE_RUNTIME_MODE=swap-once`
- Phase 1 integrated FCC retry loop: `XECUTE_RUNTIME_MODE=integrated`
- Reviewer-friendly periodic demo inside FCC: `XECUTE_RUNTIME_MODE=demo`
- Optional full signal loop on testnet: `XECUTE_RUNTIME_MODE=strategy`

## 2. Deploy and Register the Flare Extension

From `external/fce-sign/go/tools`:

```bash
go run ./cmd/deploy-contract
go run ./cmd/register-extension
```

Always deploy a fresh `InstructionSender` immediately before `register-extension`.
Do not reuse an older sender contract for a new extension registration. The
sender contract stores its discovered extension ID, and reusing it can redirect
`updateKey` and `sign` to an earlier extension.

Write the printed `INSTRUCTION_SENDER` and `EXTENSION_ID` values back into `external/fce-sign/.env`.

## 3. Build and Start the Local FCC Stack

```bash
cd external/fce-sign
docker compose build
docker compose up -d
```

The stack now includes:

- `extension-tee`: the Flare extension container running `x-e-cute`
- `ext-proxy`: the local TEE proxy
- `redis`: proxy dependency

Logs from `x-e-cute` are persisted to the repo-level `logs/` directory through the compose volume mount.

Useful checks:

```bash
curl -sf http://localhost:6676/info
curl -sf http://localhost:8787/health
curl -sf http://localhost:8787/status
docker compose logs extension-tee --tail 200
```

## 4. Start the Cloudflare Tunnel

The compose file includes an optional `cloudflared` service:

```bash
cd external/fce-sign
docker compose --profile cloudflare up -d cloudflared
docker compose logs cloudflared --tail 50
```

For quick tunnels, copy the printed `https://...trycloudflare.com` URL into `.env` as `TUNNEL_URL`.

If you prefer to run `cloudflared` on the host instead of in Docker, the equivalent target is:

```bash
cloudflared tunnel --url http://localhost:6676
```

## 5. Allow TEE Version and Register the TEE Machine

From `external/fce-sign/go/tools`:

```bash
go run ./cmd/allow-tee-version -p http://localhost:6676
go run ./cmd/register-tee -p http://localhost:6676 -l
```

`-l` keeps the starter in local/test attestation mode, which matches the hackathon flow.

## 6. Validate the FCC-Hosted Runtime

Which evidence to look for depends on `XECUTE_RUNTIME_MODE`.

For `smoke`:

- `logs/runtime.jsonl` contains `worker_start`, `heartbeat`, and `worker_terminated`
- `docker compose logs extension-tee` shows heartbeat logging

For `swap-once`:

- `logs/runtime.jsonl` contains quote/swap/receipt events from the shared execution service
- the runtime state on `http://localhost:8787/status` shows the terminal tx hash or error

For `integrated`:

- `logs/runtime.jsonl` contains `attempt_start`, `attempt_failed` if any, and a terminal success/failure event
- a confirmed Sepolia transaction hash comes from the same run

For `demo`:

- the worker runs continuously inside the FCC container
- `logs/runtime.jsonl` shows periodic `closed_bar`, `demo_execution`, and `strategy_status` events
- resulting Sepolia transaction hashes are easy to collect for reviewer evidence

For `strategy`:

- the worker evaluates live FTSOv2 bars and only trades when the strategy logic says to do so
- this mode is included for completeness, but it should not be the primary reviewer demo because testnet conditions are not economically representative

## 7. Optional Flare End-to-End Starter Test

The upstream starter test still works for the signing-demo handler path:

```bash
cd external/fce-sign/go/tools
go run ./cmd/run-test -p http://localhost:6676
```

This validates the Flare starter extension lifecycle. It does not validate the Uniswap swap path on its own; the swap proof comes from the `x-e-cute` journal and Sepolia transaction outcome.
