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

Each tool under `tools/` (none today; `hss-provisioner` will be the first) is a
separate Poetry project with its own `pyproject.toml`, `poetry.lock` and
`.venv/`: its runtime dependencies stay out of the root toolchain.
`make setup` installs them too.

Setup:

```bash
poetry config virtualenvs.in-project true   # keep the venv in .venv/
make setup                                   # dependencies, Ansible collections, Git hooks
```

Ansible collections are declared in `infra/requirements.yml`
(`community.general`, `ansible.posix`).

## Linting

```bash
make lint     # every pre-commit hook on every file
make syntax   # ansible-playbook --syntax-check
make test     # Pyright strict and pytest for every tool under tools/
make charts   # helm lint and kubeconform for every chart under charts/
```

The pre-commit hooks ([`.pre-commit-config.yaml`](../.pre-commit-config.yaml)):

| Hook | Checks |
| --- | --- |
| pre-commit-hooks | Trailing whitespace, end of file, YAML syntax, files over 1000 KB, merge markers, private keys, mixed line endings |
| yamllint | [`.yamllint.yml`](../.yamllint.yml): default rules, 2-space indentation, lines over 160 characters as warnings |
| ansible-lint | [`.ansible-lint.yml`](../.ansible-lint.yml): `moderate` profile; `.github/`, `charts/`, `docs/`, `ims/` and `operator/` are excluded |
| markdownlint-cli2 | [`.markdownlint.yml`](../.markdownlint.yml): 160-character lines, inline HTML allowed |
| ruff-check, ruff-format | `[tool.ruff]` in [`pyproject.toml`](../pyproject.toml): every rule enabled, Google docstrings, 120-character lines; each exclusion has its reason in a comment |
| pyright | `[tool.pyright]` in [`pyproject.toml`](../pyproject.toml): strict mode. Skips `tools/`, whose dependencies its isolated environment lacks |
| hadolint | Dockerfiles: pinned base images, apt hygiene, shell pitfalls. Exceptions are inline `# hadolint ignore=` comments with their reason |
| shellcheck | Shell scripts, such as the image smoke tests |

A `commit-msg` hook (conventional-pre-commit) rejects commit messages that
are not [Conventional Commits](https://www.conventionalcommits.org/) with the
project's types. Merge commits pass.

CI runs on every pull request into `dev` or `main`:

| Workflow | Job | Checks |
| --- | --- | --- |
| [`lint.yml`](../.github/workflows/lint.yml) | pre-commit hooks | Every hook on every file, with the versions from `poetry.lock` (also on pushes to `dev` and `main`) |
| [`lint.yml`](../.github/workflows/lint.yml) | Playbook syntax | `make syntax`: parses the playbook and resolves roles and collections, without a VM |
| [`conventions.yml`](../.github/workflows/conventions.yml) | PR title and commit messages | The PR title (it goes into the merge commit) and every commit of the PR, with the same commit-msg hook |
| [`images.yml`](../.github/workflows/images.yml) | one per image | Only when `images/` changes: builds each image, runs its `smoke-test.sh`, and fails if a published image changed without a new `VERSION`. On `dev`, pushes tags that do not exist yet to GHCR ([Images](../images/README.md)) |
| [`charts.yml`](../.github/workflows/charts.yml) | Lint and validate | Only when `charts/` changes: runs `make charts`, and fails if a chart changed without a new `version` ([Charts](../charts/README.md)) |

[Dependabot](../.github/dependabot.yml) opens a weekly PR when a GitHub
Action used by the workflows, or the base image of an image under `images/`,
has a new version. A base image bump also needs a new image revision in
`VERSION`; the Images workflow fails until it has one. CI does not run the
playbook against a VM: the [definition of done](#definition-of-done-for-a-role)
still needs a run on the lab.

Never bypass the hooks with `--no-verify`.

## Claude Code

The repository ships a Claude Code configuration in [`.claude/`](../.claude/).
It turns several rules of this page into automatic checks:

| File | What it does |
| --- | --- |
| [`settings.json`](../.claude/settings.json) | Permissions: read-only commands (`git diff`, `kubectl get`, `gh pr view`, ...) run without asking; deleting the VM, merging a PR and deleting a remote branch always ask; editing `poetry.lock`, `.vagrant/`, kubeconfigs, keys and generated Go code is denied |
| [`hooks/guard_bash.py`](../.claude/hooks/guard_bash.py) | Before a shell command: denies `--no-verify`, plain force pushes, rewriting or deleting `main`/`dev`, moving or deleting tags, squash or rebase merges, and Ansible outside the project virtualenv |
| [`hooks/lint_on_edit.py`](../.claude/hooks/lint_on_edit.py) | After an edit: runs the matching pre-commit hook on that file (check-yaml and yamllint, markdownlint, Ruff and Pyright, JSON parsing, gofmt) and reports failures back. ansible-lint runs in the background for files under `infra/`, since it takes about 13 seconds |
| [`hooks/session_context.py`](../.claude/hooks/session_context.py) | At session start: branch and its story, uncommitted changes, VM state, and a warning when `VIRTUAL_ENV` is not the project `.venv` |
| [`hooks/stop_check.py`](../.claude/hooks/stop_check.py) | Before a turn ends with uncommitted changes in `infra/`: runs the playbook syntax check |
| [`hooks/notify.py`](../.claude/hooks/notify.py) | Desktop notification (`notify-send`) when Claude Code waits for input |
| [`rules/`](../.claude/rules/) | Path-scoped instructions loaded when working on Ansible, YAML, Python or Go files |
| [`agents/docs-reviewer.md`](../.claude/agents/docs-reviewer.md) | An agent that reviews and fixes the documentation of both repositories (see below) |
| [`hooks/docs_only.py`](../.claude/hooks/docs_only.py) | Used by that agent only: denies any edit to a file that is not Markdown |

The hooks use only the Python standard library and the pre-commit
environments, so they need nothing installed beyond `make setup`. Personal
overrides go in `.claude/settings.local.json`, which is not committed. To
review or disable a hook, use `/hooks` in Claude Code.

### Reviewing the documentation

The `docs-reviewer` agent checks the documentation of k5g and k5g-gitops
against what is built: the code and manifests, the merged PRs and closed
issues, and the lab VM when it runs. It checks versions, variables, paths,
links and anchors, values repeated in several pages, and the status pages.

It fixes what is clearly wrong in the docs and reports the rest, for example
when the code may be the one that is wrong. It can only edit Markdown files,
a rule enforced by `docs_only.py`. It never commits, pushes or changes the
cluster.

Run it:

- after a story that changes behaviour;
- before every milestone tag (`v0.2.0`, `v0.3.0`);
- whenever the docs feel out of date.

In Claude Code, ask for it by name: "Use the docs-reviewer agent to review
the documentation", or type `@agent-docs-reviewer`. Add a scope to review
less, for example "only `docs/ims/`". Then:

1. Read its report: what it fixed, and what needs a decision.
2. Review its changes with `git diff` in both repositories.
3. Commit them on a `docs/<issue>-<slug>` branch in each repository that
   changed, and open the PRs as usual.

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

- **Branches:** `main` holds stable releases. `dev` integrates finished work
  and is the default branch. Topic branches start from `dev` and are named
  `<type>/<issue>-<slug>`, where the type is `feat`, `fix`, `chore`, `cicd`
  or `docs` and the issue is the story being worked on (for example
  `feat/36-flux-role`).
- **Commits:** [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`, `ci:`). English,
  description starting with a capital letter, first line under 72
  characters, with a body when the reason is not obvious. The commit-msg
  hook and the Conventions workflow check the format; PR titles follow the
  same format.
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
  environments are not branches. Changes go through short branches named
  like in `k5g` (`feat/1-local-path`) and PRs into `main`, merged with merge
  commits.
- **Commits:** Conventional Commits with the cluster as scope:
  `feat(lab): Deploy PyHSS`.
- **What a change means:** a merge into `main` is a deployment. Flux applies
  it within its sync interval; a revert commit rolls it back.

### Work tracking

Work is planned in GitHub issues, the way a development team plans it in a
tracker:

| Level | What it is | Example |
| --- | --- | --- |
| Epic | A phase or a large goal, with its definition of done. Label `epic` | [Phase 2: IMS on Kubernetes](https://github.com/sporestudio/k5g/issues/33) |
| Story | One deliverable increment, written as a user story with acceptance criteria. A sub-issue of its epic. Label `story` | Bootstrap Flux from k5g-gitops |

- New issues use the *Story* and *Epic* forms in `.github/ISSUE_TEMPLATE/`.
- Stories live in the repository whose PR completes them. A story that
  needs PRs in both repositories is referenced from the other one with
  `Part of sporestudio/<repo>#<n>`.
- Order between stories is recorded with GitHub's *blocked by*
  relationships, not only in text.
- Every story and epic has a milestone (`v0.2.0` for Phase 2) and area
  labels (`platform`, `ims`, `ci`, `testing`, `security`, `documentation`).
- The [k5g project board](https://github.com/users/sporestudio/projects/8)
  shows the issues of both repositories in one Kanban:

  | Column | Meaning |
  | --- | --- |
  | Todo | Planned, not started. New issues land here |
  | In Progress | A branch exists and work is ongoing |
  | Testing | The PR is open: under review, and being verified on the VM |
  | Done | Closed: the PR was merged |

The life of a story:

1. Move it to *In Progress* and create the branch: `feat/<issue>-<slug>`.
2. Open the PR with `Closes #<issue>` (or `Part of ...` for intermediate
   PRs in the other repository), and move the story to *Testing*.
3. When the PR is merged into the default branch, GitHub closes the story
   and the board moves it to *Done*.

The board's built-in workflows add new issues and sub-issues to *Todo*,
and move them to *Done* when they close or their PR is merged. Linking a PR leaves the story in *In Progress*. The moves to *In
Progress* and *Testing* are made by hand, on the board or with
`gh project item-edit`, which needs the `project` scope in the GitHub CLI
token (`gh auth refresh -s project`).

GitHub only closes issues for PRs merged into the default branch. That is
why `dev`, where PRs land, is the default branch of `k5g`.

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
