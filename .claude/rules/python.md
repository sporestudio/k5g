---
paths:
  - "**/*.py"
  - "pyproject.toml"
  - "poetry.lock"
  - ".python-version"
  - "tools/**"
---

# Python rules

Python has two roles in k5g:

1. **Toolchain** (root `pyproject.toml`): Poetry installs ansible-lint (which brings `ansible-core`), yamllint and
   pre-commit into `.venv/`. No application code lives there.
2. **Tools** (`tools/<name>/`): our own programs from Phase 2 on (`hss-provisioner` will be the first), each with
   its own `pyproject.toml`, tests and Dockerfile, held to the strict standard below. See the
   [Phase 2 design](../../docs/ims/design.md#python-standard).

## Environment

- Python 3.12.7, pinned in `.python-version` (pyenv). The root `pyproject.toml` allows `>=3.10,<3.14`; don't widen
  or narrow it without a reason.
- Poetry with `package-mode = false` at the root and the virtualenv in `.venv/` (`virtualenvs.in-project = true`).
  Poetry itself is a pipx tool.
- Run tools through the venv: `make ...`, `poetry run <tool>` or `.venv/bin/<tool>`. Never the system
  `ansible-playbook` / `ansible-lint`, and never `pip install` into `.venv/`.
- **Pitfall:** the author's shell may export `VIRTUAL_ENV` pointing at the pyenv interpreter. Poetry then installs
  into pyenv instead of `.venv/`. Check with `poetry env info -p`; if it is not `.venv`, run Poetry as
  `env -u VIRTUAL_ENV poetry ...`.

## Toolchain dependencies

- Add or bump dev tools with `poetry add --group dev <pkg>@<constraint>`. Commit `pyproject.toml` and
  `poetry.lock` together; never edit `poetry.lock` by hand (run `poetry lock` after editing `pyproject.toml`).
- Because the root allows Python 3.10, the lock file can hold two versions of a package with markers (for
  example pre-commit 4.6.x for 3.10 and 4.7.x for 3.12+). That is expected, not a corrupted lock.
- A tool version is set in two places today: `pyproject.toml` (used by `make`, `poetry run` and CI) and the `rev:`
  of its remote hook in `.pre-commit-config.yaml` (used by the hooks). When you bump one, bump the other in the
  same commit. They currently disagree for yamllint (`^1.38` vs `v1.35.1`). The target is local hooks that run
  `poetry run`, so `pyproject.toml` becomes the only source (see `docs/roadmap.md`); don't migrate it as a side
  effect of another task.
- Ansible collections are not Python dependencies: they go in `infra/requirements.yml`.
- Don't touch `[build-system]` or the `poetry-dynamic-versioning` plugin unless asked.

## Tools: the strict standard

Applies to every project under `tools/` and to the Claude Code hooks in `.claude/hooks/`. Ruff and Pyright are
configured in the root `pyproject.toml` (`[tool.ruff]`, `[tool.pyright]`) and run as pre-commit hooks; tools reuse
that configuration and add only what they need (tests, coverage).

- Each tool is its own Poetry project with `.venv/` inside its folder (`poetry.toml`). `make setup` installs it and
  `make test` runs Pyright and pytest in it. Run Poetry for a tool as `env -u VIRTUAL_ENV poetry -C tools/<name> ...`.
- The remote Pyright hook excludes `tools/`: its isolated environment lacks the tools' dependencies. Each tool has a
  local hook `pyright-<name>` that runs the tool's own `.venv/bin/pyright`. A new tool adds that hook, its name to
  `SKIP` in `lint.yml`, and itself to the matrix of `tools.yml`. The tool's `[tool.pyright]` extends the root one.
- There is no tool today, so the workflow, the hook and the Dependabot entries are not in the repository. Commit
  `e49974c` is the last one with a complete example (`vault-bootstrap`, retired): start from its files, for example
  `git show e49974c:.github/workflows/tools.yml`.
- Ruff's `src` in the root `pyproject.toml` lists `tools/*` and `tools/*/src`, so a tool's package and its `tests`
  package sort as first-party imports.
- Versioning: the image tag is the `version` in the tool's `pyproject.toml` (SemVer). Any change to `src/`, the
  `Dockerfile` or `poetry.lock` of a published tool bumps it; the Tools workflow fails otherwise.
- Layout: `tools/<name>/pyproject.toml`, `src/<package>/`, `tests/`, `Dockerfile`, `README.md`. Runtime
  dependencies belong to the tool's own `pyproject.toml`, never to the root one.
- Ruff with `select = ["ALL"]`. Ignore only rules that conflict with the formatter or with each other, or that
  contradict a project decision (for example CPY001: the license lives in `LICENSE`), each one with a comment saying
  why. No blanket `# noqa`; a per-line `# noqa: <RULE>` needs a reason in the same comment.
- `ruff format` is the formatter. Don't hand-format against it.
- Pyright in `strict` mode. No `Any` leaking through public functions. A `# pyright: ignore[<rule>]` needs a
  reason.
- Type hints on every function, including tests. Prefer `dataclass(frozen=True)` or `TypedDict` over loose dicts
  for structured data.
- Google-style docstrings on every public module, class and function.
- pytest, coverage at or above 90 %. Test behaviour through the public interface; mock only the network edge
  (PyHSS API, Kubernetes API).
- Idempotence is part of the contract: running a tool twice against the same state changes nothing the second time,
  and the tests prove it.
- No side effects at import time. Catch specific exceptions only. Errors go to stderr with a non-zero exit code.
- Never print or log secrets (tokens, unseal keys, passwords, Ki/OPc), not even at debug level.
- Configuration comes from environment variables and mounted files, never from hard-coded values.
- Container images: pinned base image, non-root user, no build tools in the final stage.

## Other Python

Prefer what already exists before writing Python outside `tools/`: an Ansible module or filter, a `make` target,
or a short POSIX shell script. If it is still needed:

- Location: `infra/filter_plugins/` or `infra/roles/<role>/filter_plugins/` for Ansible plugins, `.claude/hooks/`
  for Claude Code hooks.
- Standard library only for hooks and scripts, so they run without the venv. Start them with
  `#!/usr/bin/env python3` and make them executable.
- Hooks read their JSON input from stdin and must be fast: they run on every matching tool call.
