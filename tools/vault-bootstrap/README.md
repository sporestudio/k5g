# Tool: `vault-bootstrap`

Lab-only reconcile loop that keeps Vault initialized, unsealed and
configured. It runs as a Deployment next to Vault, so the cluster survives a
VM reboot without a person typing an unseal key. See
[Vault and External Secrets](../../docs/ims/design.md#vault-and-external-secrets)
in the Phase 2 design for where it fits.

`ghcr.io/sporestudio/k5g/vault-bootstrap:<version>`, where `<version>` is the
`version` in [`pyproject.toml`](pyproject.toml).

> **Lab only.** The unseal key and the root token are stored in a Kubernetes
> `Secret` inside the cluster that Vault protects, and the tool works with
> the root token. Both defeat the purpose of sealing. Production uses
> auto-unseal (cloud KMS or HSM) and short-lived, scoped tokens.

## What a pass does

Every `VAULT_BOOTSTRAP_INTERVAL` seconds (10 by default):

1. **Credentials.** If Vault is not initialized, it makes sure the `Secret`
   exists first, then initializes Vault with one key share and saves the
   unseal key and the root token in it. If saving fails, the credentials stay
   in memory and the next pass retries the save. If Vault is initialized but
   no credentials are stored, the pass fails: the keys are lost and only
   deleting Vault's volume recovers the lab.
2. **Unseal** when Vault is sealed.
3. **KV v2** engine at `kv_mount`. A mount of another type at that path is an
   error, never replaced.
4. **Kubernetes auth** enabled at `kubernetes/`, and its `kubernetes_host`
   set. Vault uses its own service account to review tokens, so its service
   account needs `system:auth-delegator` (the chart's `authDelegator`).
5. **Policies** and **Kubernetes auth roles**, written when missing or
   different.
6. **Generated secrets**: a random password (letters and digits) for every
   key of every `generated` path that does not exist yet. The write uses KV v2
   check-and-set (`cas=0`), so an existing secret is never overwritten, even
   by a race.

Nothing is ever deleted: removing a policy, a role or a generated path from
the configuration leaves it in Vault. A pass changes nothing when Vault
already matches, and it logs one line per change it makes. Secrets are never
logged.

## Configuration

Environment variables:

| Variable | Required | Meaning |
| --- | --- | --- |
| `VAULT_ADDR` | yes | Vault's address, for example `http://vault.vault.svc:8200` |
| `VAULT_BOOTSTRAP_CONFIG` | yes | Path of the desired-state file (a mounted ConfigMap) |
| `VAULT_BOOTSTRAP_NAMESPACE` | yes | Namespace of the credentials `Secret` (the pod's own, from the downward API) |
| `VAULT_BOOTSTRAP_SECRET` | yes | Name of the credentials `Secret` |
| `VAULT_BOOTSTRAP_INTERVAL` | no | Seconds between passes, default `10` |
| `VAULT_BOOTSTRAP_HEALTH_PORT` | no | Port of `/healthz` and `/readyz`, default `8080` |

The Kubernetes API is reached with the pod's service account
(`KUBERNETES_SERVICE_HOST`, the mounted token and CA). It needs `get` and
`patch` on the credentials `Secret` (by `resourceNames`) and `create` on
`secrets` in its namespace; nothing else.

The desired state is a YAML file. Unknown keys, policies used by a role but
not declared, duplicates and invalid names are rejected before any change:

```yaml
kv_mount: kv
kubernetes_auth:
  kubernetes_host: https://kubernetes.default.svc
  roles:
    - name: external-secrets
      service_accounts: [external-secrets]
      namespaces: [external-secrets]
      policies: [external-secrets-read]
      token_ttl: 3600          # seconds, optional
policies:
  external-secrets-read: |
    path "kv/data/*" { capabilities = ["read"] }
generated:
  - path: mariadb/root       # kv/data/mariadb/root
    keys: [password]
    length: 32               # optional, at least 16
```

The credentials `Secret` holds two keys, `unseal-key` and `root-token`.

## Running

```text
vault-bootstrap          # loop until SIGTERM or SIGINT
vault-bootstrap --once   # one pass, then exit
```

| Exit code | Meaning |
| --- | --- |
| 0 | Stopped by a signal, or `--once` and the pass succeeded |
| 1 | `--once` and the pass failed |
| 2 | Invalid environment or desired-state file |

A failed pass in the loop is logged and retried on the next one. The health
server (not started with `--once`) answers:

- `/healthz`: 200 while passes keep finishing, whatever their result; 503
  when none has finished for `max(60, 6 × interval)` seconds. Use it as the
  liveness probe.
- `/readyz`: 200 when the last pass succeeded. Use it as the readiness
  probe.

## Development

`make setup` creates the tool's virtualenv in `.venv/`. From the repository
root:

| Task | Command |
| --- | --- |
| Pyright strict and pytest (coverage of at least 90 %) | `make test` |
| Ruff and every other hook | `make lint` |

The tests drive the real clients against in-memory fakes of the Vault and
Kubernetes APIs ([`tests/fakes.py`](tests/fakes.py)) through
`httpx.MockTransport`: only the network edge is replaced.

The image builds from this folder and has a smoke test:

```sh
docker build -t vault-bootstrap:dev tools/vault-bootstrap
tools/vault-bootstrap/smoke-test.sh vault-bootstrap:dev
```

The [Tools workflow](../../.github/workflows/tools.yml) runs the same checks
on pull requests and pushes new versions to GHCR from `dev`. Published tags
are immutable: any change to `src/`, the `Dockerfile` or `poetry.lock` needs
a new `version` (SemVer) in `pyproject.toml`, and CI fails otherwise.

## Design choices

- **`httpx`, not `hvac` and the `kubernetes` client.** The tool calls a dozen
  endpoints. Plain HTTP keeps the image small, the types strict (both
  clients are untyped or loosely typed), and lets the tests fake the APIs at
  the transport layer.
- **A loop, not a Job.** Vault seals again on every restart, so unsealing
  is not a one-off task. A Deployment notices within one interval.
- **One key share.** Shamir sharing protects against a single person
  holding the key. In the lab one `Secret` holds whatever is created, so more
  shares add nothing.
