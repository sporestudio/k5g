#!/usr/bin/env python3
"""SessionStart hook: print a short status of the repository and the lab.

Claude Code adds this output to the session context, so work starts knowing
the branch and its story, uncommitted changes, whether the VM is running, and
whether the Poetry environment pitfall is present. Every probe has a short
timeout and failures are reported as "unknown", never as errors.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

VM_NAME = "k8s-master"
TIMEOUT = 5


def run(args: list[str], cwd: Path) -> str | None:
    """Run a read-only command. Return its stdout, or None on any failure."""
    try:
        result = subprocess.run(  # noqa: S603 - fixed argument lists, no shell
            args, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def story_line(root: Path, branch: str) -> str:
    """Describe the story the branch works on, from its <type>/<issue>-<slug> name."""
    match = re.match(r"^[a-z]+/(\d+)-", branch)
    if not match:
        return "Story: none (branch name has no issue number)"
    number = match.group(1)
    title = run(["gh", "issue", "view", number, "--json", "title,state", "--jq", '"\\(.title) [\\(.state)]"'], root)
    return f"Story: #{number} {title or '(could not fetch the title)'}"


def vm_line(root: Path) -> str:
    """Describe the state of the lab VM."""
    info = run(["VBoxManage", "showvminfo", VM_NAME, "--machinereadable"], root)
    if info is None:
        return f"VM {VM_NAME}: not created (or VirtualBox unavailable)"
    state = re.search(r'^VMState="(\w+)"', info, re.MULTILINE)
    return f"VM {VM_NAME}: {state.group(1) if state else 'unknown'}"


def main() -> int:
    """Print the session context."""
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path.cwd())).resolve()
    branch = run(["git", "branch", "--show-current"], root) or "unknown"
    lines = [f"k5g session context. Branch: {branch}", story_line(root, branch)]

    status = run(["git", "status", "--short"], root)
    if status:
        changed = status.splitlines()
        lines.append(f"Uncommitted changes ({len(changed)}):")
        lines.extend(f"  {line}" for line in changed[:10])
        if len(changed) > 10:
            lines.append("  ...")
    else:
        lines.append("Working tree clean.")

    lines.append(vm_line(root))

    venv = os.environ.get("VIRTUAL_ENV")
    if venv and Path(venv).resolve() != root / ".venv":
        lines.append(
            f"Warning: VIRTUAL_ENV={venv} is not the project .venv. Run Poetry as "
            "`env -u VIRTUAL_ENV poetry ...`, or tools as .venv/bin/<tool>.",
        )
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
