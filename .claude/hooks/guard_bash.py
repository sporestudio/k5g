#!/usr/bin/env python3
"""PreToolUse hook for Bash: deny commands that break the project's rules.

When a command breaks a rule, the hook prints a PreToolUse decision that
denies it, with the reason and the allowed alternative. Otherwise it prints
nothing. It always exits 0.

The rules come from AGENTS.md:

- never bypass the Git hooks;
- never rewrite shared history (plain force pushes, rewriting or deleting
  ``main``/``dev``, moving or deleting tags);
- merge pull requests with merge commits only;
- run Ansible from the project virtualenv.

Quoted strings and heredoc bodies are removed before matching, so a commit
message that mentions a forbidden flag is not mistaken for using it.
"""

from __future__ import annotations

import json
import re
import sys
from typing import TYPE_CHECKING

from hookio import get_str, read_payload

if TYPE_CHECKING:
    from collections.abc import Callable

PROTECTED_BRANCHES = frozenset({"main", "dev"})
ANSIBLE_PROGRAMS = frozenset({"ansible", "ansible-playbook", "ansible-lint", "ansible-galaxy"})
NON_MERGE_STRATEGIES = frozenset({"--squash", "-s", "--rebase", "-r"})
TAG_REWRITE_FLAGS = frozenset({"-d", "--delete", "-f", "--force"})
DELETE_FLAGS = frozenset({"--delete", "-d"})
PLAIN_FORCE_FLAGS = frozenset({"--force", "-f"})

HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?^\s*\2\s*$", re.DOTALL | re.MULTILINE)
SINGLE_QUOTED = re.compile(r"'[^']*'")
DOUBLE_QUOTED = re.compile(r'"(?:\\.|[^"\\])*"')
SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|&\n]")

NO_VERIFY = "Never bypass the Git hooks (--no-verify). Fix what the hook reports instead."
PLAIN_FORCE = "Plain force pushes are not allowed. Use --force-with-lease on a topic branch; never rewrite main or dev."
REWRITE_PROTECTED = "History on main and dev is never rewritten."
DELETE_PROTECTED = "main and dev are never deleted."
DELETE_TAG = "Tags are never deleted. Fix a mistake with a new version."
REWRITE_TAG = "Tags are never moved or deleted. Fix a mistake with a new version."
MERGE_ONLY = "Pull requests are merged with merge commits only (gh pr merge --merge)."
SYSTEM_ANSIBLE = (
    "Run Ansible from the project virtualenv: make <target>, poetry run ansible-..., "
    "or .venv/bin/ansible-..., not the system binary."
)


def strip_literals(command: str) -> str:
    """Remove heredoc bodies and the contents of quoted strings.

    Args:
        command: The shell command as Claude Code passes it.

    Returns:
        The command with heredocs replaced by a space and every quoted string
        emptied, so only the words the shell would treat as code remain.
    """
    command = HEREDOC.sub(" ", command)
    command = SINGLE_QUOTED.sub("''", command)
    return DOUBLE_QUOTED.sub('""', command)


def is_version_tag(ref: str) -> bool:
    """Tell whether a push target looks like a release tag.

    Args:
        ref: A push target, such as ``v0.1.0`` or ``refs/tags/v0.1.0``.

    Returns:
        True when the target names a ``v<digits>...`` tag.
    """
    return re.fullmatch(r"(?:refs/tags/)?v\d.*", ref) is not None


def check_push(args: list[str]) -> str | None:
    """Check a ``git push`` against the history rules.

    Args:
        args: The words after ``git push``.

    Returns:
        The reason to deny the push, or None when it is allowed.
    """
    flags = {arg for arg in args if arg.startswith("-")}
    refspecs = [arg for arg in args if not arg.startswith("-")][1:]  # the first word is the remote
    targets = {spec.lstrip("+:").removeprefix("refs/heads/").split(":")[-1] for spec in refspecs}

    if flags & PLAIN_FORCE_FLAGS:
        return PLAIN_FORCE
    forced = any(flag.startswith("--force-with-lease") for flag in flags) or any(s.startswith("+") for s in refspecs)
    if forced and targets & PROTECTED_BRANCHES:
        return REWRITE_PROTECTED

    deleting = bool(flags & DELETE_FLAGS) or any(spec.startswith(":") for spec in refspecs)
    if deleting and targets & PROTECTED_BRANCHES:
        return DELETE_PROTECTED
    if deleting and any(is_version_tag(target) for target in targets):
        return DELETE_TAG
    return None


def check_git(args: list[str]) -> str | None:
    """Check a ``git`` command against the hook and history rules.

    Args:
        args: The words after ``git``.

    Returns:
        The reason to deny the command, or None when it is allowed.
    """
    if "--no-verify" in args:
        return NO_VERIFY
    subcommand, rest = (args[0], args[1:]) if args else ("", [])
    if subcommand == "tag" and TAG_REWRITE_FLAGS & set(rest):
        return REWRITE_TAG
    if subcommand == "push":
        return check_push(rest)
    return None


def check_gh(args: list[str]) -> str | None:
    """Check a ``gh`` command against the merge rule.

    Args:
        args: The words after ``gh``.

    Returns:
        The reason to deny the command, or None when it is allowed.
    """
    if args[:2] == ["pr", "merge"] and NON_MERGE_STRATEGIES & set(args):
        return MERGE_ONLY
    return None


def check_ansible(_args: list[str]) -> str | None:
    """Deny any Ansible program called by its bare name.

    Args:
        _args: The words after the program name (unused: the name alone decides).

    Returns:
        The reason to deny the command.
    """
    return SYSTEM_ANSIBLE


CHECKERS: dict[str, Callable[[list[str]], str | None]] = {
    "git": check_git,
    "gh": check_gh,
    **dict.fromkeys(ANSIBLE_PROGRAMS, check_ansible),
}


def check_segment(words: list[str]) -> str | None:
    """Check one simple command (no pipes or separators) against the rules.

    Args:
        words: The command split on whitespace, after literals were stripped.

    Returns:
        The reason to deny the command, or None when it is allowed.
    """
    if words[:1] == ["sudo"]:
        words = words[1:]
    checker = CHECKERS.get(words[0]) if words else None
    return None if checker is None else checker(words[1:])


def check(command: str) -> str | None:
    """Check a full shell command, segment by segment.

    Args:
        command: The shell command as Claude Code passes it.

    Returns:
        The reason to deny the command, or None when every segment is allowed.
    """
    for segment in SEGMENT_SPLIT.split(strip_literals(command)):
        reason = check_segment(segment.split())
        if reason is not None:
            return reason
    return None


def main() -> int:
    """Read the hook input and print a deny decision when a rule matches.

    Returns:
        Always 0: the decision travels in the printed JSON, not the exit code.
    """
    reason = check(get_str(read_payload(), "tool_input", "command"))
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
