#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Nember block explorer: a small, read-only web page for a Nember node.

Shows blocks, transactions and addresses, and three things that let anyone
check the chain is honest:

- supply: the coins that exist (the node's UTXO set) next to the amount the
  reward schedule allows; the first may never be larger;
- who finds blocks (by coinbase tag such as /nember-solo/, else by address);
- chain reorganisations, with a warning for deep ones.

Python standard library only. Talks to the node over RPC (cookie). Keeps a
small SQLite index (one row per block) for the block list, pool share and
reorg history. Stores no visitor data: no IP addresses, no cookies.
"""

import argparse
import base64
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

class NodeRPC:
    def __init__(self, url, cookie_file, user, password):
        self.url, self.cookie_file, self.user, self.password = url, cookie_file, user, password

    def __call__(self, method, *params):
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
        """)
        self.supply_cache = None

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
                self.db.execute("INSERT INTO reorgs VALUES (?,?,?,?,?)",
                                (int(time.time()), h, depth, old_tip, self.rpc("getbestblockhash")))
                self.db.commit()
            print("reorg: %d block(s) replaced above height %d" % (depth, h), flush=True)
        for height in range(h + 1, tip + 1):
            block = self.rpc("getblock", self.rpc("getblockhash", height), 2)
            tag, payee, value = coinbase_info(block)
            with self.lock:
                self.db.execute("INSERT OR REPLACE INTO blocks VALUES (?,?,?,?,?,?,?,?)",
                                (height, block["hash"], block["time"], len(block["tx"]), block["size"],
                                 value, payee, tag))
                if height % 500 == 0 or height == tip:
                    self.db.commit()
        with self.lock:
            self.db.commit()

    def supply(self):
        best = self.rpc("getbestblockhash")
        if self.supply_cache and self.supply_cache["bestblock"] == best:
            return self.supply_cache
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

    def reorgs(self):
        return [{"seen": r[0], "fork_height": r[1], "depth": r[2], "old_tip": r[3], "new_tip": r[4],
                 "deep": r[2] >= self.warn_depth}
                for r in self.query("SELECT * FROM reorgs ORDER BY seen DESC LIMIT 50")]


# --------------------------------------------------------------------------
# Web pages

CSS = """
:root{--coal:#14161A;--slate:#2A2E35;--slate-2:#1C1F24;--glow:#FF6A2B;--amber:#F5A524;--snow:#F2EFEA;
--snow-dim:#B9B5AE;--frost:#8FB8D8;--head:"Space Grotesk",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
--body:"Inter",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;--mono:ui-monospace,"Cascadia Code","SF Mono",Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--coal);color:var(--snow);font:16px/1.6 var(--body);-webkit-font-smoothing:antialiased}
a{color:var(--frost);text-underline-offset:3px;text-decoration:none}a:hover{color:var(--snow);text-decoration:underline}
:focus-visible{outline:2px solid var(--amber);outline-offset:3px;border-radius:4px}
.wrap{max-width:1080px;margin:0 auto;padding:0 24px}
header{position:sticky;top:0;z-index:10;background:rgba(20,22,26,.92);border-bottom:1px solid var(--slate)}
.hi{display:flex;align-items:center;gap:22px;height:68px}
.brand{display:flex;align-items:center;gap:10px;color:var(--snow);font:500 1.35rem var(--head);letter-spacing:.02em}
.brand:hover{text-decoration:none;color:var(--snow)}.brand svg{height:34px;width:34px}
.brand small{font:500 .8rem var(--body);color:var(--amber);border:1px solid var(--slate);border-radius:999px;padding:2px 10px;letter-spacing:0}
nav{display:flex;gap:22px}nav a{color:var(--snow-dim);font-size:.95rem}
form{margin-left:auto}input{background:var(--slate-2);color:var(--snow);border:1px solid var(--slate);border-radius:10px;
padding:8px 12px;width:340px;max-width:60vw;font:inherit;font-size:.92rem}input:focus{border-color:var(--amber);outline:none}
main{padding:28px 24px 8px}
h1,h2{font-family:var(--head);font-weight:500;line-height:1.15;letter-spacing:-.01em}
h1{font-size:clamp(1.7rem,3vw,2.2rem);margin:.2em 0 .7em}h2{font-size:1.35rem;margin:1.6em 0 .6em}
h1 .glow{color:var(--glow)}p{color:var(--snow-dim)}
.tw{overflow-x:auto;margin:6px 0 20px;background:var(--slate-2);border:1px solid var(--slate);border-radius:10px}
table{border-collapse:collapse;width:100%}
td,th{padding:9px 14px;border-bottom:1px solid var(--slate);text-align:left;vertical-align:top}
tr:last-child td{border-bottom:0}th{font:500 .9rem var(--head);color:var(--amber)}
.mono,td.num{font-family:var(--mono);font-size:.92em;word-break:break-all}td.num{text-align:right}
.ok,.bad,.warn{border:1px solid var(--slate);border-radius:10px;padding:14px 18px;margin:0 0 20px;background:var(--slate-2)}
.ok{border-left:4px solid #5fb878}.bad{border-left:4px solid #e5533d;background:#2a1717}.warn{border-left:4px solid var(--amber)}
footer{border-top:1px solid var(--slate);margin-top:36px;padding:28px 0 40px;color:var(--snow-dim);font-size:.9rem}
@media (max-width:760px){nav{display:none}.hi{height:auto;padding:12px 0;flex-wrap:wrap}form{margin-left:0;width:100%}input{width:100%;max-width:none}
.wrap{padding:0 16px}main{padding:20px 16px 8px}td,th{padding:7px 9px}table{font-size:.9rem}
.wide td,.wide th{white-space:nowrap}.wide .mono{word-break:normal}}
"""


def esc(x):
    return html.escape(str(x))


def link(kind, value, text=None):
    return '<a class="mono" href="/%s/%s">%s</a>' % (kind, esc(value), esc(text if text is not None else value))


# The Nember mark (brand/nember-mark.svg), inline so the page loads nothing else.
MARK = '<svg viewBox="12 12 76 76" aria-hidden="true"><rect x="20" y="14" width="9" height="72" rx="1.8" fill="#F2EFEA"/><rect x="71" y="14" width="9" height="72" rx="1.8" fill="#F2EFEA"/><rect x="31.0" y="14.00" width="3" height="18" rx="1" fill="#F5A524"/><rect x="35.3" y="20.75" width="3" height="18" rx="1" fill="#F79F25"/><rect x="39.6" y="27.50" width="3" height="18" rx="1" fill="#F99826"/><rect x="43.9" y="34.25" width="3" height="18" rx="1" fill="#FA9027"/><rect x="48.2" y="41.00" width="3" height="18" rx="1" fill="#FB8828"/><rect x="52.5" y="47.75" width="3" height="18" rx="1" fill="#FC7F29"/><rect x="56.8" y="54.50" width="3" height="18" rx="1" fill="#FD762A"/><rect x="61.1" y="61.25" width="3" height="18" rx="1" fill="#FE6D29"/><rect x="65.4" y="68.00" width="3" height="18" rx="1" fill="#FF5A1F"/></svg>'


def page(title, body, chain):
    net = {"main": "", "test": "testnet", "regtest": "regtest"}[chain]
    badge = "<small>%s explorer</small>" % net if net else "<small>explorer</small>"
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>%s · Nember %s explorer</title><style>%s</style></head><body>"
            "<header><div class='wrap hi'><a class=brand href=/>%s Nember %s</a>"
            "<nav><a href=/>Blocks</a><a href=/supply>Supply</a><a href=/reorgs>Reorgs</a></nav>"
            "<form action=/search role=search><input name=q aria-label=Search "
            "placeholder='Block height, hash, transaction or address'></form></div></header>"
            "<main class=wrap>%s</main><footer><div class=wrap>Old cards. Warm homes. "
            "Experimental software; coins may have no value. This page stores no visitor data. "
            "Check every number yourself: <a href=/api/supply>/api/supply</a>, <a href=/api/finders>/api/finders</a>, "
            "<a href=/api/reorgs>/api/reorgs</a>.</div></footer></body></html>") % (
        esc(title), net, CSS, MARK, badge, body)


def table(headers, rows, num=(), wide=False):
    # The wrapper scrolls sideways on narrow screens, so a table never makes the
    # whole page wider than the phone. wide=True: a list with many columns; on a
    # phone its rows stay on one line instead of breaking every hash.
    out = ["<div class=\"tw%s\"><table><tr>%s</tr>" % (" wide" if wide else "",
                                                     "".join("<th>%s</th>" % h for h in headers))]
    for r in rows:
        out.append("<tr>%s</tr>" % "".join(
            "<td class=num>%s</td>" % c if i in num else "<td>%s</td>" % c for i, c in enumerate(r)))
    out.append("</table></div>")
    return "".join(out)


def ago(t):
    s = max(0, int(time.time()) - int(t))
    for unit, n in (("d", 86400), ("h", 3600), ("min", 60)):
        if s >= n:
            return "%d %s ago" % (s // n, unit)
    return "%d s ago" % s


class Explorer:
    def __init__(self, rpc, index, chain):
        self.rpc, self.index, self.chain = rpc, index, chain

    def supply_box(self):
        s = self.index.supply()
        if s["ok"]:
            head = "<div class=ok><b>Supply check passed.</b> "
        else:
            head = "<div class=bad><b>WARNING: more coins exist than the reward schedule allows.</b> "
        return (head + "At block %d the node's coins total <b class=mono>%s NEMB</b>; the schedule allows at most "
                "<b class=mono>%s NEMB</b> (difference %s). <a href=/supply>How this is checked</a></div>"
                % (s["height"], s["utxo_total"], s["scheduled_max"], s["difference"]))

    def home(self):
        info = self.rpc("getblockchaininfo")
        mining = self.rpc("getmininginfo")
        parts = ["<h1>Nember <span class=glow>%s</span> explorer</h1>" % {"main": "", "test": "testnet", "regtest": "regtest"}[self.chain],
                 self.supply_box()]
        deep = [r for r in self.index.reorgs() if r["deep"]]
        if deep:
            r = deep[0]
            parts.append("<div class=warn><b>Deep chain reorganisation seen</b>: %d blocks replaced above height %d, %s. "
                         "<a href=/reorgs>All reorganisations</a></div>" % (r["depth"], r["fork_height"], ago(r["seen"])))
        parts.append(table(["Height", "Difficulty", "Network hashrate", "Connections"], [[
            info["blocks"], "%.6g" % float(info["difficulty"]),
            "%.2f MH/s" % (float(mining.get("networkhashps", 0)) / 1e6), self.rpc("getconnectioncount")]]))
        rows = self.index.query("SELECT height, hash, time, ntx, reward, payee, tag FROM blocks "
                                "ORDER BY height DESC LIMIT 25")
        parts.append("<h2>Latest blocks</h2>")
        parts.append(table(["Height", "Hash", "Age", "Tx", "Reward (NEMB)", "Found by"], [
            [link("block", r[0], r[0]), link("block", r[1], r[1][:20] + "…"), ago(r[2]), r[3], fmt(r[4]),
             esc(r[6]) + (" " if r[6] else "") + (link("address", r[5]) if r[5] else "")] for r in rows], num=(4,), wide=True))
        f = self.index.finders()
        parts.append("<h2>Who finds blocks</h2><p>Last %d blocks, by coinbase tag (a pool) or else by payout address.</p>"
                     % f["blocks"])
        parts.append(table(["Finder", "Blocks", "Share"], [
            [link("address", x["finder"]) if not x["finder"].startswith("/") else esc(x["finder"]),
             x["blocks"], "%.1f %%" % x["percent"]] for x in f["finders"][:20]], num=(1, 2)))
        parts.append("<p><a href=/reorgs>Chain reorganisations seen by this explorer</a></p>")
        return page("Blocks", "".join(parts), self.chain)

    def supply(self):
        s = self.index.supply()
        p = CHAINS[self.chain]
        body = ("<h1>Supply check</h1>" + self.supply_box() +
                table(["", "NEMB"], [
                    ["Coins that exist now (node: <span class=mono>gettxoutsetinfo</span> total_amount)", s["utxo_total"]],
                    ["Most the reward schedule allows for blocks 1–%d" % s["height"], s["scheduled_max"]],
                    ["Difference (must be 0 or negative)", s["difference"]],
                    ["Reward of the next block", s["next_block_reward"]]], num=(1,)) +
                "<h2>The schedule</h2><p>Block reward: 25 NEMB, halved every %d blocks, never below 1 NEMB. "
                "Slow start: during the first %d blocks the reward grows linearly from 0, block h gets "
                "<span class=mono>floor(25 NEMB × h / %d)</span>. The genesis block's output cannot be spent and is "
                "not counted. Same rule as <span class=mono>GetBlockSubsidy()</span> in "
                "<span class=mono>src/validation.cpp</span>.</p>"
                "<p>The coins that exist can be fewer than the schedule allows: a miner may claim less than the "
                "full reward, and coins sent to unspendable outputs are burnt. They can never be more: every node "
                "rejects a block whose coinbase pays more than the reward plus fees.</p>"
                "<p>Check it yourself on your own node: <span class=mono>nember-cli gettxoutsetinfo</span>, "
                "or as JSON: <a href=/api/supply>/api/supply</a>.</p>") % (p["halving"], p["slow_start"], p["slow_start"] or 1)
        return page("Supply", body, self.chain)

    def reorgs(self):
        rows = self.index.reorgs()
        body = ("<h1>Chain reorganisations</h1><p>Seen by this explorer since it started indexing. "
                "Short ones (1–2 blocks) happen when two miners find a block at almost the same time. "
                "%d or more blocks is shown as a warning. Nodes refuse reorganisations deeper than 60 blocks.</p>"
                % self.index.warn_depth)
        body += table(["When", "Fork height", "Blocks replaced", "Old tip", "New tip"], [
            [ago(r["seen"]), r["fork_height"], ("<b>%d</b>" if r["deep"] else "%d") % r["depth"],
             esc(r["old_tip"][:20]) + "…", link("block", r["new_tip"], r["new_tip"][:20] + "…")] for r in rows], wide=True) \
            if rows else "<p>None.</p>"
        return page("Reorganisations", body, self.chain)

    def get_block(self, ident):
        if ident.isdigit():
            ident = self.rpc("getblockhash", int(ident))
        return self.rpc("getblock", ident, 2)

    def block(self, ident):
        b = self.get_block(ident)
        tag, payee, value = coinbase_info(b)
        rows = [["Height", b["height"]], ["Hash", "<span class=mono>%s</span>" % esc(b["hash"])],
                ["Time", time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(b["time"]))],
                ["Confirmations", b["confirmations"]], ["Difficulty", "%.6g" % float(b["difficulty"])],
                ["Size", "%d bytes" % b["size"]], ["Coinbase tag", esc(tag) or "–"],
                ["Paid to miner", "%s NEMB%s" % (fmt(value), (" to " + link("address", payee)) if payee else "")]]
        if "previousblockhash" in b:
            rows.append(["Previous", link("block", b["previousblockhash"])])
        if "nextblockhash" in b:
            rows.append(["Next", link("block", b["nextblockhash"])])
        body = "<h1>Block %d</h1>" % b["height"] + table(["", ""], rows)
        body += "<h2>Transactions (%d)</h2>" % len(b["tx"]) + self.tx_list(b["tx"])
        return page("Block %d" % b["height"], body, self.chain)

    def tx_list(self, txs):
        rows = []
        for t in txs:
            out = sum(to_favils(o["value"]) for o in t["vout"])
            rows.append([link("tx", t["txid"]), "coinbase" if "coinbase" in t["vin"][0] else len(t["vin"]),
                         len(t["vout"]), fmt(out)])
        return table(["Transaction", "Inputs", "Outputs", "Output total (NEMB)"], rows, num=(3,), wide=True)

    def tx(self, txid):
        t = self.rpc("getrawtransaction", txid, 1)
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
        body = ("<h1>Transaction</h1>" + table(["", ""], rows) + "<h2>Inputs</h2>" +
                table(["Spends", "From"], ins) + "<h2>Outputs</h2>" + table(["#", "To", "NEMB"], outs, num=(2,)))
        return page("Transaction", body, self.chain)

    def address(self, addr):
        v = self.rpc("validateaddress", addr)
        if not v.get("isvalid"):
            return None
        try:
            bal = self.rpc("getaddressbalance", {"addresses": [addr]})
            txids = self.rpc("getaddresstxids", {"addresses": [addr]})
        except RuntimeError:
            body = ("<h1>Address</h1><p class=mono>%s</p><div class=warn>This node has no address index "
                    "(<span class=mono>addressindex=1</span>), so balances cannot be shown.</div>" % esc(addr))
            return page("Address", body, self.chain)
        mined = self.index.query("SELECT COUNT(*) FROM blocks WHERE payee=?", (addr,))[0][0]
        rows = [["Balance", fmt(bal["balance"]) + " NEMB"], ["Received in total", fmt(bal["received"]) + " NEMB"],
                ["Transactions", len(txids)], ["Blocks found", mined]]
        body = ("<h1>Address</h1><p class=mono>%s</p>" % esc(addr) + table(["", ""], rows, num=(1,)) +
                "<h2>Latest transactions</h2>" + table(["Transaction"], [[link("tx", t)] for t in txids[::-1][:50]]))
        return page("Address", body, self.chain)

    def search(self, q):
        q = q.strip()
        if q.isdigit():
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
        if what == "block":
            b = self.get_block(arg)
            tag, payee, value = coinbase_info(b)
            return {"height": b["height"], "hash": b["hash"], "time": b["time"], "tx": [t["txid"] for t in b["tx"]],
                    "coinbase_tag": tag, "payee": payee, "paid_to_miner": fmt(value)}
        if what == "mined":
            return self.mined(arg)
        if what == "address":
            return {"address": arg, "balance": fmt(self.rpc("getaddressbalance", {"addresses": [arg]})["balance"])}
        if what == "status":
            return self.status()
        if what == "recent":
            n = min(max(int(arg) if arg.isdigit() else 10, 1), 50)
            return [{"height": r[0], "hash": r[1], "time": r[2], "coinbase_tag": r[3], "payee": r[4]}
                    for r in self.index.query("SELECT height, hash, time, tag, payee FROM blocks "
                                              "ORDER BY height DESC LIMIT ?", (n,))]
        return None

    def mined(self, addr):
        """Blocks whose coinbase paid this address: count, first and last."""
        if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{26,35}", addr):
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


def make_handler(ex, cors_origin=None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "nember-explorer"
        sys_version = ""
        # Close a connection that sends or reads nothing for 30 seconds, so slow
        # or half-open clients cannot hold request threads open indefinitely.
        timeout = 30

        def log_message(self, *a):
            pass  # no access log: visitor IP addresses are not stored

        def send(self, code, body, ctype="text/html; charset=utf-8", location=None, cors=False):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            if cors and cors_origin:
                # lets one named website (--cors-origin) read the JSON API from a browser
                self.send_header("Access-Control-Allow-Origin", cors_origin)
                self.send_header("Vary", "Origin")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
            self.send_header("X-Content-Type-Options", "nosniff")
            if location:
                self.send_header("Location", location)
            self.end_headers()
            self.wfile.write(data)

        def send_api(self, what, arg):
            # API errors are JSON too, so programs can tell "not found" from "node down".
            try:
                r = ex.api(what, arg)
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
            try:
                if not parts:
                    return self.send(200, ex.home())
                if parts[0] == "api" and len(parts) >= 2:
                    return self.send_api(parts[1], parts[2][:100] if len(parts) > 2 else "")
                if parts == ["supply"]:
                    return self.send(200, ex.supply())
                if parts == ["reorgs"]:
                    return self.send(200, ex.reorgs())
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
    p.add_argument("--cors-origin", metavar="URL",
                   help="a website allowed to read /api/ from a browser, e.g. https://example.org (default: none)")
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

    def sync_loop():
        while True:
            try:
                index.sync()
            except Exception as e:
                print("sync: %s" % e, flush=True)
            time.sleep(args.poll)
    threading.Thread(target=sync_loop, daemon=True).start()

    port = args.port or c["port"]
    server = ThreadingHTTPServer((args.host, port), make_handler(Explorer(rpc, index, name), args.cors_origin))
    print("explorer on http://%s:%d/ (%s)" % (args.host, port, name), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
