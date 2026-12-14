# Development

How to work on the project: tooling, linting, the conventions the code
follows, and the Git workflow.

## Tooling

| Tool | Version | Role |
| --- | --- | --- |
| Python | 3.12.7 (`.python-version`, managed with pyenv) | Runs the tooling |
| Poetry | – | Dev dependencies, declared in `pyproject.toml` with `package-mode = false` |
| ansible-core | Pulled in by ansible-lint | Runs the playbook |
| ansible-lint | `^26.6` | Ansible linting, `moderate` profile |
| yamllint | `^1.38` | YAML linting |
| pre-commit | `^4.3` | Runs the hooks on every commit |

Setup:

```bash
poetry config virtualenvs.in-project true   # keep the venv in .venv/
make setup                                   # dependencies + Ansible collections
poetry run pre-commit install                # install the Git hooks
```

Ansible collections are declared in `infra/requirements.yml`
(`community.general`, `ansible.posix`).

## Linting

```bash
make lint     # every pre-commit hook on every file
make syntax   # ansible-playbook --syntax-check
```

The pre-commit hooks ([`.pre-commit-config.yaml`](../.pre-commit-config.yaml)):

| Hook | Checks |
| --- | --- |
| pre-commit-hooks | Trailing whitespace, end of file, YAML syntax, files over 1000 KB, merge markers, private keys, mixed line endings |
| yamllint | [`.yamllint.yml`](../.yamllint.yml): default rules, 2-space indentation, lines over 160 characters as warnings |
| ansible-lint | [`.ansible-lint.yml`](../.ansible-lint.yml): `moderate` profile; `.github/`, `docs/`, `ims/` and `operator/` are excluded |

Markdown follows [`.markdownlint.yml`](../.markdownlint.yml) (160-character
lines; inline HTML allowed). No hook runs it yet. To check by hand:
`npx markdownlint-cli2 "**/*.md"`.

Never bypass the hooks with `--no-verify`.

## Ansible conventions

These rules are applied across the existing roles. New code must follow them.

### Modules

- Always use fully qualified names: `ansible.builtin.copy`, not `copy`.
- Prefer native modules over `command`/`shell`. If `command` is unavoidable,
  make it idempotent: `creates:`/`removes:`, `changed_when:`, or a guard
  condition.
- Declare apt repositories with `ansible.builtin.deb822_repository`. Never
  use `apt_key`, nor `get_url` + `gpg --dearmor`.

### Role layout

```text
roles/<name>/
├── defaults/main.yml   # configurable variables, every one documented
├── vars/main.yml       # internal constants
├── tasks/
│   ├── main.yml        # only import_tasks, each with tags
│   ├── <topic>.yml     # one file per responsibility
│   └── verify.yml      # checks of the real resulting state
├── handlers/main.yml   # restarts and reloads
├── templates/          # Jinja2 templates
└── meta/main.yml       # metadata and role dependencies
```

### Variables

- Every role variable, including `register:` results, starts with the role
  name: `containerd_config_dump`, not `config_dump`.
- Put configurable values in `defaults/`, constants in `vars/`, cross-role
  settings in `group_vars/all.yml`, group settings in
  `group_vars/<group>.yml`, and only connection data in `inventory.yml`.
- Document every default: what it does, the accepted values, its effect.
- Read facts as `ansible_facts['name']`, not `ansible_name`.

### Tasks

- Key order: `name`, `when`, `tags`, `become`, `vars`, then the module or
  `block`, then `register`, `changed_when`, `failed_when`, `notify`.
- Every task has a `name` in English, in the imperative ("Install containerd").
- Every `import_tasks` in `main.yml` has tags.
- Restarts and reloads go through handlers. Flush them if a later role needs
  the change.
- Split a role into topic files once it grows past about five tasks.
- `become: true` is set at play level, in `site.yml`.

### Definition of done for a role

- [ ] `make syntax` passes
- [ ] `make lint` passes (ansible-lint and yamllint)
- [ ] The playbook runs successfully against the VM
- [ ] A second run reports `changed=0`
- [ ] After `vagrant reload`, a run reports `changed=0`
- [ ] Every `verify.yml` check passes
- [ ] Every variable in `defaults/main.yml` is documented
- [ ] The role page in `docs/roles/` is updated

See [Testing idempotence](operations.md#testing-idempotence) for the commands.

## Adding a role

1. Write down what the role must do, the variables it exposes and its tasks
   before writing YAML.
2. Create the layout above and add the role to `site.yml` and, if it needs
   another role, to its `meta/main.yml` dependencies.
3. End it with a `verify.yml` that checks the resulting state.
4. Go through the definition of done.
5. Add a page in `docs/roles/` and update the [architecture](architecture.md)
   if the node changes.

## Git workflow

The project has two repositories: `k5g` (this one) and
[`k5g-gitops`](https://github.com/sporestudio/k5g-gitops), which declares
what Flux deploys in each cluster (see [Phase 2 design](ims/design.md#two-repositories)).
Both use **merge commits only, never squash**, so every commit and the
history of each branch is kept.

### `k5g`

- **Branches:** `main` holds stable releases. `dev` integrates finished work.
  Topic branches start from `dev` and use a prefix: `feat/`, `fix/`,
  `chore/`, `cicd/` or `docs/` (for example `feat/containerd-role`).
- **Commits:** [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`, `ci:`). English,
  description starting with a capital letter, first line under 72
  characters, with a body when the reason is not obvious.
- **Pull requests:** one topic per PR, into `dev`. Prefer small, frequent PRs.
  When PRs depend on each other, stack the branches (each one starts from the
  previous one), and merge them in order, so the later PRs only show their
  own changes.
- **Releases:** `dev` is merged into `main` through a PR, and `main` is
  tagged. Release candidates (`v0.2.0-rc.1`) are optional.
- **Hotfixes:** a `fix/` branch from `main`, merged into `main`; then `main`
  is merged back into `dev`.

### `k5g-gitops`

- **Branches:** only `main`. Each cluster is a folder (`clusters/lab/`), so
  environments are not branches. Changes go through short branches and PRs
  into `main`, merged with merge commits.
- **Commits:** Conventional Commits with the cluster as scope:
  `feat(lab): Deploy PyHSS`.
- **What a change means:** a merge into `main` is a deployment. Flux applies
  it within its sync interval; a revert commit rolls it back.

### Tags and versions

| Tag | Where | When |
| --- | --- | --- |
| `vX.Y.Z` | `main` of `k5g` | A phase is complete: `v0.1.0` (Phase 1), `v0.2.0` (Phase 2), `v0.3.0` (Phase 3) |
| `vX.Y.Z` | `main` of `k5g-gitops` | Same moment, same version, marking the deployment state of that release |
| `<chart>-<version>` | `k5g` | Created by CI when a chart is published (for example `kamailio-0.3.1`) |

- Tags are annotated (`git tag -a`) and never moved or deleted. A mistake is
  fixed with a new version.
- A chart's `version` in `Chart.yaml` follows SemVer and is bumped on every
  change to the chart. `appVersion` is the version of the software the chart
  deploys (for example Kamailio `6.1.6`).
