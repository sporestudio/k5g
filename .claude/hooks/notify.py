#!/usr/bin/env python3
"""Notification hook: show a desktop notification when Claude Code waits.

Uses ``notify-send`` (libnotify) when it is installed and does nothing
otherwise, so the hook is harmless on machines without a notification daemon.
"""

from __future__ import annotations

import shutil
import sys

from hookio import get_str, project_dir, read_payload, run

NOTIFY_TIMEOUT = 5
DEFAULT_MESSAGE = "Claude Code is waiting for you."


def main() -> int:
    """Forward the notification message to ``notify-send``.

    Returns:
        Always 0: a missing notifier must never disturb the session.
    """
    notify_send = shutil.which("notify-send")
    if notify_send is None:
        return 0
    message = get_str(read_payload(), "message") or DEFAULT_MESSAGE
    run([notify_send, "--app-name=Claude Code", "Claude Code · k5g", message], project_dir(), NOTIFY_TIMEOUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
