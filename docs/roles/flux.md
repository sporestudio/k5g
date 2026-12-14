# Role: `flux`

Installs the flux CLI and bootstraps [Flux](https://fluxcd.io/flux/) from the
GitOps repository [`k5g-gitops`](https://github.com/sporestudio/k5g-gitops).
After this role, everything else in the cluster is deployed by Flux, not by
Ansible.

Source: [`infra/roles/flux/`](../../infra/roles/flux/)
Depends on: `control_plane`

## How Flux gets into the cluster

Flux is installed once, from manifests committed to `k5g-gitops`, and then
manages itself:

```mermaid
flowchart LR
    gitops["k5g-gitops<br/>clusters/lab/flux-system/"]
    role["flux role<br/>(first install only)"]
    flux["Flux controllers<br/>flux-system namespace"]

    gitops -- "raw files, once" --> role
    role -- "kubectl apply" --> flux
    flux -- "pulls main every minute,<br/>applies clusters/lab" --> gitops
```

1. `clusters/lab/flux-system/` in `k5g-gitops` holds two files generated with
   the flux CLI:
   - `gotk-components.yaml`: the namespace, the CRDs and four controllers
     (source, kustomize, helm, notification);
   - `gotk-sync.yaml`: a GitRepository `flux-system` on `main` of
     `k5g-gitops`, and a Kustomization `flux-system` that applies
     `./clusters/lab` with `prune: true`.
2. This role downloads both files and applies them.
3. From then on:
   - source-controller fetches `main` and stores it as an artifact;
   - kustomize-controller builds `clusters/lab/` in a temporary directory and
     applies the result. That folder includes `flux-system/` itself.

   Flux therefore upgrades and repairs itself from Git.

Why not `flux bootstrap github`: see
[design decision 16](../design-decisions.md#16-flux-installed-by-ansible-without-flux-bootstrap) and the
[Phase 2 design](../ims/design.md#bootstrap).

## Tasks

| File | What it does |
| --- | --- |
| `cli.yml` | Downloads the flux CLI release archive, checked against the release's checksums file, into `/opt/flux/<version>/`, unpacks it and links `/usr/local/bin/flux` |
| `bootstrap.yml` | Downloads `gotk-components.yaml` and `gotk-sync.yaml` into `/etc/kubernetes/addons/flux/`. On the first install, or if Flux is missing, it applies the components, waits for the CRDs, then applies the sync |
| `verify.yml` | Waits for the controllers and the first sync, runs `flux check` and checks the CLI version (see [Verification](#verification)) |

## Variables

Defaults from [`defaults/main.yml`](../../infra/roles/flux/defaults/main.yml):

| Variable | Default | Description |
| --- | --- | --- |
| `flux_version` | `2.10.2` | flux CLI installed on the node. Keep it equal to the Flux version of the manifests in `k5g-gitops` |
| `flux_gitops_url` | `https://github.com/sporestudio/k5g-gitops` | Public GitHub repository the bootstrap manifests are read from |
| `flux_gitops_branch` | `main` | Branch or tag the bootstrap manifests are read from. What Flux follows afterwards is set in `gotk-sync.yaml` |
| `flux_cluster_path` | `clusters/lab` | Folder of this cluster in the GitOps repository |
| `flux_ready_timeout` | `300` | Seconds to wait for the controllers and the first sync |

Internal constants in [`vars/main.yml`](../../infra/roles/flux/vars/main.yml):
the CLI release URL and paths, the raw URL of the manifests, the manifests
directory, the `kubectl` command, and the names of the sync objects.

## Tags

`flux`, `cli`, `bootstrap`, `verify`.

## Handlers

None.

## Verification

`verify.yml` waits up to `flux_ready_timeout` for:

1. Every Deployment in `flux-system` to be `Available`.
2. The GitRepository and the Kustomization `flux-system` to be `Ready`. That
   means Flux fetched `k5g-gitops` and applied `clusters/lab/`.

Then it runs `flux check` (Kubernetes version, controllers, CRDs), and
asserts that the CLI is `v<flux_version>`. It ends by printing
`flux get all -A`.

## Notes

- **Ansible bootstraps, Flux owns.** The manifests are downloaded only when
  missing (`get_url` without `force`). They are applied only when that
  download happened or when `source-controller` does not exist. A Flux
  upgrade is a PR in `k5g-gitops` that regenerates `gotk-components.yaml`.
  If Ansible re-applied its copy on every run, it would roll that upgrade
  back. A second run reports `changed=0`.
- **Testing new bootstrap manifests.** Run with
  `-e flux_gitops_branch=<branch>` to read them from a topic branch. Delete
  `/etc/kubernetes/addons/flux/` first if an older copy is there. Flux keeps
  following what `gotk-sync.yaml` says (`main`), so the sync only turns
  `Ready` once the branch is merged.
- **Server-side apply,** as for Calico. The Flux CRDs are too large for the
  annotation that client-side apply writes.
- **The first sync needs `clusters/lab/` on `main`.** Until then the
  Kustomization reports `kustomization path not found`, and the verification
  fails.
- **Inspecting Flux** on the VM: `flux get all -A`,
  `flux tree kustomization flux-system`, `flux events -A`,
  `flux logs --level=error`. See [Operations](../operations.md#gitops-with-flux).
