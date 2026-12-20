# Operations

Day-to-day commands to run, check, stop and rebuild the lab. Run every `make`
target from the repository root.

## Make targets

| Target | Command it runs | Use it to |
| --- | --- | --- |
| `make help` | – | List the targets |
| `make setup` | `poetry install` + `ansible-galaxy collection install -r infra/requirements.yml` + `pre-commit install` + `poetry install` in each `tools/<name>` | Install the tooling and the Git hooks (once, and after dependency changes) |
| `make up` | `poetry run vagrant up` | Create and provision the VM, or boot an existing one |
| `make provision` | `poetry run ansible-playbook -i inventory.yml site.yml` | Re-apply the whole playbook to the running VM |
| `make verify` | same, with `--tags verify` | Re-run only the verification tasks |
| `make syntax` | same, with `--syntax-check` | Check the playbook syntax |
| `make lint` | `pre-commit run --all-files` | Run every lint hook |
| `make test` | `poetry run pyright` + `poetry run pytest` in each `tools/<name>` | Type-check and test the Python tools |
| `make charts` | `charts/validate.sh` | Lint the Helm charts and validate them against the Kubernetes schemas. Needs `helm` and `kubeconform` |
| `make ssh` | `vagrant ssh` | Open a shell in the VM |
| `make destroy` | `vagrant destroy -f` | Delete the VM and everything in it |

## Running parts of the playbook

Every `import_tasks` in a role carries tags, so you can run a subset. From `infra/`:

```bash
poetry run ansible-playbook site.yml --tags containerd          # one role
poetry run ansible-playbook site.yml --tags calico              # Calico only
poetry run ansible-playbook site.yml --tags verify              # all checks
poetry run ansible-playbook site.yml --skip-tags packages       # no apt upgrade
poetry run ansible-playbook site.yml --check --diff --tags configuration   # dry run
```

The tags of each role are listed on its [role page](roles/).

Useful flags:

- `-e var=value` overrides a variable for one run.
- `--list-tasks` and `--list-tags` show what would run.
- `-v` to `-vvv` print more detail.

## GitOps with Flux

Everything after Phase 1 reaches the cluster through Flux, from `main` of
[`k5g-gitops`](https://github.com/sporestudio/k5g-gitops). The `flux` role
installs it once ([Role: flux](roles/flux.md)). To change what runs, open a PR
in `k5g-gitops`. Once it is merged, Flux applies it within a minute or so.
A change made by hand with `kubectl` is reverted at the next reconciliation.

On the VM (`make ssh`), the `flux` CLI is installed:

```bash
flux get all -A                                  # every Flux object and its state
flux tree kustomization flux-system              # what a Kustomization applied
flux events -A                                   # recent reconciliations and errors
flux logs --level=error                          # controller errors
flux reconcile kustomization flux-system --with-source   # sync now, do not wait
flux suspend kustomization <name>                # stop reconciling, to debug by hand
flux resume kustomization <name>                 # hand it back to Flux
```

Flux itself is upgraded from `k5g-gitops` as well (its README, "Upgrade
Flux"). Then bump `flux_version` in the role so the CLI matches.

## Administer OpenBao

OpenBao holds every secret of the lab. It starts, unseals and configures
itself ([design](ims/design.md#openbao-and-external-secrets)), so daily work
needs no administrator. Sign in to look at a secret, to type one by hand, or
to change a policy.

There is no root token and no password. Access to the cluster is the
credential: you ask Kubernetes for a token of the `openbao-admin` service
account, and OpenBao exchanges it for one of its own, valid for an hour.

### Get a token

On the VM (`make ssh`):

```bash
kubectl -n openbao create token openbao-admin --audience openbao \
  | kubectl -n openbao exec -i openbao-0 -- \
      bao write -field=token auth/kubernetes/login role=admin jwt=-
```

It prints the OpenBao token, which starts with `s.`. Treat it as a password:
it can do everything in OpenBao.

### Use the UI

1. On the host, from `infra/`, open a tunnel to the UI and leave it running.
   `Ctrl+C` closes it:

   ```bash
   vagrant ssh -- -t -L 8200:127.0.0.1:8200 kubectl -n openbao port-forward svc/openbao 8200
   ```

2. Open <http://localhost:8200/ui/>, choose the **Token** method and paste
   the token.
3. The secrets are in the `kv` engine, under `<namespace>/<component>`.

A secret typed here exists only in this cluster. If the lab needs it to
start, declare it in `k5g-gitops` with a generator instead
([its rules](https://github.com/sporestudio/k5g-gitops/blob/main/.claude/rules/manifests.md#secrets)).

### Use the CLI

`bao` is in the pod. On the VM, open a shell in it and paste the token when
`bao login` asks for it:

```bash
kubectl -n openbao exec -it openbao-0 -- sh
bao login                                     # saves the token in ~/.vault-token
bao kv list -mount=kv /                       # browse
bao kv get -mount=kv ims/mariadb              # read
bao kv put -mount=kv ims/example password=-   # write, reading the value from the keyboard
rm ~/.vault-token; exit                       # forget the token
```

End the value with `Ctrl+D` twice, not with `Enter`: the line break would
become part of it. `kv put` replaces every field of the secret; `kv patch`
changes only the ones you name.

After a change, External Secrets updates the Kubernetes `Secret` at its next
refresh (`refreshInterval`, one hour by default). To do it now:

```bash
kubectl -n ims annotate externalsecret <name> force-sync=$(date +%s) --overwrite
```

### Change policies, roles or the auth method

They are created by the `initialize` stanzas of the release in `k5g-gitops`,
which run on the first start only. Change them there, so that a new cluster
gets them, and apply the same change by hand to the running one, with
`bao policy write` or `bao write auth/kubernetes/role/<name>`.

## VM lifecycle

| Action | Command (from `infra/`) | Cluster state afterwards |
| --- | --- | --- |
| Stop | `vagrant halt` | Stopped; data kept |
| Start again | `vagrant up` (or `make up`) | Comes back by itself: containerd and kubelet are enabled, and the control plane runs as static pods |
| Reboot | `vagrant reload` | Same as above |
| Re-provision | `make provision` | Playbook re-applied; reports `changed=0` if nothing drifted |
| Delete | `make destroy` | Gone |

`vagrant up` on an existing VM does not re-run the provisioner. Use
`make provision`, or `vagrant up --provision`.

After a reboot, give the node a minute before checking it. kubelet restarts
the static pods first, then Calico and CoreDNS become ready.

## Checking cluster health

```bash
kubectl get nodes -o wide                          # node Ready, IP 192.168.56.10
kubectl get pods -A                                # everything Running
kubectl get tigerastatus                           # calico Available
kubectl get events -A --sort-by=.lastTimestamp     # recent problems
kubectl -n kube-system get cm kubeadm-config -o yaml   # config used by kubeadm init
```

Or interactively, with [k9s](roles/k9s.md):

```bash
k9s                  # starts in the default namespace; `:pods`, `:deploy`, `:events`, ...
k9s -A --readonly    # every namespace, no action that changes the cluster
```

In k9s, `0` shows every namespace, `l` the logs of the selected pod, `d`
describes it, `s` opens a shell in it, and `?` lists the keys.

On the node:

```bash
systemctl status containerd kubelet
journalctl -u kubelet -f
sudo crictl ps -a              # containers seen by the CRI
sudo crictl images
sudo ctr plugins ls | grep cri
apt-mark showhold              # containerd.io kubeadm kubectl kubelet
```

## Testing idempotence

The project's definition of done for a role, run against the real VM:

```bash
make provision   # 1st run: applies changes
make provision   # 2nd run: must report changed=0
cd infra && vagrant reload && cd ..
make provision   # after a reboot: must still report changed=0
make verify      # every check passes
```

If Ubuntu published updates between runs, the `common` dist-upgrade task
reports `changed`. Add `-e common_upgrade_system=false` when you want to
check only the lab's own tasks.

## Rebuilding

The lab is disposable by design. To start from a clean cluster:

```bash
make destroy && make up
```

A clean build takes about 8 minutes. Rebuild after changing any
[init-time setting](configuration.md#init-time-settings), the node IP, the pod
CIDR or the Kubernetes minor version. If you use `kubectl` from the host,
copy the kubeconfig again afterwards (see [Getting started](getting-started.md#4-use-the-cluster-from-your-host-optional)).

`kubeadm reset` inside the VM is possible but not recommended: it leaves CNI
configuration and iptables rules behind. A rebuild is faster and fully
predictable.

## Upgrades

Upgrades of a running cluster are not automated:

- **Patch releases** (for example, 1.37.3 → 1.37.4) and **minor releases**
  (1.37 → 1.38) of a running control plane must follow the
  [kubeadm upgrade procedure](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-upgrade/):
  unhold the packages, upgrade kubeadm, run `kubeadm upgrade apply`, then
  upgrade kubelet and kubectl.
- **containerd** can be upgraded by setting `containerd_version` and running
  `make provision`. The restart does not stop running containers.
- **Calico** can be upgraded by changing `control_plane_calico_version` (check
  compatibility first) and running `make provision`.

For this lab, the usual path is to change the versions and rebuild.
