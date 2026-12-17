# Architecture

This page describes what Phase 1 builds: the virtual machine, its networks,
the components running on the node, and how the Ansible playbook puts them in
place.

## Overview

```mermaid
flowchart LR
    subgraph host["Host (Linux)"]
        make["make up / make provision"]
        vagrant["Vagrant"]
        ansible["ansible-playbook<br/>(Poetry virtualenv)"]
        kubectl_host["kubectl (optional)"]
    end

    subgraph vbox["VirtualBox"]
        subgraph vm["VM k8s-master · Ubuntu 22.04 · 4 vCPU · 8 GiB"]
            systemd["systemd services<br/>containerd · kubelet"]
            cp["Control plane (static pods)<br/>etcd · kube-apiserver<br/>kube-controller-manager · kube-scheduler"]
            addons["Cluster add-ons<br/>kube-proxy · CoreDNS<br/>Tigera operator · Calico"]
        end
    end

    make --> vagrant
    make --> ansible
    vagrant -- "creates and boots" --> vm
    vagrant -- "runs the provisioner" --> ansible
    ansible -- "SSH 192.168.56.10:22" --> vm
    kubectl_host -- "HTTPS 192.168.56.10:6443" --> cp
```

- **Vagrant** creates the VM from the `ubuntu/jammy64` box and, on the first
  `vagrant up`, runs the Ansible provisioner.
- **Ansible runs on the host** (Vagrant's `ansible` provisioner mode, not
  `ansible_local`) and connects to the VM over SSH on the host-only IP.
- **kubeadm** builds a single-node cluster: the control plane and the
  workloads share the same node.

## Virtual machine

Defined in [`infra/Vagrantfile`](../infra/Vagrantfile):

| Setting | Value |
| --- | --- |
| Box | `ubuntu/jammy64` (Ubuntu 22.04 LTS) |
| Name / hostname | `k8s-master` |
| Resources | 4 vCPU, 8 GiB RAM, 40 GB dynamic disk (box default) |
| Networks | NAT (interface `enp0s3`) and host-only `192.168.56.10` (`enp0s8`) |
| Synced folder | `infra/` mounted at `/vagrant` |
| SSH key | Vagrant's shared insecure key (`config.ssh.insert_key = false`) |

## Networking

```mermaid
flowchart TB
    internet(("Internet"))
    hostpc["Host<br/>192.168.56.1"]

    subgraph node["k8s-master"]
        nat["enp0s3 · NAT<br/>10.0.2.15/24"]
        hostonly["enp0s8 · host-only<br/>192.168.56.10/24<br/>node IP · API :6443 · NodePorts"]
        vxlan["vxlan.calico"]
        pods["Pods<br/>10.244.0.0/16"]
        svcs["Services (virtual IPs)<br/>10.96.0.0/12"]
    end

    nat --> internet
    hostpc <--> hostonly
    pods --- vxlan
    svcs -. "kube-proxy rules" .-> pods
```

| Network | Range | Used for | Set in |
| --- | --- | --- | --- |
| VirtualBox NAT | `10.0.2.15/24` | Internet access from the VM; `vagrant ssh` (port forward to 2222 on the host) | VirtualBox default |
| Host-only | `192.168.56.10/24` | Node IP, API server, NodePorts, Ansible SSH | `Vagrantfile`, `inventory.yml`, `group_vars/control_plane.yml` |
| Pods | `10.244.0.0/16` | Pod IPs, assigned by Calico IPAM in `/26` blocks | `group_vars/all.yml` (`pod_network_cidr`) |
| Services | `10.96.0.0/12` | ClusterIP virtual IPs (`kubernetes` = `10.96.0.1`) | kubeadm default |

Two details matter here:

- **The NAT address is the same on every VirtualBox VM** (`10.0.2.15`), and it
  is the default-route interface. Left alone, kubelet would register that IP
  as the node's `InternalIP`, and Calico could pick it too. The lab prevents
  both: kubelet starts with `--node-ip=192.168.56.10`, and Calico takes the
  node address from the node's `InternalIP`.
- **The pod CIDR must not overlap the host-only network.** Calico's default
  pool, `192.168.0.0/16`, contains `192.168.56.0/24`, so the lab uses
  `10.244.0.0/16` for both kubeadm and Calico.

Calico encapsulates pod traffic with VXLAN only when it crosses subnets
(`VXLANCrossSubnet`). On a single node, pod-to-pod traffic is routed
locally and never encapsulated.

## Components on the node

| Component | Runs as | Namespace | Installed by |
| --- | --- | --- | --- |
| containerd | systemd service | – | `containerd` role |
| kubelet | systemd service | – | `kubernetes` role (started by `kubeadm init`) |
| etcd, kube-apiserver, kube-controller-manager, kube-scheduler | Static pods (`/etc/kubernetes/manifests`) | `kube-system` | `kubeadm init` |
| kube-proxy | DaemonSet | `kube-system` | `kubeadm init` |
| CoreDNS | Deployment | `kube-system` | `kubeadm init` |
| Tigera operator | Deployment | `tigera-operator` | `control_plane` role |
| calico-node, calico-typha, calico-kube-controllers, csi-node-driver | DaemonSets / Deployments | `calico-system` | Tigera operator, from the `Installation` resource |
| source-, kustomize-, helm- and notification-controller | Deployments | `flux-system` | `flux` role once, then Flux itself from `k5g-gitops` |

There is no control-plane taint on the node (`untaint_control_plane: true`),
so regular workloads are scheduled on it.

## Software versions

| Component | Version | Where it is set |
| --- | --- | --- |
| Ubuntu | 22.04 LTS (jammy) | `Vagrantfile` (box) |
| Kubernetes | 1.37, latest patch | `group_vars/all.yml` → `kubernetes_version` |
| containerd | latest 2.x from the Docker repo | `roles/containerd/defaults` → `containerd_version` |
| pause (sandbox) image | 3.10.2 | `roles/containerd/defaults` → `containerd_sandbox_image` |
| crictl (cri-tools) | latest in the Kubernetes repo | `roles/kubernetes/vars` |
| Calico | v3.33.1 | `roles/control_plane/defaults` → `control_plane_calico_version` |
| Flux | v2.10.2 | `k5g-gitops` (`clusters/lab/flux-system/`); the CLI in `roles/flux/defaults` → `flux_version` |
| k9s | v0.60.0 | `roles/k9s/defaults` → `k9s_version` |

These versions depend on each other. See
[Configuration](configuration.md#change-the-kubernetes-version) before
changing any of them.

## Provisioning flow

[`infra/site.yml`](../infra/site.yml) runs one play against the
`control_plane` group with `become: true`. Its roles run in order, and every
role ends by verifying what it configured:

```mermaid
flowchart LR
    common["common<br/>packages · hostname · time<br/>kernel modules · sysctl<br/>swap · firewall"]
    containerd["containerd<br/>repo · install · config<br/>service · verify"]
    kubernetes["kubernetes<br/>repo · install · crictl<br/>kubelet · verify"]
    control_plane["control_plane<br/>kubeadm init · kubeconfig<br/>Calico · verify"]
    flux["flux<br/>CLI · bootstrap<br/>verify"]
    k9s["k9s<br/>install · verify"]

    common --> containerd --> kubernetes --> control_plane --> flux --> k9s
```

Each role also declares the previous one as a dependency in `meta/main.yml`
(`flux` → `control_plane` → `kubernetes` → `containerd` → `common`; `k9s`
also depends on `control_plane`, for the kubeconfig). Ansible runs a
dependency only once per play, so listing the roles explicitly in `site.yml`
does not duplicate any work.

The three steps that are not idempotent by nature have explicit guards:

- `kubeadm init` only runs while `/etc/kubernetes/admin.conf` does not exist.
- `kubectl apply` for Calico only runs when the downloaded manifests or the
  rendered `Installation` change, or when the object does not exist yet.
- `kubectl apply` for Flux only runs on the first install, or when Flux is
  missing. After that, Flux manages itself from Git.

## Files the playbook manages on the node

| Path | Content | Role |
| --- | --- | --- |
| `/etc/modules-load.d/k8s.conf` | `overlay`, `br_netfilter` | common |
| `/etc/sysctl.d/99-k8s.conf` | Kernel parameters for Kubernetes | common |
| `/etc/systemd/timesyncd.conf` | NTP servers | common |
| `/etc/apt/sources.list.d/docker.sources`, `/etc/apt/keyrings/docker.asc` | Docker apt repository (deb822) | containerd |
| `/etc/containerd/config.toml` | containerd config (format v3) | containerd |
| `/etc/apt/sources.list.d/kubernetes.sources`, `/etc/apt/keyrings/kubernetes.asc` | pkgs.k8s.io apt repository (deb822) | kubernetes |
| `/etc/crictl.yaml` | crictl endpoint | kubernetes |
| `/etc/kubernetes/kubeadm-config.yaml` | kubeadm init configuration | control_plane |
| `/etc/kubernetes/addons/calico/<version>/` | Calico CRDs and operator manifests | control_plane |
| `/etc/kubernetes/addons/calico/installation.yaml` | Calico `Installation` resource | control_plane |
| `~vagrant/.kube/config` | Copy of `admin.conf` | control_plane |
| `/opt/flux/<version>/`, `/usr/local/bin/flux` | flux CLI and its link | flux |
| `/etc/kubernetes/addons/flux/` | Flux bootstrap manifests, as first downloaded | flux |
| `/opt/k9s/<version>/`, `/usr/local/bin/k9s` | k9s and its link | k9s |

kubeadm itself writes `/etc/kubernetes/{admin,kubelet,controller-manager,scheduler,super-admin}.conf`,
`/etc/kubernetes/pki/`, `/etc/kubernetes/manifests/` and
`/var/lib/kubelet/kubeadm-flags.env`. That last file holds `--node-ip`.
