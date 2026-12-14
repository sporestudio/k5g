# Image: `rtpengine`

[RTPEngine](https://github.com/sipwise/rtpengine), the media relay of the
k5g IMS. It packages Debian trixie's `rtpengine-daemon`
`12.5.1.31-1+deb13u1`, unmodified.

`ghcr.io/sporestudio/k5g/rtpengine:12.5.1.31-r1`

## License and source

RTPEngine is licensed under the
[GNU General Public License v3.0](https://github.com/sipwise/rtpengine/blob/master/LICENSE).
Debian publishes the source of the exact package version:
`apt-get source rtpengine=12.5.1.31-1+deb13u1`, or
[sources.debian.org](https://sources.debian.org/src/rtpengine/). The build
recipe in this folder is MIT, like the rest of k5g.

## Why our own build

There is no maintained upstream image. Debian's package is built and
patched by Debian's security team, which beats compiling RTPEngine
ourselves.

## Using it

- **Entrypoint:** `rtpengine --foreground --log-stderr`.
- **Default arguments:** a local instance in userspace mode
  (`--config-file=none --table=-1`), with its NG control port on
  `127.0.0.1:2223/udp`.
- **The chart replaces those arguments** with the node's interface, the NG
  address and the RTP port range.

`--table=-1` disables in-kernel forwarding. The kernel module would need to
be built and loaded on the node, and a lab with a few calls does not need it.

The user is `10001`, created before the package is installed so the package
reuses it.

## Upgrade RTPEngine

1. Set `RTPENGINE_PACKAGE_VERSION` in the Dockerfile to a version from
   `apt-cache policy rtpengine-daemon` in `debian:trixie-slim`.
2. Set `VERSION`: a new upstream version starts at `-r1`; a new Debian
   revision of the same upstream version bumps the revision.

When Debian publishes a security update, the old package leaves the mirror
and the build fails. That failure is the signal to upgrade.
