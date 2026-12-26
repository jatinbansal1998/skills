"""Collector output regressions from the first retrospective."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "retro.py"
spec = importlib.util.spec_from_file_location("retro", SCRIPT)
retro = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = retro
spec.loader.exec_module(retro)


class InventoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        self.claude = self.tmp / "claude"
        self.codex = self.tmp / "codex"
        self.grok = self.tmp / "grok"
        for folder in (self.claude, self.codex, self.grok):
            folder.mkdir()
        self.enterContext(
            patch.dict(
                retro.ROOTS,
                {"Claude Code": self.claude, "Codex": self.codex, "Grok": self.grok},
                clear=True,
            )
        )

    def write_codex_session(self, name: str, start: datetime, *, extra_turns: list[tuple[datetime, str, str]] | None = None) -> Path:
        ts = start.isoformat().replace("+00:00", "Z")
        records: list[dict] = [
            {"type": "session_meta", "timestamp": ts, "payload": {"cwd": "/repo/app"}},
            {"type": "response_item", "timestamp": ts, "payload": {"type": "message", "role": "user", "content": "# AGENTS.md instructions\nInjected rules"}},
            {"type": "response_item", "timestamp": ts, "payload": {"type": "message", "role": "user", "content": "<skill>Injected skill</skill>"}},
            {"type": "response_item", "timestamp": ts, "payload": {"type": "message", "role": "user", "content": "<environment_context>Injected environment</environment_context>"}},
            {"type": "response_item", "timestamp": ts, "payload": {"type": "message", "role": "user", "content": "Fix missing broker health checks"}},
            {"type": "event_msg", "timestamp": ts, "payload": {"type": "item_completed", "item": {"type": "AgentMessage", "content": "Detailed final reply"}}},
        ]
        for moment, role, body in extra_turns or []:
            records.append({
                "type": "response_item",
                "timestamp": moment.isoformat().replace("+00:00", "Z"),
                "payload": {"type": "message", "role": role, "content": body},
            })
        path = self.codex / name
        path.write_text("\n".join(json.dumps(r) for r in records))
        return path

    def run_cli(self, *args: str) -> str:
        output = io.StringIO()
        with patch.object(sys, "argv", [str(SCRIPT), *args]), contextlib.redirect_stdout(output):
            retro.main()
        return output.getvalue()

    def test_inventory_reads_real_claude_codex_and_grok_logs_without_injected_or_blob_noise(self) -> None:
        now = datetime.now(timezone.utc)
        now_s = now.isoformat().replace("+00:00", "Z")
        compact = lambda obj: json.dumps(obj, separators=(",", ":"))

        self.write_codex_session("codex-1.jsonl", now - timedelta(minutes=10))
        claude_lines = [
            {"type": "api-request-blob", "timestamp": now_s, "message": {"content": "blob noise"}},
            {"parentUuid": "p", "attachment": {"type": "prompt_snapshot", "body": "x" * 1000}, "type": "attachment"},
            {"type": "ai-title", "aiTitle": "Claude Title", "timestamp": now_s},
            {"type": "user", "turnOrigin": "human", "timestamp": now_s, "cwd": "/repo/app",
             "message": {"role": "user", "content": "Investigate order retries"}},
            {"type": "user", "timestamp": now_s, "message": {"role": "user", "content": [{"type": "tool_result", "content": "ignored"}]}},
            {"type": "assistant", "timestamp": now_s, "isSidechain": True, "message": {"content": [{"type": "text", "text": "sidechain ignored"}]}},
            {"type": "assistant", "timestamp": now_s, "message": {"content": [{"type": "text", "text": "Found retry bug."}]}},
        ]
        claude_path = self.claude / "claude-1.jsonl"
        claude_path.write_text("\n".join(compact(line) for line in claude_lines))

        # Helper session must be filtered out of inventory
        helper_path = self.claude / "helper.jsonl"
        helper_path.write_text(compact({
            "type": "user", "turnOrigin": "human", "timestamp": now_s,
            "message": {"role": "user", "content": "You generate concise git branch names"},
        }))

        # Grok: chat_history.jsonl takes precedence over prompt_history.jsonl
        (self.grok / "chat_history.jsonl").write_text("\n".join(json.dumps(r) for r in [
            {"type": "user", "timestamp": now_s, "message": "Summarize market breadth"},
            {"type": "assistant", "timestamp": now_s, "content": "Breadth improved."},
        ]))
        (self.grok / "prompt_history.jsonl").write_text(json.dumps({"timestamp": now_s, "prompt": "Should be skipped"}))

        output = self.run_cli()
        self.assertIn("sessions: 3 | shown: 3", output)
        self.assertIn("[Codex] Fix missing broker health checks", output)
        self.assertIn("[Claude Code] Investigate order retries", output)
        self.assertIn("[Grok] Summarize market breadth", output)
        self.assertNotIn("Injected", output)
        self.assertNotIn("Detailed final reply", output)
        self.assertNotIn("Should be skipped", output)
        self.assertNotIn("concise git branch names", output)

        shown_claude = self.run_cli("--show", str(claude_path))
        self.assertIn("=== Claude Title [Claude Code]", shown_claude)
        self.assertIn("Found retry bug.", shown_claude)
        self.assertNotIn("sidechain ignored", shown_claude)

    def test_default_inventory_is_capped(self) -> None:
        now = datetime.now(timezone.utc)
        for i in range(31):
            self.write_codex_session(f"session-{i:02d}.jsonl", now - timedelta(minutes=31 - i))
        output = self.run_cli()
        self.assertEqual(30, sum(line.startswith("  ") and "session-" in line for line in output.splitlines()))
        self.assertIn("sessions: 31 | shown: 30", output)

    def test_limit_selects_latest_activity_not_start(self) -> None:
        now = datetime.now(timezone.utc)
        self.write_codex_session(
            "older-active.jsonl",
            now - timedelta(hours=3),
            extra_turns=[(now - timedelta(minutes=5), "assistant", "Recent activity")],
        )
        self.write_codex_session("newer-idle.jsonl", now - timedelta(hours=1))
        output = self.run_cli("--limit", "1")
        self.assertIn("older-active.jsonl", output)
        self.assertNotIn("newer-idle.jsonl", output)
        self.assertIn("shown: 1", output)

    def test_show_preserves_injected_context_and_reply(self) -> None:
        selected = self.write_codex_session("selected.jsonl", datetime.now(timezone.utc))
        output = self.run_cli("--show", str(selected))
        self.assertIn("Injected rules", output)
        self.assertIn("Detailed final reply", output)


class ToolCallTests(unittest.TestCase):
    """--tools reads Bash calls from Claude Code and exec calls from Codex."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        self.claude = self.tmp / "claude"
        self.codex = self.tmp / "codex"
        self.claude.mkdir()
        self.codex.mkdir()
        self.enterContext(patch.dict(retro.ROOTS, {"Claude Code": self.claude, "Codex": self.codex}, clear=True))

    def write_claude(self, *calls: tuple[str, str, bool]) -> None:
        lines = []
        for number, (command, output, failed) in enumerate(calls):
            lines.append({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": f"t{number}", "name": "Bash", "input": {"command": command}}]}})
            lines.append({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"t{number}", "content": output, "is_error": failed}]}})
        (self.claude / "session.jsonl").write_text("\n".join(json.dumps(line) for line in lines))

    def run_tools(self) -> str:
        output = io.StringIO()
        with patch.object(sys, "argv", [str(SCRIPT), "--tools"]), patch.object(
            retro, "history_heads", return_value={}
        ), contextlib.redirect_stdout(output):
            retro.main()
        return output.getvalue()

    def test_missing_commands_are_named_and_scaffolding_skipped(self) -> None:
        self.write_claude(
            ("cd ~/repo && export X=1; tmux ls", "(eval):1: command not found: tmux", True),
            ("cd ~/repo && git status", "On branch main", False),
        )
        output = self.run_tools()
        self.assertIn("Missing commands: tmux 1", output)
        self.assertIn("tmux 1", output.split("Top commands: ")[1].splitlines()[0])
        self.assertNotIn("cd 2", output)

    def test_refused_calls_are_not_counted_as_failures(self) -> None:
        self.write_claude(("rm -rf build", "The user doesn't want to take this action right now.", True))
        output = self.run_tools()
        self.assertIn("denied by user 1", output)
        self.assertNotIn("other error", output)

    def test_codex_exec_calls_are_read(self) -> None:
        def call(call_id: str, command: str) -> dict:
            return {"type": "response_item", "payload": {"type": "custom_tool_call", "call_id": call_id,
                                                         "input": f'tools.exec_command({{cmd:"{command}"}})'}}

        def result(call_id: str, body: str) -> dict:
            return {"type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": call_id,
                                                         "output": [{"type": "input_text", "text": body}]}}

        # Two calls in flight: each output must go to its own call.
        lines = [call("a", "python -V"), call("b", "make build"),
                 result("a", "zsh:1: command not found: python"),
                 result("b", '{"exit_code":2} make: *** No rule to make target')]
        (self.codex / "rollout.jsonl").write_text("\n".join(json.dumps(line) for line in lines))
        output = self.run_tools()
        self.assertIn("== Codex: 2 calls, 2 with an error", output)
        self.assertIn("Missing commands: python 1", output)
        self.assertIn("make | other error | make build", output)

    def test_secret_values_are_redacted(self) -> None:
        self.write_claude(*[("API_TOKEN=hunter2value curl https://x", "curl: (6) not resolved: No such file or directory", True)] * 5)
        output = self.run_tools()
        self.assertIn("API_TOKEN=<redacted>", output)
        self.assertNotIn("hunter2value", output)

    def test_short_secrets_in_headers_json_and_quotes_are_redacted(self) -> None:
        for line in ['curl -H "Authorization: Bearer s3cret" x', '{"api_key": "s3cret"}',
                     "{'api_key': 's3cret'}", 'access-token: s3cret', 'https://u:s3cret@host/x',
                     'PASSWORD = "s3 cret" run', "curl 'https://x/?token=s3cret&q=1'"]:
            self.assertNotIn("s3", retro.redact(line), line)

    def test_calls_before_the_window_are_left_out(self) -> None:
        old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        lines = [
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "old", "name": "Bash", "input": {"command": "vim notes"}}]}},
            {"type": "user", "timestamp": old, "message": {"content": [
                {"type": "tool_result", "tool_use_id": "old", "content": "command not found: vim", "is_error": True}]}},
        ]
        (self.claude / "session.jsonl").write_text("\n".join(json.dumps(line) for line in lines))
        self.assertIn("shell tool calls: 0", self.run_tools())

    def test_api_request_blob_is_not_double_counted(self) -> None:
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        compact = lambda obj: json.dumps(obj, separators=(",", ":"))
        lines = [
            {"type": "api-request-blob", "message": {"content": [
                {"type": "tool_use", "id": "dup", "name": "Bash", "input": {"command": "git status"}}]}},
            {"type": "api-request-blob", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "dup", "content": "On branch main", "is_error": False}]}},
            {"parentUuid": "p", "attachment": {"type": "prompt_snapshot", "body": "x" * 2000}, "type": "attachment"},
            {"parentUuid": "p", "message": {"content": [
                {"type": "tool_use", "id": "real", "name": "Bash", "input": {"command": "git status"}}]},
             "type": "assistant", "timestamp": now},
            {"parentUuid": "p", "type": "user", "message": {"role": "user", "content": [
                {"tool_use_id": "real", "type": "tool_result", "content": "On branch main", "is_error": False}]},
             "timestamp": now},
        ]
        (self.claude / "compact.jsonl").write_text("\n".join(compact(line) for line in lines))
        output = self.run_tools()
        self.assertIn("== Claude Code: 1 calls, 0 with an error", output)


class SkillUseTests(unittest.TestCase):
    """--skills counts sessions that loaded a skill or read its files, not ones that only saw its path."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        self.claude = self.tmp / "claude"
        self.codex = self.tmp / "codex"
        skills = self.tmp / ".agents" / "skills"
        for path in ("github-pr/SKILL.md", "github-pr/references/stacks.md", "github-pr/references/screenshots.md",
                     "doc-style/SKILL.md"):
            (skills / path).parent.mkdir(parents=True, exist_ok=True)
            (skills / path).write_text("x")
        self.skills = skills
        self.claude.mkdir()
        self.codex.mkdir()
        self.enterContext(patch.dict(retro.ROOTS, {"Claude Code": self.claude, "Codex": self.codex}, clear=True))
        self.enterContext(patch.object(retro, "SKILL_ROOTS", (skills,)))

    def write(self, path: Path, *records: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(record) for record in records))

    def tool_use(self, name: str, tool_input: dict) -> dict:
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": name, "input": tool_input}]}}

    def run_skills(self) -> str:
        output = io.StringIO()
        with patch.object(sys, "argv", [str(SCRIPT), "--skills"]), contextlib.redirect_stdout(output):
            retro.main()
        return output.getvalue()

    def test_loads_and_read_paths_count_but_listed_paths_do_not(self) -> None:
        listing = f"{self.skills}/doc-style/SKILL.md\n{self.skills}/github-pr/references/screenshots.md"
        self.write(self.claude / "s.jsonl",
                   self.tool_use("Skill", {"skill": "github-pr"}),
                   self.tool_use("Read", {"file_path": f"{self.skills}/github-pr/references/stacks.md"}),
                   {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": listing}]}})
        output = self.run_skills()
        self.assertIn("Loaded: github-pr 1\n", output)
        self.assertIn("Installed, never loaded: doc-style", output)
        self.assertIn("github-pr: read references/stacks.md 1 | never read: references/screenshots.md", output)

    def test_codex_skill_blocks_and_commands_count_but_the_skill_listing_does_not(self) -> None:
        def message(role: str, body: str) -> dict:
            return {"type": "response_item", "payload": {"type": "message", "role": role,
                                                         "content": [{"type": "input_text", "text": body}]}}

        self.write(self.codex / "rollout.jsonl",
                   message("developer", "- doc-style: terse docs (file: ~/.agents/skills/doc-style/SKILL.md)"),
                   message("user", "<skill>\n<name>github-pr</name>\n<path>~/.agents/skills/github-pr/SKILL.md</path>"),
                   {"type": "response_item", "payload": {"type": "custom_tool_call", "call_id": "a",
                                                         "input": 'exec({cmd:"cat ~/.agents/skills/github-pr/references/stacks.md"})'}})
        output = self.run_skills()
        self.assertIn("Loaded: github-pr 1\n", output)
        self.assertIn("Installed, never loaded: doc-style", output)
        self.assertIn("read references/stacks.md 1", output)

    def test_a_subagent_transcript_counts_with_its_parent_session(self) -> None:
        self.write(self.claude / "p" / "abc.jsonl", self.tool_use("Skill", {"skill": "github-pr"}))
        self.write(self.claude / "p" / "abc" / "subagents" / "agent-1.jsonl", self.tool_use("Skill", {"skill": "github-pr"}))
        output = self.run_skills()
        self.assertIn("sessions read: 1", output)
        self.assertIn("Loaded: github-pr 1\n", output)

    def test_api_request_blob_does_not_count_as_skill_use(self) -> None:
        compact = lambda obj: json.dumps(obj, separators=(",", ":"))
        blob = {"type": "api-request-blob", "message": {"content": [
            {"type": "tool_use", "id": "b1", "name": "Skill", "input": {"skill": "doc-style"}}]}}
        real = {"parentUuid": "p", "message": {"content": [
            {"type": "tool_use", "id": "r1", "name": "Skill", "input": {"skill": "github-pr"}}]},
            "type": "assistant"}
        (self.claude / "blob.jsonl").write_text("\n".join([compact(blob), compact(real)]))
        output = self.run_skills()
        self.assertIn("Loaded: github-pr 1\n", output)
        self.assertIn("Installed, never loaded: doc-style", output)


class AntigravityTests(unittest.TestCase):
    """Antigravity transcripts work across inventory, --show, --tools, and --skills."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        self.ag = self.tmp / "ag"
        self.claude = self.tmp / "claude"
        self.codex = self.tmp / "codex"
        self.gemini_skills = self.tmp / ".gemini" / "config" / "skills"
        for rel in ("github-pr/SKILL.md", "github-pr/references/stacks.md", "doc-style/SKILL.md"):
            p = self.gemini_skills / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x")
        for d in (self.ag, self.claude, self.codex):
            d.mkdir(parents=True)
        self.enterContext(patch.dict(retro.ROOTS, {
            "Claude Code": self.claude,
            "Codex": self.codex,
            "Antigravity": self.ag,
        }, clear=True))
        self.enterContext(patch.object(retro, "SKILL_ROOTS", (self.gemini_skills,)))

    def write_transcript(self, conv_id: str, records: list[dict], filename: str = "transcript_full.jsonl") -> Path:
        path = self.ag / conv_id / ".system_generated" / "logs" / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(r) for r in records))
        return path

    def run_cli(self, *args: str) -> str:
        output = io.StringIO()
        with patch.object(sys, "argv", [str(SCRIPT), *args]), patch.object(
            retro, "history_heads", return_value={}
        ), contextlib.redirect_stdout(output):
            retro.main()
        return output.getvalue()

    def test_inventory_prefers_full_transcript_and_unwraps_user_request(self) -> None:
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        compact = [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": now,
             "content": "<USER_REQUEST>\n<t3_code_instructions>truncated..."},
        ]
        full = [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": now,
             "content": "<USER_REQUEST>\n<t3_code_instructions>rules</t3_code_instructions>\n<user_request>\nAudit skill triggers\n</user_request>\n</USER_REQUEST>"},
            {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": now, "content": "Audited 3 skills."},
        ]
        self.write_transcript("conv-1", compact, "transcript.jsonl")
        full_path = self.write_transcript("conv-1", full, "transcript_full.jsonl")

        inv = self.run_cli()
        self.assertIn("sessions: 1 | shown: 1", inv)
        self.assertIn("[Antigravity] Audit skill triggers", inv)
        self.assertNotIn("t3_code_instructions", inv)

        shown = self.run_cli("--show", str(full_path))
        self.assertIn("you: Audit skill triggers", shown)
        self.assertIn("Last reply: Audited 3 skills.", shown)

    def test_tools_reads_run_command_strips_header_and_respects_window(self) -> None:
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat().replace("+00:00", "Z")
        records = [
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "exit_code": 127, "created_at": now,
             "content": "Created At: 2026-12-24\nCompleted At: 2026-12-24\nCommand exited with code 127.\n\nCommand output:\nzsh:1: command not found: jq"},
            {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": now,
             "tool_calls": [{"name": "run_command", "args": {"CommandLine": "cd repo && jq . a.json"}}]},
            {"step_index": 3, "type": "PLANNER_RESPONSE", "created_at": old,
             "tool_calls": [{"name": "run_command", "args": {"CommandLine": "git status"}}]},
            {"step_index": 4, "type": "GENERIC", "status": "DONE", "exit_code": 0, "created_at": old,
             "content": "On branch main"},
        ]
        self.write_transcript("conv-tools", records)
        out = self.run_cli("--tools")
        self.assertIn("== Antigravity: 1 calls, 1 with an error", out)
        self.assertIn("Missing commands: jq 1", out)
        self.assertNotIn("Created At:", out)

    def test_skills_counts_slash_reads_and_rolls_up_subagent(self) -> None:
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        parent = [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": now,
             "content": '<USER_REQUEST>ship it</USER_REQUEST>\n<SKILL>The user invoked the "github-pr" skill.</SKILL>'},
            {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": now, "tool_calls": [
                {"name": "read_file", "args": {"Path": str(self.gemini_skills / "github-pr/references/stacks.md")}},
                {"name": "invoke_subagent", "args": {"TypeName": "research"}},
            ]},
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "created_at": now, "content": "stacks"},
            {"step_index": 3, "type": "GENERIC", "status": "DONE", "created_at": now,
             "content": '{"conversationId": "conv-child"}'},
        ]
        child = [
            {"step_index": 0, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "created_at": now, "content": "check doc"},
            {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": now, "content": "checked", "tool_calls": [
                {"name": "read_file", "args": {"Path": str(self.gemini_skills / "doc-style/SKILL.md")}},
            ]},
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "created_at": now, "content": "ok"},
        ]
        self.write_transcript("conv-parent", parent)
        self.write_transcript("conv-child", child)

        out = self.run_cli("--skills")
        self.assertIn("sessions read: 1", out)
        self.assertIn("github-pr 1", out)
        self.assertIn("doc-style 1", out)
        self.assertIn("github-pr: read references/stacks.md 1", out)
        # Real Antigravity subagent (SYSTEM_MESSAGE + PLANNER_RESPONSE, no USER_INPUT) is excluded from inventory.
        inv = self.run_cli()
        self.assertIn("sessions: 1 | shown: 1", inv)

    def test_tools_parses_exit_code_from_content_and_handles_header_only_failure(self) -> None:
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        records = [
            {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": now, "tool_calls": [
                {"name": "run_command", "args": {"CommandLine": "git status"}},
                {"name": "run_command", "args": {"CommandLine": '"source .env && cargo test'}},
            ]},
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "created_at": now,
             "content": "Created At: 2026-12-24\nCompleted At: 2026-12-24\nCommand exited with code 1.\n\nCommand output:\n"},
            {"step_index": 3, "type": "GENERIC", "status": "DONE", "created_at": now,
             "content": "Created At: 2026-12-24\nCommand exited with code 101.\n\nCommand output:\nerror[E0425]"},
        ]
        self.write_transcript("conv-no-exit-field", records)
        out = self.run_cli("--tools")
        self.assertIn("== Antigravity: 2 calls, 2 with an error", out)
        self.assertIn("cargo test", out)
        self.assertNotIn("Created At:", out)

    def test_skills_handles_windows_paths_subagent_across_window_and_relative_show(self) -> None:
        now = datetime.now(timezone.utc)
        now_s = now.isoformat().replace("+00:00", "Z")
        old_s = (now - timedelta(days=30)).isoformat().replace("+00:00", "Z")
        parent_path = self.write_transcript("conv-win", [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": old_s,
             "content": "<USER_REQUEST>launch child</USER_REQUEST>"},
            {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": old_s,
             "tool_calls": [{"name": "invoke_subagent", "args": {}}]},
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "created_at": old_s,
             "content": '{"conversationId": "conv-win-child"}'},
            {"step_index": 3, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": now_s,
             "content": "<USER_REQUEST>follow\u2028up</USER_REQUEST>\n<SKILL>The path to the skill file is:\n  C:\\Users\\My Name\\.gemini\\config\\skills\\doc-style\\SKILL.md\n</SKILL>"},
            {"step_index": 4, "type": "PLANNER_RESPONSE", "created_at": now_s, "content": "done"},
        ])
        self.write_transcript("conv-win-child", [
            {"step_index": 0, "source": "SYSTEM", "type": "SYSTEM_MESSAGE", "created_at": now_s, "content": "sub"},
            {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": now_s, "tool_calls": [
                {"name": "read_file", "args": {"Path": r"C:\Users\My Name\.gemini\config\skills\github-pr\SKILL.md"}},
                {"name": "read_file", "args": {"Path": r"C:\Users\My Name\.gemini\config\skills\github-pr\references\stacks.md"}},
            ]},
            {"step_index": 2, "type": "GENERIC", "status": "DONE", "created_at": now_s, "content": "ok"},
            {"step_index": 3, "type": "GENERIC", "status": "DONE", "created_at": now_s, "content": "ok"},
        ])
        out = self.run_cli("--skills")
        self.assertIn("sessions read: 1", out)
        self.assertIn("doc-style 1", out)
        self.assertIn("github-pr 1", out)
        self.assertIn("github-pr: read references/stacks.md 1", out)

        rel_cwd = parent_path.parent
        orig_cwd = Path.cwd()
        try:
            __import__("os").chdir(rel_cwd)
            shown = self.run_cli("--show", "transcript_full.jsonl")
        finally:
            __import__("os").chdir(orig_cwd)
        self.assertIn("[Antigravity]", shown)
        self.assertIn("you: follow up", shown)

    def test_scandir_ignores_steps_and_scratch_subtrees(self) -> None:
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        self.write_transcript("conv-real", [
            {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "created_at": now,
             "content": "<USER_REQUEST>real prompt</USER_REQUEST>"},
            {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": now,
             "tool_calls": [{"name": "read_file", "args": {"Path": "a"}}]},
            {"step_index": 2, "source": "MODEL", "type": "PLANNER_RESPONSE", "created_at": now, "content": "real reply"},
        ])
        for decoy_rel in ("conv-real/.system_generated/steps/1/transcript_full.jsonl", "conv-real/scratch/transcript_full.jsonl"):
            decoy = self.ag / decoy_rel
            decoy.parent.mkdir(parents=True, exist_ok=True)
            decoy.write_text(json.dumps({
                "step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT",
                "created_at": now, "content": "<USER_REQUEST>decoy prompt</USER_REQUEST>",
            }))
        inv = self.run_cli()
        self.assertIn("sessions: 1 | shown: 1", inv)
        self.assertIn("real prompt", inv)
        self.assertNotIn("decoy prompt", inv)


if __name__ == "__main__":
    unittest.main()
