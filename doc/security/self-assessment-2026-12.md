# Nember Security Self-Assessment, December 2026

> **This is a self-assessment, not an independent audit.** It was written by the Nember maintainer with the help of an AI coding assistant. The author has a conflict of interest: they maintain the code under review. Read the findings as the project's own account, and verify them yourself. Every check has a reference you can follow.

| | |
|---|---|
| Report version | 1.0 |
| Date | 2026-12-24 (review 9-16 December 2026, facts checked again on 23 and 24 December 2026) |
| Node | `nember-coin/nember` v4.8.5-mainnet, commit `9f1736aa1788` |
| Miner | `nember-coin/nember-miner` v1.2.7-mainnet, commit `f73165a8da4d` |
| ElectrumX fork | `nember-coin/electrumx` branch `nember`, commit `b1b7bb5f5d` |
| emberpow-py | `nember-coin/emberpow-py`, commit `42026c248f` |
| Fixes released in | node v4.8.6-mainnet (2026-12-10), v4.8.7-mainnet (2026-12-16) and v4.8.9-mainnet (2026-12-24, known upstream issues); miner v1.2.8-mainnet (2026-12-10); miner GUI gui-v0.1.1-beta (2026-12-10). Always use the newest release: node v4.8.9-mainnet at the time of writing |

## 1. Executive summary

Between 9 and 16 December 2026 the maintainer reviewed the Nember node, miner, pool tools, ElectrumX fork and `emberpow-py` against a checklist of 76 checks, a matrix of known Bitcoin Core and Ravencoin vulnerabilities, and a threat model. 55 checks passed and 21 led to findings.

This report describes **17 findings: 2 Medium, 9 Low and 6 Informational.** It is not a list of every fix in the project: `doc/CHANGES.md` and the release notes list the changes in each release.

- **Fixed (7):** the node's RPC data race (SA-04), the wallet seed left in memory (SA-05), the stall in the stratum proxy (SA-14) and the gap in the reorganisation protection (SA-17) in node v4.8.6 and v4.8.7; two ways for a hostile pool or update server to stop the miner (SA-11, SA-13) in miner v1.2.8; the GUI launcher's JSON library (SA-16) in gui-v0.1.1-beta.
- **Fixed after the review (1):** repository settings (SA-08).
- **Partly fixed (2):** release signing (SA-07) and the security policy (SA-09).
- **Open (4):** two consensus hardening items that need a soft fork (SA-01 timewarp, SA-02 legacy sighash cost), old bundled libraries (SA-06) and sanitizer reports in rarely reached code (SA-12).
- **Risk accepted (3):** a long honest network split (SA-03), a single maintainer (SA-10) and the low cost of a hashrate majority on a young network (SA-15).

Nember-specific consensus code (EmberPow, the reward schedule with slow start, the fixed DAG size, the disabled assets system, checkpoints) passed every check. None of these findings lets anyone create coins, and none lets a remote attacker take coins without first gaining a hashrate majority. SA-05 could expose a wallet's seed, but only to someone who can already read the memory of that computer.

Three of these findings (SA-04, SA-11, SA-13) were kept private until fixed releases had been out for 14 days and the project's own nodes were updated, as the project's `SECURITY.md` describes. SA-17 was described in the v4.8.7 release notes on 16 December 2026, together with its fix. On 24 December 2026, 46 of the 49 node addresses connected to one of the project's public seed nodes ran v4.8.6 or later.

Node v4.8.9, released on 24 December 2026, fixes CVE-2024-52915, a known Bitcoin Core issue that this review found in the node, and adds a limit on side chain headers. It is recommended for everyone who runs a node. See [cve-matrix.md](cve-matrix.md).

## 2. Scope

**In scope:** the four repositories above at the listed commits:
- node: consensus, P2P, mempool, RPC, wallet;
- miner;
- solo pool, stratum proxy and block explorer in `nember/contrib/`;
- ElectrumX fork and `emberpow-py`;
- build, release and disclosure process;
- network health (hashrate distribution, confirmation advice).

**Out of scope:**
- **Operator infrastructure** (servers, hosting, DNS): reviewed privately, not published.
- **The light wallets** (Android, released on 14 December 2026, and web, released on 21 December 2026): not part of this review.
- **The website:** reviewed separately.
- **Community chat bots.**
- **Upstream Qt GUI code:** only known CVEs are checked, not a deep review.
- **Ravencoin and Bitcoin Core code that Nember did not change:** only known vulnerabilities (`cve-matrix.md`) and targeted tests.

## 3. Methodology

The checklist follows public reviews of similar projects (Quarkslab's review of Bitcoin Core, Least Authority and Trail of Bits reports, the CNCF self-assessment template). Each check in [checklist.md](checklist.md) names its evidence: a file and line, a test, or a command that repeats the result.

- **Manual review** of everything Nember changed against the upstream base (Ravencoin v4.8.0 and kawpowminer): consensus, proof of work, reward schedule, reorg protection, P2P, mempool, RPC, wallet, miner, pool tools.
- **Known vulnerabilities:** every vulnerability on Bitcoin Core's security advisories page (as of 24 December 2026) and the Ravencoin vulnerabilities known to us were mapped to their status in Nember ([cve-matrix.md](cve-matrix.md)).
- **Attack tests on regtest:** scripts for header spam, reorganisation attacks, malformed blocks and messages, RPC thread safety.
- **Sanitizers:** the node built with AddressSanitizer and UndefinedBehaviorSanitizer (clang 10) through all unit tests and the attack tests; ThreadSanitizer for the RPC thread test.
- **Fuzzing:** Ravencoin's `test_raven_fuzzy` under ASan and UBSan (5400 inputs, 18 message types) and a new libFuzzer harness for EmberPow (1 hour, 47 147 inputs, no crash).
- **Hostile peers for the miner:** the release binary against a local hostile pool (53 messages) and a fake update server.
- **Static analysis:** cppcheck 2.13 on the miner code Nember changed; bandit and pip-audit on the Python code; since 18 December 2026 GitHub CodeQL on `nember-miner`, `electrumx` and `emberpow-py`.
- **Supply chain:** pinned GitHub Actions, CycloneDX SBOMs, OSV-Scanner v2.2.2, OpenSSF Scorecard v5.2.1, a rebuild of the miner release.
- **Network health:** read-only measurements from a mainnet node (block producers, hashrate, node versions).

The review was done by the maintainer with an AI coding assistant, over about eight days. It is not independent: see the note at the top and section 9. A second review by someone outside the project is planned.

## 4. System overview and threat model

See [threat-model.md](threat-model.md).

## 5. Review by area

See [checklist.md](checklist.md) for every check, its status and its evidence.

## 6. Findings

Severity follows Bitcoin Core's classes, adapted to Nember:

| Severity | Meaning |
|---|---|
| Critical | Inflation, theft, consensus split, or remote code execution |
| High | Remote crash or denial of service with default settings |
| Medium | Needs non-default settings, or only degrades service |
| Low | Hard to exploit, or minor impact |
| Informational | No direct security impact; hardening advice |

Each finding also has a **difficulty** (Low, Medium, High): how hard it is to exploit.

The possible statuses are:
- **Fixed**, with the commit and release;
- **Partially fixed**;
- **Risk accepted**, with the reasoning;
- **Open**;
- **Won't fix**.

Vulnerabilities that could crash nodes or split the chain are published only after a fixed release is out and the project's nodes are updated.

| ID | Title | Component | Severity | Difficulty | Status |
|---|---|---|---|---|---|
| NEMB-SA-01 | Difficulty can be lowered by a majority miner through timestamps (timewarp) | node, consensus | Medium | High | Open |
| NEMB-SA-02 | Large blocks with legacy signature hashing can be slow to verify | node, consensus | Low | High | Open |
| NEMB-SA-03 | A long split between two well-connected halves does not heal by itself | node, reorg protection | Low | Medium | Risk accepted |
| NEMB-SA-04 | `pprpcsb` reads the KawPow template map without a lock (data race) | node, RPC | Low | Medium | Fixed in v4.8.6 |
| NEMB-SA-05 | Wallet seed stays in memory after the wallet is locked | node wallet | Low | High | Fixed in v4.8.6 |
| NEMB-SA-06 | Bundled libraries in the node are old (OpenSSL 1.1.1k, miniupnpc 2017, Qt 5.12) | node build | Informational | High | Open |
| NEMB-SA-07 | Releases are not signed and builds are not reproducible | release process | Low | High | Partly fixed (GPG-signed checksums since v4.8.6 / v1.2.8) |
| NEMB-SA-08 | Secret scanning off in two repositories; unused upstream workflows in `electrumx` | repositories | Informational | High | Fixed |
| NEMB-SA-09 | Security policy incomplete: no response time, severity levels, advisories; `electrumx` and `emberpow-py` lack their own policy | process | Informational | n/a | Partly fixed |
| NEMB-SA-10 | Single maintainer (bus factor 1) | process | Informational | n/a | Risk accepted |
| NEMB-SA-11 | Update check: a hostile chunked HTTP reply makes the miner allocate memory without limit (Linux) | miner | Low | High | Fixed in v1.2.8 |
| NEMB-SA-12 | Sanitizer reports in rarely reached code (fee-rate overflow above 92M NEMB, hash helpers) and two memory bugs in unit tests | node | Informational | High | Open |
| NEMB-SA-13 | A hostile pool can stop the miner with one message | miner | Low | High | Fixed in v1.2.8 |
| NEMB-SA-14 | Stratum proxy: one miner that stops reading stops work for all miners on the proxy | contrib tools | Low | High | Fixed in v4.8.6 |
| NEMB-SA-15 | Small network: a hashrate majority is cheap to obtain; protection relies on confirmations and the 60-block reorg limit | network | Informational | High | Risk accepted |
| NEMB-SA-16 | GUI launcher (beta) locks a serde_json version with known advisories | miner GUI | Low | High | Fixed in gui-v0.1.1-beta |
| NEMB-SA-17 | Reorg protection measured depth from the new block's parent, not from the fork point | node, reorg protection | Medium | High | Fixed in v4.8.7 |

### NEMB-SA-01: timewarp exposure of DGW

- **Where:** `src/pow.cpp:84-91`, `src/validation.cpp:4184`.
- **What:** DGW measures time only between the first and last block of its 180-block window, and the only lower bound on a timestamp is the median of the last 11 blocks. A miner with more than half of the hashrate can set timestamps so the window looks longer than it was and the difficulty falls. Verge suffered this class of attack in 2018.
- **Impact:** faster blocks and more coins for the attacker for as long as the attack lasts. The total schedule per block does not change. The attacker needs a majority of the hashrate, which on a small chain may be rentable (see section 7). EmberPow makes Ravencoin's rented KAWPOW hashrate unusable without a modified miner.
- **Fix options:** a soft fork that requires each block time to be no earlier than the previous block time minus a small margin; a new difficulty algorithm (LWMA or ASERT) would be a hard fork. Any change follows `doc/ALGORITHM-POLICY.md`.

### NEMB-SA-02: large blocks with legacy signature hashing

- **Where:** `src/consensus/consensus.h:19-22` (8 MB block limit inherited from Ravencoin), legacy sighash.
- **What:** a miner can fill a block with transactions whose legacy signature hashes take long to verify, so other nodes spend more time per block. The block size also allows the chain to grow fast if blocks are full.
- **Impact:** slower block validation; only a miner who finds a block can do it, and the miner pays the cost of building it.
- **Fix options:** a later soft fork limiting legacy sighash cost, in the style of Bitcoin's BIP54 (consensus cleanup).

### NEMB-SA-03: long honest split

- **Where:** `src/validation.cpp:4140` (reorg protection: 60 blocks / 4 peers / 12 h).
- **What:** if the network splits into two halves that each keep 4 or more connections and both mine more than 60 blocks, the halves refuse each other's chain after they reconnect.
- **Impact:** the chain stays split until node operators act. This is the trade-off for protection against deep reorg attacks.
- **Status:** risk accepted. The recovery procedure (`invalidateblock`, or one restart with `-maxreorg`) is documented in `doc/reorg-protection.md`.

### NEMB-SA-04: data race on the KawPow block template map

- **Where:** `src/rpc/mining.cpp` (v4.8.5): the global map `mapRVNKAWBlockTemplates` (`:40`).
- **What:** `getblocktemplate` writes and clears the map under `cs_main` (`:538`, `:721`, `:732`), but `pprpcsb`, the RPC a KawPow miner or stratum proxy uses to submit a solved block, reads it without a lock (`:860`, `:864`). When both calls run at the same time on different RPC threads (for example a proxy asking for a new template while a miner submits a solution), the node can crash or read a half-written block. The map is filled only when `-miningaddress` is set. The same code is in Ravencoin.
- **Impact:** low. Only someone who can call the node's RPC (local by default, password protected) can trigger it, and only on a node started with `-miningaddress`. Nodes with default settings, including every node the project runs, were not affected.
- **Evidence:** found by reading the code; confirmed with ThreadSanitizer. The new test `rpc_pprpcsb_threads.py` gave 11 reports on v4.8.5 (5 data races and 6 heap-use-after-free, 10 of them in `pprpcsb`) and none with the fix.
- **Fix:** `pprpcsb` now reads the map under `cs_main`, the same lock `getblocktemplate` uses. Released in v4.8.6 (pull request nember#24, commit `1ab5ba7eb`).

### NEMB-SA-05: wallet seed in memory after lock

- **Where:** `src/wallet/crypter.cpp:157` (`CCryptoKeyStore::Lock`), `src/keystore.h:66` (`g_vchSeed`), `src/wallet/wallet.cpp:1539` (`-mnemonic`).
- **What:** when an encrypted wallet with a BIP39 mnemonic is locked, the decrypted seed copy `g_vchSeed` is not erased, and the words and passphrase are released with `clear()`, which does not overwrite the memory. Passing `-mnemonic` or `-mnemonicpassphrase` on the command line makes them visible to other local users (process list) and in shell history.
- **Impact:** someone who can read the node's memory (local malware, a memory dump, swap) can recover the seed and all keys while the wallet is locked. A remote attacker cannot use this. The same code is in Ravencoin.
- **Fix options:** erase `g_vchSeed`, `vchWords` and `vchPassphrase` with `memory_cleanse` in `Lock()` and keep them in secure (locked) memory; document that `-mnemonic` belongs in a protected config file, not on the command line.
- **Status:** fixed in v4.8.6 (pull request nember#24, commit `1ab5ba7eb`). Locking the wallet wipes the decrypted seed, words and passphrase; `Unlock()` decrypts them again. The `-mnemonic` help now points to the config file. The new test `wallet_bip44_lock.py` scans the node's memory for the seed after `walletlock` and passes only with the fix.

### NEMB-SA-06: old bundled libraries in the node

- **Where:** `depends/packages/` at v4.8.5: OpenSSL 1.1.1k, miniupnpc 2.0.20170509, Qt 5.12.11, Boost 1.71.0, Berkeley DB 4.8.30, libevent 2.1.12, ZeroMQ 4.3.4.
- **What:** these are the versions Ravencoin 4.8.0 ships. OpenSSL 1.1 and Qt 5.12 no longer get public upstream fixes.
- **Impact:** limited with default settings. OpenSSL is used only for RNG seeding and BIP39 key stretching (see K3); miniupnpc runs only with `-upnp`; Qt only in the GUI wallet; libevent serves RPC on loopback. None of them parses P2P traffic.
- **Fix options:** update `depends` to maintained versions, starting with OpenSSL (3.5 LTS, as the miner already uses) and miniupnpc; test with the full unit and functional test suites before a release.

### NEMB-SA-07: unsigned releases, no reproducible build

- **Where:** GitHub releases of `nember` and `nember-miner`.
- **What:** every release has a `SHA256SUMS` file, but neither the binaries nor the checksum file are signed (no GPG signature, no Windows Authenticode signature), and no deterministic build lets others rebuild identical binaries.
- **Impact:** checksums detect a damaged download but not a release replaced by someone who controls the GitHub account. Windows users see warnings from SmartScreen and antivirus programs.
- **Rebuild test (miner v1.2.7, Linux):** same size, 436 125 bytes differ, all from three causes outside the miner code: the Hunter cache path, the OpenSSL build timestamp and random nvcc temporary file names (check G7).
- **Status:** partly fixed. Since node v4.8.6 and miner v1.2.8, every release has a `SHA256SUMS.asc` signed with the Nember release key. Windows binaries are still unsigned, and builds are not yet reproducible.
- **Fix options:** a project GPG key that signs `SHA256SUMS`; a Windows signing certificate (SignPath Foundation offers free signing for open-source projects); later a Guix-style reproducible build. For the miner the gap is small: set `HOME=/github/home` (or `-ffile-prefix-map`), `SOURCE_DATE_EPOCH` for OpenSSL, fixed nvcc temporary names, and pin the build image by digest.

### NEMB-SA-08: repository settings

- **Where:** `electrumx`, `emberpow-py`.
- **What:** at the time of the review, secret scanning and push protection were off in these two repositories (on in `nember` and `nember-miner`). `electrumx` carried two upstream workflows, one of them using `pull_request_target` with a secret; Actions were disabled for that repository and it held no secrets, so they could not run.
- **Fix options:** turn on secret scanning and push protection (free for public repositories); remove the unused workflows so they cannot become active by accident.
- **Status:** secret scanning and push protection were turned on in `electrumx` and `emberpow-py` on 10 December 2026. On 18 December 2026 the two unused upstream workflows in `electrumx` were disabled, and Actions there now allow only GitHub-owned actions with read-only tokens (needed for CodeQL). The workflow files were then removed, and both repositories got a Dependabot configuration (pull requests electrumx#2 and emberpow-py#1).

### NEMB-SA-09: security policy and advisories

- **Where:** `SECURITY.md` in each repository; GitHub Security Advisories.
- **What:** at the time of the review, the node and miner policies explained private reporting but gave no response time, no severity levels and no disclosure timeline. `electrumx` still pointed to upstream Electrum's policy, and `emberpow-py` had none; private vulnerability reporting was off in both. No GitHub Security Advisory had been published; fixes were explained in release notes and `doc/CHANGES.md`. `CONTRIBUTING.md` in `nember` was still Raven Core's text. No static analysis ran as part of the release process.
- **Status:** partly fixed. On 10 December 2026 the `SECURITY.md` of `nember` and `nember-miner` gained severity classes and a disclosure timeline (pull requests nember#23 and nember-miner#14). On 18 December 2026 `electrumx` and `emberpow-py` got the same policy (pull requests electrumx#2 and emberpow-py#1) and private vulnerability reporting was turned on in both. On 23 December 2026 `CONTRIBUTING.md` in `nember` was replaced with Nember's own text and `SECURITY.md` gained an e-mail contact. Still open: the policies give no fixed response time. With this report, GitHub Security Advisories are published for the findings that were kept private (SA-04, SA-11, SA-13).
- **Fix options:** state a response time in `SECURITY.md`; publish an advisory for every later fixed finding; run static analysis on the node before releases.

### NEMB-SA-10: single maintainer

- **What:** the project has one maintainer, who works with AI assistance. Reviews, releases and node operation depend on one person.
- **Status:** risk accepted for now and stated openly. The required number of pull request approvals goes up to one when a second maintainer joins (already planned in the repository rules).

### NEMB-SA-11: unbounded memory use in the update check

- **Where:** `libpoolprotocols/UpdateCheck.cpp`, function `dechunk()` (miner v1.2.7).
- **What:** when the version file arrives with HTTP chunked encoding, the bounds check `pos + size > _in.size()` can wrap around, because `size` is read with `stoul(..., 16)` and `unsigned long` is 64 bits on Linux. A chosen chunk size sends `pos` back to the same header, and the loop appends data to the output without end: a reply of about 50 bytes makes the miner allocate memory until `bad_alloc` or the Linux OOM killer stops it (or another process). On Windows `unsigned long` is 32 bits and the loop does not occur. No memory outside the buffer is read or written, so there is no code execution.
- **Impact:** low. Only whoever controls the update server's reply can trigger it: a compromise of the project's website or its CDN, or a user who points `NEMBER_UPDATE_URL` at an untrusted server. The check uses HTTPS with certificate verification. Pools cannot trigger it, and mining is not affected unless the process is killed.
- **Evidence:** a small test of `dechunk()` under ASan and UBSan, and the real v1.2.7 binary against a fake update server: memory passed 1 GB in 16 seconds; the fixed miner stopped at 149 MB.
- **Fix:** the check is now `size > _in.size() - pos` (no addition) and the decoded output has a size limit. Released in v1.2.8 (pull request nember-miner#15, commit `d4884d64e`).

### NEMB-SA-13: a hostile pool can stop the miner

- **Where:** `libpoolprotocols/stratum/EthStratumClient.cpp`, `libapicore/ApiServer.cpp`, `libpoolprotocols/getwork/EthGetworkClient.cpp`, `libethash-cl/CLMiner.cpp` (miner v1.2.7, inherited from kawpowminer).
- **What:** three ways to stop the miner from the network side:
  1. A job with an invalid value raised an error of a type that no handler caught, so the process ended.
  2. Some malformed JSON made the parser throw outside the `try` block. The same pattern was in the API server (off by default) and the getwork client. A stream without line breaks also made receiving slow; timeouts kept memory to about 290 MB.
  3. Found during static analysis (check G5): on the OpenCL path (AMD cards) the miner did not cap the number of solutions read from the GPU at the size of its buffer; the CUDA path does. A hostile pool could make the read fail, and mining stopped. OpenCL checks the bounds, so no memory is overwritten.
- **Details left out:** the code comes from kawpowminer, and other miners based on it may still have the same bugs. This report therefore does not give the exact messages that stop the miner.
- **Impact:** low. Only the pool the miner connects to, or a man in the middle on an unencrypted `stratum+tcp` connection, can do it. The result is a stopped miner; the payout address and the mined work cannot be changed. Pools reached over `stratum+ssl` with certificate verification are protected from a man in the middle.
- **Evidence:** the v1.2.7 release binary on an RTX 3050 against a hostile local pool: 53 messages after a valid login, 2 of them stopped the miner. The fixed binary: 0 of 53. The OpenCL part was not tested on an AMD card.
- **Fix:** jobs with invalid values are logged and discarded; JSON parsing is inside a `try` block that catches every error in all three places; a stratum line is limited to 64 KiB and the search for a line break covers only new data; the OpenCL path caps the count at the buffer size. Released in v1.2.8 (pull request nember-miner#15, commit `d4884d64e`).

### NEMB-SA-14: stratum proxy has no send timeout

- **Where:** `contrib/stratum-proxy/nember-stratum-proxy.py` (v4.8.5), the small solo-mining bridge between a node and miners on the same computer or home network. The solo pool is not affected.
- **What:** the proxy sends each new job to the miners one after another and waits for each send to finish with no time limit. A miner that stays connected but stops reading (a hung process, not a crashed one) eventually fills the buffers; from then on the proxy waits forever, no other miner gets new work and the proxy stops asking the node for templates. In a test with a fake node that handed out a new template on every poll, this happened after about 3 600 jobs (about 1 MB). At one block a minute that is several days.
- **Impact:** low. Only miners that can reach the proxy can cause it (by default 127.0.0.1; the guide allows a home-network address and says never to open the port to the internet). The effect is lost mining time, not lost coins. The proxy also has no limits on line length, message rate or idle time, which matters only if it is exposed beyond the home network.
- **Fix options:** use the solo pool's approach (`asyncio.wait_for` around `drain()`, drop the miner on timeout, send jobs in parallel with `asyncio.gather`), add the pool's line-length and idle limits, and add a functional test with a client that never reads.
- **Fix status:** fixed in v4.8.6 (pull request nember#22, commit `0e1629f4e`). Job broadcasts no longer wait for any miner; a miner with more than 256 KiB of unread data is dropped, replies wait at most 30 s, a new connection must log in within 30 s and lines are limited to 4 KiB. In the same test the honest miner kept receiving jobs for 150 s and the silent miner was dropped after 8 s.

### NEMB-SA-15: a hashrate majority is cheap

- **Where:** the network as a whole (section 7).
- **What:** on 10 December 2026 the network hashrate was about 388 MH/s, the output of about 41 RTX 3050 cards. On 23 December it was about 1.7 GH/s, about 180 such cards. Anyone who brings more for a few hours can reverse recent blocks.
- **Impact:** payments with fewer than 60 confirmations can be reversed. From 60 blocks, nodes with at least 4 connections and a recent tip refuse the reorganisation (`doc/reorg-protection.md`), so deeper history is protected for well-connected nodes, but a long attack can still split the network.
- **Fix options:** none in code; this is the state of any young proof-of-work coin. Keep the 60-confirmation advice for services, keep the explorer's reorganisation warnings public, and revisit the advice as hashrate grows.

### NEMB-SA-16: GUI launcher dependencies with known advisories

- **Where:** `nember-miner` repository, `gui/Cargo.lock` (graphical launcher, release `gui-v0.1.0-beta`; the miner itself is not affected).
- **What:** the lock file pins `serde_json` 1.0.154, which has three RustSec advisories (RUSTSEC-2026-0649, -0650, -0659), one of them a stack overflow when parsing deeply nested untrusted JSON. Three D-Bus crates pulled in by the GUI toolkit on Linux (`zbus_names`, `zvariant`, `zvariant_derive`) are marked unmaintained. Found by OpenSSF Scorecard and confirmed with OSV-Scanner v2.2.2.
- **Impact:** low. The launcher parses JSON only from the project's explorer over HTTPS and from the local miner API, so only a compromised explorer or local process could feed it hostile input, and the result would be a crash of the launcher, not of the miner.
- **Fix:** `serde_json` 1.0.157 in gui-v0.1.1-beta (pull request nember-miner#16, commit `c6fdcda16`). A rescan on 18 December 2026 shows only the three "unmaintained" notices (RUSTSEC-2026-0370, -0371, -0372), which are not known vulnerabilities. Still open: run `cargo audit` (or OSV-Scanner) in the GUI build, and replace the D-Bus crates when the toolkit moves on.

### NEMB-SA-17: reorg protection measured from the parent, not the fork point

Found after the main review, in the project's code review of 16 December 2026, and fixed in the next release. It is listed here because it concerns the protection described in NEMB-SA-03 and NEMB-SA-15.

- **Where:** `src/validation.cpp`, `ContextualCheckBlockHeader()` (v4.8.6 and earlier; inherited from Ravencoin).
- **What:** the deep-reorganisation rule (`-maxreorg`, 60 blocks) measured the depth from the new block's parent. An attacker with more hash power could keep a private chain one block behind the public chain and hand each block to nodes as soon as it was mined. Each block stayed under the limit, and once the private chain had more work the nodes switched to it with a reorganisation much deeper than 60 blocks.
- **Impact:** medium. It removed the protection described in NEMB-SA-03 and NEMB-SA-15 against an attacker who already has a hashrate majority. It did not allow anything without such a majority.
- **Fix:** the depth is now measured from the point where the new block's chain leaves the active chain (`chainActive.FindFork()`). The new test `feature_reorg_trickle.py` fails on v4.8.6 and passes with the fix; block validity rules did not change. Released in v4.8.7 (pull request nember#33, commit `a519d69ef`; `doc/CHANGES.md` entry 14).

### NEMB-SA-12: sanitizer reports in rarely reached code and in tests

- **Where:** node v4.8.5, found by the AddressSanitizer, UndefinedBehaviorSanitizer and ThreadSanitizer runs (checks P4, P5).
- **What:** none of these is reachable by a remote peer in a harmful way, and none changes consensus results.
  - `policy/feerate.cpp:19`: the fee rate is computed as `fee * 1000 / size` in a signed 64-bit integer. It overflows for a fee above about 92 million NEMB. Ravencoin's `MAX_MONEY` (21 billion coins) is 1000 times Bitcoin's, so the margin Bitcoin has does not exist here. The total NEMB supply after 20 years is about 102 million, so such a fee is not realistic; the result is only used for fee-rate display and mempool ordering.
  - `crypto/sha1.cpp:167`, `crypto/ripemd160.cpp:260`: hashing an empty input computes `data + 64` on a null pointer in a loop condition. The value is never used. Same code as in Bitcoin Core, where the comparison was later rewritten.
  - `algo/simd.c:265`, `algo/sph_types.h:1492,1661` (X16R, used only for the genesis block): left shift of negative values and unaligned 32-bit stores. Defined in practice on x86 and ARM compilers.
  - A lock-order-inversion between the asset message-channel scan at startup and the state flush at shutdown. Both run on the main thread, so no deadlock can happen today. Inherited from Ravencoin.
  - Test code only: `test/checkqueue_tests.cpp:529` reads a local variable after its scope ends, and `test/script_P2PKH_tests.cpp:54,61` reads past the end of a test array (`sizeof(missing)` used for `missing2`, with the compiler warning silenced). Under a sanitizer these abort the unit test run and make every later test fail.
- **Fix options:** use a 128-bit intermediate or a range check in `CFeeRate`; take the Bitcoin Core fixes for the hash loops and `checkqueue_tests`; fix the array size in `script_P2PKH_tests`; add a sanitizer build to the release checks so new reports show up early.

## 7. Hashrate and 51% risk

Measured on 10.12.2026 from a v4.8.5 mainnet node, read-only.

**Who makes the blocks (N1).** In the last day (blocks 10103-11542), 57.3 % of blocks carry `/nember-solo/`, the default tag of the project's solo-pool software, which many independent miners run on their own nodes; 36.7 % come from `pool.nember.org`, the public pool run by the project; three other tags share the rest. Rewards went to 29 different addresses, the largest 9.6 %; at least 7 addresses are needed to pass half. A sample of every 10th block since block 1 gives the same picture. Hashrate is spread over many miners, but the project pool builds more than a third of the blocks; it should not grow towards half.

**What a majority costs (N2).** On 10 December the network hashrate was about 388 MH/s. One RTX 3050 does about 9.5 MH/s on EmberPow (miner v1.2.8 release notes), so an attacker needed to bring about 41 such cards, or fewer high-end cards. EmberPow is not KawPow: hashrate bought on KawPow markets mines the wrong algorithm and cannot be pointed at Nember. An attacker needs GPUs that run the Nember miner: their own, rented cloud GPUs or rented rigs. Public profitability tables value KawPow mining at well under one cent per MH/s per day, so the hardware needed for a few hours costs little more than a hobby budget. This is recorded as NEMB-SA-15.

**Confirmations (N3).** Services should credit deposits after **60 confirmations** (about one hour), on a node with well over 4 connections, and look at the explorer's reorganisation page before large credits. Below 60 any majority can reverse a payment. From 60, well-connected nodes with a recent tip refuse to reorganise (`doc/reorg-protection.md`), so the attacker must win within the first hour and in public view. Nodes with fewer than 4 connections and nodes syncing from zero are not protected.

**Nodes and seeds (N4).** One DNS seed (`seed.nember.org`, 2 records) and two public seed nodes, both run by the project; no fixed seeds yet. One seed node had 33 connections from 25 addresses running versions 4.8.3 to 4.8.5. Fixed seeds and an independently run second DNS seed would remove the dependence on the project for finding peers.

**Update, 23 December 2026.** The network has grown: about 1.7 GH/s over the last day, or about 180 RTX 3050 cards. In the last 1440 blocks the largest pool tag built 29.9 % of the blocks and `pool.nember.org` 25.0 %. Rewards are more concentrated than on 10 December: the largest address received 16.1 % of the last day's blocks and 29.9 % of the last week's, and 3 addresses together passed half of the week's blocks (an address can belong to a pool). Current figures: https://explorer.nember.org/network. The advice does not change: a majority is still affordable for a determined attacker.

## 8. Recommendations

In order of priority:

1. **Consensus hardening (SA-01, SA-02):** prepare a soft fork that limits backward timestamps and the cost of legacy signature hashing, following `doc/ALGORITHM-POLICY.md` (public proposal, testnet first, at least four weeks' notice).
2. **Bundled libraries (SA-06):** update `depends`, starting with OpenSSL 3.5 LTS and miniupnpc, and run the full unit and functional tests before release.
3. **Release integrity (SA-07):** keep signing `SHA256SUMS`; add Windows code signing (SignPath Foundation) and make the miner build reproducible.
4. **Process (SA-09):** publish a GitHub Security Advisory for every future fixed finding, and state a response time in `SECURITY.md`.
5. **Known upstream issues:** v4.8.9 limits cheap side chain headers; port Bitcoin Core's complete solution (headers presync, 24.0) in a later node release. See [cve-matrix.md](cve-matrix.md).
6. **Ongoing checks:** a sanitizer build and the EmberPow fuzzer before each node or miner release (SA-12); CodeQL for the node repository; `cargo audit` in the GUI build.
7. **Network:** keep the 60-confirmation advice for services; add fixed seeds and an independently run DNS seed (section 7, N4).
8. **People (SA-10):** a second maintainer, and an independent review of this report.

## 9. Limitations and disclaimer

This report describes the code at the listed commits on the date above. It does not guarantee that the software is free of vulnerabilities, and it does not claim to list every problem found or fixed in the project. It is not an independent audit and not investment advice.

## 10. Appendices

- [cve-matrix.md](cve-matrix.md): known upstream vulnerabilities and their status in Nember.
- [threat-model.md](threat-model.md).
- Fix pull requests: nember#22, nember#24, nember#33, nember#58, nember-miner#15, nember-miner#16.
- Tool output (sanitizer, fuzzing, Scorecard, OSV logs) is kept by the maintainer and available on request; the commands to repeat each check are in [checklist.md](checklist.md).
