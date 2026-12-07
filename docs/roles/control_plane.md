# Role: `control_plane`

Creates the cluster with `kubeadm init`, gives a local user a kubeconfig,
installs the Calico CNI through the Tigera operator, and waits until the
cluster is healthy.

Source: [`infra/roles/control_plane/`](../../infra/roles/control_plane/)
Depends on: `kubernetes`

## Tasks

| File | What it does |
| --- | --- |
| `kubeadm.yml` | Reads the installed kubeadm version, renders `/etc/kubernetes/kubeadm-config.yaml`, validates it with `kubeadm config validate`, runs `kubeadm init` if the cluster does not exist yet, and waits for the API server's `/readyz` |
| `kubeconfig.yml` | Copies `admin.conf` to `~/.kube/config` of `control_plane_kubeconfig_user` (mode `0600`) |
| `cni.yml` | Downloads the Calico manifests, applies the CRDs and the Tigera operator, waits for the `Installation` CRD, then renders and applies the `Installation` resource |
| `verify.yml` | Waits for Calico, the node and the system pods, then checks the node state (see [Verification](#verification)) |

## Variables

Defaults from [`defaults/main.yml`](../../infra/roles/control_plane/defaults/main.yml):

| Variable | Default | Description |
| --- | --- | --- |
| `control_plane_calico_version` | `v3.33.1` | Calico release installed through the Tigera operator. Check Kubernetes compatibility before changing it |
| `control_plane_calico_encapsulation` | `VXLANCrossSubnet` | Pod IP pool encapsulation: `VXLAN`, `VXLANCrossSubnet`, `IPIP`, `IPIPCrossSubnet` or `None` |
| `control_plane_kubeconfig_user` | `{{ ansible_user }}` (`vagrant`) | Local user that gets a copy of the admin kubeconfig |
| `control_plane_ready_timeout` | `600` | Seconds to wait for the node, Calico and system pods. The first run pulls every image, so it is generous |

Group variables used: `apiserver_advertise_address`, `untaint_control_plane`,
`pod_network_cidr`, `cluster_name` and `container_runtime_socket`.

Internal constants in [`vars/main.yml`](../../infra/roles/control_plane/vars/main.yml):
the kubeadm config and `admin.conf` paths, the `kubectl` command used by the
tasks, the Calico manifest URL and directory, and the list of manifests.

## kubeadm configuration

The template [`kubeadm-config.yaml.j2`](../../infra/roles/control_plane/templates/kubeadm-config.yaml.j2)
renders three documents (kubeadm API `v1beta4`):

| Document | Settings |
| --- | --- |
| `InitConfiguration` | Advertise address `192.168.56.10:6443`. Node name from the inventory. CRI socket. `kubeletExtraArgs: node-ip=192.168.56.10`. `taints: []` when `untaint_control_plane` is true |
| `ClusterConfiguration` | `kubernetesVersion` pinned to the installed kubeadm. `clusterName: k5g`. `networking.podSubnet: 10.244.0.0/16` |
| `KubeletConfiguration` | `cgroupDriver: systemd`, matching containerd |

## Calico installation

1. Download `v3_projectcalico_org.yaml` (CRDs) and `tigera-operator.yaml`
   into `/etc/kubernetes/addons/calico/<version>/`.
2. Apply both with `kubectl apply --server-side`, only if a file was newly
   downloaded or the `tigera-operator` Deployment does not exist.
3. Wait until the CRD `installations.operator.tigera.io` is `Established`.
4. Render `/etc/kubernetes/addons/calico/installation.yaml` from
   [`calico-installation.yaml.j2`](../../infra/roles/control_plane/templates/calico-installation.yaml.j2):
   - an IP pool on `pod_network_cidr`, `/26` blocks, the chosen
     encapsulation and outgoing NAT;
   - `nodeAddressAutodetectionV4: kubernetes: NodeInternalIP`.
5. Apply it only if the rendered file changed or the `Installation` does not exist.

The operator then deploys calico-node, typha, kube-controllers and the CSI
node driver into `calico-system`.

## Tags

`control_plane`, `kubeadm`, `kubeconfig`, `cni`, `calico`, `verify`. The
"Read installed kubeadm version" task is also tagged `always`, because
`verify.yml` needs its result. That way `--tags verify` works on its own.

## Handlers

None.

## Verification

`verify.yml` waits up to `control_plane_ready_timeout` for:

1. `tigerastatus/calico` to be `Available`, retrying while the operator has not created it yet.
2. The node to be `Ready`.
3. Every pod in `kube-system` to be `Ready`.

Then it asserts that:

- the node's `InternalIP` equals `apiserver_advertise_address`, and not the NAT address;
- the kubelet version equals the installed kubeadm version;
- the node has no taints, when `untaint_control_plane` is true.

It ends by printing `kubectl get nodes,pods -A -o wide`.

## Notes

- **`kubeadm init` runs once.** It is not idempotent: a second run fails its
  preflight checks. The task uses `creates: /etc/kubernetes/admin.conf`, so it
  only runs on a node that was never initialized. As a result, changes to the
  kubeadm configuration after the first run have no effect. See
  [Init-time settings](../configuration.md#init-time-settings).
- **`kubernetesVersion` is pinned.** If it is left empty, kubeadm looks up
  `stable-1` on the Internet and could pick a version other than the
  installed binaries.
- **The NAT address trap.** Without `node-ip`, kubelet registers
  `10.0.2.15`, the VirtualBox NAT address shared by every VM. The
  verification asserts the right IP.
- **Server-side apply.** The Calico CRD bundle is about 3.5 MB. Client-side
  `kubectl apply` stores the whole object in an annotation that is limited to
  256 KiB, so it fails. The Calico docs use `kubectl create`, which fails on
  a second run. Server-side apply works for both the first install and
  re-applies.
- **Idempotence with kubectl.** `kubectl apply` cannot tell Ansible whether
  something changed. Each apply only runs when its input changed (new download
  or new render) or the object is missing. That keeps a second run at `changed=0`.
- **Why kubectl instead of the `kubernetes.core.k8s` module.** That module
  needs the Python Kubernetes client on the target, and Ubuntu's packaged
  client is too old for it. Plain `kubectl` with explicit guards avoids the
  extra dependency.
- **The kubeconfig is a cluster-admin credential.** It is copied with mode
  `0600`. In Kubernetes 1.29 and later, `admin.conf` belongs to the
  `kubeadm:cluster-admins` group, not to `system:masters`. The break-glass
  credential is `super-admin.conf`, which stays root-only on the node.
