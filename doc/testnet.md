> **For a private test network of your own.** This guide was written in November
> 2026, before the mainnet started. No public testnet is running at the moment;
> for quick tests use regtest (`nemberd -regtest`). To run a normal node see
> [nember.org/docs/node](https://nember.org/docs/node/).

Private testnet (stage 1)
=========================

Two nodes on the same local network: one in Docker on a LAN server, one on
a Windows PC. They are connected by hand (`addnode`); the testnet has no DNS
seeds. **No port is forwarded on the router** and RPC never leaves the machine.

| | Testnet |
| --- | --- |
| P2P port | 16362 |
| RPC port | 16361 (localhost only) |
| Data folder | `testnet1` inside the data directory |
| Genesis | `00000074ff21c81acbf69c542b1c7168c983973c9c540d1d65582ce431345772` |
| Addresses | start with `T` |

New blocks need `nember-miner` and a GPU. Until then the chain is only the
genesis block, which is enough to check that the nodes connect and agree.

1. Get the builds
-----------------

From the latest successful **Build** run on `main` (GitHub → Actions), download:

- `nember-docker` → `nember-node-docker.tar.gz` (server)
- `nember-windows` → `nember-<version>-win64.zip` (Windows)

Check each file against its `.sha256sum`.

2. Server node (Docker)
-----------------------

```sh
# on the server
sha256sum -c nember-node-docker.tar.gz.sha256sum
docker load -i nember-node-docker.tar.gz           # gives nember-node:latest
mkdir -p /mnt/user/appdata/nember-testnet
chown 99:100 /mnt/user/appdata/nember-testnet
cp nember-testnet.xml /boot/config/plugins/dockerMan/templates-user/
```

Create `/mnt/user/appdata/nember-testnet/nember.conf`:

```ini
testnet=1
server=1
listen=1
# the Windows PC on your home network
addnode=192.168.1.20:16362
```

Then Docker → Add Container → Template **nember-testnet** → Apply. The template
limits the node to 2 CPU cores and 2 GB RAM and publishes only port 16362.

If the server refuses because it cannot download `nember-node:latest` (the image is
only loaded locally under this name), start it from the console:

```sh
docker run -d --name nember-testnet --restart unless-stopped \
  --cpus 2 --memory 2g --stop-timeout 120 \
  -v /mnt/user/appdata/nember-testnet:/data -p 16362:16362 nember-node:latest
```

Check it:

```sh
docker exec nember-testnet nember-cli -datadir=/data getblockchaininfo
docker exec nember-testnet nember-cli -datadir=/data getpeerinfo
```

3. Windows node
---------------

1. Unzip `nember-<version>-win64.zip`, for example to `C:\Nember`. The
   programs are in `C:\Nember\nember-<version>\bin`: `nemberd.exe` (node),
   `nember-cli.exe` (commands) and `nember-qt.exe` (wallet window).
2. Create `%APPDATA%\Nember\nember.conf`:

   ```ini
   testnet=1
   server=1
   listen=1
   # the LAN server
   addnode=192.168.1.10:16362
   ```

   (This version does not support `[test]` sections in the config file; put
   the lines directly as above.)

3. Start the node in a terminal: `C:\Nember\nember-<version>\bin\nemberd.exe`,
   or open `nember-qt.exe` for the wallet window (it reads the same config).
4. When Windows Firewall asks, allow **private networks only**.
5. In a second terminal:

   ```powershell
   cd C:\Nember\nember-<version>\bin
   .\nember-cli.exe getblockchaininfo
   .\nember-cli.exe getpeerinfo
   ```

4. Acceptance check (stage 1)
-----------------------------

Both nodes must show:

- `getconnectioncount` ≥ 1;
- `getblockchaininfo` → `"chain": "test"` and the same `bestblockhash`
  (the genesis hash above until mining starts).

Security reminders
------------------

- Never forward 16361 (RPC) anywhere. Nember uses the cookie file in the data
  folder for RPC, so no password needs to be written down.
- The testnet wallet has no value, but treat its keys as if it had: back up the
  data folder, never share it.
- Stop the node with `nember-cli stop` (Windows) or by stopping the container
  (server); both shut down cleanly.

Resetting the chain
-------------------

When a consensus change makes the old test blocks invalid, the testnet starts
again from block 1. See [testnet-reset.md](testnet-reset.md): it keeps your
wallet and config and renames the old chain folder instead of deleting it.
