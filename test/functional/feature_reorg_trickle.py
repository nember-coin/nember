#!/usr/bin/env python3
# Copyright (c) 2026 Nember developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.

"""Deep reorg protection holds when the attacker shows its chain block by block.

The limit (-maxreorg) must be measured from the point where the other chain
leaves the active chain, not from the new block's parent. Otherwise an
attacker who keeps its private chain one block behind and hands every block
to the victim as soon as it is mined stays under the limit with each block,
and later takes over with a reorg far deeper than the limit.

Nodes:
  0  victim: -maxreorg=10 -minreorgpeers=1, connected to node 1
  1  honest miner
  2  attacker, never connected; its blocks reach node 0 only by submitblock

The test also checks that the limit still lets a shallow reorg through.
"""

from test_framework.test_framework import RavenTestFramework
from test_framework.util import assert_equal, connect_nodes_bi, sync_blocks

MAX_REORG = 10


class ReorgTrickleTest(RavenTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 3
        victim_args = ["-maxreorg=%d" % MAX_REORG, "-minreorgpeers=1", "-minreorgage=999999999"]
        self.extra_args = [victim_args, [], []]

    def setup_network(self):
        self.setup_nodes()
        connect_nodes_bi(self.nodes, 0, 1)
        sync_blocks(self.nodes)

    def hand_over(self, hashes):
        """Give the attacker's blocks to the victim, return submitblock's answers."""
        victim, attacker = self.nodes[0], self.nodes[2]
        return [victim.submitblock(attacker.getblock(h, False)) for h in hashes]

    def run_test(self):
        victim, honest, attacker = self.nodes
        # Common history; the attacker gets it by submitblock, it is never connected.
        for h in honest.generate(20):
            attacker.submitblock(honest.getblock(h, False))
        sync_blocks(self.nodes)
        fork_height = victim.getblockcount()
        assert_equal(attacker.getblockcount(), fork_height)

        self.log.info("Shallow reorg (3 blocks) is still accepted")
        honest.generate(3)
        sync_blocks([victim, honest])
        shallow = attacker.generate(4)
        self.hand_over(shallow)
        assert_equal(victim.getbestblockhash(), shallow[-1])
        # Bring the honest miner onto the same chain again.
        for h in shallow:
            honest.submitblock(attacker.getblock(h, False))
        sync_blocks(self.nodes)
        fork_height = victim.getblockcount()

        self.log.info("Attacker trickles a private chain, one block behind the honest one")
        honest.generate(1)
        sync_blocks([victim, honest])
        answers = []
        for _ in range(MAX_REORG + 2):
            answers += self.hand_over(attacker.generate(1))
            honest.generate(1)
            sync_blocks([victim, honest])
        honest_tip = honest.getbestblockhash()
        assert_equal(victim.getbestblockhash(), honest_tip)
        depth = victim.getblockcount() - fork_height
        assert depth >= MAX_REORG + 2

        self.log.info("Attacker overtakes with two more blocks, %d blocks after the fork" % depth)
        answers += self.hand_over(attacker.generate(2))
        assert_equal(attacker.getblockcount(), honest.getblockcount() + 1)

        # The victim must stay on the honest chain.
        assert_equal(victim.getbestblockhash(), honest_tip)
        assert "bad-fork-prior-to-maxreorgdepth" in answers, answers
        # The blocks it refused are the ones handed over after the fork was MAX_REORG deep.
        tips = {t["hash"]: t for t in victim.getchaintips()}
        assert attacker.getbestblockhash() not in tips
        self.log.info("Victim stayed on the honest chain")


if __name__ == '__main__':
    ReorgTrickleTest().main()
