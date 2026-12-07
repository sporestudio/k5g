# Infra k5g

Phase 1 of k5g: a single-node Kubernetes cluster (kubeadm) on an Ubuntu 22.04
VM, created with Vagrant and configured entirely with Ansible.

| Component  | Version                         | Source                         |
|------------|---------------------------------|--------------------------------|
| OS         | Ubuntu 22.04 LTS (jammy)        | `ubuntu/jammy64` Vagrant box   |
| Kubernetes | 1.37 (latest patch)             | `pkgs.k8s.io`                  |
| containerd | 2.x (latest)                    | Docker apt repo (`containerd.io`) |
| CNI        | Calico v3.33.1                  | Tigera operator                |

## Layout

```text
infra/
├── Vagrantfile              # VM: 4 vCPU, 8 GiB RAM, 192.168.56.10
├── ansible.cfg
├── inventory.yml            # Connection data only
├── requirements.yml         # Ansible collections
├── site.yml                 # Main playbook
├── group_vars/
│   ├── all.yml              # Cluster-wide: K8s version, pod CIDR, CRI socket
│   └── control_plane.yml    # Advertise address, control-plane taint
└── roles/
    ├── common/              # OS prep: packages, kernel modules, sysctl, swap, time
    ├── containerd/          # Container runtime (CRI)
    ├── kubernetes/          # kubelet, kubeadm, kubectl (+ crictl)
    └── control_plane/       # kubeadm init, kubeconfig, Calico
```

Each role ends with a `verify.yml` that checks the real state (not only that
tasks ran): CRI plugin loaded, cgroup driver, node `Ready`, node IP, etc.

## Requirements

- Vagrant + VirtualBox
- Poetry (dev dependencies, including `ansible-core`) and the Ansible collections:

```bash
make setup
```

## Quick start

From the repository root:

```bash
make up          # vagrant up: creates the VM and runs site.yml
make ssh         # then, inside the VM:
kubectl get nodes -o wide
```

Other targets (`make help`):

| Target           | What it does                                          |
|------------------|-------------------------------------------------------|
| `make provision` | Re-run the playbook against the running VM            |
| `make verify`    | Run only the `verify.yml` tasks of every role         |
| `make syntax`    | `ansible-playbook --syntax-check`                     |
| `make lint`      | All pre-commit hooks (yamllint, ansible-lint, ...)    |
| `make destroy`   | Destroy the VM                                        |

Run a single part with tags, e.g. `poetry run ansible-playbook site.yml --tags containerd`.

## Design notes and known pitfalls

- **Node IP.** VirtualBox gives every VM the same NAT address (`10.0.2.15`) on
  the default-route interface. kubelet is started with
  `--node-ip=192.168.56.10` and Calico detects the node address from the
  node's `InternalIP`, so both use the host-only network.
- **Pod CIDR.** `10.244.0.0/16`, set once in `group_vars/all.yml` and used by
  both kubeadm and Calico. Calico's default (`192.168.0.0/16`) would overlap
  the Vagrant network.
- **containerd config.** The `containerd.io` package ships a config with the
  CRI plugin disabled. The role writes a full config (format v3, containerd 2.x)
  with `SystemdCgroup = true` to match kubelet's `systemd` cgroup driver.
- **Package holds.** containerd and the Kubernetes packages are on apt `hold`,
  so the `dist-upgrade` in the `common` role never upgrades them under a
  running cluster.
- **Idempotence.** `kubeadm init` only runs while `/etc/kubernetes/admin.conf`
  does not exist; Calico manifests are only re-applied when their files
  change. A second run, and a run after `vagrant reload`, report `changed=0`.
- **Init-time settings.** `kubeadm-config.yaml` (and therefore
  `untaint_control_plane`) is only read by `kubeadm init`. Changing it on an
  existing cluster has no effect: run `make destroy && make up` instead.

## Clean up

```bash
make destroy
```
