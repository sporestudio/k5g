# Role: `common`

Prepares the operating system for Kubernetes: packages, hostname, time,
kernel modules, sysctl parameters, swap and firewall.

Source: [`infra/roles/common/`](../../infra/roles/common/)

## Tasks

| File | What it does |
| --- | --- |
| `packages.yml` | Refreshes the apt cache, runs `apt dist-upgrade` (with autoremove and autoclean) if `common_upgrade_system` is true, installs the base packages, and **reboots** the VM if `/var/run/reboot-required` exists (for example, after a kernel update) |
| `hostname.yml` | Sets the hostname to the inventory name (`k8s-master`) |
| `time.yml` | Sets the timezone, writes the NTP servers to `/etc/systemd/timesyncd.conf` and makes sure `systemd-timesyncd` is running |
| `kernel.yml` | Loads `overlay` and `br_netfilter` now, and lists them in `/etc/modules-load.d/k8s.conf` so they load on every boot |
| `sysctl.yml` | Applies the sysctl parameters and persists them in `/etc/sysctl.d/99-k8s.conf` |
| `swap.yml` | Runs `swapoff -a` if swap is active, and comments out swap entries in `/etc/fstab` |
| `firewall.yml` | Installs ufw, then disables it, or enables it with Kubernetes rules, depending on `common_firewall_state` |

## Variables

Defaults from [`defaults/main.yml`](../../infra/roles/common/defaults/main.yml):

| Variable | Default | Description |
| --- | --- | --- |
| `common_base_packages` | curl, wget, vim, git, jq, net-tools, tcpdump, htop, tree, unzip, apt-transport-https, ca-certificates, gnupg, software-properties-common, lsb-release, apt-utils | Packages installed on every node. `tcpdump` is there for traffic analysis |
| `common_kernel_modules` | `overlay`, `br_netfilter` | Kernel modules loaded now and on every boot |
| `common_upgrade_system` | `true` | Run `apt dist-upgrade` on every run |
| `common_disable_swap` | `true` | Turn swap off now and keep it off after reboots |
| `common_sysctl_params` | see below | Kernel parameters, persisted in `/etc/sysctl.d/99-k8s.conf` |
| `common_firewall_state` | `disabled` | `disabled` turns ufw off. `enabled` opens SSH, 6443/tcp, 10250/tcp and NodePorts 30000–32767 (TCP and UDP), and denies the rest |
| `common_extra_hosts` | `[]` | Extra `/etc/hosts` entries. Declared but not yet used by any task |

Sysctl parameters (`common_sysctl_params`):

| Parameter | Value | Why |
| --- | --- | --- |
| `net.bridge.bridge-nf-call-iptables` | 1 | iptables sees bridged traffic, which kube-proxy and network policies rely on |
| `net.bridge.bridge-nf-call-ip6tables` | 1 | Same for IPv6 |
| `net.ipv4.ip_forward` | 1 | The node routes pod traffic. kubeadm's preflight checks require it |
| `net.core.somaxconn` | 1024 | Longer listen queue for busy sockets |
| `net.ipv4.tcp_max_syn_backlog` | 8192 | More half-open connections before SYNs are dropped |
| `fs.inotify.max_user_instances` | 8192 | Many pods and controllers watch files with inotify |
| `fs.inotify.max_user_watches` | 524288 | Same, number of watched files |

Group variables used: `timezone` and `ntp_servers` (see [Configuration](../configuration.md)).

Internal constants in [`vars/main.yml`](../../infra/roles/common/vars/main.yml):
the modules-load and sysctl file paths, and the time sync service name.

## Tags

`common`, `packages`, `hostname`, `timezone`, `kernel`, `modules`, `sysctl`,
`swap`, `firewall`, `ufw`.

## Handlers

- `Reload systemd-timesyncd`: restarts the time sync service when the NTP
  configuration changes.

## Verification

This role does not have a `verify.yml` yet (see [Roadmap](../roadmap.md#known-gaps)).
Part of its outcome is checked indirectly: kubeadm's preflight checks fail if
swap is on or if `net.ipv4.ip_forward` is off.

## Notes

- **Why swap must be off.** kubelet refuses to start while swap is active,
  unless it is explicitly configured for swap (the `NodeSwap` feature). The
  lab does not use that.
- **Why `br_netfilter` and the bridge sysctls.** Without them, traffic
  between pods on a Linux bridge bypasses iptables, and Service and
  NetworkPolicy rules do not apply to it.
- **Persistence.** Modules and sysctls are written to `modules-load.d` and
  `sysctl.d`. Without that, they would be lost on reboot, and the reboot test
  (`vagrant reload` followed by `changed=0`) would fail.
- **Reboot inside the play.** On a fresh VM, the dist-upgrade usually installs
  a new kernel. The role reboots right away and waits for the VM, so every
  later role runs on the final kernel.
- **Strict idempotence.** If Ubuntu publishes updates between two runs, the
  dist-upgrade task reports `changed`. Set `common_upgrade_system: false` when
  you need a clean `changed=0` check.
