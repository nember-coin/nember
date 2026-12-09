#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Locking an encrypted BIP44 wallet wipes the seed from memory.

The 12 words, the passphrase and the decrypted BIP39 seed must not stay in
the node's memory while the wallet is locked. Unlocking must bring them back,
and keys derived after a lock and unlock must still follow the same mnemonic.

On Linux the test reads the node's memory through /proc and looks for the
64-byte seed: it must be there while unlocked and gone after walletlock.
"""

import hashlib
import os
import re

from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal, assert_raises_rpc_error

MNEMONIC = 'climb imitate repair vacant moral analyst barely night enemy fault report funny'
PASSPHRASE = 'test0'
WALLET_PASS = 'correct horse battery'
ADDRESSES = 15  # more than -keypool, so new keys are derived after unlock


def find_in_memory(pid, needles):
    """Count how often each byte string occurs in the readable memory of pid."""
    found = {n: 0 for n in needles}
    with open("/proc/%d/maps" % pid) as maps, open("/proc/%d/mem" % pid, "rb", 0) as mem:
        for line in maps:
            m = re.match(r"([0-9a-f]+)-([0-9a-f]+) (\S+)", line)
            start, end, perms = int(m.group(1), 16), int(m.group(2), 16), m.group(3)
            if not perms.startswith("r") or end - start > (1 << 30):
                continue
            try:
                mem.seek(start)
                chunk = mem.read(end - start)
            except (OSError, ValueError, OverflowError):
                continue
            for n in needles:
                found[n] += chunk.count(n)
    return found


class Bip44LockTest(RavenTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 2
        args = ['-bip44=1', '-keypool=5', '-mnemonic=' + MNEMONIC, '-mnemonicpassphrase=' + PASSPHRASE]
        self.extra_args = [args, args]

    def addresses(self, node, n):
        return [node.getnewaddress() for _ in range(n)]

    def run_test(self):
        enc, plain = self.nodes
        seed = hashlib.pbkdf2_hmac("sha512", MNEMONIC.encode(), ("mnemonic" + PASSPHRASE).encode(), 2048)

        self.log.info("Encrypt node 0; node 1 keeps the same mnemonic unencrypted")
        first = self.addresses(enc, 3)
        enc.node_encrypt_wallet(WALLET_PASS)
        # Restart without -mnemonic so the words are not in the argument list.
        self.start_node(0, ['-bip44=1', '-keypool=5'])
        enc = self.nodes[0]
        expected = self.addresses(plain, 3 + 3 * ADDRESSES)
        assert_equal(first, expected[:3])

        scan = os.path.exists("/proc/self/mem")
        pid = enc.process.pid
        needles = [seed, MNEMONIC.encode()]

        enc.walletpassphrase(WALLET_PASS, 600)
        if scan:
            seen = find_in_memory(pid, needles)
            self.log.info("Unlocked: seed found %d times, words %d times" % (seen[seed], seen[needles[1]]))
            assert seen[seed] > 0, "memory scan does not work here: seed not found while unlocked"

        got = self.addresses(enc, ADDRESSES)

        self.log.info("Lock: the seed and the words must be gone from memory")
        enc.walletlock()
        assert_raises_rpc_error(-13, "walletpassphrase", enc.getmywords)
        if scan:
            seen = find_in_memory(pid, needles)
            self.log.info("Locked: seed found %d times, words %d times" % (seen[seed], seen[needles[1]]))
            assert_equal(seen[seed], 0)
            assert_equal(seen[needles[1]], 0)
        else:
            self.log.info("No /proc/<pid>/mem here, memory scan skipped")

        self.log.info("Unlock again: words come back and new keys follow the same mnemonic")
        enc.walletpassphrase(WALLET_PASS, 600)
        got += self.addresses(enc, ADDRESSES)
        enc.walletlock()
        enc.walletpassphrase(WALLET_PASS, 600)
        got += self.addresses(enc, ADDRESSES)
        assert_equal(got, expected[3:])
        words = enc.getmywords()
        assert_equal(words['word_list'], MNEMONIC)
        assert_equal(words['passphrase'], PASSPHRASE)


if __name__ == '__main__':
    Bip44LockTest().main()
