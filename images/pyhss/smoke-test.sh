#!/bin/sh
# Smoke test of the PyHSS image: the code is the expected release, the
# compiled modules load, and the image runs as non-root without compilers.
#
# Usage: images/pyhss/smoke-test.sh IMAGE
set -eu

image=$1
expected=2.0.2

version=$(docker run --rm "$image" -c '
import sys
sys.path.insert(0, "../lib")
import MySQLdb, sctp, sqlalchemy  # compiled or optional modules PyHSS needs
from version import pyhss_version
print(pyhss_version)
')
[ "$version" = "$expected" ] || { echo "error: PyHSS $version, expected $expected" >&2; exit 1; }

uid=$(docker run --rm --entrypoint id "$image" -u)
[ "$uid" != 0 ] || { echo "error: the image runs as root" >&2; exit 1; }

if docker run --rm --entrypoint sh "$image" -c 'command -v gcc || command -v git'; then
  echo "error: build tools left in the final image" >&2
  exit 1
fi

echo "ok: PyHSS $version, uid $uid, no build tools"
