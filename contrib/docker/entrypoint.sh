#!/bin/sh
# Container entrypoint: the node, and optionally the solo pool and the block
# explorer next to it.
#
# NEMBER_SOLO_POOL=yes starts contrib/solo-pool in the same container. It talks
# to the node over RPC on 127.0.0.1 (inside the container only) with the node's
# cookie, and listens for miners on port 16364 (testnet) or 6364 (mainnet).
# Extra pool options can be given in NEMBER_POOL_ARGS.
# NEMBER_EXPLORER=yes starts contrib/explorer the same way, web port 16365
# (testnet) or 6365 (mainnet); extra options in NEMBER_EXPLORER_ARGS. When
# both run, the explorer reads the pool's statistics file, so each address
# page shows what the pool sees from that address.
# The node stays the main process: when it stops, the container stops.
set -e

if grep -qsE '^[[:space:]]*testnet[[:space:]]*=[[:space:]]*1' /data/nember.conf; then
    chain="" cookie=/data/testnet1/.cookie
else
    chain="--mainnet" cookie=/data/.cookie
fi
pool_stats=""
if [ "${NEMBER_SOLO_POOL:-no}" = "yes" ]; then
    pool_stats="--pool-stats /data/pool-stats.json"
fi
if [ "${NEMBER_EXPLORER:-no}" = "yes" ]; then
    (
        while true; do
            # shellcheck disable=SC2086
            python3 -u /usr/local/bin/nember-explorer.py $chain --host 0.0.0.0 \
                --cookie "$cookie" --db /data/explorer.sqlite $pool_stats ${NEMBER_EXPLORER_ARGS:-} \
                || true
            sleep 15
        done
    ) &
fi
if [ "${NEMBER_SOLO_POOL:-no}" = "yes" ]; then
    (
        # Restart the pool if it stops (for example while the node is still starting).
        while true; do
            # shellcheck disable=SC2086
            python3 -u /usr/local/bin/nember-solo-pool.py $chain --host 0.0.0.0 \
                --cookie "$cookie" --stats-file /data/pool-stats.json ${NEMBER_POOL_ARGS:-} \
                || true
            sleep 15
        done
    ) &
fi

exec nemberd -datadir=/data -printtoconsole "$@"
