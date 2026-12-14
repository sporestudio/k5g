#!/usr/bin/env python3
"""PostToolUse hook for Edit|Write: lint the file that was just written.

Runs the same checks as the pre-commit hooks, on that one file, so problems
show up while editing instead of at commit time. Reuses the pre-commit
environments, so the tool versions match the commit hooks and CI.

Usage (from .claude/settings.json):

    lint_on_edit.py           fast checks, run synchronously
    lint_on_edit.py --ansible ansible-lint for files under infra/, run in the
                              background (asyncRewake): it takes ~13 s

Exit codes: 0 when the file is clean or not handled; 2 with the findings on
stderr when a check fails, which Claude Code feeds back to Claude.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

MAX_REPORT = 4000


def project_dir() -> Path:
    """Return the project root, as Claude Code passes it."""
    return Path(os.environ.get("CLAUDE_PROJECT_DIR", Path.cwd())).resolve()


def pre_commit(root: Path, hook_id: str, rel: str) -> tuple[bool, str]:
    """Run one pre-commit hook on one file. Return (passed, output)."""
    exe = root / ".venv" / "bin" / "pre-commit"
    if not exe.exists():
        return True, ""
    result = subprocess.run(  # noqa: S603 - fixed executable, no shell
        [str(exe), "run", hook_id, "--files", rel],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0, result.stdout + result.stderr


def fast_checks(root: Path, rel: str, path: Path) -> list[str]:
    """Run the quick checks that apply to ``rel``. Return the failure reports."""
    failures: list[str] = []
    suffix = path.suffix
    if suffix in {".yml", ".yaml"}:
        if "/templates/" in rel and rel.startswith("charts/"):
            return failures  # Go templates, not YAML: validated with helm lint
        for hook in ("check-yaml", "yamllint"):
            ok, out = pre_commit(root, hook, rel)
            if not ok:
                failures.append(out)
    elif suffix == ".md":
        ok, out = pre_commit(root, "markdownlint-cli2", rel)
        if not ok:
            failures.append(out)
    elif suffix == ".json":
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            failures.append(f"{rel}: invalid JSON: {exc}")
    elif suffix == ".go" and shutil.which("gofmt"):
        result = subprocess.run(  # noqa: S603, S607 - gofmt from PATH, no shell
            ["gofmt", "-l", rel], cwd=root, capture_output=True, text=True, check=False,
        )
        if result.stdout.strip():
            failures.append(f"{rel}: not gofmt-formatted (run gofmt -w {rel})")
    return failures


def ansible_check(root: Path, rel: str, path: Path) -> list[str]:
    """Run ansible-lint on YAML files under infra/. Return the failure reports."""
    if not rel.startswith("infra/") or path.suffix not in {".yml", ".yaml"}:
        return []
    ok, out = pre_commit(root, "ansible-lint", rel)
    return [] if ok else [out]


def main() -> int:
    """Lint the edited file and report failures with exit code 2."""
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    file_path = payload.get("tool_input", {}).get("file_path") or payload.get("tool_response", {}).get("filePath")
    if not file_path:
        return 0
    root = project_dir()
    path = Path(file_path).resolve()
    if not path.is_file() or not path.is_relative_to(root):
        return 0  # outside the repository (scratchpad, memory, other repos)
    rel = path.relative_to(root).as_posix()

    failures = ansible_check(root, rel, path) if "--ansible" in sys.argv else fast_checks(root, rel, path)
    if not failures:
        return 0
    report = "\n".join(failures).strip()
    print(f"Lint failed for {rel}; fix it before going on:\n{report[:MAX_REPORT]}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
