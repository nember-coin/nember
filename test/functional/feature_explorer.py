#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test the block explorer in contrib/explorer.

- The reward schedule in the explorer matches the node: scheduled_supply()
  equals gettxoutsetinfo total_amount at several heights (regtest, across a
  halving), and the testnet schedule gives the value seen on the real testnet.
- Pages and JSON: front page (block finders by payout address), supply,
  status, recent blocks, block,
  transaction, address (with -addressindex), search redirects, 404 for
  unknown input (JSON errors on /api/).
- Network page (/network, /api/network): blocks per coinbase tag and payout
  address, the "more than half" warning (not for the shared default pool
  tag), blocks per day, peer versions as counts with no IP addresses.
- Pool view (--pool-stats): the address page and /api/pool show what the
  pool's statistics file says about an address, worker names escaped, a
  warning for old statistics, "not seen" for other addresses, nothing when
  the file is missing or broken.
- Transaction JSON (/api/tx): inputs with the address and value they spend,
  outputs, fee; the coinbase has no fee; bad or unknown txids are 404.
- Rich list (/richlist, /api/richlist): balances equal the node's address
  index, the explorer's total equals gettxoutsetinfo (also with outputs
  spent in the block that made them), and an index filled later from the
  block table (backfill) gives the same list.
- Under load, address lookups over the limit get a 503 with Retry-After while
  the front page and transactions still answer; /robots.txt.
- A 7-block reorganisation is recorded, shown as a warning, and the index
  follows the new chain; the rich list's totals still match after it.
"""

import concurrent.futures
import http.client
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from decimal import Decimal
from urllib.parse import urlparse

from test_framework.test_framework import RavenTestFramework
from test_framework.util import (assert_equal, connect_nodes_bi, disconnect_nodes, find_free_port,
                                 sync_blocks, wait_until)


def explorer_script(srcdir):
    return os.path.join(srcdir, "..", "contrib", "explorer", "nember-explorer.py")


class ExplorerTest(RavenTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 2
        self.extra_args = [["-txindex", "-addressindex", "-spentindex", "-timestampindex"], []]

    def get(self, path):
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d%s" % (self.web_port, path), timeout=30) as r:
                return r.status, r.geturl(), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, path, e.read().decode()
        except urllib.error.URLError:
            return 0, path, ""  # not listening yet

    def api(self, path):
        status, _, body = self.get("/api/" + path)
        assert_equal(status, 200)
        return json.loads(body)

    def wait_indexed(self, node):
        wait_until(lambda: self.api("block/%d" % node.getblockcount())["hash"] == node.getbestblockhash()
                   and self.api("finders")["blocks"] == node.getblockcount(),
                   err_msg="explorer index", timeout=60)

    def run_test(self):
        spec = importlib.util.spec_from_file_location("nember_explorer", explorer_script(self.options.srcdir))
        ex = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ex)
        self.ex = ex
        node = self.nodes[0]

        self.log.info("Reward schedule matches the node")
        # Real testnet, block 762 (gettxoutsetinfo on the private testnet, 28.11.2026).
        assert_equal(ex.scheduled_supply(762, "test"), 36049478790)
        assert_equal(ex.block_subsidy(20160, "test"), 25 * ex.COIN)
        assert_equal(ex.block_subsidy(2102400 * 3, "main"), 3.125 * ex.COIN)
        assert_equal(ex.block_subsidy(2102400 * 10, "main"), ex.COIN)
        for target in (1, 101, 149, 150, 151, 230):
            node.generate(target - node.getblockcount())
            total = int(node.gettxoutsetinfo()["total_amount"] * ex.COIN)
            assert_equal(total, ex.scheduled_supply(target, "regtest"))
        sync_blocks(self.nodes)

        self.check_concentration(ex)
        self.check_limits(ex)
        self.check_load(ex)

        self.log.info("Start the explorer")
        url = urlparse(node.url)
        self.web_port = find_free_port()[0]
        db = os.path.join(self.options.tmpdir, "explorer.sqlite")
        self.pool_file = os.path.join(self.options.tmpdir, "pool-stats.json")
        self.explorer = subprocess.Popen(
            [sys.executable, explorer_script(self.options.srcdir), "--regtest", "--rpcport", str(url.port),
             "--rpcuser", url.username, "--rpcpassword", url.password, "--port", str(self.web_port),
             "--db", db, "--poll", "0.5", "--pool-stats", self.pool_file, "--pool-name", "pool.example.org"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            self.check_pages(node)
            self.check_pool(node)
            self.check_reorg(node)
        finally:
            self.explorer.terminate()
            self.explorer.wait(10)

    def check_pages(self, node):
        wait_until(lambda: self.get("/")[0] == 200, err_msg="explorer up", timeout=30)
        self.wait_indexed(node)

        s = self.api("supply")
        assert_equal(s["ok"], True)
        assert_equal(s["difference"], "0.00000000")
        assert_equal(Decimal(s["utxo_total"]), node.gettxoutsetinfo()["total_amount"])
        for kind in ("circulating", "total"):
            with urllib.request.urlopen("http://127.0.0.1:%d/api/supply/%s" % (self.web_port, kind),
                                        timeout=30) as r:
                assert_equal(r.status, 200)
                assert r.headers["Content-Type"].startswith("text/plain"), r.headers["Content-Type"]
                assert_equal(r.read().decode(), s["utxo_total"])
        assert_equal(self.get("/api/supply/other")[0], 200)  # unknown suffix: the JSON as before
        status, _, home = self.get("/")
        assert "Supply check passed" in home
        assert "Deep chain reorganisation" not in home
        assert_equal(self.get("/supply")[0], 200)

        blk = self.api("block/5")
        assert_equal(blk["hash"], node.getblockhash(5))
        payee = blk["payee"]
        assert_equal(self.get("/block/%s" % blk["hash"])[0], 200)

        self.log.info("Status and recent blocks")
        st = self.api("status")
        assert_equal(st["chain"], "regtest")
        assert_equal(st["height"], node.getblockcount())
        assert_equal(st["bestblock"], node.getbestblockhash())
        assert_equal(st["time"], node.getblockheader(node.getbestblockhash())["time"])
        assert_equal(st["connections"], node.getconnectioncount())
        assert_equal(st["supply_ok"], True)
        assert_equal(st["next_block_reward"], s["next_block_reward"])
        recent = self.api("recent/3")
        assert_equal([b["height"] for b in recent], [st["height"] - i for i in range(3)])
        assert_equal(recent[0]["hash"], node.getbestblockhash())
        assert_equal(recent[0]["payee"], self.api("block/%d" % st["height"])["payee"])
        assert_equal(len(self.api("recent/999")), 50)

        self.log.info("Blocks mined by an address")
        heights = [h for h in range(1, st["height"] + 1) if self.api("block/%d" % h)["payee"] == payee]
        m = self.api("mined/" + payee)
        assert_equal((m["address"], m["blocks"], m["first_height"], m["last_height"]),
                     (payee, len(heights), heights[0], heights[-1]))
        nobody = node.getnewaddress()
        assert_equal(self.api("mined/" + nobody), {"address": nobody, "blocks": 0, "first_height": None, "last_height": None})
        status, _, body = self.get("/api/mined/not-an-address")
        assert_equal(status, 404)
        assert_equal(len(self.api("recent")), 10)
        status, _, body = self.get("/api/nothing")
        assert_equal((status, json.loads(body)), (404, {"error": "not found"}))
        status, _, body = self.get("/api/block/" + "ab" * 32)
        assert_equal(status, 404)
        assert "error" in json.loads(body)

        self.log.info("Block finders are counted by payout address")
        fixed = node.getnewaddress()
        node.generatetoaddress(3, fixed)
        sync_blocks(self.nodes)
        self.wait_indexed(node)
        height = node.getblockcount()
        payees = set(self.api("block/%d" % h)["payee"] for h in range(1, height + 1))
        home = self.get("/")[2]
        assert "<span class=k>Block finders</span><span class=v>%d</span>" % len(payees) in home
        assert "different payout addresses in the last %d blocks" % height in home
        assert_equal(self.api("mined/" + fixed)["blocks"], 3)
        assert "/address/" + fixed in home

        self.log.info("Network page: tags, payout addresses, days and peer versions")
        n = self.api("network")
        w = n["windows"][0]
        assert_equal((w["window"], w["blocks"]), (1440, height))
        assert_equal(sum(b["blocks"] for b in w["builders"]), height)
        assert_equal(w["addresses"]["count"], len(payees))
        assert_equal(sum(d["blocks"] for d in n["days"]), height)
        peers = node.getpeerinfo()
        assert_equal(n["peers"]["total"], len(peers))
        assert_equal(n["peers"]["inbound"], sum(1 for p in peers if p["inbound"]))
        assert_equal(sorted((v["version"], v["connections"]) for v in n["peers"]["versions"]),
                     sorted((p["subver"], sum(1 for q in peers if q["subver"] == p["subver"]))
                            for p in {q["subver"]: q for q in peers}.values()))
        assert "127.0.0.1" not in json.dumps(n)                   # no peer addresses
        status, _, body = self.get("/network")
        assert_equal(status, 200)
        assert "Who makes the blocks" in body and "127.0.0.1" not in body
        assert "href=/network" in self.get("/")[2]

        self.log.info("Transaction and address pages")
        dest = node.getnewaddress()
        txid = node.sendtoaddress(dest, 3)
        node.generate(1)
        sync_blocks(self.nodes)
        self.wait_indexed(node)
        status, _, body = self.get("/tx/" + txid)
        assert_equal(status, 200)
        assert dest in body
        status, _, body = self.get("/address/" + dest)
        assert_equal(status, 200)
        assert "3.00000000" in body
        assert_equal(self.api("address/" + payee)["balance"],
                     "%.8f" % (Decimal(node.getaddressbalance({"addresses": [payee]})["balance"]) / 100000000))

        self.log.info("Address page reads transactions in block ranges, newest first")
        busy = node.getnewaddress()
        old_txid = node.sendtoaddress(busy, 1)
        node.generate(1)
        node.generate(250)                      # more than one ADDRESS_WINDOW back
        sync_blocks(self.nodes)
        self.wait_indexed(node)
        body = self.get("/address/" + busy)[2]
        assert old_txid in body                 # found in an older block range
        assert "The latest 50 transactions are shown" not in body
        new_txids = [node.sendtoaddress(busy, 0.01) for _ in range(55)]
        node.generate(1)
        sync_blocks(self.nodes)
        self.wait_indexed(node)
        body = self.get("/address/" + busy)[2]
        assert "The latest 50 transactions are shown" in body
        assert_equal(body.count("/tx/"), 50)
        assert old_txid not in body             # only the newest 50
        # the balance from unspent outputs equals the node's full-history balance
        assert_equal(self.api("address/" + busy)["balance"],
                     "%.8f" % (Decimal(node.getaddressbalance({"addresses": [busy]})["balance"]) / 100000000))

        self.check_tx_api(node, txid, dest)
        self.check_richlist(node)

        self.log.info("Search")
        assert self.get("/search?q=7")[1].endswith("/block/7")
        assert self.get("/search?q=" + node.getblockhash(9))[1].endswith("/block/" + node.getblockhash(9))
        assert self.get("/search?q=" + txid)[1].endswith("/tx/" + txid)
        assert self.get("/search?q=" + dest)[1].endswith("/address/" + dest)
        assert_equal(self.get("/search?q=nonsense")[0], 404)
        assert_equal(self.get("/tx/" + "00" * 32)[0], 404)
        assert_equal(self.get("/address/notanaddress")[0], 404)
        assert_equal(self.get("/block/<script>")[0], 404)
        assert_equal(self.get("/search?q=%D9%A3")[0], 404)        # an Arabic-Indic digit is no block number
        status, _, body = self.get("/block/" + str(node.getblockcount() - 1))
        assert_equal(status, 200)
        assert "Next" in body and "Confirmations" in body

    def check_tx_api(self, node, txid, dest):
        self.log.info("Transaction JSON: inputs, outputs, fee")
        raw = node.getrawtransaction(txid, 1)
        t = self.api("tx/" + txid)
        assert_equal(t["txid"], txid)
        assert_equal(t["blockhash"], raw["blockhash"])
        assert_equal(t["height"], node.getblockheader(raw["blockhash"])["height"])
        assert_equal(t["confirmations"], raw["confirmations"])
        assert_equal(t["coinbase"], False)
        assert_equal(len(t["vin"]), len(raw["vin"]))
        for mine, theirs in zip(t["vin"], raw["vin"]):
            assert_equal((mine["txid"], mine["vout"], mine["address"]), (theirs["txid"], theirs["vout"], theirs["address"]))
            assert_equal(mine["value"], "%.8f" % (Decimal(theirs["valueSat"]) / 100000000))
        assert [o for o in t["vout"] if o["addresses"] == [dest] and o["value"] == "3.00000000"]
        fee = sum(i["valueSat"] for i in raw["vin"]) - sum(int(o["value"] * 100000000) for o in raw["vout"])
        assert fee > 0
        assert_equal(t["fee"], "%.8f" % (Decimal(fee) / 100000000))
        assert_equal(self.api("tx/" + txid.upper())["txid"], txid)
        assert "Fee" in self.get("/tx/" + txid)[2]
        cb = self.api("tx/" + node.getblock(node.getblockhash(5))["tx"][0])
        assert_equal((cb["coinbase"], cb["fee"]), (True, None))
        assert "coinbase" in cb["vin"][0]
        for bad in ("00" * 32, "zz" * 32, "abc", "<script>"):
            status, _, body = self.get("/api/tx/" + bad)
            assert_equal(status, 404)
            assert "error" in json.loads(body)

    def richlist_ready(self, node):
        r = self.api("richlist")
        return r["status"] == "ready" and r["height"] == node.getblockcount() and r["check"] is not None

    def check_richlist(self, node):
        self.log.info("Rich list: balances and the total match the node")
        wait_until(lambda: self.richlist_ready(node), err_msg="rich list", timeout=60)
        r = self.api("richlist")
        assert_equal(r["check"]["match"], True)
        assert_equal(r["total"], "%.8f" % node.gettxoutsetinfo()["total_amount"])
        balances = [Decimal(t["balance"]) for t in r["top"]]
        assert_equal(balances, sorted(balances, reverse=True))
        assert sum(balances) <= Decimal(r["total"])
        for t in r["top"]:
            node_balance = node.getaddressbalance({"addresses": [t["address"]]})["balance"]
            assert_equal(t["balance"], "%.8f" % (Decimal(node_balance) / 100000000))
            assert_equal(t["blocks_found"], self.api("mined/" + t["address"])["blocks"])
        # A wallet spends its own unconfirmed change: outputs spent in the block that made them.
        a, b = node.getnewaddress(), node.getnewaddress()
        node.sendtoaddress(a, 2)
        node.sendtoaddress(b, 1.5)
        node.generate(1)
        sync_blocks(self.nodes)
        wait_until(lambda: self.richlist_ready(node), err_msg="rich list", timeout=60)
        r = self.api("richlist")
        assert_equal(r["check"]["match"], True)
        body = self.get("/richlist")[2]
        assert "Totals match" in body and "href=/richlist" in body
        assert r["top"][0]["address"] in body

        self.log.info("Rich list: an index filled later from the block table gives the same list")
        db = os.path.join(self.options.tmpdir, "explorer.sqlite")
        copy = os.path.join(self.options.tmpdir, "backfill.sqlite")
        src, dst = sqlite3.connect(db), sqlite3.connect(copy)
        src.backup(dst)
        src.close()
        dst.execute("DELETE FROM outputs")
        dst.execute("DELETE FROM meta")
        dst.commit()
        dst.close()

        def rpc(method, *params):
            return getattr(node, method)(*params)
        index = self.ex.Index(copy, rpc, "regtest", 6)
        assert_equal(index.richlist()["status"], "building")
        while index.utxo_backfill(budget=0.2):
            pass
        assert_equal(index.utxo_height, node.getblockcount())
        mine = index.richlist()
        assert_equal(mine["check"]["match"], True)
        assert_equal((mine["top"], mine["total"]), (r["top"], r["total"]))
        index.db.close()

    def write_pool(self, data):
        tmp = self.pool_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self.pool_file)
        os.utime(self.pool_file, ns=(time.time_ns(), time.time_ns()))

    def check_pool(self, node):
        self.log.info("Pool view: what the pool's statistics file says about an address")
        miner, other = node.getnewaddress(), node.getnewaddress()

        def iso(t):
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

        def stats(updated):
            return {"updated": iso(updated), "started": iso(updated - 3600), "chain": "regtest", "height": 300,
                    "connections": 2, "pool_hashrate": 10500000, "fee_percent": 0, "coinbase_tag": "/pool.example.org/",
                    "miners": [{"address": miner, "workers": ["<b>x", "rig1"], "hashrate": 10500000, "shares": 42,
                                "invalid_shares": 1, "blocks": 2, "last_share": iso(updated - 30)}],
                    "blocks": [{"height": 299, "hash": "ab" * 32, "address": miner, "reward": 25.0,
                                "time": iso(updated - 100)}]}

        # No file yet: no pool section, and /api/pool is "not found".
        status, _, body = self.get("/address/" + miner)
        assert_equal(status, 200)
        assert "On pool.example.org" not in body
        assert_equal(self.get("/api/pool")[0], 404)

        now = time.time()
        self.write_pool(stats(now))
        status, _, body = self.get("/address/" + miner)
        assert_equal(status, 200)
        assert "On pool.example.org" in body
        assert "10.50 MH/s" in body
        assert "&lt;b&gt;x, rig1" in body and "<b>x" not in body       # worker names are escaped
        assert "42 accepted, 1 rejected" in body
        assert "statistics are" not in body
        p = self.api("pool")
        assert_equal((p["name"], p["active_addresses"], p["pool_hashrate"], p["stale"]),
                     ("pool.example.org", 1, 10500000, False))
        assert_equal(p["blocks"][0]["height"], 299)
        m = self.api("pool/" + miner)
        assert_equal((m["active"], m["workers"], m["shares"], m["invalid_shares"], m["blocks"]),
                     (True, ["<b>x", "rig1"], 42, 1, 2))
        assert_equal(self.api("pool/" + other), {"address": other, "updated": p["updated"],
                                                 "started": p["started"], "stale": False, "active": False})
        assert_equal(self.get("/api/pool/not-an-address")[0], 404)
        body = self.get("/address/" + other)[2]
        assert "No shares from this address since the pool last started" in body
        assert other + ".rig1" in body
        assert "127.0.0.1" not in body and "127.0.0.1" not in json.dumps(p)

        # Statistics 10 minutes old: shown with a warning.
        self.write_pool(stats(now - 600))
        body = self.get("/address/" + miner)[2]
        assert "statistics are 10 min old" in body
        assert_equal(self.api("pool")["stale"], True)
        assert_equal(self.api("pool/" + miner)["active"], False)

        # A broken file and a deleted file: the section is simply left out.
        with open(self.pool_file, "w", encoding="utf-8") as f:
            f.write("{not json")
        assert "On pool.example.org" not in self.get("/address/" + miner)[2]
        assert_equal(self.get("/api/pool")[0], 404)
        os.remove(self.pool_file)
        assert_equal(self.get("/address/" + miner)[0], 200)
        assert_equal(self.get("/api/pool/" + miner)[0], 404)

    def check_limits(self, ex):
        self.log.info("Address ranges follow the index's transaction counts")
        idx = ex.Index(":memory:", None, "regtest", 6)
        rows = [(h, "%064x" % h, 0, 1, 0, 0, "", "") for h in range(1, 30001)]
        for h in range(100, 110):
            rows[h - 1] = (h, "%064x" % h, 0, 5000, 0, 0, "", "")
        rows[200 - 1] = (200, "%064x" % 200, 0, 50000, 0, 0, "", "")
        idx.db.executemany("INSERT INTO blocks VALUES (?,?,?,?,?,?,?,?)", rows)
        e = ex.Explorer(None, idx, "regtest")
        assert_equal(e.window_start(30000), 30000 - ex.ADDRESS_WINDOW_MAX + 1)   # quiet blocks: block cap
        assert_equal(e.window_start(109), 106)       # 4 x 5000 transactions
        assert_equal(e.window_start(200), 200)       # one big block on its own
        assert_equal(e.window_start(205), 201)       # stops before the big block
        assert_equal(e.window_start(30500), 30500 - ex.ADDRESS_WINDOW + 1)       # not indexed yet: fixed range

        self.log.info("Block summary: read once, transactions listed up to the limit")
        calls = []

        def rpc(method, *params):
            calls.append(method)
            tx = lambda i: {"txid": "%064x" % i, "vin": [{"coinbase": "00"} if i == 0 else {"txid": "aa"}],
                            "vout": [{"value": 1, "scriptPubKey": {"addresses": ["x"]}}]}
            return {"height": 5, "hash": "bb" * 32, "time": 0, "difficulty": 1, "size": 10,
                    "tx": [tx(i) for i in range(ex.BLOCK_TXS_SHOWN + 3)]}
        e = ex.Explorer(rpc, idx, "regtest")
        for _ in range(3):
            summary = e.block_summary("bb" * 32)
        assert_equal(calls, ["getblock"])
        assert_equal(len(summary["rows"]), ex.BLOCK_TXS_SHOWN)
        assert_equal(len(summary["txids"]), ex.BLOCK_TXS_SHOWN + 3)

        self.log.info("Only ASCII digits are block numbers")
        assert ex.NUMBER_RE.fullmatch("123") and not ex.NUMBER_RE.fullmatch("\u0663")

    def check_load(self, ex):
        self.log.info("Many address requests at once: refused with 503, other pages still answer")
        hold = threading.Event()

        class Stub:
            chain = "regtest"

            def home(self):
                return "home"

            def tx(self, txid):
                return "tx"

            def address(self, addr):
                hold.wait(30)
                return "address"

        def request(path):
            c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
            try:
                c.request("GET", path)
                r = c.getresponse()
                return r.status, r.getheader("Retry-After"), r.read().decode()
            finally:
                c.close()

        slots = ex.ITEM_SLOTS["address"]
        ex.ITEM_WAIT = 0.2
        server = ex.WebServer(("127.0.0.1", 0), ex.make_handler(Stub()))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with concurrent.futures.ThreadPoolExecutor(slots + 10) as pool:
                jobs = [pool.submit(request, "/address/x") for _ in range(slots + 10)]
                wait_until(lambda: sum(j.done() for j in jobs) == 10, err_msg="refused address requests", timeout=10)
                for j in jobs:
                    if j.done():
                        assert_equal(j.result()[:2], (503, str(ex.RETRY_AFTER)))
                status, retry, body = request("/api/address/x")
                assert_equal((status, retry), (503, str(ex.RETRY_AFTER)))
                assert "busy" in json.loads(body)["error"]
                assert_equal(request("/"), (200, None, "home"))
                assert_equal(request("/tx/x"), (200, None, "tx"))
                hold.set()
                assert_equal(sorted(j.result()[0] for j in jobs), [200] * slots + [503] * 10)
            assert_equal(request("/address/x")[0], 200)   # the places were given back

            self.log.info("Connections over the limit get a short 503 and the places come back")
            held = []
            for _ in range(ex.MAX_CONNECTIONS):
                taken = server.connections.acquire(timeout=5)   # waits for the last replies to finish
                assert taken
                held.append(taken)
            assert_equal(request("/"), (503, str(ex.RETRY_AFTER), "busy\n"))
            for _ in held:
                server.connections.release()
            assert_equal(request("/")[0], 200)

            status, _, robots = request("/robots.txt")
            assert_equal(status, 200)
            assert "Disallow: /address/" in robots
        finally:
            hold.set()
            server.shutdown()
            server.server_close()

    def check_concentration(self, ex):
        self.log.info("Concentration: shares, majority count and the more-than-half warning")

        def rpc(method, *args):
            raise AssertionError("no RPC expected: %s" % method)

        def index(rows):
            idx = ex.Index(":memory:", rpc, "regtest", 6)
            idx.db.executemany("INSERT INTO blocks VALUES (?,?,?,?,?,?,?,?)",
                               [(h, "%064x" % h, 1700000000 + 60 * h, 1, 100, 0, payee, tag)
                                for h, (tag, payee) in enumerate(rows, 1)])
            return idx

        # 55 blocks with a pool's own tag, 35 with the shared default tag, 10 untagged;
        # one address got 40 blocks, every other block went to a different address.
        rows = [("/pool.example.org/" if h < 55 else "/nember-solo/" if h < 90 else "",
                 "addr-big" if h < 40 else "addr-%d" % h) for h in range(100)]
        c = index(rows).concentration(1440)
        assert_equal(c["blocks"], 100)
        assert_equal([(b["tag"], b["blocks"], b["shared"]) for b in c["builders"]],
                     [("/pool.example.org/", 55, False), ("/nember-solo/", 35, True), ("", 10, False)])
        a = c["addresses"]
        assert_equal((a["count"], a["majority"], a["top1_percent"], a["top3_percent"]), (61, 12, 40.0, 42.0))
        assert_equal(len(c["warnings"]), 1)
        assert "/pool.example.org/" in c["warnings"][0]
        assert_equal(index(rows).concentration(30)["blocks"], 30)

        # The shared default tag on every block is not one operator: no warning for it.
        # One address with more than half of the blocks is.
        rows = [("/nember-solo/", "addr-big" if h < 51 else "addr-%d" % h) for h in range(100)]
        c = index(rows).concentration(1440)
        assert_equal(c["addresses"]["majority"], 1)
        assert_equal(len(c["warnings"]), 1)
        assert "payout address" in c["warnings"][0]
        assert_equal(index([]).concentration(1440)["addresses"]["majority"], 0)

    def check_reorg(self, node):
        self.log.info("A 7-block reorganisation is recorded and shown")
        disconnect_nodes(self.nodes[0], 1)
        disconnect_nodes(self.nodes[1], 0)
        node.generate(7)
        self.wait_indexed(node)
        old_tip = node.getbestblockhash()
        self.nodes[1].generate(10)
        connect_nodes_bi(self.nodes, 0, 1)
        sync_blocks(self.nodes)
        assert_equal(node.getbestblockhash(), self.nodes[1].getbestblockhash())
        self.wait_indexed(node)
        reorgs = self.api("reorgs")
        assert_equal(len(reorgs), 1)
        assert_equal(reorgs[0]["depth"], 7)
        assert_equal(reorgs[0]["deep"], True)
        assert_equal(reorgs[0]["old_tip"], old_tip)
        assert "Deep chain reorganisation seen" in self.get("/")[2]
        for h in range(node.getblockcount() - 12, node.getblockcount() + 1):
            assert_equal(self.api("block/%d" % h)["hash"], node.getblockhash(h))
        assert_equal(self.api("supply")["ok"], True)
        wait_until(lambda: self.richlist_ready(node), err_msg="rich list after the reorg", timeout=60)
        assert_equal(self.api("richlist")["check"]["match"], True)


if __name__ == '__main__':
    ExplorerTest().main()
