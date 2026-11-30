#!/usr/bin/env python3
"""PreToolUse guard for Bash. Exit 2 = block (stderr is shown to the agent).

Blocks: commit/push while on main, pushing to main, force-push, --no-verify,
disabling hooks, and shell access to secret files. Deny rules in settings.json
cover the simple cases; this catches the variants (chained commands, -c, etc.).
"""

import json
import re
import subprocess
import sys


def block(msg: str) -> None:
    print(f"BLOCKED by .claude/hooks/guard.py: {msg}\nSee AGENTS.md §1. Ask your human.", file=sys.stderr)
    sys.exit(2)


HEREDOC = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")


def strip_heredocs(cmd: str) -> str:
    """Drop heredoc bodies: they are file CONTENT, not commands (avoids false positives)."""
    out, tag = [], None
    for line in cmd.splitlines():
        if tag:
            if line.strip() == tag:
                tag = None
            continue
        out.append(line)
        m = HEREDOC.search(line)
        if m:
            tag = m.group(1)
    return "\n".join(out)


def current_branch() -> str:
    try:
        return subprocess.run(
            ["git", "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
    except Exception:
        return ""


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    cmd = (data.get("tool_input") or {}).get("command", "") or ""
    c = " ".join(strip_heredocs(cmd).split())

    if re.search(r"--no-verify\b", c) or re.search(r"\bgit\s+commit\b[^;&|]*\s-n\b", c):
        block("--no-verify / -n skips the safety hooks.")
    if re.search(r"core\.hooksPath|pre-commit\s+uninstall|rm\s+[^;&|]*\.git/hooks", c):
        block("disabling git hooks is not allowed.")
    if re.search(r"\bgit\s+push\b[^;&|]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s\+\S)", c):
        block("force-push is not allowed.")
    if re.search(r"\bgit\s+push\b[^;&|]*\s(\S+:)?(refs/heads/)?main\b", c):
        block("pushing to main is not allowed. Open a PR from a feature branch.")
    if re.search(r"\bgit\s+(commit|push|merge)\b", c) and current_branch() == "main":
        block("you are on main. Create a branch: git switch -c feat/<task-id>-<desc>")
    if re.search(r"\bgh\s+pr\s+(merge|close)\b", c):
        block("only the Lead merges PRs.")
    if re.search(
        r"(^|[\s;&|(])(cat|less|more|head|tail|grep|sed|awk|cp|mv|scp|curl|base64|xxd|source|\.)\s+"
        r"(?:[^;&|]*?[\s/=\"'])?\.env(\.(?!example\b)[\w-]+)?(?=$|[\s\"';|&])",
        c,
    ):
        block("do not read or move .env files.")


if __name__ == "__main__":
    main()
