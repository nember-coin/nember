# Nember threat model

> Part of the [Nember Security Self-Assessment](self-assessment-2026-12.md).

## Actors

| Actor | Trust | Interface |
|---|---|---|
| Node operator (user, pool, exchange, explorer) | Trusted for their own node | Local RPC, config, data directory |
| P2P peers | Untrusted | P2P port 6362 |
| Miners | Untrusted (to the network and the pool) | Blocks via P2P; shares via stratum |
| Pool operator | Trusted by its miners for payouts; untrusted by the network | Stratum, RPC to own node |
| ElectrumX server operator | Partly trusted by light wallets (headers must be verified) | Electrum protocol 50001/50002/50004 |
| Light-wallet and explorer users | Untrusted input to servers | HTTP and Electrum requests |
| Majority-hashrate attacker (own, cloud or rented GPUs that run an EmberPow miner) | Hostile | Valid-PoW blocks |
| Release supply chain (GitHub, CI, maintainer machine) | Trusted, a single point of failure | Release binaries, Docker images |

## Assets

- Correct consensus: no inflation, no invalid blocks accepted, no chain split.
- Availability of nodes, the pool and ElectrumX servers.
- Users' coins: keys in node wallets and light wallets.
- Integrity of release binaries.
- Correct confirmation advice for services that accept NEMB.

## Trust boundaries

1. P2P network → node validation.
2. Stratum client → pool, and pool → miner.
3. Electrum client → ElectrumX, and ElectrumX → light wallet.
4. HTTP client → block explorer.
5. Source code → CI → release artefacts → user.

## Attacker goals considered

| Goal | Main defences | Checklist |
|---|---|---|
| Create coins out of thin air | Subsidy rules, upstream inflation fixes, assets disabled | C4–C6, C13, C16 |
| Double spend with a deep reorg | Reorg protection 60 blocks, checkpoint, confirmation advice | R1–R3, N1–N3 |
| Crash or exhaust nodes remotely | Upstream CVE backports, cheap header checks first | P1–P6, C11 |
| Manipulate difficulty | DGW, timestamp rules | C8–C10 |
| Stall or cheat the pool | Pool share validation and timeouts | S1–S3 |
| Feed light wallets false history | Header PoW verification, checkpoints, two servers | E1–E3 |
| Ship malicious binaries | Pinned CI, checksums, signing (status in B5–B7) | B1–B9 |
| Steal keys from a node wallet | Wallet encryption, RPC localhost only | A1–A2, W1–W2 |
