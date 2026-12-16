Deep reorganisation protection
==============================

Nember keeps Ravencoin's protection against deep chain reorganisations, the
kind a 51% attacker needs to spend the same coins twice. One gap in it was
closed in v4.8.7 (the depth is measured from the fork point, see below); this
page says exactly what it does, what it does not do, and what the tests
showed.

The rule
--------

A node refuses a block whose chain leaves the node's active chain 60 or more
blocks below the node's own tip (`bad-fork-prior-to-maxreorgdepth`,
`ContextualCheckBlockHeader()` in `src/validation.cpp`), but only when
**both** are true:

- the node has at least 4 connections (`-minreorgpeers`, the attacker's
  connection counts too);
- the node's tip is less than 12 hours old (`-minreorgage`), so it is not
  itself catching up.

| Setting | Default (all chains) | |
| --- | --- | --- |
| `-maxreorg` | 60 | 60 blocks, about one hour |
| `-minreorgpeers` | 4 | |
| `-minreorgage` | 43200 | 12 hours, in seconds |

Until v4.8.6 the depth was measured from the new block's parent instead of
from the fork point. An attacker who handed over each block of a private
chain as soon as it was mined, one block behind the public chain, stayed
under the limit with every block and could later take over with a deeper
reorganisation. Since v4.8.7 such blocks are refused once the fork is 60
blocks deep (`test/functional/feature_reorg_trickle.py`; `doc/CHANGES.md`
entry 14).

This is a rule of each node, not of block validity: blocks stay valid, and
each node owner can change the settings. A refused chain is not stored, so a
restart with other settings lets the node see it again.

What the tests show
-------------------

`test/functional/feature_reorg_attack.py` (8 nodes, regtest, one connection
per pair of peers as on a real network) plays four cases. All pass.

| Case | Result |
| --- | --- |
| Attacker pays an exchange, mines 69 blocks in secret against 59 honest ones, then returns | Every node switches to the attacker's chain. The payment disappears. |
| The same with 70 against 60 | The well-connected nodes (6 to 7 connections) refuse and the payment stays. The weak node (1 honest peer plus the attacker, 2 connections) follows the attacker. `invalidateblock <attacker's first block>` repairs it. |
| Small split: 3 + 3 nodes with 2 peers each mine apart (61 and 70 blocks), then reconnect | Heals by itself: connections come back one at a time, and at the first new one each node of the weaker half has fewer than 4, so it takes the chain with more work. |
| Large split: 4 + 4 nodes with 3 peers each, the same blocks | Stays split: the first new connection already makes 4, so the weaker half refuses. Restarting the weaker half once with `-maxreorg=1000000` joins it to the chain with more work; after a normal restart the limit is back. |

`feature_maxreorgdepth.py` (from Ravencoin) still covers the edges: 4 peers
and 60 deep is refused; 3 peers, a tip older than 12 hours, or 59 deep is
accepted.

What it means
-------------

- **Up to 59 blocks it does nothing.** A payment with fewer than 60
  confirmations can be reversed by anyone with more hash power. Confirmation
  advice for exchanges (stage 5) must start from 60, and the receiving node
  must have well over 4 connections.
- **From 60 blocks a well-connected node cannot be made to undo history.** An
  attacker must win inside the first hour, in public view of the explorer's
  reorg warnings.
- **Weakly connected nodes are not protected.** A node with fewer than 4
  connections (a new network, a home node behind a firewall with few peers)
  follows the longest chain as Bitcoin does. The public seed node and the
  default of up to 12 outgoing connections keep normal nodes above 4 once the network has
  enough nodes.
- **A node syncing from zero is not protected** (its tip is old). That is
  intended: otherwise it could never catch up.
- **A long split between two well-connected halves does not heal by itself.**
  After an outage longer than an hour, the owners of the nodes on the weaker
  side repair it once:

  ```sh
  nemberd -maxreorg=1000000      # one start, then stop and start normally again
  # or, without a restart, for a node that followed the wrong chain:
  nember-cli invalidateblock <hash of the first block on the wrong chain>
  ```

  A refused chain is not stored, so `getchaintips` does not show it. The signs
  are the line `forked chain older than max reorganization depth` in
  `debug.log` and peers whose height (`getpeerinfo`, `startingheight`) is
  above the node's own.

Over 20 years
-------------

The rule costs nothing while the network is healthy and cannot change the
supply or block rewards. Its risk is the split above, which needs a person to
act; the repair is one restart, written down here. If the network grows large
enough that an hour of blocks is a small target, or proves stable enough that
splits never happen, the depth can be changed later. That is a node release,
not a fork, and it would be announced and tested on testnet first.
