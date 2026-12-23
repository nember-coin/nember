# Docker image

A small runtime image for the node daemon, built from the packaged Linux
release that CI produces. See the comments in [Dockerfile](Dockerfile).

On Unraid, use the template and step-by-step guide in
[`contrib/unraid`](../unraid/README.md).

## Run

```sh
docker load -i nember-node-docker.tar.gz
docker run -d --name nember-node \
  --cpus 2 --memory 2g \
  -v /mnt/user/appdata/nember:/data \
  -p 6362:6362 \
  nember-node:latest
```

- `--cpus 2 --memory 2g` keeps the node from competing with other services.
- `/data` holds the blockchain, wallet and config. Back it up; never share it.
- Only the P2P port is published. **Do not publish the RPC port to the
  internet.** If you need RPC from your LAN, set `rpcbind`, `rpcallowip`
  (your LAN range only) and a strong `rpcauth` in `/data/nember.conf`, then
  publish the RPC port bound to your LAN address only.

## Optional solo pool

The image also contains the solo pool (`contrib/solo-pool`). It is off by
default. To run it next to the node in the same container:

```sh
docker run -d --name nember-node \
  --cpus 2 --memory 2g \
  -v /mnt/user/appdata/nember:/data \
  -p 6362:6362 -p 6364:6364 \
  -e NEMBER_SOLO_POOL=yes \
  nember-node:latest
```

- The pool talks to the node over RPC on 127.0.0.1 inside the container,
  with the node's cookie. RPC is still not published.
- Miners connect to port 16364 (mainnet 6364) with their own address as user
  name; each block pays its finder directly. The pool holds no coins.
- Statistics go to `/data/pool-stats.json`; pool log lines appear in
  `docker logs` next to the node's.
- More options in `NEMBER_POOL_ARGS`, for example `-e NEMBER_POOL_ARGS="--share-interval 15"`.
- If the pool stops (for example while the node is still starting), it is
  restarted after 15 seconds. `docker stop` stops both.

## Optional block explorer

```sh
docker run -d --name nember-node ... -p 16365:16365 -e NEMBER_EXPLORER=yes nember-node:latest
```

- Web page on port 16365 (mainnet 6365): blocks, transactions, addresses,
  the supply check, who finds blocks and chain reorganisations
  (`contrib/explorer/README.md`). Index in `/data/explorer.sqlite`.
- Transactions and addresses need `txindex=1`, `addressindex=1`,
  `spentindex=1` and `timestampindex=1` in `/data/nember.conf`; after adding
  them, start the node once with `-reindex` (container argument).
- More options in `NEMBER_EXPLORER_ARGS`. Home network only.

## Example `/data/nember.conf` (testnet)

```ini
testnet=1
server=1
listen=1
# Connect to your other node manually (the testnet has no DNS seeds):
# addnode=192.168.1.20:16362
```

The container runs as UID 99 / GID 100 (Unraid `nobody:users`). If you run it
elsewhere, make sure the mapped data directory is writable by that user, or
rebuild with `--build-arg UID=... --build-arg GID=...`.
