> **For a private test network of your own.** This guide was written in November
> 2026, before the mainnet started. No public testnet is running at the moment;
> for quick tests use regtest (`nemberd -regtest`). To run a normal node see
> [nember.org/docs/node](https://nember.org/docs/node/).

Resetting the testnet
=====================

A **testnet reset** starts the test chain again from block 1. The genesis block
stays the same; every block after it is thrown away. Nember does this when a
consensus rule changes in a way that makes the old blocks invalid, for example
the slow start in [CHANGES.md](CHANGES.md) item 6.

The reset is announced in `doc/CHANGES.md` together with the rule change. Testnet
coins have no value, so nothing is lost except the old test blocks.

What is kept and what is not
----------------------------

| Kept | Thrown away |
| --- | --- |
| `nember.conf` (it is outside the `testnet1` folder) | old blocks and chain state |
| `wallet.dat`: your keys and addresses | old balances and transactions (they came from old blocks) |
| | peer lists, mempool, fee estimates |

Nothing is deleted outright: the old folder is renamed, so you can go back if
something goes wrong. Delete it yourself once the new chain works.

**Every node must do the reset and run the new version.** A node that keeps the
old blocks stays on the old chain, because the old chain has more work. A new
node refuses blocks from an old one, so the two simply stop agreeing.

While one node is already reset and the other is not, the new node's
`debug.log` shows `InvalidChainFound` for the old block 1 and
`Misbehaving ... BAN THRESHOLD EXCEEDED` for the old node. This is expected: it
proves the new rule rejects the old blocks. Nodes added with `addnode` are not
banned (`listbanned` stays empty), and they agree again as soon as the second
node is reset.

Use the stratum proxy from the same version as the node: after an
algorithm change (EmberPow), an old proxy sends the wrong epoch seed.

1. Get the new builds
---------------------

From the **Build** run on `main` that contains the change (GitHub → Actions),
download `nember-docker` and `nember-windows`, and check each file against its
`.sha256sum`, exactly as in [testnet.md](testnet.md) step 1.

2. Windows node
---------------

Folders below are the defaults from [testnet.md](testnet.md).

```powershell
# 1. stop the node and wait until nemberd.exe has exited
C:\Nember\nember-<old-version>\bin\nember-cli.exe stop

# 2. keep the old chain as a backup, start an empty folder, bring the wallet back
$d = "$env:APPDATA\Nember"
$old = "testnet1-old-$(Get-Date -Format yyyyMMdd-HHmm)"
Rename-Item "$d\testnet1" $old
New-Item -ItemType Directory "$d\testnet1"
Copy-Item "$d\$old\wallet.dat" "$d\testnet1\"
```

3. Unzip the new `nember-<version>-win64.zip` into `C:\Nember` next to the old
   one.
4. Start the new node **once** with `-zapwallettxes=1`. This clears the old
   transactions from the wallet (keys stay) and rescans the new chain:

   ```powershell
   C:\Nember\nember-<new-version>\bin\nemberd.exe -zapwallettxes=1
   ```

   Later starts need no extra option.

3. Server node (Docker)
-----------------------

```sh
# on the server
cd /mnt/user/appdata
sha256sum -c nember-node-docker.tar.gz.sha256sum
docker stop nember-testnet && docker rm nember-testnet
docker load -i nember-node-docker.tar.gz          # replaces nember-node:latest

D=/mnt/user/appdata/nember-testnet
OLD=$D/testnet1-old-$(date +%Y%m%d-%H%M)
mv $D/testnet1 $OLD
mkdir $D/testnet1 && cp $OLD/wallet.dat $D/testnet1/
chown -R 99:100 $D/testnet1
```

Start the container again (template **nember-testnet** → Apply, or the
`docker run` line in [testnet.md](testnet.md)), but add `-zapwallettxes=1` to the
first start only:

```sh
docker run -d --name nember-testnet --restart unless-stopped \
  --cpus 2 --memory 2g --stop-timeout 120 \
  -v /mnt/user/appdata/nember-testnet:/data -p 16362:16362 \
  nember-node:latest -zapwallettxes=1
```

On the next restart, recreate the container without `-zapwallettxes=1` (or
switch back to the template).

4. Check
--------

On both nodes:

```sh
nember-cli getblockchaininfo     # "chain": "test", "blocks": 0 at first
nember-cli getconnectioncount    # 1 or more
nember-cli getnetworkinfo        # "subversion" is the new version
nember-cli getwalletinfo         # "balance": 0, your addresses are still there
```

On Windows, run these from `C:\Nember\nember-<new-version>\bin`; on the server, as
`docker exec nember-testnet nember-cli -datadir=/data …`.

After mining a few blocks, both nodes must show the same `bestblockhash`. For
the slow start (CHANGES.md item 6), block 1 pays **0.00124007 NEMB**
(25 NEMB / 20,160, rounded down to whole favils):

```sh
nember-cli getblock $(nember-cli getblockhash 1) 2
# look at tx[0] → vout[0] → "value"
```

When both nodes agree, delete the `testnet1-old-…` folders.

The backup folder name includes the time, so a second reset on the same day
does not collide with the first one.

This guide was first used on 2026-11-28 for the slow-start reset: both nodes
were reset, the Windows node mined 182 blocks, and block 1 paid 0.00124007 NEMB
on both nodes.

It was used again on 2026-11-28 for EmberPow ([CHANGES.md](CHANGES.md) item 7),
with nember-miner built from the matching EmberPow change. The RTX 3050 built
the fixed 2.54 GB DAG and mined 134 blocks. Both nodes agreed on the tip, and
block 1 paid 0.00124007 NEMB again. Before the reset, on two isolated test
nodes, an unmodified KAWPOW miner had 0 of 836 solutions accepted.

If something goes wrong
-----------------------

Stop the node, delete the new `testnet1`, rename `testnet1-old-…` back to
`testnet1` and start the **old** version. You are back where you started.
