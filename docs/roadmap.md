# Roadmap

The project has three phases, done in order. Each phase needs the previous
one and ends with a milestone tag.

| Phase | Milestone | Status |
| --- | --- | --- |
| 1. Infrastructure | `v0.1.0` | Complete (tag pending) |
| 2. Telco workloads on Kubernetes | `v0.2.0` | Planned |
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

Small items left before tagging `v0.1.0`, or soon after:

- **CI workflow.** There is no `.github/workflows/lint.yml` yet, so the lint
  hooks only run locally.
- **`common` has no `verify.yml`.** It is the only role without end-state checks.
- **`common_extra_hosts` is unused.** The variable is declared, but no task
  writes `/etc/hosts` entries yet.
- **pre-commit hooks use remote repositories.** The plan is local hooks that
  run `poetry run ansible-lint` / `yamllint`, so `pyproject.toml` is the only
  place where tool versions are set. pre-commit itself is a Poetry dev
  dependency today; the target is a global install with pipx.
- **No markdownlint hook.** `.markdownlint.yml` exists, but no hook runs it.

## Phase 2: Telco workloads on Kubernetes

**Goal:** run a functional IMS core on the Phase 1 cluster, and learn what is
specific about orchestrating telco workloads on Kubernetes.

Planned components:

- **Kamailio** as P-CSCF, I-CSCF and S-CSCF (SIP signalling)
- **RTPEngine** as the media relay / SBC (RTP)
- **A simplified HSS** (subscriber data)

Planned outcomes:

- SIP registration and calls between test clients through the cluster.
- SIP and RTP traffic captured and analysed with Wireshark (`tcpdump` is
  already on the node).
- NetworkPolicies, powered by Calico, isolating the network functions.

The detailed design will be written when the phase starts. It will live in
`ims/` and in these docs.

## Phase 3: Kubernetes operator in Go

**Goal:** extend Kubernetes with a custom operator that automates the
management of the Phase 2 IMS. A secondary goal is to learn Go.

Planned approach:

- Built with [Kubebuilder](https://book.kubebuilder.io/).
- Custom resources that describe the IMS deployment, reconciled by the operator.
- Developed from the host against the lab cluster, using the kubeconfig
  described in [Getting started](getting-started.md#4-use-the-cluster-from-your-host-optional).

The code will live in `operator/`.
