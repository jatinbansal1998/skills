#!/usr/bin/env python3
"""Print the skills this Claude Code or Antigravity session and its subagents loaded."""

from __future__ import annotations

import json
import mmap
import os
import re
import sys
from pathlib import Path, PurePosixPath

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
SLASH_PATH = re.compile(r"The path to the skill file is:\s*\n\s*(.+?)(?:\n|</SKILL>|$)")
SUBAGENT_ID = re.compile(r'"conversationId"\s*:\s*"([^"]+)"')
STEP_INDEX_RE = re.compile(rb'"step_index"\s*:\s*(\d+)')
CLAUDE_REQUIRED = (b'"Skill"', b"Base directory for this skill: ")
AG_REQUIRED = (b"<SKILL>", b"SKILL.md", b'"invoke_subagent"')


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


def _parse_json_dict(raw: bytes) -> dict | None:
    try:
        record = json.loads(raw)
    except UnicodeDecodeError:
        try:
            record = json.loads(raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            return None
    except json.JSONDecodeError:
        return None
    return record if isinstance(record, dict) else None


def _iter_lines_mmap(path: Path, *, required: tuple[bytes, ...] | None = None):
    """Yield (buf, start, end) for each non-empty line, skipping files missing required bytes."""
    with path.open("rb") as stream:
        try:
            size = os.fstat(stream.fileno()).st_size
            if size == 0:
                return
            mm = mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            raw = stream.read()
            if not raw or (required and not any(req in raw for req in required)):
                return
            pos, total = 0, len(raw)
            while pos < total:
                nl = raw.find(b"\n", pos)
                end = total if nl == -1 else nl
                if end - pos > 2:
                    yield raw, pos, end
                pos = end + 1
            return
        with mm:
            if required and not any(mm.find(req) != -1 for req in required):
                return
            pos = 0
            while pos < size:
                nl = mm.find(b"\n", pos)
                end = size if nl == -1 else nl
                if end - pos > 2:
                    yield mm, pos, end
                pos = end + 1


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
        for buf, pos, end in _iter_lines_mmap(path, required=CLAUDE_REQUIRED):
            if buf[pos:pos + 21].startswith((b'{"type":"api-request', b'{"type": "api-request')):
                continue
            if (
                buf.find(b'"Skill"', pos, end) == -1
                and buf.find(b"Base directory for this skill: ", pos, end) == -1
                and not (calls and buf.find(b'"tool_result"', pos, end) != -1)
            ):
                continue
            record = _parse_json_dict(buf[pos:end])
            if record is None or record.get("type") not in ("user", "assistant"):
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
                    name = _normalize_skill_path(block["text"][len(LOADED):].split("\n", 1)[0]).name
                _record_skill(names, name)
    return names


def _normalize_skill_path(raw: str) -> PurePosixPath:
    return PurePosixPath(raw.strip().replace("\\", "/"))


def _is_antigravity_skill_file(path: PurePosixPath) -> bool:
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


def _read_ag_interesting(path: Path) -> tuple[list[dict], dict[int, dict]]:
    """Read only USER_INPUT/PLANNER_RESPONSE records carrying skills or subagents plus matching GENERIC results."""
    interesting: list[dict] = []
    generic_spans: list[tuple[int | None, int, int]] = []
    needed_steps: set[int] = set()
    generics_by_step: dict[int, dict] = {}
    with path.open("rb") as stream:
        try:
            size = os.fstat(stream.fileno()).st_size
            if size == 0:
                return [], {}
            mm = mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ)
            buf: mmap.mmap | bytes = mm
            ctx = mm
        except (OSError, ValueError):
            raw = stream.read()
            if not raw:
                return [], {}
            size = len(raw)
            buf = raw
            ctx = None
        try:
            if not any(buf.find(req) != -1 for req in AG_REQUIRED):
                return [], {}
            pos = 0
            while pos < size:
                nl = buf.find(b"\n", pos)
                end = size if nl == -1 else nl
                if end - pos > 2:
                    if (
                        (buf.find(b'"USER_INPUT"', pos, end) != -1 and buf.find(b"<SKILL>", pos, end) != -1)
                        or (
                            buf.find(b'"PLANNER_RESPONSE"', pos, end) != -1
                            and (buf.find(b"SKILL.md", pos, end) != -1 or buf.find(b'"invoke_subagent"', pos, end) != -1)
                        )
                    ):
                        rec = _parse_json_dict(buf[pos:end])
                        if rec is not None:
                            interesting.append(rec)
                            step_index = rec.get("step_index")
                            if (
                                rec.get("type") == "PLANNER_RESPONSE"
                                and isinstance(step_index, int)
                                and not isinstance(step_index, bool)
                            ):
                                for offset, _ in enumerate(rec.get("tool_calls") or [], start=1):
                                    needed_steps.add(step_index + offset)
                    elif buf.find(b'"GENERIC"', pos, end) != -1:
                        match = STEP_INDEX_RE.search(buf, pos, end)
                        step = int(match.group(1)) if match else None
                        generic_spans.append((step, pos, end))
                pos = end + 1

            for step, start, stop in generic_spans:
                if step is not None and step not in needed_steps:
                    continue
                rec = _parse_json_dict(buf[start:stop])
                if (
                    rec is not None
                    and rec.get("type") == "GENERIC"
                    and isinstance(rec.get("step_index"), int)
                    and not isinstance(rec.get("step_index"), bool)
                ):
                    generics_by_step[rec["step_index"]] = rec
        finally:
            if ctx is not None:
                ctx.close()
    return interesting, generics_by_step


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

        # Tool result steps can flush to disk before their parent PLANNER_RESPONSE;
        # step_index gives the true order and maps tool_calls[j] to step_index + 1 + j.
        records, generics_by_step = _read_ag_interesting(path)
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
                            skill_path = _normalize_skill_path(path_match.group(1))
                            if skill_path.name == "SKILL.md" and skill_path.parent.name:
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
                            skill_path = _normalize_skill_path(raw_path)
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
