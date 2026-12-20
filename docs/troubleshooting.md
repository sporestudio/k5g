# Troubleshooting

Known problems, grouped by when they show up. Each entry gives the symptom,
the cause and the fix.

## Creating the VM

### The host-only IP is rejected

**Symptom:** `vagrant up` fails with a message saying the IP address
configured for the host-only network is not within the allowed ranges.

**Cause:** on Linux, VirtualBox only allows host-only networks in
`192.168.56.0/21` unless told otherwise.

**Fix:** keep the default `192.168.56.10`, or list your range in
`/etc/vbox/networks.conf` (for example `* 10.10.0.0/16`). See
[Change the node IP](configuration.md#change-the-node-ip-or-vm-resources).

### The VM does not start

**Symptom:** VirtualBox reports a VT-x/AMD-V error, or the VM fails to boot.

**Cause:** CPU virtualization is disabled, or another hypervisor holds it.

**Fix:** enable virtualization in the BIOS/UEFI, and stop other hypervisors
(KVM, VMware) while the lab runs.

### The VM stops by itself

**Symptom:** `vagrant status` shows `aborted`, and nobody stopped the VM.

**Cause:** usually the host ran out of memory and its kernel killed
VirtualBox, the largest process. Check it on the host with
`journalctl -k | grep -i "out of memory"`.

**Fix:** close programs on the host and run `make up`. If it stopped during
the first install, run `make provision` too. If it happens again, lower
`vb.memory` in the [`Vagrantfile`](../infra/Vagrantfile).

## Connecting with Ansible

### SSH authentication fails

**Symptom:** `UNREACHABLE` with `Permission denied (publickey)`.

**Cause:** Ansible could not find Vagrant's insecure key. `ansible.cfg` expects
`~/.vagrant.d/insecure_private_keys/vagrant.key.rsa`, which recent Vagrant
versions create. The Vagrantfile sets `config.ssh.insert_key = false`, so
the VM keeps accepting that shared key.

**Fix:** check that the file exists. On older Vagrant versions the key is
`~/.vagrant.d/insecure_private_key`: point `private_key_file` in
`infra/ansible.cfg` to it.

### `Could not get lock /var/lib/dpkg/lock-frontend`

**Symptom:** an apt task fails on the first run of a fresh VM.

**Cause:** Ubuntu's `unattended-upgrades` runs right after boot and holds the
dpkg lock. The apt module only waits a limited time for it.

**Fix:** wait a minute and run `make provision` again. Re-running is safe:
the tasks that already converged just report `ok`.

## containerd

### "Check that the CRI plugin is loaded" fails

**Cause:** containerd is still running the package's default config, which
disables the CRI plugin. Either the template was not written, or containerd
was not restarted.

**Check:**

```bash
sudo ctr plugins ls | grep cri
grep -n disabled_plugins /etc/containerd/config.toml
journalctl -u containerd --since "10 min ago"
```

**Fix:** `make provision`. If the config file is right but the plugin is
still missing, look for TOML errors in `journalctl -u containerd`.

### `crictl: permission denied`

**Cause:** the containerd socket is only accessible to root.

**Fix:** use `sudo crictl ...`.

## kubeadm and kubelet

### kubelet is "activating (auto-restart)" before the cluster exists

This is expected. Until `kubeadm init` writes its configuration, kubelet exits
and systemd restarts it. Once the cluster exists, it runs normally.

### `kubeadm init` fails its preflight checks

**Symptom:** errors such as `[ERROR Swap]`, `[ERROR FileContent--proc-sys-net-ipv4-ip_forward]`
or `[ERROR Port-6443]`.

**Cause:** swap is on or forwarding is off (the `common` role did not run or
was skipped), or a previous `kubeadm init` failed halfway and left state
behind.

**Fix:** re-run the whole playbook (`make provision`), not only the
`control_plane` tags. After a half-finished init, rebuilding is the cleanest
option: `make destroy && make up`.

### The node registered the IP `10.0.2.15`

**Symptom:** `kubectl get nodes -o wide` shows `INTERNAL-IP 10.0.2.15`, and
the control_plane verification fails on the node IP.

**Cause:** kubelet started without `--node-ip`, so it took the NAT address.

**Check:** `sudo cat /var/lib/kubelet/kubeadm-flags.env` should contain
`--node-ip=192.168.56.10`.

**Fix:** the IP is fixed at `kubeadm init`. Correct
`apiserver_advertise_address` and rebuild.

## Calico and pod networking

### The node stays `NotReady`

**Cause:** the CNI is not ready yet. The node only becomes `Ready` when
Calico is running.

**Check:**

```bash
kubectl get tigerastatus
kubectl -n calico-system get pods
kubectl -n tigera-operator logs deploy/tigera-operator --tail=50
```

**Fix:** on a first install, pulling images takes a while. If pods are in
`ImagePullBackOff`, check the VM's Internet access. If the operator logs
report an invalid `Installation`, check `pod_network_cidr`.

### "Wait for Calico to be available" times out

**Cause:** image pulls are slow, or a Calico pod is crashing.

**Fix:** check the pods as shown above. On slow connections, raise
`control_plane_ready_timeout` (default 600 seconds).

### `no matches for kind "Installation"`

**Cause:** the `Installation` was applied before its CRD was registered. The
role waits for the CRD to be `Established` before applying it, so this
should only happen with manual `kubectl` commands.

**Fix:** `kubectl wait --for=condition=Established crd/installations.operator.tigera.io`,
then apply again.

## GitOps

### A Flux Kustomization fails after a reboot with `failed calling webhook`

For example: `ClusterSecretStore/openbao dry-run failed ... failed calling
webhook "validate.clustersecretstore.external-secrets.io" ... connection refused`.

**Cause:** after a reboot, Flux reconciles every Kustomization at once. A
dependency still shows the `Ready` condition from before the reboot, so
`dependsOn` does not hold the next layer back while the webhook of ESO or
mariadb-operator is starting.

**Fix:** none needed. Flux retries every two minutes (`retryInterval`), and
the next attempt succeeds once the webhook runs, about four minutes after
boot on the lab. To retry now: `flux reconcile kustomization <name>`.

## Idempotence

### A second run does not report `changed=0`

Find the task that changed:

```bash
make provision 2>&1 | grep -B1 '^changed'
```

- **`Update system packages`**: Ubuntu published updates since the last run.
  This is legitimate. Use `-e common_upgrade_system=false` for strict checks.
- **`Force containerd restart`**: `containerd_force_restart` is set to `true`.
- **Any other task**: this is a bug in the role. Each task must converge.

## Accessing the cluster from the host

### `connection refused` or timeout to `192.168.56.10:6443`

The VM is stopped, or the host-only interface is down. Run `vagrant status`
and `make up`.

### `x509: certificate signed by unknown authority`

The kubeconfig on your host belongs to a previous build of the cluster. Copy
it again (see [Getting started](getting-started.md#4-use-the-cluster-from-your-host-optional)).

## Logs and diagnostics

| What | Command |
| --- | --- |
| kubelet logs | `journalctl -u kubelet -f` |
| containerd logs | `journalctl -u containerd -f` |
| Containers, including control-plane ones | `sudo crictl ps -a` |
| Logs of a container | `sudo crictl logs <id>` |
| Cluster events | `kubectl get events -A --sort-by=.lastTimestamp` |
| Effective containerd config | `sudo containerd config dump` |
| kubeadm init configuration | `sudo cat /etc/kubernetes/kubeadm-config.yaml` |
