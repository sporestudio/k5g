# k5g documentation

Documentation for k5g, a Kubernetes lab for telco workloads. For a short
overview of the project, see the [main README](../README.md).

## Using the lab

- [Getting started](getting-started.md): host requirements, first install,
  accessing the cluster from the VM and from your host, first checks.
- [Operations](operations.md): `make` targets, running parts of the playbook,
  VM lifecycle, rebuilding the cluster.
- [Troubleshooting](troubleshooting.md): symptoms, causes and fixes for the
  problems you are most likely to hit.

## Understanding how it works

- [Architecture](architecture.md): the VM, its networks, what runs on the
  node, and how the playbook builds it.
- [Configuration](configuration.md): every cluster-wide variable and how to
  customize the lab.
- Role reference, one page per Ansible role:
  - [common](roles/common.md): OS preparation
  - [containerd](roles/containerd.md): container runtime
  - [kubernetes](roles/kubernetes.md): kubelet, kubeadm, kubectl, crictl
  - [control_plane](roles/control_plane.md): kubeadm init, kubeconfig, Calico
  - [flux](roles/flux.md): flux CLI and the Flux bootstrap from `k5g-gitops`
  - [k9s](roles/k9s.md): terminal UI for the cluster
- [Design decisions](design-decisions.md): the reasoning and trade-offs behind
  the main technical choices.
- [Phase 2 design](ims/design.md): the IMS on Kubernetes, its platform
  components, the GitOps model and the implementation plan.

## Contributing and planning

- [Contributing](../CONTRIBUTING.md): what helps, reporting a bug, proposing a
  change. See also the [Code of Conduct](../CODE_OF_CONDUCT.md) and the
  [security policy](../SECURITY.md).
- [Development](development.md): tooling, linting, Ansible conventions and
  the Git workflow.
- [Roadmap](roadmap.md): phases, milestones and known gaps.
- [Glossary](glossary.md): Kubernetes and telco terms.
