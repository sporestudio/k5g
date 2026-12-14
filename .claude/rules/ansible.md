---
paths:
  - "infra/**"
---

# Ansible rules

The firm conventions (FQCN, role layout, variable prefixes, key order, idempotence, verification, definition of
done) are in `AGENTS.md` § Ansible conventions. This file adds the practical how-to for `infra/`, with the
patterns and pitfalls already solved in the existing roles. Copy from `containerd` and `control_plane`: they are
the reference roles.

## Running and testing

- Always from the project venv: `make syntax`, `make lint`, `make provision`, `make verify`, or
  `poetry run ansible-playbook site.yml ...` from `infra/` (where `ansible.cfg` lives).
- Iterate on one role with tags: `--tags containerd`, `--tags verify`, `--skip-tags packages` (skips the
  dist-upgrade). `--check --diff` for template-only changes.
- A change is done when it passes the definition of done **on the VM**: two runs (`changed=0` on the second),
  `vagrant reload`, a third run with `changed=0`, `make verify`. Report the real results.
- If Ubuntu publishes updates between runs, `Update system packages` reports `changed`. That's not a bug; use
  `-e common_upgrade_system=false` for a strict check.
- Ask before `make destroy` / `vagrant destroy`. A clean rebuild (`make destroy && make up`, about 8 minutes) is
  the final proof for changes to init-time settings.

## Patterns in use

- **Apt repositories**: `ansible.builtin.deb822_repository` with `signed_by: <key URL>`, register the result and
  refresh the apt cache only `when: <repo>.changed`. Flat repos (pkgs.k8s.io) use `suites: ["/"]` and no
  `components`. The parameter is `architectures` (a list), not `architecture`.
- **Pinned and held packages**: an optional version variable (empty = latest), `apt` with
  `allow_change_held_packages: true`, then `dpkg_selections` with
  `selection: "{{ 'hold' if <role>_pin_package | bool else 'install' }}"` (both directions, no `when`).
- **Config files**: `ansible.builtin.template` with explicit `owner`, `group`, `mode` (quoted, `'0644'`), a
  `# {{ ansible_managed }}` header in the template, and `notify:` a handler. Comment the *why* of non-obvious
  settings inside the template.
- **Handlers needed by later roles**: end `service.yml` with `ansible.builtin.meta: flush_handlers`, so the
  restart happens before the next role uses the service.
- **Non-idempotent commands**: `creates:` (as `kubeadm init` with `creates: /etc/kubernetes/admin.conf`);
  `when:` on a fact (`swapoff` only if `ansible_facts['swaptotal_mb'] > 0`); `changed_when: false` on
  read-only commands; `changed_when: true` on commands that only run when they must change something.
- **kubectl from Ansible**: use `{{ control_plane_kubectl }}` (kubectl with the admin kubeconfig). Apply only
  when the input file changed (registered `get_url` / `template` result) or a `kubectl get` shows the object is
  missing. Use `--server-side` for large manifests (CRDs exceed the client-side annotation limit). Wait for CRDs
  with `kubectl wait --for=condition=Established` before creating their resources.
- **Verification**: `verify.yml` reads the real state (commands with `changed_when: false`) and checks it with
  `ansible.builtin.assert`, `fail_msg` and `quiet: true`, then prints a short summary. A task whose result
  `verify.yml` needs gets `tags: [always]`, so `--tags verify` works alone.
- **Lists built with Jinja**: `set_fact` with a folded scalar (`>-`) whose whole value is one `{{ ... }}`
  expression keeps the native type (a list stays a list).
- **Readiness waits**: `kubectl wait ... --timeout=<n>s`, plus `until`/`retries`/`delay` when the object may
  not exist yet (`kubectl wait` fails at once on a missing object).

## Where things go

- New cluster-wide setting used by more than one role → `group_vars/all.yml`, documented. Group-specific →
  `group_vars/<group>.yml`. A knob of one role → its `defaults/main.yml`. Paths, URLs, package names →
  `vars/main.yml`.
- A new role: `defaults`, `vars`, `tasks/{main,<topic>...,verify}.yml`, `handlers` (if any), `templates`,
  `meta/main.yml` with `min_ansible_version: "2.16"` and a dependency on the previous role. Add it to `site.yml`.
- Settings read only by `kubeadm init` (advertise address, pod CIDR, cluster name, taints) have no effect on an
  existing cluster: say so in their comments, and test them with a rebuild.

## Pitfalls already hit in this repo

- Ansible module `sysctl` with `sysctl_file:` must get the file path, not the params dict.
- `containerd.io` ships `disabled_plugins = ["cri"]`; the template must replace the whole file.
- kubelet and Calico must use the host-only IP (`192.168.56.10`), never the VirtualBox NAT `10.0.2.15`.
- Calico's default pool `192.168.0.0/16` overlaps the Vagrant network; the pool comes from `pod_network_cidr`.
- `cri-tools` is not a kubeadm dependency and has its own versions: install it separately and unversioned.
- Versions are coupled: `kubernetes_version`, `containerd_sandbox_image` (pause) and
  `control_plane_calico_version` must be compatible. Check support and EOL before bumping.

## Docs

Update `docs/roles/<role>.md` with any change to a role's tasks, variables, tags or checks, and the other pages
listed in `AGENTS.md` § Documentation, in the same branch.
