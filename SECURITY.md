# Security policy

This policy covers [`k5g`](https://github.com/sporestudio/k5g), the images it
publishes, and [`k5g-gitops`](https://github.com/sporestudio/k5g-gitops).

k5g builds a disposable lab on your own machine. **It is not meant for
production,** for real subscribers, or for a network you do not trust.

## Report a vulnerability

Do not open a public issue. Report it in private with GitHub's form:
[Report a vulnerability](https://github.com/sporestudio/k5g/security/advisories/new).
Use the k5g form for `k5g-gitops` too.

Include what is affected (file, version or commit), how to reproduce it, and
what an attacker gains.

One person maintains the project in their spare time, so there is no
guaranteed response time. If the report is confirmed, it is fixed in the
latest version and described in a security advisory, with credit to you unless
you prefer not to be named.

## Supported versions

Only the latest code gets fixes: `dev` in `k5g` and `main` in `k5g-gitops`.
Tagged releases are milestones and get no backports.

## What to report

- A secret in either repository, in its Git history or in an image.
- A way to reach the host or the cluster from outside, beyond what is listed
  below.
- A CI workflow that a pull request could abuse.
- A vulnerability that our Dockerfiles, roles or manifests introduce.

Report a vulnerability in upstream software (Kubernetes, Calico, OpenBao,
PyHSS, RTPEngine and others) to its own project. If k5g pins an affected
version, a normal issue that asks for the update is fine.

## Known and accepted in the lab

These are deliberate choices for a single disposable VM, not vulnerabilities:

| Choice | Why it is accepted, and what production does |
| --- | --- |
| The VM uses Vagrant's public SSH key, and the `vagrant` user has passwordless `sudo` | Only your own host can reach the VM ([host-only network](docs/architecture.md)). Production uses its own keys |
| The node firewall is disabled | Same reason. It can be [enabled](docs/configuration.md#enable-the-firewall), but that mode is not tested with Calico |
| The OpenBao seal key is in the cluster it protects | The lab must start on its own and holds no real secrets. Production unseals with a KMS or an HSM ([design](docs/ims/design.md#openbao-and-external-secrets)) |
| Traffic to OpenBao is plain HTTP | It never leaves the single node. A cluster with more nodes needs TLS |
