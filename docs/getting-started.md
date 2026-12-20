# Getting started

This guide takes you from a fresh clone to a running single-node cluster,
then shows how to reach it from the VM and from your host.

## Host requirements

| Requirement | Notes |
| --- | --- |
| Linux host, x86_64 | Developed and tested on Arch Linux |
| CPU virtualization (VT-x / AMD-V) | Enabled in the BIOS/UEFI |
| 4 CPU cores and at least 6 GiB of free RAM | The VM takes 4 vCPU and 6 GiB |
| About 10 GiB of free disk | Vagrant box plus the VM disk (about 5 GiB used after install) |
| Internet access | apt repositories, container registries, GitHub (Calico manifests) |
| [VirtualBox](https://www.virtualbox.org/) | Tested with 7.2 |
| [Vagrant](https://developer.hashicorp.com/vagrant) | Tested with 2.4.9 |
| Python 3.12 | The repo pins 3.12.7 in `.python-version` (pyenv) |
| [Poetry](https://python-poetry.org/) | Installs the Python tooling, including `ansible-core` |
| GNU Make | Runs the project's commands |

You do not need a system-wide Ansible. `make setup` installs `ansible-core`
into the project's Poetry virtualenv, and every `make` target uses it.

Optional, to keep the virtualenv inside the repository (the project's convention):

```bash
poetry config virtualenvs.in-project true
```

## 1. Install the tooling

```bash
git clone https://github.com/sporestudio/k5g.git
cd k5g
make setup
```

`make setup` runs `poetry install`, which installs ansible-lint, yamllint and
their dependencies (including `ansible-core`). It then installs the Ansible
collections listed in `infra/requirements.yml` (`community.general`, `ansible.posix`)
and the Git hooks (`pre-commit install`).

## 2. Create the cluster

```bash
make up
```

This runs `vagrant up` through Poetry, so Vagrant's Ansible provisioner uses
the project's `ansible-playbook`. The steps are:

1. Vagrant downloads the `ubuntu/jammy64` box (first time only) and creates
   the `k8s-master` VM with two network interfaces: NAT and host-only
   `192.168.56.10`.
2. Vagrant runs `infra/site.yml`, which applies six roles in order:
   1. `common` upgrades the system (and reboots if a new kernel was installed),
      loads kernel modules, sets sysctl parameters and disables swap.
   2. `containerd` installs and configures the container runtime.
   3. `kubernetes` installs kubelet, kubeadm, kubectl and crictl.
   4. `control_plane` runs `kubeadm init`, installs Calico and waits until
      everything is ready.
   5. `flux` installs Flux, which then deploys what
      [`k5g-gitops`](https://github.com/sporestudio/k5g-gitops) declares.
   6. `k9s` installs k9s, a terminal UI for the cluster.
3. Each role ends with verification tasks. If the play finishes without
   errors, the cluster is up.

A clean run takes about 8 minutes on a typical connection. Most of that time
is the system upgrade and image pulls.

## 3. Use the cluster from the VM

```bash
make ssh
kubectl get nodes -o wide
```

The `vagrant` user already has a kubeconfig in `~/.kube/config`. The current
context is `kubernetes-admin@k5g`. For a terminal UI over the same
kubeconfig, run `k9s` (`k9s --readonly` to browse without changing
anything; `?` lists the keys).

To talk to containerd directly, use `sudo crictl ...`. The containerd socket
is only accessible to root.

## 4. Use the cluster from your host (optional)

The API server listens on `https://192.168.56.10:6443`, which your host can
reach through the host-only network. Copy the kubeconfig out of the VM:

```bash
cd infra
vagrant ssh -c 'cat ~/.kube/config' > ~/.kube/k5g.config
chmod 600 ~/.kube/k5g.config
export KUBECONFIG=~/.kube/k5g.config
kubectl get nodes
```

> This kubeconfig is a cluster-admin credential. Keep it private and out of
> the repository.

Rebuilding the VM creates a new cluster with new certificates. Copy the file
again after every rebuild.

## 5. First checks

```bash
kubectl get nodes -o wide
kubectl get pods -A
kubectl get tigerastatus
```

Expected state:

- The node `k8s-master` is `Ready`, with `INTERNAL-IP` `192.168.56.10`
  and `CONTAINER-RUNTIME` `containerd://2.x`.
- All pods in `kube-system`, `calico-system` and `tigera-operator` are `Running`.
- `tigerastatus/calico` reports `AVAILABLE True`.

```text
NAME         STATUS   ROLES           AGE   VERSION   INTERNAL-IP     ...   CONTAINER-RUNTIME
k8s-master   Ready    control-plane   23m   v1.37.3   192.168.56.10   ...   containerd://2.4.2
```

You can also re-run only the verification tasks of every role:

```bash
make verify
```

## 6. Smoke test

Deploy nginx, expose it on a NodePort and call it from your host:

```bash
kubectl create deployment hello --image=nginx:alpine --port=80
kubectl expose deployment hello --type=NodePort --port=80
kubectl rollout status deployment/hello
curl -I "http://192.168.56.10:$(kubectl get svc hello -o jsonpath='{.spec.ports[0].nodePort}')"
kubectl delete deployment,svc hello
```

A `200 OK` response means that scheduling, the pod network, kube-proxy and
NodePort access from the host all work.

## Next steps

- [Operations](operations.md): stop, restart, re-provision or rebuild the lab.
- [Configuration](configuration.md): change versions, IPs or behaviour.
- [Architecture](architecture.md): what was installed and how it fits together.
