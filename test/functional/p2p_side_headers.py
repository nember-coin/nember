#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""A peer can make the node keep only a limited number of side chain headers.

Nodes:
  0  victim with low limits
  1  honest miner
  2  makes the side chains; never connected, a P2P connection relays them

Checks that
  - many branches, slightly longer branches one after the other, compact and
    full blocks all count, and the peer is disconnected at the limit;
  - once the total limit is reached, side headers of inbound peers are ignored;
  - the best chain still gets through, also from an inbound peer, and the node
    follows an ordinary reorganisation.
"""

from test_framework.mininode import NodeConn, NodeConnCB, NetworkThread, mininode_lock
from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal, connect_nodes, disconnect_nodes, p2p_port, sync_blocks, wait_until

PEER_LIMIT = 70
TOTAL_LIMIT = 270
BASE = 20


class Raw:
    def __init__(self, command, data):
        self.command = command
        self.data = data

    def serialize(self):
        return self.data


class Peer(NodeConnCB):
    def __init__(self):
        super().__init__()
        self.closed = False

    def on_close(self, conn):
        self.closed = True


class SideHeadersTest(RavenTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 3
        self.extra_args = [["-maxpeersideheaders=%d" % PEER_LIMIT, "-maxsideheaders=%d" % TOTAL_LIMIT, "-debug=net"], [], []]

    def setup_network(self):
        self.network_thread = None
        self.setup_nodes()

    def peer(self):
        peer = Peer()
        peer.add_connection(NodeConn("127.0.0.1", p2p_port(0), self.nodes[0], peer))
        # The network thread ends when the last connection closes.
        if self.network_thread is None or not self.network_thread.is_alive():
            self.network_thread = NetworkThread()
            self.network_thread.start()
        peer.wait_for_verack()
        return peer

    def branch(self, length):
        """A new side chain that leaves the common chain at BASE."""
        maker = self.nodes[2]
        if maker.getblockcount() > BASE:
            maker.invalidateblock(maker.getblockhash(BASE + 1))
        assert_equal(maker.getblockcount(), BASE)
        return maker.generate(length)

    def send_headers(self, peer, hashes):
        assert len(hashes) < 253
        data = bytes([len(hashes)])
        for h in hashes:
            data += bytes.fromhex(self.nodes[2].getblockheader(h, False)) + b"\x00"
        peer.send_message(Raw(b"headers", data))

    def known(self, block_hash):
        try:
            self.nodes[0].getblockheader(block_hash)
            return True
        except Exception:
            return False

    def wait_closed(self, peer):
        wait_until(lambda: peer.closed, timeout=20, lock=mininode_lock, err_msg="disconnect")

    def run_test(self):
        victim, honest, maker = self.nodes
        for h in honest.generate(BASE):
            maker.submitblock(honest.getblock(h, False))
        honest.generate(30)
        connect_nodes(victim, 1)
        sync_blocks([victim, honest])
        best = victim.getbestblockhash()

        first = self.peer()

        self.log.info("A peer with a few side headers stays connected")
        branch = self.branch(25)
        self.send_headers(first, branch)
        first.sync_with_ping()
        assert self.known(branch[-1])
        # The same headers again cost nothing.
        for _ in range(5):
            self.send_headers(first, branch)
        first.sync_with_ping()
        assert not first.closed

        self.log.info("Many branches: disconnected at the limit")
        for _ in range(2):
            self.send_headers(first, self.branch(25))
        self.wait_closed(first)

        self.log.info("Unrequested full blocks count as well")
        blocks = self.peer()
        for h in self.branch(29) + self.branch(29) + self.branch(15):
            if not blocks.closed:
                try:
                    blocks.send_message(Raw(b"block", bytes.fromhex(maker.getblock(h, False))))
                except IOError:
                    break
        self.wait_closed(blocks)

        self.log.info("Compact blocks count as well")
        compact = self.peer()
        for h in self.branch(29) + self.branch(29) + self.branch(15):
            if not compact.closed:
                header = maker.getblockheader(h, False)
                block = maker.getblock(h, False)
                assert block.startswith(header + "01")  # only the coinbase
                coinbase = bytes.fromhex(block[len(header) + 2:])
                # header, nonce, no short ids, one prefilled transaction at index 0
                data = bytes.fromhex(header) + bytes(8) + b"\x00\x01\x00" + coinbase
                try:
                    compact.send_message(Raw(b"cmpctblock", data))
                except IOError:
                    break
        self.wait_closed(compact)

        self.log.info("Branches that are each one block longer than the best chain count, too")
        longer = self.peer()
        free = self.branch(31)
        self.send_headers(longer, free)
        self.send_headers(longer, self.branch(32))
        longer.sync_with_ping()
        assert not longer.closed
        self.send_headers(longer, self.branch(33))
        self.wait_closed(longer)

        self.log.info("Total limit: side headers of an inbound peer are ignored")
        late = self.peer()
        ignored = self.branch(20)
        self.send_headers(late, ignored)
        late.sync_with_ping()
        assert not late.closed
        assert not self.known(ignored[0])

        self.log.info("Total limit: a better chain of an inbound peer is still taken")
        better = self.branch(45)
        self.send_headers(late, better)
        late.sync_with_ping()
        assert self.known(better[-1])

        self.log.info("The honest chain gets through and an ordinary reorganisation works")
        assert_equal(victim.getbestblockhash(), best)
        honest.generate(20)
        sync_blocks([victim, honest])
        disconnect_nodes(victim, 1)
        height = honest.getblockcount()
        old_tip = honest.getblockhash(height - 2)
        honest.invalidateblock(old_tip)
        honest.generate(6)
        connect_nodes(victim, 1)
        sync_blocks([victim, honest])
        assert_equal(victim.getblockcount(), height + 3)
        assert victim.getblockhash(height - 2) != old_tip


if __name__ == '__main__':
    SideHeadersTest().main()
