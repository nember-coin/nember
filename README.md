Nember (NEMB)
=============

**Old cards. Warm homes. Nothing wasted.**

Nember (NEMB) is a GPU-mineable proof-of-work coin built for the graphics cards
people almost threw away. Old cards, warm homes: the electricity you spend mining
heats your room instead of going to waste. When no heat is needed, mine when
energy is spare: on solar surplus or in your cheapest hours, and let the card rest
the rest of the time. Fair launch, zero premine: every single coin is mined — by
people, on real graphics cards. An honest, open-source project from the north.

Status
------

**Mainnet.** The Nember main network started on **2 December 2026**. The genesis
block is dated 17:00 UTC that day, and the code and the release files were public
before the first block. Nember is
based on [Ravencoin Core v4.8.0](https://github.com/RavenProject/Ravencoin/releases/tag/v4.8.0),
and every change that affects consensus is recorded in
[doc/CHANGES.md](doc/CHANGES.md).

| | Mainnet |
| --- | --- |
| Algorithm | EmberPow (KawPow variant, fixed 2.5 GB DAG) |
| Block time | 60 seconds, DarkGravityWave difficulty |
| Block reward | 25 NEMB, halving every 2,102,400 blocks, never below 1 NEMB |
| Slow start | the reward grows from 0 to 25 NEMB over the first 20,160 blocks |
| Premine, developer fee | none |
| Addresses | start with `N` |
| Ports | P2P 6362, RPC 6361 (never open RPC to the internet) |
| Seed | `seed.nember.org` |
| Block explorer | <https://explorer.nember.org> |
| Website and guides | <https://nember.org> |

Stages so far:

| Stage | Goal | |
| --- | --- | --- |
| 0 | Fork, automated builds (Linux, Windows, Docker) | done |
| 1 | Own chain parameters: names, ports, network magic, address prefix, genesis blocks; assets disabled | done |
| 2 | Testnet mining with unmodified KawPow | done |
| 3 | Nember's own KawPow variant with a fixed DAG that fits old 4 GB cards | done |
| 4 | Infrastructure: Docker template, block explorer, solo pool, website | done |
| 5 | Mainnet | started 2 December 2026 |

Next: tests on real GTX 10-series and RX 470–580 cards, reproducible builds
and code-signed Windows downloads.

Principles
----------

- **Fair launch.** No premine, no presale, no developer fee, no hidden fees,
  no secret mining before a public start.
- **Honest by design.** No hype, no price targets, no paid listings — the
  network speaks for itself.
- **Old cards welcome.** The mining algorithm is tuned so GTX 10-series and
  RX 470–580 class cards can always take part.
- **No privacy features.** Nember is a transparent ledger, like Bitcoin.
- **Open source.** The full code is published before any public network starts,
  so anyone can check it. Every change is tested before it is released.

What kind of project this is
----------------------------

A community mining project for people who like old hardware, warm rooms and
open code — not an investment product, a meme coin, a get-rich-quick scheme or
a privacy coin.

Why mine Nember?
----------------

Most GPU coins chase the newest, biggest cards. Nember goes the other way: it is
built so the cards already sitting in drawers and old PCs can mine again — with
its own algorithm variant, so hashpower rented for other coins cannot simply
switch over.

- **Your 4 GB card works again.** Ravencoin's DAG keeps growing and no longer
  fits on 4 GB cards. Nember's DAG is fixed at 2.5 GB and never grows, so cards
  like the GTX 1050 Ti and RX 470/570 4 GB can always take part. NVIDIA cards
  mine through CUDA; AMD cards through OpenCL, which is still in beta (see the
  miner's notes).
- **You find blocks yourself.** On a large network, a single old card solo
  mining will practically never find a block. On a small network it does, and
  you can watch the reward arrive in your own wallet.
- **Heat you would make anyway.** If you heat your room with electricity, the
  energy spent mining is not wasted — it becomes room heat. That is true for any
  GPU mining — Nember simply takes it seriously.
- **You can see how it all works.** Run a node, a pool or an explorer, read the
  code, take part in testing. In a small project, your contribution is visible.

| Nember fits you if… | Maybe not the best fit if… |
| --- | --- |
| you have an old 4–8 GB card and heat your home anyway | you want guaranteed returns |
| you want to learn how a cryptocurrency works from the inside | you need a battle-tested network today — Nember is new and small |
| you enjoy a small, honest, open project | you prefer big, established projects over small community-run ones |

Nember is young, and the project sets no price for it. What it grows
into depends on the people who mine and build with it.

For pools and exchanges
-----------------------

Nember is built to be easy to support:

- **Familiar node.** Based on Ravencoin Core v4.8.0 with the same RPC interface
  (`getblocktemplate`, `submitblock`, `getblockchaininfo`, wallet RPCs). Assets
  are disabled, so there is nothing extra to track.
- **Standard KawPow pools.** Existing KawPow pool software works with small
  changes: Nember's algorithm constants and network parameters. 60-second
  blocks, DarkGravityWave difficulty, coinbase maturity 100.
- **Predictable supply.** No premine, no dev fee, no hidden allocation.
  Circulating supply follows directly from block height.
- **Verified builds.** Linux, Windows, macOS and Docker builds come from
  automated CI with SHA256 checksums. Since 4.8.6 the `SHA256SUMS` file of
  every release is signed with the Nember release key
  ([contrib/verify/nember-releases.asc](contrib/verify/nember-releases.asc)).
- **Docker image.** The node image of every release is also on the GitHub
  Container Registry: `docker pull ghcr.io/nember-coin/nember:4.8.9`. It is
  the same image as the `nember-node-docker.tar.gz` file of the release; pin
  a version tag, not `latest`.
- **Confirmations.** Wait for at least **60 confirmations** before crediting
  deposits. Well-connected nodes refuse reorganisations of 60 blocks or more;
  see [doc/reorg-protection.md](doc/reorg-protection.md).
- **Explorer API.** <https://explorer.nember.org> serves JSON, for example
  `/api/status` and `/api/supply` (see [contrib/explorer](contrib/explorer)).
- **Pool software.** A small solo pool that pays each block straight to the
  finder is in [contrib/solo-pool](contrib/solo-pool).

The Nember project does not pay listing fees or market makers. Nember started
as a hobby project and has no budget for them. Exchanges and markets that would
like to support Nember are warmly welcome to add NEMB on their own: the
[exchange integration guide](https://nember.org/docs/exchange-integration/)
has everything needed (short version:
[doc/exchange-integration.md](doc/exchange-integration.md)).

Using the wallet
----------------

[doc/wallet-guide.md](doc/wallet-guide.md) shows how to protect the wallet,
receive and send NEMB, and read the transaction list, with pictures from a
real test run (taken on the testnet, so they show `T` addresses).

Two light wallets do not download the block chain. They use the same 12 words
as Nember Core, so the same wallet opens in all three:

- **Nember Wallet for Android:**
  [nember-wallet-android](https://github.com/nember-coin/nember-wallet-android)
- **Nember Wallet for the web** (any browser, also iPhone):
  <https://wallet.nember.org>, code in
  [nember-wallet](https://github.com/nember-coin/nember-wallet)

To mine, see <https://nember.org/miner>: a miner with a window for Windows and
Linux (beta), and a console miner for rigs.

Downloads for everything: <https://nember.org/download>

To take NEMB in your own shop, see
[nemb-checkout](https://github.com/nember-coin/nemb-checkout): a checkout that
runs on your own server, with a plugin for WooCommerce.

Building and testing
--------------------

[doc/build-nember.md](doc/build-nember.md) shows how the release files are
built: the same scripts as the automated builds, inside an `ubuntu:20.04`
container. Unit tests run with `make check`; functional tests with
`test/functional/test_runner.py`. The node's settings file is described in
[doc/nember-conf.md](doc/nember-conf.md).

Credits
-------

Nember is built on [Ravencoin](https://github.com/RavenProject/Ravencoin), which
in turn is built on [Bitcoin Core](https://github.com/bitcoin/bitcoin). Thank you
to the Ravencoin and Bitcoin developers for the foundation this project stands on.

Security
--------

Please report security problems privately, as described in
[SECURITY.md](SECURITY.md).

License
-------

Released under the MIT license. See [COPYING](COPYING) for the full text,
including the original Bitcoin Core and Ravencoin copyright notices.
