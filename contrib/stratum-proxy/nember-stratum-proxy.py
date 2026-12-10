#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Solo-mining bridge between a Nember node and a KAWPOW GPU miner.

    nemberd (RPC) <-> nember-stratum-proxy <-> kawpowminer (stratum+tcp)

The node builds the block (coinbase to its -miningaddress) and returns the
KAWPOW header hash in getblocktemplate ("pprpcheader"). The proxy hands that
header to the miner and passes a solution back with the node's "pprpcsb" call.
No coins or keys ever pass through the proxy.

Standard library only (Python 3.8+). Listens on 127.0.0.1 by default: the
stratum port is for miners on this computer, not for the network.
"""

import argparse
import asyncio
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

KAWPOW_EPOCH_LENGTH = 7500
# Unsent data a miner may have queued before it counts as not reading
# (a job is about 400 bytes, so this is hundreds of jobs).
MAX_WRITE_BUFFER = 256 * 1024

# --------------------------------------------------------------------------
# Keccak-256 (the original Keccak padding used by ethash, not NIST SHA3-256).
# Only needed for the epoch seed hash, so a small pure-Python version is fine.

_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_ROT = [
    [0, 36, 3, 41, 18],
    [1, 44, 10, 45, 2],
    [62, 6, 43, 15, 61],
    [28, 55, 25, 21, 56],
    [27, 20, 39, 8, 14],
]
_MASK = (1 << 64) - 1


def _rol(v, n):
    return ((v << n) | (v >> (64 - n))) & _MASK if n else v


def _keccak_f(a):
    for rc in _RC:
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                a[x][y] ^= d[x]
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rol(a[x][y], _ROT[x][y])
        for x in range(5):
            for y in range(5):
                a[x][y] = b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y])
        a[0][0] ^= rc


def keccak256(data: bytes) -> bytes:
    rate = 136
    msg = bytearray(data) + b"\x01"
    msg += b"\x00" * (-len(msg) % rate)
    msg[-1] |= 0x80
    a = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), rate):
        block = msg[off:off + rate]
        for i in range(rate // 8):
            a[i % 5][i // 5] ^= int.from_bytes(block[8 * i:8 * i + 8], "little")
        _keccak_f(a)
    out = b"".join(a[i % 5][i // 5].to_bytes(8, "little") for i in range(4))
    return out


assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"

# EmberPow: the seed chain starts at keccak256("Nember") instead of 32 zero bytes
# (Ravencoin), so it must match src/crypto/ethash/lib/ethash/ethash.cpp.
EMBERPOW_EPOCH0_SEED = keccak256(b"Nember")
assert EMBERPOW_EPOCH0_SEED.hex() == "365192176ad66433db1f0fb78263a0546db6647a964ba5c7b15d702c35fa7695"

_seed_cache = {0: EMBERPOW_EPOCH0_SEED}


def seed_hash(epoch: int) -> str:
    """EmberPow seed hash for an epoch: keccak256 applied `epoch` times to keccak256("Nember")."""
    best = max(e for e in _seed_cache if e <= epoch)
    seed = _seed_cache[best]
    for e in range(best + 1, epoch + 1):
        seed = keccak256(seed)
        _seed_cache[e] = seed
    return seed.hex()


def target_from_bits(bits_hex: str) -> str:
    bits = int(bits_hex, 16)
    exponent, mantissa = bits >> 24, bits & 0x007FFFFF
    target = mantissa << (8 * (exponent - 3)) if exponent > 3 else mantissa >> (8 * (3 - exponent))
    return "%064x" % target


def strip0x(s: str) -> str:
    return s[2:] if s.lower().startswith("0x") else s


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


# --------------------------------------------------------------------------
# Node RPC (cookie authentication, as nemberd writes it to its data folder)

class NodeRPC:
    def __init__(self, url, cookie_file, user, password):
        self.url = url
        self.cookie_file = cookie_file
        self.user = user
        self.password = password

    def _auth(self):
        if self.user:
            cred = "%s:%s" % (self.user, self.password)
        else:
            with open(self.cookie_file, "r") as f:
                cred = f.read().strip()
        return "Basic " + base64.b64encode(cred.encode()).decode()

    def call_sync(self, method, params):
        body = json.dumps({"jsonrpc": "1.0", "id": "proxy", "method": method, "params": params}).encode()
        req = urllib.request.Request(self.url, data=body, headers={
            "Content-Type": "application/json", "Authorization": self._auth()})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                reply = json.loads(r.read())
        except urllib.error.HTTPError as e:
            reply = json.loads(e.read() or b"{}")
            if not reply:
                raise
        if reply.get("error"):
            raise RuntimeError("%s: %s" % (method, reply["error"].get("message")))
        return reply.get("result")

    async def call(self, method, *params):
        return await asyncio.get_running_loop().run_in_executor(None, self.call_sync, method, list(params))


# --------------------------------------------------------------------------
# Stratum server (the plain "stratum+tcp" flavour of kawpowminer)

class Proxy:
    def __init__(self, rpc, poll_seconds, send_timeout=30.0, auth_timeout=30.0):
        self.rpc = rpc
        self.poll_seconds = poll_seconds
        self.send_timeout = send_timeout
        self.auth_timeout = auth_timeout
        self.clients = set()
        self.jobs = {}          # job id -> (header hash, height)
        self.job_counter = 0
        self.current = None     # last mining.notify params
        self.current_height = None
        self.refresh_now = asyncio.Event()

    async def poll_node(self):
        while True:
            try:
                tpl = await self.rpc.call("getblocktemplate", {"rules": ["segwit"]})
                await self.update_job(tpl)
            except Exception as e:  # node restarting, no peers, still in IBD...
                log("node: %s" % e)
            try:
                await asyncio.wait_for(self.refresh_now.wait(), self.poll_seconds)
            except asyncio.TimeoutError:
                pass
            self.refresh_now.clear()

    async def update_job(self, tpl):
        header = tpl.get("pprpcheader")
        if not header:
            raise RuntimeError("getblocktemplate has no pprpcheader: set miningaddress=<your T... address> in nember.conf")
        height = int(tpl["height"])
        if self.current and self.current[1] == header:
            return
        self.job_counter += 1
        job_id = "%x" % self.job_counter
        self.jobs[job_id] = (header, height)
        for old in [j for j in self.jobs if int(j, 16) < self.job_counter - 20]:
            del self.jobs[old]
        clean = height != self.current_height
        epoch = int(tpl.get("pprpcepoch", height // KAWPOW_EPOCH_LENGTH))
        target = target_from_bits(tpl["bits"])
        self.current = [job_id, header, seed_hash(epoch), "0x" + target, clean, height, tpl["bits"]]
        if clean:
            log("new block template: height %d, bits %s, %d transaction(s)" % (height, tpl["bits"], len(tpl.get("transactions", []))))
        self.current_height = height
        # Never wait for a miner here: one that stops reading must not stop
        # the jobs for the others (or the template polling).
        for w in list(self.clients):
            for obj in self.job_messages():
                self.write(w, obj)

    def write(self, writer, obj):
        """Queue a message without waiting. A miner whose unread data passes
        MAX_WRITE_BUFFER is not reading and is dropped."""
        if writer.is_closing():
            return False
        if writer.transport.get_write_buffer_size() > MAX_WRITE_BUFFER:
            log("closing a miner: not reading (%d bytes unsent)" % writer.transport.get_write_buffer_size())
            self.drop(writer)
            return False
        try:
            writer.write((json.dumps(obj) + "\n").encode())
        except (ConnectionError, OSError):
            self.drop(writer)
            return False
        return True

    async def send(self, writer, obj):
        if not self.write(writer, obj):
            return
        try:
            # A miner that stops reading would block drain() forever and stop
            # the jobs for everyone; drop it instead.
            await asyncio.wait_for(writer.drain(), self.send_timeout)
        except asyncio.TimeoutError:
            log("closing a miner: not reading (send timeout %d s)" % self.send_timeout)
            self.drop(writer)
        except (ConnectionError, OSError):
            self.drop(writer)

    def drop(self, writer):
        """Stop sending to a connection and abort it; handle_client cleans up."""
        self.clients.discard(writer)
        if writer.transport is not None:
            writer.transport.abort()

    def job_messages(self):
        if not self.current:
            return []
        return [{"id": None, "method": "mining.set_target", "params": [self.current[3]]},
                {"id": None, "method": "mining.notify", "params": self.current}]

    async def send_job(self, writer):
        for obj in self.job_messages():
            await self.send(writer, obj)

    async def handle_client(self, reader, writer):
        peer = writer.get_extra_info("peername")
        log("miner connected from %s:%s" % peer[:2])
        try:
            while True:
                # Until it has logged in, a connection gets auth_timeout seconds per line.
                # After that there is no idle limit: in solo mining a working miner
                # may send nothing until it finds a block.
                timeout = None if writer in self.clients else self.auth_timeout
                try:
                    line = await asyncio.wait_for(reader.readline(), timeout)
                except asyncio.TimeoutError:
                    log("closing a connection: no login within %d s" % self.auth_timeout)
                    break
                except ValueError:      # line longer than the stream limit
                    log("closing a connection: message too long")
                    break
                except (ConnectionError, OSError):
                    break
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                await self.handle_message(writer, msg)
        finally:
            self.clients.discard(writer)
            writer.close()
            log("miner disconnected")

    async def handle_message(self, writer, msg):
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or []
        reply = {"id": mid, "jsonrpc": "2.0", "result": None, "error": None}

        if method == "mining.subscribe":
            # kawpowminer tries the other stratum flavours first; refuse them so
            # it settles on plain stratum.
            if len(params) > 1 and str(params[1]).startswith("EthereumStratum"):
                reply["error"] = [20, "use stratum+tcp://", None]
            else:
                reply["result"] = [None, ""]
        elif method in ("mining.hello", "eth_submitLogin"):
            reply["error"] = [20, "use stratum+tcp://", None]
        elif method == "mining.authorize":
            reply["result"] = True
            await self.send(writer, reply)
            self.clients.add(writer)
            log("miner authorized as %s" % (params[0] if params else "?"))
            await self.send_job(writer)
            return
        elif method == "mining.submit":
            reply["result"], reply["error"] = await self.submit(params)
        else:
            reply["error"] = [20, "unknown method %s" % method, None]
        await self.send(writer, reply)

    async def submit(self, params):
        try:
            _worker, job_id, nonce, header, mix = params[:5]
        except (ValueError, TypeError, KeyError):
            return False, [20, "bad submit", None]
        if not all(isinstance(v, str) for v in (job_id, nonce, header, mix)):
            return False, [20, "bad submit", None]
        header, nonce, mix = strip0x(header), strip0x(nonce), strip0x(mix)
        if job_id not in self.jobs or self.jobs[job_id][0] != header:
            return False, [21, "stale job", None]
        height = self.jobs[job_id][1]
        if self.current_height is not None and height < self.current_height:
            # A second solution for a block that was already found.
            return False, [21, "stale job (block %d already found)" % height, None]
        try:
            result = await self.rpc.call("pprpcsb", header, mix, nonce)
        except Exception as e:
            log("block at height %d REJECTED: %s" % (height, e))
            return False, [23, str(e), None]
        # pprpcsb returns true when the block is accepted, otherwise a reason
        # string such as "duplicate" or "high-hash".
        if result is not True and result != "inconclusive":
            log("block at height %d REJECTED: %s" % (height, result))
            return False, [23, str(result), None]
        log("BLOCK FOUND at height %d (nonce %s)" % (height, nonce))
        self.refresh_now.set()
        return True, None


def default_cookie(testnet):
    if os.name == "nt":
        base = os.path.join(os.environ.get("APPDATA", ""), "Nember")
    else:
        base = os.path.expanduser("~/.nember")
    return os.path.join(base, "testnet1", ".cookie") if testnet else os.path.join(base, ".cookie")


async def main_async(args):
    rpc = NodeRPC("http://%s:%d/" % (args.rpchost, args.rpcport), args.cookie, args.rpcuser, args.rpcpassword)
    info = await rpc.call("getblockchaininfo")
    log("node: chain %s, height %d" % (info["chain"], info["blocks"]))
    proxy = Proxy(rpc, args.poll, args.send_timeout, args.auth_timeout)
    # Real stratum lines are well under 4 KiB; a longer one closes the connection.
    server = await asyncio.start_server(proxy.handle_client, args.host, args.port, limit=4096)
    log("stratum listening on %s:%d; start the miner with -P stratum+tcp://%s@%s:%d"
        % (args.host, args.port, "nember", args.host, args.port))
    async with server:
        await asyncio.gather(server.serve_forever(), proxy.poll_node())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mainnet", action="store_true", help="use mainnet ports and cookie (default: testnet)")
    p.add_argument("--host", default="127.0.0.1", help="stratum listen address (default 127.0.0.1)")
    p.add_argument("--port", type=int, default=16363, help="stratum listen port (default 16363)")
    p.add_argument("--rpchost", default="127.0.0.1")
    p.add_argument("--rpcport", type=int, help="node RPC port (default 16361, mainnet 6361)")
    p.add_argument("--cookie", help="path to the node's .cookie file")
    p.add_argument("--rpcuser", help="RPC user instead of the cookie")
    p.add_argument("--rpcpassword", default="")
    p.add_argument("--poll", type=float, default=2.0, help="seconds between template checks (default 2)")
    p.add_argument("--send-timeout", type=float, default=30.0,
                   help="drop a miner that does not read a job within this many seconds (default 30)")
    p.add_argument("--auth-timeout", type=float, default=30.0,
                   help="seconds a new connection has to log in (default 30)")
    args = p.parse_args()
    testnet = not args.mainnet
    if args.rpcport is None:
        args.rpcport = 16361 if testnet else 6361
    if args.cookie is None:
        args.cookie = default_cookie(testnet)
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        pass
    except Exception as e:
        log("error: %s" % e)
        sys.exit(1)


if __name__ == "__main__":
    main()
