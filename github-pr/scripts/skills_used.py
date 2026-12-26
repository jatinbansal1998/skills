#!/usr/bin/env python3
"""Print the skills this Claude Code or Antigravity session and its subagents loaded."""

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

# Parent directory of `skills/` for discovered/built-in Antigravity skills, so reading a
# SKILL.md while editing a skill repository (e.g. code/skills/<name>/SKILL.md) is ignored.
SKILL_ROOTS = frozenset({
    "config",
    "builtin",
    ".agents",
    ".agent",
    "_agents",
    "_agent",
    ".claude",
    ".gemini",
    ".codex",
    ".antigravity",
})
FRONTMATTER_NAME = re.compile(
    r"^(?:\d+:\s*)?---\s*\n(?:(?!^(?:\d+:\s*)?---\s*$).*\n)*?"
    r"^(?:\d+:\s*)?name:\s*['\"]?([^\s'\"#]+)['\"]?\s*$",
    re.M,
)
SLASH_SKILL = re.compile(r'the\s+(?:"([^"]+)"|\(([^)]+)\))\s+skill')
SLASH_PATH = re.compile(r"The path to the skill file is:\s*\n\s*(\S+)")
SUBAGENT_ID = re.compile(r'"conversationId"\s*:\s*"([^"]+)"')


def projects_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def session_log(projects: Path, session_id: str | None, cwd: Path) -> Path | None:
    if session_id:
        return next(projects.glob(f"*/{session_id}.jsonl"), None)
    # Without an ID, the newest log for this directory is the running session: it wrote the
    # tool call that started this script. A second live session in the same directory breaks this.
    folder = projects / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))
    return max(folder.glob("*.jsonl"), key=lambda path: path.stat().st_mtime, default=None)


def antigravity_brain_dirs() -> list[Path]:
    app_data = os.environ.get("ANTIGRAVITY_APP_DATA_DIR")
    if app_data:
        return [Path(app_data) / "brain"]
    home = Path.home() / ".gemini"
    return [home / "antigravity" / "brain", home / "antigravity-cli" / "brain"]


def _antigravity_transcript(brain: Path, conversation_id: str) -> Path | None:
    logs_dir = brain / conversation_id / ".system_generated" / "logs"
    # Prefer transcript_full.jsonl: compact transcript.jsonl truncates long USER_INPUT
    # metadata and large tool outputs.
    for filename in ("transcript_full.jsonl", "transcript.jsonl"):
        candidate = logs_dir / filename
        if candidate.exists():
            return candidate
    return None


def antigravity_session_log(brain_dirs: list[Path], *conversation_ids: str | None) -> Path | None:
    for conversation_id in conversation_ids:
        if not conversation_id:
            continue
        for brain in brain_dirs:
            found = _antigravity_transcript(brain, conversation_id)
            if found is not None:
                return found
    return None


def _read_jsonl(path: Path) -> list[dict]:
    records: list[dict] = []
    # Split on \n only: str.splitlines also splits on U+2028 inside a JSON string.
    for line in path.read_text(errors="replace").split("\n"):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            # Blank lines, and a last line the running session is still writing
            # (errors="replace" above covers one cut inside a multi-byte character).
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def _record_skill(names: list[str], raw_name: str | None) -> None:
    if not raw_name:
        return
    # A plugin skill is called as <plugin>:<skill>; the marker names only <skill>.
    name = raw_name.rsplit(":", 1)[-1].strip()
    if name and name != OWN_SKILL and name not in names:
        names.append(name)


def loaded_skills(log: Path) -> list[str]:
    """Skills in first-load order across a Claude Code session log and its subagents' logs."""
    names: list[str] = []
    # Workflow agents log one level deeper, under subagents/workflows/<run>/.
    for path in [log, *sorted(log.with_suffix("").glob("subagents/**/*.jsonl"))]:
        calls: dict[str, str] = {}
        for record in _read_jsonl(path):
            if record.get("type") not in ("user", "assistant"):
                continue
            content = (record.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                name = None
                if block.get("type") == "tool_use" and block.get("name") == "Skill":
                    calls[block.get("id")] = str(block.get("input", {}).get("skill", ""))
                # The result's text differs by skill kind (launched, forked), but only a
                # failed call (denied, unknown, setup command failed) sets is_error.
                elif block.get("type") == "tool_result" and not block.get("is_error"):
                    name = calls.get(block.get("tool_use_id"))
                elif block.get("type") == "text" and record.get("isMeta") and block.get("text", "").startswith(LOADED):
                    name = Path(block["text"][len(LOADED):].split("\n", 1)[0].strip()).name
                _record_skill(names, name)
    return names


def _is_antigravity_skill_file(path: Path) -> bool:
    if path.name != "SKILL.md":
        return False
    parts = path.parts
    if len(parts) >= 4 and parts[-3] == "skills" and parts[-4] in SKILL_ROOTS:
        return True
    if len(parts) >= 6 and parts[-3] == "skills" and parts[-5] == "plugins" and parts[-6] in SKILL_ROOTS:
        return True
    return False


def _decode_arg(raw: object) -> str:
    if not isinstance(raw, str):
        return ""
    try:
        decoded = json.loads(raw)
        return decoded if isinstance(decoded, str) else raw
    except json.JSONDecodeError:
        return raw


def antigravity_loaded_skills(log: Path) -> list[str]:
    """Skills in first-load order across an Antigravity transcript and its subagents."""
    brain = log.parents[2].parent
    names: list[str] = []
    visited: set[Path] = set()
    queue: list[Path] = [log]

    while queue:
        path = queue.pop(0)
        resolved = path.resolve()
        if resolved in visited or not path.exists():
            continue
        visited.add(resolved)

        records = _read_jsonl(path)
        # Tool result steps can flush to disk before their parent PLANNER_RESPONSE;
        # step_index gives the true order and maps tool_calls[j] to step_index + 1 + j.
        generics_by_step: dict[int, dict] = {
            record["step_index"]: record
            for record in records
            if record.get("type") == "GENERIC" and isinstance(record.get("step_index"), int)
        }
        ordered = [
            record
            for _, record in sorted(
                enumerate(records),
                key=lambda pair: (
                    pair[1]["step_index"] if isinstance(pair[1].get("step_index"), int) else pair[0],
                    pair[0],
                ),
            )
        ]

        for record in ordered:
            rtype = record.get("type")
            if rtype == "USER_INPUT":
                content = str(record.get("content") or "")
                # Only trust <SKILL> tags Antigravity appended after </USER_REQUEST>, not user text.
                end_request = content.rfind("</USER_REQUEST>")
                meta = content[end_request:] if end_request != -1 else ""
                for block in re.findall(r"<SKILL>(.*?)</SKILL>", meta, re.S):
                    match = SLASH_SKILL.search(block)
                    if match:
                        _record_skill(names, match.group(1) or match.group(2))
                    else:
                        path_match = SLASH_PATH.search(block)
                        if path_match:
                            skill_path = Path(path_match.group(1))
                            if skill_path.name == "SKILL.md":
                                _record_skill(names, skill_path.parent.name)
            elif rtype == "PLANNER_RESPONSE":
                step_index = record.get("step_index")
                if not isinstance(step_index, int):
                    continue
                for offset, call in enumerate(record.get("tool_calls") or [], start=1):
                    result = generics_by_step.get(step_index + offset)
                    if result is None or result.get("status") == "ERROR" or result.get("error"):
                        continue
                    tool_name = call.get("name")
                    args = call.get("args") or {}
                    result_text = str(result.get("content") or "")
                    if tool_name in ("read_file", "view_file") and result.get("status") == "DONE":
                        raw_path = _decode_arg(args.get("Path") or args.get("AbsolutePath") or "")
                        if raw_path:
                            skill_path = Path(raw_path)
                            if _is_antigravity_skill_file(skill_path):
                                frontmatter = FRONTMATTER_NAME.search(result_text)
                                _record_skill(names, frontmatter.group(1) if frontmatter else skill_path.parent.name)
                    elif tool_name == "invoke_subagent":
                        for child_id in SUBAGENT_ID.findall(result_text):
                            child_log = _antigravity_transcript(brain, child_id)
                            if child_log is not None:
                                queue.append(child_log)
    return names


def main() -> int:
    ag_root = os.environ.get("ANTIGRAVITY_ROOT_CONVERSATION_ID")
    ag_conv = os.environ.get("ANTIGRAVITY_CONVERSATION_ID")
    if ag_root or ag_conv:
        log = antigravity_session_log(antigravity_brain_dirs(), ag_root, ag_conv)
        if log is None:
            print("no Antigravity session log found", file=sys.stderr)
            return 1
        print(f"read {log}", file=sys.stderr)
        print(", ".join(antigravity_loaded_skills(log)))
        return 0

    log = session_log(projects_dir(), os.environ.get("CLAUDE_CODE_SESSION_ID"), Path.cwd())
    if log is None:
        print("no Claude Code session log found", file=sys.stderr)
        return 1
    print(f"read {log}", file=sys.stderr)
    print(", ".join(loaded_skills(log)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
