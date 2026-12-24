Exchange integration
====================

This page is for exchanges, markets and other services that hold NEMB for
users. It gives the facts you need to get started. The full guide, with code
examples, cold storage, troubleshooting and an RPC reference, is on the website:
<https://nember.org/docs/exchange-integration/>. Every command there was tested
on regtest with the released Nember Core 4.8.7 and 4.8.8, and the main ones
(deposits, withdrawals, cold storage, Docker) again with 4.8.9.

The Nember project does not pay listing fees or market makers. It started as a
hobby project and has no budget for them. Exchanges and markets that would like
to support Nember are warmly welcome to add NEMB on their own.

In short
--------

| | |
| --- | --- |
| Ticker | NEMB, 8 decimals (1 NEMB = 100,000,000 favils) |
| Node | Nember Core 4.8.7 or newer (4.8.9 recommended), based on Ravencoin Core 4.8.0, same JSON-RPC interface |
| Assets | switched off on mainnet, nothing extra to track |
| Block time | 60 seconds, DarkGravityWave difficulty |
| Coinbase maturity | 100 blocks |
| Deposits | credit at **60 confirmations** or more (about one hour) |
| Addresses | Base58Check, 34 characters; mainnet starts with `N` (version 53) or `e` (script, 92); WIF 150 |
| Memo / tag | none: give every user their own address |
| BIP44 coin type | 1036 (SLIP-0044) |
| Ports | P2P 6362, RPC 6361 (never open RPC to the internet) |
| Network magic | `4e454d42` ("NEMB") |
| Genesis hash | `00000010b16f7627ed7a7f1459fbffb84426f4aa49f04950940e400309fa2aa1` |
| DNS seed | `seed.nember.org` |
| Explorer | <https://explorer.nember.org> (`/tx/TXID`, `/address/ADDRESS`, `/block/HEIGHT`) |
| Machine-readable facts | <https://nember.org/coin.json> |

There is no public testnet at the moment. Test on regtest (`nemberd -regtest`), a private
network on your own machine.

Run the node
------------

With Docker, pull the official image by its version, not by `latest`:

```sh
docker pull ghcr.io/nember-coin/nember:4.8.9
```

It is the same image as the `nember-node-docker.tar.gz` file of the
[release](https://github.com/nember-coin/nember/releases). Without Docker, use
the Linux, Windows or macOS files of the release. Check every download against
the signed `SHA256SUMS` file; the signing key is
[contrib/verify/nember-releases.asc](../contrib/verify/nember-releases.asc),
fingerprint `AA67 DC55 D447 A017 DAD4  B7F8 23C2 0160 0D6C 94C0`.

A minimal `nember.conf` for a service:

```ini
server=1
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcuser=CHOOSE_A_USER
rpcpassword=CHOOSE_A_LONG_PASSWORD
# optional: %s is replaced by the block hash or the transaction id
blocknotify=/path/to/script block %s
walletnotify=/path/to/script wallet %s
```

Keep well over 4 connections (`nember-cli getconnectioncount`), so the deep
reorganisation protection is active.

Deposits and withdrawals
------------------------

- New address per user: `getnewaddress` **without a label**. A label puts the
  address in the old account system, and a later `sendmany` can then fail.
- Find payments with `listsinceblock LAST_BLOCK_HASH 60`; the first time with an
  empty hash (`listsinceblock "" 60`). Credit each `(txid, vout)` only once. A
  non-empty `removed` list means a very deep reorganisation: stop and check.
- Block rewards mined straight to a deposit address show as `immature` and
  then `generate`, never as `receive`.
- Check withdrawal addresses with `validateaddress`. Ravencoin and testnet
  addresses are refused.
- Send with `sendtoaddress` or `sendmany ""`. Fees are low: about 0.01 NEMB per
  kB, about 0.0023 NEMB for a normal transaction (mainnet, December 2026).
- Many small deposits make later withdrawals large; a transaction may be at most
  100 kB. Consolidate when it is quiet.

Security
--------

- Well-connected nodes refuse reorganisations of 60 blocks or more; see
  [reorg-protection.md](reorg-protection.md). Fewer than 60 confirmations are
  not protected by this rule.
- Nember is a young network with a small hashrate, so 60 confirmations is the
  minimum. Ask for more for large deposits, and raise the number for a while if
  the network hashrate or difficulty jumps suddenly.
- Pause deposits and withdrawals and check your node if it stops at a height
  other than the explorer's, if `getconnectioncount` drops below 4, if
  `listsinceblock` reports a non-empty `removed` list, or while the project has
  announced an incident ([SECURITY.md](../SECURITY.md), "If something goes
  wrong").
- Watch the [releases](https://github.com/nember-coin/nember/releases) of this
  repository (Watch, Custom, Releases). Only the latest release is supported,
  and its notes say when it contains security fixes.
- Seen reorganisations are listed at <https://explorer.nember.org/api/reorgs>;
  network status at <https://status.nember.org>.
- Keep only a small balance in the hot wallet and the rest in a cold wallet on
  another computer.
- Report security problems privately, as described in
  [SECURITY.md](../SECURITY.md).
- Changes to the mining algorithm follow
  [ALGORITHM-POLICY.md](ALGORITHM-POLICY.md): normally announced at least
  four weeks ahead (two weeks if specialised hardware is already mining) and
  run first on a public testnet opened for it.

Contact: `contact@nember.org`
