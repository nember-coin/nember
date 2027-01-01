Nember block explorer
=====================

A small, read-only web page for a Nember node: blocks, transactions,
addresses and search, plus checks anyone can repeat:

- **Supply check.** The coins that exist (the node's UTXO set,
  `gettxoutsetinfo` → `total_amount`) next to the most the reward schedule
  allows for blocks 1..tip (25 NEMB, halving every 2,102,400 blocks, 1 NEMB
  tail, two-week slow start; the same rule as `GetBlockSubsidy()`). The first
  may be lower (a miner claimed less, or coins were burnt) but never higher;
  if it were, the page shows a red warning.
- **Who finds blocks.** Share of the last 1000 blocks by coinbase tag (for
  example `/nember-solo/`) or else by payout address.
- **Chain reorganisations** seen by the explorer; 6 or more blocks
  (`--warn-depth`) is shown as a warning on the front page.
- **Who makes the blocks** (`/network`): over the last 1440 and 10080 blocks,
  blocks per coinbase tag (who built the block, as the pool states it) and
  per payout address (how many addresses, the largest, the fewest that
  together got more than half), with a warning when one tag or address has
  more than half. `/nember-solo/` is the solo pool's default tag and is used
  by several pools, so it gets no such warning; a public pool can set its own
  tag with `--coinbase-tag`. Also blocks per UTC day for 30 days (average
  block time, the node's hashrate estimate) and the software versions this
  node's peers report, as counts: peer addresses are never shown or kept.
- **What the pool sees** (with `--pool-stats`): the address page shows what a
  solo pool (`contrib/solo-pool`) sees from that address since the pool last
  started: hashrate estimate from shares over the last 10 minutes, the last
  share, worker names, accepted and rejected shares, blocks found. It reads
  the pool's `--stats-file`, which holds no IP addresses. A new miner can check
  there that the pool counts their shares. Statistics older than 5 minutes are
  shown with a warning; without the file the section is left out.
- **Rich list** (`/richlist`): the 100 addresses with the largest unspent
  balance, their share of all coins and the blocks they found. The explorer
  keeps its own table of unspent outputs for this (the node's indexes cannot
  rank addresses), and the page compares the table's total with the node's
  `gettxoutsetinfo`: they must be equal. An address is not a person (one
  person can use many, and a pool or service can hold coins for many).

Everything is also JSON: `/api/status`, `/api/supply`, `/api/finders`, `/api/network`, `/api/reorgs`,
`/api/recent/<n>` (latest n blocks, at most 50), `/api/block/<height or hash>`,
`/api/address/<address>`, `/api/mined/<address>` (blocks whose reward went to the address:
count, first and last height), `/api/tx/<txid>` (block, height, confirmations, time; inputs
with the address and value they spend; outputs with type, addresses and, with `spentindex`,
the transaction that spent them; fee), `/api/richlist` (the rich list with the total check;
`"status": "building"` and progress while the table is first filled), and with `--pool-stats` `/api/pool` (pool summary: active
addresses, hashrate, latest blocks) and `/api/pool/<address>` (`"active": false` for an
address the pool has not seen). Errors are JSON too (`{"error": ...}`, 404 or 503).

Python 3.8+, standard library only. No JavaScript, no scripts or fonts from
other hosts, no cookies, no access log: the explorer stores no visitor data.
The page uses the website's colours and Space Grotesk font. The font files
(SIL Open Font License, `static/SpaceGrotesk-OFL.txt`) are served from
`/static/`; the explorer looks for them in `static/` next to the script, then in
`/usr/local/share/nember-explorer/static/` (the Docker image), or in `--static DIR`.
Without them the page falls back to system fonts.

Node
----

Transactions and addresses need the node's indexes. In `nember.conf`:

```ini
server=1
txindex=1
addressindex=1
spentindex=1
timestampindex=1
```

Turning them on for an existing chain needs one restart with `-reindex`.
Without them, blocks and the supply check still work.

The node's RPC queue is shared with a solo pool on the same node, so the
explorer keeps its load bounded: at most three node calls at a time (a page
that waits more than 20 s for one answers 503 "busy"); one `gettxoutsetinfo`
per new block; a block is read from the node once and its page lists the
first 500 transactions (`/api/block` lists all txids). An address page shows
the balance from the unspent outputs and the latest 50 transactions, read in
block ranges of at most 20,000 transactions (by the index's counts), newest
first, at most 200 ranges per lookup; it never loads an address's whole
history at once.

The rich list's table holds one row per unspent output (about 160,000 on
mainnet in December 2026; the index file grew from 8 to about 100 MB) plus
spent outputs of the last 120 blocks, so a chain reorganisation can be undone; a deeper one rebuilds the
table. New blocks are added as they are indexed. On an existing index the
table is filled once from block 1, reading each block from the node again, one
call at a time, at most 20 seconds per round between the checks for new
blocks, and after each block resting three times as long as it took (big
blocks are slow: the node holds its main lock while it decodes one). So the
explorer works at most a quarter of the time and the node keeps serving a
pool. Until the table is complete `/richlist` shows its progress. On mainnet
at block 28,000 this takes roughly 15 minutes on a desktop CPU and 1-2 hours
on a small 2-core server.

Run
---

```sh
python3 contrib/explorer/nember-explorer.py            # testnet, http://127.0.0.1:16365/
```

| Option | Default | |
| --- | --- | --- |
| `--host`, `--port` | 127.0.0.1, 16365 (mainnet 6365) | web address; a home-network address lets other computers at home open it |
| `--rpcport`, `--cookie`, `--rpcuser`, `--rpcpassword` | testnet defaults | how to reach the node |
| `--db` | `explorer.sqlite` | index: one row per block, and the reorg history |
| `--warn-depth` | 6 | reorgs this deep are a warning |
| `--mainnet`, `--regtest` | testnet | chain |
| `--static` | next to the script | folder with the font files for `/static/` |
| `--pool-stats` | none | statistics file of a solo pool on the same machine (its `--stats-file`) |
| `--pool-name` | the solo pool | the pool's name on the address page, e.g. `pool.example.org` |
| `--cors-origin` | none | one website that may read `/api/` from a browser, e.g. `https://example.org`; HTML pages never get this header |

In Docker and on Unraid the node image can run it next to the node with
`NEMBER_EXPLORER=yes` (see `contrib/docker/README.md`); with `NEMBER_SOLO_POOL=yes`
as well, it gets `--pool-stats` for the pool's file automatically.

Under heavy load (a crawler walking every address) the explorer builds at most
8 block and transaction pages and 3 address pages at a time and holds at most
256 connections. Other requests get a 503 with `Retry-After`, while the front
page, `/api/status` and `/api/supply` keep answering. `/robots.txt` asks
crawlers to leave out `/address/`, `/tx/`, `/api/` and `/search`. On Linux the
explorer raises its own limit of open files to 65,536 if the system allows it.

Python's built-in web server is not made for the open internet. On a public
server, put a web server with HTTPS and request limits (Caddy, nginx) in
front of it. On a home network, do not forward its port on the router.
