#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.

"""Test contrib/solo-pool/nember-solo-pool.py against a regtest node.

Regtest still mines X16R (KAWPOW activates there only in 2083; testnet and
mainnet use EmberPow from block 1), so a regtest node cannot accept an
EmberPow block. This test therefore checks:

1. Stratum: invalid address refused; each miner and each connection gets its
   own work; shares are checked with getkawpowhash (EmberPow, works on any
   chain); wrong mix hash and stale job are refused; an accepted share sent
   again is answered as accepted but counted once, the same nonce with another
   mix hash is refused as duplicate.
2. Block contents: the pool's block for an address is checked by the node in
   getblocktemplate "proposal" mode (BIP23: everything except proof of work,
   so the header is given in regtest's X16R layout). The coinbase must pay
   the whole reward plus fees to that address, carry BIP34 height, the pool
   tag and a correct witness commitment, and the merkle root must match.
3. --coinbase-tag: valid tags are accepted, malformed ones refused; the pool
   run in this test uses its own tag and reports it in the stats file.

Mining real EmberPow blocks through the pool is tested on a testnet copy with
a GPU (see contrib/solo-pool/README.md).
"""

import asyncio
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
from urllib.parse import urlparse

from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal, find_free_port

POOL_TAG_HEX = b"/nember-solo/".hex()
TEST_TAG = "/regtest.pool/"


def pool_script(srcdir):
    return os.path.join(srcdir, "..", "contrib", "solo-pool", "nember-solo-pool.py")


def load_pool_module(srcdir):
    spec = importlib.util.spec_from_file_location("nember_solo_pool", pool_script(srcdir))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StratumClient:
    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=30)
        self.file = self.sock.makefile("rb")
        self.next_id = 1
        self.jobs = []      # mining.notify params, newest last

    def read(self):
        line = self.file.readline()
        assert line, "pool closed the connection"
        msg = json.loads(line)
        if msg.get("method") == "mining.notify":
            self.jobs.append(msg["params"])
        return msg

    def call(self, method, params):
        mid = self.next_id
        self.next_id += 1
        self.sock.sendall((json.dumps({"id": mid, "method": method, "params": params}) + "\n").encode())
        while True:
            msg = self.read()
            if msg.get("id") == mid:
                return msg

    def wait_height(self, height, timeout=30):
        """Newest job for a block at this height."""
        deadline = time.time() + timeout
        while not self.jobs or self.jobs[-1][5] != height:
            assert time.time() < deadline, "no job for height %d from the pool" % height
            self.read()
        return self.jobs[-1]

    def login(self, user):
        self.call("mining.subscribe", ["test-miner", None])
        return self.call("mining.authorize", [user, "x"])

    def submit(self, job, nonce, mix):
        return self.call("mining.submit", ["w", job[0], "0x%016x" % nonce, "0x" + job[1], "0x" + mix])

    def close(self):
        self.sock.close()


def share(node, job, start):
    """A nonce whose EmberPow digest is above the (regtest) block target: a share, not a block."""
    header, height, bits = job[1], job[5], int(job[6], 16)
    target = (bits & 0x007FFFFF) << (8 * ((bits >> 24) - 3))
    for nonce in range(start, start + 200):
        r = node.getkawpowhash(header, "00" * 32, "%016x" % nonce, height)
        if int(r["digest"], 16) > target:
            return nonce, r["mix_hash"]
    raise AssertionError("no suitable nonce found")


class SoloPoolTest(RavenTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 1
        # No peers in this test: let getblocktemplate work anyway.
        self.extra_args = [["-bypassdownload=1"]]

    def start_pool(self):
        url = urlparse(self.nodes[0].url)
        self.stratum_port = find_free_port()[0]
        self.stats_file = os.path.join(self.options.tmpdir, "pool-stats.json")
        self.pool_log = open(os.path.join(self.options.tmpdir, "pool.log"), "w")
        self.pool = subprocess.Popen(
            [sys.executable, pool_script(self.options.srcdir), "--regtest", "--rpcport", str(url.port),
             "--rpcuser", url.username, "--rpcpassword", url.password, "--port", str(self.stratum_port),
             "--poll", "0.5",
             # every hash is a share, so shares are found on the first nonces;
             # vardiff cannot go below this in the test
             "--share-hashes", "1", "--min-share-hashes", "1",
             "--stats-file", self.stats_file, "--coinbase-tag", TEST_TAG,
             # small limits so the test can reach them
             "--max-per-ip", "4", "--auth-timeout", "2", "--ban-bad-shares", "5", "--ban-seconds", "60"],
            stdout=self.pool_log, stderr=subprocess.STDOUT)
        deadline = time.time() + 30
        while True:
            try:
                socket.create_connection(("127.0.0.1", self.stratum_port), timeout=1).close()
                return
            except OSError:
                assert self.pool.poll() is None, "pool exited"
                assert time.time() < deadline, "pool did not start"
                time.sleep(0.2)

    def run_test(self):
        node = self.nodes[0]
        node.generate(101)
        self.addr_a, self.addr_b = node.getnewaddress(), node.getnewaddress()
        self.pool_mod = load_pool_module(self.options.srcdir)

        self.test_vardiff_rule()
        self.test_merkle_branch()
        self.test_submitblock_retry()
        self.test_coinbase_tag_rule()
        self.test_block_contents(node)

        self.start_pool()
        try:
            self.test_stratum(node)
            self.test_stats()
            self.test_limits(node)
        finally:
            self.pool.terminate()
            self.pool.wait(10)
            self.pool_log.close()
            with open(os.path.join(self.options.tmpdir, "pool.log")) as f:
                for line in f:
                    self.log.debug("pool: " + line.rstrip())

    # ------------------------------------------------------------------

    def propose(self, node, tpl_json, address, value_delta=0):
        """Build the pool's block for `address` and let the node check it (no proof of work)."""
        pm = self.pool_mod
        tpl = pm.Template(tpl_json)
        tpl.value += value_delta
        script = bytes.fromhex(node.validateaddress(address)["scriptPubKey"])
        job = pm.Job("1", tpl, script, b"\x01\x02\x03\x04")
        block = job.block(0, "00" * 32)
        # Regtest blocks are X16R: header = version..bits (76 bytes) + 32-bit nonce.
        # The pool's KAWPOW header adds height, 64-bit nonce and mix hash (120 bytes).
        x16r_block = block[:76] + b"\x00" * 4 + block[120:]
        return job, node.getblocktemplate({"mode": "proposal", "data": x16r_block.hex()})

    def test_coinbase_tag_rule(self):
        self.log.info("--coinbase-tag: 1-40 printable ASCII characters between two slashes")
        pm = self.pool_mod
        for good in ["/pool.nember.org/", "/a/", "/" + "x" * 40 + "/", "/with space-and_dash!/"]:
            assert_equal(pm.coinbase_tag(good), good.encode())
        for bad in ["", "//", "pool", "/pool", "pool/", "/a/b/", "/" + "x" * 41 + "/", "/p\u00f6\u00f6l/",
                    "/tab\there/", "/new\nline/"]:
            try:
                pm.coinbase_tag(bad)
            except Exception as e:
                assert "between two slashes" in str(e), e
            else:
                raise AssertionError("tag %r was accepted" % bad)

    def test_block_contents(self, node):
        self.log.info("Block for miner A: node accepts the contents")
        tpl = node.getblocktemplate({"rules": ["segwit"]})
        job, result = self.propose(node, tpl, self.addr_a)
        assert_equal(result, None)
        self.log.info("Witness commitment in template: %s" % ("default_witness_commitment" in tpl))

        self.log.info("Coinbase pays the whole reward to A, has BIP34 height and the pool tag")
        cb = node.decoderawtransaction(job.coinbase.hex())
        assert_equal(cb["vout"][0]["scriptPubKey"]["addresses"], [self.addr_a])
        assert_equal(int(round(cb["vout"][0]["value"] * 100000000)), tpl["coinbasevalue"])
        assert POOL_TAG_HEX in cb["vin"][0]["coinbase"]
        assert_equal(len(cb["vout"]), 2 if "default_witness_commitment" in tpl else 1)

        self.log.info("One favil more than allowed is refused (bad-cb-amount)")
        _, result = self.propose(node, tpl, self.addr_a, value_delta=1)
        assert_equal(result, "bad-cb-amount")

        self.log.info("With a fee-paying transaction: block for miner B, fee goes to B")
        txid = node.sendtoaddress(self.addr_a, 1)
        deadline = time.time() + 30
        while True:
            tpl = node.getblocktemplate({"rules": ["segwit"]})
            if txid in [t["txid"] for t in tpl["transactions"]]:
                break
            assert time.time() < deadline, "transaction not in the template"
            time.sleep(0.5)
        fee = int(round(-node.gettransaction(txid)["fee"] * 100000000))
        assert fee > 0
        job, result = self.propose(node, tpl, self.addr_b)
        assert_equal(result, None)
        cb = node.decoderawtransaction(job.coinbase.hex())
        assert_equal(cb["vout"][0]["scriptPubKey"]["addresses"], [self.addr_b])
        assert_equal(int(round(cb["vout"][0]["value"] * 100000000)), tpl["coinbasevalue"])
        node.generate(1)    # clear the mempool for the stratum part

    def test_stratum(self, node):
        self.log.info("Invalid address is refused")
        bad = StratumClient(self.stratum_port)
        reply = bad.login("notanaddress.rig")
        assert_equal(reply["result"], False)
        assert reply["error"] is not None
        bad.close()

        height = node.getblockcount() + 1
        a = StratumClient(self.stratum_port)
        assert_equal(a.login(self.addr_a + ".rig1")["result"], True)
        job_a = a.wait_height(height)
        b = StratumClient(self.stratum_port)
        assert_equal(b.login(self.addr_b)["result"], True)
        job_b = b.wait_height(height)
        a2 = StratumClient(self.stratum_port)
        assert_equal(a2.login(self.addr_a + ".rig2")["result"], True)
        job_a2 = a2.wait_height(height)

        self.log.info("Each miner and each connection gets different work")
        assert len({job_a[1], job_b[1], job_a2[1]}) == 3

        self.log.info("One login per connection: the same name again is fine, another one is refused")
        assert_equal(a.call("mining.authorize", [self.addr_a + ".rig1", "x"])["result"], True)
        reply = a.call("mining.authorize", [self.addr_b + ".rig1", "x"])
        assert_equal(reply["result"], False)
        assert_equal(reply["error"][0], 20)
        assert_equal(a.jobs[-1][1], job_a[1])      # still mining for the first address

        self.log.info("Stats list an address only once it has an accepted share")
        time.sleep(6)       # the stats file is written every 5 s
        with open(self.stats_file) as f:
            assert_equal(json.load(f)["miners"], [])

        self.log.info("A valid share sent again is answered as accepted, another mix hash is a duplicate")
        nonce, mix = share(node, job_a, 0)
        assert_equal(a.submit(job_a, nonce, mix)["result"], True)
        assert_equal(a.submit(job_a, nonce, mix)["result"], True)     # not counted again (test_stats)
        assert_equal(a.submit(job_a, nonce, mix.upper())["result"], True)
        assert_equal(a.submit(job_a, nonce, "22" * 32)["error"][0], 22)

        self.log.info("Wrong mix hash is refused")
        nonce, mix = share(node, job_b, 1000)
        assert_equal(b.submit(job_b, nonce, "11" * 32)["error"][0], 23)
        nonce2, mix2 = share(node, job_b, 1500)
        assert_equal(b.submit(job_b, nonce2, mix2)["result"], True)
        nonce2, mix2 = share(node, job_a2, 1700)
        assert_equal(a2.submit(job_a2, nonce2, mix2)["result"], True)
        self.log.info("Another miner's job id with this miner's header is refused as stale")
        assert_equal(b.submit(job_a, nonce, mix)["error"][0], 21)

        self.log.info("After a new block, old work is stale and new work arrives")
        node.generate(1)
        new_a = a.wait_height(height + 1)
        nonce, mix = share(node, job_a, 2000)
        assert_equal(a.submit(job_a, nonce, mix)["error"][0], 21)
        nonce, mix = share(node, new_a, 3000)
        assert_equal(a.submit(new_a, nonce, mix)["result"], True)
        for c in (a, b, a2):
            c.close()

    def test_merkle_branch(self):
        self.log.info("Merkle branch computed once per template gives the same root")
        m = self.pool_mod
        for n in range(12):
            txids = [m.sha256d(bytes([i, n])) for i in range(n)]
            cb = m.sha256d(b"coinbase%d" % n)
            assert_equal(m.merkle_root_from_branch(cb, m.merkle_branch(txids)), m.merkle_root([cb] + txids))

    def test_submitblock_retry(self):
        self.log.info("submitblock is tried again when the node cannot take the call")
        m = self.pool_mod

        class FakeRPC:
            def __init__(self, answers):
                self.answers, self.calls = list(answers), []

            async def call(self, method, *params):
                self.calls.append(method)
                if method == "submitblock":
                    a = self.answers.pop(0)
                    if isinstance(a, Exception):
                        raise a
                    return a
                if method == "getblockhash":
                    return "00" * 32
                if method == "getblockheader":
                    return {"merkleroot": m.uint256_to_hex(self.job.merkle)}

        class Args:
            max_checks = 1

        tpl = m.Template({"height": 5, "version": 0x30000000, "previousblockhash": "11" * 32, "curtime": 1,
                          "bits": "207fffff", "coinbasevalue": 0, "transactions": []})
        miner = m.Miner(None, "ip", b"\0" * 4, 1)
        miner.address = "addr"
        for answers, found, tries in (([RuntimeError("Work queue depth exceeded"), None], 1, 2),
                                      ([RuntimeError("timed out"), "duplicate"], 1, 2),
                                      (["high-hash"], 0, 1)):
            async def run():
                rpc = FakeRPC(answers)
                pool = m.Pool(rpc, Args())
                pool.stats["addr"] = m.AddressStats()
                job = rpc.job = m.Job("1", tpl, b"\x51", b"\0" * 4)
                await pool.submit_block(miner, job, 1, "22" * 32, "33" * 32)
                return pool.stats["addr"].blocks, rpc.calls.count("submitblock")
            assert_equal(asyncio.run(run()), (found, tries))

    def test_vardiff_rule(self):
        self.log.info("Vardiff rule: aims at the share interval, at most 4x per step, never below the minimum")
        r = self.pool_mod.retarget
        # 60 shares in 60 s at 1e6 hashes/share = 1 MH/s; for one share per 10 s -> 1e7
        assert_equal(round(r(1e6, 60, 60, 10, 1)), 4000000)            # capped at 4x
        assert_equal(round(r(1e6, 12, 60, 10, 1)), 2000000)            # 2x
        assert_equal(round(r(1e6, 6, 60, 10, 1)), 1000000)             # on target
        assert_equal(round(r(1e6, 0, 60, 10, 1)), 250000)              # no shares: 4x easier
        assert_equal(round(r(1e6, 0, 60, 10, 5e5)), 500000)            # but not below the minimum

    def test_stats(self):
        self.log.info("Stats file lists each payout address with its shares")
        deadline = time.time() + 15
        while True:
            try:
                with open(self.stats_file) as f:
                    stats = json.load(f)
                by_addr = {m["address"]: m for m in stats["miners"]}
                if by_addr.get(self.addr_a, {}).get("shares", 0) >= 3:
                    break
            except (OSError, ValueError):
                pass
            assert time.time() < deadline, "stats file not written"
            time.sleep(0.5)
        assert_equal(stats["chain"], "regtest")
        assert_equal(stats["fee_percent"], 0)
        assert_equal(stats["coinbase_tag"], TEST_TAG)
        assert stats["started"] <= stats["updated"]
        assert_equal(sorted(by_addr[self.addr_a]["workers"]), ["rig1", "rig2"])
        assert_equal(by_addr[self.addr_a]["shares"], 3)          # a share sent again is counted once
        assert by_addr[self.addr_a]["invalid_shares"] >= 1      # the duplicate with another mix hash
        assert by_addr[self.addr_b]["invalid_shares"] >= 1      # the wrong mix hash
        assert by_addr[self.addr_a]["stale_shares"] >= 1        # work from before the new block
        assert by_addr[self.addr_b]["stale_shares"] >= 1        # another miner's job id
        assert "127.0.0.1" not in json.dumps(stats)               # no IP addresses

    def closed(self, sock, timeout=10):
        """True if the pool closes this connection within `timeout` seconds."""
        sock.settimeout(timeout)
        try:
            while True:
                data = sock.recv(4096)
                if not data:
                    return True
        except socket.timeout:
            return False
        except OSError:
            return True

    def raw(self):
        return socket.create_connection(("127.0.0.1", self.stratum_port), timeout=10)

    def test_limits(self, node):
        self.log.info("No login within the time limit: connection closed")
        s = self.raw()
        assert self.closed(s, 6)
        s.close()

        self.log.info("Login time counts from connecting: messages do not extend it")
        s = self.raw()
        start = time.time()
        for _ in range(4):
            try:
                s.sendall(b"{}\n")
            except OSError:
                break
            time.sleep(1)
        assert self.closed(s, 3)
        assert time.time() - start < 5.5
        s.close()

        self.log.info("Over-long message: connection closed")
        s = self.raw()
        s.sendall(b"x" * 5000 + b"\n")
        assert self.closed(s)
        s.close()

        self.log.info("Message flood: connection closed")
        s = self.raw()
        s.sendall(b"{}\n" * 80)
        assert self.closed(s)
        s.close()

        self.log.info("Connections per IP are limited")
        socks = [self.raw() for _ in range(4)]
        time.sleep(0.5)
        extra = self.raw()
        # within 1 s, so it is the limit and not the 2 s login timeout
        assert self.closed(extra, 1)
        for s in socks + [extra]:
            s.close()
        time.sleep(0.5)

        self.log.info("Many invalid shares: IP banned for a while")
        c = StratumClient(self.stratum_port)
        assert_equal(c.login(self.addr_a + ".bad")["result"], True)
        job = c.wait_height(node.getblockcount() + 1)
        for nonce in range(5):
            c.sock.sendall((json.dumps({"id": 100 + nonce, "method": "mining.submit",
                                        "params": ["w", job[0], "0x%016x" % nonce, "0x" + job[1], "0x" + "22" * 32]})
                            + "\n").encode())
        assert self.closed(c.sock)
        c.close()
        s = self.raw()
        assert self.closed(s, 1)        # refused at once while banned
        s.close()


if __name__ == '__main__':
    SoloPoolTest().main()
