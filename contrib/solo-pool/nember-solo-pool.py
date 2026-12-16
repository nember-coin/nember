#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Nember solo pool: many miners, each paid directly by the block itself.

    nemberd (RPC, localhost only) <-> nember-solo-pool <-> GPU miners (stratum+tcp)

Each miner logs in with its own Nember address as the user name
(ADDRESS or ADDRESS.worker). For every miner the pool builds its own block
template whose coinbase pays the whole reward (subsidy + fees) to that
address. The pool has no wallet, no keys and no balances: coins never pass
through it. The node checks every block; a mistake in the pool can only make
the node reject a block, never pay the wrong person.

Shares are checked by the node's getkawpowhash RPC, so the pool itself does
not compute EmberPow. Standard library only (Python 3.8+).
"""

import argparse
import asyncio
import base64
import collections
import hashlib
import json
import os
import re
import socket
import struct
import sys
import time
import urllib.error
import urllib.request

KAWPOW_EPOCH_LENGTH = 7500
COINBASE_TAG = b"/nember-solo/"  # default; --coinbase-tag sets another one
TAG_RE = re.compile(rb"/[ -.0-~]{1,40}/")


def coinbase_tag(text):
    """--coinbase-tag value: 1 to 40 printable ASCII characters between two slashes, no slash
    inside (for example /pool.example.org/), so a block explorer can find it in the coinbase."""
    try:
        raw = text.encode("ascii")
    except UnicodeEncodeError:
        raw = b""
    if not TAG_RE.fullmatch(raw):
        raise argparse.ArgumentTypeError("%r: use 1-40 printable ASCII characters between two slashes, "
                                         "for example /pool.example.org/" % text)
    return raw
MAX_TARGET = (1 << 256) - 1

# --------------------------------------------------------------------------
# Keccak-256 (original Keccak padding, as ethash uses). Same code as in
# contrib/stratum-proxy; only needed for the epoch seed hash.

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
    return b"".join(a[i % 5][i // 5].to_bytes(8, "little") for i in range(4))


assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"

# EmberPow: the seed chain starts at keccak256("Nember") (src/crypto/ethash/lib/ethash/ethash.cpp).
EMBERPOW_EPOCH0_SEED = keccak256(b"Nember")
assert EMBERPOW_EPOCH0_SEED.hex() == "365192176ad66433db1f0fb78263a0546db6647a964ba5c7b15d702c35fa7695"
_seed_cache = {0: EMBERPOW_EPOCH0_SEED}


def seed_hash(epoch: int) -> str:
    best = max(e for e in _seed_cache if e <= epoch)
    seed = _seed_cache[best]
    for e in range(best + 1, epoch + 1):
        seed = keccak256(seed)
        _seed_cache[e] = seed
    return seed.hex()


# --------------------------------------------------------------------------
# Serialization, the same way the node does it (little-endian, uint256 stored
# byte-reversed compared with its hex form).

def sha256d(b: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def varint(n: int) -> bytes:
    if n < 0xfd:
        return bytes([n])
    if n <= 0xffff:
        return b"\xfd" + struct.pack("<H", n)
    if n <= 0xffffffff:
        return b"\xfe" + struct.pack("<I", n)
    return b"\xff" + struct.pack("<Q", n)


def push_data(b: bytes) -> bytes:
    assert len(b) < 0x4c
    return bytes([len(b)]) + b


def script_int(n: int) -> bytes:
    """CScript() << n, as the node writes the height into the coinbase (BIP34)."""
    if n == 0:
        return b"\x00"
    if 1 <= n <= 16:
        return bytes([0x50 + n])            # OP_1 .. OP_16
    out = bytearray()
    while n:
        out.append(n & 0xff)
        n >>= 8
    if out[-1] & 0x80:
        out.append(0)
    return push_data(bytes(out))


def hex_to_uint256(h: str) -> bytes:
    """Hex as the node prints a uint256 (GetHex) -> the 32 bytes it serializes."""
    return bytes.fromhex(h.rjust(64, "0"))[::-1]


def uint256_to_hex(b: bytes) -> str:
    return b[::-1].hex()


def target_from_bits(bits: int) -> int:
    exponent, mantissa = bits >> 24, bits & 0x007FFFFF
    return mantissa << (8 * (exponent - 3)) if exponent > 3 else mantissa >> (8 * (3 - exponent))


def merkle_root(txids):
    """txids: list of 32-byte hashes in serialized order (coinbase first)."""
    level = list(txids)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [sha256d(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def merkle_branch(txids):
    """Sibling hashes on the path from the coinbase (position 0) to the root.
    txids: the other transactions in serialized order. Computed once per template."""
    branch, level = [], [None] + list(txids)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        branch.append(level[1])
        level = [None] + [sha256d(level[i] + level[i + 1]) for i in range(2, len(level), 2)]
    return branch


def merkle_root_from_branch(coinbase_txid, branch):
    h = coinbase_txid
    for sibling in branch:
        h = sha256d(h + sibling)
    return h


def build_coinbase(height, extranonce, payout_script, value, witness_commitment):
    """Returns (txid, serialized transaction with witness when needed)."""
    script_sig = script_int(height) + push_data(extranonce) + push_data(COINBASE_TAG)
    assert 2 <= len(script_sig) <= 100
    txin = b"\x00" * 32 + b"\xff\xff\xff\xff" + varint(len(script_sig)) + script_sig + b"\xff\xff\xff\xff"
    outputs = [struct.pack("<q", value) + varint(len(payout_script)) + payout_script]
    if witness_commitment:
        outputs.append(struct.pack("<q", 0) + varint(len(witness_commitment)) + witness_commitment)
    body_in = varint(1) + txin
    body_out = varint(len(outputs)) + b"".join(outputs)
    version, locktime = struct.pack("<i", 2), struct.pack("<I", 0)
    plain = version + body_in + body_out + locktime
    if witness_commitment:
        # The commitment requires the coinbase witness to be one 32-byte reserved value.
        witness = varint(1) + varint(32) + b"\x00" * 32
        full = version + b"\x00\x01" + body_in + body_out + witness + locktime
    else:
        full = plain
    return sha256d(plain), full


def kawpow_header(version, prev_hash, merkle, ntime, bits, height):
    """The 80 bytes the node hashes in CBlockHeader::GetKAWPOWHeaderHash (CKAWPOWInput)."""
    return (struct.pack("<i", version) + prev_hash + merkle +
            struct.pack("<III", ntime, bits, height))


def keepalive(sock):
    """TCP keepalive: a miner whose network went away without closing the connection
    (sleep, Wi-Fi change, new IP) is noticed in about two minutes, so its dead
    connections do not use up the per-IP limit until the idle timeout."""
    if sock is None:
        return
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for name, value in (("TCP_KEEPIDLE", 60), ("TCP_KEEPINTVL", 20), ("TCP_KEEPCNT", 3)):
            if hasattr(socket, name):
                sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), value)
    except OSError:
        pass


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


# --------------------------------------------------------------------------
# Node RPC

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
        body = json.dumps({"jsonrpc": "1.0", "id": "pool", "method": method, "params": params}).encode()
        req = urllib.request.Request(self.url, data=body, headers={
            "Content-Type": "application/json", "Authorization": self._auth()})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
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
# Block template and per-miner jobs

class Template:
    """One getblocktemplate answer, shared by all miners until the next one."""

    def __init__(self, tpl):
        self.height = int(tpl["height"])
        self.version = int(tpl["version"])
        self.prev_hash = hex_to_uint256(tpl["previousblockhash"])
        self.ntime = int(tpl["curtime"])
        self.bits = int(tpl["bits"], 16)
        self.target = target_from_bits(self.bits)
        self.value = int(tpl["coinbasevalue"])
        commitment = tpl.get("default_witness_commitment")
        self.witness_commitment = bytes.fromhex(commitment) if commitment else b""
        txs = tpl.get("transactions", [])
        self.txids = [hex_to_uint256(t["txid"]) for t in txs]
        self.txdata = [bytes.fromhex(t["data"]) for t in txs]
        self.branch = merkle_branch(self.txids)
        self.epoch = int(tpl.get("pprpcepoch", self.height // KAWPOW_EPOCH_LENGTH))
        self.seed = seed_hash(self.epoch)
        self.key = tpl.get("longpollid") or (tpl["previousblockhash"] + str(len(txs)))


class Job:
    def __init__(self, job_id, template, payout_script, extranonce, share_target=MAX_TARGET):
        self.id = job_id
        self.template = template
        # A share target harder than the block target would hide blocks.
        self.share_target = max(share_target, template.target)
        txid, self.coinbase = build_coinbase(template.height, extranonce, payout_script,
                                             template.value, template.witness_commitment)
        self.merkle = merkle_root_from_branch(txid, template.branch)
        header = kawpow_header(template.version, template.prev_hash, self.merkle,
                               template.ntime, template.bits, template.height)
        self.header_hash = uint256_to_hex(sha256d(header))

    def block(self, nonce: int, mix_hex: str) -> bytes:
        t = self.template
        header = (kawpow_header(t.version, t.prev_hash, self.merkle, t.ntime, t.bits, t.height) +
                  struct.pack("<Q", nonce) + hex_to_uint256(mix_hex))
        return header + varint(1 + len(t.txdata)) + self.coinbase + b"".join(t.txdata)


def retarget(share_hashes, shares, elapsed, interval, min_hashes):
    """Vardiff: hashes per share so that this miner sends one share every `interval` s.

    share_hashes: current average hashes per share; shares: accepted in the last
    `elapsed` seconds. Moves at most 4x per step, never below min_hashes.
    """
    if shares:
        wanted = shares * share_hashes / max(elapsed, 1e-3) * interval
    else:
        wanted = share_hashes / 4
    wanted = min(max(wanted, share_hashes / 4), share_hashes * 4)
    return max(wanted, min_hashes)


class Miner:
    """One stratum connection."""

    def __init__(self, writer, ip, extranonce, share_hashes):
        self.writer = writer
        self.ip = ip
        self.extranonce = extranonce
        self.address = None
        self.worker = ""
        self.script = None
        self.jobs = {}
        self.job_counter = 0
        # Nonces already sent, per header hash: jobs with the same template share
        # a header hash, so a duplicate is caught across them too. The value is the
        # mix hash of an accepted share, or "" while it is checked or was refused.
        self.nonces = collections.defaultdict(dict)
        self.failed_logins = 0
        self.unflushed_invalid = 0           # counted into the stats with the first accepted share
        self.unflushed_stale = 0
        self.shares = 0
        self.bad_shares = 0
        self.stale_shares = 0
        self.agent = ""                      # miner software, from mining.subscribe
        self.logged_reject = False           # first refused share of a connection is logged
        self.share_hashes = share_hashes     # vardiff: average hashes per share
        self.window_start = time.time()
        self.window_shares = 0
        self.msg_window = (0, 0)             # (second, messages in it)
        self.closed = False

    @property
    def name(self):
        return self.address + ("." + self.worker if self.worker else "")


class AddressStats:
    """Per payout address: what the stats file shows. No IP addresses are kept."""

    WINDOW = 600    # seconds for the hashrate estimate
    MAX_WORKERS = 64
    FORGET = 7 * 86400    # an address without blocks and without shares for this long is dropped

    def __init__(self):
        self.workers = set()
        self.shares = 0
        self.invalid_shares = 0
        self.stale_shares = 0
        self.blocks = 0
        self.last_share = 0.0
        self.recent = collections.deque()   # (time, hashes) of accepted shares

    def add_share(self, hashes, now, worker):
        if len(self.workers) < self.MAX_WORKERS:
            self.workers.add(worker)
        self.shares += 1
        self.last_share = now
        self.recent.append((now, hashes))

    def hashrate(self, now):
        while self.recent and self.recent[0][0] < now - self.WINDOW:
            self.recent.popleft()
        if not self.recent:
            return 0.0
        span = max(now - self.recent[0][0], 60.0)
        return sum(h for _, h in self.recent) / min(span, self.WINDOW)


class Pool:
    def __init__(self, rpc, args):
        self.rpc = rpc
        self.args = args
        self.template = None
        self.miners = set()
        self.open_connections = 0            # every socket, logged in or not
        self.conns_per_ip = collections.Counter()
        self.banned = {}                     # ip -> unban time
        self.next_extranonce = int.from_bytes(os.urandom(4), "little")
        self.refresh_now = asyncio.Event()
        self.check_slots = asyncio.Semaphore(args.max_checks)
        self.address_slots = asyncio.Semaphore(2)
        self.address_cache = collections.OrderedDict()   # address -> scriptPubKey hex or None
        # An address appears here only with its first accepted share, so logins
        # alone cannot grow the stats file.
        self.stats = {}
        self.blocks = collections.deque(maxlen=50)
        self.started = time.time()
        self.chain = ""

    # --- node side ---------------------------------------------------------

    async def poll_node(self):
        last_build = 0.0
        while True:
            try:
                tpl = Template(await self.rpc.call("getblocktemplate", {"rules": ["segwit"]}))
                # New jobs when the template changed, and at least every 60 s so
                # the block time keeps moving.
                if not self.template or tpl.key != self.template.key or time.time() - last_build > 60:
                    clean = not self.template or tpl.height != self.template.height
                    self.template = tpl
                    last_build = time.time()
                    if clean:
                        log("new block template: height %d, bits %08x, %d transaction(s), reward %.8f"
                            % (tpl.height, tpl.bits, len(tpl.txids), tpl.value / 1e8))
                    # Concurrently: one slow connection must not hold up the others.
                    await asyncio.gather(*(self.send_job(m, clean) for m in list(self.miners)))
            except Exception as e:  # node restarting, no peers, still in IBD...
                log("node: %s" % e)
            try:
                await asyncio.wait_for(self.refresh_now.wait(), self.args.poll)
            except asyncio.TimeoutError:
                pass
            self.refresh_now.clear()

    # --- housekeeping ------------------------------------------------------

    async def housekeeping(self):
        """Lower the share difficulty of quiet miners, write stats, log a summary."""
        last_summary = time.time()
        while True:
            await asyncio.sleep(min(5.0, self.args.share_interval))
            now = time.time()
            # A quiet miner gets easier shares, but not in its first minute: an old card
            # may still be building the 2.5 GB DAG.
            quiet = max(3 * self.args.share_interval, 60.0)
            await asyncio.gather(*(
                self.set_share_hashes(m, retarget(m.share_hashes, 0, now - m.window_start,
                                                  self.args.share_interval, self.args.min_share_hashes))
                for m in list(self.miners)
                if m.window_shares == 0 and now - m.window_start >= quiet))
            for ip in [ip for ip, until in self.banned.items() if until < now]:
                del self.banned[ip]
            for address in [a for a, st in self.stats.items()
                            if not st.blocks and st.last_share < now - AddressStats.FORGET]:
                del self.stats[address]
            if self.args.stats_file:
                self.write_stats(now)
            if now - last_summary >= 300:
                last_summary = now
                rate = sum(s.hashrate(now) for s in self.stats.values())
                log("summary: %d miner connection(s), %.2f MH/s, %d block(s) found since start"
                    % (len(self.miners), rate / 1e6, sum(s.blocks for s in self.stats.values())))

    def write_stats(self, now):
        miners = []
        for address, s in sorted(self.stats.items()):
            miners.append({
                "address": address,
                "workers": sorted(s.workers),
                "hashrate": round(s.hashrate(now)),
                "shares": s.shares,
                "invalid_shares": s.invalid_shares,
                "stale_shares": s.stale_shares,
                "blocks": s.blocks,
                "last_share": iso(s.last_share) if s.last_share else None,
            })
        data = {
            "updated": iso(now),
            "started": iso(self.started),
            "chain": self.chain,
            "height": self.template.height if self.template else None,
            "connections": len(self.miners),
            "pool_hashrate": sum(m["hashrate"] for m in miners),
            "fee_percent": 0,
            "coinbase_tag": COINBASE_TAG.decode(),
            "miners": miners,
            "blocks": list(self.blocks),
        }
        tmp = self.args.stats_file + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(data, f, indent=1)
            os.replace(tmp, self.args.stats_file)
        except OSError as e:
            log("could not write stats: %s" % e)

    # --- miner side --------------------------------------------------------

    async def send(self, miner, obj):
        if miner.closed:
            return
        try:
            miner.writer.write((json.dumps(obj) + "\n").encode())
            # A peer that stops reading would block drain() forever; drop it instead.
            await asyncio.wait_for(miner.writer.drain(), self.args.send_timeout)
        except asyncio.TimeoutError:
            log("closing %s: not reading (send timeout %d s)" % (miner.ip, self.args.send_timeout))
            self.drop(miner)
        except (ConnectionError, OSError):
            self.drop(miner)

    def drop(self, miner):
        """Stop sending to a connection and abort it; handle_client cleans up."""
        miner.closed = True
        self.miners.discard(miner)
        transport = miner.writer.transport
        if transport is not None:
            transport.abort()

    async def send_job(self, miner, clean):
        t = self.template
        if not t or not miner.script:
            return
        miner.job_counter += 1
        share_target = MAX_TARGET // max(1, int(miner.share_hashes))
        job = Job("%x" % miner.job_counter, t, miner.script, miner.extranonce, share_target)
        miner.jobs[job.id] = job
        for old in [j for j in miner.jobs if int(j, 16) <= miner.job_counter - 10]:
            del miner.jobs[old]
        live = {j.header_hash for j in miner.jobs.values()}
        for h in [h for h in miner.nonces if h not in live]:
            del miner.nonces[h]
        target = "0x%064x" % job.share_target
        await self.send(miner, {"id": None, "method": "mining.set_target", "params": [target]})
        await self.send(miner, {"id": None, "method": "mining.notify",
                                "params": [job.id, job.header_hash, t.seed, target, clean, t.height, "%08x" % t.bits]})

    async def set_share_hashes(self, miner, share_hashes):
        """Vardiff step: new jobs with the new share target when it changes by more than 20%."""
        miner.window_start, miner.window_shares = time.time(), 0
        if abs(share_hashes - miner.share_hashes) <= 0.2 * miner.share_hashes:
            return
        miner.share_hashes = share_hashes
        log("vardiff: %s now one share per %.3g hashes" % (miner.name, share_hashes))
        await self.send_job(miner, False)

    async def handle_client(self, reader, writer):
        peer = writer.get_extra_info("peername") or ("?", 0)
        ip = peer[0]
        if self.banned.get(ip, 0) > time.time():
            writer.close()
            return
        if self.open_connections >= self.args.max_connections or self.conns_per_ip[ip] >= self.args.max_per_ip:
            log("refused connection from %s: connection limit" % ip)
            writer.close()
            return
        self.open_connections += 1
        self.conns_per_ip[ip] += 1
        keepalive(writer.get_extra_info("socket"))
        extranonce = struct.pack("<I", self.next_extranonce & 0xffffffff)
        self.next_extranonce += 1
        miner = Miner(writer, ip, extranonce, self.args.share_hashes)
        log("miner connected from %s:%s" % peer[:2])
        login_deadline = time.time() + self.args.auth_timeout
        try:
            while True:
                # Until it has logged in, a connection has auth_timeout seconds in total;
                # after that idle_timeout per line (vardiff keeps a working miner sending shares).
                timeout = self.args.idle_timeout if miner.script else max(0.0, login_deadline - time.time())
                try:
                    line = await asyncio.wait_for(reader.readline(), timeout)
                except asyncio.TimeoutError:
                    if miner.script:
                        log("closing %s: idle for %d s" % (ip, self.args.idle_timeout))
                    else:
                        log("closing %s: no login within %d s" % (ip, self.args.auth_timeout))
                    break
                except ValueError:      # line longer than the stream limit
                    log("closing %s: message too long" % ip)
                    break
                if not line:
                    break
                second = int(time.time())
                count = miner.msg_window[1] + 1 if miner.msg_window[0] == second else 1
                miner.msg_window = (second, count)
                if count > self.args.max_msgs_per_second:
                    log("closing %s: more than %d messages per second" % (ip, self.args.max_msgs_per_second))
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                await self.handle_message(miner, msg)
                if miner.failed_logins >= 5:
                    log("closing %s: %d failed logins" % (ip, miner.failed_logins))
                    break
                if miner.bad_shares >= self.args.ban_bad_shares and miner.bad_shares > miner.shares:
                    self.banned[ip] = time.time() + self.args.ban_seconds
                    log("banned %s for %d s: %d invalid shares" % (ip, self.args.ban_seconds, miner.bad_shares))
                    break
        except (ConnectionError, OSError):
            pass
        finally:
            self.miners.discard(miner)
            self.open_connections -= 1
            self.conns_per_ip[ip] -= 1
            if self.conns_per_ip[ip] <= 0:
                del self.conns_per_ip[ip]
            writer.close()
            log("miner disconnected%s" % (
                " (%s, %s: %d accepted, %d invalid, %d stale)"
                % (miner.name, miner.agent or "unknown miner", miner.shares, miner.bad_shares,
                   miner.stale_shares) if miner.address else ""))

    async def handle_message(self, miner, msg):
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or []
        if not isinstance(params, list):
            params = []
        reply = {"id": mid, "jsonrpc": "2.0", "result": None, "error": None}

        if method == "mining.subscribe":
            # kawpowminer tries the other stratum flavours first; refuse them so
            # it settles on plain stratum.
            if len(params) > 1 and str(params[1]).startswith("EthereumStratum"):
                reply["error"] = [20, "use stratum+tcp://", None]
            else:
                reply["result"] = [None, ""]
                if params:
                    miner.agent = "".join(c for c in str(params[0]) if c.isprintable())[:40]
        elif method in ("mining.hello", "eth_submitLogin"):
            reply["error"] = [20, "use stratum+tcp://", None]
        elif method == "mining.authorize":
            await self.authorize(miner, params, reply)
            return
        elif method == "mining.submit":
            reply["result"], reply["error"] = await self.submit(miner, params)
        else:
            reply["error"] = [20, "unknown method", None]
        await self.send(miner, reply)

    async def payout_script(self, address):
        """scriptPubKey hex for a valid address on this chain, None for an invalid one.
        Raises when the node cannot be asked. Answers are cached and at most two
        lookups run at a time, so logins cannot crowd out block templates and
        submitblock in the node's RPC queue."""
        if address in self.address_cache:
            self.address_cache.move_to_end(address)
            return self.address_cache[address]
        async with self.address_slots:
            info = await self.rpc.call("validateaddress", address)
        script = info.get("scriptPubKey") if info.get("isvalid") else None
        self.address_cache[address] = script or None
        while len(self.address_cache) > 4096:
            self.address_cache.popitem(last=False)
        return script or None

    async def authorize(self, miner, params, reply):
        user = str(params[0]) if params else ""
        address, _, worker = user.partition(".")
        worker = "".join(c for c in worker if c.isalnum() or c in "-_")[:32]
        if miner.script:
            # One login per connection: the same name again is fine, another one is not.
            if address == miner.address and worker == miner.worker:
                reply["result"] = True
            else:
                reply["result"] = False
                reply["error"] = [20, "already logged in; open a new connection for another address or worker",
                                  None]
            await self.send(miner, reply)
            return
        script = None
        if 0 < len(address) <= 100 and address.isalnum():
            try:
                script = await self.payout_script(address)
            except Exception as e:
                log("validateaddress failed: %s" % e)
        if not script:
            reply["result"] = False
            reply["error"] = [24, "user name must be your Nember address (ADDRESS or ADDRESS.worker)", None]
            await self.send(miner, reply)
            miner.bad_shares += 1
            miner.failed_logins += 1
            log("refused login %r: not a valid address on this chain" % user[:64])
            return
        miner.address = address
        miner.worker = worker
        miner.script = bytes.fromhex(script)
        reply["result"] = True
        await self.send(miner, reply)
        if miner.closed:
            return
        self.miners.add(miner)
        miner.window_start = time.time()
        log("miner authorized: %s (rewards go to %s)" % (miner.name, address))
        await self.send_job(miner, True)

    def log_reject(self, miner, error):
        # Once per connection, so a broken miner cannot flood the log.
        if not miner.logged_reject:
            miner.logged_reject = True
            log("share refused: %s (%s): %s" % (miner.name if miner.address else miner.ip,
                                                 miner.agent or "unknown miner", error[1]))

    def bad(self, miner, error):
        miner.bad_shares += 1
        if miner.address in self.stats:
            self.stats[miner.address].invalid_shares += 1
        else:
            miner.unflushed_invalid += 1
        self.log_reject(miner, error)
        return False, error

    def stale(self, miner, error):
        # Stale work is normal (a block was found meanwhile) and is not held against
        # the miner, but it is counted so a miner that only sends stale work shows up.
        miner.stale_shares += 1
        if miner.address in self.stats:
            self.stats[miner.address].stale_shares += 1
        else:
            miner.unflushed_stale += 1
        self.log_reject(miner, error)
        return False, error

    async def submit(self, miner, params):
        if not miner.script:
            return self.bad(miner, [24, "not authorized", None])
        try:
            _worker, job_id, nonce_hex, header, mix = [str(p) for p in params[:5]]
            nonce = int(nonce_hex, 16)
            header = header[2:] if header.lower().startswith("0x") else header
            mix = mix[2:] if mix.lower().startswith("0x") else mix
            if len(header) != 64 or len(mix) != 64 or not 0 <= nonce < 1 << 64:
                raise ValueError
            bytes.fromhex(header + mix)
        except (ValueError, TypeError):
            return self.bad(miner, [20, "bad submit", None])
        job = miner.jobs.get(job_id)
        if not job or job.header_hash != header.lower():
            return self.stale(miner, [21, "stale job", None])
        if self.template and job.template.height < self.template.height:
            return self.stale(miner, [21, "stale job (block %d already found)" % job.template.height, None])
        seen = miner.nonces[job.header_hash]
        if nonce in seen:
            # A miner that gets the same work again with a new share target (vardiff)
            # starts its search over and finds the same solutions. An accepted share
            # sent again is answered as accepted, so the miner shows no reject, but it
            # is not counted again. Anything else (another mix, a refused or unchecked
            # nonce) is a bad duplicate.
            if seen[nonce] and seen[nonce] == mix.lower():
                return True, None
            return self.bad(miner, [22, "duplicate share", None])
        seen[nonce] = ""

        r = None
        async with self.check_slots:
            for attempt in range(2):
                try:
                    r = await self.rpc.call("getkawpowhash", job.header_hash, mix, "%016x" % nonce,
                                            job.template.height, "%064x" % job.share_target)
                    break
                except Exception as e:
                    log("getkawpowhash failed: %s" % e)
                    await asyncio.sleep(0.5)
        if r is None:
            seen.pop(nonce, None)   # not checked: the miner may send it again
            return False, [20, "pool could not check the share", None]
        if r.get("result") != "true":
            return self.bad(miner, [23, "wrong mix hash", None])
        if r.get("meets_target") != "true":
            return self.bad(miner, [23, "low difficulty share", None])

        seen[nonce] = mix.lower()
        now = time.time()
        miner.shares += 1
        miner.window_shares += 1
        st = self.stats.get(miner.address)
        if st is None:
            st = self.stats[miner.address] = AddressStats()
            st.invalid_shares, st.stale_shares = miner.unflushed_invalid, miner.unflushed_stale
        miner.unflushed_invalid = miner.unflushed_stale = 0
        st.add_share(MAX_TARGET / job.share_target, now, miner.worker or "default")
        if int(r["digest"], 16) <= job.template.target:
            await self.submit_block(miner, job, nonce, mix, r["digest"])
        elapsed = now - miner.window_start
        if elapsed >= self.args.retarget_seconds or miner.window_shares >= 20:
            await self.set_share_hashes(miner, retarget(miner.share_hashes, miner.window_shares, elapsed,
                                                        self.args.share_interval, self.args.min_share_hashes))
        return True, None

    async def submit_block(self, miner, job, nonce, mix, digest):
        height = job.template.height
        block = job.block(nonce, mix).hex()
        # A busy node may refuse the call itself (RPC work queue full, timeout): try
        # again, a found block is worth it. A "duplicate" after a failed try may be
        # this block, accepted by the first try.
        for attempt in range(1, 4):
            try:
                result = await self.rpc.call("submitblock", block)
                break
            except Exception as e:
                result = str(e)
                log("submitblock try %d for height %d failed: %s" % (attempt, height, e))
                await asyncio.sleep(attempt)
        if result == "duplicate" and attempt > 1:
            try:
                # The merkle root holds this miner's coinbase, so it tells our block apart.
                best = await self.rpc.call("getblockhash", height)
                header = await self.rpc.call("getblockheader", best)
                if header.get("merkleroot") == uint256_to_hex(job.merkle):
                    result = None
            except Exception:
                pass
        if result is None:
            self.stats[miner.address].blocks += 1
            self.blocks.appendleft({"height": height, "hash": digest, "address": miner.address,
                                    "reward": job.template.value / 1e8, "time": iso(time.time())})
            log("BLOCK FOUND at height %d by %s, reward %.8f to %s"
                % (height, miner.name, job.template.value / 1e8, miner.address))
        elif result in ("inconclusive", "duplicate"):
            # Valid, but another block for this height reached the node first
            # (common at very low difficulty, when blocks come seconds apart).
            log("block at height %d by %s lost the race: another block for this height came first"
                % (height, miner.name))
        else:
            log("block at height %d by %s REJECTED by the node: %s" % (height, miner.name, result))
        self.refresh_now.set()


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def default_cookie(chain):
    if os.name == "nt":
        base = os.path.join(os.environ.get("APPDATA", ""), "Nember")
    else:
        base = os.path.expanduser("~/.nember")
    sub = {"main": "", "test": "testnet1", "regtest": "regtest"}[chain]
    return os.path.join(base, sub, ".cookie")


async def main_async(args):
    rpc = NodeRPC("http://%s:%d/" % (args.rpchost, args.rpcport), args.cookie, args.rpcuser, args.rpcpassword)
    info = await rpc.call("getblockchaininfo")
    log("node: chain %s, height %d" % (info["chain"], info["blocks"]))
    pool = Pool(rpc, args)
    pool.chain = info["chain"]
    # limit: longest stratum line accepted; anything longer closes the connection.
    server = await asyncio.start_server(pool.handle_client, args.host, args.port, limit=4096)
    log("solo pool listening on %s:%d; miners connect with -P stratum+tcp://<their address>.<worker>@<this host>:%d"
        % (args.host, args.port, args.port))
    async with server:
        await asyncio.gather(server.serve_forever(), pool.poll_node(), pool.housekeeping())


def main():
    global COINBASE_TAG
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    chain = p.add_mutually_exclusive_group()
    chain.add_argument("--mainnet", action="store_true", help="mainnet ports and cookie (default: testnet)")
    chain.add_argument("--regtest", action="store_true", help="regtest ports and cookie (for tests)")
    p.add_argument("--host", default="127.0.0.1",
                   help="stratum listen address (default 127.0.0.1; use a home-network address to let other computers in)")
    p.add_argument("--port", type=int, help="stratum listen port (default 16364, mainnet 6364, regtest 26364)")
    p.add_argument("--rpchost", default="127.0.0.1")
    p.add_argument("--rpcport", type=int, help="node RPC port (default 16361, mainnet 6361, regtest 26361)")
    p.add_argument("--cookie", help="path to the node's .cookie file")
    p.add_argument("--rpcuser", help="RPC user instead of the cookie")
    p.add_argument("--rpcpassword", default="")
    p.add_argument("--poll", type=float, default=2.0, help="seconds between template checks (default 2)")
    p.add_argument("--stats-file", help="write pool statistics as JSON to this file every few seconds")
    p.add_argument("--coinbase-tag", type=coinbase_tag, default=COINBASE_TAG,
                   help="tag written into every block so anyone can count this pool's blocks "
                        "(default %s)" % COINBASE_TAG.decode())
    g = p.add_argument_group("share difficulty (vardiff)")
    g.add_argument("--share-hashes", type=float, default=1e8,
                   help="starting average hashes per share for a new connection (default 1e8)")
    g.add_argument("--share-interval", type=float, default=10.0,
                   help="vardiff aims at one share per this many seconds per connection (default 10)")
    g.add_argument("--retarget-seconds", type=float, default=60.0,
                   help="vardiff looks at this many seconds of shares before adjusting (default 60)")
    g.add_argument("--min-share-hashes", type=float, default=1e5,
                   help="easiest share vardiff may set (default 1e5)")
    g = p.add_argument_group("limits")
    g.add_argument("--max-connections", type=int, default=1000, help="all miners together (default 1000)")
    g.add_argument("--max-per-ip", type=int, default=32, help="connections per IP address (default 32)")
    g.add_argument("--max-msgs-per-second", type=int, default=50, help="per connection (default 50)")
    g.add_argument("--auth-timeout", type=float, default=30.0,
                   help="seconds from connecting to logging in (default 30)")
    g.add_argument("--idle-timeout", type=float, default=300.0,
                   help="close a logged-in connection that sends nothing for this many seconds (default 300; "
                        "vardiff asks a working miner for a share every few seconds)")
    g.add_argument("--send-timeout", type=float, default=30.0,
                   help="close a connection that does not read what the pool sends within this many seconds "
                        "(default 30)")
    g.add_argument("--ban-bad-shares", type=int, default=50,
                   help="invalid shares (more than valid ones) before the IP is banned (default 50)")
    g.add_argument("--ban-seconds", type=float, default=600.0, help="ban length (default 600)")
    g.add_argument("--max-checks", type=int, default=4,
                   help="shares checked at the same time by the node (default 4)")
    args = p.parse_args()
    COINBASE_TAG = args.coinbase_tag
    name = "main" if args.mainnet else "regtest" if args.regtest else "test"
    ports = {"main": (6361, 6364), "test": (16361, 16364), "regtest": (26361, 26364)}[name]
    if args.rpcport is None:
        args.rpcport = ports[0]
    if args.port is None:
        args.port = ports[1]
    if args.cookie is None:
        args.cookie = default_cookie(name)
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        pass
    except Exception as e:
        log("error: %s" % e)
        sys.exit(1)


if __name__ == "__main__":
    main()
