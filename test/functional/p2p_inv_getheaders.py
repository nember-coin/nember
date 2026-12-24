#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.

"""Test that one inv message gets at most one getheaders reply (CVE-2024-52915).

A node used to answer every unknown block in an inv with its own getheaders,
so one message with 50000 made-up hashes filled the send queue with replies.
"""

from test_framework.mininode import CInv, MsgInv, NetworkThread, NodeConn, NodeConnCB
from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal, p2p_port

MSG_TX = 1
MSG_BLOCK = 2


class InvPeer(NodeConnCB):
    def __init__(self):
        super().__init__()
        self.getheaders = []
        self.requested = []

    def on_getheaders(self, conn, message):
        self.getheaders.append(message.hashstop)

    def on_getdata(self, conn, message):
        self.requested += [inv.hash for inv in message.inv]

    def announce(self, items):
        """Send one inv and return the stop hashes of the getheaders replies."""
        self.sync_with_ping()
        self.getheaders = []
        message = MsgInv()
        message.inv = [CInv(t, h) for t, h in items]
        self.send_message(message)
        self.sync_with_ping()
        return self.getheaders


class InvGetheadersTest(RavenTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True

    def run_test(self):
        node = self.nodes[0]
        known = [int(h, 16) for h in node.generate(3)]

        peer = InvPeer()
        peer.add_connection(NodeConn('127.0.0.1', p2p_port(0), node, peer))
        NetworkThread().start()
        peer.wait_for_verack()

        self.log.info("One unknown block: one getheaders for it")
        assert_equal(peer.announce([(MSG_BLOCK, 0x1001)]), [0x1001])

        self.log.info("Many unknown blocks: one getheaders, for the last one")
        many = [(MSG_BLOCK, 0x2000 + i) for i in range(2000)]
        replies = peer.announce(many)
        assert_equal(len(replies), 1)
        assert_equal(replies[0], many[-1][1])

        self.log.info("Known blocks after an unknown one do not hide it")
        items = [(MSG_BLOCK, 0x3001)] + [(MSG_BLOCK, h) for h in known]
        assert_equal(peer.announce(items), [0x3001])

        self.log.info("Only known blocks: no getheaders")
        assert_equal(peer.announce([(MSG_BLOCK, h) for h in known]), [])

        self.log.info("Transactions in the same inv are still requested")
        assert_equal(peer.announce([(MSG_TX, 0x4001), (MSG_BLOCK, 0x4002), (MSG_TX, 0x4003)]), [0x4002])
        peer.sync_with_ping()
        assert 0x4001 in peer.requested and 0x4003 in peer.requested

        self.log.info("The largest allowed inv: one getheaders, peer stays connected")
        largest = [(MSG_BLOCK, 0x100000 + i) for i in range(50000)]
        assert_equal(peer.announce(largest), [largest[-1][1]])
        assert_equal(len(node.getpeerinfo()), 1)


if __name__ == '__main__':
    InvGetheadersTest().main()
