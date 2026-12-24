#!/usr/bin/env python3
"""List recent local agent sessions for an agent retrospective."""

from __future__ import annotations

import argparse
import collections
import json
import mmap
import os
import re
import socket
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath


ROOTS = {
    "Claude Code": Path.home() / ".claude" / "projects",
    "Codex": Path.home() / ".codex" / "sessions",
    "Grok": Path.home() / ".grok" / "sessions",
    "Grok (T3)": Path.home() / ".t3" / "grok" / "sessions",
    "Antigravity": Path.home() / ".gemini" / "antigravity" / "brain",
    "Antigravity (CLI)": Path.home() / ".gemini" / "antigravity-cli" / "brain",
    "Antigravity (T3)": Path.home() / ".t3" / "userdata" / "providers" / "antigravity",
}
ANTIGRAVITY_SOURCES = ("Antigravity", "Antigravity (CLI)", "Antigravity (T3)")
INJECTED_PROMPTS = ("# AGENTS.md instructions", "<skill>", "<environment_context>")
HELPER_PROMPTS = (
    "You generate concise git branch names",
    "Generate a title that will help the user",
)
T3_USER_REQUEST = re.compile(r"<user_request>(.*?)</user_request>", re.S)
AG_USER_REQUEST = re.compile(r"<USER_REQUEST>(.*?)</USER_REQUEST>", re.S)
AG_SLASH_SKILL = re.compile(r'the\s+(?:"([^"]+)"|\(([^)]+)\))\s+skill')
AG_SLASH_PATH = re.compile(r"The path to the skill file is:\s*\n\s*(.+?)(?:\n|</SKILL>|$)")
AG_SUBAGENT_ID = re.compile(r'"conversationId"\s*:\s*"([^"]+)"')
AG_EXIT_CODE = re.compile(r"^Command exited with code (\d+)\.?$", re.M)
AG_HEADER_LINE = re.compile(r"^(?:Created At:|Completed At:|Command exited with code \d+\.?|Command output:)\s*$|^Created At: |^Completed At: ")


@dataclass
class Session:
    path: Path
    source: str
    title: str | None = None
    turns: list[tuple[datetime, str, str]] = field(default_factory=list)
    cwd: str | None = None
    seen: set[tuple[datetime, str, str]] = field(default_factory=set)
    seen_messages: set[tuple[str, str]] = field(default_factory=set)

    @property
    def prompts(self) -> list[tuple[datetime, str]]:
        return [(when, text) for when, speaker, text in self.turns if speaker == "you"]

    @property
    def last_reply(self) -> str:
        return next((text for _, speaker, text in reversed(self.turns) if speaker == "agent"), "")

    def is_helper(self) -> bool:
        first = self.prompts[0][1] if self.prompts else ""
        return first.startswith(HELPER_PROMPTS) or (self.cwd or "").startswith("/tmp/t3code-")


def text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return " ".join(str(item.get("text", "")) for item in value if isinstance(item, dict) and item.get("text")).strip()
    return ""


def when(value: object) -> datetime | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if value > 10_000_000_000:
            value /= 1000
        try:
            return datetime.fromtimestamp(value, timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def add(session: Session, stamp: object, speaker: str, message: object, since: datetime) -> None:
    if not stamp:
        return
    moment = when(stamp)
    if moment is None:
        return
    body = text(message)
    key = (moment, speaker, body)
    text_key = (speaker, body)
    if moment >= since and body and key not in session.seen and text_key not in session.seen_messages:
        session.seen.add(key)
        session.seen_messages.add(text_key)
        session.turns.append((moment, speaker, body))


def is_antigravity(source: str) -> bool:
    return source.startswith("Antigravity")


def antigravity_transcripts(root: Path) -> list[Path]:
    """Return one transcript per conversation dir, preferring transcript_full.jsonl."""
    by_dir: dict[str, str] = {}
    stack = [str(root)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries_iter:
                entries = list(entries_iter)
        except OSError:
            continue
        has_sysgen = False
        for entry in entries:
            if entry.name == ".system_generated" and entry.is_dir(follow_symlinks=False):
                has_sysgen = True
                logs_dir = os.path.join(entry.path, "logs")
                full = os.path.join(logs_dir, "transcript_full.jsonl")
                compact = os.path.join(logs_dir, "transcript.jsonl")
                if os.path.isfile(full):
                    by_dir[logs_dir] = full
                elif os.path.isfile(compact):
                    by_dir[logs_dir] = compact
                break
        for entry in entries:
            name = entry.name
            if has_sysgen and name in (".system_generated", "scratch", ".user_uploaded"):
                continue
            if name == "transcript_full.jsonl" and entry.is_file(follow_symlinks=False):
                by_dir[current] = entry.path
            elif name == "transcript.jsonl" and entry.is_file(follow_symlinks=False):
                by_dir.setdefault(current, entry.path)
            elif entry.is_dir(follow_symlinks=False):
                stack.append(entry.path)
    return sorted(Path(p) for p in by_dir.values())


def jsonl_files(root: Path, since_ts: float | None = None) -> list[Path]:
    """Return *.jsonl files under root, optionally filtered by mtime >= since_ts."""
    found: list[Path] = []
    stack = [str(root)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries_iter:
                for entry in entries_iter:
                    if entry.name.endswith(".jsonl") and entry.is_file(follow_symlinks=False):
                        if since_ts is not None:
                            try:
                                if entry.stat(follow_symlinks=False).st_mtime < since_ts:
                                    continue
                            except OSError:
                                continue
                        found.append(Path(entry.path))
                    elif entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
        except OSError:
            continue
    return found


def antigravity_prompt(content: str) -> str:
    outer = AG_USER_REQUEST.search(content)
    scope = outer.group(1) if outer else content
    inner = T3_USER_REQUEST.search(scope)
    if inner:
        return inner.group(1).strip()
    return scope.strip()


def decode_arg(raw: object) -> str:
    if not isinstance(raw, str):
        return ""
    try:
        decoded = json.loads(raw)
    except json.JSONDecodeError:
        if raw.startswith('"'):
            return raw[1:].replace("\\n", "\n")
        return raw
    if decoded is None:
        return ""
    return decoded if isinstance(decoded, str) else raw


def strip_antigravity_header(output: str) -> str:
    lines = output.splitlines()
    start = 0
    while start < len(lines) and (not lines[start].strip() or AG_HEADER_LINE.match(lines[start])):
        start += 1
    return "\n".join(lines[start:]) if start < len(lines) else ""


STEP_INDEX_RE = re.compile(rb'"step_index"\s*:\s*(\d+)')


def _iter_lines_mmap(path: Path, *, required: tuple[bytes, ...] | None = None):
    """Yield (buf, start, end) for each non-empty line, skipping files missing required bytes."""
    with path.open("rb") as stream:
        try:
            size = os.fstat(stream.fileno()).st_size
            if size == 0:
                return
            mm = mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            for raw in stream:
                if len(raw) > 2:
                    yield raw, 0, len(raw)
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


def _ag_read_records(path: Path) -> list[dict]:
    items: list[dict] = []
    for buf, pos, end in _iter_lines_mmap(path, required=(b'"USER_INPUT"',)):
        if buf.find(b'"USER_INPUT"', pos, end) == -1 and not (
            buf.find(b'"PLANNER_RESPONSE"', pos, end) != -1 and buf.find(b'"content"', pos, end) != -1
        ):
            continue
        record = _parse_json_dict(buf[pos:end])
        if record is not None:
            items.append(record)
    return _sort_by_step_index(items)


def _sort_by_step_index(items: list[dict]) -> list[dict]:
    return [
        record
        for _, record in sorted(
            enumerate(items),
            key=lambda pair: (
                (0, pair[1]["step_index"], pair[0])
                if isinstance(pair[1].get("step_index"), int) and not isinstance(pair[1].get("step_index"), bool)
                else (1, pair[0], pair[0])
            ),
        )
    ]


def _is_claude_noise(buf, pos: int, end: int, h_end: int, t_start: int) -> bool:
    """Fast O(1) head/tail check for Claude Code's large non-message records."""
    if buf[pos : pos + 20] == b'{"type":"api-request':
        return True
    if (
        buf.find(b'"attachment":{', pos, h_end) != -1
        and buf.find(b'"type":"user"', pos, h_end) == -1
        and buf.find(b'"type":"assistant"', t_start, end) == -1
    ):
        return True
    return False


def _claude_read_records(path: Path):
    for buf, pos, end in _iter_lines_mmap(path):
        ln = end - pos
        h_end = end if ln <= 512 else pos + 512
        t_start = pos if ln <= 1024 else end - 1024
        if _is_claude_noise(buf, pos, end, h_end, t_start):
            continue
        if buf.find(b'"type":"user"', pos, h_end) != -1:
            if buf.find(b'"turnOrigin"', t_start, end) == -1 and buf.find(b'"turnOrigin"', pos, h_end) == -1:
                if buf.find(b'"tool_result"', pos, h_end) != -1 or buf.find(b'"turnOrigin"', pos, end) == -1:
                    continue
        elif buf.find(b'"type":"assistant"', t_start, end) != -1 or buf.find(b'"type":"assistant"', pos, h_end) != -1:
            if buf.find(b'"type":"text"', pos, end) == -1 and buf.find(b'"content":"', pos, end) == -1:
                continue
        elif (
            buf.find(b'"ai-title"', pos, end) == -1
            and buf.find(b'"turnOrigin"', pos, end) == -1
            and buf.find(b'"assistant"', pos, end) == -1
        ):
            continue
        record = _parse_json_dict(buf[pos:end])
        if record is not None:
            yield record


def _claude_tool_calls(path: Path, since: datetime) -> list[ToolCall]:
    calls: list[ToolCall] = []
    pending: dict[str, str] = {}
    pending_bytes: dict[str, bytes] = {}
    for buf, pos, end in _iter_lines_mmap(path):
        ln = end - pos
        h_end = end if ln <= 512 else pos + 512
        t_start = pos if ln <= 1024 else end - 1024
        if _is_claude_noise(buf, pos, end, h_end, t_start):
            continue
        if buf.find(b'"type":"user"', pos, h_end) != -1:
            if not pending or not any(buf.find(tb, pos, end) != -1 for tb in pending_bytes.values()):
                continue
        elif buf.find(b'"type":"assistant"', t_start, end) != -1 or buf.find(b'"type":"assistant"', pos, h_end) != -1:
            if buf.find(b'"Bash"', pos, end) == -1:
                continue
        elif buf.find(b'"Bash"', pos, end) == -1 and (
            not pending or not any(buf.find(tb, pos, end) != -1 for tb in pending_bytes.values())
        ):
            continue
        record = _parse_json_dict(buf[pos:end])
        if record is None or record.get("type") not in ("user", "assistant"):
            continue
        content = record.get("message", {}).get("content") if isinstance(record.get("message"), dict) else None
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "tool_use" and part.get("name") == "Bash":
                tid = part.get("id", "")
                pending[tid] = part.get("input", {}).get("command", "")
                pending_bytes[tid] = tid.encode("utf-8", errors="ignore")
            elif part.get("type") == "tool_result" and part.get("tool_use_id") in pending:
                tid = part["tool_use_id"]
                command = pending.pop(tid)
                pending_bytes.pop(tid, None)
                if in_window(record, since):
                    output = text(part.get("content")) or str(part.get("content", ""))
                    kind, line = classify(output[:4000], bool(part.get("is_error")))
                    calls.append(ToolCall("Claude Code", command, kind, line))
    return calls


def _claude_skill_records(path: Path):
    for buf, pos, end in _iter_lines_mmap(path):
        ln = end - pos
        h_end = end if ln <= 512 else pos + 512
        t_start = pos if ln <= 1024 else end - 1024
        if _is_claude_noise(buf, pos, end, h_end, t_start):
            continue
        if buf.find(b'"type":"user"', pos, h_end) != -1:
            if buf.find(b'"tool_result"', pos, h_end) != -1 and buf.find(b"<command-name>/", pos, h_end) == -1:
                continue
            if buf.find(b"<command-name>/", pos, end) == -1:
                continue
        elif buf.find(b'"type":"assistant"', t_start, end) != -1 or buf.find(b'"type":"assistant"', pos, h_end) != -1:
            if buf.find(b'"tool_use"', pos, end) == -1:
                continue
        elif buf.find(b'"tool_use"', pos, end) == -1 and buf.find(b"<command-name>/", pos, end) == -1:
            continue
        record = _parse_json_dict(buf[pos:end])
        if record is not None and record.get("type") in ("user", "assistant"):
            yield record


READ_NEEDLES = {
    "Codex": (b'"session_meta"', b'"ai-title"', b'"message"', b'"item_completed"', b'"cwd"'),
}


def read(path: Path, source: str, since: datetime) -> Session:
    session = Session(path, source)
    if is_antigravity(source):
        items = _ag_read_records(path)
        # Real Antigravity subagents have no USER_INPUT (only SYSTEM_MESSAGE + PLANNER_RESPONSE).
        first_user = next((r for r in items if r.get("type") == "USER_INPUT"), None)
        if first_user is None or first_user.get("source") not in (None, "", "USER_EXPLICIT"):
            return Session(path, source)
        for record in items:
            kind = record.get("type")
            if kind == "USER_INPUT":
                if record.get("source") not in (None, "", "USER_EXPLICIT"):
                    continue
                prompt = antigravity_prompt(str(record.get("content") or ""))
                add(session, record.get("created_at"), "you", prompt, since)
            elif kind == "PLANNER_RESPONSE" and record.get("content"):
                add(session, record.get("created_at"), "agent", record.get("content"), since)
        session.turns.sort()
        return session
    stream = _claude_read_records(path) if source == "Claude Code" else records(path, READ_NEEDLES.get(source))
    for record in stream:
        kind = record.get("type")
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        message = record.get("message") if isinstance(record.get("message"), dict) else {}
        if kind == "session_meta":
            session.cwd = payload.get("cwd")
        elif kind == "ai-title":
            session.title = record.get("aiTitle")
        elif source == "Claude Code" and kind in ("user", "assistant") and not record.get("isSidechain"):
            if kind == "user" and record.get("turnOrigin") not in ("human", "sdk"):
                continue
            add(session, record.get("timestamp"), "you" if kind == "user" else "agent", message.get("content"), since)
            session.cwd = record.get("cwd", session.cwd)
        elif source == "Codex":
            if kind == "response_item" and payload.get("type") == "message" and payload.get("role") in ("user", "assistant"):
                add(session, record.get("timestamp"), "you" if payload["role"] == "user" else "agent", payload.get("content"), since)
            elif kind == "event_msg" and payload.get("type") == "item_completed":
                item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
                if item.get("type") in ("UserMessage", "AgentMessage"):
                    add(session, record.get("timestamp"), "you" if item["type"] == "UserMessage" else "agent", item.get("content"), since)
            session.cwd = payload.get("cwd", session.cwd)
        elif source.startswith("Grok"):
            if kind in ("user", "assistant"):
                add(session, record.get("timestamp"), "you" if kind == "user" else "agent", record.get("message", record.get("content")), since)
            elif "prompt" in record:
                add(session, record.get("timestamp"), "you", record["prompt"], since)
    session.turns.sort()
    return session


def clip(value: str, limit: int) -> str:
    value = " ".join(value.split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def sessions(hours: float) -> list[Session]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    since_ts = since.timestamp()
    found: list[Session] = []
    for source, root in ROOTS.items():
        if not root.exists():
            continue
        if is_antigravity(source):
            paths = [p for p in antigravity_transcripts(root) if _mtime_ge(p, since_ts)]
        elif source.startswith("Grok"):
            all_paths = jsonl_files(root)
            has_chat_history = any(p.name == "chat_history.jsonl" for p in all_paths)
            paths = [
                p for p in all_paths
                if not (p.name == "prompt_history.jsonl" and has_chat_history) and _mtime_ge(p, since_ts)
            ]
        else:
            paths = jsonl_files(root, since_ts)
        for path in paths:
            session = read(path, source, since)
            if session.turns and not session.is_helper():
                found.append(session)
    return sorted(found, key=lambda item: item.turns[0][0])


def _mtime_ge(path: Path, since_ts: float) -> bool:
    try:
        return path.stat().st_mtime >= since_ts
    except OSError:
        return False


# Tool-call summary (--tools): what agents ran in their shells, what failed,
# and what they repeated. Only command names, counts and short redacted lines.
ERROR_KINDS = {
    "denied by user": re.compile(r"The user doesn't want to (?:proceed|take this action)"),
    "command not found": re.compile(r"command not found|not found: |Command `[^`]*` not found"),
    "no such file": re.compile(r"No such file or directory"),
    "permission denied": re.compile(r"Permission denied|Operation not permitted|a password is required"),
    "timeout": re.compile(r"timed out|deadline exceeded", re.I),
    "syntax error": re.compile(r"syntax error|parse error|unexpected token", re.I),
}
LONG_TOKEN = re.compile(r"[A-Za-z0-9_\-+/=]{24,}")
SECRET_WORD = r"\w*(?:TOKEN|KEY|SECRET|PASS|AUTH)\w*"
SECRETS = (
    # NAME=value, NAME = "a b", ?api_key=value
    (re.compile(rf"(?i)\b({SECRET_WORD})\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s&]+)"), r"\1=<redacted>"),
    # "api_key": "value" or 'api_key': 'value'
    (re.compile(rf"""(?i)(["']{SECRET_WORD}["']\s*:\s*)(?:"[^"]*"|'[^']*')"""), r'\1"<redacted>"'),
    # Authorization: Bearer value, -H 'X-Api-Key: value', access-token: value
    (re.compile(r"(?i)\b(authorization:\s*\w+|bearer|(?:x-[\w-]*|[\w-]*)(?:api[_-]?key|access[_-]?token|auth[_-]?token|key|token|secret)[\w-]*:)\s+[^\s'\"]+"), r"\1 <redacted>"),
    # https://user:pass@host
    (re.compile(r"(://[^/\s:@]+:)[^/\s@]+(@)"), r"\1<redacted>\2"),
)
CODEX_EXIT_CODE = re.compile(r'exit_code\W{0,4}:\s*(\d+)')
# zsh: "(eval):1: command not found: tmux"; bash: "tmux: command not found"; Nu: "Command `tmux` not found".
NAME = r"([A-Za-z_][\w.+-]*)"
MISSING_COMMAND = (re.compile(r"command not found: " + NAME), re.compile(NAME + r": command not found"),
                   re.compile(r"Command `" + NAME + "` not found"))
# Lines that only set up the real command, skipped when naming it.
SCAFFOLDING = {"cd", "export", "set", "echo", "printf", "true", "sleep", "source", ".", "{", "}", "(", ")"}
TWO_WORD_COMMANDS = {"git", "gh", "docker", "systemctl", "npm", "pnpm", "bun", "journalctl", "brew",
                     "apt", "sudo", "uv", "nu", "codex", "claude", "ssh", "t3", "go", "cargo"}
CODEX_COMMAND = re.compile(r'cmd:\s*"((?:[^"\\]|\\.)*)"')


@dataclass
class ToolCall:
    agent: str
    command: str
    error: str | None
    error_line: str


def redact(value: str) -> str:
    for pattern, replacement in SECRETS:
        value = pattern.sub(replacement, value)
    return LONG_TOKEN.sub("<long>", value)


def missing_command(line: str) -> str | None:
    found = next((match for pattern in MISSING_COMMAND if (match := pattern.search(line))), None)
    return found.group(1).rsplit("/", 1)[-1] if found else None


def segment_head(segment: str) -> str:
    words = [word for word in segment.split() if "=" not in word or word.startswith("-")]
    if not words:
        return ""
    first = words[0].rsplit("/", 1)[-1]
    if first in TWO_WORD_COMMANDS and len(words) > 1 and not words[1].startswith("-"):
        return f"{first} {words[1]}"
    return first


def command_head(command: str) -> str:
    """The first real command in a line such as `cd repo && export X=1; git status`."""
    heads = [segment_head(part) for part in re.split(r"&&|\|\||[;|\n]", command)]
    return next((head for head in heads if head and head not in SCAFFOLDING), heads[0] if heads else "")


def classify(output: str, failed: bool) -> tuple[str | None, str]:
    for kind, pattern in ERROR_KINDS.items():
        match = pattern.search(output)
        if match:
            line = next((line for line in output.splitlines() if pattern.search(line)), match.group(0))
            return kind, line
    return ("other error", output.splitlines()[0] if output else "") if failed else (None, "")


def in_window(record: dict, since: datetime) -> bool:
    """A session file can span weeks; keep only calls made inside the window."""
    stamp = record.get("timestamp") or record.get("created_at")
    if not stamp:
        return True
    moment = when(stamp)
    return moment is not None and moment >= since


def antigravity_tool_calls(path: Path, since: datetime) -> list[ToolCall]:
    planners: list[dict] = []
    generic_spans: list[tuple[int | None, bytes]] = []
    needed_steps: set[int] = set()
    for buf, pos, end in _iter_lines_mmap(path, required=(b'"run_command"',)):
        if buf.find(b'"run_command"', pos, end) != -1:
            rec = _parse_json_dict(buf[pos:end])
            if rec is not None and rec.get("type") == "PLANNER_RESPONSE" and isinstance(rec.get("step_index"), int) and not isinstance(rec.get("step_index"), bool):
                planners.append(rec)
                step_index = rec["step_index"]
                for offset, call in enumerate(rec.get("tool_calls") or [], start=1):
                    if isinstance(call, dict) and call.get("name") == "run_command":
                        needed_steps.add(step_index + offset)
        elif buf.find(b'"GENERIC"', pos, end) != -1:
            match = STEP_INDEX_RE.search(buf, pos, end)
            step = int(match.group(1)) if match else None
            generic_spans.append((step, buf[pos:end]))
    if not planners:
        return []
    generics: dict[int, dict] = {}
    for step, raw in generic_spans:
        if step is not None and step not in needed_steps:
            continue
        rec = _parse_json_dict(raw)
        if rec is not None and rec.get("type") == "GENERIC" and isinstance(rec.get("step_index"), int) and not isinstance(rec.get("step_index"), bool):
            generics[rec["step_index"]] = rec
    found: list[ToolCall] = []
    for rec in _sort_by_step_index(planners):
        step_index = rec["step_index"]
        for offset, call in enumerate(rec.get("tool_calls") or [], start=1):
            if not isinstance(call, dict) or call.get("name") != "run_command":
                continue
            args = call.get("args") if isinstance(call.get("args"), dict) else {}
            command = decode_arg(args.get("CommandLine") or "")
            if not command:
                continue
            result = generics.get(step_index + offset)
            stamp_owner = result if (result and (result.get("created_at") or result.get("timestamp"))) else rec
            if not in_window(stamp_owner, since):
                continue
            raw_output = str(result.get("content") or "") if result else ""
            exit_code = result.get("exit_code") if result else None
            if exit_code is None and raw_output:
                code_match = AG_EXIT_CODE.search(raw_output)
                if code_match:
                    exit_code = int(code_match.group(1))
            output = strip_antigravity_header(raw_output) or str((result or {}).get("error") or "")
            failed = (exit_code is not None and exit_code != 0) or (
                result is not None and (result.get("status") == "ERROR" or bool(result.get("error")))
            )
            kind, line = classify(output[:4000], failed)
            found.append(ToolCall("Antigravity", command, kind, line))
    return found


def tool_calls(hours: float) -> list[ToolCall]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    since_ts = since.timestamp()
    calls: list[ToolCall] = []
    claude_root, codex_root = ROOTS.get("Claude Code"), ROOTS.get("Codex")
    for path in jsonl_files(claude_root, since_ts) if claude_root and claude_root.exists() else []:
        calls.extend(_claude_tool_calls(path, since))
    for path in jsonl_files(codex_root, since_ts) if codex_root and codex_root.exists() else []:
        # One exec call can run several commands; its output arrives under the same call_id.
        pending_codex: dict[str, list[str]] = {}
        for record in records(path, (b'"custom_tool_call"', b'"custom_tool_call_output"'), required=(b'"custom_tool_call"',)):
            payload = record.get("payload", {})
            if payload.get("type") == "custom_tool_call":
                found = CODEX_COMMAND.findall(str(payload.get("input", "")))
                pending_codex[payload.get("call_id", "")] = [json.loads(f'"{command}"') for command in found]
            elif payload.get("type") == "custom_tool_call_output" and payload.get("call_id") in pending_codex:
                commands = pending_codex.pop(payload["call_id"])
                if commands and in_window(record, since):
                    output = payload.get("output", "")
                    body = (text(output) if isinstance(output, list) else str(output))[:4000]
                    failed = any(code != "0" for code in CODEX_EXIT_CODE.findall(body))
                    kind, line = classify(body, failed)
                    calls.extend(ToolCall("Codex", command, kind, line) for command in commands)
    for source in ANTIGRAVITY_SOURCES:
        root = ROOTS.get(source)
        if not root or not root.exists():
            continue
        for path in antigravity_transcripts(root):
            if not _mtime_ge(path, since_ts):
                continue
            calls.extend(antigravity_tool_calls(path, since))
    return calls


def _parse_json_dict(raw: bytes) -> dict | None:
    if raw.startswith(b'{"type":"api-request'):
        return None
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


def records(
    path: Path,
    needles: tuple[bytes, ...] | None = None,
    *,
    required: tuple[bytes, ...] | None = None,
):
    for buf, pos, end in _iter_lines_mmap(path, required=required):
        if needles is not None and not any(buf.find(needle, pos, end) != -1 for needle in needles):
            continue
        record = _parse_json_dict(buf[pos:end])
        if record is not None:
            yield record


def history_heads() -> dict[str, collections.Counter[str]]:
    files = {"zsh": Path.home() / ".zsh_history", "nu": Path.home() / ".config" / "nushell" / "history.txt"}
    heads: dict[str, collections.Counter[str]] = {}
    for shell, path in files.items():
        if path.exists():
            lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
            heads[shell] = collections.Counter(command_head(re.sub(r"^: \d+:\d+;", "", line)) for line in lines)
    return heads


def print_tools(calls: list[ToolCall], hours: float) -> None:
    print(f"Host: {socket.gethostname()} | window: last {hours:g} hours | shell tool calls: {len(calls)}")
    print("Error kinds are loose text matches: read the samples before trusting a count.")
    for agent in sorted({call.agent for call in calls}):
        mine = [call for call in calls if call.agent == agent]
        failed = [call for call in mine if call.error]
        print(f"\n== {agent}: {len(mine)} calls, {len(failed)} with an error")
        print("Top commands: " + ", ".join(f"{head} {count}" for head, count in collections.Counter(command_head(call.command) for call in mine).most_common(25)))
        print("Errors by kind: " + ", ".join(f"{kind} {count}" for kind, count in collections.Counter(call.error for call in failed).most_common()))
        missing = collections.Counter(name for call in failed if call.error == "command not found"
                                      and (name := missing_command(call.error_line)))
        if missing:
            print("Missing commands: " + ", ".join(f"{name} {count}" for name, count in missing.most_common(15)))
        print("Errors by command:")
        for (head, kind), count in collections.Counter((command_head(call.command), call.error) for call in failed).most_common(15):
            sample = next(call for call in failed if command_head(call.command) == head and call.error == kind)
            print(f"  {count:4} {head} | {kind} | {clip(redact(sample.command), 100)} -> {clip(redact(sample.error_line), 120)}")
        repeated = [(command, count) for command, count in collections.Counter(call.command.strip() for call in mine).most_common(15) if count >= 5]
        if repeated:
            print("Repeated commands:")
            for command, count in repeated:
                print(f"  {count:4}x {clip(redact(command), 140)}")
    for shell, heads in history_heads().items():
        print(f"\n== {shell} history (whole file): " + ", ".join(f"{head} {count}" for head, count in heads.most_common(30) if head))


# Skill use (--skills): which installed skills and reference files sessions opened.
# Only explicit loads and paths in tool-call inputs count: Codex's prompt lists every
# installed skill's path, and tool outputs (ls, grep) name files nobody read.
SKILL_ROOTS = (
    Path.home() / ".agents" / "skills",
    Path.home() / ".claude" / "skills",
    Path.home() / ".codex" / "skills",
    Path.home() / ".gemini" / "config" / "skills",
)
SKILL_FILE = re.compile(r"(?:\.(?:agents|claude|codex)|\.gemini/config)/skills/([\w-]+)/(SKILL\.md|references/[\w./-]+?\.md)")
SLASH_COMMAND = re.compile(r"<command-name>/([\w:-]+)</command-name>")
CODEX_SKILL = re.compile(r"<skill>\s*<name>([\w:-]+)</name>")
CODEX_CALLS = {"custom_tool_call", "function_call", "local_shell_call"}


def find_skill_files(blob: str) -> list[tuple[str, str]]:
    normalized = blob.replace("\\\\", "/").replace("\\", "/")
    return SKILL_FILE.findall(normalized)


def installed_skill_files() -> dict[str, list[str]]:
    """Each installed skill's SKILL.md and reference docs; the first root holding a name wins."""
    found: dict[str, list[str]] = {}
    for root in SKILL_ROOTS:
        for skill in sorted(root.glob("*/SKILL.md")) if root.exists() else []:
            references = sorted(path.relative_to(skill.parent).as_posix() for path in skill.parent.glob("references/**/*.md"))
            found.setdefault(skill.parent.name, ["SKILL.md", *references])
    return found


def session_key(path: Path) -> Path:
    """A Claude subagent transcript belongs to its parent session."""
    return path.parent.parent.with_suffix(".jsonl") if path.parent.name == "subagents" else path


def antigravity_conversation_id(path: Path) -> str | None:
    parts = path.parts
    if len(parts) >= 4 and parts[-2] == "logs" and parts[-3] == ".system_generated":
        return parts[-4]
    return None


AG_SKILL_REQUIRED = (b"<SKILL>", b'"invoke_subagent"', b"skills/", b"skills\\\\")
CODEX_SKILL_NEEDLES = (b'"custom_tool_call"', b'"function_call"', b'"local_shell_call"', b"<skill>")


def antigravity_skill_signals(path: Path, since: datetime) -> tuple[list[tuple[str, str]], list[str]]:
    """Return ((skill, file), child_conversation_ids) observed in one Antigravity transcript."""
    interesting: list[dict] = []
    generic_spans: list[tuple[int | None, bytes]] = []
    needed_steps: set[int] = set()
    for buf, pos, end in _iter_lines_mmap(path, required=AG_SKILL_REQUIRED):
        if any(buf.find(req, pos, end) != -1 for req in AG_SKILL_REQUIRED):
            rec = _parse_json_dict(buf[pos:end])
            if rec is None:
                continue
            interesting.append(rec)
            if rec.get("type") == "PLANNER_RESPONSE" and isinstance(rec.get("step_index"), int) and not isinstance(rec.get("step_index"), bool):
                step_index = rec["step_index"]
                for offset, call in enumerate(rec.get("tool_calls") or [], start=1):
                    if isinstance(call, dict):
                        needed_steps.add(step_index + offset)
        elif buf.find(b'"GENERIC"', pos, end) != -1:
            match = STEP_INDEX_RE.search(buf, pos, end)
            step = int(match.group(1)) if match else None
            generic_spans.append((step, buf[pos:end]))
    if not interesting:
        return [], []
    generics: dict[int, dict] = {}
    for step, raw in generic_spans:
        if step is not None and step not in needed_steps:
            continue
        rec = _parse_json_dict(raw)
        if rec is not None and rec.get("type") == "GENERIC" and isinstance(rec.get("step_index"), int) and not isinstance(rec.get("step_index"), bool):
            generics[rec["step_index"]] = rec
    found: list[tuple[str, str]] = []
    children: list[str] = []
    for rec in _sort_by_step_index(interesting):
        rtype = rec.get("type")
        inside = in_window(rec, since)
        if rtype == "USER_INPUT":
            if not inside:
                continue
            content = str(rec.get("content") or "")
            end_request = content.rfind("</USER_REQUEST>")
            meta = content[end_request:] if end_request != -1 else ""
            for block in re.findall(r"<SKILL>(.*?)</SKILL>", meta, re.S):
                match = AG_SLASH_SKILL.search(block)
                if match:
                    found.append((match.group(1) or match.group(2), "SKILL.md"))
                else:
                    path_match = AG_SLASH_PATH.search(block)
                    if path_match:
                        skill_path = PurePosixPath(path_match.group(1).strip().replace("\\", "/"))
                        if skill_path.name == "SKILL.md" and skill_path.parent.name:
                            found.append((skill_path.parent.name, "SKILL.md"))
        elif rtype == "PLANNER_RESPONSE" and isinstance(rec.get("step_index"), int) and not isinstance(rec.get("step_index"), bool):
            step_index = rec["step_index"]
            for offset, call in enumerate(rec.get("tool_calls") or [], start=1):
                if not isinstance(call, dict):
                    continue
                result = generics.get(step_index + offset)
                if result is not None and (result.get("status") == "ERROR" or result.get("error")):
                    continue
                tool_name = call.get("name")
                args = call.get("args") if isinstance(call.get("args"), dict) else {}
                if tool_name == "invoke_subagent" and result is not None:
                    # Extract parent->child links regardless of window so children that ran inside
                    # the window roll up to a parent that launched them just before `since`.
                    children.extend(AG_SUBAGENT_ID.findall(str(result.get("content") or "")))
                elif inside:
                    found.extend(find_skill_files(json.dumps(args)))
    return found, children


def opened_skill_files(hours: float) -> tuple[dict[tuple[str, str], set[Path]], int]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    since_ts = since.timestamp()
    opened: dict[tuple[str, str], set[Path]] = collections.defaultdict(set)
    read_sessions: set[Path] = set()
    for source in ("Claude Code", "Codex"):
        root = ROOTS.get(source)
        for path in jsonl_files(root, since_ts) if root and root.exists() else []:
            key = session_key(path)
            read_sessions.add(key)
            stream = _claude_skill_records(path) if source == "Claude Code" else records(path, CODEX_SKILL_NEEDLES)
            for record in stream:
                if not in_window(record, since):
                    continue
                loads, inputs = skill_signals(source, record)
                for name in loads:
                    opened[(name, "SKILL.md")].add(key)
                for found in find_skill_files(inputs):
                    opened[found].add(key)

    ag_signals: dict[Path, list[tuple[str, str]]] = {}
    ag_by_id: dict[str, Path] = {}
    ag_parent_id: dict[str, str] = {}
    for source in ANTIGRAVITY_SOURCES:
        root = ROOTS.get(source)
        if not root or not root.exists():
            continue
        for path in antigravity_transcripts(root):
            if not _mtime_ge(path, since_ts):
                continue
            found, children = antigravity_skill_signals(path, since)
            ag_signals[path] = found
            conv_id = antigravity_conversation_id(path)
            if conv_id:
                ag_by_id[conv_id] = path
                for child_id in children:
                    ag_parent_id[child_id] = conv_id

    for path, found in ag_signals.items():
        conv_id = antigravity_conversation_id(path)
        seen_ids: set[str] = set()
        while conv_id and conv_id in ag_parent_id and conv_id not in seen_ids:
            seen_ids.add(conv_id)
            conv_id = ag_parent_id[conv_id]
        key = ag_by_id.get(conv_id, path) if conv_id else path
        read_sessions.add(key)
        for item in found:
            opened[item].add(key)

    return opened, len(read_sessions)


def skill_signals(source: str, record: dict) -> tuple[list[str], str]:
    """Skills a record loads by name, and the tool-call input text to search for skill paths."""
    loads: list[str] = []
    inputs: list[str] = []
    if source == "Claude Code":
        content = record.get("message", {}).get("content") if isinstance(record.get("message"), dict) else None
        if record.get("type") == "user":
            loads += SLASH_COMMAND.findall(text(content))
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "tool_use" and part.get("name") == "Skill":
                loads.append(str(part.get("input", {}).get("skill", "")))
            elif part.get("type") == "tool_use":
                inputs.append(json.dumps(part.get("input", {})))
    else:
        payload = record.get("payload", {})
        if payload.get("type") in CODEX_CALLS:
            inputs.append(json.dumps(payload))
        elif payload.get("type") == "message" and payload.get("role") == "user":
            loads += CODEX_SKILL.findall(text(payload.get("content")))
    return loads, "\n".join(inputs)


def print_skills(opened: dict[tuple[str, str], set[Path]], sessions_read: int, hours: float) -> None:
    print(f"Host: {socket.gethostname()} | window: last {hours:g} hours | Claude Code, Codex and Antigravity sessions read: {sessions_read}")
    print("Counts are sessions. Only loads and paths in tool calls count, so a skill read by other means is missed.")
    installed = installed_skill_files()
    loaded = collections.Counter({name: len(keys) for (name, file), keys in opened.items() if file == "SKILL.md"})
    print("\nLoaded: " + (", ".join(f"{name} {count}" for name, count in loaded.most_common() if name in installed) or "none"))
    print("Installed, never loaded: " + (", ".join(name for name in sorted(installed) if name not in loaded) or "none"))
    others = ", ".join(f"{name} {count}" for name, count in loaded.most_common() if name not in installed)
    print("Not installed here (plugins, built-in commands, other machines): " + (others or "none"))
    print("\nReference files of loaded skills:")
    for name in sorted(name for name in loaded if len(installed.get(name, [])) > 1):
        files = installed[name][1:]
        read = ", ".join(f"{file} {len(opened[(name, file)])}" for file in files if opened.get((name, file)))
        never = ", ".join(file for file in files if not opened.get((name, file)))
        print(f"  {name}: read {read or 'none'}" + (f" | never read: {never}" if never else ""))


def source_for(path: Path) -> str:
    resolved = path.expanduser().resolve()
    return next((name for name, root in ROOTS.items() if resolved.is_relative_to(root.expanduser().resolve())), "Unknown agent")


def print_session(item: Session) -> None:
    start = item.turns[0][0].astimezone().strftime("%Y-%m-%d %H:%M")
    end = item.turns[-1][0].astimezone().strftime("%H:%M")
    print(f"\n=== {item.title or '(untitled)'} [{item.source}] {start}-{end}")
    print(f"file {item.path} | cwd {item.cwd or '(unknown)'} | prompts {len(item.prompts)}")
    for moment, prompt in item.prompts:
        print(f"[{moment.astimezone():%H:%M}] you: {clip(prompt, 1200)}")
    print(f"Last reply: {clip(item.last_reply, 2000)}")


def print_inventory(item: Session) -> None:
    prompts = [prompt for _, prompt in item.prompts if not prompt.startswith(INJECTED_PROMPTS)]
    subject = prompts[0] if prompts else item.title or "(no user prompt)"
    start = item.turns[0][0].astimezone().strftime("%Y-%m-%d %H:%M")
    print(f"{start} [{item.source}] {clip(subject, 180)}")
    print(f"  {item.path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=168)
    parser.add_argument("--show", type=Path, help="show one session file")
    parser.add_argument("--limit", type=int, default=30, help="maximum inventory rows (default: 30)")
    parser.add_argument("--tools", action="store_true", help="summarise agents' shell tool calls and shell history")
    parser.add_argument("--skills", action="store_true", help="which installed skills and reference files sessions opened")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    if args.skills:
        print_skills(*opened_skill_files(args.hours), args.hours)
        return
    if args.tools:
        print_tools(tool_calls(args.hours), args.hours)
        return
    if args.show:
        since = datetime.now(timezone.utc) - timedelta(hours=args.hours)
        item = read(args.show, source_for(args.show), since)
        if not item.turns:
            raise SystemExit("No readable turns in the selected window")
        print_session(item)
        return
    items = sessions(args.hours)
    shown = sorted(items, key=lambda item: item.turns[-1][0])[-args.limit:]
    print(f"Host: {socket.gethostname()} | window: last {args.hours:g} hours | sessions: {len(items)} | shown: {len(shown)}")
    print("Latest sessions; use --limit for more, --show <session-file> for prompts and final reply.")
    for item in reversed(shown):
        print_inventory(item)


if __name__ == "__main__":
    main()
