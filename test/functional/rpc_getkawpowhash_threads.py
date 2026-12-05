#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""getkawpowhash from many RPC threads at once, right after start.

A pool checks shares with getkawpowhash. Before the fix each call path kept
its own epoch context in a function-local static: when several RPC threads
saw it empty at the same time (just after start, or at an epoch change),
one replaced the context while another was still hashing with it, and
nemberd crashed with SIGSEGV. The node must survive, and every thread must
get the same answer as a single call.
"""

import threading

from test_framework.authproxy import AuthServiceProxy
from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal

THREADS = 16
CALLS = 3


class GetKawpowHashThreadsTest(RavenTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.extra_args = [["-rpcthreads=8", "-rpcworkqueue=256"]]

    def share_args(self, i, k):
        return ["00" * 31 + "%02x" % i, "00" * 32, "%x" % (i * 7 + k), 1]

    def flood(self):
        node = self.nodes[0]
        results, errors = {}, []
        go = threading.Event()

        def worker(i):
            rpc = AuthServiceProxy(node.url, timeout=120)
            go.wait()
            for k in range(CALLS):
                try:
                    results[(i, k)] = rpc.getkawpowhash(*self.share_args(i, k))["digest"]
                except Exception as e:  # a dead node shows up as connection errors
                    errors.append(repr(e))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(THREADS)]
        for t in threads:
            t.start()
        go.set()
        for t in threads:
            t.join()
        assert_equal(errors, [])
        return results

    def run_test(self):
        for round_ in range(3):
            self.log.info("Round %d: %d threads call getkawpowhash right after start" % (round_, THREADS))
            if round_:
                self.restart_node(0, self.extra_args[0])
            results = self.flood()
            assert_equal(self.nodes[0].getblockcount(), 0)
            assert_equal(len(results), THREADS * CALLS)
        self.log.info("Answers match single calls")
        for (i, k), digest in sorted(results.items())[:8]:
            assert_equal(self.nodes[0].getkawpowhash(*self.share_args(i, k))["digest"], digest)


if __name__ == '__main__':
    GetKawpowHashThreadsTest().main()
