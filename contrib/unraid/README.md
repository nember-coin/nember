Nember node on Unraid
=====================

This guide installs a Nember **testnet** node on an Unraid server with the
template [`nember-testnet.xml`](nember-testnet.xml), and optionally the solo
pool next to it. The node uses CPU and a little memory only; it does not mine.
GPU miners (on the server or on other computers at home) can mine through the
solo pool.

Testnet coins have no value. No public testnet is running at the moment, so
the testnet part is for a private test network of your own.

For a **mainnet** node use [`nember-mainnet.xml`](nember-mainnet.xml); the
steps are the same, the differences are in [Mainnet](#mainnet) at the end.

Before you start
----------------

- Unraid 6.12 or newer with the Docker service enabled.
- About 1 GB of free space in `appdata` (the testnet chain is small; it grows
  slowly).
- The server's home-network address, for example `192.168.1.10`
  (Unraid: *Settings → Network Settings*).

Safety rules (they hold for the whole private testnet):

- **Do not forward any port on your router.** Ports 16362 and 16364 are for
  your home network only.
- The RPC port is never published. You talk to the node with `nember-cli`
  inside the container (see step 5).
- Do not keep valuable coins in the server's wallet. Mine to an address of a
  wallet on another computer.

1. Get the image
----------------

Release images are on the GitHub Container Registry
(`docker pull ghcr.io/nember-coin/nember:4.8.8`). Every build of the `nember`
repository produces it as the artifact **`nember-docker`**, which contains
`nember-node-docker.tar.gz` (about 80 MB).

1. Download the artifact and unpack the zip on your PC.
2. Copy `nember-node-docker.tar.gz` to a share on the server, for example
   `\\SERVER\appdata\nember-install\`.
3. Open a terminal on the server (*Unraid web UI → terminal icon*, top right)
   and load it:

   ```sh
   docker load -i /mnt/user/appdata/nember-install/nember-node-docker.tar.gz
   ```

   The last line says `Loaded image: nember-node:latest`.

Check the version you loaded:

```sh
docker run --rm --entrypoint nemberd nember-node:latest -version | head -1
```

2. Add the template
-------------------

Copy `nember-testnet.xml` from this folder to the server as
`/boot/config/plugins/dockerMan/templates-user/my-nember-testnet.xml`
(the flash drive is also the share `\\SERVER\flash`, folder
`config\plugins\dockerMan\templates-user`).

3. Create the data folder and `nember.conf`
-------------------------------------------

The container runs as `nobody:users` (99:100), so the folder must belong to
that user. In the server terminal:

```sh
mkdir -p /mnt/user/appdata/nember-testnet
chown 99:100 /mnt/user/appdata/nember-testnet
```

Create `/mnt/user/appdata/nember-testnet/nember.conf` (for example over the
`appdata` share with a text editor) with:

```ini
# Nember private testnet. Home network only; no router port forwarding.
testnet=1
server=1
listen=1
# Your other Nember node(s) at home, one line each:
addnode=192.168.1.20:16362
```

`testnet=1` is required: without it the node starts on mainnet. The
testnet has no DNS seeds, so `addnode` is how the nodes find
each other. Then:

```sh
chown 99:100 /mnt/user/appdata/nember-testnet/nember.conf
```

4. Create the container
-----------------------

*Docker tab → Add Container → Template:* choose **nember-testnet** (under
*User templates*). The defaults are safe:

| Field | Default | |
| --- | --- | --- |
| Data | `/mnt/user/appdata/nember-testnet` | blockchain, wallet, `nember.conf` |
| Testnet P2P port | 16362 | node-to-node |
| Solo pool | `no` | `yes` starts the solo pool (step 6) |
| Solo pool stratum port | 16364 | for GPU miners when the pool is on |
| Solo pool options | empty | *Show more settings*; see `contrib/solo-pool/README.md` |
| Extra parameters | `--cpus=2 --memory=2g --stop-timeout=120` | at most 2 CPU cores and 2 GB RAM; 2 minutes for a clean shutdown |

Press *Apply*. The container starts and its icon turns green after a few
seconds; the health status becomes *healthy* within 10 minutes.

5. Check the node
-----------------

Logs: click the container icon → *Logs*, or in the terminal:

```sh
docker logs --tail 50 nember-testnet
```

Talk to the node with `nember-cli` inside the container:

```sh
docker exec nember-testnet nember-cli -datadir=/data getblockchaininfo
docker exec nember-testnet nember-cli -datadir=/data getconnectioncount
docker exec nember-testnet nember-cli -datadir=/data getpeerinfo
```

The node works when `getconnectioncount` is at least 1 and `blocks` in
`getblockchaininfo` is the same on all your nodes (compare `bestblockhash`).

If it stays at 0 connections: check the `addnode` line, that the other node
is running and that port 16362 is not blocked by a firewall on the other
computer.

6. Optional: solo pool
----------------------

With **Solo pool = yes** the container also runs the solo pool
([`contrib/solo-pool`](../solo-pool/README.md)). Every block a miner finds
pays the whole reward directly to that miner's own address; the pool holds no
coins and has no fee.

Start a miner (on the server or any computer at home) with **your own testnet
address** (it starts with `T`) as the user name:

```sh
nember-miner -U -P stratum+tcp://YOUR_ADDRESS.rig1@192.168.1.10:16364
```

Use `nember-miner` (EmberPow); an unmodified KAWPOW miner produces wrong
hashes and every share is rejected. `-U` is for NVIDIA (CUDA), `-G` for AMD
(OpenCL, still in beta: not yet tested on a real AMD card). Without either,
the miner uses CUDA for NVIDIA cards and OpenCL for AMD cards.

To get an address, use a wallet on your PC (`nember-cli getnewaddress`, or
*Receive* in `nember-qt`). For a quick test you can also use the server's
wallet: `docker exec nember-testnet nember-cli -datadir=/data getnewaddress`.

The pool writes statistics (hashrate, shares and blocks per address, no IP
addresses) to `pool-stats.json` in the data folder, and prints a summary to
the container log every 5 minutes. A found block shows as
`BLOCK FOUND at height N by ADDRESS`. Mined coins can be spent after 100
confirmations.

If the pool started before the node was ready, the log shows a pool error and
the pool tries again after 15 seconds. That is normal during start-up.

6b. Optional: block explorer
---------------------------

With **Block explorer = yes** the container also runs the block explorer
([`contrib/explorer`](../explorer/README.md)). Open
`http://192.168.1.10:16365/` in a browser at home. It shows blocks,
transactions and addresses, checks that no more coins exist than the reward
schedule allows, who finds blocks, and chain reorganisations.

For transactions and addresses add to `nember.conf`:

```ini
txindex=1
addressindex=1
spentindex=1
timestampindex=1
```

then start the node once with `-reindex`: *Edit → Post Arguments:* `-reindex`,
*Apply*, wait until the log shows the chain tip again, then clear *Post
Arguments* and *Apply* again. Blocks and the supply check work without the
indexes.

7. Update to a new version
--------------------------

1. Keep the old image under its own name, so you can go back:

   ```sh
   docker tag nember-node:latest nember-node:previous
   ```

2. Load the new image (step 1).
3. *Docker tab → container icon → Edit → Apply* (without changes). Unraid
   recreates the container from the new image. The data folder, chain and
   wallet are kept.
4. Check the node (step 5) and the version:
   `docker exec nember-testnet nemberd -version | head -1`.

To go back: `docker tag nember-node:previous nember-node:latest` and
*Edit → Apply* again.

If a release note says the **testnet is reset**, follow
[`doc/testnet-reset.md`](../../doc/testnet-reset.md) before starting the new
version.

8. Back up, stop, remove
------------------------

- **Back up** `wallet.dat` in `/mnt/user/appdata/nember-testnet/testnet1/`
  (stop the container first, or use
  `docker exec nember-testnet nember-cli -datadir=/data backupwallet /data/wallet-backup.dat`).
  The chain itself does not need a backup; it is downloaded again from the
  other nodes.
- **Stop:** *Docker tab → Stop*. The node needs up to a minute to close the
  database cleanly; the template allows 2 minutes.
- **Remove:** *Remove* deletes the container, not the data folder. Delete
  `/mnt/user/appdata/nember-testnet` yourself only if you no longer need the
  wallet.

Mainnet
-------

The same steps with [`nember-mainnet.xml`](nember-mainnet.xml), with these
differences:

| | Testnet | Mainnet |
| --- | --- | --- |
| Template file | `my-nember-testnet.xml` | `my-nember-mainnet.xml` |
| Data folder | `/mnt/user/appdata/nember-testnet` | `/mnt/user/appdata/nember-mainnet` |
| `nember.conf` | `testnet=1` and `addnode` lines | no `testnet` line; `addnode` is optional |
| Ports (P2P, pool, explorer) | 16362, 16364, 16365 | 6362, 6364, 6365 |
| Wallet file | `testnet1/wallet.dat` | `wallet.dat` |
| Addresses | `T…` | `N…` |

A mainnet `nember.conf` can be as short as:

```ini
server=1
listen=1
```

The node finds other nodes through the DNS seed `seed.nember.org` and connects
out, so it works **without router port forwarding**. Forwarding 6362 on the
router is optional: it lets other nodes connect to yours and helps the network,
but shows your home IP address to them.

The solo pool's port 6364 and the explorer's 6365 stay on your home network.
Keep valuable coins in a wallet on another computer, not in the server's.

### A second node on the same server

Two nodes keep a copy of the chain at home while one of them is restarted or
updated. Both run on the same machine, so they do not protect against a power
or internet cut; a node somewhere else does.

1. Create a second folder, for example `/mnt/user/appdata/nember-mainnet-2`
   (`chown 99:100`), with this `nember.conf` (the first node's address and port
   on your home network):

   ```ini
   server=1
   listen=1
   addnode=192.168.1.10:6362
   ```

2. *Add Container → Template:* **nember-mainnet** again and change: *Name*
   `nember-mainnet-2`, *Data* the new folder, *P2P port* (host side) `6372`.
   Leave *Solo pool* and *Block explorer* at `no` and clear the host ports of
   the pool (6364) and the explorer (6365), which the first node uses.
3. In the first node's `nember.conf` add `addnode=192.168.1.10:6372` and
   restart it, so the two nodes always find each other.

Problems
--------

| What you see | What to do |
| --- | --- |
| Container stops at once, log says `Cannot obtain a lock on data directory /data` | the folder does not belong to 99:100; step 3: `chown -R 99:100 /mnt/user/appdata/nember-testnet` |
| `getblockchaininfo` shows `"chain": "main"` (log: ports 6361/6362) | `testnet=1` is missing from `nember.conf` |
| 0 connections | check `addnode`, the other node and its firewall |
| Miner: `Rejected` for every share | wrong miner (use `nember-miner`) or a node and miner from different versions |
| Miner cannot connect to 16364 | *Solo pool* is `no`, or the port is not set in the template |
| Pool log: `refused login … not a valid address on this chain` | the user name must be a Nember testnet address (`T…`) |
