# Roadmap

The project has three phases, done in order. Each phase needs the previous
one and ends with a milestone tag.

| Phase | Milestone | Status |
| --- | --- | --- |
| 1. Infrastructure | `v0.1.0` | Complete, released |
| 2. Telco workloads on Kubernetes | `v0.2.0` | In progress |
| 3. Kubernetes operator in Go | `v0.3.0` | Planned |

## Phase 1: Infrastructure

**Goal:** a reproducible Kubernetes cluster that anyone can build from a
clone in minutes, configured entirely with Ansible.

Done:

- [x] Vagrant VM with Ubuntu 22.04 and a host-only network
- [x] Vagrant and Ansible integration (provisioner runs from the Poetry virtualenv)
- [x] `common` role: OS preparation
- [x] `containerd` role: container runtime
- [x] `kubernetes` role: kubelet, kubeadm, kubectl, crictl
- [x] `control_plane` role: kubeadm init, kubeconfig, Calico
- [x] Idempotence: `changed=0` on a second run and after a reboot
- [x] Lint hooks with pre-commit (yamllint, ansible-lint)
- [x] `Makefile` and documentation

### Known gaps

Small items left after `v0.1.0`:

- **`common` has no `verify.yml`.** It is the only role without end-state checks.
- **`common_extra_hosts` is unused.** The variable is declared, but no task
  writes `/etc/hosts` entries yet.
- **pre-commit hooks use remote repositories.** The plan is local hooks that
  run `poetry run ansible-lint` / `yamllint`, so `pyproject.toml` is the only
  place where tool versions are set. pre-commit itself is a Poetry dev
  dependency today; the target is a global install with pipx.

## Phase 2: Telco workloads on Kubernetes

**Goal:** run a functional IMS core on the Phase 1 cluster, deployed with
Helm charts and GitOps (Flux) the way production telco platforms are, and
learn what is specific about orchestrating telco workloads on Kubernetes.
5G is left for later.

The full design, including the implementation plan, is in
[Phase 2 design](ims/design.md).

Components:

- **Kamailio** as P-CSCF, I-CSCF and S-CSCF (SIP signalling)
- **PyHSS** as the HSS (Cx over Diameter)
- **RTPEngine** as the media relay
- **Platform:** Flux, local-path-provisioner, External Secrets Operator,
  OpenBao, mariadb-operator

Planned outcomes:

- [x] Phase 2 design written
- [x] CI running the lint hooks
- [x] Flux installed by Ansible and syncing [`k5g-gitops`](https://github.com/sporestudio/k5g-gitops)
- [x] local-path-provisioner, External Secrets Operator and OpenBao running, OpenBao unsealing itself and connected to ESO
- [x] Versioned PyHSS and RTPEngine images, built and pushed to GHCR by CI
- [x] IMS DNS (`ims-dns`) resolving the IMS domain
- [x] mariadb-operator running, with the first secrets flowing from OpenBao
- [x] Helm chart for PyHSS (`charts/pyhss`)
- [ ] HSS with test subscribers
- [ ] SIP registration with Digest-MD5, then AKA
- [ ] Calls between two test UEs, media through RTPEngine
- [ ] SIP, Diameter and RTP captured and analysed with Wireshark
- [ ] NetworkPolicies isolating the network functions
- [ ] Charts published as OCI artifacts and pinned in `k5g-gitops`

## Phase 3: Kubernetes operator in Go

**Goal:** extend Kubernetes with a custom operator that automates the
management of the Phase 2 IMS. A secondary goal is to learn Go.

Planned approach:

- Built with [Kubebuilder](https://book.kubebuilder.io/).
- First step: a `Subscriber` resource that the operator keeps in sync with
  PyHSS through its REST API. It is small, and covers the essentials: a CRD,
  a reconcile loop, status, finalizers. It takes over from `hss-provisioner`.
- Second exercise: `Database`, `User` and `Grant` resources reconciled
  against an existing MariaDB with SQL (`CREATE ... IF NOT EXISTS`, `GRANT`,
  `DROP` on deletion, `ALTER USER` when the password `Secret` changes). It
  adds watching other objects and testing against a real database. The
  server itself (StatefulSet, upgrades, replication, backups) stays with
  mariadb-operator: that is where data can be lost. Whether ours replaces
  that part of mariadb-operator in the lab, or stays an exercise, is decided
  then.
- Then: custom resources that describe the IMS deployment, reconciled by the operator.
- Developed from the host against the lab cluster, using the kubeconfig
  described in [Getting started](getting-started.md#4-use-the-cluster-from-your-host-optional).

The code will live in `operator/`.
