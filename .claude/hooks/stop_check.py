#!/usr/bin/env python3
"""Stop hook: syntax-check the playbook before a turn ends with infra/ changed.

When the working tree has uncommitted changes under infra/, runs
`ansible-playbook --syntax-check` from the project virtualenv. If it fails,
exits 2 with the error on stderr, so Claude keeps working and fixes it. Does
nothing on a turn that was already continued by this hook
(`stop_hook_active`), which prevents loops.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

TIMEOUT = 60


def main() -> int:
    """Run the syntax check when infra/ has uncommitted changes."""
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        payload = {}
    if payload.get("stop_hook_active"):
        return 0

    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path.cwd())).resolve()
    playbook = root / ".venv" / "bin" / "ansible-playbook"
    status = subprocess.run(  # noqa: S603, S607 - git from PATH, no shell
        ["git", "status", "--porcelain", "--", "infra/"],
        cwd=root, capture_output=True, text=True, check=False,
    )
    if not status.stdout.strip() or not playbook.exists():
        return 0

    try:
        result = subprocess.run(  # noqa: S603 - fixed executable, no shell
            [str(playbook), "-i", "inventory.yml", "site.yml", "--syntax-check"],
            cwd=root / "infra", capture_output=True, text=True, timeout=TIMEOUT, check=False,
        )
    except subprocess.TimeoutExpired:
        return 0
    if result.returncode == 0:
        return 0
    print(
        "infra/ has uncommitted changes and the playbook syntax check fails:\n"
        f"{(result.stdout + result.stderr).strip()[-3000:]}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
