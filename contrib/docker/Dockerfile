# Runtime image for the node daemon.
#
# The image is built from the packaged Linux release (the .tar.gz produced by
# .github/scripts/06-package.sh), so it contains exactly the binaries that CI
# built and tested. Nothing is compiled here.
#
# Build (from the directory that holds the release tarball):
#   docker build -f contrib/docker/Dockerfile --build-arg TARBALL=<file>.tar.gz -t nember-node .
#
# Defaults are chosen for an Unraid home server:
#   - runs as UID 99 / GID 100 (Unraid's nobody:users), never as root
#   - all data lives in /data (map it to an appdata share)
#   - RPC is not exposed; it only listens inside the container unless the
#     user explicitly configures rpcbind/rpcallowip for their LAN

FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

ARG TARBALL
ARG UID=99
ARG GID=100

# ca-certificates: TLS for any outbound lookups; tini: proper signal handling
# so the node shuts down cleanly and flushes its database on `docker stop`;
# python3: the optional solo pool and block explorer (standard library only).
# apt-get upgrade: Debian security fixes released after the base image was built.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && apt-get install -y --no-install-recommends ca-certificates tini python3 \
 && rm -rf /var/lib/apt/lists/*

COPY ${TARBALL} /tmp/release.tar.gz
RUN mkdir /tmp/release \
 && tar -xzf /tmp/release.tar.gz -C /tmp/release --strip-components=1 \
 && install -m 0755 /tmp/release/bin/nemberd /tmp/release/bin/nember-cli /usr/local/bin/ \
 && rm -rf /tmp/release /tmp/release.tar.gz \
 && nemberd -version | head -n 1

# Optional solo pool (NEMBER_SOLO_POOL=yes) and the entrypoint that starts it.
# Optional block explorer (NEMBER_EXPLORER=yes).
COPY contrib/solo-pool/nember-solo-pool.py /usr/local/bin/nember-solo-pool.py
COPY contrib/explorer/nember-explorer.py /usr/local/bin/nember-explorer.py
# The explorer's fonts (Space Grotesk, SIL OFL), served from /static/.
COPY contrib/explorer/static/ /usr/local/share/nember-explorer/static/
COPY contrib/docker/entrypoint.sh /usr/local/bin/nember-entrypoint
RUN chmod 0755 /usr/local/bin/nember-entrypoint /usr/local/bin/nember-solo-pool.py /usr/local/bin/nember-explorer.py

RUN mkdir -p /data && chown ${UID}:${GID} /data
VOLUME ["/data"]

# P2P ports (mainnet, testnet), the optional solo pool's stratum ports and
# the optional explorer's web ports. RPC ports are intentionally not exposed.
EXPOSE 6362/tcp 16362/tcp 6364/tcp 16364/tcp 6365/tcp 16365/tcp

USER ${UID}:${GID}
WORKDIR /data

HEALTHCHECK --interval=5m --timeout=30s --start-period=10m --retries=3 \
  CMD nember-cli -datadir=/data getblockcount > /dev/null || exit 1

# tini -g: docker stop reaches the node and the pool. Extra arguments go to nemberd.
ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/usr/local/bin/nember-entrypoint"]
