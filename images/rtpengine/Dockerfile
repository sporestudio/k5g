# syntax=docker/dockerfile:1
#
# RTPEngine from Debian's own package, in userspace mode. See README.md for
# why we package it instead of using an upstream image.

# Base image pinned by digest: a tag can be moved, a digest cannot.
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

# Exact Debian package version, security revision included. When Debian
# replaces it with a newer revision, the old one leaves the mirror and this
# build fails: that is the signal to bump it (and the image tag).
ARG RTPENGINE_PACKAGE_VERSION=12.5.1.31-1+deb13u1
ARG IMAGE_VERSION

LABEL org.opencontainers.image.title="rtpengine" \
      org.opencontainers.image.description="RTPEngine ${RTPENGINE_PACKAGE_VERSION} (Debian trixie) for the k5g lab" \
      org.opencontainers.image.version="${IMAGE_VERSION}" \
      org.opencontainers.image.source="https://github.com/sporestudio/k5g" \
      org.opencontainers.image.url="https://github.com/sipwise/rtpengine" \
      org.opencontainers.image.licenses="GPL-3.0-only"

# The user is created first, with a fixed UID, so the package's postinst
# reuses it instead of picking a dynamic one. Kubernetes can only enforce
# runAsNonRoot on a numeric UID.
# Only the daemon: no recording daemon, no perftest (no Recommends).
RUN useradd --system --uid 10001 --user-group --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin rtpengine \
 && apt-get update \
 && apt-get install -y --no-install-recommends "rtpengine-daemon=${RTPENGINE_PACKAGE_VERSION}" \
 && rm -rf /var/lib/apt/lists/*

USER 10001:10001

# NG control protocol (UDP). The RTP port range is set by the chart.
EXPOSE 2223/udp

# --table=-1: userspace forwarding only. The kernel module would need to be
# built and loaded on the node, and the lab's few calls do not need it.
# The default arguments run a local instance; the chart replaces them with
# the node's interface, the NG address and the port range.
ENTRYPOINT ["rtpengine", "--foreground", "--log-stderr"]
CMD ["--config-file=none", "--table=-1", "--interface=127.0.0.1", "--listen-ng=127.0.0.1:2223"]
