# Container images

Images of upstream software that has no usable upstream image. Each folder
packages one program at an exact upstream version. Our own code lives in
[`tools/`](../docs/ims/design.md#layout-of-k5g), not here.

| Image | Upstream | Tag | Why we build it |
| --- | --- | --- | --- |
| [`pyhss`](pyhss/) | [PyHSS](https://github.com/pyhss/pyhss) 2.0.2 | `2.0.2-r1` | Upstream publishes only `latest`, and its image lacks the MySQL driver |
| [`rtpengine`](rtpengine/) | [RTPEngine](https://github.com/sipwise/rtpengine) 12.5.1.31 (Debian trixie) | `12.5.1.31-r1` | No maintained upstream image |

Published as `ghcr.io/sporestudio/k5g/<image>:<tag>`.

## Conventions

- **Tag** = `<upstream version>-r<revision>`, read from the folder's
  `VERSION` file. The revision starts at 1 and goes up on every change to the
  image that keeps the upstream version (a new base image, a fix in the
  Dockerfile). A new upstream version starts again at `-r1`.
- **Tags are immutable.** CI never pushes a tag that already exists, and a
  pull request that changes a published image without a new `VERSION` fails.
- **Pinned inputs:** the base image by digest, the upstream source by tag
  *and* commit (or the exact Debian package version), and every Python
  package in a constraints file.
- **Runtime stage:** no compilers or Git, a non-root user with a fixed UID
  (10001), so Kubernetes can enforce `runAsNonRoot`.
- **No configuration baked in:** the Helm charts mount it.
- Every folder has a `smoke-test.sh` that CI runs against the built image.

## Build and test locally

```sh
docker build -t k5g-pyhss:dev --build-arg IMAGE_VERSION=dev images/pyhss
images/pyhss/smoke-test.sh k5g-pyhss:dev
```

CI (`.github/workflows/images.yml`) builds every image on pull requests and
pushes new tags when they reach `dev`.

## Check that an image is public

The cluster pulls without credentials, so every package must be public. The
first images (`pyhss`, `rtpengine`) were public as soon as CI pushed them:
the packages are linked to this public repository. After the first push of
a new image, check it anonymously:

```sh
image=pyhss tag=2.0.2-r1
token=$(curl -fsS "https://ghcr.io/token?scope=repository:sporestudio/k5g/$image:pull" | jq -r .token)
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $token" \
  -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json' \
  "https://ghcr.io/v2/sporestudio/k5g/$image/manifests/$tag"   # 200 = public
```

If it is private, make it public once: GitHub → Packages → the image →
Package settings → Change visibility → Public.
