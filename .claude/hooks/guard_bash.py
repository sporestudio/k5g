#!/usr/bin/env python3
"""PreToolUse hook for Bash: deny commands that break the project's rules.

Reads the hook input (JSON) on stdin. When a command breaks a rule, prints a
PreToolUse decision that denies it, with the reason and the allowed
alternative. Otherwise prints nothing. Always exits 0.

The rules come from AGENTS.md:

- never bypass the Git hooks;
- never rewrite shared history (plain force pushes, rewriting or deleting
  main/dev, moving or deleting tags);
- merge pull requests with merge commits only;
- run Ansible from the project virtualenv.

Quoted strings and heredoc bodies are removed before matching, so a commit
message that mentions a forbidden flag is not mistaken for using it.
"""

from __future__ import annotations

import json
import re
import sys

PROTECTED = {"main", "dev"}

HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?^\s*\2\s*$", re.DOTALL | re.MULTILINE)
SINGLE_QUOTED = re.compile(r"'[^']*'")
DOUBLE_QUOTED = re.compile(r'"(?:\\.|[^"\\])*"')
SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|&\n]")


def strip_literals(command: str) -> str:
    """Remove heredoc bodies and quoted strings from ``command``."""
    command = HEREDOC.sub(" ", command)
    command = SINGLE_QUOTED.sub("''", command)
    return DOUBLE_QUOTED.sub('""', command)


def check_segment(words: list[str]) -> str | None:
    """Return the reason to deny one simple command, or None."""
    if words and words[0] == "sudo":
        words = words[1:]
    if not words:
        return None
    program, args = words[0], words[1:]

    if program in {"ansible", "ansible-playbook", "ansible-lint", "ansible-galaxy"}:
        return (
            "Run Ansible from the project virtualenv: make <target>, poetry run ansible-..., "
            "or .venv/bin/ansible-..., not the system binary."
        )

    if program == "gh" and args[:2] == ["pr", "merge"]:
        if {"--squash", "-s", "--rebase", "-r"} & set(args):
            return "Pull requests are merged with merge commits only (gh pr merge --merge)."
        return None

    if program != "git" or not args:
        return None
    if "--no-verify" in args:
        return "Never bypass the Git hooks (--no-verify). Fix what the hook reports instead."

    subcommand, rest = args[0], args[1:]
    if subcommand == "tag" and {"-d", "--delete", "-f", "--force"} & set(rest):
        return "Tags are never moved or deleted. Fix a mistake with a new version."
    if subcommand == "push":
        return check_push(rest)
    return None


def check_push(args: list[str]) -> str | None:
    """Return the reason to deny a ``git push`` with ``args``, or None."""
    flags = {a for a in args if a.startswith("-")}
    refs = [a for a in args if not a.startswith("-")][1:]  # drop the remote
    targets = {ref.lstrip("+:").removeprefix("refs/heads/").split(":")[-1] for ref in refs}

    if flags & {"--force", "-f"}:
        return (
            "Plain force pushes are not allowed. On a topic branch use --force-with-lease; "
            "never rewrite main or dev."
        )
    forced = any(f.startswith("--force-with-lease") for f in flags) or any(r.startswith("+") for r in refs)
    if forced and targets & PROTECTED:
        return "History on main and dev is never rewritten."

    deleting = bool(flags & {"--delete", "-d"}) or any(r.startswith(":") for r in refs)
    if deleting and targets & PROTECTED:
        return "main and dev are never deleted."
    if deleting and any(t.startswith(("v", "refs/tags/")) and any(c.isdigit() for c in t) for t in targets):
        return "Tags are never deleted. Fix a mistake with a new version."
    return None


def check(command: str) -> str | None:
    """Return the reason to deny ``command``, or None when it is allowed."""
    for segment in SEGMENT_SPLIT.split(strip_literals(command)):
        reason = check_segment(segment.split())
        if reason is not None:
            return reason
    return None


def main() -> int:
    """Read the hook input and print a deny decision when a rule matches."""
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    reason = check(payload.get("tool_input", {}).get("command", ""))
    if reason is not None:
        decision = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"k5g guard: {reason}",
            },
        }
        print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
