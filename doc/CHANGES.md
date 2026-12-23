Nember changes from Ravencoin
=============================

This file records every change that affects consensus (block validity, rewards,
proof of work, network rules) or chain identity (names, ports, network magic,
address prefixes, genesis blocks). Each entry says **what** changed, **why**, and
**how it was tested**. Newest entries go on top.

Base
----

- **Upstream:** Ravencoin Core `v4.8.0`
  (commit `22549129888d02e0e08fcdb9f96f3c699167e774`, released 2026-08-19).
- **Source:** https://github.com/RavenProject/Ravencoin/releases/tag/v4.8.0

Entries
-------

### 20. Checkpoint and minimum chain work at block 30000 (v4.8.9, 2026-12)

- **What:** mainnet checkpoint at block 30000
  (`0000000000df9c6b5e303659b1edb0720b3a249b084d2f5cbd819ef9f620531f`),
  `nMinimumChainWork` set to the chain work at that block
  (`0x83a8462247141`), `defaultAssumeValid` set to that block, and
  `chainTxData` updated (2 808 045 transactions up to that block, 0.0299
  transactions per second over the 2880 blocks before it). The values were
  read from four nodes on three machines and agree. The checkpoints at blocks
  5000, 10000 and 20000 stay.
- **Why:** the usual step before each release, as in entry 15.
- **Consensus impact:** nodes refuse any chain that does not contain block
  30000 with the hash above. Block 30000 was more than 1000 blocks deep when
  it was chosen, far below the 60-block reorganisation limit, so the real
  chain is not affected. Nodes with and without this change stay on the same
  chain.
- **Testing:** unit tests, functional tests and a sync of mainnet from zero.

### 19. Limit on side chain headers (2026-12)

- **What:** the node counts the block headers a peer sends that do not make
  the best header chain longer by as much work as they contain. After more
  than 4000 such headers (the count goes down by one a minute) the peer is
  disconnected; an inbound peer is also banned for the usual time. After 100000 of them from
  all peers since the start, the node ignores headers from inbound peers that
  do not lead to a chain with more work than the best one. Headers, compact
  blocks and full blocks all count. The options are `-maxpeersideheaders` and
  `-maxsideheaders`; whitelisted and manually added peers are not
  disconnected.
- **Why:** the node keeps every valid header in memory and on disk, also from
  chains that never become the best one. Before, a peer could add such headers
  without a limit after the last checkpoint. This is a limit and not the
  complete solution of Bitcoin Core 24.0 (bitcoin/bitcoin#25717).
- **Consensus impact:** none. Block validity rules are the same, and a chain
  with more work is still accepted. Once the total limit is reached, an
  inbound peer has to show more work within one message (up to 2000 headers);
  peers the node chose itself can still send a longer chain in several steps.
- **Testing:** the new `p2p_side_headers.py` fails without the change and
  passes with it.

### 18. Small robustness fixes (2026-12)

- **What:**
  - `getassetdata` requests are ignored, because assets are not active on this
    chain. Before, the node looked every requested name up.
  - Several log messages that a peer can repeat are written only with
    `-debug=net`, and request addresses in the HTTP debug log are cleaned and
    shortened (CVE-2018-20586).
  - On 64-bit Linux the node uses at most two memory arenas of the C library
    and so gives memory back after large RPC replies. The environment variable
    `MALLOC_ARENA_MAX` still overrides this.
  - When many transactions wait to be announced, more are announced at a time
    (as in bitcoin/bitcoin#27610).
  - Transactions of 64 bytes or less are not relayed or mined
    (CVE-2017-12842, as in Bitcoin Core).
  - `-peerbloomfilters` is off by default, as in Bitcoin Core since 0.19.
- **Consensus impact:** none. The transaction size rule is a relay and mining
  policy: a block that contains such a transaction is still valid.
- **Testing:** the new `p2p_getassetdata.py`; unit tests and all functional
  tests on a node with and without these changes.

### 17. Larger limit for incoming messages (2026-12)

- **What:** `MAX_PROTOCOL_MESSAGE_LENGTH` in `net.h` is 8,500,000 bytes
  instead of 4,000,000.
- **Consensus impact:** none. Block validity rules are the same.
- **Testing:** two nodes on regtest; unit tests.

### 16. One getheaders reply per inv message (2026-12)

- **What:** `net_processing.cpp` answers an `inv` message with at most one
  `getheaders`, for the last unknown block in it, instead of one for every
  unknown block. This is Bitcoin Core's fix (pull request
  bitcoin/bitcoin#18962, released in Bitcoin Core 0.20).
- **Why:** CVE-2024-52915. One `inv` may list 50000 blocks, and each made-up
  hash got its own reply of up to about 1 kB. A peer that did not read the
  replies made the node hold them in memory, about 50 MB per connection.
- **Consensus impact:** none. Block validity rules and the network protocol
  are the same, and nodes with and without this change stay on the same chain.
- **Testing:** the new `p2p_inv_getheaders.py` fails without the change and
  passes with it; unit tests and the functional tests in the pull request.

### 15. Checkpoint and minimum chain work at block 20000 (v4.8.7, 2026-12)

- **What:** mainnet checkpoint at block 20000
  (`00000000034542ddbc7402edf930fdd3038ac0bafccdfeac25ae7ac2b0db299a`),
  `nMinimumChainWork` set to the chain work at that block
  (`0x2d9122c6cf3e4`), `defaultAssumeValid` set to that block, and
  `chainTxData` updated (2 792 487 transactions up to that block, 0.0224
  transactions per second over the 2880 blocks before it). The values were
  read from five nodes on three machines that synced the chain independently,
  and agree. The checkpoints at blocks 5000 and 10000 stay.
- **Why:** the usual step before each release, as in entry 13.
- **Consensus impact:** nodes refuse any chain that does not contain block
  20000 with the hash above. Block 20000 was more than 1100 blocks deep when
  it was chosen, far below the 60-block reorganisation limit, so the real
  chain is not affected. Nodes with and without this change stay on the same
  chain.
- **Testing:** a node with this change syncs mainnet from an empty data
  directory to the tip; functional tests as in the pull request.

### 14. Reorganisation depth measured from the fork point (v4.8.7, 2026-12)

- **What:** the deep-reorganisation rule (`-maxreorg`, 60 blocks,
  `ContextualCheckBlockHeader()` in `src/validation.cpp`) measures the depth
  from the block where the new block's chain leaves the node's active chain
  (`chainActive.FindFork()`), instead of from the new block's parent.
- **Why:** measured from the parent, an attacker with more hash power could
  keep a private chain one block behind the public one and hand each block to
  nodes as soon as it was mined. Every single block then stayed under the
  limit, and once the private chain had more work the nodes switched to it
  with a reorganisation far deeper than 60 blocks. The rule came from
  Ravencoin with this gap (found in the code review of 2026-12-16).
- **Consensus impact:** none for block validity. This is a rule of each node
  (`doc/reorg-protection.md`). For a block whose parent is on the active chain
  the result is exactly as before. A node now also refuses blocks of a side
  chain that leaves the active chain 60 or more blocks below the tip, under the
  same conditions as before (at least 4 connections, tip less than 12 hours
  old). Nodes with and without this change agree on the chain unless such an
  attack happens.
- **Testing:** new `test/functional/feature_reorg_trickle.py` (victim with
  `-maxreorg=10`, attacker hands over its chain block by block, one behind,
  then overtakes 13 blocks after the fork): fails on 4.8.6 (the victim
  switches chains), passes with this change; a 3-block reorganisation is still
  accepted. `feature_maxreorgdepth.py` and `feature_reorg_attack.py` give the
  same results as before.

### 13. Checkpoint and minimum chain work at block 10000 (v4.8.6, 2026-12)

- **What:** mainnet checkpoint at block 10000
  (`00000000059b05b8bbceb473519f0fb55b82d7ee096cf3f6d3318d6c53d1e25c`),
  `nMinimumChainWork` set to the chain work at that block
  (`0xd7a5e134e547`), `defaultAssumeValid` set to that block, and
  `chainTxData` updated. The values were read from two nodes that synced the
  chain independently, and agree. The checkpoint at block 5000 stays.
- **Why:** the usual step before each release (as in Bitcoin Core's release
  process): a new node ignores header chains with less work than the real one
  and skips signature checks below a block everyone already accepts.
- **Consensus impact:** nodes refuse any chain that does not contain block
  10000 with the hash above. Block 10000 was more than 2000 blocks deep when
  it was chosen, far below the 60-block reorganisation limit, so the real
  chain is not affected. Nodes with and without this change stay on the same
  chain.
- **Testing:** see the pull request and the release notes.

### 12. Cheaper rejection of bad headers, no peer clock adjustment (v4.8.5, 2026-12-07)

- **What:** three changes, each in its own commit:

  | Issue | Change |
  | --- | --- |
  | The KAWPOW hash ran before the parent, declared height and difficulty checks. A header or block with any declared `nHeight` made the node build the DAG epoch context for that height (about 1 s of CPU each) before rejecting it | `AcceptBlockHeader` and `ProcessNewBlock` now check the parent and run `ContextualCheckBlockHeader` first. A header that reaches the PoW check and fails it is scored 100 (was 50) |
  | Peers could move the node's clock by up to 70 minutes, while DGW only accepts blocks up to 12 minutes ahead | `-maxtimeadjustment` defaults to 0, as in Bitcoin Core 27. The clock warning stays |
  | Below the last checkpoint only the cheap header hash over a sender-chosen `mix_hash` was checked, so a sibling of the checkpoint block (and with `-checkpoints=0` any header below it) needed no real work (open upstream: Ravencoin PR #1329/#1330) | the shortcut is gone; a block at a checkpoint height must have the checkpointed hash |

- **Why:** the first two let anyone reach the node over the public P2P port and
  waste its CPU or skew its clock; the third closes a gap below the checkpoint
  found in the same review of Ravencoin-specific code.
- **Consensus impact:** for the existing chain, none: every block on it passes
  the new checks (a node synced it from zero, see Testing). The rules are
  stricter only for alternative blocks below the last checkpoint, which the
  checkpoint already made unusable. The rest is the order of checks, ban scores
  and the clock default. Nodes with and without these changes stay on the same
  chain.
- **Not changed after review:** two further ideas were dropped from this
  release. Rejecting null asset data outputs in the mempool is not needed:
  v4.8.4 already refuses all three kinds there (tested on regtest). Not
  penalising headers past `-maxreorg` was only half a fix, because the
  unconnecting-headers path still bans the peer; it needs its own design.
- **Testing:**
  - Linux build and all unit tests pass (local copy of the CI job).
  - Functional tests: `feature_maxreorgdepth`, `feature_reorg_attack`,
    `feature_minchainwork`, `p2p_disconnect_ban`, `rpc_invalidateblock`,
    `rpc_preciousblock` pass. Eight inherited tests fail and two
    (`feature_block`, `p2p_invalid_block`) give no result, exactly the same
    way with v4.8.4.
  - Attack script against a copy of mainnet data (height 5333), v4.8.5 vs
    v4.8.4: headers with a false declared height are rejected in 0.05 s with
    `bad-blk-height` (v4.8.4: 0.9 s each, `high-hash`); blocks with an
    unknown parent in 0.00 s with `prev block not found` (v4.8.4: 0.9 s);
    a sibling of checkpoint block 5000 gets `checkpoint-mismatch`; five peers
    60 minutes ahead leave `timeoffset` at 0 (v4.8.4: 3600).
  - A new node synced mainnet from zero to block 7936 in about 100 s with full
    checks; its tip matches the public explorer.
  - Re-sending already known blocks costs 0.01 s each, as in v4.8.4.
  - Windows cross-build passes.

### 11. Checkpoint and minimum chain work; more security fixes (v4.8.4, 2026-12-05)

- **What:**
  - Mainnet checkpoint at block 5000
    (`0000000005cfc8232992e1ad39ab8dcb08760dc1c04bd0f24a43c71177346f79`),
    `nMinimumChainWork` set to the chain work at that block
    (`0x406e6973daeb`), `defaultAssumeValid` set to that block, and
    `chainTxData` filled in. The values were read from two nodes that synced
    the chain independently, and agree.
  - Three more fixes from Bitcoin Core, each in its own commit:

    | Issue | CVE | Change |
    | --- | --- | --- |
    | A peer can flood the node with `addr` messages | CVE-2024-52919 | each peer gets a token bucket of 0.1 addresses per second (cap 1000), addresses beyond it are dropped before they are stored or relayed, whitelisted peers are exempt (idea of Bitcoin Core PR #22387); counters `addr_processed` and `addr_rate_limited` in `getpeerinfo` |
    | A mutated block from one peer clears the download state other peers rely on | CVE-2024-52921 | a block whose transactions do not match its merkle root (or is otherwise mutated) is rejected and the sender punished before it touches the download state, and only the peer we asked for the block may clear its in-flight entry (Bitcoin Core PRs #27608, #29412) |
    | The wallet fetches and opens BIP70 payment requests from URLs | CVE-2024-52918 | `nember-qt` shows a warning for such links and files and does not download or parse them (Bitcoin Core removed BIP70 in 0.20); plain `nember:` address links work as before |

  - `KAWPOWHash()` and `getkawpowhash` use the shared, thread-safe ethash
    epoch context (PR #14). Before, several RPC threads could replace the
    context while another thread was hashing with it, and `nemberd` crashed
    (SIGSEGV) when a pool sent shares right after start.
- **Why:** with no checkpoint and `nMinimumChainWork = 0`, a peer can feed a
  new node a long chain of cheap headers and fill its memory
  (CVE-2019-25220, CVE-2024-52916). The checkpoint and minimum chain work make
  a syncing node ignore header chains with less work than the real one. The
  other fixes close known remote crash or resource issues.
- **Consensus impact:** the checkpoint makes nodes refuse any chain that does
  not contain block 5000 with the hash above. Block 5000 was more than 300
  blocks deep when it was chosen, far below the 60-block reorganisation limit,
  so the real chain is not affected. All other changes leave block and
  transaction validity unchanged; nodes with and without them stay on the same
  chain.
- **Testing:** see the pull request and the release notes.

### 10. P2P security fixes from Bitcoin Core (2026-12-03)

- **What:** Ravencoin v4.8.0 is based on Bitcoin Core 0.15 and never took the
  P2P fixes Bitcoin Core disclosed later. Five of them are backported, each in
  its own commit:

  | Issue | CVE | Change |
  | --- | --- | --- |
  | Second BLOCKTXN for a block hits an assert and stops the node | CVE-2024-35202 | `PartiallyDownloadedBlock::FillBlock` returns `READ_STATUS_INVALID` instead of asserting (Bitcoin Core PR #26898) |
  | Script check threads may read freed `txdata` after an early return in `ConnectBlock` | CVE-2024-52911 | `CCheckQueueControl control` is declared after `txdata`, so it is destroyed (and waits for the threads) first (Bitcoin Core PR #31112) |
  | A peer's time near `INT64_MIN` overflows the time offset and passes `-maxtimeadjustment` | CVE-2024-52912 | saturating offset in the `version` handler and an `abs64` that cannot return a negative value |
  | One transaction can make the node validate the same orphans again and again | CVE-2024-52914 | each orphan gets at most one final check per incoming transaction (partial mitigation; Bitcoin Core's full fix in 0.18 is a larger refactor) |
  | Automatic bans let a peer with many addresses grow the ban list without limit | CVE-2020-14198 | automatic bans stop at 50,000 entries (expired ones are swept first); the peer is still disconnected; manual `setban` is not limited |

- **Why:** the P2P port is public, and these issues let a remote peer crash a
  node, split it from the network or waste its CPU and memory.
- **Consensus impact:** none. Block and transaction validity rules are
  unchanged; only P2P handling, peer time and memory safety change. Nodes with
  and without these fixes stay on the same chain.
- **Testing:** new unit test in `blockencodings_tests` (a second `FillBlock`
  returns `READ_STATUS_INVALID`); full Linux build and `make check` pass.
  `rpc_setban.py` passes. `p2p_compactblocks.py`, `p2p_disconnect_ban.py`,
  `mempool_packages.py` and `p2p_timeouts.py` fail in exactly the same way on
  the build before these changes (inherited Ravencoin tests: segwit deployment
  and fixed test times), so they say nothing about this change. A node from
  this build synced mainnet from scratch to block 977 with the same block hash
  as the public explorer (`00000000055a9c9a…d01d654`).

### 9. Mainnet genesis block (launch day, 2026-12-02)

- **What:** the mainnet genesis gets its final message and time and is mined
  again with `NEMBER_MINE_GENESIS=main nemberd`:

  | Field | Value |
  | --- | --- |
  | Message | "Al Jazeera 02/Dec/2026 Deadly floods across southern California and northern Mexico" |
  | Time | `1796230800` = 2026-12-02 17:00:00 UTC (launch moment) |
  | Bits | `1e00ffff` |
  | Nonce | 11018757 |
  | Hash | `00000010b16f7627ed7a7f1459fbffb84426f4aa49f04950940e400309fa2aa1` |
  | Merkle root | `60e8017a69f5f6bd3765d4afab9029d245ba71523e2fb0fa5aa5c984687e921c` |

  The headline was published on 2026-12-02 (Al Jazeera, 08:49 UTC):
  https://www.aljazeera.com/video/newsfeed/2026/12/2/deadly-floods-across-southern-california-and-northern-mexico
  It names no person. KAWPOW activation follows the time (`1796230801`).
- **Why:** the headline shows that no block of this chain could have been
  mined before 2026-12-02. The time is the launch moment, so nodes give block
  templates from the start (entry 8), and no block can be valid before it.
- **Consensus impact:** this is the mainnet chain. Every mainnet node must run
  a build with this genesis; the placeholder genesis from entry 5 is gone.
  Testnet and regtest are unchanged.
- **Testing:** `main_tests/nember_genesis_test` checks the new hash, merkle
  root and time; unit tests pass.

### 8. Mainnet preparation: own genesis time, DNS seed, SLIP-0044 coin type

- **What:**
  - Mainnet gets its own genesis time constant, `NEMBER_MAIN_GENESIS_TIME`
    (still the placeholder `1795737600` = 2026-11-27 00:00 UTC). Testnet and
    regtest keep `NEMBER_GENESIS_TIME`. On launch day the mainnet time becomes
    the launch moment, together with the news headline, and the block is mined
    again; KAWPOW activation follows it (`genesis time + 1`).
  - One DNS seed on mainnet: `seed.nember.org`. The name points at the public
    seed node, so its address can change without a new release. There are no
    fixed seeds; `addnode` keeps working.
  - SLIP-0044 coin type `1036` for HD wallet paths (`m/44'/1036'/...`) instead
    of Ravencoin's `175`. `1036` was free in the SLIP-0044 registry on
    2026-12-01; the registration request is sent when the code is public.
    Testnet and regtest keep `1` (any testnet).
  - The mainnet parameters are final for launch: 60 s blocks, 25 NEMB,
    halving every 2,102,400 blocks, tail reward 1 NEMB, slow start over
    20,160 blocks, no premine, no developer fund. The open question in entry 5
    (a GPU finds the first 180 blocks in seconds) is answered by the slow start
    (entry 6): those blocks pay almost nothing.
- **Why:**
  - A node treats a chain whose tip is more than a day old as still
    downloading and gives miners no block templates. A trial on a server
    showed this with the testnet genesis from 2026-11-27, so the mainnet
    genesis must carry the launch time.
  - New nodes need a way to find the network without hand-written addresses.
  - The coin type is part of every wallet's key path. It cannot change after
    launch without breaking wallet restores, so it is set before launch.
- **Consensus impact:** None yet: the mainnet genesis hash is unchanged until
  launch day. The coin type and DNS seed are not consensus rules.
- **Testing:** `main_tests/nember_genesis_test` now checks each network's own
  genesis time; unit tests pass. A trial node on a server (testnet) gave block
  templates only with at least one peer and a tip less than a day old; with
  both, a GPU miner found blocks over the internet and the explorer's supply
  check matched the schedule.

### 7. EmberPow: Nember's own KAWPOW variant with a fixed 2.5 GiB DAG (stage 3)

- **What:** three changes in `src/crypto/ethash/lib/ethash/`; the ProgPoW
  algorithm itself (period, registers, lanes, cache and math operations) is
  unchanged.
  - **Signature** (`progpow.cpp`): the 15 words mixed into the start and end of
    every hash spell `NEMBER-EMBERPOW` instead of Ravencoin's `rAVENCOINKAWPOW`.
  - **Epoch seed** (`ethash.cpp`): the seed chain starts at
    `keccak256("Nember")` =
    `365192176ad66433db1f0fb78263a0546db6647a964ba5c7b15d702c35fa7695` instead
    of 32 zero bytes; each next epoch is still `keccak256(previous seed)`.
    `find_epoch_number()` starts its search, and its thread-local cache, from
    the same seed, so a Ravencoin seed is never mistaken for a Nember epoch.
  - **Fixed size** (`ethash.cpp`): the DAG and light cache always have the
    ethash size of epoch 192: **20,971,507 × 128 B = 2,684,352,896 B (2.5 GiB)**
    and **655,357 × 64 B = 41,942,848 B (40 MiB)**. The content still changes
    every 7,500 blocks; only the size is frozen.
  - The solo-mining proxy (`contrib/stratum-proxy`) sends the new seed to the
    miner.
- **Why:**
  - Ravencoin's KAWPOW hashrate, including rented hashrate, cannot be pointed
    at Nember without a new miner, which protects a small chain from the most
    common 51% attack (rented hashpower). The miner stays free and open source.
  - Old cards stay in for good: Ravencoin's DAG grows by 8 MiB per epoch and
    4 GB cards stopped working with it on Windows at about 3.5 GB. At 2.5 GiB a
    4 GB card keeps 1–1.4 GB free even on a desktop PC. Ethereum Classic made the
    same choice (ECIP-1099, 2.47 GB) in 2020. The owner chose 2.5 GiB, the name
    EmberPow and the 7,500-block epoch on 2026-11-28.
  - 3 GB cards fit only on Linux, because Windows reserves part of their memory.
- **20 years ahead:** at ~525,600 blocks a year the chain reaches epoch ~1,400
  after 20 years; `find_epoch_number()` searches 30,000 epochs (~428 years).
  The DAG and the node's 40 MiB verification cache never grow, so the hardware
  needed to mine and to run a node stays the same. Any future change follows
  `doc/ALGORITHM-POLICY.md`.
- **Compatibility:** unmodified KAWPOW miners (kawpowminer, T-Rex, etc.) cannot
  mine Nember: they do not know the seed chain and produce wrong hashes.
  `nember-miner` gets the same change in its own repository.
- **Testnet:** all existing blocks after genesis are invalid under EmberPow, so
  the private testnet restarts again from the same genesis block (genesis is
  X16R and unaffected; regtest stays on X16R).
- **Tested:**
  - `progpow_test_vectors.hpp`: the 13 Ravencoin test inputs plus blocks 1,
    7,499, 7,500 and 10,512,000 (~20 years), with EmberPow results.
    `kawpow_hash_and_verify` checks hash and verify for all 17.
  - `kawpow_tests` values for the L1 cache, the empty-header hash, block 30,000
    and the nonce search were recomputed for EmberPow.
  - `emberpow_fixed_dag_and_seed` (new): same DAG and cache size at epochs 0,
    1, 192, 1,000, 1,401, 29,999 and 100,000; seeds of epochs 0 and 1;
    `find_epoch_number()` for Nember seeds; Ravencoin's epoch 0 and 1 seeds are
    rejected.
  - The same harness built against the unmodified Ravencoin code reproduces the
    official Ravencoin vectors, which shows the harness itself is correct.
  - The sizes and seeds were also computed independently in Python.

### 6. Slow start: the block reward ramps up over the first 20,160 blocks

- **What:**
  - New consensus parameter `nSubsidySlowStartInterval`
    (`src/consensus/params.h`): **20,160** on mainnet and testnet (two weeks of
    60-second blocks), **0** (off) on regtest.
  - `GetBlockSubsidy()` (`src/validation.cpp`): for heights below the interval
    the reward is `full reward * height / 20160`, so block 1 pays
    0.00124007 NEMB, block 10,080 pays 12.5 NEMB and block 20,160 onwards pays
    the full 25 NEMB. The 1 NEMB tail floor does not apply during the ramp.
    Halving and tail reward are unchanged.
  - Total supply is about **252,000 NEMB lower** (one week of rewards, about 0.25%).
- **Why:** a new chain starts at the proof-of-work limit, and Ravencoin's DGW
  difficulty needs many blocks to catch up with the real hashrate (it averages
  the last 180 blocks and keeps the limit for the first 180). On the private
  testnet a single RTX 3050 mined blocks 1–180 in 48 seconds and blocks 1–400
  in 5 minutes, still at ~3 s per block. At launch, anyone arriving with large
  rented hashrate could take tens of thousands of NEMB in minutes, which goes
  against the fair-launch principle. With the slow start the first 2,000
  blocks pay under 2,500 NEMB in total instead of 50,000. Zcash used the same
  idea. The owner chose the slow start on 2026-11-27, and asked that it not be
  easy to exploit; after comparing other launches (Zcash ramped for 34 days)
  it chose two weeks on 2026-11-28.
- **Changing difficulty instead** (a higher starting difficulty or a faster DGW
  at the start) was rejected: a wrong guess of the launch hashrate could stall
  the chain, and the DGW code is the most sensitive part to change.
- **Testnet:** blocks mined before this change paid the full reward, so the
  existing private testnet chain (heights 1–413) is invalid under the new rule
  and is restarted from the same genesis block.
- **Tested:** `main_tests/subsidy_slow_start_test` (new): reward at heights 0,
  1, 10,080, 20,159 and 20,160, never decreasing during the ramp, ramp total
  and the first-2,000-block total, regtest unchanged.
  `block_subsidy_test` and `subsidy_limit_test` check the halving schedule with
  the ramp turned off.

### 5. New genesis blocks and KAWPOW from block 1 (stage 1, PR 5)

- **What:**
  - New genesis block for every network, all dated **2026-11-27 00:00 UTC**
    (`1795737600`), reward 25 NEMB to an `OP_RETURN` script (unspendable),
    version 4, mined with X16R:

    | Network | Message | Bits | Nonce | Hash |
    | --- | --- | --- | --- | --- |
    | mainnet | "Nember mainnet placeholder, replaced by a news headline on launch day" (replaced, see entry 9) | `1e00ffff` | 20863117 | `0000007029330d36…b3df035` |
    | testnet | "Nember testnet: old cards, warm homes" | `1e00ffff` | 865536 | `00000074ff21c81a…1345772` |
    | regtest | "Nember regtest" | `207fffff` | 1 | `7b374645eea5f69e…29e888e` |

    Full hashes and merkle roots are in `src/chainparams.cpp` and
    `main_tests/nember_genesis_test`.
  - **Mainnet is not launched.** Its genesis is a placeholder: on launch day
    the message becomes that day's news headline (as Bitcoin did) and the block
    is mined again with `NEMBER_MINE_GENESIS=main nemberd`, a helper added in
    `src/chainparams.cpp` that prints nonce, hash and merkle root and exits.
  - **KAWPOW from block 1** on mainnet and testnet:
    `nKAWPOWActivationTime = genesis time + 1`. Ravencoin started on X16R and
    switched in 2020; Nember starts with KAWPOW. Regtest keeps Ravencoin's
    far-future activation, so tests can mine on a CPU with X16R.
  - X16Rv2 is never used (`*_X16RV2ACTIVATIONTIME = 0xFFFFFFFF`), so the genesis
    hash is plain X16R on every network.
  - `kawpowLimit = powLimit` on mainnet and testnet. Ravencoin's value was set
    for its existing hashrate (mainnet target 2^-40, about a day per block for
    one RTX 3050) and would stall a new chain at block 181.
  - DarkGravityWave from block 1 on mainnet (Ravencoin: 338,778); KAWPOW header
    height check from block 1 (Ravencoin: 4,487,776).
- **Why:** Nember is its own chain from block 0, and the genesis message proves
  that mining could not start before that day.
- **Consensus impact:** Replaces the whole chain start. Blocks 1–180 use the
  lowest difficulty (`powLimit`); DGW adjusts from block 181. **Open question
  for mainnet:** a GPU finds these 180 blocks (4,500 NEMB) in seconds; a fair
  launch may need a slower start (decide before mainnet).
- **Testing:**
  - New `main_tests/nember_genesis_test`: hash, merkle root, time, 25 NEMB
    unspendable output for all three networks; KAWPOW activation = genesis + 1
    and `kawpowLimit == powLimit` on mainnet and testnet.
  - `miner_tests/createnewblock_validity_test` **re-enabled** and rebuilt: it now
    runs on regtest, mines its own ~150 blocks (nonce search instead of
    Ravencoin's pre-mined table), pays the subsidy of each height and reports
    the reject reason if a block is invalid.
  - Full build and `make check`: all unit tests pass.
  - Regtest node: genesis `7b374645…`, mines blocks 1–3. Testnet node: starts
    with genesis `00000074…`, time 1795737600, nonce 865536.
  - Not tested yet: mining a KAWPOW block on testnet. That needs a GPU miner,
    which is stage 2.

### 4. Assets, messages and restricted assets disabled (stage 1, PR 4)

- **What:** In `src/chainparams.cpp`, for mainnet, testnet and regtest:
  - the six asset-related BIP9 deployments (`DEPLOYMENT_ASSETS`,
    `DEPLOYMENT_MSG_REST_ASSETS`, `DEPLOYMENT_TRANSFER_SCRIPT_SIZE`,
    `DEPLOYMENT_ENFORCE_VALUE`, `DEPLOYMENT_COINBASE_ASSETS`,
    `DEPLOYMENT_TRANSFER_OVERFLOW`) get `nStartTime = 0` and `nTimeout = 0`,
    so they are `FAILED` from the first block and miners never signal them;
  - `nAssetActivationHeight`, `nMessagingActivationBlock` and
    `nRestrictedActivationBlock` set to `0`. Ravencoin's testnet would otherwise
    have switched messaging and restricted assets on at block 10,080 by height
    alone, without BIP9.
  - The asset code itself is **not removed**, so the diff with Ravencoin stays
    small. Regtest can still turn a deployment on with `-vbparams` for tests.
- **Why:** Nember is a plain proof-of-work coin. Tokens add attack surface,
  legal questions and work for exchanges without serving the project's goal.
- **Consensus impact:** Blocks that contain an asset or asset-data transaction
  are rejected (`bad-txns-assets-not-active`), as on Ravencoin before RIP2.
- **Testing:**
  - Full build and `make check`: all unit tests pass. The asset unit tests call
    the asset functions directly and do not depend on activation, so none had to
    be skipped.
  - Regtest node mined 600 blocks (more than four 144-block signalling windows):
    blocks carry version `0x20000000` with no deployment bits; `issue` and
    `sendmessage` refuse to run and print their "not active" help text.

### 3. Block reward, halving and tail reward (stage 1, PR 3)

- **What:** `GetBlockSubsidy` in `src/validation.cpp`:
  - initial reward **25 NEMB** per block (Ravencoin: 5000 RVN);
  - halving every **2,102,400** blocks on mainnet and testnet (exactly 4 years
    of 60-second blocks; Ravencoin: 2,100,000). Regtest keeps 150;
  - **tail reward:** the reward never drops below **1 NEMB**.

  | Years | Reward per block | Coins mined in the period |
  | --- | --- | --- |
  | 0–4 | 25 | 52,560,000 |
  | 4–8 | 12.5 | 26,280,000 |
  | 8–12 | 6.25 | 13,140,000 |
  | 12–16 | 3.125 | 6,570,000 |
  | 16–20 | 1.5625 | 3,285,000 |
  | 20+ | 1 (forever) | 525,600 per year |

  Supply after 20 years: **101,835,000 NEMB**. After that it grows by
  525,600 NEMB a year, about 0.5 % at first and less every year.
- **Why:** Small, round numbers that are easy to explain, a 4-year halving that
  matches the calendar, and a tail reward so that miners are always paid for
  securing the chain, even when fees are low.
- **Consensus impact:** Changes the maximum coinbase value of every block.
  The genesis block output is unchanged here and is replaced in PR 5.
- **Testing:**
  - `main_tests/block_subsidy_test` checks the first and last block of every
    halving period (25, 12.5, 6.25, 3.125, 1.5625) and the 1 NEMB tail from the
    5th to the 70th halving and at the highest possible height.
  - `main_tests/subsidy_limit_test` checks the 20-year supply is exactly
    101,835,000 NEMB and that 1,000 more years of tail reward stays in range.
  - Wallet tests updated from 5000 to 25 NEMB per regtest block.
  - Regtest node (halving every 150 blocks): mined to height 900 and read the
    coinbase at heights 1, 149, 150, 299, 300, 600, 750 and 900:
    25, 25, 12.5, 12.5, 6.25, 1.5625, 1, 1 NEMB.
  - **Disabled for now:** `miner_tests/createnewblock_validity_test`. It
    replays ~110 mainnet blocks with nonces pre-mined for Ravencoin's 5000 RVN
    coinbase, which are invalid with the new reward. It will be rebuilt in PR 5
    (new genesis, KawPow from block 1) to mine its own low-difficulty blocks.

### 2. Network identity (stage 1, PR 2)

- **What:**

  | | Mainnet | Testnet | Regtest |
  | --- | --- | --- | --- |
  | Network magic | `NEMB` (`4e 45 4d 42`) | `NEMT` (`4e 45 4d 54`) | `NEMR` (`4e 45 4d 52`) |
  | P2P port | 6362 | 16362 | 26362 |
  | RPC port | 6361 | 16361 | 26361 |
  | Address (PUBKEY) | version 53, starts with `N` | 65, `T` | 65, `T` |
  | Script address | 92, `e` | 127, `t` | 127, `t` |
  | Private key (WIF, compressed) | 150, `P` | 193, `V` | 193, `V` |

  - Ravencoin DNS seeds and fixed seed nodes removed; nodes are connected by
    hand with `addnode` until Nember has its own seed node.
  - Ravencoin checkpoints, `nMinimumChainWork`, `defaultAssumeValid` and
    transaction statistics reset to zero for mainnet and testnet: those values
    describe the Ravencoin chain, not Nember's.
  - Testnet data folder renamed from `testnet7` to `testnet1`.
  - BIP32 extended key prefixes (`xpub`/`tpub`) are unchanged.
  - Mainnet BIP44 coin type is still Ravencoin's `175`; a Nember SLIP-0044
    number must be registered before mainnet (marked `TODO` in the code).
- **Why:** A Nember node must never connect to, or accept blocks from, a
  Ravencoin node, and a Nember address must never look like a Ravencoin one.
  Different magic bytes make each side drop the other's messages at once;
  different prefixes make a mistyped Ravencoin address fail its checksum
  instead of sending coins to the wrong network.
- **Consensus impact:** Network rules only. Block validity, rewards and proof
  of work are unchanged in this step. The genesis blocks are still Ravencoin's
  and are replaced in PR 5.
  - Asset burn addresses replaced with Nember ones in the same readable style
    (`NXissueAsset…`, `NXBurn…` on mainnet, `TXissueAsset…`, `TXBurn…` on
    testnet/regtest). They are built from text with a valid checksum, so no
    private key exists for them: coins sent there are gone for good.
- **Testing:**
  - Hard-coded Ravencoin addresses and keys in the unit tests (92 strings in
    6 files, including `base58_keys_valid.json`) were converted by a script that
    keeps the payload and only swaps the version byte, so each test still
    checks the same key or script.
  - Full clean build and `make check`: all unit tests pass.
  - Regtest node: listens on P2P 26362 and RPC 26361; `getnewaddress` gives
    `T…`, `dumpprivkey` gives `V…`, `createmultisig` gives `t…`; a Ravencoin
    `R…` address is reported invalid.
  - Testnet node: listens on 16362 and uses the `testnet1` data folder.

### 1. Names (stage 1, PR 1)

- **What:** Binaries `nemberd`, `nember-cli`, `nember-tx`, `nember-qt`; data
  folder `~/.nember` (`%APPDATA%\Nember` on Windows); `nember.conf` and
  `nemberd.pid`; Qt settings under their own organisation name.
- **Consensus impact:** None.
- **Testing:** Full build and `make check`; a regtest node started, created
  `~/.nember/regtest`, answered `nember-cli getblockcount` and stopped cleanly.

### 0. Fork created (stage 0)

- **What:** Forked Ravencoin Core v4.8.0 as-is. Added a Nember README, this file,
  and a "Nember developers" line to `COPYING`. The original Bitcoin Core and
  Ravencoin copyright notices are kept.
- **Consensus impact:** None. The code, chain parameters and genesis blocks are
  still identical to Ravencoin v4.8.0.
- **Testing:** Documentation-only change; no code was modified.
