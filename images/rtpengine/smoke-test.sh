#!/bin/sh
# Smoke test of the RTPEngine image: the daemon starts in userspace mode,
# runs as non-root, and answers a ping on the NG control protocol.
#
# Usage: images/rtpengine/smoke-test.sh IMAGE
set -eu

image=$1
name=rtpengine-smoke-$$

docker run -d --name "$name" "$image" > /dev/null
trap 'docker rm -f "$name" > /dev/null' EXIT

# NG messages are bencoded after a cookie: "d7:command4:pinge" is
# {"command": "ping"}, and the reply must be {"result": "pong"}.
reply=""
for _ in 1 2 3 4 5 6 7 8 9 10; do
  reply=$(docker exec "$name" bash -c '
    exec 3<>/dev/udp/127.0.0.1/2223
    printf "smoke d7:command4:pinge" >&3
    timeout 1 dd bs=512 count=1 <&3 2>/dev/null' || true)
  [ -n "$reply" ] && break
  sleep 1
done
[ "$reply" = "smoke d6:result4:ponge" ] || {
  echo "error: no pong from RTPEngine (got: '$reply')" >&2
  docker logs "$name" >&2
  exit 1
}

uid=$(docker exec "$name" id -u)
[ "$uid" != 0 ] || { echo "error: the image runs as root" >&2; exit 1; }

echo "ok: RTPEngine $(docker run --rm "$image" --version 2>&1), uid $uid, NG ping answered"
