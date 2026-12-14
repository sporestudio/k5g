#!/bin/sh
# Smoke test of the vault-bootstrap image: the entry point runs, rejects a
# missing configuration with exit code 2, and runs as non-root.
#
# Usage: tools/vault-bootstrap/smoke-test.sh IMAGE
set -eu

image=$1

docker run --rm "$image" --help > /dev/null

status=0
docker run --rm "$image" --once 2> /dev/null || status=$?
[ "$status" = 2 ] || { echo "error: expected exit code 2 without configuration, got $status" >&2; exit 1; }

uid=$(docker run --rm --entrypoint id "$image" -u)
[ "$uid" != 0 ] || { echo "error: the image runs as root" >&2; exit 1; }

echo "ok: vault-bootstrap starts, exit code 2 without configuration, uid $uid"
