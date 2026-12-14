#!/usr/bin/env python3
"""Stop hook: syntax-check the playbook before a turn ends with infra/ changed.

When the working tree has uncommitted changes under ``infra/``, the hook runs
``ansible-playbook --syntax-check`` from the project virtualenv. If the check
fails, it exits 2 with the error on stderr, so Claude keeps working and fixes
it. On a turn that this hook already continued (``stop_hook_active``) it does
nothing, which prevents loops.
"""

from __future__ import annotations

import sys

from hookio import JsonObject, project_dir, read_payload, run

SYNTAX_TIMEOUT = 60
GIT_TIMEOUT = 10
MAX_REPORT_CHARS = 3000


def already_continued(payload: JsonObject) -> bool:
    """Tell whether this stop was caused by a previous run of this hook.

    Args:
        payload: The decoded hook input.

    Returns:
        True when Claude Code reports ``stop_hook_active``.
    """
    return payload.get("stop_hook_active") is True


def main() -> int:
    """Run the syntax check when ``infra/`` has uncommitted changes.

    Returns:
        0 when there is nothing to check or the check passes, 2 when it fails.
    """
    if already_continued(read_payload()):
        return 0
    root = project_dir()
    playbook = root / ".venv" / "bin" / "ansible-playbook"
    status = run(["git", "status", "--porcelain", "--", "infra/"], root, GIT_TIMEOUT)
    if status is None or not status.stdout.strip() or not playbook.exists():
        return 0

    result = run([str(playbook), "-i", "inventory.yml", "site.yml", "--syntax-check"], root / "infra", SYNTAX_TIMEOUT)
    if result is None or result.returncode == 0:
        return 0
    details = (result.stdout + result.stderr).strip()[-MAX_REPORT_CHARS:]
    print(f"infra/ has uncommitted changes and the playbook syntax check fails:\n{details}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
