#!/usr/bin/env python3
"""Print the skills this Claude Code session and its subagents loaded, for a PR footer."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

# A skill the user typed as /<skill> has no Skill tool call, only this meta message;
# built-in skills typed this way lack it and are missed.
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
    """Skills in first-load order across the session log and all its subagents' logs."""
    names: list[str] = []
    # Workflow agents log one level deeper, under subagents/workflows/<run>/.
    for path in [log, *sorted(log.with_suffix("").glob("subagents/**/*.jsonl"))]:
        calls: dict[str, str] = {}
        # Split on \n only: str.splitlines also splits on U+2028 inside a JSON string.
        for line in path.read_text(errors="replace").split("\n"):
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                # Blank lines, and a last line the running session is still writing
                # (errors="replace" above covers one cut inside a multi-byte character).
                continue
            content = (record.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                name = None
                if block.get("type") == "tool_use" and block.get("name") == "Skill":
                    # A plugin skill is called as <plugin>:<skill>; the marker names only <skill>.
                    calls[block.get("id")] = str(block.get("input", {}).get("skill", "")).rsplit(":", 1)[-1]
                # The result's text differs by skill kind (launched, forked), but only a
                # failed call (denied, unknown, setup command failed) sets is_error.
                elif block.get("type") == "tool_result" and not block.get("is_error"):
                    name = calls.get(block.get("tool_use_id"))
                elif block.get("type") == "text" and record.get("isMeta") and block.get("text", "").startswith(LOADED):
                    name = Path(block["text"][len(LOADED):].split("\n", 1)[0].strip()).name
                if name and name != OWN_SKILL and name not in names:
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
