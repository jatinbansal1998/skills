#!/usr/bin/env python3
"""Universal PreToolUse hook requiring github-pr to be loaded before opening a PR.

Supports Antigravity (toolCall / transcriptPath) and Claude Code or Codex
(tool_name / transcript_path). Fails open on invalid JSON or missing/unreadable
transcripts so a hook setup issue never blocks unrelated work.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import mmap
import os
from pathlib import Path
import re
import shlex
import sys

REASON = (
    "Load the github-pr skill (read github-pr/SKILL.md or invoke /github-pr) "
    "before creating a pull request."
)

ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*")
HEREDOC_START = re.compile(r"<<(-?)\s*(?:'([^']+)'|\"([^\"]+)\"|\\([^\s;&|<>]+)|([^\s;&|<>'\"\\]+))")
REST_PULLS_PATH = re.compile(r"^(?:https?://api\.github\.com/)?/?repos/[^/]+/[^/]+/pulls/?(?:\?.*)?$")
CURL_PULLS_URL = re.compile(r"api\.github\.com/repos/[^/]+/[^/]+/pulls/?(?:\?.*)?$")
CREATE_PR_MUTATION = re.compile(r"\bcreatePullRequest\b")

BLOCKED_MCP_TOOLS = frozenset({"pull_request_create", "create_pull_request"})
SHELL_KEYWORDS = frozenset({"if", "then", "elif", "else", "do", "while", "until", "!", "time", "coproc"})
SHELL_NAMES = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
GH_GLOBAL_VALUE_FLAGS = frozenset({"-R", "--repo", "--hostname"})
GH_API_VALUE_FLAGS = frozenset({
    "-X", "--method", "-H", "--header", "-f", "--raw-field", "-F", "--field",
    "-q", "--jq", "-t", "--template", "--input", "--cache", "--hostname", "-p", "--preview",
})
GH_API_BODY_FLAGS = frozenset({"-f", "--raw-field", "-F", "--field", "--input"})
CURL_DATA_FLAGS = frozenset({
    "-d", "--data", "--data-raw", "--data-binary", "--data-urlencode",
    "--data-ascii", "--json", "-F", "--form", "--form-string",
})

SKILL_MD_PATH = re.compile(r"(?:^|[/\\ \t'\"`])github-pr/SKILL\.md(?:\b|['\"`\s]|$)")
SKILL_JSON_VALUE = re.compile(r'"skill"\s*:\s*"(?:[^"]*:)?github-pr"')
SLASH_COMMAND_RE = re.compile(r"<command-name>/(?:[^<]*:)?github-pr(?:\b|</command-name>)")
CLAUDE_BASE_DIR_RE = re.compile(r"Base directory for this skill:\s*\S*[/\\]github-pr(?:\s|$)")
CODEX_SKILL_NAME_RE = re.compile(r"<name>(?:[^<]*:)?github-pr</name>")
AG_SKILL_BLOCK_RE = re.compile(r"<SKILL>(.*?)</SKILL>", re.S)
AG_SKILL_MENTION_RE = re.compile(r'(?:"(?:[^"]*:)?github-pr"|\((?:[^)]*:)?github-pr\)|github-pr/SKILL\.md)')
CLAUDE_SKIP_TYPES = frozenset({
    "attachment",
    "api-request",
    "api-request-blob",
    "api-request-shape",
    "system",
    "queue-operation",
    "last-prompt",
    "custom-title",
    "ai-title",
    "pr-link",
    "progress",
    "file-history-snapshot",
    "summary",
})
CODEX_TOOL_CALL_TYPES = frozenset({"custom_tool_call", "function_call", "local_shell_call"})


def strip_heredocs(script: str) -> str:
    """Drop heredoc body lines so data passed to cat/tee is not parsed as shell commands."""
    kept: list[str] = []
    pending: list[tuple[str, bool]] = []
    for line in script.splitlines():
        if pending:
            delimiter, strip_tabs = pending[0]
            candidate = line.lstrip("\t") if strip_tabs else line
            if candidate == delimiter:
                pending.pop(0)
            continue
        kept.append(line)
        unquoted = strip_quoted_text(line)
        for match in HEREDOC_START.finditer(unquoted):
            strip_tabs = match.group(1) == "-"
            delimiter = next(group for group in match.groups()[1:] if group is not None)
            pending.append((delimiter, strip_tabs))
    return "\n".join(kept)


def strip_quoted_text(line: str) -> str:
    """Replace single- and double-quoted segments with spaces so heredoc scans skip literals."""
    out: list[str] = []
    i = 0
    quote: str | None = None
    while i < len(line):
        ch = line[i]
        if quote is None:
            if ch == "\\" and i + 1 < len(line):
                out.append(ch)
                out.append(line[i + 1])
                i += 2
                continue
            if ch == "#":
                break
            if ch in ("'", '"'):
                quote = ch
                out.append(" ")
            else:
                out.append(ch)
        elif quote == "'":
            if ch == "'":
                quote = None
            out.append(" ")
        else:
            if ch == "\\" and i + 1 < len(line):
                out.append("  ")
                i += 2
                continue
            if ch == '"':
                quote = None
            out.append(" ")
        i += 1
    return "".join(out)


def extract_paren_substitution(text: str, start: int) -> tuple[str, int]:
    """Read balanced $(...) starting after '$('. Returns (body, next_index)."""
    depth = 1
    i = start
    quote: str | None = None
    while i < len(text):
        ch = text[i]
        if quote == "'":
            if ch == "'":
                quote = None
        elif quote == '"':
            if ch == "\\" and i + 1 < len(text):
                i += 2
                continue
            if ch == '"':
                quote = None
        else:
            if ch == "\\" and i + 1 < len(text):
                i += 2
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return text[start:i], i + 1
        i += 1
    return text[start:], len(text)


def extract_backtick_substitution(text: str, start: int) -> tuple[str, int]:
    """Read `...` starting after '`'. Returns (body, next_index)."""
    out: list[str] = []
    i = start
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in ("`", "$", "\\"):
                out.append(nxt)
            else:
                out.append(ch)
                out.append(nxt)
            i += 2
            continue
        if ch == "`":
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return "".join(out), len(text)


def scan_commands(script: str, depth: int = 0) -> list[list[str]]:
    """Split a POSIX shell script into simple commands, including nested command substitutions."""
    if depth > 8:
        return []
    text = strip_heredocs(script)
    commands: list[list[str]] = []
    substitutions: list[str] = []
    current_cmd: list[str] = []
    current_word: list[str] = []
    in_word = False
    skip_next_word = False

    def flush_word() -> None:
        nonlocal in_word, skip_next_word
        if not in_word:
            return
        word = "".join(current_word)
        current_word.clear()
        in_word = False
        if skip_next_word:
            skip_next_word = False
            return
        if word in ("{", "}") and not current_cmd:
            return
        current_cmd.append(word)

    def flush_cmd() -> None:
        flush_word()
        if current_cmd:
            commands.append(list(current_cmd))
            current_cmd.clear()

    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            if text[i + 1] != "\n":
                current_word.append(text[i + 1])
                in_word = True
            i += 2
            continue
        if ch == "#" and not in_word:
            newline = text.find("\n", i)
            if newline == -1:
                break
            i = newline
            continue
        if ch == "'":
            in_word = True
            end = text.find("'", i + 1)
            if end == -1:
                current_word.append(text[i + 1:])
                break
            current_word.append(text[i + 1:end])
            i = end + 1
            continue
        if ch == '"':
            in_word = True
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt in ('"', "\\", "$", "`"):
                        current_word.append(nxt)
                    elif nxt != "\n":
                        current_word.append("\\")
                        current_word.append(nxt)
                    i += 2
                elif text[i:i + 2] == "$(":
                    body, i = extract_paren_substitution(text, i + 2)
                    substitutions.append(body)
                elif text[i] == "`":
                    body, i = extract_backtick_substitution(text, i + 1)
                    substitutions.append(body)
                else:
                    current_word.append(text[i])
                    i += 1
            if i < n and text[i] == '"':
                i += 1
            continue
        if text[i:i + 2] == "$(":
            in_word = True
            body, i = extract_paren_substitution(text, i + 2)
            substitutions.append(body)
            continue
        if ch == "`":
            in_word = True
            body, i = extract_backtick_substitution(text, i + 1)
            substitutions.append(body)
            continue
        if ch in (" ", "\t", "\r"):
            flush_word()
            i += 1
            continue
        if ch in (";", "\n", "(", ")"):
            flush_cmd()
            i += 1
            continue
        if text[i:i + 2] in ("&&", "||", "|&"):
            flush_cmd()
            i += 2
            continue
        if ch in ("|", "&"):
            flush_cmd()
            i += 1
            continue
        if ch in ("<", ">"):
            if in_word and "".join(current_word).isdigit():
                current_word.clear()
                in_word = False
            else:
                flush_word()
            if text[i:i + 3] in ("<<-", "<<<"):
                i += 3
                skip_next_word = True
            elif text[i:i + 2] in (">>", "<<", ">&", "<&", "<>", ">|"):
                op = text[i:i + 2]
                i += 2
                if op in (">&", "<&"):
                    while i < n and text[i] not in (" ", "\t", "\r", "\n", ";", "|", "&", "(", ")"):
                        i += 1
                else:
                    skip_next_word = True
            else:
                i += 1
                skip_next_word = True
            continue
        current_word.append(ch)
        in_word = True
        i += 1

    flush_cmd()
    for sub in substitutions:
        commands.extend(scan_commands(sub, depth + 1))
    return commands


def unwrap_command(tokens: list[str]) -> list[str]:
    """Strip shell keywords, leading env assignments, and common command wrappers."""
    cmd = list(tokens)
    while cmd:
        head = cmd[0]
        if head in SHELL_KEYWORDS or ENV_ASSIGNMENT.match(head):
            cmd.pop(0)
            continue
        prog = os.path.basename(head)
        if prog == "command":
            i = 1
            while i < len(cmd) and cmd[i].startswith("-") and cmd[i] != "--":
                if "v" in cmd[i] or "V" in cmd[i]:
                    return []
                i += 1
            if i < len(cmd) and cmd[i] == "--":
                i += 1
            cmd = cmd[i:]
            continue
        if prog == "exec":
            i = 1
            while i < len(cmd) and cmd[i].startswith("-") and cmd[i] != "--":
                i += 2 if cmd[i] == "-a" else 1
            if i < len(cmd) and cmd[i] == "--":
                i += 1
            cmd = cmd[i:]
            continue
        if prog == "nohup":
            cmd.pop(0)
            continue
        if prog == "env":
            i = 1
            split_done = False
            while i < len(cmd):
                tok = cmd[i]
                if tok == "--":
                    i += 1
                    break
                if tok in ("-u", "-C", "--unset", "--chdir"):
                    i += 2
                    continue
                if tok == "-S" and i + 1 < len(cmd):
                    expanded = scan_commands(cmd[i + 1])
                    rest = cmd[i + 2:]
                    cmd = (expanded[0] if expanded else []) + rest
                    split_done = True
                    break
                if tok.startswith("-") or ENV_ASSIGNMENT.match(tok):
                    i += 1
                    continue
                break
            else:
                return []
            if not split_done:
                cmd = cmd[i:]
            continue
        if prog == "sudo":
            i = 1
            while i < len(cmd) and cmd[i].startswith("-") and cmd[i] != "--":
                i += 2 if cmd[i] in ("-u", "-g", "-p", "-C", "-h", "-r", "-t") else 1
            if i < len(cmd) and cmd[i] == "--":
                i += 1
            cmd = cmd[i:]
            continue
        if prog == "timeout":
            i = 1
            while i < len(cmd) and cmd[i].startswith("-") and cmd[i] != "--":
                i += 2 if cmd[i] in ("-s", "-k", "--signal", "--kill-after") else 1
            if i < len(cmd) and cmd[i] == "--":
                i += 1
            cmd = cmd[i + 1:]
            continue
        break
    return cmd


def is_help_invocation(args: list[str]) -> bool:
    for tok in args:
        if tok == "--":
            return False
        if tok in ("-h", "--help"):
            return True
    return False


def check_gh_command(args: list[str]) -> str | None:
    if is_help_invocation(args):
        return None
    positional: list[str] = []
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            positional.extend(args[i + 1:])
            break
        if tok in GH_GLOBAL_VALUE_FLAGS:
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        positional.append(tok)
        if positional[0] == "api":
            return check_gh_api(args[i + 1:])
        i += 1

    if len(positional) >= 2 and positional[0] == "pr" and positional[1] == "create":
        return "gh pr create"
    if len(positional) >= 2 and positional[0] == "stack" and positional[1] == "submit":
        return "gh stack submit"
    return None


def check_gh_api(args: list[str]) -> str | None:
    method: str | None = None
    has_body = False
    endpoint: str | None = None
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            if endpoint is None and i + 1 < len(args):
                endpoint = args[i + 1]
            break
        if tok in ("-X", "--method") and i + 1 < len(args):
            method = args[i + 1].upper()
            i += 2
            continue
        if tok.startswith("--method="):
            method = tok.split("=", 1)[1].upper()
            i += 1
            continue
        if tok.startswith("-X") and len(tok) > 2:
            method = tok[2:].upper()
            i += 1
            continue
        if tok in GH_API_BODY_FLAGS:
            has_body = True
            i += 2
            continue
        if tok.startswith(("--raw-field=", "--field=", "--input=")) or (
            len(tok) > 2 and tok[:2] in ("-f", "-F")
        ):
            has_body = True
            i += 1
            continue
        if tok in GH_API_VALUE_FLAGS:
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        if endpoint is None:
            endpoint = tok
        i += 1

    if endpoint is None:
        return None
    effective_method = method or ("POST" if has_body else "GET")
    if effective_method == "POST" and REST_PULLS_PATH.match(endpoint):
        return f"gh api POST {endpoint}"
    if endpoint.strip("/") == "graphql" and any(CREATE_PR_MUTATION.search(arg) for arg in args):
        return "gh api graphql createPullRequest"
    return None


def check_curl_command(args: list[str]) -> str | None:
    if is_help_invocation(args):
        return None
    method: str | None = None
    force_get = False
    has_data = False
    targets_pulls = False
    targets_graphql = False
    i = 0
    while i < len(args):
        tok = args[i]
        if tok in ("-X", "--request") and i + 1 < len(args):
            method = args[i + 1].upper()
            i += 2
            continue
        if tok.startswith("--request="):
            method = tok.split("=", 1)[1].upper()
            i += 1
            continue
        if tok.startswith("-X") and len(tok) > 2:
            method = tok[2:].upper()
            i += 1
            continue
        if tok in ("-G", "--get"):
            force_get = True
            i += 1
            continue
        if tok in CURL_DATA_FLAGS:
            has_data = True
            i += 2
            continue
        if tok.startswith(("--data=", "--data-raw=", "--data-binary=", "--data-urlencode=", "--json=", "--form=")) or (
            len(tok) > 2 and tok[:2] in ("-d", "-F")
        ):
            has_data = True
            i += 1
            continue
        if CURL_PULLS_URL.search(tok):
            targets_pulls = True
        if "api.github.com/graphql" in tok:
            targets_graphql = True
        i += 1

    effective_method = method or ("GET" if force_get else ("POST" if has_data else "GET"))
    if targets_pulls and effective_method == "POST":
        return "curl POST GitHub pulls API"
    if targets_graphql and any(CREATE_PR_MUTATION.search(arg) for arg in args):
        return "curl GraphQL createPullRequest"
    return None


def extract_shell_c_script(args: list[str]) -> str | None:
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            return None
        if tok == "-c" or (tok.startswith("-") and not tok.startswith("--") and "c" in tok[1:]):
            return args[i + 1] if i + 1 < len(args) else None
        if not tok.startswith("-"):
            return None
        i += 1
    return None


def find_pr_create_shell_command(script: str, depth: int = 0) -> str | None:
    if depth > 8:
        return None
    for raw_cmd in scan_commands(script, depth):
        cmd = unwrap_command(raw_cmd)
        if not cmd:
            continue
        prog = os.path.basename(cmd[0])
        args = cmd[1:]
        if prog in SHELL_NAMES:
            nested = extract_shell_c_script(args)
            if nested is not None:
                found = find_pr_create_shell_command(nested, depth + 1)
                if found:
                    return found
        elif prog == "gh":
            found = check_gh_command(args)
            if found:
                return found
        elif prog == "curl":
            found = check_curl_command(args)
            if found:
                return found
        if "acp-mcp-call" in cmd:
            idx = cmd.index("acp-mcp-call")
            if idx + 1 < len(cmd) and cmd[idx + 1] in BLOCKED_MCP_TOOLS:
                return f"acp-mcp-call {cmd[idx + 1]}"
    return None


def _check_mcp_tool(tool_name: str, tool_args: Mapping[str, object]) -> str | None:
    if (
        tool_name in BLOCKED_MCP_TOOLS
        or tool_name.rsplit("__", 1)[-1] in BLOCKED_MCP_TOOLS
        or tool_name.endswith(("_pull_request_create", "_create_pull_request"))
    ):
        return tool_name
    if (
        tool_name == "tool_call"
        or tool_name.rsplit("__", 1)[-1] == "tool_call"
        or tool_name.endswith("_tool_call")
    ):
        target = tool_args.get("name")
        if isinstance(target, str) and target in BLOCKED_MCP_TOOLS:
            return f"{tool_name}({target})"
    return None


def _command_string(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return shlex.join(value)
    return None


def inspect_payload(payload: Mapping[str, object]) -> tuple[str | None, str | None, str | None]:
    """Return (harness, blocked_action, transcript_path) for a PreToolUse hook payload."""
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, Mapping):
        tool_name = tool_call.get("name")
        args = tool_call.get("args")
        transcript = payload.get("transcriptPath")
        transcript_path = transcript if isinstance(transcript, str) and transcript else None
        if not isinstance(tool_name, str) or not isinstance(args, Mapping):
            return "antigravity", None, transcript_path
        if tool_name == "run_command":
            cmd = _command_string(args.get("CommandLine"))
            return "antigravity", (find_pr_create_shell_command(cmd) if cmd else None), transcript_path
        return "antigravity", _check_mcp_tool(tool_name, args), transcript_path

    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    transcript = payload.get("transcript_path")
    transcript_path = transcript if isinstance(transcript, str) and transcript else None
    if not isinstance(tool_name, str) or not isinstance(tool_input, Mapping):
        return None, None, None
    if tool_name == "Bash":
        cmd = _command_string(tool_input.get("command"))
        return "claude", (find_pr_create_shell_command(cmd) if cmd else None), transcript_path
    if tool_name in ("exec_command", "shell_command"):
        cmd = _command_string(tool_input.get("command")) or _command_string(tool_input.get("cmd"))
        return "claude", (find_pr_create_shell_command(cmd) if cmd else None), transcript_path
    return "claude", _check_mcp_tool(tool_name, tool_input), transcript_path


def _normalize_slashes(value: str) -> str:
    return value.replace("\\\\", "/").replace("\\", "/")


def _extract_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = [
            item.get("text", "")
            for item in value
            if isinstance(item, Mapping) and isinstance(item.get("text"), str)
        ]
        return "\n".join(parts)
    return ""


def _matches_generic_load(text: str) -> bool:
    normalized = _normalize_slashes(text)
    if SKILL_MD_PATH.search(normalized):
        return True
    unescaped = text.replace('\\"', '"')
    if SKILL_JSON_VALUE.search(unescaped):
        return True
    if SLASH_COMMAND_RE.search(unescaped) or CLAUDE_BASE_DIR_RE.search(unescaped):
        return True
    if CODEX_SKILL_NAME_RE.search(unescaped):
        return True
    for block in AG_SKILL_BLOCK_RE.findall(unescaped):
        if AG_SKILL_MENTION_RE.search(_normalize_slashes(block)):
            return True
    return False


def _record_loaded_github_pr(
    record: Mapping[str, object],
    failed_claude_ids: set[str],
    failed_ag_steps: set[int],
) -> bool:
    rtype = record.get("type")
    if (
        rtype in CLAUDE_SKIP_TYPES
        or (isinstance(rtype, str) and rtype.startswith("api-request"))
        or rtype in ("world_state", "SYSTEM_MESSAGE", "GENERIC", "CHECKPOINT")
    ):
        return False

    if rtype == "USER_INPUT":
        content = str(record.get("content") or "")
        end_request = content.rfind("</USER_REQUEST>")
        meta = content[end_request:] if end_request != -1 else content
        for block in AG_SKILL_BLOCK_RE.findall(meta):
            if AG_SKILL_MENTION_RE.search(_normalize_slashes(block)):
                return True
        return False

    if rtype == "PLANNER_RESPONSE":
        step_index = record.get("step_index")
        has_step = isinstance(step_index, int) and not isinstance(step_index, bool)
        tool_calls = record.get("tool_calls")
        if not isinstance(tool_calls, list):
            return False
        for offset, call in enumerate(tool_calls, start=1):
            if not isinstance(call, Mapping):
                continue
            if has_step and (step_index + offset) in failed_ag_steps:
                continue
            serialized = json.dumps(call.get("args") or {}, ensure_ascii=False)
            if SKILL_MD_PATH.search(_normalize_slashes(serialized)) or SKILL_JSON_VALUE.search(serialized):
                return True
        return False

    if rtype == "assistant":
        message = record.get("message")
        content = message.get("content") if isinstance(message, Mapping) else None
        if not isinstance(content, list):
            return False
        for block in content:
            if not isinstance(block, Mapping) or block.get("type") != "tool_use":
                continue
            call_id = block.get("id")
            if isinstance(call_id, str) and call_id in failed_claude_ids:
                continue
            tool_input = block.get("input")
            if not isinstance(tool_input, Mapping):
                continue
            if block.get("name") == "Skill":
                skill_name = str(tool_input.get("skill") or "").rsplit(":", 1)[-1].strip()
                if skill_name == "github-pr":
                    return True
            serialized = json.dumps(tool_input, ensure_ascii=False)
            if SKILL_MD_PATH.search(_normalize_slashes(serialized)):
                return True
        return False

    if rtype == "user":
        message = record.get("message")
        content = _extract_text(message.get("content") if isinstance(message, Mapping) else None)
        if SLASH_COMMAND_RE.search(content):
            return True
        if record.get("isMeta") and CLAUDE_BASE_DIR_RE.search(content):
            return True
        return False

    if rtype == "response_item":
        payload = record.get("payload")
        if not isinstance(payload, Mapping):
            return False
        ptype = payload.get("type")
        if ptype == "message":
            if payload.get("role") != "user":
                return False
            content = _extract_text(payload.get("content"))
            return bool(CODEX_SKILL_NAME_RE.search(content) or SLASH_COMMAND_RE.search(content))
        if ptype in CODEX_TOOL_CALL_TYPES:
            serialized = json.dumps(payload, ensure_ascii=False)
            return bool(SKILL_MD_PATH.search(_normalize_slashes(serialized)))
        return False

    return _matches_generic_load(json.dumps(record, ensure_ascii=False))


def _parse_json_bytes(raw: bytes) -> object:
    try:
        return json.loads(raw)
    except UnicodeDecodeError:
        return json.loads(raw.decode("utf-8", errors="replace"))


def _is_fast_skip_claude_line(buf: mmap.mmap | bytes, pos: int, end: int) -> bool:
    if buf[pos:pos + 21].startswith((b'{"type":"api-request', b'{"type": "api-request')):
        return True
    h_end = end if (end - pos) <= 512 else pos + 512
    if (
        buf.find(b'"attachment":{', pos, h_end) != -1
        and buf.find(b'"type":"user"', pos, h_end) == -1
        and buf.find(b'"type":"assistant"', pos if (end - pos) <= 1024 else end - 1024, end) == -1
    ):
        return True
    return False


def _scan_transcript_buf(buf: mmap.mmap | bytes, size: int) -> bool:
    if buf.find(b"github-pr") == -1:
        return False

    failed_claude_ids: set[str] = set()
    failed_ag_steps: set[int] = set()
    candidates: list[tuple[int, int]] = []

    pos = 0
    while pos < size:
        nl = buf.find(b"\n", pos)
        end = size if nl == -1 else nl
        if end - pos > 2 and not _is_fast_skip_claude_line(buf, pos, end):
            if buf.find(b'"is_error"', pos, end) != -1 and buf.find(b'"tool_result"', pos, end) != -1:
                try:
                    rec = _parse_json_bytes(buf[pos:end])
                except json.JSONDecodeError:
                    rec = None
                if isinstance(rec, Mapping) and rec.get("type") == "user":
                    message = rec.get("message")
                    content = message.get("content") if isinstance(message, Mapping) else None
                    for block in content if isinstance(content, list) else []:
                        if (
                            isinstance(block, Mapping)
                            and block.get("type") == "tool_result"
                            and block.get("is_error")
                            and isinstance(block.get("tool_use_id"), str)
                        ):
                            failed_claude_ids.add(block["tool_use_id"])
            elif buf.find(b'"GENERIC"', pos, end) != -1 and (
                buf.find(b'"ERROR"', pos, end) != -1 or buf.find(b'"error"', pos, end) != -1
            ):
                try:
                    rec = _parse_json_bytes(buf[pos:end])
                except json.JSONDecodeError:
                    rec = None
                if (
                    isinstance(rec, Mapping)
                    and rec.get("type") == "GENERIC"
                    and isinstance(rec.get("step_index"), int)
                    and not isinstance(rec.get("step_index"), bool)
                    and (rec.get("status") == "ERROR" or bool(rec.get("error")))
                ):
                    failed_ag_steps.add(rec["step_index"])
            if buf.find(b"github-pr", pos, end) != -1:
                candidates.append((pos, end))
        pos = end + 1

    for pos, end in candidates:
        raw_line = buf[pos:end]
        try:
            rec = _parse_json_bytes(raw_line)
        except json.JSONDecodeError:
            if _matches_generic_load(raw_line.decode("utf-8", errors="replace")):
                return True
            continue
        if isinstance(rec, Mapping) and _record_loaded_github_pr(rec, failed_claude_ids, failed_ag_steps):
            return True
    return False


def _scan_transcript_file(path: Path) -> bool:
    with path.open("rb") as stream:
        try:
            size = os.fstat(stream.fileno()).st_size
            if size == 0:
                return False
            mm = mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            raw = stream.read()
            return _scan_transcript_buf(raw, len(raw)) if raw else False
        with mm:
            return _scan_transcript_buf(mm, size)


def transcript_loaded_github_pr(transcript_path: str | None) -> bool | None:
    """Return True if loaded, False if unloaded, or None to fail open when unreadable."""
    if not transcript_path:
        return None
    path = Path(transcript_path).expanduser()
    try:
        if not path.is_file():
            return None
        if _scan_transcript_file(path):
            return True
    except OSError:
        return None

    # Antigravity compact transcript.jsonl can truncate long USER_INPUT <SKILL> blocks;
    # fall back to sibling transcript_full.jsonl when present.
    if path.name == "transcript.jsonl":
        full = path.with_name("transcript_full.jsonl")
        try:
            if full.is_file() and _scan_transcript_file(full):
                return True
        except OSError:
            pass
    return False


def main() -> None:
    try:
        raw = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return
    if not isinstance(raw, Mapping):
        return

    harness, blocked, transcript_path = inspect_payload(raw)
    if harness is None or blocked is None:
        return
    loaded = transcript_loaded_github_pr(transcript_path)
    if loaded is None or loaded:
        return

    reason = f"{REASON} (blocked: {blocked})"
    if harness == "antigravity":
        decision: dict[str, object] = {
            "decision": "deny",
            "reason": reason,
        }
    else:
        decision = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    json.dump(decision, sys.stdout)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
