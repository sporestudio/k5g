# Role: `containerd`

Installs containerd from Docker's apt repository and configures it as the
Kubernetes container runtime (CRI).

Source: [`infra/roles/containerd/`](../../infra/roles/containerd/)
Depends on: `common`

## Tasks

| File | What it does |
| --- | --- |
| `repo.yml` | Adds the Docker apt repository with `deb822_repository`, which also downloads its GPG key. Refreshes the apt cache only when the repository changed |
| `install.yml` | Installs `containerd.io` (optionally at a pinned version) and sets its apt hold state |
| `configure.yml` | Renders `/etc/containerd/config.toml` from `config.toml.j2` and notifies the restart handler |
| `service.yml` | Enables and starts containerd. Optionally forces a restart. Then **flushes handlers**, so a pending restart happens before the next roles run |
| `verify.yml` | Checks the real runtime state (see [Verification](#verification)) |

## Variables

Defaults from [`defaults/main.yml`](../../infra/roles/containerd/defaults/main.yml):

| Variable | Default | Description |
| --- | --- | --- |
| `containerd_version` | `""` | `containerd.io` apt version. Empty means the latest. Example: `2.4.2-4~ubuntu.22.04~jammy` (list them with `apt-cache madison containerd.io`). Must be 2.0 or later |
| `containerd_systemd_cgroup` | `true` | Use the systemd cgroup driver for runc. Must match kubelet's cgroup driver (`systemd`) |
| `containerd_sandbox_image` | `registry.k8s.io/pause:3.10.2` | Sandbox ("pause") image for every pod. Keep it aligned with the image kubeadm expects for your Kubernetes version |
| `containerd_log_level` | `info` | `trace`, `debug`, `info`, `warn`, `error`, `fatal` or `panic` |
| `containerd_root_dir` | `/var/lib/containerd` | Persistent data: images, snapshots, metadata |
| `containerd_state_dir` | `/run/containerd` | Volatile runtime state (tmpfs) |
| `containerd_pin_package` | `true` | Put `containerd.io` on apt hold so `apt upgrade` never upgrades it under a running cluster |
| `containerd_force_restart` | `false` | Restart containerd on every run. For debugging only: it makes every run report `changed` |

Group variable used: `container_runtime_socket`, the socket containerd listens on.

Internal constants in [`vars/main.yml`](../../infra/roles/containerd/vars/main.yml):
the Docker repository and GPG key URLs, the package name, the config path and
the service name.

## Configuration file

The template writes a containerd 2.x configuration in format version 3:

```toml
version = 3
root = "/var/lib/containerd"
state = "/run/containerd"

[grpc]
  address = "/run/containerd/containerd.sock"

[plugins.'io.containerd.cri.v1.images'.pinned_images]
  sandbox = "registry.k8s.io/pause:3.10.2"

[plugins.'io.containerd.cri.v1.runtime'.containerd.runtimes.runc.options]
  SystemdCgroup = true
```

(Excerpt. See [`templates/config.toml.j2`](../../infra/roles/containerd/templates/config.toml.j2)
for the full file.)

## Tags

`containerd`, `repository`, `installation`, `configuration`, `service`, `verify`.

## Handlers

- `Restart containerd`: runs when the configuration changes. containerd cannot
  reload its config without a restart. A restart does not stop running
  containers, because their shim processes keep them alive.

## Verification

`verify.yml` checks:

1. The containerd socket exists.
2. `ctr version` gets an answer from the daemon.
3. The CRI plugin (`io.containerd.grpc.v1 cri`) is loaded and `ok`, according
   to `ctr plugins ls`.
4. The **effective** configuration (`containerd config dump`) has the expected
   `SystemdCgroup` value and sandbox image.

It ends with a summary: version, CRI status, cgroup driver, sandbox image and socket.

## Notes

- **The package disables CRI.** The `containerd.io` package is built for
  Docker and ships a `config.toml` with `disabled_plugins = ["cri"]`. kubelet
  cannot use containerd until that file is replaced. Verification check 3
  exists to catch exactly that.
- **Cgroup driver mismatch.** If containerd uses `cgroupfs` while kubelet uses
  `systemd`, the node ends up with two cgroup managers. Pods then get killed
  or restarted under memory pressure. Both sides are set to `systemd` here.
- **Why flush handlers.** Handlers normally run at the end of the play, after
  `kubeadm init`. Flushing them in `service.yml` means containerd already runs
  the new config when the `kubernetes` role talks to it.
- **Why config format v3.** Docker's repository ships containerd 2.x. Version
  2.x still accepts format v2, but migrates it on every start and warns that
  some fields are deprecated (for example, `sandbox_image` moved to
  `pinned_images.sandbox`).
- **Why Docker's repository.** Ubuntu 22.04's own `containerd` package is
  older. Docker's `containerd.io` follows upstream releases closely.
