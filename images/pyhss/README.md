# Image: `pyhss`

[PyHSS](https://github.com/pyhss/pyhss), the HSS of the k5g IMS. Built from
the upstream `2.0.2` tag (commit `c2ac03b`), without modifications.

`ghcr.io/sporestudio/k5g/pyhss:2.0.2-r1`

## License and source

PyHSS is licensed under the
[GNU Affero General Public License v3.0 or later](https://github.com/pyhss/pyhss/blob/2.0.2/LICENSE).
This image contains the unmodified source of
[pyhss/pyhss at 2.0.2](https://github.com/pyhss/pyhss/tree/2.0.2) in
`/opt/pyhss`. The build recipe in this folder is MIT, like the rest of k5g.

## Why our own build

- Upstream publishes only `ghcr.io/pyhss/pyhss/pyhss:latest`. Its CI only
  publishes tags that start with `v`, and PyHSS tags have no `v`. A `latest`
  image cannot be pinned.
- `requirements.txt` has no MySQL driver. With `db_type: mysql`, PyHSS builds
  a `mysql://` URL. SQLAlchemy needs `mysqlclient` for it, so the upstream
  image can only use SQLite. This image adds `mysqlclient`.
- Some requirements are unpinned (`aiohttp`, `PyYAML`, ...).
  [`constraints.txt`](constraints.txt) pins every package.

## Using it

The image has no configuration. Mount `config.yaml` at
`/etc/pyhss/config.yaml`, or point `PYHSS_CONFIG` at it. The argument is the
service to run:

| Argument | Service | Port |
| --- | --- | --- |
| `hssService.py` (default) | HSS logic | – |
| `diameterService.py` | Diameter peer (Cx) | 3868/TCP |
| `apiService.py` | REST API and Swagger | 8080/TCP |
| `metricService.py` | Prometheus metrics | 9191/TCP |
| `logService.py` | Log collector | – |

The services talk to each other through Redis (Valkey), set in the
configuration. The upstream `CONTAINER_ROLE` launcher and its `envsubst`
templating are left out: the chart renders the whole configuration. The
upstream launcher also calls `metricsService.py` for the metrics role, a file
that does not exist in 2.0.2.

The user is `10001`, and `/opt/pyhss` is read-only for it. The services log
to stdout, which `kubectl logs` reads. The optional `logService.py` writes
log files under `/var/log` and needs a writable volume there. The lab does
not use it: its database is MariaDB, not a local SQLite file.

## Upgrade PyHSS

1. Read the [changelog](https://github.com/pyhss/pyhss/blob/master/CHANGELOG.md).
2. Set `PYHSS_VERSION` and `PYHSS_COMMIT` (`git rev-parse <tag>^{commit}`)
   in the Dockerfile.
3. Regenerate the constraints: empty `constraints.txt`, build, then
   `docker run --rm --entrypoint /opt/venv/bin/pip <image> freeze --all`,
   without `pip`, `setuptools` and `wheel`, under the header comment.
4. Set `VERSION` to `<new version>-r1`, and the expected version in
   `smoke-test.sh`.
