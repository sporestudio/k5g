"""Typed input and process helpers shared by the k5g Claude Code hooks.

Claude Code passes each hook a JSON object on stdin. The helpers here read it
into plain typed values and run read-only commands with a timeout, so every
hook script stays short and passes Pyright in strict mode.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import cast

type JsonObject = dict[str, object]


def read_payload() -> JsonObject:
    """Read the hook input from stdin.

    Returns:
        The decoded JSON object, or an empty dict when stdin is empty or does
        not hold a JSON object.
    """
    try:
        data: object = json.load(sys.stdin)
    except json.JSONDecodeError:
        return {}
    return cast("JsonObject", data) if isinstance(data, dict) else {}


def get_str(payload: JsonObject, *keys: str) -> str:
    """Return the string found by following ``keys`` into nested objects.

    Args:
        payload: The decoded hook input.
        *keys: The path of keys to follow, for example ``"tool_input", "command"``.

    Returns:
        The string at that path, or an empty string when a key is missing or
        the value is not a string.
    """
    value: object = payload
    for key in keys:
        if not isinstance(value, dict):
            return ""
        value = cast("JsonObject", value).get(key)
    return value if isinstance(value, str) else ""


def project_dir() -> Path:
    """Return the repository root that Claude Code runs the hook for.

    Returns:
        ``$CLAUDE_PROJECT_DIR`` resolved, or the current directory when the
        variable is not set (for example when a hook is run by hand).
    """
    return Path(os.environ.get("CLAUDE_PROJECT_DIR", Path.cwd())).resolve()


def run(args: list[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess[str] | None:
    """Run a command without a shell and capture its output.

    Args:
        args: The program and its arguments.
        cwd: The directory to run it in.
        timeout: Seconds to wait before giving up.

    Returns:
        The completed process, whatever its exit code, or None when the
        program is missing or the timeout expires.
    """
    try:
        return subprocess.run(  # noqa: S603 - argument lists built by the hooks, never a shell
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
