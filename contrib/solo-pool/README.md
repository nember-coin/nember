Nember solo pool
================

A stratum server for many miners, where **every block pays its finder
directly**:

```
nemberd (RPC, localhost only) <-> nember-solo-pool (stratum 16364) <-> GPU miners
```

- Each miner logs in with **its own Nember address** as the user name.
- For each miner the pool builds a block whose coinbase pays the whole reward
  (block subsidy + transaction fees) to that address.
- The pool has **no wallet, no keys and no balances**. Coins never pass
  through it, so there is nothing to pay out and nothing to lose.
- The node checks every block and rejects one that pays more than the rules
  allow. Who is paid is set by this code: the address the miner logged in
  with. Anyone can check it on the block explorer.
- Pool fee: none. The coinbase carries a tag, `/nember-solo/` unless
  `--coinbase-tag` sets another one, so anyone can count on a block explorer
  how many blocks the pool finds. If you run a public pool, give it its own
  tag (for example `/pool.example.org/`) so its blocks can be told apart
  from other pools running this software.

This is solo mining: you get whole blocks, not a share of other people's
blocks. On a small network an old card still finds blocks itself.

For a single computer, `contrib/stratum-proxy` is enough: there the node
builds the block and pays its own `miningaddress`.

Requirements: Python 3.8 or newer, nothing else. Miner: `nember-miner`
(EmberPow); unmodified KAWPOW miners produce wrong hashes.

1. Node
-------

The pool needs a synced node with RPC on the same computer. No
`miningaddress` and no wallet are needed. Testnet `nember.conf`:

```ini
testnet=1
server=1
```

The node must have at least one peer, or `getblocktemplate` refuses to work.

2. Start the pool
-----------------

```sh
python3 contrib/solo-pool/nember-solo-pool.py
```

It reads the node's RPC cookie from the default data folder. Options:

| Option | Default | Meaning |
| --- | --- | --- |
| `--host` | `127.0.0.1` | stratum listen address; a home-network address lets other computers at home connect |
| `--port` | 16364 (mainnet 6364) | stratum port |
| `--rpcport`, `--cookie`, `--rpcuser`, `--rpcpassword` | testnet defaults | how to reach the node |
| `--stats-file` | none | write statistics as JSON (see below) |
| `--coinbase-tag` | `/nember-solo/` | tag in every block: 1-40 printable ASCII characters between two slashes, no slash inside |
| `--mainnet`, `--regtest` | testnet | which chain |

Share difficulty (vardiff): every connection starts at `--share-hashes`
(1e8, about one share every 10 s at 10 MH/s) and is adjusted so that it sends
one share every `--share-interval` seconds (10), looking at
`--retarget-seconds` (60) of shares, at most 4x per step and never easier
than `--min-share-hashes` (1e5). A GTX 1060 and an RTX 4060 therefore both
send a share about every 10 s. A share is never harder than the block itself,
so no block is missed.

Limits (protect the node, which checks every share):

| Option | Default | |
| --- | --- | --- |
| `--max-connections` | 1000 | all miners together |
| `--max-per-ip` | 32 | connections from one IP address |
| `--max-msgs-per-second` | 50 | per connection; more closes it |
| `--auth-timeout` | 30 | seconds from connecting to logging in (sending other messages does not extend it) |
| `--idle-timeout` | 300 | a logged-in connection that sends nothing for this long is closed; TCP keepalive also notices a miner whose network went away in about two minutes |
| `--send-timeout` | 30 | a connection that does not read what the pool sends within this time is closed, so one stuck client cannot hold up new jobs for the others |
| `--ban-bad-shares`, `--ban-seconds` | 50, 600 | an IP whose connection sends this many invalid shares (more than valid ones) is refused for this long |
| `--max-checks` | 4 | shares checked by the node at the same time |

One login per connection: logging in again with the same name is answered
yes, another address or worker is refused (open a new connection for it).
Five failed logins close the connection. Address checks are cached and at
most two run at a time, so logins cannot crowd out block templates and
`submitblock` in the node's RPC queue. A found block is sent to the node up
to three times if the node cannot take the call. The same nonce for the same
work, even under another job id, is counted once: a miner that gets the same
work again with a new share target starts over and finds the same solutions,
so an accepted share sent again is answered as accepted without being counted;
the same nonce with another mix hash is refused as a duplicate.

Messages longer than 4 KB close the connection. Stale shares (work from
before the last block) are normal and never count against a miner.

Statistics: with `--stats-file pool.json` the pool writes, every few
seconds, per payout address that has had an accepted share (at most 64
workers per address; an address with no block and no share for 7 days is
dropped) the workers, estimated hashrate (last 10
minutes, from shares), valid, invalid and stale shares, blocks found, and the
last 50 blocks (height, hash, address, reward). No IP addresses are written.
Every 5 minutes the log shows a one-line summary. The first refused share of
each connection is logged with its reason and the miner software it reported
at subscribe, and a closed connection logs its accepted, invalid and stale
counts, so a miner whose shares are all refused is easy to spot.

In Docker or on Unraid, the node image can run the pool next to the node:
set `NEMBER_SOLO_POOL=yes` and publish port 16364 (see
`contrib/docker/README.md` and the Unraid template `contrib/unraid/`).

Never open the node's RPC port to the network. On a home network, do not
forward the stratum port on the router either.

3. Start a miner
----------------

```sh
nember-miner -U -P stratum+tcp://YOUR_ADDRESS.rig1@POOL_HOST:16364
```

`YOUR_ADDRESS` is where the rewards go; `.rig1` is an optional worker name.
A wrong or other-network address is refused at login.

The pool prints `BLOCK FOUND at height N by ADDRESS` for each block. At very
low difficulty several miners can solve the same height within a second;
only the first block counts and the pool logs the others as "lost the race".
Mined coins can be spent after 100 confirmations.

4. How it works
---------------

1. `getblocktemplate` gives the transactions, `coinbasevalue`, `bits`, height
   and the segwit witness commitment.
2. Per connection the pool writes a coinbase: BIP34 height, a 4-byte
   extranonce (so two rigs on one address never do the same work), the tag,
   one output with the whole `coinbasevalue` to the miner's address and the
   witness commitment output.
3. It computes the merkle root and the EmberPow header hash: double SHA-256 of
   the 80 bytes version, previous block, merkle root, time, bits, height
   (as `CKAWPOWInput` in `src/primitives/block.h`).
4. Shares are checked with the node's `getkawpowhash` RPC. A share that also
   meets the block target becomes a block and goes to `submitblock`.

5. Tests
--------

- `test/functional/feature_solo_pool.py` (regtest, no GPU): stratum login,
  shares, duplicate, wrong mix hash and stale work; vardiff rule; stats file;
  limits (login timeout, long message, message flood, connections per IP,
  ban after invalid shares); the node checks the
  pool's blocks in BIP23 proposal mode (payout to the right address, whole
  reward plus fees, BIP34 height, tag, witness commitment, merkle root; one
  favil too much is refused). Regtest still mines X16R (KAWPOW activates
  there only in 2083), so it cannot accept a real EmberPow block.
- Real EmberPow blocks were mined through the pool on an isolated testnet
  node with an RTX 3050: two addresses, 306 blocks, every block paid its
  finder, none rejected by the node. The pool's merkle root and header hash
  were also checked against 30 existing testnet blocks.
