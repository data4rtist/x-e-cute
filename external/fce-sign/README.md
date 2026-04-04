# Flare FCC Bundle

This directory is the retained Flare-facing slice of the repo. It now contains only the pieces used by the live Python FCC deployment:

- `python/`: the Python extension implementation that runs `x-e-cute` inside the TEE container
- `go/tools/`: operator tooling for contract deployment, extension registration, TEE registration, and the official e2e test
- `contract/`: the shared `InstructionSender.sol` source used by the operator tooling
- `proxy/`: Docker build for the local Flare proxy
- `config/`: proxy and deployed-address configuration
- `docker-compose.yaml`: the local FCC stack, including the optional `cloudflared` profile

Everything else from the upstream multi-language starter has been removed.

The intended use of this bundle is a reproducible local Flare FCC/TEE demo. It
proves that application code can run inside the extension container and interact
with the outside world, but it should not be presented as a claim that testnet
market conditions are suitable for evaluating real trading performance.

## Operating Rule

Do not reuse an `InstructionSender` across multiple extension registrations.

`InstructionSender.setExtensionId()` scans the registry and binds to the first matching extension for that contract address. Reusing the same sender silently redirects `updateKey` and `sign` to an older extension. The bundled Go tools now reject reused senders, but the workflow expectation is still:

1. `go run ./cmd/deploy-contract`
2. `go run ./cmd/register-extension`
3. write the new `INSTRUCTION_SENDER` and `EXTENSION_ID` back into `.env`

If you need the full live flow, use the repo root [README](../README.md) together with [docs/fcc_runtime_runbook.md](../docs/fcc_runtime_runbook.md).
