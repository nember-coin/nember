Nember proof-of-work policy
===========================

> Approved by the project owner on 2026-11-28.

Nember is mined with graphics cards, old ones included. **Specialized mining
hardware (ASICs, and FPGAs built for EmberPow) is not welcome on Nember.** If
it appears, the proof-of-work algorithm will be changed so that it stops
working. This document says how, so that the response is predictable, public
and never one person's private decision.

No algorithm can be ASIC-proof forever. What a GPU coin can do is make
specialized hardware unprofitable to build and be ready to make it worthless
quickly. Monero changed its algorithm every six months in 2018–2019 and then
moved to RandomX; Ravencoin moved from X16R to X16Rv2 in 2019 and to KAWPOW
in 2020 after specialized hardware appeared. Both show that such hardware can
come back after a change, so a project has to be ready to act again.

1. What EmberPow is
-------------------

EmberPow is KAWPOW (ProgPoW 0.9.4) with Nember's own hash signature, its own
epoch seed and a fixed 2.5 GB DAG (see `doc/CHANGES.md`). The random program
changes every 3 blocks, which makes fixed-function hardware hard to build. The
fixed DAG keeps 4 GB cards mining for good.

2. The commitment
-----------------

- If specialized hardware for EmberPow is found to mine on Nember, or is
  offered for sale, Nember changes its proof of work with a hard fork.
- The change makes the hardware useless and keeps ordinary GPUs working,
  including 4 GB cards.
- This commitment is stated publicly, so that nobody can expect to earn back
  the cost of building such hardware.

3. What counts as evidence
--------------------------

Any one of these opens an investigation:

1. A public announcement, sale or pre-order of hardware that mines EmberPow
   (or plain KAWPOW with a claimed path to EmberPow) clearly more efficiently
   than GPUs.
2. A large, lasting share of the network hashrate (for example over 20% for
   more than two weeks) that cannot be explained by GPU miners, rental
   services or pools.
3. Technical signs in found blocks or pool shares (nonce or timing patterns)
   that GPU miners do not produce.
4. A credible report from a pool operator or researcher.

The investigation, the data used and its conclusion are published as a GitHub
issue. Suspicion alone is not enough for a fork; the evidence is shown.

4. How a change is made
-----------------------

1. **Prepared in advance.** The node and the miner keep the code paths that
   EmberPow already changed (hash signature, epoch seed) easy to change and
   covered by tests, so a new variant needs new constants and new test
   vectors, not new mining code. The new constants are chosen only when a
   fork is needed, so they cannot be known in advance.
2. **Public notice:** at least **4 weeks** before activation (at least
   **2 weeks** if specialized hardware is already mining). The notice states
   the evidence, the change and the activation block height.
3. **Testnet first:** the change runs on a public testnet, opened for it, with test vectors
   in the node and the miner before mainnet.
4. **Activation by block height,** announced to pools and exchanges with the
   new miner release and its checksums.
5. **Recorded** in `doc/CHANGES.md`: what changed, why, the evidence and how
   it was tested.

5. What a change may never do
-----------------------------

- Change the supply, the block reward or the halving schedule.
- Add a premine, a developer fee or any hidden payment.
- Exclude 4 GB GPUs (the DAG stays at most 2.5 GB).
- Favour any miner, pool or hardware vendor.

6. Who decides
--------------

Until Nember has several maintainers, the project owner decides after the
public notice and comment period above. Once there are several maintainers,
a change needs a majority of them. In every case the evidence, the discussion
and the decision are public.

7. Review
---------

This policy is reviewed at least every two years and whenever the mining
hardware market changes, for example when a new memory type makes 4 GB
cards rare. Changes to this policy follow the same public process.
