# Design decisions

The main technical choices of the project, with their context and
trade-offs. Each entry records what was decided and why, so later changes can
be made knowingly.

## 1. A kubeadm cluster on a VM, not kind, minikube or k3s

**Decision:** install upstream Kubernetes with kubeadm on an Ubuntu VM.

**Why:** the project is about learning how a real cluster is built.
kubeadm exposes every piece (container runtime, kubelet, static control-plane
pods, certificates, CNI), and it is the same path used for many production
clusters. A VM also gives the telco workloads in Phase 2 a real network
interface to work with.

**Trade-off:** slower (about 8 minutes per build) and heavier (8 GiB of RAM)
than kind or k3s.

## 2. Vagrant with Ansible running on the host

**Decision:** Vagrant creates the VM. Ansible runs on the host (provisioner
mode `ansible`, not `ansible_local`) from the project's Poetry virtualenv.

**Why:** the playbook stays independent of Vagrant. It only needs an SSH
host, so it can target any Ubuntu machine. Running from the Poetry
virtualenv pins the `ansible-core` version for everyone (`make up` wraps
Vagrant in `poetry run` for that reason).

**Trade-off:** the host needs Python and Poetry.

## 3. containerd from Docker's repository, config written from a template

**Decision:** install `containerd.io` from Docker's apt repository and
replace its configuration with a full template, in containerd 2.x format v3.

**Why:** Ubuntu 22.04's own containerd package is older. A complete template
is easier to review and keep stable than `containerd config default` piped
through `sed`, and it overrides the package's `disabled_plugins = ["cri"]`.
Format v3 is containerd 2.x's native format. Older formats are migrated at
every start, with deprecation warnings.

**Trade-off:** the role requires containerd 2.0 or later, and the template
must follow containerd's config changes.

## 4. `deb822_repository` for apt repositories

**Decision:** declare the Docker and Kubernetes repositories with
`ansible.builtin.deb822_repository`.

**Why:** `apt_key` is deprecated: it adds keys to a global keyring that every
repository trusts. A `get_url` + `gpg --dearmor` sequence takes several tasks
and is hard to make idempotent. `deb822_repository` writes the modern
`.sources` format and stores each repository's key on its own, referenced with
`Signed-By`, in a single idempotent task.

## 5. Systemd cgroup driver on both sides

**Decision:** `SystemdCgroup = true` in containerd and `cgroupDriver: systemd`
in kubelet.

**Why:** systemd already manages cgroups on Ubuntu. If the runtime and
kubelet use different drivers, the node has two views of resource usage, and
pods get evicted or restarted under memory pressure.

## 6. Packages on apt hold

**Decision:** hold `containerd.io`, `kubelet`, `kubeadm` and `kubectl`, and
install them with `allow_change_held_packages`.

**Why:** the `common` role upgrades the system on every run. Without holds, a
routine run could upgrade the runtime or kubelet under a running cluster,
or create an unsupported version skew. With `allow_change_held_packages`, an
explicit version change in the variables still works.

## 7. Kubernetes 1.37

**Decision:** target Kubernetes 1.37 (latest patch from pkgs.k8s.io).

**Why:** the original target, 1.34, reached end of life on 2026-10-27.
1.37 is the newest release, supported until October 2027, and Calico v3.33
is tested against it (1.35 to 1.37).

## 8. Calico through the Tigera operator

**Decision:** install Calico with the Tigera operator and configure it with
an `Installation` resource.

**Why:** Calico supports NetworkPolicy, which Phase 2 will use to isolate
telco functions. With the operator, the configuration is one declarative
resource, and the operator handles the rollout and upgrades of the Calico
components. The manifest-based install is a long, version-specific YAML file.

**Trade-off:** one more component (the operator) to understand.

## 9. Pod CIDR `10.244.0.0/16`

**Decision:** use `10.244.0.0/16` for pods, defined once in `group_vars`
and shared by kubeadm and Calico.

**Why:** Calico's default pool, `192.168.0.0/16`, overlaps the Vagrant
host-only network `192.168.56.0/24`. Defining the CIDR once keeps kubeadm's
`podSubnet` and Calico's pool from drifting apart.

## 10. Pin the node IP to the host-only network

**Decision:** pass `--node-ip` to kubelet through kubeadm, and make Calico
detect the node address from the node's `InternalIP`.

**Why:** VirtualBox gives every VM the same NAT address, `10.0.2.15`, on the
default-route interface. Without this, kubelet and Calico would pick that
address: the node would advertise an IP that no other machine can reach, and
pod traffic would break as soon as a second node joins.

## 11. No control-plane taint, set at init

**Decision:** `taints: []` in kubeadm's `InitConfiguration` when
`untaint_control_plane` is true.

**Why:** on a single node, workloads must be able to run on the control
plane. Setting it at init keeps the configuration declarative. A
`kubectl taint ... -` task after init would need extra logic to stay
idempotent.

**Trade-off:** like every other init-time setting, changing it later has no
effect. Rebuild instead.

## 12. Idempotence guards for tools that are not idempotent

**Decision:**

- `kubeadm init` runs with `creates: /etc/kubernetes/admin.conf`.
- `kubectl apply` runs only when its input file changed or the object is missing.
- The containerd restart handler is flushed before the next roles run.

**Why:** the project requires `changed=0` on a second run and after a reboot.
These tools cannot report "no change" by themselves, so the playbook decides
when to call them.

**Trade-off:** if an apply fails right after its input file changed, the next
run does not retry it, because the file no longer looks changed. A rebuild,
or touching the file, triggers it again.

## 13. `kubectl` commands instead of the `kubernetes.core` collection

**Decision:** manage cluster objects with `kubectl` through
`ansible.builtin.command`.

**Why:** the `kubernetes.core.k8s` module needs the Python Kubernetes client
on the target or the controller. Ubuntu 22.04's packaged client is too old,
and installing it with pip on the node adds a dependency just for two
resources. With `kubectl` and explicit guards (decision 12), there is no extra
dependency.

**Trade-off:** the idempotence logic is written by hand.

## 14. Every role ends with real verification

**Decision:** each new role ends with a `verify.yml` that checks the
resulting state, not just that tasks ran.

**Why:** "the task succeeded" is not the same as "the system works". For
example, containerd can be running with CRI disabled. The checks catch such
cases right where they happen, instead of three roles later. `make verify`
re-runs all of them at any time.

## 15. Helm charts and GitOps in two repositories

**Decision:** from Phase 2 on, each network function is a Helm chart in
`k5g`, and a second repository, `k5g-gitops`, declares what runs in each
cluster. Flux applies it. Details in the [Phase 2 design](ims/design.md#two-repositories).

**Why:** it is how production telco platforms on Kubernetes are run, and the
point of the project is to learn that model end to end. Separating code from
deployment state makes every change in the cluster a reviewable,
revertible commit.

**Trade-off:** two repositories to keep in step, and a change to a chart
takes two PRs (chart, then the version bump in `k5g-gitops`).

## 16. Flux, installed by Ansible without `flux bootstrap`

**Decision:** Flux, not Argo CD. Its manifests are committed to
`k5g-gitops` and applied by an Ansible role.

**Why:** Flux is a set of plain controllers with no UI to run, which suits an
8 GiB VM, and its HelmRelease objects map one to one to Helm releases.
Skipping `flux bootstrap` means the cluster only needs read access to a
public repository: no token, no deploy key, and anyone can still build the
lab from a clone. Ansible applies the manifests only on the first install;
after that Flux manages itself from Git, so an upgrade is a PR in
`k5g-gitops`.

**Trade-off:** no web UI, and Flux upgrades mean regenerating its manifests
by hand.

## 17. OpenBao and External Secrets Operator for secrets

**Decision:** OpenBao is the source of truth for secrets; External Secrets
Operator (ESO) copies them into Kubernetes `Secret`s.

**Why:** secrets never touch Git, and the lab practises the same path real
platforms use. The alternatives that encrypt secrets into Git (SOPS, Sealed
Secrets) are simpler but teach a different model. OpenBao rather than
HashiCorp Vault, the first choice: the API is the same, its license is open
source (MPL 2.0, while Vault moved to the BSL in 2023), and it can unseal and
initialize itself from its configuration file, see
[decision 20](#20-no-bootstrap-tool-for-openbao).

**Trade-off:** the heaviest option, and Vault is the better-known name. The
seal key stays inside the cluster it protects, which is only acceptable
because the lab holds no real secrets.

## 18. `hostNetwork` for the P-CSCF and RTPEngine

**Decision:** the two functions that face the UEs bind directly on the
node's host-only address.

**Why:** SIP and SDP carry IP addresses inside the messages, and RTP needs a
port range; Kubernetes Services translate addresses and expose single
ports. See [Phase 2 design](ims/design.md#why-the-p-cscf-and-rtpengine-use-hostnetwork).

**Trade-off:** one P-CSCF per node, possible port conflicts on the node, and
NetworkPolicies do not apply to these pods.

## 19. PyHSS as the HSS

**Decision:** use [PyHSS](https://github.com/pyhss/pyhss) 2.0.2 for
subscriber data and the Cx interface.

**Why:** it implements the Cx requests the CSCFs send (UAR, SAR, LIR, MAR),
supports both Digest-MD5 and AKA, stores data in MariaDB, and has a REST API
for provisioning. It is also the HSS of the IMS setup in
[docker_open5gs](https://github.com/herlesupreeth/docker_open5gs), a
reference this lab draws on.

**Trade-off:** the upstream image has no version tags, so the project builds
its own.

## 20. No bootstrap tool for OpenBao

**Decision:** OpenBao and ESO initialize, unseal and configure everything from
manifests. The project's own tool for that, `vault-bootstrap`, was written for
Vault and removed before it was ever deployed.

**Why:** each of its jobs already exists in a component the lab runs anyway:
OpenBao's `seal "static"` and `initialize` stanza, and ESO's `Password`
generator and `PushSecret` with `updatePolicy: IfNotExists`. The tool also
needed the root token in a `Secret`; now OpenBao revokes it after the first
start. Keeping code that nothing uses is debt, even when it is tested. It
stays in the Git history, up to commit `e49974c`.

**Trade-off:** the `initialize` stanza runs only once, so a later change of
policies or roles is made by hand as administrator, or by recreating
OpenBao's volume. The tool converged them continuously. That is enough here
because few clients talk to OpenBao directly: the rest get `Secret`s from ESO.

## 21. mariadb-operator instead of a database chart

**Decision:** MariaDB runs through
[mariadb-operator](https://github.com/mariadb-operator/mariadb-operator): a
`MariaDB` object for the server, and `Database`, `User` and `Grant` objects
for each network function, all in `k5g-gitops`.

**Why:** with a database chart, databases, users and grants come from init
scripts that run on the first start only. Adding a user later means doing it
by hand, outside Git. The operator reconciles them like any other object: a
`User` added in Git appears in MariaDB, and one removed disappears. It is also
an example of the pattern the Phase 3 operator follows.

**Trade-off:** one more controller to run and upgrade (with its
webhook and certificate controller), and two charts, because Helm does not
upgrade CRDs shipped inside a chart. One shared server instead of one per
network function saves memory on the lab VM; separate users keep each
function out of the others' data.

## 22. PyHSS and Valkey in one pod

**Decision:** the [`pyhss` chart](../charts/pyhss/README.md) runs the PyHSS
services and their Valkey queue as containers of a single pod. There is no
separate Valkey release.

**Why:** PyHSS 2.0.2 expects its services on one host. The metrics service
ignores the configured Redis address and always connects to `127.0.0.1:6379`.
The metrics and API services also look up queues by hostname, while the others
name them after the Diameter `OriginHost`. Containers of a pod share the
network and the hostname, so setting `hostnameOverride` to the `OriginHost`
makes everything match without patching PyHSS. Valkey serves nobody else and
holds only messages in transit (subscribers are in MariaDB). Inside the pod it
needs no password, Service or NetworkPolicy.

**Trade-off:** the services cannot be scaled or restarted separately, and an
upgrade stops the HSS for a few seconds. The alternatives were the official
[Valkey chart](https://github.com/valkey-io/valkey-helm), good but with
replication and persistence that a transient queue does not need, and a patched
PyHSS image, which the project would have to maintain.
