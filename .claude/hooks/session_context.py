#!/usr/bin/env python3
"""SessionStart hook: print a short status of the repository and the lab.

Claude Code adds this output to the session context, so work starts knowing
the branch and its story, the uncommitted changes, whether the VM is running,
and whether the Poetry environment pitfall is present. Every probe has a
short timeout, and a failed probe is reported as unknown, never as an error.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from hookio import project_dir, run

VM_NAME = "k8s-master"
PROBE_TIMEOUT = 5
MAX_CHANGES_LISTED = 10
BRANCH_STORY = re.compile(r"^[a-z]+/(\d+)-")
VM_STATE = re.compile(r'^VMState="(\w+)"', re.MULTILINE)


def output_of(args: list[str], root: Path) -> str | None:
    """Run a read-only probe.

    Args:
        args: The program and its arguments.
        root: The repository root, used as the working directory.

    Returns:
        The stripped stdout when the probe succeeds, or None otherwise.
    """
    result = run(args, root, PROBE_TIMEOUT)
    if result is None or result.returncode != 0:
        return None
    return result.stdout.strip()


def story_line(root: Path, branch: str) -> str:
    """Describe the story a branch works on.

    Args:
        root: The repository root.
        branch: The current branch, named ``<type>/<issue>-<slug>``.

    Returns:
        A line with the issue number, title and state, or a note that the
        branch name carries no issue number.
    """
    match = BRANCH_STORY.match(branch)
    if match is None:
        return "Story: none (the branch name has no issue number)"
    number = match.group(1)
    title = output_of(
        ["gh", "issue", "view", number, "--json", "title,state", "--jq", '"\\(.title) [\\(.state)]"'], root
    )
    return f"Story: #{number} {title or '(could not fetch the title)'}"


def changes_lines(root: Path) -> list[str]:
    """Summarize the uncommitted changes.

    Args:
        root: The repository root.

    Returns:
        Lines listing up to ``MAX_CHANGES_LISTED`` changed files, or a single
        line saying the tree is clean.
    """
    status = output_of(["git", "status", "--short"], root)
    if not status:
        return ["Working tree clean."]
    changed = status.splitlines()
    lines = [f"Uncommitted changes ({len(changed)}):"]
    lines.extend(f"  {line}" for line in changed[:MAX_CHANGES_LISTED])
    if len(changed) > MAX_CHANGES_LISTED:
        lines.append("  ...")
    return lines


def vm_line(root: Path) -> str:
    """Describe the state of the lab VM.

    Args:
        root: The repository root.

    Returns:
        A line with the VirtualBox state of the VM (``running``,
        ``poweroff``, ...) or a note that it does not exist.
    """
    info = output_of(["VBoxManage", "showvminfo", VM_NAME, "--machinereadable"], root)
    if info is None:
        return f"VM {VM_NAME}: not created (or VirtualBox unavailable)"
    state = VM_STATE.search(info)
    return f"VM {VM_NAME}: {state.group(1) if state else 'unknown'}"


def venv_warning(root: Path) -> str | None:
    """Detect a ``VIRTUAL_ENV`` that would send Poetry to the wrong place.

    Args:
        root: The repository root.

    Returns:
        A warning when ``VIRTUAL_ENV`` is set to anything but the project
        ``.venv``, or None.
    """
    venv = os.environ.get("VIRTUAL_ENV")
    if not venv or Path(venv).resolve() == root / ".venv":
        return None
    return (
        f"Warning: VIRTUAL_ENV={venv} is not the project .venv. Run Poetry as "
        "`env -u VIRTUAL_ENV poetry ...`, or tools as .venv/bin/<tool>."
    )


def main() -> int:
    """Print the session context.

    Returns:
        Always 0: a failed probe must never block a session from starting.
    """
    root = project_dir()
    branch = output_of(["git", "branch", "--show-current"], root) or "unknown"
    lines = [f"k5g session context. Branch: {branch}", story_line(root, branch)]
    lines.extend(changes_lines(root))
    lines.append(vm_line(root))
    warning = venv_warning(root)
    if warning is not None:
        lines.append(warning)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
