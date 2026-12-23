#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Play a 51% double-spend attack and network splits against the maximum
reorganisation depth (-maxreorg 60, -minreorgpeers 4, -minreorgage 12 h).

A node refuses a chain that forks off 60 or more blocks below its tip, but only
while it has at least 4 connections (the attacker's included) and its tip is
less than 12 hours old. Every connection here is one-way, as between real peers.

Eight nodes. Node 0 is the attacker; nodes 1-4, 6 and 7 are well connected;
node 5 is a "weak" node with one honest peer (plus the attacker when it returns).

1. Attack 59 blocks deep: the attacker pays an exchange (node 1), then mines a
   longer chain in secret that sends the same coins back to itself. Every node
   switches to the attacker's chain and the payment disappears: below the limit
   the protection does nothing.
2. Attack 60 blocks deep: the well-connected nodes refuse the attacker's chain
   and the payment stays. The weak node (2 connections) follows the attacker;
   its owner repairs it with `invalidateblock`.
3. Small split (3 + 3 nodes, 2 peers each) for 60+ blocks: when the halves
   reconnect one connection at a time, each node in the weaker half still has
   fewer than 4 connections at the first new one, so it follows the chain with
   more work. The network heals by itself.
4. Large split (4 + 4 nodes, 3 peers each) for 60+ blocks: the first new
   connection already makes 4, so the weaker half refuses and the network stays
   split. Restarting the weaker half once with a large -maxreorg joins it to
   the chain with the most work; after a normal restart the limit is back.
"""

import os
import time
from decimal import Decimal

from test_framework.authproxy import JSONRPCException
from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal, connect_nodes, disconnect_nodes, sync_blocks, wait_until

REFUSED = "forked chain older than max reorganization depth"
ATTACKER = 0
HONEST = [1, 2, 3, 4, 6, 7]
WEAK = 5


class ReorgAttackTest(RavenTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 8

    def setup_network(self):
        self.setup_nodes()
        self.mesh(HONEST)
        self.link(4, WEAK)
        for i in HONEST + [WEAK]:
            self.link(ATTACKER, i)

    # Connections

    def connected(self, a, b):
        return any("testnode%d" % b in p["subver"] for p in self.nodes[a].getpeerinfo())

    def link(self, a, b):
        """One connection a -> b."""
        if self.connected(a, b):
            return
        connect_nodes(self.nodes[a], b)
        wait_until(lambda: self.connected(b, a), err_msg="connect %d-%d" % (a, b))

    def cut(self, a, b):
        disconnect_nodes(self.nodes[a], b)
        wait_until(lambda: not self.connected(b, a), err_msg="disconnect %d-%d" % (a, b))

    def mesh(self, group):
        for x, a in enumerate(group):
            for b in group[x + 1:]:
                self.link(a, b)

    def isolate_all(self):
        for n in self.nodes:
            for p in n.getpeerinfo():
                try:
                    n.disconnectnode(nodeid=p["id"])
                except JSONRPCException:
                    pass  # already closed from the other side
        wait_until(lambda: all(not n.getpeerinfo() for n in self.nodes), err_msg="isolate")

    def peers(self):
        return [len(n.getpeerinfo()) for n in self.nodes]

    def refusals(self, i):
        path = os.path.join(self.nodes[i].datadir, "regtest", "debug.log")
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().count(REFUSED)

    # Scenarios

    def run_test(self):
        attacker = self.nodes[ATTACKER]
        attacker.generate(130)  # coins to double-spend
        sync_blocks(self.nodes)  # mining while blocks still arrive can give a block the wrong height
        self.nodes[1].generate(20)
        sync_blocks(self.nodes)

        # 1. Below the limit every node follows the attacker.
        pay, back, _, attack_tip, _, _ = self.attack(59)
        sync_blocks(self.nodes)
        for n in self.nodes:
            assert_equal(n.getbestblockhash(), attack_tip)
        assert not confirmed(self.nodes[1], pay)
        assert confirmed(self.nodes[1], back)
        self.log.info("59 deep: all nodes reorganised, the exchange payment is gone")

        # 2. At the limit the well-connected nodes refuse; the weak node follows the attacker.
        pay, back, honest_tip, attack_tip, fork_block, refused_before = self.attack(60)
        wait_until(lambda: self.nodes[WEAK].getbestblockhash() == attack_tip, err_msg="weak node follows attacker")
        wait_until(lambda: all(self.refusals(i) > refused_before[i] for i in HONEST), err_msg="honest refusals")
        for i in HONEST:
            assert_equal(self.nodes[i].getbestblockhash(), honest_tip)
            assert attack_tip not in [t["hash"] for t in self.nodes[i].getchaintips()]
        assert confirmed(self.nodes[1], pay)
        assert not confirmed(self.nodes[WEAK], pay)
        self.log.info("60 deep: the well-connected nodes kept the payment; "
                      "weak node 5 (1 honest peer + attacker) followed the attacker")

        self.log.info("Weak node repaired with invalidateblock on the attacker's first block")
        self.nodes[WEAK].invalidateblock(fork_block)
        wait_until(lambda: self.nodes[WEAK].getbestblockhash() == honest_tip, err_msg="weak node back")
        assert confirmed(self.nodes[WEAK], pay)
        attacker.invalidateblock(fork_block)  # the attacker gives up and rejoins
        self.nodes[2].generate(1)
        sync_blocks(self.nodes)

        # 3. and 4. Network splits without an attacker.
        self.split([0, 1, 2], [3, 4, 5], heals=True)
        self.split([0, 1, 2, 3], [4, 5, 6, 7], heals=False)

    def attack(self, depth):
        attacker, exchange = self.nodes[ATTACKER], self.nodes[1]
        fork = attacker.getblockcount()
        self.log.info("Attack %d blocks deep from height %d" % (depth, fork))
        for i in HONEST + [WEAK]:
            self.cut(ATTACKER, i)

        pay, back = double_spend_pair(attacker, exchange.getnewaddress())
        pay_txid = exchange.sendrawtransaction(pay)
        exchange.generate(depth)  # the payment gets `depth` confirmations
        sync_blocks([self.nodes[i] for i in HONEST + [WEAK]])
        honest_tip = exchange.getbestblockhash()
        assert confirmed(exchange, pay_txid)

        back_txid = attacker.sendrawtransaction(back)
        attacker.generate(depth + 10)  # longer secret chain, more work
        attack_tip = attacker.getbestblockhash()
        fork_block = attacker.getblockhash(fork + 1)

        refused_before = [self.refusals(i) for i in range(self.num_nodes)]
        for i in HONEST + [WEAK]:
            self.link(ATTACKER, i)
        self.log.info("Connections after the attacker returns: %s" % self.peers())
        return pay_txid, back_txid, honest_tip, attack_tip, fork_block, refused_before

    def split(self, left, right, heals):
        self.log.info("Network split: %s and %s mine apart for 61 and 70 blocks" % (left, right))
        self.isolate_all()
        self.mesh(left)
        self.mesh(right)
        self.log.info("Connections inside the halves: %s" % self.peers())
        self.nodes[left[1]].generate(61)
        self.nodes[right[0]].generate(70)  # more work
        sync_blocks([self.nodes[i] for i in left])
        sync_blocks([self.nodes[i] for i in right])
        left_tip, right_tip = self.nodes[left[1]].getbestblockhash(), self.nodes[right[0]].getbestblockhash()

        refused_before = [self.refusals(i) for i in range(self.num_nodes)]
        for a in left:
            for b in right:
                self.link(a, b)
        self.log.info("Connections after reconnecting: %s" % self.peers())
        if heals:
            wait_until(lambda: all(self.nodes[i].getbestblockhash() == right_tip for i in left), err_msg="heals")
            self.log.info("Small split healed by itself: the weaker half followed the chain with more work")
        else:
            wait_until(lambda: all(self.refusals(i) > refused_before[i] for i in left), err_msg="left refuses")
            time.sleep(2)
            for i in left:
                assert_equal(self.nodes[i].getbestblockhash(), left_tip)
            for i in right:
                assert_equal(self.nodes[i].getbestblockhash(), right_tip)
            self.log.info("Large split: both halves refuse, the network stays split")

            self.log.info("Repair: restart the weaker half once with -maxreorg=1000000")
            for i in left:
                self.restart_node(i, ["-maxreorg=1000000"])
            self.mesh(left + right)
            wait_until(lambda: all(self.nodes[i].getbestblockhash() == right_tip for i in left), err_msg="joined")
            for i in left:
                self.restart_node(i)

        self.isolate_all()
        self.mesh(list(range(self.num_nodes)))
        self.nodes[right[0]].generate(1)
        sync_blocks(self.nodes)
        self.log.info("All nodes on one chain again")


def double_spend_pair(attacker, exchange_addr):
    """Two transactions spending the same coin: one pays the exchange, one pays the attacker."""
    coin = [u for u in attacker.listunspent(100) if u["amount"] > 1][0]
    inputs = [{"txid": coin["txid"], "vout": coin["vout"]}]
    amount = coin["amount"] - Decimal("0.01")
    pay = attacker.signrawtransaction(attacker.createrawtransaction(inputs, {exchange_addr: amount}))["hex"]
    back = attacker.signrawtransaction(attacker.createrawtransaction(inputs, {attacker.getnewaddress(): amount}))["hex"]
    return pay, back


def confirmed(node, txid):
    """True if the transaction's output is in the node's active chain."""
    return node.gettxout(txid, 0, False) is not None


if __name__ == '__main__':
    ReorgAttackTest().main()
