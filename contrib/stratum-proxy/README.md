Nember stratum proxy
====================

Solo mining with `nember-miner` (EmberPow) on your own node:

```
nemberd (RPC 16361) <-> nember-stratum-proxy (16363) <-> nember-miner
```

The node builds every block itself and pays the reward to its
`miningaddress`. The proxy only passes the work (`getblocktemplate` →
`pprpcheader`) to the miner and the solution back to the node (`pprpcsb`).
No coins or keys pass through it.

Since EmberPow (doc/CHANGES.md item 7) the miner must be `nember-miner` with
EmberPow support; unmodified KAWPOW miners produce wrong hashes.

Requirements: Python 3.8 or newer, nothing else.

1. Node setup
-------------

Add to `nember.conf` (testnet shown) and restart the node:

```ini
testnet=1
server=1
# a T... address from your own wallet: nember-cli getnewaddress
miningaddress=T...
```

The node must have at least one peer, or `getblocktemplate` refuses to work.

On a new chain whose last block is more than a day old the node thinks it is
still downloading blocks and will not give out work. Add `maxtipage=31536000`
(one year) to `nember.conf` until the chain is mined regularly.

2. Start the proxy
------------------

```sh
python3 contrib/stratum-proxy/nember-stratum-proxy.py
```

It reads the node's RPC cookie from the default data folder
(`%APPDATA%\Nember\testnet1\.cookie` on Windows, `~/.nember/testnet1/.cookie`
on Linux). Options: `--cookie`, `--rpcport`, `--port`, `--mainnet`; see
`--help`.

The stratum port listens on `127.0.0.1` only. Use `--host` with a home-network
address only if the miner runs on another computer at home, and never forward
the port on the router.

A miner that stops reading its jobs is disconnected, so it cannot hold up the
others; a new connection has 30 seconds to log in (`--auth-timeout`), and a
message longer than 4 KiB closes the connection.

3. Start the miner
------------------

```sh
nember-miner -U -P stratum+tcp://nember@127.0.0.1:16363
```

Use `stratum+tcp://` exactly: the proxy speaks the plain stratum flavour and
refuses the others. The user name is not checked.

The proxy prints `BLOCK FOUND at height N` for each accepted block. Check it
on the node with `nember-cli getblockcount` and `nember-cli getbalance`
(mined coins can be spent after 100 confirmations).
