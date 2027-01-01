#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Nember block explorer: a small, read-only web page for a Nember node.

Shows blocks, transactions and addresses, and things that let anyone
check the chain is honest:

- supply: the coins that exist (the node's UTXO set) next to the amount the
  reward schedule allows; the first may never be larger;
- who finds blocks, by payout address (the page) or by coinbase tag such as
  /nember-solo/, else address (/api/finders);
- chain reorganisations, with a warning for deep ones;
- the rich list (/richlist): addresses by unspent balance, from the
  explorer's own table of unspent outputs, whose total is checked against
  the node's gettxoutsetinfo;
- how spread out block production is (/network): blocks per coinbase tag and
  per payout address over the last day and week, block times per day, and the
  software versions of this node's peers (counts only, no IP addresses).

With --pool-stats, the address page also shows what a solo pool on the same
machine sees from that address (hashrate, workers, last share), read from the
pool's statistics file; /api/pool and /api/pool/<address> give the same as
JSON. The pool's file holds no IP addresses.

Python standard library only. Talks to the node over RPC (cookie). Keeps a
small SQLite index: one row per block (block list, pool share, reorg
history) and one per unspent output (rich list). Stores no visitor data: no
IP addresses, no cookies.
"""

import argparse
import base64
import calendar
import collections
import html
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

try:
    import resource   # not on Windows
except ImportError:
    resource = None

COIN = 100000000

# Reward schedule, as GetBlockSubsidy() in src/validation.cpp and the chain
# parameters in src/chainparams.cpp. The functional test checks this against
# the node.
CHAINS = {
    "main": {"halving": 2102400, "slow_start": 20160, "rpcport": 6361, "port": 6365, "dir": ""},
    "test": {"halving": 2102400, "slow_start": 20160, "rpcport": 16361, "port": 16365, "dir": "testnet1"},
    "regtest": {"halving": 150, "slow_start": 0, "rpcport": 26361, "port": 26365, "dir": "regtest"},
}
INITIAL_SUBSIDY = 25 * COIN
TAIL_SUBSIDY = 1 * COIN

UTXO_KEEP_SPENT = 120   # blocks a spent output stays in the table, to undo a reorganisation
UTXO_BUDGET = 20        # seconds of output indexing per sync round while the table is built
UTXO_REST = 3           # while building, rest this many times as long as each block took (work <= 1/4 of the time)
RICHLIST_SIZE = 100     # addresses on the rich list


def block_subsidy(height, chain):
    p = CHAINS[chain]
    halvings = height // p["halving"]
    subsidy = TAIL_SUBSIDY if halvings >= 64 else max(INITIAL_SUBSIDY >> halvings, TAIL_SUBSIDY)
    if 0 <= height < p["slow_start"]:
        return subsidy * height // p["slow_start"]
    return subsidy


def scheduled_supply(height, chain):
    """Most coins blocks 1..height may create (the genesis output is unspendable)."""
    p = CHAINS[chain]
    total = 0
    h = 1
    while h <= height:
        if h < p["slow_start"]:
            # Ramp: sum of floor(25e8 * h / slow) one by one is exact and cheap
            # enough (at most slow_start - 1 terms, computed once per tip).
            end = min(height, p["slow_start"] - 1)
            total += sum(INITIAL_SUBSIDY * k // p["slow_start"] for k in range(h, end + 1))
            h = end + 1
            continue
        # Constant reward until the next halving boundary.
        end = min(height, (h // p["halving"] + 1) * p["halving"] - 1)
        total += block_subsidy(h, chain) * (end - h + 1)
        h = end + 1
    return total


def to_favils(value):
    return int((Decimal(str(value)) * COIN).to_integral_value())


def fmt(favils):
    sign = "-" if favils < 0 else ""
    favils = abs(favils)
    return "%s%d.%08d" % (sign, favils // COIN, favils % COIN)


# --------------------------------------------------------------------------
# Node RPC

class NodeBusy(Exception):
    """All RPC slots stayed taken: the page answers 503 instead of queueing more work on the node."""


class NodeRPC:
    # The node's RPC work queue is shared with the solo pool (block templates,
    # share checks, submitblock). The explorer uses at most this many calls at a
    # time, however many visitors there are.
    SLOTS = 3
    WAIT = 20   # seconds a request waits for a slot

    def __init__(self, url, cookie_file, user, password):
        self.url, self.cookie_file, self.user, self.password = url, cookie_file, user, password
        self.slots = threading.BoundedSemaphore(self.SLOTS)

    def __call__(self, method, *params):
        if not self.slots.acquire(timeout=self.WAIT):
            raise NodeBusy("the node is busy, try again in a moment")
        try:
            return self.call(method, *params)
        finally:
            self.slots.release()

    def call(self, method, *params):
        if self.user:
            cred = "%s:%s" % (self.user, self.password)
        else:
            with open(self.cookie_file, "r") as f:
                cred = f.read().strip()
        body = json.dumps({"jsonrpc": "1.0", "id": "explorer", "method": method, "params": list(params)}).encode()
        req = urllib.request.Request(self.url, data=body, headers={
            "Content-Type": "application/json",
            "Authorization": "Basic " + base64.b64encode(cred.encode()).decode()})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                reply = json.loads(r.read(), parse_float=Decimal)
        except urllib.error.HTTPError as e:
            reply = json.loads(e.read() or b"{}", parse_float=Decimal)
            if not reply:
                raise
        if reply.get("error"):
            raise RuntimeError(reply["error"].get("message"))
        return reply.get("result")


# --------------------------------------------------------------------------
# Index: one row per block of the best chain, plus reorg history

TAG_RE = re.compile(rb"/[\x20-\x2e\x30-\x7e]{1,40}/")


def coinbase_info(block):
    cb = block["tx"][0]
    tag = ""
    m = TAG_RE.search(bytes.fromhex(cb["vin"][0].get("coinbase", "")))
    if m:
        tag = m.group().decode()
    value, payee = 0, ""
    for out in cb["vout"]:
        v = to_favils(out["value"])
        value += v
        addrs = out.get("scriptPubKey", {}).get("addresses") or []
        if v and addrs and not payee:
            payee = addrs[0]
    return tag, payee, value


class Index:
    def __init__(self, path, rpc, chain, warn_depth):
        self.rpc, self.chain, self.warn_depth = rpc, chain, warn_depth
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS blocks (height INTEGER PRIMARY KEY, hash TEXT UNIQUE, time INTEGER,
                ntx INTEGER, size INTEGER, reward INTEGER, payee TEXT, tag TEXT);
            CREATE TABLE IF NOT EXISTS reorgs (seen INTEGER, fork_height INTEGER, depth INTEGER,
                old_tip TEXT, new_tip TEXT);
            CREATE INDEX IF NOT EXISTS blocks_payee ON blocks(payee);
            CREATE TABLE IF NOT EXISTS outputs (txid BLOB, n INTEGER, address TEXT, value INTEGER,
                height INTEGER, spent INTEGER, PRIMARY KEY (txid, n)) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS outputs_spent ON outputs(spent);
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value INTEGER);
        """)
        row = self.db.execute("SELECT value FROM meta WHERE key='utxo_height'").fetchone()
        # Highest block whose outputs are in the outputs table. The genesis block's
        # output cannot be spent and is not in the node's UTXO set either, so 0 means
        # "nothing indexed yet".
        self.utxo_height = row[0] if row else 0
        self.rich_cache = None
        self.rich_lock = threading.Lock()
        self.supply_cache = None
        self.supply_lock = threading.Lock()   # one gettxoutsetinfo at a time (it reads the whole UTXO set)
        self.hashrate_cache = {}

    def query(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def sync(self):
        tip = self.rpc("getblockcount")
        rows = self.query("SELECT height, hash FROM blocks ORDER BY height DESC LIMIT 1")
        top = rows[0][0] if rows else -1
        # Walk back until our block at that height is still in the best chain.
        h = min(top, tip)
        while h >= 0:
            ours = self.query("SELECT hash FROM blocks WHERE height=?", (h,))[0][0]
            if ours == self.rpc("getblockhash", h):
                break
            h -= 1
        if h < top:
            depth = top - h
            old_tip = self.query("SELECT hash FROM blocks WHERE height=?", (top,))[0][0]
            with self.lock:
                self.db.execute("DELETE FROM blocks WHERE height>?", (h,))
                self.utxo_rollback(h)
                self.db.execute("INSERT INTO reorgs VALUES (?,?,?,?,?)",
                                (int(time.time()), h, depth, old_tip, self.rpc("getbestblockhash")))
                self.db.commit()
            print("reorg: %d block(s) replaced above height %d" % (depth, h), flush=True)
        for height in range(h + 1, tip + 1):
            block = self.rpc("getblock", self.rpc("getblockhash", height), 2)
            if height > 0:
                prev = self.query("SELECT hash FROM blocks WHERE height=?", (height - 1,))
                if prev and prev[0][0] != block.get("previousblockhash"):
                    # The best chain changed while catching up: stop here, the next
                    # round walks back to where the stored rows still match.
                    break
            tag, payee, value = coinbase_info(block)
            with self.lock:
                self.db.execute("INSERT OR REPLACE INTO blocks VALUES (?,?,?,?,?,?,?,?)",
                                (height, block["hash"], block["time"], len(block["tx"]), block["size"],
                                 value, payee, tag))
                if self.utxo_height == height - 1:
                    self.utxo_apply(block, height)   # caught up: no second getblock
                if height % 500 == 0 or height == tip:
                    self.db.commit()
        with self.lock:
            self.db.commit()

    # ----------------------------------------------------------------------
    # Unspent outputs, for the rich list
    #
    # The node's address index answers "what does this address hold", but not
    # "which addresses hold the most". So the explorer keeps its own table: one
    # row per output, marked with the height of the block that spent it. Spent
    # rows are kept for UTXO_KEEP_SPENT blocks, so a reorganisation can be
    # undone (nodes refuse ones deeper than 60 blocks); a deeper one rebuilds
    # the table from block 1. The table is filled block by block in the
    # background (utxo_backfill), at most UTXO_BUDGET seconds per round, with a
    # rest after each block UTXO_REST times as long as the block took: big
    # blocks are slow to read (the node holds its main lock while it decodes
    # one), so the node keeps CPU and time to serve the pool. Its total must
    # equal gettxoutsetinfo.

    def utxo_apply(self, block, height):
        """Add a block's outputs and mark the outputs it spends. Caller holds self.lock."""
        new, spends = [], []
        for t in block["tx"]:
            txid = bytes.fromhex(t["txid"])
            for o in t["vout"]:
                spk = o.get("scriptPubKey", {})
                value = to_favils(o["value"])
                # Outputs that can never be spent (OP_RETURN, too long) are not
                # in the node's UTXO set; zero-value ones do not change any total.
                if not value or spk.get("hex", "").startswith("6a") or len(spk.get("hex", "")) > 20000:
                    continue
                addrs = spk.get("addresses") or []
                new.append((txid, o["n"], addrs[0] if len(addrs) == 1 else "", value, height))
            spends.extend((height, bytes.fromhex(i["txid"]), i["vout"]) for i in t["vin"] if "coinbase" not in i)
        # Outputs first: a transaction may spend an output of the same block.
        self.db.executemany("INSERT OR REPLACE INTO outputs VALUES (?,?,?,?,?,NULL)", new)
        self.db.executemany("UPDATE outputs SET spent=? WHERE txid=? AND n=?", spends)
        if height % 100 == 0:
            self.db.execute("DELETE FROM outputs WHERE spent<?", (height - UTXO_KEEP_SPENT,))
        self.utxo_height = height
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('utxo_height', ?)", (height,))

    def utxo_rollback(self, h):
        """Undo blocks above height h. Caller holds self.lock."""
        if self.utxo_height <= h:
            return
        if self.utxo_height - h > UTXO_KEEP_SPENT:
            self.db.execute("DELETE FROM outputs")   # spent rows already pruned: start again
            h = 0
        else:
            self.db.execute("DELETE FROM outputs WHERE height>?", (h,))
            self.db.execute("UPDATE outputs SET spent=NULL WHERE spent>?", (h,))
        self.utxo_height = h
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('utxo_height', ?)", (h,))
        self.rich_cache = None

    def utxo_backfill(self, budget=None, rest=UTXO_REST):
        """Index outputs of blocks already in the block table, oldest first, for at most `budget` seconds,
        resting `rest` times as long as each block took."""
        deadline = time.time() + (UTXO_BUDGET if budget is None else budget)
        done = 0
        try:
            while time.time() < deadline:
                row = self.query("SELECT hash FROM blocks WHERE height=?", (self.utxo_height + 1,))
                if not row:
                    break
                started = time.time()
                block = self.rpc("getblock", row[0][0], 2)
                with self.lock:
                    self.utxo_apply(block, self.utxo_height + 1)
                    done += 1
                    if done % 50 == 0:
                        self.db.commit()
                if rest:
                    time.sleep(min((time.time() - started) * rest, 30))
        finally:
            with self.lock:
                self.db.commit()
        return done

    def richlist(self, top=RICHLIST_SIZE):
        """Addresses by unspent balance, with the table's total checked against gettxoutsetinfo."""
        tip = self.query("SELECT MAX(height) FROM blocks")[0][0] or 0
        indexed = self.utxo_height
        if indexed < tip - 1:
            return {"status": "building", "indexed_height": indexed, "height": tip,
                    "percent_done": round(100.0 * indexed / tip, 1) if tip else 0.0}
        with self.rich_lock:
            cached = self.rich_cache
            if cached and cached["height"] == indexed:
                return cached
            rows = self.query("SELECT address, SUM(value), COUNT(*) FROM outputs WHERE spent IS NULL AND address!='' "
                              "GROUP BY address ORDER BY SUM(value) DESC, address LIMIT ?", (top,))
            total, holders = self.query("SELECT SUM(value), COUNT(DISTINCT address) FROM outputs "
                                        "WHERE spent IS NULL")[0]
            total = total or 0
            no_addr = self.query("SELECT COALESCE(SUM(value), 0), COUNT(*) FROM outputs "
                                 "WHERE spent IS NULL AND address=''")[0]
            if no_addr[1]:
                holders -= 1   # the empty "address" of outputs with no single address
            found = dict(self.query("SELECT payee, COUNT(*) FROM blocks WHERE height>0 AND payee IN (%s) "
                                    "GROUP BY payee" % ",".join("?" * len(rows)), [r[0] for r in rows])) if rows else {}
            check = None
            s = self.supply()
            if s["height"] == indexed:
                node_total = to_favils(s["utxo_total"])
                check = {"height": indexed, "gettxoutsetinfo_total": fmt(node_total), "explorer_total": fmt(total),
                         "match": node_total == total}
            pct = lambda v: round(100.0 * v / total, 4) if total else 0.0  # noqa: E731
            self.rich_cache = {
                "status": "ready", "height": indexed, "total": fmt(total), "addresses_with_balance": holders,
                "without_address": fmt(no_addr[0]), "check": check,
                "top": [{"rank": n + 1, "address": a, "balance": fmt(v), "percent": pct(v), "outputs": c,
                         "blocks_found": found.get(a, 0)} for n, (a, v, c) in enumerate(rows)]}
            return self.rich_cache

    def supply(self):
        best = self.rpc("getbestblockhash")
        cached = self.supply_cache
        if cached and cached["bestblock"] == best:
            return cached
        with self.supply_lock:
            cached = self.supply_cache
            if cached and cached["bestblock"] == best:
                return cached   # another request refreshed it meanwhile
            return self.refresh_supply()

    def refresh_supply(self):
        info = self.rpc("gettxoutsetinfo")
        height = info["height"]
        actual = to_favils(info["total_amount"])
        allowed = scheduled_supply(height, self.chain)
        self.supply_cache = {
            "height": height, "bestblock": info["bestblock"],
            "utxo_total": fmt(actual), "scheduled_max": fmt(allowed), "difference": fmt(actual - allowed),
            "ok": actual <= allowed,
            "next_block_reward": fmt(block_subsidy(height + 1, self.chain)),
        }
        return self.supply_cache

    def finders(self, last=1000):
        rows = self.query("SELECT tag, payee FROM blocks WHERE height>0 ORDER BY height DESC LIMIT ?", (last,))
        counts = {}
        for tag, payee in rows:
            key = tag or payee or "?"
            counts[key] = counts.get(key, 0) + 1
        total = len(rows)
        return {"blocks": total, "finders": [
            {"finder": k, "blocks": n, "percent": round(100.0 * n / total, 1)}
            for k, n in sorted(counts.items(), key=lambda kv: -kv[1])]}

    def payees(self, last=1000):
        """Blocks per payout address. A solo pool tags every block alike but pays each miner
        directly, so the address tells finders apart; a pool that pays itself counts once."""
        rows = self.query("SELECT tag, payee FROM blocks WHERE height>0 ORDER BY height DESC LIMIT ?", (last,))
        counts, tags = {}, {}
        for tag, payee in rows:
            key = payee or "?"
            counts[key] = counts.get(key, 0) + 1
            if tag:
                tags.setdefault(key, tag)
        total = len(rows)
        return {"blocks": total, "finders": [
            {"finder": k, "tag": tags.get(k, ""), "blocks": n, "percent": round(100.0 * n / total, 1)}
            for k, n in sorted(counts.items(), key=lambda kv: -kv[1])]}

    def concentration(self, last):
        """How spread out the last `last` blocks are: by coinbase tag (who built the block, as the
        pool states it) and by payout address."""
        rows = self.query("SELECT tag, payee FROM blocks WHERE height>0 ORDER BY height DESC LIMIT ?", (last,))
        total = len(rows)
        pct = lambda n: round(100.0 * n / total, 1) if total else 0.0  # noqa: E731
        tags = collections.Counter(t or "" for t, _ in rows)
        payees = collections.Counter(p or "?" for _, p in rows)
        ranked = payees.most_common()
        majority, acc = 0, 0
        for _, n in ranked:
            acc += n
            majority += 1
            if 2 * acc > total:
                break
        builders = [{"tag": t, "blocks": n, "percent": pct(n), "shared": t in SHARED_TAGS}
                    for t, n in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))]
        warnings = ["Coinbase tag %s built more than half of the last %d blocks (%.1f %%)" % (b["tag"], total, b["percent"])
                    for b in builders if b["tag"] and not b["shared"] and 2 * b["blocks"] > total]
        if ranked and 2 * ranked[0][1] > total:
            warnings.append("One payout address got more than half of the last %d blocks (%.1f %%)"
                            % (total, pct(ranked[0][1])))
        return {"blocks": total, "builders": builders,
                "addresses": {"count": len(payees), "top1_percent": pct(sum(n for _, n in ranked[:1])),
                              "top3_percent": pct(sum(n for _, n in ranked[:3])),
                              "majority": majority,
                              "top": [{"address": a, "blocks": n, "percent": pct(n)} for a, n in ranked[:5]]},
                "warnings": warnings}

    def daily(self, days=30):
        """Blocks per UTC day for the last `days` days, with the average time between them and the
        node's hashrate estimate over that day's blocks."""
        start = (int(time.time()) // 86400 - days + 1) * 86400
        for key in [k for k in self.hashrate_cache if k[0] < start // 86400]:
            del self.hashrate_cache[key]
        rows = self.query("SELECT time / 86400, COUNT(*), MIN(time), MAX(time), MAX(height) FROM blocks "
                          "WHERE height>0 AND time>=? GROUP BY time / 86400 ORDER BY time / 86400", (start,))
        out = []
        for day, count, first, last, top in rows:
            key = (day, count, top)
            if key not in self.hashrate_cache:
                self.hashrate_cache[key] = float(self.rpc("getnetworkhashps", count, top))
            out.append({"date": time.strftime("%Y-%m-%d", time.gmtime(day * 86400)), "blocks": count,
                        "average_block_time": round((last - first) / float(count - 1), 1) if count > 1 else None,
                        "networkhashps": self.hashrate_cache[key]})
        return out

    def reorgs(self):
        return [{"seen": r[0], "fork_height": r[1], "depth": r[2], "old_tip": r[3], "new_tip": r[4],
                 "deep": r[2] >= self.warn_depth}
                for r in self.query("SELECT * FROM reorgs ORDER BY seen DESC LIMIT 50")]


# --------------------------------------------------------------------------
# Web pages

# Coinbase tags with a known meaning. A tag is what the block's builder says about
# itself; /nember-solo/ is the default of contrib/solo-pool and is used by more
# than one pool, so its share is not one operator's share.
SHARED_TAGS = {"/nember-solo/": "default tag of the open-source solo pool, used by several pools"}
KNOWN_TAGS = {"/pool.nember.org/": "pool.nember.org, run by the Nember project"}
NETWORK_WINDOWS = ((1440, "about a day"), (10080, "about a week"))

TARGET_SPACING = 60  # seconds: the chain's target block time (nPowTargetSpacing)

# Files under /static/: the website's Space Grotesk fonts (SIL OFL 1.1) and their
# licence. Nothing is loaded from another host; without them the page falls back
# to system fonts.
STATIC_FILES = {
    "SpaceGrotesk-Regular.woff2": "font/woff2",
    "SpaceGrotesk-Medium.woff2": "font/woff2",
    "SpaceGrotesk-Bold.woff2": "font/woff2",
    "SpaceGrotesk-OFL.txt": "text/plain; charset=utf-8",
}
STATIC_DIRS = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "static"),
               "/usr/local/share/nember-explorer/static")

CSP_HTML = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self'; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
CSP_OTHER = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"


def load_static(directory=None):
    """Reads the /static/ files into memory once; a missing file is simply not served."""
    dirs = [directory] if directory else STATIC_DIRS
    files = {}
    for d in dirs:
        for name, ctype in STATIC_FILES.items():
            path = os.path.join(d, name)
            if name not in files and os.path.isfile(path):
                with open(path, "rb") as f:
                    files[name] = (f.read(), ctype)
    return files


# Same colours, fonts and shapes as the website (nember.org style.css).
CSS = """
@font-face{font-family:"Space Grotesk";src:url(/static/SpaceGrotesk-Regular.woff2) format("woff2");font-weight:400;font-display:swap}
@font-face{font-family:"Space Grotesk";src:url(/static/SpaceGrotesk-Medium.woff2) format("woff2");font-weight:500;font-display:swap}
@font-face{font-family:"Space Grotesk";src:url(/static/SpaceGrotesk-Bold.woff2) format("woff2");font-weight:600 700;font-display:swap}
:root{--coal:#14161A;--slate:#2A2E35;--slate-2:#1C1F24;--glow:#FF6A2B;--amber:#F5A524;--snow:#F2EFEA;
--snow-dim:#B9B5AE;--frost:#8FB8D8;--ok:#5FB878;--bad:#E5533D;--ember:#B8401A;
--head:"Space Grotesk",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
--body:"Inter",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
--mono:ui-monospace,"Cascadia Code","SF Mono",Consolas,monospace;--r:14px}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--coal);color:var(--snow);font:16px/1.6 var(--body);-webkit-font-smoothing:antialiased;
background-image:radial-gradient(900px 340px at 50% -160px,rgba(255,106,43,.10),transparent 70%);background-repeat:no-repeat}
a{color:var(--frost);text-underline-offset:3px;text-decoration:none}a:hover{color:var(--snow);text-decoration:underline}
:focus-visible{outline:2px solid var(--amber);outline-offset:3px;border-radius:4px}
.wrap{max-width:1180px;margin:0 auto;padding:0 24px}
header{position:sticky;top:0;z-index:10;background:rgba(20,22,26,.88);-webkit-backdrop-filter:blur(8px);
backdrop-filter:blur(8px);border-bottom:1px solid var(--slate)}
.hi{display:flex;align-items:center;gap:22px;height:76px}
.brand{display:flex;align-items:center;gap:12px;flex:none}.brand:hover{text-decoration:none}
.logo{display:block;height:52px;width:auto;aspect-ratio:648/220}
.tag{font:500 .76rem var(--body);color:var(--amber);border:1px solid var(--slate);border-radius:999px;padding:2px 10px;white-space:nowrap}
nav{display:flex;gap:22px}nav a{color:var(--snow-dim);font-size:.95rem;white-space:nowrap}
nav a:hover,nav a.on{color:var(--snow);text-decoration:none}nav a.on{box-shadow:0 2px 0 var(--glow)}
form{margin-left:auto;flex:0 1 340px;min-width:0}
input{width:100%;background:var(--slate-2);color:var(--snow);border:1px solid var(--slate);border-radius:10px;
padding:9px 12px;font:inherit;font-size:.92rem}input:focus{border-color:var(--amber);outline:none}
input::placeholder{color:#8A877F}
main{padding:34px 24px 8px}
h1,h2{font-family:var(--head);font-weight:500;line-height:1.15;letter-spacing:-.01em}
h1{font-size:clamp(1.7rem,3vw,2.3rem);margin:0 0 .35em;overflow-wrap:anywhere}h1 .glow{color:var(--glow)}
h2{font-size:1.25rem;margin:0}p{color:var(--snow-dim)}
.eyebrow{font:500 .76rem var(--head);letter-spacing:.14em;text-transform:uppercase;color:var(--amber);margin:0 0 .45rem}
.lead{margin:0 0 1.5rem;max-width:64ch}
.sec{margin-top:34px}.sh{display:flex;align-items:baseline;justify-content:space-between;gap:6px 16px;flex-wrap:wrap;margin:0 0 12px}
.sh p{margin:0;font-size:.9rem}
.card{background:var(--slate-2);border:1px solid var(--slate);border-radius:var(--r);padding:18px 20px}
.mono,td.num{font-family:var(--mono);font-size:.92em;word-break:break-all}td.num{text-align:right}
.idline{font-family:var(--mono);font-size:.92rem;word-break:break-all;color:var(--snow-dim);margin:0 0 1.4rem}
.kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.kpi{background:var(--slate-2);border:1px solid var(--slate);border-radius:var(--r);padding:16px 18px;min-width:0;display:flex;flex-direction:column}
.kpi .k{font:500 .74rem var(--head);letter-spacing:.1em;text-transform:uppercase;color:var(--snow-dim)}
.kpi .v{font:500 1.6rem/1.25 var(--mono);color:var(--snow);margin:4px 0 2px;overflow-wrap:anywhere}
.kpi .v small{font-size:.55em;color:var(--snow-dim);margin-left:4px}
.kpi .s{font-size:.86rem;color:var(--snow-dim)}
.kpi.good{box-shadow:inset 3px 0 0 var(--ok)}.kpi.badk{border-color:var(--bad);background:#2A1717;box-shadow:inset 3px 0 0 var(--bad)}
.kpi.good .v{color:#9BD6AC}.kpi.badk .v{color:#FF8D7A}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--ok);margin-right:7px;vertical-align:1px}
.badk .dot{background:var(--bad)}.up{color:var(--glow)}.down{color:var(--frost)}
.ribbon{display:grid;grid-template-columns:repeat(50,minmax(0,1fr));gap:3px}
.ribbon a{display:block;aspect-ratio:1;border-radius:3px;background:var(--slate)}
.ribbon a:hover{outline:2px solid var(--snow);outline-offset:1px}
.q0{background:var(--frost)}.q1{background:var(--amber)}.q2{background:var(--glow)}.q3{background:var(--ember)}
.ribbon a.q0{background:var(--frost)}.ribbon a.q1{background:var(--amber)}.ribbon a.q2{background:var(--glow)}.ribbon a.q3{background:var(--ember)}
.legend{display:flex;gap:6px 18px;flex-wrap:wrap;font-size:.84rem;color:var(--snow-dim);margin-top:12px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.legend .tg{display:inline-block;width:16px;height:0;border-top:2px dashed var(--snow);margin-right:6px;vertical-align:middle}
.chart{position:relative;height:220px;margin:8px 0 0 44px}
.chart svg{display:block;width:100%;height:100%;overflow:visible}
.chart .y{position:absolute;left:-44px;width:36px;white-space:nowrap;text-align:right;font:.72rem/1 var(--mono);color:var(--snow-dim);transform:translateY(-50%)}
.f0{fill:var(--frost)}.f1{fill:var(--amber)}.f2{fill:var(--glow)}.f3{fill:var(--ember)}
.chart a:hover rect{fill:var(--snow)}.grid{stroke:var(--slate)}.target{stroke:var(--snow)}
.xl{display:flex;justify-content:space-between;font:.72rem var(--mono);color:var(--snow-dim);margin:8px 0 0 44px}
.shares{display:grid;gap:14px}
.share{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 14px;align-items:baseline}
.share .n{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.share .n .mono{word-break:normal}.share .pool{font-family:var(--mono);color:var(--amber)}
.share .c{font-family:var(--mono);font-size:.86rem;color:var(--snow-dim);white-space:nowrap}
.track{grid-column:1/-1;height:8px;background:var(--slate);border-radius:999px;overflow:hidden}
.fill{height:100%;min-width:4px;border-radius:999px;background:linear-gradient(90deg,var(--amber),var(--glow))}
.gap{margin-top:12px}.tip{font-size:.86rem;color:var(--snow-dim);margin:10px 0 0}.nomargin{margin:0}.share .note{grid-column:1/-1;font-size:.86rem;color:var(--snow-dim)}.nw{white-space:nowrap}
.tw{overflow-x:auto;background:var(--slate-2);border:1px solid var(--slate);border-radius:var(--r)}
table{border-collapse:collapse;width:100%}
td,th{padding:10px 16px;border-bottom:1px solid var(--slate);text-align:left;vertical-align:top}
tr:last-child td{border-bottom:0}
th{font:500 .74rem var(--head);letter-spacing:.1em;text-transform:uppercase;color:var(--snow-dim);background:rgba(42,46,53,.35)}
tbody tr:hover td{background:rgba(42,46,53,.35)}
.kv td:first-child{color:var(--snow-dim);width:28%;white-space:nowrap}
.ok,.bad,.warn{border:1px solid var(--slate);border-radius:var(--r);padding:14px 18px;margin:0 0 20px;background:var(--slate-2)}
.ok{box-shadow:inset 4px 0 0 var(--ok)}.bad{box-shadow:inset 4px 0 0 var(--bad);background:#2A1717}.warn{box-shadow:inset 4px 0 0 var(--amber)}
.pager{display:flex;gap:10px;flex-wrap:wrap;margin:0 0 1.4rem}
.btn{display:inline-block;padding:7px 14px;border:1px solid var(--slate);border-radius:10px;color:var(--snow);font-size:.92rem}
.btn:hover{border-color:var(--amber);text-decoration:none;color:var(--snow)}
footer{border-top:1px solid var(--slate);margin-top:52px;padding:30px 0 44px;color:var(--snow-dim);font-size:.9rem}
.fi{display:flex;gap:18px 40px;justify-content:space-between;flex-wrap:wrap}.fi p{margin:0 0 .6em;max-width:70ch}
.fi .logo{height:40px}
@media (max-width:1000px){header{position:static}.hi{height:auto;padding-top:10px;padding-bottom:12px;flex-wrap:wrap;gap:8px 18px}form{order:4;flex:1 1 100%;margin-left:0}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.kpi.wide2{grid-column:1/-1}
.wide td,.wide th{white-space:nowrap}.wide .mono{word-break:normal}}
@media (max-width:760px){.hi{gap:8px 14px}
.logo{height:44px}nav{order:3;width:100%;gap:20px;overflow-x:auto}form{order:4;flex:1 1 100%;margin-left:0}
.wrap{padding:0 16px}main{padding:22px 16px 8px}.card{padding:14px}
.kpis{gap:10px}.kpi{padding:12px 14px}.kpi .v{font-size:1.2rem}
.ribbon{grid-template-columns:repeat(25,minmax(0,1fr))}.chart{height:160px}
td,th{padding:7px 9px}table{font-size:.9rem}.kv td:first-child{white-space:normal;width:auto}}
"""


def esc(x):
    return html.escape(str(x))


def link(kind, value, text=None):
    return '<a class="mono" href="/%s/%s">%s</a>' % (kind, esc(value), esc(text if text is not None else value))


# The website's header lockup (brand/nember-logo-header-dark.svg: the B1 coin as
# the letter N, then "ember"), text already outlined. Inline, so the page loads
# no image; only Inkscape ids and whitespace were removed.
LOGO = """<svg class="logo" role="img" aria-label="Nember" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 648 220"><svg x="0" y="0" width="220" height="220" viewBox="0 0 200 200"><defs><radialGradient id="nl-face" cx="50%" cy="42%" r="60%"><stop offset="0" stop-color="#22262D"/><stop offset="1" stop-color="#14161A"/></radialGradient><radialGradient id="nl-halo" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#FF6A2B" stop-opacity=".38"/><stop offset=".55" stop-color="#FF6A2B" stop-opacity=".08"/><stop offset="1" stop-color="#FF6A2B" stop-opacity="0"/></radialGradient><linearGradient x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F5A524"/><stop offset="1" stop-color="#FF6A2B"/></linearGradient><linearGradient x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F5A524"/><stop offset="1" stop-color="#FF5A1F"/></linearGradient></defs><circle cx="100" cy="100" r="98" fill="url(#nl-face)"/><line x1="151.42" y1="38.72" x2="161.06" y2="27.23" stroke="#FB8828" stroke-width="2.4" stroke-linecap="round"/><line x1="155.57" y1="42.45" x2="165.99" y2="31.66" stroke="#FB8828" stroke-width="2.4" stroke-linecap="round"/><line x1="159.45" y1="46.47" x2="170.60" y2="36.43" stroke="#FB8828" stroke-width="2.4" stroke-linecap="round"/><line x1="163.04" y1="50.75" x2="174.86" y2="41.51" stroke="#FC7F29" stroke-width="2.4" stroke-linecap="round"/><line x1="166.32" y1="55.26" x2="178.76" y2="46.88" stroke="#FC7F29" stroke-width="2.4" stroke-linecap="round"/><line x1="169.28" y1="60.00" x2="182.27" y2="52.50" stroke="#FC7F29" stroke-width="2.4" stroke-linecap="round"/><line x1="171.90" y1="64.93" x2="185.39" y2="58.35" stroke="#FC7F29" stroke-width="2.4" stroke-linecap="round"/><line x1="174.17" y1="70.03" x2="188.08" y2="64.41" stroke="#FD762A" stroke-width="2.4" stroke-linecap="round"/><line x1="176.08" y1="75.28" x2="190.35" y2="70.64" stroke="#FD762A" stroke-width="2.4" stroke-linecap="round"/><line x1="177.62" y1="80.65" x2="192.18" y2="77.02" stroke="#FD762A" stroke-width="2.4" stroke-linecap="round"/><line x1="178.78" y1="86.11" x2="193.56" y2="83.50" stroke="#FE6D29" stroke-width="2.4" stroke-linecap="round"/><line x1="179.56" y1="91.64" x2="194.48" y2="90.07" stroke="#FE6D29" stroke-width="2.4" stroke-linecap="round"/><line x1="179.95" y1="97.21" x2="194.94" y2="96.68" stroke="#FE6D29" stroke-width="2.4" stroke-linecap="round"/><line x1="179.95" y1="102.79" x2="194.94" y2="103.32" stroke="#FE6D29" stroke-width="2.4" stroke-linecap="round"/><line x1="179.56" y1="108.36" x2="194.48" y2="109.93" stroke="#FE6D29" stroke-width="2.4" stroke-linecap="round"/><line x1="178.78" y1="113.89" x2="193.56" y2="116.50" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="177.62" y1="119.35" x2="192.18" y2="122.98" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="176.08" y1="124.72" x2="190.35" y2="129.36" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="174.17" y1="129.97" x2="188.08" y2="135.59" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="171.90" y1="135.07" x2="185.39" y2="141.65" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="169.28" y1="140.00" x2="182.27" y2="147.50" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="166.32" y1="144.74" x2="178.76" y2="153.12" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="163.04" y1="149.25" x2="174.86" y2="158.49" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="159.45" y1="153.53" x2="170.60" y2="163.57" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round"/><line x1="40.55" y1="153.53" x2="29.40" y2="163.57" stroke="#FB8828" stroke-width="2.4" stroke-linecap="round"/><line x1="36.96" y1="149.25" x2="25.14" y2="158.49" stroke="#FA9027" stroke-width="2.4" stroke-linecap="round"/><line x1="33.68" y1="144.74" x2="21.24" y2="153.12" stroke="#FA9027" stroke-width="2.4" stroke-linecap="round"/><line x1="30.72" y1="140.00" x2="17.73" y2="147.50" stroke="#FA9027" stroke-width="2.4" stroke-linecap="round"/><line x1="28.10" y1="135.07" x2="14.61" y2="141.65" stroke="#FA9027" stroke-width="2.4" stroke-linecap="round"/><line x1="25.83" y1="129.97" x2="11.92" y2="135.59" stroke="#F99826" stroke-width="2.4" stroke-linecap="round"/><line x1="23.92" y1="124.72" x2="9.65" y2="129.36" stroke="#F99826" stroke-width="2.4" stroke-linecap="round"/><line x1="22.38" y1="119.35" x2="7.82" y2="122.98" stroke="#F99826" stroke-width="2.4" stroke-linecap="round"/><line x1="21.22" y1="113.89" x2="6.44" y2="116.50" stroke="#F79F25" stroke-width="2.4" stroke-linecap="round"/><line x1="20.44" y1="108.36" x2="5.52" y2="109.93" stroke="#F79F25" stroke-width="2.4" stroke-linecap="round"/><line x1="20.05" y1="102.79" x2="5.06" y2="103.32" stroke="#F79F25" stroke-width="2.4" stroke-linecap="round"/><line x1="20.05" y1="97.21" x2="5.06" y2="96.68" stroke="#F79F25" stroke-width="2.4" stroke-linecap="round"/><line x1="20.44" y1="91.64" x2="5.52" y2="90.07" stroke="#F79F25" stroke-width="2.4" stroke-linecap="round"/><line x1="21.22" y1="86.11" x2="6.44" y2="83.50" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="22.38" y1="80.65" x2="7.82" y2="77.02" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="23.92" y1="75.28" x2="9.65" y2="70.64" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="25.83" y1="70.03" x2="11.92" y2="64.41" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="28.10" y1="64.93" x2="14.61" y2="58.35" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="30.72" y1="60.00" x2="17.73" y2="52.50" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="33.68" y1="55.26" x2="21.24" y2="46.88" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="36.96" y1="50.75" x2="25.14" y2="41.51" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="40.55" y1="46.47" x2="29.40" y2="36.43" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="44.43" y1="42.45" x2="34.01" y2="31.66" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><line x1="48.58" y1="38.72" x2="38.94" y2="27.23" stroke="#F5A524" stroke-width="2.4" stroke-linecap="round"/><circle cx="100" cy="100" r="75" fill="#14161A" stroke="#2A2E35" stroke-width="1.5"/><circle cx="100" cy="100" r="74" fill="url(#nl-halo)"/><path d="M19,100 A81,81 0 0,1 181,100" fill="none"/><path style="font-weight:700;font-size:20px;font-family:'Space Grotesk', Inter, 'Segoe UI', Arial, sans-serif;letter-spacing:2;text-anchor:middle;fill:#f5a524" d="m 58.699894,30.112621 -6.308156,-12.498287 4.481529,-2.261924 7.97891,9.638744 0.321384,-0.16221 -5.497107,-10.891364 2.32111,-1.171514 6.308156,12.498286 -4.481528,2.261925 -7.97891,-9.638745 -0.321385,0.16221 5.497108,10.891364 z m 13.971346,-6.479807 -4.024898,-13.40896 8.620046,-2.5874341 0.689982,2.2986788 -6.091498,1.8284533 0.960225,3.198995 5.555141,-1.667458 0.689982,2.298679 -5.55514,1.667458 0.994725,3.313928 6.206432,-1.862952 0.689983,2.298678 z M 85.280248,19.996381 84.027187,6.052571 88.90752,5.6139996 92.409761,17.548434 92.768316,17.516212 94.08665,5.148577 98.966983,4.7100056 100.22004,18.653816 97.670319,18.882947 96.590896,6.8713504 96.232341,6.903572 94.921396,19.129979 90.578896,19.520218 87.109106,7.7234319 86.75055,7.7556535 87.829973,19.76725 Z m 19.219262,-1.073337 0.2914,-2.301625 1.82543,0.231117 1.17569,-9.2858687 -1.82543,-0.2311176 0.29141,-2.3016257 7.14298,0.9043734 q 1.90479,0.2411662 2.93502,1.3392677 1.03274,1.0782598 0.82674,2.705271 l -0.0251,0.1984159 q -0.12058,0.952397 -0.55561,1.522268 -0.43251,0.550029 -0.97126,0.824533 -0.51639,0.257174 -0.97049,0.340798 l -0.0452,0.357149 q 0.42145,0.174316 0.89462,0.576939 0.47569,0.382782 0.75496,1.04309 0.29911,0.662821 0.17351,1.654901 l -0.0251,0.198416 q -0.22106,1.746061 -1.51481,2.570082 -1.29124,0.80418 -3.15635,0.568038 z m 5.47952,-7.612018 2.42067,0.306482 q 0.81351,0.102998 1.38215,-0.248359 0.58848,-0.348846 0.68142,-1.082985 l 0.0251,-0.198416 q 0.0955,-0.753981 -0.37018,-1.2161289 -0.46313,-0.4819895 -1.29647,-0.5874997 l -2.42068,-0.3064821 z m -0.73355,5.793748 2.46036,0.311506 q 0.85319,0.108022 1.42183,-0.243335 0.58847,-0.348846 0.68645,-1.122668 l 0.0251,-0.198416 q 0.098,-0.773823 -0.36515,-1.255812 -0.46313,-0.48199 -1.33616,-0.592524 l -2.46036,-0.311507 z m 10.73946,4.285997 4.15078,-13.3705288 8.59534,2.6683568 -0.71157,2.29209 -6.07404,-1.885638 -0.99025,3.189826 5.53922,1.719608 -0.71157,2.29209 -5.53921,-1.719607 -1.02584,3.304431 6.18865,1.921216 -0.71157,2.292091 z m 12.39938,4.196489 6.36695,-12.46844 5.41486,2.765074 q 1.1756,0.600312 1.83919,1.455676 0.66359,0.855363 0.7625,1.849052 0.0989,0.993688 -0.41954,2.008976 l -0.10915,0.213744 q -0.57303,1.12216 -1.46212,1.543961 -0.88909,0.421801 -1.83654,0.34221 l -0.16372,0.320617 q 0.69429,0.39945 0.84967,1.062667 0.16447,0.645406 -0.21755,1.393512 l -2.0829,4.078961 -2.35119,-1.200624 1.91009,-3.740532 q 0.21829,-0.427489 0.12317,-0.812913 -0.0773,-0.376329 -0.59386,-0.640102 l -3.27742,-1.673598 -2.40125,4.702383 z m 5.84392,-5.639206 2.8143,1.437111 q 0.83717,0.427495 1.52767,0.21868 0.71742,-0.217531 1.09943,-0.965637 l 0.091,-0.178121 q 0.38202,-0.748106 0.14629,-1.429894 -0.22662,-0.6996 -1.0816,-1.136191 l -2.81431,-1.437111 z" aria-label="NEMBER"/><path d="M4.5,100 A95.5,95.5 0 0,0 195.5,100" fill="none"/><path style="font-weight:700;font-size:20px;font-family:'Space Grotesk', Inter, 'Segoe UI', Arial, sans-serif;letter-spacing:2;text-anchor:middle;fill:#f5a524" d="m 51.268083,182.30671 6.443763,-12.42891 4.456654,2.31055 -3.147252,12.11046 0.319601,0.16569 5.615279,-10.83091 2.308227,1.1967 -6.443763,12.42891 -4.456653,-2.31054 3.147251,-12.11046 -0.319601,-0.1657 -5.615279,10.83091 z m 13.866235,6.7014 4.525776,-13.2483 8.516762,2.90943 -0.775848,2.27113 -6.018511,-2.05599 -1.079721,3.16066 5.48858,1.87497 -0.775848,2.27113 -5.488579,-1.87496 -1.118514,3.27422 6.132069,2.09479 -0.775847,2.27114 z m 15.659306,4.54994 2.175431,-11.39419 -4.007611,-0.76515 0.450089,-2.35742 10.608381,2.02541 -0.450089,2.35741 -4.00761,-0.76515 -2.175432,11.39419 z m 11.511031,1.85171 -1.661608,-14.02229 2.619788,0.0333 1.205073,12.17633 0.359971,0.005 1.914673,-12.13661 4.559628,0.0581 1.60504,12.18142 0.35997,0.005 1.51471,-12.1417 2.61979,0.0334 -2.01809,13.97544 -4.55964,-0.0581 -1.641468,-12.46191 -0.359971,-0.005 -1.958235,12.41607 z m 24.126645,-1.04969 q -2.60086,0.45289 -4.38477,-0.69814 -1.78734,-1.17073 -2.25053,-3.8307 l -0.57642,-3.31019 q -0.46319,-2.65997 0.82664,-4.34625 1.28641,-1.70597 3.88727,-2.15887 2.60086,-0.4529 4.3882,0.71783 1.78391,1.15103 2.2471,3.811 l 0.57642,3.31019 q 0.46319,2.65997 -0.82321,4.36595 -1.28984,1.68628 -3.8907,2.13918 z m -0.40487,-2.32502 q 1.45806,-0.2539 2.11837,-1.24182 0.66031,-0.98792 0.41327,-2.40657 l -0.60386,-3.46782 q -0.24704,-1.41865 -1.20242,-2.12523 -0.95538,-0.70658 -2.41343,-0.45268 -1.43836,0.25047 -2.11837,1.24182 -0.66031,0.98793 -0.41327,2.40658 l 0.60386,3.46781 q 0.24704,1.41866 1.20242,2.12523 0.97508,0.70315 2.41343,0.45268 z m 10.21859,-0.0761 -4.54079,-13.24315 5.75131,-1.97201 q 1.24864,-0.42813 2.32486,-0.31085 1.07622,0.11727 1.85947,0.73672 0.78326,0.61944 1.15301,1.69781 l 0.0778,0.22703 q 0.40867,1.19188 0.0941,2.12432 -0.31458,0.93244 -1.03024,1.5584 l 0.11676,0.34054 q 0.76972,-0.22164 1.3546,0.12754 0.57838,0.33026 0.85083,1.12485 l 1.48549,4.3324 -2.49728,0.85627 -1.36224,-3.97295 q -0.15569,-0.45405 -0.49893,-0.6535 -0.32433,-0.20594 -0.87298,-0.0178 l -3.48105,1.19358 1.71252,4.99456 z m 0.006,-8.12108 2.98917,-1.02492 q 0.88919,-0.30488 1.2189,-0.94651 0.34215,-0.66703 0.0697,-1.46162 l -0.0649,-0.18919 q -0.27245,-0.79459 -0.92651,-1.0989 -0.66055,-0.32323 -1.56865,-0.0119 l -2.98917,1.02492 z m 13.72692,3.0321 -6.50204,-12.39853 2.33801,-1.2261 2.58224,4.92399 0.31882,-0.1672 1.43843,-7.0325 2.99336,-1.56978 -1.96739,8.82298 8.64654,3.48266 -3.08192,1.61622 -6.74719,-2.8753 -0.31882,0.1672 2.63797,5.03026 z" aria-label="NETWORK"/><g transform="translate(100 100) scale(1.2222) translate(-50 -50)"><rect x="20" y="14" width="9" height="72" rx="1.8" fill="#F2EFEA"/><rect x="71" y="14" width="9" height="72" rx="1.8" fill="#F2EFEA"/><rect x="31.0" y="14.00" width="3" height="18" rx="1" fill="#F5A524"/><rect x="35.3" y="20.75" width="3" height="18" rx="1" fill="#F79F25"/><rect x="39.6" y="27.50" width="3" height="18" rx="1" fill="#F99826"/><rect x="43.9" y="34.25" width="3" height="18" rx="1" fill="#FA9027"/><rect x="48.2" y="41.00" width="3" height="18" rx="1" fill="#FB8828"/><rect x="52.5" y="47.75" width="3" height="18" rx="1" fill="#FC7F29"/><rect x="56.8" y="54.50" width="3" height="18" rx="1" fill="#FD762A"/><rect x="61.1" y="61.25" width="3" height="18" rx="1" fill="#FE6D29"/><rect x="65.4" y="68.00" width="3" height="18" rx="1" fill="#FF5A1F"/></g></svg><path d="m 264.366,160.33199 q -10.212,0 -17.94,-4.278 -7.728,-4.416 -12.006,-12.282 -4.278,-7.866 -4.278,-18.216 v -1.656 q 0,-10.488 4.278,-18.354 4.278,-7.865996 11.868,-12.143996 7.59,-4.416 17.388,-4.416 9.522,0 16.836,4.14 7.314,4.14 11.454,11.729996 4.14,7.452 4.14,17.664 v 4.968 h -54.924 q 0.276,10.902 6.762,17.112 6.624,6.072 16.698,6.072 8.694,0 13.386,-3.864 4.692,-4.002 7.176,-9.66 l 9.384,4.554 q -2.07,4.278 -5.658,8.556 -3.588,4.278 -9.522,7.176 -5.934,2.898 -15.042,2.898 z m -23.046,-41.814 h 43.746 q -0.552,-9.384 -6.486,-14.628 -5.796,-5.243996 -14.904,-5.243996 -9.246,0 -15.18,5.243996 -5.934,5.244 -7.176,14.628 z m 75.83014,39.882 V 90.917994 h 10.626 v 8.418 h 1.932 q 1.932,-3.588 6.348,-6.624 4.416,-3.036 12.42,-3.036 7.866,0 12.696,3.45 4.83,3.45 7.176,8.417996 h 1.932 q 2.208,-4.967996 6.9,-8.417996 4.83,-3.45 13.524,-3.45 10.074,0 16.422,6.21 6.486,6.071996 6.486,16.835996 v 45.678 h -10.902 v -44.712 q 0,-6.762 -4.002,-10.626 -3.864,-4.001996 -10.902,-4.001996 -7.452,0 -12.282,4.829996 -4.692,4.83 -4.692,13.938 v 40.572 h -10.902 v -44.712 q 0,-6.762 -4.002,-10.626 -3.864,-4.001996 -10.902,-4.001996 -7.452,0 -12.282,4.829996 -4.692,4.83 -4.692,13.938 v 40.572 z m 158.07808,1.932 q -10.626,0 -16.422,-4.002 -5.658,-4.002 -8.418,-9.108 h -1.932 v 11.178 h -10.626 V 61.799994 h 10.902 v 39.743996 h 1.932 q 2.484,-4.691996 8.142,-8.555996 5.796,-4.002 16.422,-4.002 8.832,0 16.008,4.278 7.314,4.14 11.592,12.005996 4.278,7.728 4.278,18.492 v 1.794 q 0,10.902 -4.416,18.63 -4.278,7.728 -11.592,12.006 -7.176,4.14 -15.87,4.14 z m -2.898,-9.66 q 10.35,0 16.974,-6.624 6.624,-6.762 6.624,-18.768 v -1.242 q 0,-12.006 -6.624,-18.63 -6.624,-6.761996 -16.974,-6.761996 -10.488,0 -17.112,6.761996 -6.624,6.624 -6.624,18.63 v 1.242 q 0,12.006 6.624,18.768 6.762,6.624 17.112,6.624 z m 87.28389,9.66 q -10.212,0 -17.94,-4.278 -7.728,-4.416 -12.006,-12.282 -4.278,-7.866 -4.278,-18.216 v -1.656 q 0,-10.488 4.278,-18.354 4.278,-7.865996 11.868,-12.143996 7.59,-4.416 17.388,-4.416 9.522,0 16.836,4.14 7.314,4.14 11.454,11.729996 4.14,7.452 4.14,17.664 v 4.968 h -54.924 q 0.276,10.902 6.762,17.112 6.624,6.072 16.698,6.072 8.694,0 13.386,-3.864 4.692,-4.002 7.176,-9.66 l 9.384,4.554 q -2.07,4.278 -5.658,8.556 -3.588,4.278 -9.522,7.176 -5.934,2.898 -15.042,2.898 z m -23.046,-41.814 h 43.746 q -0.552,-9.384 -6.486,-14.628 -5.796,-5.243996 -14.904,-5.243996 -9.246,0 -15.18,5.243996 -5.934,5.244 -7.176,14.628 z m 75.8301,39.882 V 90.917994 h 10.626 v 8.28 h 1.932 q 3.312,-8.556 15.318,-8.556 h 8.004 v 9.935996 h -8.694 q -7.452,0 -11.868,4.14 -4.416,4.002 -4.416,12.558 v 41.124 z" style="font-size:138px;font-family:'Space Grotesk';letter-spacing:2;fill:#f2efea" aria-label="ember"/></svg>"""

NAV = (("/", "Blocks"), ("/network", "Network"), ("/supply", "Supply"), ("/richlist", "Rich list"),
       ("/reorgs", "Reorgs"))


def page(title, body, chain, active=None):
    net = {"main": "", "test": "testnet", "regtest": "regtest"}[chain]
    badge = "<span class=tag>%s explorer</span>" % net if net else "<span class=tag>explorer</span>"
    nav = "".join("<a href=%s%s>%s</a>" % (href, " class=on aria-current=page" if href == active else "", name)
                  for href, name in NAV)
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<meta name=color-scheme content=dark><meta name=theme-color content='#14161A'>"
            "<title>%s · Nember %s explorer</title><style>%s</style></head><body>"
            "<header><div class='wrap hi'><a class=brand href=/ aria-label='Nember explorer home'>%s%s</a>"
            "<nav aria-label=Explorer>%s<a href=https://nember.org/ rel=noopener>nember.org ↗</a></nav>"
            "<form action=/search role=search><input name=q aria-label=Search "
            "placeholder='Block height, hash, transaction or address'></form></div></header>"
            "<main class=wrap>%s</main><footer><div class='wrap fi'><div>"
            "<p>Old cards. Warm homes. Nothing wasted.</p>"
            "<p>The explorer itself stores no visitor data: it sets no cookies, "
            "keeps no access log and uses no scripts. Check every number yourself: <a href=/api/supply>/api/supply</a>, "
            "<a href=/api/finders>/api/finders</a>, <a href=/api/network>/api/network</a>, "
            "<a href=/api/richlist>/api/richlist</a>, <a href=/api/reorgs>/api/reorgs</a>.</p>"
            "<p><a href=https://nember.org/ rel=noopener>nember.org</a> · Font: Space Grotesk "
            "(<a href=/static/SpaceGrotesk-OFL.txt>SIL OFL</a>)</p></div>%s</div></footer></body></html>") % (
        esc(title), net, CSS, LOGO, badge, nav, body, LOGO.replace('aria-label="Nember"', 'aria-hidden="true"', 1))


def table(headers, rows, num=(), wide=False, cls=""):
    # The wrapper scrolls sideways on narrow screens, so a table never makes the
    # whole page wider than the phone. wide=True: a list with many columns; on a
    # phone its rows stay on one line instead of breaking every hash.
    classes = "tw" + (" wide" if wide else "") + (" " + cls if cls else "")
    out = ['<div class="%s"><table>' % classes]
    if headers:
        out.append("<thead><tr>%s</tr></thead>" % "".join("<th>%s</th>" % h for h in headers))
    out.append("<tbody>")
    for r in rows:
        out.append("<tr>%s</tr>" % "".join(
            "<td class=num>%s</td>" % c if i in num else "<td>%s</td>" % c for i, c in enumerate(r)))
    out.append("</tbody></table></div>")
    return "".join(out)


def kv(rows, num=()):
    """A two-column table of labels and values, without a header row."""
    return table(None, rows, num=num, cls="kv")


def ago(t):
    s = max(0, int(time.time()) - int(t))
    for unit, n in (("d", 86400), ("h", 3600), ("min", 60)):
        if s >= n:
            return "%d %s ago" % (s // n, unit)
    return "%d s ago" % s


def utc(t):
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(t))


def hashrate(h):
    for unit in ("H/s", "kH/s", "MH/s", "GH/s", "TH/s"):
        if h < 1000:
            break
        h /= 1000.0
    return "%.2f" % h, unit


def speed_class(seconds):
    """Colour bucket for a block time: quick, near the target, slow, very slow."""
    if seconds < TARGET_SPACING / 2:
        return 0
    if seconds <= TARGET_SPACING * 1.5:
        return 1
    if seconds <= TARGET_SPACING * 3:
        return 2
    return 3


SPEED_LEGEND = ("<div class=legend><span><i class=q0></i>under 30 s</span><span><i class=q1></i>30–90 s</span>"
                "<span><i class=q2></i>90–180 s</span><span><i class=q3></i>over 180 s</span>%s</div>")


def parse_iso(text):
    """Seconds since 1970 from the pool's "2026-12-06T10:00:00Z", or None."""
    try:
        return calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return None


ADDRESS_RE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{26,35}")
# Address page: transactions are read from the node in block ranges, so an
# address with millions of transactions cannot exhaust the node's memory.
ADDRESS_WINDOW = 200   # blocks per getaddresstxids call where the index has no transaction counts yet
ADDRESS_WINDOW_TXS = 20000   # at most this many transactions (all addresses) in one call's block range
ADDRESS_WINDOW_MAX = 20000   # and at most this many blocks
ADDRESS_MAX_CALLS = 200      # getaddresstxids calls per lookup; older history is then not searched
BLOCK_TXS_SHOWN = 500        # transactions listed on a block page
BLOCK_CACHE = 16             # block summaries kept
NUMBER_RE = re.compile(r"[0-9]{1,10}")
TXID_RE = re.compile(r"[0-9a-f]{64}")
ADDRESS_LATEST = 50    # transactions shown
ADDRESS_CACHE = 256    # address lookups kept until the next block


class PoolStats:
    """The statistics file of contrib/solo-pool (its --stats-file), read again
    only when the file changes. A missing or broken file means "no pool data":
    the pages then leave the pool part out."""

    STALE = 300         # seconds: older statistics are shown with a warning
    ACTIVE = 600        # seconds: an address with a share this recent is active

    def __init__(self, path, name):
        self.path, self.name = path, name
        self.key, self.data, self.miners = None, None, {}
        self.lock = threading.Lock()

    def get(self):
        try:
            st = os.stat(self.path)
        except OSError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        with self.lock:
            if key != self.key:
                try:
                    with open(self.path, encoding="utf-8") as f:
                        data = json.load(f)
                    if not isinstance(data, dict) or not isinstance(data.get("miners"), list):
                        raise ValueError("not a pool statistics file")
                except (OSError, ValueError):
                    return None
                self.key, self.data = key, data
                self.miners = {m["address"]: m for m in data["miners"] if isinstance(m, dict) and "address" in m}
            return self.data

    def summary(self):
        d = self.get()
        if d is None:
            return None
        now = time.time()
        updated = parse_iso(d.get("updated"))
        age = int(now - updated) if updated else None
        return {"name": self.name, "updated": d.get("updated"), "started": d.get("started"),
                "age_seconds": age, "stale": age is None or age > self.STALE,
                "chain": d.get("chain"), "height": d.get("height"), "connections": d.get("connections"),
                "active_addresses": sum(1 for m in self.miners.values()
                                        if (parse_iso(m.get("last_share")) or 0) >= now - self.ACTIVE),
                "pool_hashrate": d.get("pool_hashrate"), "fee_percent": d.get("fee_percent"),
                "coinbase_tag": d.get("coinbase_tag"), "blocks": (d.get("blocks") or [])[:10]}

    def miner(self, addr):
        """What the pool saw from one payout address since it started."""
        s = self.summary()
        if s is None:
            return None
        m = self.miners.get(addr)
        out = {"address": addr, "updated": s["updated"], "started": s["started"], "stale": s["stale"]}
        if m is None:
            out["active"] = False
            return out
        last = parse_iso(m.get("last_share"))
        out.update({"active": bool(last and last >= time.time() - self.ACTIVE),
                    "workers": list(m.get("workers") or [])[:100], "hashrate": m.get("hashrate", 0),
                    "shares": m.get("shares", 0), "invalid_shares": m.get("invalid_shares", 0),
                    "blocks": m.get("blocks", 0), "last_share": m.get("last_share")})
        return out


class Explorer:
    def __init__(self, rpc, index, chain, pool=None):
        self.rpc, self.index, self.chain, self.pool = rpc, index, chain, pool
        self.peer_cache = None
        self.addr_lock = threading.Lock()
        self.addr_cache = collections.OrderedDict()  # (address, tip height) -> address_info()
        self.block_lock = threading.Lock()
        self.block_cache = collections.OrderedDict()  # block hash -> block_summary()

    def supply_box(self):
        s = self.index.supply()
        if s["ok"]:
            head = "<div class=ok><b>Supply check passed.</b> "
        else:
            head = "<div class=bad><b>WARNING: more coins exist than the reward schedule allows.</b> "
        return (head + "At block %d the node's coins total <b class=mono>%s NEMB</b>; the schedule allows at most "
                "<b class=mono>%s NEMB</b> (difference %s). <a href=/supply>How this is checked</a></div>"
                % (s["height"], s["utxo_total"], s["scheduled_max"], s["difference"]))

    def recent_times(self, n):
        """The latest n blocks, oldest first, each with the seconds since the block before it."""
        rows = self.index.query("SELECT height, hash, time FROM blocks ORDER BY height DESC LIMIT ?", (n + 1,))[::-1]
        return [(h, hsh, t, t - rows[i - 1][2]) for i, (h, hsh, t) in enumerate(rows) if i > 0]

    def kpis(self, info, mining, times, finders):
        s = self.index.supply()
        tip = self.index.query("SELECT time FROM blocks ORDER BY height DESC LIMIT 1")
        tiles = []

        def tile(key, value, sub, cls=""):
            tiles.append("<div class='kpi%s'><span class=k>%s</span><span class=v>%s</span><span class=s>%s</span></div>"
                         % (cls, key, value, sub))

        tile("Height", info["blocks"], "last block %s" % ago(tip[0][0]) if tip else "indexing…")
        last50 = times[-50:]
        if last50:
            avg = sum(x[3] for x in last50) / float(len(last50))
            diff = 100.0 * (avg - TARGET_SPACING) / TARGET_SPACING
            trend = "<span class=%s>%+.0f %%</span>" % ("up" if diff > 0 else "down", diff) if abs(diff) >= 1 else "on target"
            tile("Average block time", "%.0f<small>s</small>" % avg,
                 "last %d blocks · target %d s · %s" % (len(last50), TARGET_SPACING, trend))
        else:
            tile("Average block time", "–", "target %d s" % TARGET_SPACING)
        rate, unit = hashrate(float(mining.get("networkhashps", 0)))
        tile("Network hashrate", "%s<small>%s</small>" % (rate, unit), "estimate from recent blocks")
        conns = self.rpc("getconnectioncount")
        tile("Difficulty", "%.6g" % float(info["difficulty"]),
             "this node has %d connection%s" % (conns, "" if conns == 1 else "s"))
        tile("Block finders", len(finders["finders"]), "different payout addresses in the last %d blocks" % finders["blocks"])
        if s["ok"]:
            tile("Coins in existence", esc(s["utxo_total"]),
                 "<span class=dot></span>Supply check passed: the schedule allows %s. <a href=/supply>How</a>"
                 % esc(s["scheduled_max"]), " good wide2")
        else:
            tile("Coins in existence", esc(s["utxo_total"]),
                 "<span class=dot></span>WARNING: the schedule allows only %s. <a href=/supply>Details</a>"
                 % esc(s["scheduled_max"]), " badk wide2")
        return "<div class=kpis>%s</div>" % "".join(tiles)

    def ribbon(self, times):
        cells = "".join(
            "<a class=q%d href=/block/%d title='Block %d · %d s after the block before · %s' "
            "aria-label='Block %d, %d seconds'></a>" % (speed_class(dt), h, h, dt, utc(t), h, dt)
            for h, _, t, dt in times)
        return ("<section class=sec><div class=sh><h2>Last %d blocks</h2><p>Each square is a block, newest on the "
                "right, coloured by the time since the block before it.</p></div><div class=card>"
                "<div class=ribbon>%s</div>%s</div></section>" % (len(times), cells, SPEED_LEGEND % ""))

    def chart(self, times):
        if not times:
            return ""
        top = max(TARGET_SPACING * 2, min(TARGET_SPACING * 6, max(max(0, x[3]) for x in times)))
        top = -(-top // TARGET_SPACING) * TARGET_SPACING  # round up to a whole minute
        n, w, hgt = len(times), 10, 100.0
        y = lambda v: hgt - hgt * min(max(v, 0), top) / top  # noqa: E731
        parts = ["<svg viewBox='0 0 %d %d' preserveAspectRatio=none role=img aria-label='Block times of the last %d "
                 "blocks'>" % (n * w, hgt, n)]
        labels = []
        for v in range(0, top + 1, TARGET_SPACING):
            parts.append("<line class=grid x1='0' x2='%d' y1='%.2f' y2='%.2f' vector-effect='non-scaling-stroke'/>" % (n * w, y(v), y(v)))
            labels.append("<span class=y style='top:%.2f%%'>%d s</span>" % (y(v), v))
        for i, (h, _, t, dt) in enumerate(times):
            top_y = y(dt)
            parts.append("<a href=/block/%d><title>Block %d: %d s after the block before (%s)</title>"
                         "<rect class='f%d' x='%d' y='%.2f' width='%d' height='%.2f' rx='1'/></a>"
                         % (h, h, dt, utc(t), speed_class(dt), i * w + 1, min(top_y, hgt - 0.8), w - 2,
                            max(hgt - top_y, 0.8)))
        parts.append("<line class='target' x1='0' x2='%d' y1='%.2f' y2='%.2f' stroke-width='2' stroke-dasharray='6 5' "
                     "vector-effect='non-scaling-stroke'/></svg>" % (n * w, y(TARGET_SPACING), y(TARGET_SPACING)))
        return ("<section class=sec><div class=sh><h2>Block times</h2><p>Seconds between blocks; the dashed line is "
                "the %d s target. Difficulty adjusts every block to keep the average near it.</p></div>"
                "<div class=card><div class=chart>%s%s</div><div class=xl><span>block %d</span><span>block %d</span>"
                "</div>%s</div></section>" % (TARGET_SPACING, "".join(labels), "".join(parts), times[0][0],
                                              times[-1][0], SPEED_LEGEND % "<span><i class=tg></i>60 s target</span>"))

    def finder_bars(self, f, limit=12):
        rows = []
        for x in f["finders"][:limit]:
            name = link("address", x["finder"]) if x["finder"] != "?" else "unknown address"
            if x["tag"]:
                name += " <span class=pool>%s</span>" % esc(x["tag"])
            rows.append("<div class=share><span class=n>%s</span><span class=c>%d blocks · %.1f %%</span>"
                        "<div class=track><div class=fill style='width:%.1f%%'></div></div></div>"
                        % (name, x["blocks"], x["percent"], x["percent"]))
        rest = f["finders"][limit:]
        if rest:
            rows.append("<p>and %d more addresses with %d blocks together</p>"
                        % (len(rest), sum(x["blocks"] for x in rest)))
        return ("<section class=sec><div class=sh><h2>Who finds blocks</h2><p>Last %d blocks, by payout address. "
                "A pool that pays to its own address counts once. <a href=/network>More on the network page</a>"
                "</p></div><div class='card shares'>%s</div></section>"
                % (f["blocks"], "".join(rows) or "<p>No blocks yet.</p>"))

    def home(self):
        info = self.rpc("getblockchaininfo")
        mining = self.rpc("getmininginfo")
        net = {"main": "", "test": "testnet", "regtest": "regtest"}[self.chain]
        parts = ["<p class=eyebrow>Nember Network%s</p>" % (" · " + net if net else ""),
                 "<h1>Block explorer</h1><p class=lead>Read straight from a Nember node. Every block, every coin, "
                 "and every number on this page can be checked on your own node.</p>"]
        if not self.index.supply()["ok"]:
            parts.append(self.supply_box())
        deep = [r for r in self.index.reorgs() if r["deep"]]
        if deep:
            r = deep[0]
            parts.append("<div class=warn><b>Deep chain reorganisation seen</b>: %d blocks replaced above height %d, %s. "
                         "<a href=/reorgs>All reorganisations</a></div>" % (r["depth"], r["fork_height"], ago(r["seen"])))
        times = self.recent_times(100)
        f = self.index.payees()
        parts.append(self.kpis(info, mining, times, f))
        if times:
            parts.append(self.ribbon(times[-50:]))
        rows = self.index.query("SELECT height, hash, time, ntx, reward, payee, tag FROM blocks "
                                "ORDER BY height DESC LIMIT 25")
        parts.append("<section class=sec><div class=sh><h2>Latest blocks</h2></div>")
        parts.append(table(["Height", "Hash", "Age", "Tx", "Reward (NEMB)", "Found by"], [
            [link("block", r[0], r[0]), link("block", r[1], r[1][:20] + "…"), ago(r[2]), r[3], fmt(r[4]),
             esc(r[6]) + (" " if r[6] else "") + (link("address", r[5]) if r[5] else "")] for r in rows], num=(4,), wide=True))
        parts.append("</section>")
        parts.append(self.chart(times))
        parts.append(self.finder_bars(f))
        parts.append("<p class=sec><a href=/reorgs>Chain reorganisations seen by this explorer</a></p>")
        return page("Blocks", "".join(parts), self.chain, "/")

    def peers(self):
        """Software versions this node's peers report: counts only. Peer addresses are never kept."""
        now = time.time()
        if self.peer_cache and now - self.peer_cache[0] < 60:
            return self.peer_cache[1]
        versions, inbound, info = collections.Counter(), 0, self.rpc("getpeerinfo")
        for p in info:
            versions[str(p.get("subver", ""))[:60] or "(none)"] += 1
            inbound += 1 if p.get("inbound") else 0
        r = {"total": len(info), "inbound": inbound, "outbound": len(info) - inbound,
             "versions": [{"version": v, "connections": n}
                          for v, n in sorted(versions.items(), key=lambda kv: (-kv[1], kv[0]))]}
        self.peer_cache = (now, r)
        return r

    def network_data(self):
        windows = []
        for last, about in NETWORK_WINDOWS:
            c = self.index.concentration(last)
            c["window"], c["about"] = last, about
            windows.append(c)
        warnings = []
        for w in windows:
            warnings += [x for x in w["warnings"] if x not in warnings]
        return {"windows": windows, "days": self.index.daily(), "peers": self.peers(), "warnings": warnings,
                "tags": dict(KNOWN_TAGS, **SHARED_TAGS)}

    def tag_name(self, tag):
        if not tag:
            return "no tag", "solo miners and pools that write no tag"
        if tag in KNOWN_TAGS:
            return tag, KNOWN_TAGS[tag]
        if tag in SHARED_TAGS:
            return tag, SHARED_TAGS[tag]
        return tag, "another pool or miner"

    def network(self):
        d = self.network_data()
        parts = ["<p class=eyebrow>Decentralisation</p><h1>Who makes the blocks</h1>"
                 "<p class=lead>How spread out block production is. On a healthy network no single pool or address "
                 "finds more than half of the blocks. Everything here is read from the chain and from this node's "
                 "peers; check it on your own node.</p>"]
        for x in d["warnings"]:
            parts.append("<div class=warn><b>More than half.</b> %s.</div>" % esc(x))
        for w in d["windows"]:
            if w["blocks"] < w["window"]:
                head = "All %d blocks" % w["blocks"]
            else:
                head = "Last %d blocks (%s)" % (w["window"], w["about"])
            bars = []
            for b in w["builders"]:
                name, note = self.tag_name(b["tag"])
                bars.append("<div class=share><span class=n><span class=pool>%s</span></span>"
                            "<span class=c>%d blocks · %.1f %%</span><span class=note>%s</span>"
                            "<div class=track><div class=fill style='width:%.1f%%'></div></div></div>"
                            % (esc(name), b["blocks"], b["percent"], esc(note), b["percent"]))
            a = w["addresses"]
            top = "<br>".join("<span class=nw>%s %.1f %%</span>" % (link("address", t["address"], t["address"][:10] + "…")
                                            if t["address"] != "?" else "unknown", t["percent"]) for t in a["top"])
            parts.append(
                "<section class=sec><div class=sh><h2>%s</h2><p>Who built the blocks, by the tag in the coinbase."
                "</p></div><div class='card shares'>%s</div><div class=gap>%s</div></section>"
                % (head, "".join(bars) or "<p>No blocks yet.</p>", kv([
                    ["Payout addresses that got a block", a["count"]],
                    ["Fewest addresses that together got more than half", a["majority"]],
                    ["Largest address", "%.1f %%" % a["top1_percent"]],
                    ["Three largest addresses", "%.1f %%" % a["top3_percent"]],
                    ["Largest five", top or "–"]], num=(1,))))
        rows = []
        today = time.strftime("%Y-%m-%d", time.gmtime())
        for day in reversed(d["days"]):
            rate, unit = hashrate(day["networkhashps"])
            rows.append([day["date"] + (" (so far)" if day["date"] == today else ""), day["blocks"],
                         "%.0f s" % day["average_block_time"] if day["average_block_time"] is not None else "–",
                         "%s %s" % (rate, unit)])
        parts.append("<section class=sec><div class=sh><h2>Blocks per day</h2><p>UTC days, newest first. The "
                     "target is %d blocks a day, one every %d s. Hashrate: the node's estimate from that day's "
                     "blocks.</p></div>%s</section>"
                     % (86400 // TARGET_SPACING, TARGET_SPACING,
                        table(["Day", "Blocks", "Average block time", "Hashrate"], rows, num=(1, 2, 3))))
        pr = d["peers"]
        parts.append("<section class=sec><div class=sh><h2>Node versions</h2><p>What the %d peers of this node "
                     "report (%d connected to it, %d it connected to). Nodes that are not connected to this one are "
                     "not counted. No addresses are shown or stored.</p></div>%s</section>"
                     % (pr["total"], pr["inbound"], pr["outbound"],
                        table(["Version", "Connections"], [[esc(v["version"]), v["connections"]]
                                                           for v in pr["versions"]], num=(1,))))
        parts.append("<section class=sec><h2>What these numbers can and cannot show</h2>"
                     "<p>A coinbase tag is what the block's builder writes about itself. A pool could leave it out "
                     "or copy another one, but that only hides its share; it cannot make another pool look "
                     "bigger. Blocks built before a pool set its own tag carry the shared default tag.</p>"
                     "<p>Solo pools pay each miner directly, so payout addresses count miners, not pools. A pool "
                     "that pays to its own address shows up as one address.</p>"
                     "<p>As JSON: <a href=/api/network>/api/network</a>.</p></section>")
        return page("Network", "".join(parts), self.chain, "/network")

    def supply(self):
        s = self.index.supply()
        p = CHAINS[self.chain]
        body = ("<p class=eyebrow>Honesty check</p><h1>Supply check</h1>" + self.supply_box() +
                kv([
                    ["Coins that exist now (node: <span class=mono>gettxoutsetinfo</span> total_amount)", s["utxo_total"]],
                    ["Most the reward schedule allows for blocks 1–%d" % s["height"], s["scheduled_max"]],
                    ["Difference (must be 0 or negative)", s["difference"]],
                    ["Reward of the next block", s["next_block_reward"]]], num=(1,)) +
                "<section class=sec><h2>The schedule</h2><p>Block reward: 25 NEMB, halved every %d blocks, never "
                "below 1 NEMB. Slow start: during the first %d blocks the reward grows linearly from 0, block h gets "
                "<span class=mono>floor(25 NEMB × h / %d)</span>. The genesis block's output cannot be spent and is "
                "not counted. Same rule as <span class=mono>GetBlockSubsidy()</span> in "
                "<span class=mono>src/validation.cpp</span>.</p>"
                "<p>The coins that exist can be fewer than the schedule allows: a miner may claim less than the "
                "full reward, and coins sent to unspendable outputs are burnt. They can never be more: every node "
                "rejects a block whose coinbase pays more than the reward plus fees.</p>"
                "<p>Check it yourself on your own node: <span class=mono>nember-cli gettxoutsetinfo</span>, "
                "or as JSON: <a href=/api/supply>/api/supply</a>. The same total as a plain number, for coin "
                "trackers: <a href=/api/supply/circulating>/api/supply/circulating</a> and "
                "<a href=/api/supply/total>/api/supply/total</a> (equal, because nothing is reserved or "
                "locked).</p></section>") % (
                    p["halving"], p["slow_start"], p["slow_start"] or 1)
        return page("Supply", body, self.chain, "/supply")

    def reorgs(self):
        rows = self.index.reorgs()
        body = ("<p class=eyebrow>Chain history</p><h1>Chain reorganisations</h1><p class=lead>Seen by this explorer "
                "since it started indexing. Short ones (1–2 blocks) happen when two miners find a block at almost the "
                "same time. %d or more blocks is shown as a warning. Nodes refuse reorganisations deeper than 60 "
                "blocks.</p>" % self.index.warn_depth)
        body += table(["When", "Fork height", "Blocks replaced", "Old tip", "New tip"], [
            [ago(r["seen"]), r["fork_height"], ("<b>%d</b>" if r["deep"] else "%d") % r["depth"],
             esc(r["old_tip"][:20]) + "…", link("block", r["new_tip"], r["new_tip"][:20] + "…")] for r in rows], wide=True) \
            if rows else "<div class=ok>None seen.</div>"
        return page("Reorganisations", body, self.chain, "/reorgs")

    def block_hash(self, ident):
        if NUMBER_RE.fullmatch(ident):
            return self.rpc("getblockhash", int(ident))
        return ident

    def block_summary(self, block_hash):
        """What the block page and /api/block show, kept for the last BLOCK_CACHE blocks.
        A full getblock of a big block is tens of MB of JSON, so it is read once,
        not on every visit. Confirmations and the next block come from the header."""
        with self.block_lock:
            if block_hash in self.block_cache:
                self.block_cache.move_to_end(block_hash)
                return self.block_cache[block_hash]
            b = self.rpc("getblock", block_hash, 2)
            tag, payee, value = coinbase_info(b)
            rows = []
            for t in b["tx"][:BLOCK_TXS_SHOWN]:
                rows.append((t["txid"], "coinbase" in t["vin"][0], len(t["vin"]), len(t["vout"]),
                             sum(to_favils(o["value"]) for o in t["vout"])))
            info = {"height": b["height"], "hash": b["hash"], "time": b["time"], "difficulty": b["difficulty"],
                    "size": b["size"], "tag": tag, "payee": payee, "value": value,
                    "txids": [t["txid"] for t in b["tx"]], "rows": rows}
            self.block_cache[block_hash] = info
            while len(self.block_cache) > BLOCK_CACHE:
                self.block_cache.popitem(last=False)
            return info

    def block(self, ident):
        block_hash = self.block_hash(ident)
        b = dict(self.rpc("getblockheader", block_hash))     # confirmations and next block change
        s = self.block_summary(block_hash)
        tag, payee, value = s["tag"], s["payee"], s["value"]
        b.update(size=s["size"])
        rows = [["Height", b["height"]], ["Hash", "<span class=mono>%s</span>" % esc(b["hash"])],
                ["Time", "%s (%s)" % (utc(b["time"]), ago(b["time"]))],
                ["Confirmations", b["confirmations"]], ["Difficulty", "%.6g" % float(b["difficulty"])],
                ["Size", "%d bytes" % b["size"]], ["Coinbase tag", esc(tag) or "–"],
                ["Paid to miner", "%s NEMB%s" % (fmt(value), (" to " + link("address", payee)) if payee else "")]]
        if "previousblockhash" in b:
            rows.append(["Previous", link("block", b["previousblockhash"])])
        if "nextblockhash" in b:
            rows.append(["Next", link("block", b["nextblockhash"])])
        pager = []
        if "previousblockhash" in b:
            pager.append("<a class=btn href=/block/%d>← Block %d</a>" % (b["height"] - 1, b["height"] - 1))
        if "nextblockhash" in b:
            pager.append("<a class=btn href=/block/%d>Block %d →</a>" % (b["height"] + 1, b["height"] + 1))
        body = ("<p class=eyebrow>Block</p><h1>Block %d</h1><div class=pager>%s</div>" % (b["height"], "".join(pager))
                + kv(rows))
        ntx = len(s["txids"])
        more = ("<p class=tip>The first %d of %d transactions are shown; all txids: "
                "<a href=/api/block/%s>/api/block/%s</a>.</p>" % (BLOCK_TXS_SHOWN, ntx, esc(b["hash"]), esc(b["hash"]))
                if ntx > BLOCK_TXS_SHOWN else "")
        body += ("<section class=sec><div class=sh><h2>Transactions (%d)</h2></div>" % ntx +
                 self.tx_list(s["rows"]) + more + "</section>")
        return page("Block %d" % b["height"], body, self.chain, "/")

    def tx_list(self, summary_rows):
        rows = [[link("tx", txid), "coinbase" if coinbase else nin, nout, fmt(out)]
                for txid, coinbase, nin, nout, out in summary_rows]
        return table(["Transaction", "Inputs", "Outputs", "Output total (NEMB)"], rows, num=(3,), wide=True)

    def tx_data(self, txid):
        """A transaction as JSON: inputs with the address and value they spend, outputs, fee."""
        txid = txid.lower()
        if not TXID_RE.fullmatch(txid):
            return None
        t = self.rpc("getrawtransaction", txid, 1)
        vin, vin_total, coinbase = [], 0, False
        for i in t["vin"]:
            if "coinbase" in i:
                coinbase = True
                vin.append({"coinbase": i["coinbase"]})
            else:
                vin.append({"txid": i["txid"], "vout": i["vout"], "address": i.get("address"),
                            "value": fmt(i["valueSat"]) if "valueSat" in i else None})
                vin_total = None if vin_total is None or "valueSat" not in i else vin_total + i["valueSat"]
        vout, vout_total = [], 0
        for o in t["vout"]:
            spk = o.get("scriptPubKey", {})
            value = to_favils(o["value"])
            vout_total += value
            out = {"n": o["n"], "value": fmt(value), "type": spk.get("type", ""), "addresses": spk.get("addresses") or []}
            if "spentTxId" in o:   # with -spentindex
                out["spent_by"] = {"txid": o["spentTxId"], "input": o["spentIndex"], "height": o.get("spentHeight")}
            vout.append(out)
        height = t.get("height")
        if height is None and t.get("blockhash"):
            height = self.rpc("getblockheader", t["blockhash"])["height"]
        return {"txid": t["txid"], "size": t["size"], "locktime": t.get("locktime"),
                "blockhash": t.get("blockhash"), "height": height, "confirmations": t.get("confirmations", 0),
                "time": t.get("blocktime", t.get("time")), "coinbase": coinbase, "vin": vin, "vout": vout,
                "fee": None if coinbase or vin_total is None else fmt(vin_total - vout_total)}

    def tx(self, txid):
        t = self.rpc("getrawtransaction", txid, 1)
        fee = None
        if all("valueSat" in i for i in t["vin"]) and not any("coinbase" in i for i in t["vin"]):
            fee = sum(i["valueSat"] for i in t["vin"]) - sum(to_favils(o["value"]) for o in t["vout"])
        ins = []
        for i in t["vin"]:
            if "coinbase" in i:
                ins.append(["coinbase (new coins)", ""])
            else:
                src = "%s:%d" % (i["txid"], i["vout"])
                ins.append([link("tx", i["txid"], src[:24] + "…"),
                            (link("address", i["address"]) + " " + fmt(i["valueSat"])) if "address" in i else ""])
        outs = []
        for n, o in enumerate(t["vout"]):
            addrs = o.get("scriptPubKey", {}).get("addresses") or []
            outs.append([n, " ".join(link("address", a) for a in addrs) or esc(o["scriptPubKey"].get("type", "")),
                         fmt(to_favils(o["value"]))])
        rows = [["Txid", "<span class=mono>%s</span>" % esc(t["txid"])],
                ["Block", link("block", t["blockhash"]) if "blockhash" in t else "not yet in a block (mempool)"],
                ["Confirmations", t.get("confirmations", 0)], ["Size", "%d bytes" % t["size"]]]
        if fee is not None:
            rows.append(["Fee", fmt(fee) + " NEMB"])
        body = ("<p class=eyebrow>Transaction</p><h1>Transaction</h1>" + kv(rows) +
                "<section class=sec><div class=sh><h2>Inputs</h2></div>" + table(["Spends", "From"], ins) +
                "</section><section class=sec><div class=sh><h2>Outputs</h2></div>" +
                table(["#", "To", "NEMB"], outs, num=(2,)) + "</section>"
                "<p class=tip>As JSON: <a href=/api/tx/%s>/api/tx/%s</a></p>" % (esc(t["txid"]), esc(t["txid"][:16]) + "…"))
        return page("Transaction", body, self.chain)

    def richlist(self):
        r = self.index.richlist()
        head = ("<p class=eyebrow>Addresses</p><h1>Rich list</h1><p class=lead>The %d addresses with the largest "
                "unspent balance. One person can use many addresses, and one address can belong to a pool or a "
                "service that holds coins for many people, so this is a list of addresses, not of people.</p>"
                % RICHLIST_SIZE)
        if r["status"] != "ready":
            body = head + ("<div class=warn><b>Still being built.</b> The explorer reads every block once to "
                           "collect the unspent outputs: %d of %d blocks done (%.1f %%). Come back later.</div>"
                           % (r["indexed_height"], r["height"], r["percent_done"]))
            return page("Rich list", body, self.chain, "/richlist")
        c = r["check"]
        if c and c["match"]:
            box = ("<div class=ok><b>Totals match.</b> The outputs counted here add up to %s NEMB, the same as the "
                   "node's <span class=mono>gettxoutsetinfo</span> at block %d.</div>" % (c["explorer_total"], c["height"]))
        elif c:
            box = ("<div class=warn><b>Totals differ.</b> Explorer %s NEMB, node %s NEMB at block %d. The list may "
                   "be wrong until this is fixed.</div>" % (c["explorer_total"], c["gettxoutsetinfo_total"], c["height"]))
        else:
            box = "<div class=tip>A new block arrived; the totals are compared again on the next load.</div>"
        rows = [[t["rank"], link("address", t["address"]), t["balance"], "%.2f %%" % t["percent"],
                 t["blocks_found"] or ""] for t in r["top"]]
        body = (head + box + kv([["Addresses with a balance", r["addresses_with_balance"]],
                                 ["Coins in outputs without a single address", r["without_address"] + " NEMB"],
                                 ["Height", r["height"]]], num=(1,)) +
                "<section class=sec>" + table(["#", "Address", "NEMB", "Share", "Blocks found"], rows,
                                              num=(0, 2, 3, 4), wide=True) +
                "<p class=tip>Blocks found: blocks whose reward went to the address, as on the front page. "
                "As JSON: <a href=/api/richlist>/api/richlist</a>.</p></section>")
        return page("Rich list", body, self.chain, "/richlist")

    def address_info(self, addr):
        """Balance and latest transactions of an address, without its whole history.

        getaddressbalance and an open-ended getaddresstxids make the node load
        every index entry of the address into memory at once. For an address
        with millions of transactions that takes gigabytes and can get the node
        killed for lack of memory. So the balance comes from the address's
        unspent outputs, and the transactions from block ranges of
        block ranges, newest first, until ADDRESS_LATEST are found. A range holds
        at most ADDRESS_WINDOW_TXS transactions by the index's counts (a few
        spam blocks, or thousands of quiet ones), and at most ADDRESS_MAX_CALLS
        ranges are read. One lookup runs at a time and the answer is kept until
        the next block.
        Raises RuntimeError when the node has no address index.
        """
        tip = self.rpc("getblockcount")
        with self.addr_lock:
            key = (addr, tip)
            if key in self.addr_cache:
                self.addr_cache.move_to_end(key)
                return self.addr_cache[key]
            utxos = self.rpc("getaddressutxos", {"addresses": [addr]})
            txids, end, calls = [], tip, 0
            while end >= 1 and len(txids) < ADDRESS_LATEST and calls < ADDRESS_MAX_CALLS:
                start = self.window_start(end)
                found = self.rpc("getaddresstxids", {"addresses": [addr], "start": start, "end": end})
                txids.extend(reversed(found))  # the node lists them oldest first
                end = start - 1
                calls += 1
            info = {"balance": sum(u["satoshis"] for u in utxos), "unspent": len(utxos),
                    "txids": txids[:ADDRESS_LATEST], "more": len(txids) > ADDRESS_LATEST or end >= 1}
            self.addr_cache[key] = info
            while len(self.addr_cache) > ADDRESS_CACHE:
                self.addr_cache.popitem(last=False)
            return info

    def window_start(self, end):
        """Lowest height of a block range ending at `end` that holds at most
        ADDRESS_WINDOW_TXS transactions (at least one block)."""
        lowest = max(1, end - ADDRESS_WINDOW_MAX + 1)
        total, start, expected = 0, end, end
        while expected >= lowest:
            # in steps of 1000 rows, so a range of a few big blocks reads only a few rows
            rows = self.index.query("SELECT height, ntx FROM blocks WHERE height<=? AND height>=? "
                                    "ORDER BY height DESC LIMIT 1000", (expected, lowest))
            if not rows or rows[0][0] != expected:
                if expected == end:
                    return max(1, end - ADDRESS_WINDOW + 1)     # index not there yet: fixed range
                return start
            for height, ntx in rows:
                if height != expected or (total + ntx > ADDRESS_WINDOW_TXS and height != end):
                    return start
                total += ntx
                start, expected = height, height - 1
        return start

    def address(self, addr):
        v = self.rpc("validateaddress", addr)
        if not v.get("isvalid"):
            return None
        try:
            info = self.address_info(addr)
        except RuntimeError:
            body = ("<p class=eyebrow>Address</p><h1>Address</h1><p class=idline>%s</p><div class=warn>This node has "
                    "no address index (<span class=mono>addressindex=1</span>), so balances cannot be shown.</div>"
                    % esc(addr)) + self.pool_box(addr)
            return page("Address", body, self.chain)
        mined = self.index.query("SELECT COUNT(*) FROM blocks WHERE payee=?", (addr,))[0][0]
        rows = [["Balance", fmt(info["balance"]) + " NEMB"], ["Unspent outputs", info["unspent"]],
                ["Blocks found", mined]]
        more = ("<p class=tip>The latest %d transactions are shown.</p>" % ADDRESS_LATEST) if info["more"] else ""
        body = ("<p class=eyebrow>Address</p><h1>Address</h1><p class=idline>%s</p>" % esc(addr) + kv(rows, num=(1,)) +
                self.pool_box(addr) +
                "<section class=sec><div class=sh><h2>Latest transactions</h2></div>" +
                table(["Transaction"], [[link("tx", t)] for t in info["txids"]]) + more + "</section>")
        return page("Address", body, self.chain)

    def pool_box(self, addr):
        """The address page's pool section: what the pool sees from this address."""
        m = self.pool.miner(addr) if self.pool else None
        if m is None:
            return ""
        name = esc(self.pool.name)
        since = parse_iso(m["started"])
        since_text = " since the pool last started (%s)" % utc(since) if since else ""
        updated = parse_iso(m["updated"])
        parts = ["<section class=sec><div class=sh><h2>On %s</h2><p>What the pool sees from this address.</p></div>"
                 % name]
        if m["stale"]:
            parts.append("<div class=warn>The pool's statistics are %s old: the pool may be restarting, or it has "
                         "stopped. The numbers below may be out of date.</div>"
                         % (ago(updated)[:-4] if updated else "of unknown age"))
        if "workers" not in m:
            parts.append("<div class=card><p class=nomargin>No shares from this address%s.</p><p class=tip>Mining on "
                         "%s? Check that your miner shows <b>accepted</b> shares, and that the user name is this "
                         "address, or this address, a dot and a rig name: <span class=mono>%s.rig1</span>.</p></div>"
                         % (since_text, name, esc(addr)))
        else:
            value, unit = hashrate(m["hashrate"])
            last = parse_iso(m["last_share"])
            workers = m["workers"]
            shown = ", ".join(esc(w) for w in workers[:20]) + (" and %d more" % (len(workers) - 20) if len(workers) > 20 else "")
            rows = [["Hashrate", "%s %s" % (value, unit) + ("" if m["active"] else " (no shares in the last 10 min)")],
                    ["Last share", "%s, %s" % (ago(last), utc(last)) if last else "none yet"],
                    ["Workers", "<span class=mono>%s</span>" % shown],
                    ["Shares", "%d accepted, %d rejected" % (m["shares"], m["invalid_shares"])],
                    ["Blocks found through the pool", m["blocks"]]]
            parts.append(kv(rows))
            parts.append("<p class=tip>Hashrate is the pool's estimate from accepted shares over the last 10 minutes. "
                         "Counted%s; updated %s. The pool keeps no IP addresses. As JSON: "
                         "<a href=/api/pool/%s>/api/pool/%s</a>.</p>"
                         % (since_text, ago(updated) if updated else "at an unknown time", esc(addr), esc(addr)))
        parts.append("</section>")
        return "".join(parts)

    def search(self, q):
        q = q.strip()
        if NUMBER_RE.fullmatch(q):
            return "/block/" + q
        if re.fullmatch(r"[0-9a-fA-F]{64}", q):
            try:
                self.rpc("getblockheader", q)
                return "/block/" + q
            except RuntimeError:
                return "/tx/" + q
        if self.rpc("validateaddress", q).get("isvalid"):
            return "/address/" + q
        return None

    def api(self, what, arg):
        if what == "supply":
            return self.index.supply()
        if what == "finders":
            return self.index.finders()
        if what == "reorgs":
            return self.index.reorgs()
        if what == "network":
            return self.network_data()
        if what == "block":
            s = self.block_summary(self.block_hash(arg))
            return {"height": s["height"], "hash": s["hash"], "time": s["time"], "tx": s["txids"],
                    "coinbase_tag": s["tag"], "payee": s["payee"], "paid_to_miner": fmt(s["value"])}
        if what == "mined":
            return self.mined(arg)
        if what == "pool":
            if not self.pool:
                return None
            if not arg:
                return self.pool.summary()
            return self.pool.miner(arg) if ADDRESS_RE.fullmatch(arg) else None
        if what == "address":
            return {"address": arg, "balance": fmt(self.address_info(arg)["balance"])}
        if what == "status":
            return self.status()
        if what == "tx":
            return self.tx_data(arg)
        if what == "richlist":
            return self.index.richlist()
        if what == "recent":
            n = min(max(int(arg) if NUMBER_RE.fullmatch(arg) else 10, 1), 50)
            return [{"height": r[0], "hash": r[1], "time": r[2], "coinbase_tag": r[3], "payee": r[4]}
                    for r in self.index.query("SELECT height, hash, time, tag, payee FROM blocks "
                                              "ORDER BY height DESC LIMIT ?", (n,))]
        return None

    def mined(self, addr):
        """Blocks whose coinbase paid this address: count, first and last."""
        if not ADDRESS_RE.fullmatch(addr):
            return None
        count, first, last = self.index.query(
            "SELECT COUNT(*), MIN(height), MAX(height) FROM blocks WHERE payee=? AND height>0", (addr,))[0]
        return {"address": addr, "blocks": count, "first_height": first, "last_height": last}

    def status(self):
        """One call with everything a status display or monitoring tool needs."""
        info = self.rpc("getblockchaininfo")
        mining = self.rpc("getmininginfo")
        best = self.rpc("getblockheader", info["bestblockhash"])
        s = self.index.supply()
        return {"chain": self.chain, "height": info["blocks"], "bestblock": info["bestblockhash"],
                "time": best["time"], "difficulty": float(info["difficulty"]),
                "networkhashps": float(mining.get("networkhashps", 0)),
                "connections": self.rpc("getconnectioncount"),
                "supply_ok": s["ok"], "next_block_reward": s["next_block_reward"]}


# Pages about one block, transaction or address: there are hundreds of thousands
# of them and a crawler asks for them all. Only this many are built at a time, so
# the front page, /api/status and /api/supply still answer under such load.
# Address lookups run one after another (see address_info), so they have their
# own few places and cannot fill those of the block and transaction pages.
ITEM_SLOTS = {"block": 8, "address": 3}
ITEM_PAGES = {"block": "block", "tx": "block", "search": "block", "address": "address"}
ITEM_WAIT = 2        # seconds a request waits for a slot before it gets a 503
RETRY_AFTER = 30     # seconds a refused client is asked to wait
MAX_CONNECTIONS = 256
OPEN_FILES = 65536   # wanted limit of open files (often 1024 by default)

ROBOTS = """User-agent: *
Disallow: /address/
Disallow: /tx/
Disallow: /api/
Disallow: /search
"""


def item_group(parts):
    """Which ITEM_SLOTS a path needs, or None for the pages that are always answered."""
    if parts[:1] == ["api"]:
        parts = parts[1:]
    return ITEM_PAGES.get(parts[0]) if parts else None


class WebServer(ThreadingHTTPServer):
    """One thread per connection, up to MAX_CONNECTIONS; the rest get a short 503 at once."""
    request_queue_size = 128
    BUSY = ("HTTP/1.0 503 Service Unavailable\r\nRetry-After: %d\r\nContent-Type: text/plain; charset=utf-8\r\n"
            "Content-Length: 5\r\nConnection: close\r\n\r\nbusy\n" % RETRY_AFTER).encode()

    def __init__(self, *args):
        self.connections = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(*args)

    def process_request(self, request, client_address):
        if not self.connections.acquire(blocking=False):
            try:
                request.setblocking(False)
                try:
                    request.recv(65536)   # closing with unread data would reset the connection and lose the reply
                except BlockingIOError:
                    pass
                request.send(self.BUSY)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:   # no thread was started, so nothing else gives the slot back
            self.connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.connections.release()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):   # visitor left: not an error
            super().handle_error(request, client_address)


def raise_open_files():
    """Raise the soft limit of open files towards the hard limit; return the limit in force."""
    if resource is None:
        return None
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = OPEN_FILES if hard == resource.RLIM_INFINITY else min(OPEN_FILES, hard)
    if soft != resource.RLIM_INFINITY and soft < want:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
            return want
        except (ValueError, OSError):
            pass
    return soft


def make_handler(ex, cors_origin=None, static_files=None):
    static_files = static_files or {}
    item_slots = {k: threading.BoundedSemaphore(n) for k, n in ITEM_SLOTS.items()}
    class Handler(BaseHTTPRequestHandler):
        server_version = "nember-explorer"
        sys_version = ""
        # Close a connection that sends or reads nothing for 30 seconds, so slow
        # or half-open clients cannot hold request threads open indefinitely.
        timeout = 30

        def log_message(self, *a):
            pass  # no access log: visitor IP addresses are not stored

        def send(self, code, body, ctype="text/html; charset=utf-8", location=None, cors=False):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            if cors and cors_origin:
                # lets one named website (--cors-origin) read the JSON API from a browser
                self.send_header("Access-Control-Allow-Origin", cors_origin)
                self.send_header("Vary", "Origin")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", CSP_HTML if ctype.startswith("text/html") else CSP_OTHER)
            self.send_header("X-Content-Type-Options", "nosniff")
            if location:
                self.send_header("Location", location)
            if code == 503:
                self.send_header("Retry-After", str(RETRY_AFTER))
            self.end_headers()
            self.wfile.write(data)

        def send_api(self, what, arg):
            # API errors are JSON too, so programs can tell "not found" from "node down".
            try:
                r = ex.api(what, arg)
            except NodeBusy as e:
                r, code = {"error": str(e)}, 503
            except RuntimeError as e:
                r, code = {"error": str(e)}, 404
            except Exception as e:  # node down, timeouts
                r, code = {"error": "node not reachable: %s" % e}, 503
            else:
                code = 200 if r is not None else 404
                if r is None:
                    r = {"error": "not found"}
            return self.send(code, json.dumps(r, indent=1), "application/json", cors=True)

        def do_GET(self):
            u = urlparse(self.path)
            parts = [unquote(p) for p in u.path.split("/") if p]
            group = item_group(parts)
            if not group:
                return self.answer(u, parts)
            if not item_slots[group].acquire(timeout=ITEM_WAIT):
                busy = "the explorer is busy, try again in a moment"
                if parts[0] == "api":
                    return self.send(503, json.dumps({"error": busy}, indent=1), "application/json", cors=True)
                return self.send(503, page("Busy", "<h1>Busy</h1><p>%s</p>" % busy, ex.chain))
            try:
                self.answer(u, parts)
            finally:
                item_slots[group].release()

        def answer(self, u, parts):
            try:
                if not parts:
                    return self.send(200, ex.home())
                if parts == ["robots.txt"]:
                    return self.send(200, ROBOTS, "text/plain; charset=utf-8")
                if parts[:2] == ["api", "supply"] and len(parts) == 3 and parts[2] in ("circulating", "total"):
                    # Plain number for coin trackers and services that read one value.
                    # Every coin is mined and none is reserved or locked, so circulating
                    # and total supply are both the sum of all unspent outputs
                    # (gettxoutsetinfo; coins sent to unspendable outputs are not counted).
                    return self.send(200, ex.index.supply()["utxo_total"],
                                     "text/plain; charset=utf-8", cors=True)
                if parts[0] == "api" and len(parts) >= 2:
                    return self.send_api(parts[1], parts[2][:100] if len(parts) > 2 else "")
                if parts[0] == "static" and len(parts) == 2:
                    f = static_files.get(parts[1])
                    if f:
                        return self.send(200, f[0], f[1])
                    return self.send(404, "not found", "text/plain; charset=utf-8")
                if parts == ["supply"]:
                    return self.send(200, ex.supply())
                if parts == ["reorgs"]:
                    return self.send(200, ex.reorgs())
                if parts == ["richlist"]:
                    return self.send(200, ex.richlist())
                if parts == ["network"]:
                    return self.send(200, ex.network())
                if parts[0] == "search":
                    target = ex.search(parse_qs(u.query).get("q", [""])[0][:100])
                    if target:
                        return self.send(302, "", location=target)
                    return self.send(404, page("Not found", "<h1>Nothing found</h1>", ex.chain))
                if len(parts) == 2 and parts[0] in ("block", "tx", "address"):
                    r = getattr(ex, parts[0])(parts[1][:100])
                    if r:
                        return self.send(200, r)
                return self.send(404, page("Not found", "<h1>Not found</h1>", ex.chain))
            except NodeBusy as e:
                return self.send(503, page("Busy", "<h1>Busy</h1><p>%s</p>" % esc(e), ex.chain))
            except RuntimeError as e:
                return self.send(404, page("Not found", "<h1>Not found</h1><p>%s</p>" % esc(e), ex.chain))
            except Exception as e:  # node down, timeouts
                return self.send(503, page("Unavailable", "<h1>Node not reachable</h1><p>%s</p>" % esc(e), ex.chain))
    return Handler


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    chain = p.add_mutually_exclusive_group()
    chain.add_argument("--mainnet", action="store_true")
    chain.add_argument("--regtest", action="store_true")
    p.add_argument("--host", default="127.0.0.1", help="listen address (default 127.0.0.1)")
    p.add_argument("--port", type=int, help="web port (default 16365, mainnet 6365)")
    p.add_argument("--rpchost", default="127.0.0.1")
    p.add_argument("--rpcport", type=int)
    p.add_argument("--cookie", help="path to the node's .cookie file")
    p.add_argument("--rpcuser")
    p.add_argument("--rpcpassword")
    p.add_argument("--db", default="explorer.sqlite", help="index file (default explorer.sqlite)")
    p.add_argument("--warn-depth", type=int, default=6, help="reorgs this deep are shown as a warning (default 6)")
    p.add_argument("--poll", type=float, default=5, help="seconds between checks for new blocks")
    p.add_argument("--static", metavar="DIR", help="folder with the /static/ font files (default: next to this script)")
    p.add_argument("--cors-origin", metavar="URL",
                   help="a website allowed to read /api/ from a browser, e.g. https://example.org (default: none)")
    p.add_argument("--pool-stats", metavar="FILE",
                   help="statistics file of a solo pool (its --stats-file): the address page then shows what "
                        "the pool sees from that address (default: none)")
    p.add_argument("--pool-name", default="the solo pool",
                   help="the pool's name on the address page, e.g. pool.example.org (default: the solo pool)")
    args = p.parse_args()
    if args.cors_origin and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:[0-9]+)?", args.cors_origin):
        p.error("--cors-origin must be a scheme and host, like https://example.org, without a path")
    name = "main" if args.mainnet else "regtest" if args.regtest else "test"
    c = CHAINS[name]
    if not args.cookie:
        base = os.path.join(os.environ.get("APPDATA", ""), "Nember") if os.name == "nt" else os.path.expanduser("~/.nember")
        args.cookie = os.path.join(base, c["dir"], ".cookie")
    rpc = NodeRPC("http://%s:%d/" % (args.rpchost, args.rpcport or c["rpcport"]), args.cookie, args.rpcuser, args.rpcpassword)
    index = Index(args.db, rpc, name, args.warn_depth)
    pool = PoolStats(args.pool_stats, args.pool_name[:60]) if args.pool_stats else None

    def sync_loop():
        while True:
            try:
                index.sync()
                index.utxo_backfill()
            except Exception as e:
                print("sync: %s" % e, flush=True)
            time.sleep(args.poll)
    threading.Thread(target=sync_loop, daemon=True).start()

    port = args.port or c["port"]
    raise_open_files()
    server = WebServer((args.host, port), make_handler(Explorer(rpc, index, name, pool), args.cors_origin, load_static(args.static)))
    print("explorer on http://%s:%d/ (%s)" % (args.host, port, name), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
