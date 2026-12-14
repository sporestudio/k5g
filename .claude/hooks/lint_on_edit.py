#!/usr/bin/env python3
"""PostToolUse hook for Edit|Write: lint the file that was just written.

Runs the same checks as the pre-commit hooks on that one file, so problems
show up while editing instead of at commit time. It reuses the pre-commit
environments, so the tool versions match the commit hooks and CI.

Usage (from ``.claude/settings.json``)::

    lint_on_edit.py            # fast checks, run synchronously
    lint_on_edit.py --ansible  # ansible-lint for infra/, in the background

ansible-lint takes about 13 seconds per file, so it runs as an
``asyncRewake`` hook: Claude carries on and is only woken up on failure.

Exit codes: 0 when the file is clean or not handled; 2 with the findings on
stderr when a check fails, which Claude Code feeds back to Claude.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from hookio import get_str, project_dir, read_payload, run

MAX_REPORT_CHARS = 4000
HOOK_TIMEOUT = 110  # below the timeouts set in settings.json
YAML_SUFFIXES = frozenset({".yml", ".yaml"})


def pre_commit(root: Path, hook_id: str, rel: str) -> str | None:
    """Run one pre-commit hook on one file.

    Args:
        root: The repository root.
        hook_id: The id of the hook in ``.pre-commit-config.yaml``.
        rel: The file path, relative to ``root``.

    Returns:
        The hook output when it fails, or None when it passes or cannot run
        (no virtualenv yet, timeout).
    """
    exe = root / ".venv" / "bin" / "pre-commit"
    if not exe.exists():
        return None
    result = run([str(exe), "run", hook_id, "--files", rel], root, HOOK_TIMEOUT)
    if result is None or result.returncode == 0:
        return None
    return result.stdout + result.stderr


def json_error(path: Path) -> str | None:
    """Parse a JSON file.

    Args:
        path: The file to parse.

    Returns:
        The parse error, or None when the file is valid JSON.
    """
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return f"invalid JSON: {exc}"
    return None


def gofmt_error(root: Path, rel: str) -> str | None:
    """Check that a Go file is gofmt-formatted.

    Args:
        root: The repository root.
        rel: The file path, relative to ``root``.

    Returns:
        A message when the file needs formatting, or None when it is
        formatted or gofmt is not installed.
    """
    gofmt = shutil.which("gofmt")
    if gofmt is None:
        return None
    result = run([gofmt, "-l", rel], root, HOOK_TIMEOUT)
    if result is None or not result.stdout.strip():
        return None
    return f"not gofmt-formatted (run gofmt -w {rel})"


def fast_checks(root: Path, rel: str) -> list[str]:
    """Run the quick checks that apply to a file.

    Args:
        root: The repository root.
        rel: The file path, relative to ``root``.

    Returns:
        One report per failed check; empty when the file is clean.
    """
    path = root / rel
    if path.suffix in YAML_SUFFIXES:
        if rel.startswith("charts/") and "/templates/" in rel:
            return []  # Go templates, not YAML: validated with helm lint
        reports = [pre_commit(root, hook, rel) for hook in ("check-yaml", "yamllint")]
    elif path.suffix == ".md":
        reports = [pre_commit(root, "markdownlint-cli2", rel)]
    elif path.suffix == ".py":
        reports = [pre_commit(root, hook, rel) for hook in ("ruff-check", "ruff-format", "pyright")]
    elif path.suffix == ".json":
        reports = [json_error(path)]
    elif path.suffix == ".go":
        reports = [gofmt_error(root, rel)]
    else:
        reports = []
    return [report for report in reports if report is not None]


def ansible_checks(root: Path, rel: str) -> list[str]:
    """Run ansible-lint on a YAML file under ``infra/``.

    Args:
        root: The repository root.
        rel: The file path, relative to ``root``.

    Returns:
        The ansible-lint report when it fails; empty otherwise or when the
        file is not an Ansible YAML file.
    """
    if not rel.startswith("infra/") or Path(rel).suffix not in YAML_SUFFIXES:
        return []
    report = pre_commit(root, "ansible-lint", rel)
    return [] if report is None else [report]


def main() -> int:
    """Lint the edited file and report failures.

    Returns:
        0 when there is nothing to report, 2 when a check failed.
    """
    payload = read_payload()
    file_path = get_str(payload, "tool_input", "file_path") or get_str(payload, "tool_response", "filePath")
    if not file_path:
        return 0
    root = project_dir()
    path = Path(file_path).resolve()
    if not path.is_file() or not path.is_relative_to(root):
        return 0  # outside the repository: scratchpad, memory, other repositories
    rel = path.relative_to(root).as_posix()

    reports = ansible_checks(root, rel) if "--ansible" in sys.argv[1:] else fast_checks(root, rel)
    if not reports:
        return 0
    details = "\n".join(reports).strip()[:MAX_REPORT_CHARS]
    print(f"Lint failed for {rel}; fix it before going on:\n{details}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
