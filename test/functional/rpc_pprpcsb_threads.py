#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""pprpcsb and getblocktemplate from many RPC threads at once.

With -miningaddress set, getblocktemplate stores KawPow templates in a map and
clears it when the tip changes, both under cs_main. pprpcsb read the same map
without the lock, so a solution submitted while another RPC thread rebuilt the
template could read a map that was being changed. The node must survive many
such overlaps, and pprpcsb must still find a stored template.
"""

import threading
import time

from test_framework.authproxy import AuthServiceProxy, JSONRPCException
from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal, connect_nodes_bi

# Regtest switches to KawPow far in the future; move the clock past it.
KAWPOW_TIME = 3582830167 + 100
SECONDS = 30
SUBMITTERS = 8
TEMPLATERS = 3


class PprpcsbThreadsTest(RavenTestFramework):
    def set_test_params(self):
        # getblocktemplate needs a peer, so run two nodes.
        self.num_nodes = 2
        self.setup_clean_chain = True
        args = ["-rpcthreads=16", "-rpcworkqueue=512", "-mocktime=%d" % KAWPOW_TIME]
        self.extra_args = [args, args]

    def run_test(self):
        node = self.nodes[0]
        address = node.getnewaddress()
        self.restart_node(0, self.extra_args[0] + ["-miningaddress=" + address])
        node = self.nodes[0]
        connect_nodes_bi(self.nodes, 0, 1)
        node.generate(2)

        header = node.getblocktemplate()["pprpcheader"]
        self.log.info("A stored template is found: a wrong mix fails the PoW check, not the lookup")
        try:
            node.pprpcsb(header, "00" * 32, "0")
            raise AssertionError("pprpcsb accepted a zero mix hash")
        except JSONRPCException as e:
            assert_equal(e.error["message"], "Block does not solve the boundary")

        self.log.info("%d s: %d threads call pprpcsb, %d call getblocktemplate, one mines" % (SECONDS, SUBMITTERS, TEMPLATERS))
        stop = threading.Event()
        errors, counts = [], {"submit": 0, "template": 0, "blocks": 0}
        latest = [header]
        lock = threading.Lock()

        def submitter(i):
            rpc = AuthServiceProxy(node.url, timeout=120)
            n = 0
            while not stop.is_set():
                try:
                    rpc.pprpcsb(latest[0], "00" * 32, "%x" % (i * 1000003 + n))
                except JSONRPCException:
                    pass  # "not found" or "does not solve the boundary" are expected
                except Exception as e:  # a dead node shows up as connection errors
                    errors.append(repr(e))
                    return
                n += 1
            with lock:
                counts["submit"] += n

        def templater():
            rpc = AuthServiceProxy(node.url, timeout=120)
            n = 0
            while not stop.is_set():
                try:
                    latest[0] = rpc.getblocktemplate()["pprpcheader"]
                except Exception as e:
                    errors.append(repr(e))
                    return
                n += 1
            with lock:
                counts["template"] += n

        def miner():
            rpc = AuthServiceProxy(node.url, timeout=120)
            # With a fixed clock each block adds about one second to the
            # median time; stay well inside the 12 minute future limit.
            while not stop.is_set() and counts["blocks"] < 300:
                try:
                    rpc.generate(1)
                    counts["blocks"] += 1
                except Exception as e:
                    errors.append(repr(e))
                    return

        threads = [threading.Thread(target=submitter, args=(i,)) for i in range(SUBMITTERS)]
        threads += [threading.Thread(target=templater) for _ in range(TEMPLATERS)]
        threads.append(threading.Thread(target=miner))
        for t in threads:
            t.start()
        time.sleep(SECONDS)
        stop.set()
        for t in threads:
            t.join()
        self.log.info("calls: %s" % counts)
        assert_equal(errors, [])
        assert counts["blocks"] > 0 and counts["submit"] > 0 and counts["template"] > 0
        assert_equal(node.getblockcount(), 2 + counts["blocks"])


if __name__ == '__main__':
    PprpcsbThreadsTest().main()
