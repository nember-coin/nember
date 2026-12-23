#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""A node must not answer getassetdata while assets are not active."""

import struct
from test_framework.mininode import (NodeConn, NodeConnCB, NetworkThread, mininode_lock)
from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal, p2p_port


class MsgGetAssetData:
    command = b"getassetdata"

    def __init__(self, names):
        self.names = names

    def serialize(self):
        return struct.pack("<B", len(self.names)) + b"".join(struct.pack("<B", len(n)) + n for n in self.names)


class Peer(NodeConnCB):
    def __init__(self):
        super().__init__()
        self.replies = 0

    def on_assetdata(self, conn, message):
        self.replies += 1


class RawAssetData:
    command = b"assetdata"

    def deserialize(self, f):
        f.read()


class GetAssetDataTest(RavenTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True

    def run_test(self):
        NodeConn.messagemap[b"assetdata"] = RawAssetData
        self.nodes[0].generate(1)  # leave initial block download
        assert_equal(self.nodes[0].getblockchaininfo()["initialblockdownload"], False)
        peer = Peer()
        peer.add_connection(NodeConn("127.0.0.1", p2p_port(0), self.nodes[0], peer))
        NetworkThread().start()
        peer.wait_for_verack()
        peer.send_message(MsgGetAssetData([b"NEMBER%d" % i for i in range(9)]))
        peer.sync_with_ping()
        with mininode_lock:
            assert_equal(peer.replies, 0)


if __name__ == '__main__':
    GetAssetDataTest().main()
