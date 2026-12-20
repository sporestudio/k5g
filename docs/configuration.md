# Configuration

Everything configurable is an Ansible variable. This page explains where the
variables live, lists the cluster-wide ones, and gives recipes for the most
common changes. Each [role page](roles/) lists that role's own variables.

## Where variables live

| Location | Holds | Example |
| --- | --- | --- |
| `infra/inventory.yml` | Connection data only | `ansible_host: 192.168.56.10` |
| `infra/group_vars/all.yml` | Settings shared by every node and by more than one role | `kubernetes_version`, `pod_network_cidr` |
| `infra/group_vars/control_plane.yml` | Settings for the control-plane group | `apiserver_advertise_address` |
| `infra/roles/<role>/defaults/main.yml` | The role's configurable knobs, all documented | `containerd_version` |
| `infra/roles/<role>/vars/main.yml` | The role's internal constants (paths, URLs) | `containerd_config_path` |

Ansible precedence, from lowest to highest, for the locations above: role
`defaults` < `group_vars` < role `vars` < extra vars (`-e`).

In practice:

- **To change a role knob, set it in `group_vars`.** Do not edit the role's
  `defaults/main.yml`. For example, add `containerd_version: "..."` to
  `group_vars/all.yml`. The role keeps its documented default, and your lab
  setting lives in one place.
- **Role `vars` are not meant to be overridden.** They outrank `group_vars`
  on purpose.
- **For a one-off run, use extra vars:**
  `poetry run ansible-playbook site.yml -e common_upgrade_system=false`
  (from `infra/`).

## Cluster-wide variables

### `group_vars/all.yml`

| Variable | Default | Used by | Description |
| --- | --- | --- | --- |
| `ansible_user` | `vagrant` | all | SSH user Ansible connects as |
| `timezone` | `Europe/Madrid` | common | System timezone |
| `ntp_servers` | `0.pool.ntp.org`, `1.pool.ntp.org` | common | NTP servers for systemd-timesyncd |
| `kubernetes_version` | `"1.37"` | kubernetes, control_plane | Kubernetes minor version. Selects the pkgs.k8s.io repository; the latest patch of that minor is installed |
| `cluster_name` | `k5g` | control_plane | kubeadm cluster name; appears in the kubeconfig context `kubernetes-admin@k5g` |
| `container_runtime_socket` | `/run/containerd/containerd.sock` | containerd, kubernetes, control_plane | containerd gRPC socket. containerd listens on it; kubelet and crictl connect to it |
| `pod_network_cidr` | `10.244.0.0/16` | control_plane | Pod network, shared by kubeadm (`podSubnet`) and Calico (IP pool). Must not overlap the node network or the service network (`10.96.0.0/12`) |

### `group_vars/control_plane.yml`

| Variable | Default | Description |
| --- | --- | --- |
| `apiserver_advertise_address` | `192.168.56.10` | IP the API server advertises, also passed to kubelet as `--node-ip`. Must be the host-only IP, not the NAT address |
| `untaint_control_plane` | `true` | Skip the control-plane `NoSchedule` taint so regular pods can run on the single node. Read only by `kubeadm init` |

## Init-time settings

`kubeadm init` reads its configuration once, when the cluster is created.
After that, changing these variables has **no effect** on the running cluster:

- `apiserver_advertise_address`
- `pod_network_cidr`
- `cluster_name`
- `untaint_control_plane`

To apply a new value, rebuild the lab: `make destroy && make up`.
(`pod_network_cidr` also changes the Calico pool, but Calico does not
re-address pods that already have an IP.)

## Recipes

### Pin exact package versions

By default, the latest containerd 2.x and the latest Kubernetes patch for
`kubernetes_version` are installed. To pin them, add this to
`group_vars/all.yml`:

```yaml
containerd_version: "2.4.2-4~ubuntu.22.04~jammy"   # apt-cache madison containerd.io
kubernetes_package_version: "1.37.3-1.1"          # apt-cache madison kubeadm
```

Both packages are on apt `hold`, so `apt upgrade` never changes them. The
roles can still install the version you ask for, because they install with
`allow_change_held_packages`.

### Change the Kubernetes version

The Kubernetes version is tied to two other settings. Change them together,
on a fresh VM:

1. Set `kubernetes_version` in `group_vars/all.yml` (for example `"1.36"`).
2. Set `containerd_sandbox_image` to the pause image that kubeadm expects for
   that version. Check it with `kubeadm config images list` on a node that has
   that kubeadm version.
3. Check that the Calico version supports it. See the
   [Calico requirements page](https://docs.tigera.io/calico/latest/getting-started/kubernetes/requirements).
   v3.33 is tested with Kubernetes 1.35 to 1.37. For 1.34 or 1.35, the CRD
   manifest is `v3_projectcalico_org-v1beta1.yaml` instead of
   `v3_projectcalico_org.yaml` (`control_plane_calico_manifests` in the
   control_plane role's `vars`).
4. Rebuild: `make destroy && make up`.

Upgrading a running cluster is not automated: it must go through `kubeadm upgrade`.
See [Operations](operations.md#upgrades).

### Change the node IP or VM resources

The IP is set in three places, which must agree:

| File | Setting |
| --- | --- |
| `infra/Vagrantfile` | `k.vm.network "private_network", ip: ...` |
| `infra/inventory.yml` | `ansible_host` |
| `infra/group_vars/control_plane.yml` | `apiserver_advertise_address` |

CPU and memory are set in the `Vagrantfile` (`vb.cpus`, `vb.memory`). kubeadm
needs at least 2 CPUs and about 1.7 GiB of RAM; 6 GiB leaves room for the
[Phase 2 workloads](ims/design.md#resource-budget). VirtualBox takes the whole
amount from the host while the VM runs. A change applies on the next boot of
the VM (`make up` after `vagrant halt`).

On Linux, VirtualBox only allows host-only networks in `192.168.56.0/21` by
default. To use another range, list it in `/etc/vbox/networks.conf` on the
host, for example:

```text
* 10.10.0.0/16
```

Then rebuild the lab.

### Use another pod CIDR

Set `pod_network_cidr` in `group_vars/all.yml` before the first install, then
rebuild. Choose a range that does not overlap:

- the host-only network (`192.168.56.0/24`),
- the service network (`10.96.0.0/12`),
- any network your host routes to (VPNs, Docker bridges).

### Keep the control-plane taint

Set `untaint_control_plane: false` in `group_vars/control_plane.yml` before the
first install. Pods without a toleration for
`node-role.kubernetes.io/control-plane` will then stay `Pending`. On a
single-node lab, that means most workloads.

### Skip the system upgrade

The `common` role runs `apt dist-upgrade` on every run. To skip it (for
example, for faster re-runs or strict `changed=0` checks):

```yaml
common_upgrade_system: false
```

### Enable the firewall

The lab keeps ufw disabled (`common_firewall_state: disabled`). With
`enabled`, the `common` role allows SSH, the API server (6443/tcp), the
kubelet API (10250/tcp) and the NodePort range (30000–32767, TCP and UDP),
and denies everything else.

This mode has not been tested together with Calico. Expect to add rules
before relying on it.

### Change Calico settings

The `control_plane` role exposes:

- `control_plane_calico_version`: the Calico release.
- `control_plane_calico_encapsulation`: `VXLAN`, `VXLANCrossSubnet` (default),
  `IPIP`, `IPIPCrossSubnet` or `None`.

When its rendered file changes, the `Installation` resource is re-applied. A
version change downloads the new manifests into a new directory and re-applies
them.

Changes to an existing IP pool (CIDR, encapsulation) have not been tested on a
running cluster. The predictable path is a rebuild.
