# AGENTS.md

Guide for AI agents (Claude Code, Cursor, etc.) collaborating on this
project. This file describes the project goals, conventions in use, and
how to approach new tasks.

## Project overview

**k5g** is a personal Kubernetes lab focused on deep learning of the
ecosystem, with a strong lean towards the **Telco 5G** domain (fixed and
mobile networks, IMS). The project is a public portfolio (GitHub) and
aims to demonstrate mastery across three distinct layers: declarative
infrastructure, orchestration of real telco workloads on K8s, and
extension of Kubernetes itself via custom operators.

The project has three phases, in execution order:

1. **Phase 1 — Infrastructure.** Installation of a Kubernetes cluster
   (kubeadm) on an Ubuntu Server VM, provisioned with Vagrant and
   configured entirely with Ansible. Full reproducibility: anyone should
   be able to clone the repo and have the cluster running in minutes.
2. **Phase 2 — IMS on Kubernetes.** Deployment of a functional IMS
   infrastructure (Kamailio as P/I/S-CSCF, RTPEngine as SBC, simplified
   HSS) on top of the Phase 1 cluster. Goal: understand the specifics of
   orchestrating telco workloads on K8s and be able to analyze SIP/RTP
   traffic with Wireshark.
3. **Phase 3 — Operator in Go.** Development of a custom operator using
   Kubebuilder to automate management of the Phase 2 IMS. Secondary
   goal: learn Go from scratch (the author comes from Python).

Each phase is a prerequisite for the next, and the repo is versioned by
milestones (v0.1.0 = Phase 1 complete, v0.2.0 = Phase 2, v0.3.0 = Phase 3).

## Repository structure

```text
k5g/
├── AGENTS.md                      # This file
├── CLAUDE.md                      # Imports AGENTS.md for Claude Code
├── README.md                      # Public entry point
├── pyproject.toml                 # Python dependencies (Poetry)
├── poetry.lock
├── .python-version                # 3.12.7 (pyenv)
├── .pre-commit-config.yaml
├── .yamllint.yml
├── .ansible-lint.yml
├── .markdownlint.yml
├── Makefile                       # High-level task orchestrator
│
├── .github/                       # (planned, not created yet)
│   └── workflows/
│       └── lint.yml               # CI: linting + ansible-syntax-check
│
├── docs/                          # Project documentation (index: docs/README.md)
│   └── roles/                     # One reference page per Ansible role
│
├── infra/                         # Phase 1
│   ├── Vagrantfile
│   ├── ansible.cfg
│   ├── inventory.yml
│   ├── site.yml                   # Main playbook
│   ├── requirements.yml           # Ansible collections
│   ├── group_vars/
│   │   ├── all.yml
│   │   └── control_plane.yml
│   └── roles/
│       ├── common/                # System base preparation
│       ├── containerd/            # Container runtime
│       ├── kubernetes/            # kubeadm, kubelet, kubectl
│       └── control_plane/         # kubeadm init + CNI
│
├── ims/                           # Phase 2 (to be created)
│
└── operator/                      # Phase 3 (to be created)
```

## Technical stack and tools

### Virtualization and orchestration

- **Vagrant** with VirtualBox as provider
- **Ubuntu Server 22.04 LTS** (jammy) on the VM
- **Kubernetes 1.37** installed with **kubeadm** (1.34 reached EOL on 2026-10-27)
- **containerd 2.x** (from Docker repos, not Ubuntu's) as CRI, config format v3
- **Calico v3.33** as CNI, installed with the Tigera operator (supports
  NetworkPolicy, useful for Phase 2)

### Configuration and provisioning

- **Ansible** (ansible-core >= 2.16) with modular roles
- Required collections: `community.general`, `ansible.posix`
- Vagrant's Ansible provisioner integrated (mode `ansible`, not `ansible_local`)

### Development environment

- **Python 3.12.7** managed by **pyenv** (`.python-version` pins the version)
- **Poetry** for Python project dependencies (`package-mode = false`)
- Poetry config: `virtualenvs.in-project = true`
- **pipx** for global tools (pre-commit, Poetry itself)
- System: **Arch Linux** with **fish** shell (author)

### Code quality

- **pre-commit** as hook orchestrator (installed globally with pipx)
- **ansible-lint** with `moderate` profile (declared in Poetry)
- **yamllint** with rules compatible with ansible-lint
- **markdownlint** with `line_length: 160`
- The ansible-lint and yamllint hooks are **local hooks** that use
  `poetry run`, not remote hooks — this way versions are managed from
  `pyproject.toml` (single source of truth)

## Ansible conventions

These are not suggestions — they are firm decisions already applied to the
existing code. Any new code must respect them.

### Modules and collections

- **Always use FQCN** (Fully Qualified Collection Name):
  `ansible.builtin.copy`, not `copy`
- Modules living in `ansible.builtin`: `copy`, `file`, `template`,
  `lineinfile`, `blockinfile`, `replace`, `apt`, `systemd`, `service`,
  `command`, `shell`, `debug`, `get_url`, `stat`, `set_fact`, `hostname`,
  `wait_for`, `unarchive`, `dpkg_selections`
- Modules in `community.general`: `timezone`, `modprobe`, `ufw`
- Modules in `ansible.posix`: `sysctl`
- **Always prefer native modules over `command`/`shell`**. If you must use
  `command`, use `creates:`/`removes:` for idempotence
- Use **`ansible.builtin.deb822_repository`** for apt repos (modern format,
  handles GPG keys automatically). Do not use `apt_key` (deprecated) nor
  sequences of `get_url` + `command: gpg --dearmor`

### Role structure

Every role follows this structure:

```text
roles/<name>/
├── defaults/main.yml              # User-configurable variables
├── vars/main.yml                  # Internal non-overridable constants
├── tasks/
│   ├── main.yml                   # Orchestrates imports of other files
│   └── <themed_blocks>.yml        # Separation by responsibility
├── handlers/main.yml              # Restarts, reloads
├── templates/                     # Jinja2 files
└── meta/main.yml                  # Metadata + inter-role dependencies
```

### Variables

- **Role prefix on every local variable**: variables in the `common` role
  are named `common_xxx`. This also applies to `register:`
  (`common_apt_upgrade_result`, not `apt_upgrade_result`)
- **Variable hierarchy**:
  - `roles/<role>/defaults/main.yml` → for 80% of configurable variables
  - `roles/<role>/vars/main.yml` → for internal constants
  - `group_vars/all.yml` → variables transversal to all nodes
  - `group_vars/<group>.yml` → variables specific to one group
  - `inventory.yml` → connection data only
- **Document every default** with comments explaining what it does, what
  values are accepted, and what effect it has
- Use `ansible_facts['fact_name']` instead of `ansible_fact_name`
  (the old pattern is deprecated)

### Tasks

- **Canonical key order**: `name`, `when`, `tags`, `become`, `vars`,
  `block`/module, `register`, `changed_when`, `failed_when`, `notify`
- All tasks must have `name:`
- `name:` in English, descriptive, imperative mood ("Install containerd",
  not "Installing containerd")
- `tags:` on every `import_tasks` in `main.yml` to allow selective execution
- Use **handlers** (not direct tasks) for service restart/reload
- Split tasks into themed files when a role exceeds ~5 tasks

### Privileges

- **`become: true` at play level** (in `site.yml`), not per task.
  The playbook is inherently administrative
- Explicit exceptions with `become_user:` or `become: false` when needed
  (e.g., copying kubeconfig to vagrant's home)
- Vagrant has sudo NOPASSWD, no credential configuration needed

### Idempotence (non-negotiable requirement)

- **Every task must be idempotent**. Running the playbook twice in a row
  must yield `changed=0` on the second run
- **Reboot test**: after restarting the VM, the playbook must still report
  `changed=0`. If anything changes after reboot, it must be reconfigured
  to persist (modules-load.d, sysctl.d, etc.)
- If a tool is not idempotent by nature (`kubeadm init`), wrap it with
  pre-checks (`stat:` + `when:`)
- **Never fight against another system managing the same resource**
  (e.g., don't touch `/etc/hosts` where cloud-init already writes — use
  `blockinfile` with a unique marker to add only your own entries)

## Python/Poetry conventions

- `pyproject.toml` declares development dependencies (ansible-lint,
  yamllint; pre-commit does NOT go here, it goes global via pipx)
- `package-mode = false` because the project is not a packageable library
- Ansible collections are declared in `infra/requirements.yml` and
  installed with
  `ansible-galaxy collection install -r infra/requirements.yml`
- The `Makefile` has a `setup` target that does everything:
  `poetry install && poetry run ansible-galaxy collection install -r infra/requirements.yml`

## Git conventions

### Branches

- `main` is the stable branch
- Working branches with prefix: `feat/`, `fix/`, `chore/`, `cicd/`, `docs/`
- Example: `cicd/configure-linter`, `feat/containerd-role`

### Commits

- **Conventional Commits**: `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`,
  `test:`, `ci:`
- Concise messages, in English, first line < 72 characters
- Optional body explaining the "why" when not obvious
- **Never use `--no-verify`** to skip pre-commit hooks

### Pull Requests

- CI must be green before merge (branch protection enabled)
- One PR per topic; prefer small and frequent PRs
- Semantic tags for milestones: `v0.1.0`, `v0.2.0`, `v0.3.0`

## Expected development flow

### When approaching a new task

1. **Understand before typing**. If it's a new role or a big change,
   first enumerate what the component must do, what variables it will
   expose, what tasks it will have. Discuss design decisions before
   writing YAML
2. **Respect the existing pattern**. Look at how the `common` role is
   built (or `containerd` when it exists) and follow the same conventions
3. **Idempotence as a functional requirement**. It's not "nice to have",
   it's part of the definition of "done"
4. **Post-execution verification**. Every role must end with tasks in
   `verify.yml` that check the actual desired state, not just that tasks
   executed

### Checklist before considering a role done

- [ ] `ansible-playbook site.yml --syntax-check` passes
- [ ] `ansible-lint` without errors (warnings acceptable in `warn_list`)
- [ ] `yamllint` without errors
- [ ] Run playbook: success
- [ ] Run playbook a second time: `changed=0`
- [ ] `vagrant reload` and run again: `changed=0`
- [ ] All `verify.yml` tasks pass
- [ ] `defaults/main.yml` documented with comments
- [ ] Role page in `docs/roles/` updated

## Collaboration tone and philosophy

This project is, among other things, **a deep learning exercise**.
Therefore:

- **Explain the "why" behind decisions**, not just the "what".
  If `deb822_repository` is used instead of `apt_key`, explain why the
  latter is deprecated and what problem the former solves
- **Don't hide trade-offs**. If there are two valid ways to do something,
  present both with pros and cons, and recommend one with justification
- **Anticipate common pitfalls**. If a configuration has a known trap
  (e.g., `SystemdCgroup` in containerd), mention it before it shows up as
  a runtime bug
- **Don't add speculative complexity**. If the project doesn't need to
  support RHEL now, don't add structure for it "just in case". Technical
  debt disguised as professionalism is still debt
- **Correct your own mistakes openly**. If a previous suggestion turns
  out to be suboptimal, say it clearly and propose the improvement

## Current project status

As of this file:

- **Phase 1**: in active development
  - [x] Working Vagrantfile with Ubuntu 22.04 and private network
  - [x] Vagrant + Ansible integration
  - [x] `common` role (system preparation)
  - [x] Linting with pre-commit hooks
  - [ ] CI workflow (`.github/workflows/lint.yml`) — not created yet
  - [x] `containerd` role
  - [x] `kubernetes` role (kubeadm, kubelet, kubectl, crictl)
  - [x] `control_plane` role (kubeadm init + Calico)
  - [x] Phase documentation (`docs/`, `infra/README.md`)

- **Phase 2**: planned, not started
- **Phase 3**: planned, not started

## Useful references

- [Official Kubernetes documentation](https://kubernetes.io/docs/)
- [Ansible module index](https://docs.ansible.com/ansible/latest/collections/)
- [ansible-lint rules](https://ansible.readthedocs.io/projects/lint/rules/)
- [Kubebuilder book](https://book.kubebuilder.io/) (for Phase 3)
- [Kamailio docs](https://www.kamailio.org/docs/) (for Phase 2)
- [Open5GS docs](https://open5gs.org/open5gs/docs/) (for Phase 2)
