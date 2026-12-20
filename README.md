# k5g

[![Lint](https://github.com/sporestudio/k5g/actions/workflows/lint.yml/badge.svg?branch=dev)](https://github.com/sporestudio/k5g/actions/workflows/lint.yml)

A personal Kubernetes lab for telco workloads. It builds a reproducible kubeadm
cluster on an Ubuntu VM with Vagrant and Ansible. The next phases run IMS
network functions on that cluster and manage them with a Kubernetes operator
written in Go.

The project is a learning exercise and a public portfolio. It covers three
layers: declarative infrastructure, telco workloads orchestrated on Kubernetes,
and extending Kubernetes with custom operators.

> **Status:** Phase 1 (infrastructure) is complete and released as `v0.1.0`.
> Phase 2 (IMS on Kubernetes) is in progress; see the
> [Phase 2 design](docs/ims/design.md). Phase 3 is planned.

## What you get today

One command creates the VM and installs a working single-node cluster:

| Item | Value |
| --- | --- |
| Node | `k8s-master`: Ubuntu 22.04, 4 vCPU, 6 GiB RAM |
| Node IP | `192.168.56.10` (VirtualBox host-only network) |
| Kubernetes | 1.37, installed with kubeadm |
| Container runtime | containerd 2.x (Docker apt repository) |
| CNI | Calico v3.33 via the Tigera operator, pods on `10.244.0.0/16` |

Every Ansible role ends by checking the real state of what it configured. The
playbook is idempotent: a second run, and a run after a reboot, report
`changed=0`.

## Quick start

You need a Linux host with VirtualBox, Vagrant, Python 3.12 and Poetry, and at
least 6 GiB of free RAM for the VM.

```bash
git clone https://github.com/sporestudio/k5g.git
cd k5g
make setup   # Python dev tools and Ansible collections
make up      # create the VM and install the cluster (about 8 minutes)
make ssh     # open a shell in the VM, then:
kubectl get nodes -o wide
```

See [Getting started](docs/getting-started.md) for the details, including how
to use `kubectl` from your host.

## Roadmap

| Phase | Goal | Status | Milestone |
| --- | --- | --- | --- |
| 1. Infrastructure | kubeadm cluster on a Vagrant VM, configured entirely with Ansible | Complete | `v0.1.0` |
| 2. Telco workloads | IMS on Kubernetes (Kamailio as P/I/S-CSCF, RTPEngine, PyHSS as HSS) and SIP/RTP traffic analysis | In progress | `v0.2.0` |
| 3. Operator | Kubebuilder operator in Go that automates the Phase 2 workloads | Planned | `v0.3.0` |

Each phase builds on the previous one. More detail in the [roadmap](docs/roadmap.md).

## Repository layout

```text
k5g/
├── Makefile            # Entry point: setup, up, provision, verify, lint, destroy
├── pyproject.toml      # Python dev dependencies (Poetry)
├── docs/               # Project documentation
├── charts/             # Helm charts: PyHSS
├── images/             # Container images: PyHSS, RTPEngine
└── infra/              # Phase 1: Vagrant + Ansible
    ├── Vagrantfile
    ├── site.yml        # Main playbook
    ├── group_vars/     # Cluster-wide settings
    └── roles/          # common, containerd, kubernetes, control_plane, flux, k9s
```

## Documentation

| Document | Content |
| --- | --- |
| [Getting started](docs/getting-started.md) | Requirements, install, cluster access, first checks |
| [Architecture](docs/architecture.md) | VM, networks, components and the provisioning flow |
| [Configuration](docs/configuration.md) | Variables and common customizations |
| [Roles](docs/roles/) | Reference for each Ansible role |
| [Operations](docs/operations.md) | Day-to-day commands, VM lifecycle, rebuilding |
| [Troubleshooting](docs/troubleshooting.md) | Known problems and how to fix them |
| [Design decisions](docs/design-decisions.md) | Why the project is built this way |
| [Development](docs/development.md) | Tooling, conventions and contribution workflow |
| [Roadmap](docs/roadmap.md) | Phases, milestones and known gaps |
| [Glossary](docs/glossary.md) | Kubernetes and telco terms used in the docs |

## Tech stack

Vagrant, VirtualBox, Ubuntu 22.04, Ansible (ansible-core, run from a Poetry
virtualenv), kubeadm, containerd, Calico, pre-commit, yamllint and ansible-lint.

## Contributing

Bug reports, small fixes and advice are welcome: see
[Contributing](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).
Report vulnerabilities in private, as the [security policy](SECURITY.md)
explains.

## License

[MIT](LICENSE)
