#!/usr/bin/env python3
"""Notification hook: show a desktop notification when Claude Code waits.

Uses notify-send (libnotify) when it is installed; does nothing otherwise, so
the hook is harmless on machines without a notification daemon.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys


def main() -> int:
    """Forward the notification message to notify-send."""
    if shutil.which("notify-send") is None:
        return 0
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        payload = {}
    message = payload.get("message") or "Claude Code is waiting for you."
    subprocess.run(  # noqa: S603, S607 - notify-send from PATH, no shell
        ["notify-send", "--app-name=Claude Code", "Claude Code · k5g", message],
        check=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
