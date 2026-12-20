# AGENTS.md

Instructions for AI coding agents (Claude Code, Cursor, and similar) working on
this repository. They cover the project's goals, the conventions the code
already follows, and the expected way of working. `CLAUDE.md` imports this file.

Documentation for humans lives in [`docs/`](docs/README.md). This file links
to it instead of repeating it.

Claude Code also loads the path-scoped rules in [`.claude/rules/`](.claude/rules/)
when it works on matching files. They add detail to this file; when they
disagree, this file wins and the rule must be fixed. Hooks in
[`.claude/hooks/`](.claude/hooks/) enforce some rules automatically (see
[Development: Claude Code](docs/development.md#claude-code)). When a hook
blocks something, follow its message; do not work around it.

**Language:** everything committed to the repository is written in English:
code, comments, documentation and commit messages. The author may talk to you
in Spanish. Reply in the language you are addressed in.

## Project

**k5g** is a personal Kubernetes lab with a focus on telco workloads (IMS,
5G). It is both a learning exercise and a public portfolio on GitHub. It aims
to show skill at three levels: declarative infrastructure, orchestration of
real telco workloads on Kubernetes, and extending Kubernetes with custom
operators.

The work is split into three phases, done in order. Each phase builds on the
previous one and ends with a milestone tag:

| Phase | Scope | Milestone |
| --- | --- | --- |
| 1. Infrastructure | kubeadm cluster on an Ubuntu VM, created with Vagrant and configured entirely with Ansible. Anyone must be able to clone the repo and get a running cluster in minutes | `v0.1.0` |
| 2. IMS on Kubernetes | A functional IMS (Kamailio as P/I/S-CSCF, PyHSS as HSS, RTPEngine as media relay) on the Phase 1 cluster, deployed with Helm charts and GitOps (Flux). Goal: learn what is specific about telco workloads on Kubernetes, and analyze SIP, Diameter and RTP traffic with Wireshark. 5G comes later | `v0.2.0` |
| 3. Operator in Go | A Kubebuilder operator that automates the management of the Phase 2 IMS. Secondary goal: learn Go (the author comes from Python) | `v0.3.0` |

**Current status:** Phase 1 is complete and released as `v0.1.0`. Phase 2
is in progress: the design is written in
[`docs/ims/design.md`](docs/ims/design.md), implementation follows its plan.
Phase 3 has not started. Open items are tracked in
[`docs/roadmap.md`](docs/roadmap.md#known-gaps). Keep that page and this
section up to date when the status changes.

## Repository map

```text
k5g/
├── AGENTS.md                 # This file
├── CLAUDE.md                 # Imports AGENTS.md for Claude Code
├── .claude/                  # Claude Code: settings, hooks, agents, path-scoped rules
├── README.md                 # Public landing page
├── CONTRIBUTING.md           # For outside contributors; links to docs/development.md
├── CODE_OF_CONDUCT.md        # Contributor Covenant 2.1
├── SECURITY.md               # Private reports, scope, accepted lab weaknesses
├── Makefile                  # Entry point for every common task
├── pyproject.toml            # Python dev dependencies (Poetry, package-mode = false)
├── poetry.lock
├── .python-version           # 3.12.7 (pyenv)
├── .pre-commit-config.yaml   # Git hooks
├── .yamllint.yml
├── .ansible-lint.yml         # profile: moderate
├── .markdownlint.yml         # 160-character lines
├── .github/                  # CI workflows, issue forms
├── docs/                     # Documentation (index: docs/README.md)
│   └── roles/                # One reference page per Ansible role
├── charts/                   # Phase 2: our Helm charts (pyhss)
├── images/                   # Phase 2: images of upstream software (pyhss, rtpengine)
└── infra/                    # Phase 1
    ├── Vagrantfile           # VM k8s-master: 4 vCPU, 6 GiB, 192.168.56.10
    ├── ansible.cfg
    ├── inventory.yml         # Connection data only
    ├── requirements.yml      # Ansible collections
    ├── site.yml              # Main playbook
    ├── group_vars/
    │   ├── all.yml           # Cluster-wide settings
    │   └── control_plane.yml
    └── roles/
        ├── common/           # OS preparation
        ├── containerd/       # Container runtime (CRI)
        ├── kubernetes/       # kubelet, kubeadm, kubectl, crictl
        ├── control_plane/    # kubeadm init, kubeconfig, Calico
        ├── flux/             # flux CLI and the Flux bootstrap from k5g-gitops
        └── k9s/              # k9s, terminal UI for the cluster
```

`images/` holds the Dockerfiles that package upstream software (PyHSS,
RTPEngine); see [its README](images/README.md) for the tag and pinning rules.
`charts/` holds our Helm charts; see [its README](charts/README.md).
Planned, not created yet: for Phase 2 `tools/` (our own Python code, each tool
with its own `pyproject.toml`, `.venv/`, tests, Dockerfile and README),
`tests/` (SIPp scenarios); for Phase 3 `operator/`. See the [Phase 2 design](docs/ims/design.md#layout-of-k5g).

A second repository, [`k5g-gitops`](https://github.com/sporestudio/k5g-gitops),
cloned next to this one (`../k5g-gitops`), declares what Flux deploys in each
cluster (`clusters/lab/`, `infrastructure/`, `apps/`). It is public and
must never contain secrets. It has its own `AGENTS.md` and `.claude/` rules:
follow them when you work there. The `flux` role installs Flux from it once;
from then on Flux manages itself from its `main` branch
([Role: flux](docs/roles/flux.md)).

## Stack

| Component | Version | Notes |
| --- | --- | --- |
| Vagrant + VirtualBox | 2.4 / 7.2 tested | The Ansible provisioner runs on the host (`ansible` mode, not `ansible_local`) |
| Ubuntu | 22.04 LTS (jammy) | `ubuntu/jammy64` box |
| Kubernetes | 1.37 | kubeadm, packages from pkgs.k8s.io |
| containerd | 2.x | `containerd.io` from Docker's apt repo, config format v3 |
| Calico | v3.33.1 | Installed with the Tigera operator; provides NetworkPolicy for Phase 2 |
| Flux | v2.10.2 | Manifests in `k5g-gitops`; the `flux` role installs it once and the CLI |
| ansible-core | >= 2.16 (2.21 in the venv) | Collections: `community.general`, `ansible.posix` |

Phase 2 components (Flux, OpenBao, Kamailio, PyHSS, ...) and their versions are
listed in the [Phase 2 design](docs/ims/design.md#platform-components).

Versions depend on each other: the Kubernetes version, the pause image and the
Calico version must be compatible. Before pinning or bumping a version, check
that it is still supported (Kubernetes 1.34, the original target, had already
reached end of life). See [Change the Kubernetes version](docs/configuration.md#change-the-kubernetes-version).

## Environment and commands

- **Host:** Arch Linux with the fish shell. The Makefile and the docs use
  POSIX shell syntax.
- **Python tooling:** Python 3.12.7 (pyenv) and Poetry, with the virtualenv in
  `.venv/` (`virtualenvs.in-project = true`). Poetry itself is installed with
  pipx.
- **Always run Ansible from the project virtualenv:** use `make`,
  `poetry run ansible-playbook`, or `.venv/bin/ansible-playbook`. Do not use
  the system `ansible-playbook`. Run playbook commands from `infra/`, where
  `ansible.cfg` lives.

| Task | Command (from the repo root) |
| --- | --- |
| Install tooling and collections | `make setup` |
| Create and provision the VM | `make up` |
| Re-apply the playbook | `make provision` |
| Run only the verification tasks | `make verify` |
| Syntax check | `make syntax` |
| All lint hooks | `make lint` |
| Type-check and test the Python tools | `make test` |
| Lint and validate the Helm charts | `make charts` |
| Shell in the VM | `make ssh` |
| Delete the VM | `make destroy` |

Working with the lab VM:

- The VM is `k8s-master` at `192.168.56.10`. In the VM, `kubectl` works as
  the `vagrant` user. crictl needs `sudo`.
- The lab is disposable, but the VM may hold work in progress. **Ask before
  running `make destroy` or `vagrant destroy`.**
- Never commit credentials: kubeconfigs, keys, tokens.

## Ansible conventions

These are firm decisions, already applied across the existing code. New code
must follow them. `containerd` and `control_plane` are the most complete
reference roles.

### Modules

- Always use fully qualified names: `ansible.builtin.copy`, not `copy`.
- Where the modules in use come from:
  - `ansible.builtin`: `apt`, `assert`, `command`, `copy`, `deb822_repository`,
    `debug`, `dpkg_selections`, `file`, `get_url`, `getent`, `hostname`,
    `meta`, `reboot`, `replace`, `set_fact`, `stat`, `systemd`, `template`,
    `unarchive`, `wait_for`.
  - `community.general`: `modprobe`, `timezone`, `ufw`.
  - `ansible.posix`: `sysctl`.
- Prefer native modules over `command`/`shell`. When `command` is unavoidable,
  make it idempotent (see [Idempotence](#idempotence)). Read-only commands
  get `changed_when: false`.
- Declare apt repositories with `ansible.builtin.deb822_repository`, which
  also manages the signing key. Never use `apt_key` (deprecated: it trusts a
  key for every repository), nor `get_url` + `gpg --dearmor`.

### Role layout

```text
roles/<name>/
├── defaults/main.yml   # Configurable variables, every one documented
├── vars/main.yml       # Internal constants (paths, URLs), not meant to be overridden
├── tasks/
│   ├── main.yml        # Only import_tasks, each with tags
│   ├── <topic>.yml     # One file per responsibility (repo, install, configure, service, ...)
│   └── verify.yml      # Checks of the real resulting state
├── handlers/main.yml   # Restarts and reloads
├── templates/          # Jinja2 templates, starting with an {{ ansible_managed }} header
└── meta/main.yml       # Metadata and the dependency on the previous role
```

### Variables

- Prefix every role variable with the role name, including `register:`
  results: `containerd_config_dump`, not `config_dump`.
- Where variables go:
  - `roles/<role>/defaults/main.yml`: everything a user may want to change.
  - `roles/<role>/vars/main.yml`: internal constants.
  - `group_vars/all.yml`: settings used by more than one role (for example
    `kubernetes_version`, `pod_network_cidr`, `container_runtime_socket`).
  - `group_vars/<group>.yml`: settings for one group.
  - `inventory.yml`: connection data only.
- Document every default with a comment: what it does, the accepted values,
  and the effect of changing it.
- Read facts as `ansible_facts['name']`, not as the deprecated `ansible_name`.

### Tasks

- Key order: `name`, `when`, `tags`, `become`, `vars`, then the module or
  `block`, then `register`, `changed_when`, `failed_when`, `notify`.
- Every task has a `name`: in English, descriptive, in the imperative mood
  ("Install containerd", not "Installing containerd").
- Every `import_tasks` in `main.yml` has tags: the role name plus a topic
  tag (for example `[containerd, configuration]`). Verification files are
  tagged `verify`, so `make verify` runs all of them.
- Restarts and reloads go through handlers. If a later role needs the change
  already applied, flush the handlers (`ansible.builtin.meta: flush_handlers`).
- Split a role into topic files once it grows past about five tasks.

### Privileges

- `become: true` is set once at play level in `site.yml`. The playbook is
  administrative by nature.
- Make exceptions explicit with `become_user:` or `become: false`.
- The `vagrant` user has passwordless sudo: no credentials are needed.

### Idempotence

Idempotence is a hard requirement, not a nice-to-have:

- A second run of the playbook must report `changed=0`.
- After a reboot (`vagrant reload`), a run must still report `changed=0`.
  Anything lost on reboot must be persisted (`modules-load.d`, `sysctl.d`,
  `fstab`, enabled services).
- Tools that are not idempotent by nature need a guard. Patterns in use:
  - `creates:` on the command (for example `kubeadm init` with
    `creates: /etc/kubernetes/admin.conf`);
  - running `kubectl apply` only when its input file changed (registered
    `get_url`/`template` result) or when the object does not exist yet;
  - `when:` on a fact (for example `swapoff` only when swap is active).
- Never fight another system that manages the same resource. If cloud-init
  writes `/etc/hosts`, add only your own entries with `blockinfile` and a
  unique marker.

### Verification

Every role ends with a `verify.yml` that checks the real resulting state, not
just that the tasks ran. For example: the CRI plugin is loaded, the effective
containerd config, the node `InternalIP`. Use `ansible.builtin.assert` with a
clear `fail_msg`. If a verify task needs a value registered elsewhere in the
role, tag the task that registers it `always`, so `--tags verify` works on its
own.

### Definition of done for a role

- [ ] `make syntax` passes
- [ ] `make lint` passes (ansible-lint `moderate` profile, yamllint)
- [ ] The playbook runs successfully against the VM
- [ ] A second run reports `changed=0`
- [ ] After `vagrant reload`, a run reports `changed=0`
- [ ] Every `verify.yml` check passes
- [ ] Every variable in `defaults/main.yml` is documented
- [ ] The role page in `docs/roles/` is updated

Report the results as they came out. If a step was skipped or failed, say so.

## Code quality

- pre-commit runs on every commit: the standard pre-commit-hooks checks,
  yamllint, ansible-lint, markdownlint, Ruff and Pyright (strict). **Never
  use `--no-verify`.**
- Python follows the strict standard in `.claude/rules/python.md`: Ruff with
  every rule, Google-style docstrings, Pyright strict.
- ansible-lint uses the `moderate` profile (`.ansible-lint.yml`). yamllint
  follows `.yamllint.yml`, which is compatible with ansible-lint.
- Markdown follows `.markdownlint.yml`, checked by the markdownlint-cli2
  hook.
- CI (`.github/workflows/lint.yml`) runs every hook on every file for pull
  requests into `dev` and `main`.

Current setup and target setup differ on two points (both tracked in the
[roadmap](docs/roadmap.md#known-gaps)):

| Topic | Current | Target |
| --- | --- | --- |
| Hook sources | Remote hook repositories pinned in `.pre-commit-config.yaml` | Local hooks running `poetry run ansible-lint` / `yamllint`, so `pyproject.toml` is the only place where tool versions are set |
| pre-commit itself | Poetry dev dependency; the Git hook runs from `.venv` | Global tool installed with pipx |

Until the target is reached, follow the current setup. Do not migrate it as
a side effect of an unrelated task.

## Documentation

Keep the docs in sync with the code, in the same branch as the change:

| When you change | Update |
| --- | --- |
| A role's tasks, variables, tags or checks | `docs/roles/<role>.md` |
| A version, the node IP, a network range | `README.md`, `docs/architecture.md`, `docs/configuration.md` |
| A cluster-wide variable | `docs/configuration.md` |
| A make target or an operational procedure | `docs/operations.md` |
| A technical choice with trade-offs | Add an entry to `docs/design-decisions.md` |
| Phase 2 components, versions, network or plan | `docs/ims/design.md` |
| A new known problem and its fix | `docs/troubleshooting.md` |
| Project status or open items | `docs/roadmap.md` and the status in this file |

Check that relative links and `#anchors` still resolve after renaming files
or headings. Before every milestone tag, run the `docs-reviewer` agent
([Development: Reviewing the documentation](docs/development.md#reviewing-the-documentation)).

## Phase 2 conventions

The design in [`docs/ims/design.md`](docs/ims/design.md) is the reference.
Firm points:

- Everything in the cluster after Phase 1 is deployed by Flux from
  `k5g-gitops`. Do not `kubectl apply` or `helm install` by hand, except to
  debug; Flux reverts manual changes anyway.
- Secrets live in OpenBao and reach pods through External Secrets. No secret
  in either repository, not even a lab one.
- Every change to a chart bumps `version` in `Chart.yaml` (SemVer).
  `appVersion` is the version of the deployed software.
- Files under `charts/*/templates/` are Go templates, not YAML: they are
  excluded from yamllint, `check-yaml` and ansible-lint, and validated with
  `helm lint` and `helm template | kubeconform`.
- Pin every image and chart to an exact version. No `latest`.
- Our images (`images/<name>/`) are tagged `<upstream>-r<N>` from their
  `VERSION` file. Tags are immutable: any change to a published image bumps
  the revision. Base images are pinned by digest.
- Python code in `tools/` follows the strict standard in the
  [design](docs/ims/design.md#python-standard): Ruff with all rules, Pyright
  strict, pytest with at least 90 % coverage. A tool's image is tagged with
  the `version` of its `pyproject.toml`; any change to a published tool bumps
  it.

## Git workflow

Full rules for both repositories, including tags and versions, are in
[`docs/development.md`](docs/development.md#git-workflow).

- **Never squash.** PRs in both repositories are merged with merge commits.
- **Branches:** `main` holds stable releases. `dev` integrates finished work
  and is the default branch. Start topic branches from `dev`, named
  `<type>/<issue>-<slug>` with type `feat`, `fix`, `chore`, `cicd` or `docs`
  (for example `feat/36-flux-role`).
- **Issues:** work is tracked as an epic per phase with stories as
  sub-issues (see [Work tracking](docs/development.md#work-tracking)). Work on
  a story, not ad hoc: put `Closes #<n>` in the PR description, or
  `Part of sporestudio/<repo>#<n>` for intermediate PRs in the other
  repository.
- **Commits:** [Conventional Commits](https://www.conventionalcommits.org/)
  with `feat`, `fix`, `chore`, `docs`, `refactor`, `test` or `ci`. Write the
  description in English, starting with a capital letter, in the imperative
  ("feat: Add containerd verify tasks"). Keep the first line under 72
  characters. Add a body when the reason is not obvious. A commit-msg hook
  and CI check the format, and PR titles follow it too.
- **Pull requests:** one topic per PR, targeting `dev`. Prefer small,
  frequent PRs. When branches depend on each other, stack them (each starts
  from the previous one) and merge them in order.
- **`k5g-gitops`:** only `main`, with short branches and PRs into it.
  Commits use the cluster as scope: `feat(lab): Deploy PyHSS`.
- **Before pushing,** check that the branch's PR is not already merged. A
  merged branch is never reused: start a new one.
- **Who merges:** the author opens and merges the PRs. Do not merge them
  yourself. When asked, provide a ready-to-paste PR description.
- **Checks:** CI runs the lint hooks on every PR; there is no branch
  protection yet. Run the hooks, and the definition of done, before pushing:
  CI does not run the playbook against a VM.
- **Milestones:** tag `main` with `v0.1.0`, `v0.2.0`, `v0.3.0` when a phase
  is complete (both repositories, same version). Tags are annotated and
  never moved or deleted.

## How to work on a task

This project is, above all, a learning exercise. The way you work matters as
much as the result:

1. **Understand before typing.** For a new role or a large change, first list
   what the component must do, the variables it will expose and its tasks.
   Discuss the design decisions before writing YAML.
2. **Follow the existing patterns.** Read the reference roles and copy their
   structure and style.
3. **Explain the why, not just the what.** For example, if you use
   `deb822_repository` instead of `apt_key`, explain why `apt_key` is
   deprecated and what the alternative solves.
4. **Show the trade-offs.** When there are two valid options, present both
   with their pros and cons, and recommend one with a reason.
5. **Anticipate pitfalls.** Mention known traps before they become runtime
   bugs, for example `SystemdCgroup` in containerd, the VirtualBox NAT
   address as the node IP, or Calico's default CIDR overlapping the host-only
   network.
6. **Do not add speculative complexity.** Do not add structure for needs the
   project does not have (for example RHEL support "just in case").
   Technical debt disguised as professionalism is still debt.
7. **Verify against the real VM.** A change is done when it works on the VM
   and passes the definition of done, not when it passes lint.
8. **Correct your mistakes openly.** If an earlier suggestion turns out to be
   wrong or suboptimal, say so plainly and propose the fix.

## References

Project docs: [index](docs/README.md) ·
[architecture](docs/architecture.md) ·
[configuration](docs/configuration.md) ·
[design decisions](docs/design-decisions.md) ·
[troubleshooting](docs/troubleshooting.md) ·
[roadmap](docs/roadmap.md)

External:

- [Kubernetes documentation](https://kubernetes.io/docs/)
- [kubeadm configuration API (v1beta4)](https://kubernetes.io/docs/reference/config-api/kubeadm-config.v1beta4/)
- [containerd CRI configuration](https://github.com/containerd/containerd/blob/main/docs/cri/config.md)
- [Calico documentation](https://docs.tigera.io/calico/latest/about/)
- [Flux documentation](https://fluxcd.io/flux/) (Phase 2)
- [Helm documentation](https://helm.sh/docs/) (Phase 2)
- [PyHSS](https://github.com/pyhss/pyhss) (Phase 2)
- [Ansible collection index](https://docs.ansible.com/ansible/latest/collections/)
- [ansible-lint rules](https://ansible.readthedocs.io/projects/lint/rules/)
- [Kubebuilder book](https://book.kubebuilder.io/) (Phase 3)
- [Kamailio documentation](https://www.kamailio.org/docs/) (Phase 2)
- [RTPEngine](https://github.com/sipwise/rtpengine) (Phase 2)
- [Open5GS documentation](https://open5gs.org/open5gs/docs/) (Phase 2)
