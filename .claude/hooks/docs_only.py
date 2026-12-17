#!/usr/bin/env python3
"""PreToolUse hook for Edit|Write: allow writing Markdown files only.

Scoped to the ``docs-reviewer`` agent in its frontmatter. The agent fixes the
documentation; when the code disagrees with it, the code may be the one that
is wrong, so changing code is a person's decision. This hook turns that rule
into a check instead of an instruction.

When the target is not a Markdown file, the hook prints a PreToolUse decision
that denies the call. Otherwise it prints nothing. It always exits 0.
"""

from __future__ import annotations

import json
import sys
from pathlib import PurePath

from hookio import get_str, read_payload

DOC_SUFFIXES = frozenset({".md"})
REASON = (
    "k5g docs-reviewer: only Markdown files may be edited. "
    "Report the mismatch in the code or the manifests as a finding instead."
)


def is_doc(file_path: str) -> bool:
    """Tell whether a path is a documentation file the agent may write.

    Args:
        file_path: The ``file_path`` of the Edit or Write call.

    Returns:
        True for a Markdown file, False for anything else, including an
        empty path.
    """
    return bool(file_path) and PurePath(file_path).suffix.lower() in DOC_SUFFIXES


def main() -> int:
    """Read the hook input and print a deny decision for non-Markdown files.

    Returns:
        Always 0: the decision travels in the printed JSON, not the exit code.
    """
    if not is_doc(get_str(read_payload(), "tool_input", "file_path")):
        decision = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": REASON,
            },
        }
        print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
