#!/usr/bin/env python3
"""Print the skills this Claude Code session and its subagents loaded, for a PR footer."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

# Claude Code writes this message for every skill load, whether the agent called the
# Skill tool or the user typed /<skill>, so one marker covers both.
LOADED = "Base directory for this skill: "
# The skill that files the PR loads on every PR, so listing it says nothing.
OWN_SKILL = "github-pr"


def projects_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def session_log(projects: Path, session_id: str | None, cwd: Path) -> Path | None:
    if session_id:
        return next(projects.glob(f"*/{session_id}.jsonl"), None)
    # Without an ID, the newest log for this directory is the running session: it wrote the
    # tool call that started this script. A second live session in the same directory breaks this.
    folder = projects / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))
    return max(folder.glob("*.jsonl"), key=lambda path: path.stat().st_mtime, default=None)


def loaded_skills(log: Path) -> list[str]:
    """Skills in first-load order across the session log and its subagents' logs."""
    names: list[str] = []
    for path in [log, *sorted(log.with_suffix("").glob("subagents/*.jsonl"))]:
        for line in path.read_text().splitlines():
            record = json.loads(line)
            if record.get("type") != "user" or not record.get("isMeta"):
                continue
            content = record.get("message", {}).get("content")
            blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
            for block in blocks:
                text = block.get("text") if isinstance(block, dict) else None
                if isinstance(text, str) and text.startswith(LOADED):
                    name = Path(text[len(LOADED):].split("\n", 1)[0].strip()).name
                    if name != OWN_SKILL and name not in names:
                        names.append(name)
    return names


def main() -> int:
    log = session_log(projects_dir(), os.environ.get("CLAUDE_CODE_SESSION_ID"), Path.cwd())
    if log is None:
        print("no Claude Code session log found", file=sys.stderr)
        return 1
    print(f"read {log}", file=sys.stderr)
    print(", ".join(loaded_skills(log)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
