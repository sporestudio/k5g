# Role: `kubernetes`

Installs the Kubernetes node packages from the official pkgs.k8s.io
repository: kubelet, kubeadm, kubectl, and crictl (from `cri-tools`).

Source: [`infra/roles/kubernetes/`](../../infra/roles/kubernetes/)
Depends on: `containerd`

## Tasks

| File | What it does |
| --- | --- |
| `repo.yml` | Adds the pkgs.k8s.io repository for `v<kubernetes_version>` with `deb822_repository`. Refreshes the apt cache only when the repository changed |
| `install.yml` | Installs kubelet, kubeadm and kubectl (optionally at a pinned patch version), installs `cri-tools`, and sets the apt hold state of the three Kubernetes packages |
| `configure.yml` | Writes `/etc/crictl.yaml` so crictl talks to containerd's socket |
| `service.yml` | Enables kubelet (it is not started here: see the notes) |
| `verify.yml` | Checks versions and runtime connectivity (see [Verification](#verification)) |

## Variables

Defaults from [`defaults/main.yml`](../../infra/roles/kubernetes/defaults/main.yml):

| Variable | Default | Description |
| --- | --- | --- |
| `kubernetes_package_version` | `""` | Exact apt version for kubelet, kubeadm and kubectl, for example `1.37.3-1.1` (list them with `apt-cache madison kubeadm`). Empty means the latest patch of `kubernetes_version` |
| `kubernetes_packages` | `kubelet`, `kubeadm`, `kubectl` | Packages installed at `kubernetes_package_version` and held |
| `kubernetes_pin_packages` | `true` | Put those packages on apt hold |

Group variables used: `kubernetes_version` (repository and expected version)
and `container_runtime_socket` (crictl endpoint).

Internal constants in [`vars/main.yml`](../../infra/roles/kubernetes/vars/main.yml):
the repository and key URLs, the crictl package name (`cri-tools`), the
crictl config path and the kubelet service name.

## Tags

`kubernetes`, `repository`, `installation`, `configuration`, `service`, `verify`.

## Handlers

None.

## Verification

`verify.yml` checks:

1. `kubeadm version` and `kubelet --version` are `v<kubernetes_version>.x`.
2. `crictl info` reports the runtime condition `RuntimeReady` as true, which
   proves crictl reaches containerd through the CRI.

`NetworkReady` is expected to be false at this point: no CNI is installed
until the `control_plane` role runs.

## Notes

- **One repository per minor version.** pkgs.k8s.io has a separate repository
  for each minor release (`.../core:/stable:/v1.37/deb/`). Changing
  `kubernetes_version` points apt to a different repository. The old
  `apt.kubernetes.io` repository is frozen and must not be used.
- **Why the packages are held.** An unplanned `apt upgrade` of kubelet or
  kubeadm can put the node ahead of the control plane, which is an
  unsupported version skew. The hold blocks that. The role installs with
  `allow_change_held_packages`, so an explicit change to
  `kubernetes_package_version` still works.
- **crictl is installed separately.** `cri-tools` is no longer a dependency of
  kubeadm. It also has its own version numbers (1.37.0 while kubeadm is at
  1.37.3), so it is installed without a version and not held.
- **kubelet restarts in a loop before init.** Until `kubeadm init` writes its
  configuration, kubelet exits and systemd restarts it every few seconds. This
  is expected. That is why the role only enables the service and leaves
  starting it to kubeadm.
- **This role installs, it does not upgrade clusters.** Moving an initialized
  control plane to a new minor version must go through `kubeadm upgrade`, not
  through a package change.
