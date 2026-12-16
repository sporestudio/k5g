# Role: `k9s`

Installs [k9s](https://k9scli.io/), a terminal UI to browse and manage the
cluster, on the node. After `make ssh`, run `k9s`.

Source: [`infra/roles/k9s/`](../../infra/roles/k9s/)
Depends on: `control_plane`

## Why in the VM

k9s is a client, and clients usually live on the workstation. Running it
there would mean copying `admin.conf`, the cluster's admin credentials, out
of the VM. In the VM, k9s reads the kubeconfig that `control_plane` already
gives the `vagrant` user, and anyone who clones the repository gets it with
`make up`. The flux CLI is installed the same way.

k9s rather than [sofka](https://github.com/nklmilojevic/sofka), a newer TUI
written in Rust: sofka started in mid-2026 and releases almost daily, which
makes a pinned version costly to keep up to date.

## Tasks

| File | What it does |
| --- | --- |
| `install.yml` | Downloads the release archive, checked against the release's `checksums.sha256`, into `/opt/k9s/<version>/`, unpacks the binary and links `/usr/local/bin/k9s` |
| `verify.yml` | Checks the installed version and that the `vagrant` user's kubeconfig reaches the API server (see [Verification](#verification)) |

## Variables

Defaults from [`defaults/main.yml`](../../infra/roles/k9s/defaults/main.yml):

| Variable | Default | Description |
| --- | --- | --- |
| `k9s_version` | `0.60.0` | k9s release installed on the node, without the leading `v` |

Internal constants in [`vars/main.yml`](../../infra/roles/k9s/vars/main.yml):
the release URL, the archive name and the install paths.

## Tags

`k9s`, `install`, `verify`.

## Handlers

None.

## Verification

1. `k9s version --short` reports `v<k9s_version>`.
2. `kubectl get --raw /readyz` answers `ok` when run as the connection user
   (`vagrant`), without `become`.

k9s has no non-interactive command that talks to the cluster: `version`,
`info` and `completion` work offline. The second check covers what k9s
needs, the user's `~/.kube/config`, through kubectl, which reads the same
file.

## Notes

- **Upgrades:** bump `k9s_version` and run `make provision`. The new version
  is unpacked next to the old one in `/opt/k9s/` and the link is switched. Old
  versions stay on disk until removed by hand.
- **User settings** (skins, aliases, plugins) live in `~/.config/k9s/` of the
  user who runs it. The role does not manage them. `k9s info` lists the
  paths.
- **Read-only mode:** `k9s --readonly` disables every action that changes
  the cluster. Remember that Flux reverts manual changes to anything it
  manages anyway.
