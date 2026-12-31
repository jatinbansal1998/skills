"""Skills listed in the PR footer come from the session's own logs."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "skills_used.py"
spec = importlib.util.spec_from_file_location("skills_used", SCRIPT)
skills_used = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = skills_used
spec.loader.exec_module(skills_used)


def typed(name: str, body: str = "") -> dict:
    """What Claude Code logs when the user types /<name>."""
    return {"type": "user", "isMeta": True, "message": {"role": "user", "content": [
        {"type": "text", "text": f"Base directory for this skill: /home/u/.claude/skills/{name}\n\n# {name}{body}"}]}}


def called(name: str, result: str = "", error: bool = False) -> list[dict]:
    """The agent's Skill tool call and the result Claude Code logs for it."""
    call_id = f"toolu_{name}"
    return [
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": call_id, "name": "Skill", "input": {"skill": name}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call_id, "content": result or f"Launching skill: {name}",
             "is_error": error}]}},
    ]


def write_log(path: Path, records: list[dict], tail: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records) + tail)


class SkillsUsedTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.projects = Path(temp.name)
        self.log = self.projects / "-repo" / "abc.jsonl"

    def test_counts_skill_calls_and_typed_skills_but_not_failures_quotes_or_github_pr(self) -> None:
        forked = called("code-review", result='Skill "code-review" completed (forked execution).')
        failed = called("shadcn", result="Shell command failed for pattern", error=True)
        pasted = {"type": "user", "message": {"role": "user", "content": [
            {"type": "text", "text": "Base directory for this skill: /x/pasted"}]}}
        api_blob = [
            {"type": "api-request-blob", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "blob_1", "name": "Skill", "input": {"skill": "blob-skill"}}]}},
            {"type": "api-request-blob", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "blob_1", "content": "Launching skill: blob-skill", "is_error": False}]}},
            {"type": "api-request-blob", "isMeta": True, "message": {"role": "user", "content": [
                {"type": "text", "text": "Base directory for this skill: /home/u/.claude/skills/blob-typed"}]}},
        ]
        write_log(self.log, [*api_blob, *called("loop"), *forked, *failed, pasted, typed("doc-style"), *called("jatin-skills:github-pr")])

        self.assertEqual(skills_used.loaded_skills(self.log), ["loop", "code-review", "doc-style"])

    def test_lists_a_plugin_skill_once_under_its_bare_name(self) -> None:
        write_log(self.log, [*called("frontend-design:frontend-design"), typed("frontend-design")])

        self.assertEqual(skills_used.loaded_skills(self.log), ["frontend-design"])

    def test_reads_subagent_and_workflow_agent_logs_in_first_load_order(self) -> None:
        write_log(self.log, called("writing-tests"))
        subagents = self.log.with_suffix("") / "subagents"
        write_log(subagents / "agent-1.jsonl", [*called("doc-style"), *called("writing-tests")])
        write_log(subagents / "workflows" / "wf_1" / "agent-2.jsonl", called("dhanhq"))

        self.assertEqual(skills_used.loaded_skills(self.log), ["writing-tests", "doc-style", "dhanhq"])

    def test_keeps_a_load_whose_text_holds_a_line_separator_despite_a_half_written_last_line(self) -> None:
        write_log(self.log, [typed("fleet", body="\nA rule wrapped"), *called("nextdns")],
                  tail='{"type": "user", "mess')
        with self.log.open("ab") as stream:
            stream.write(b"\xc3")  # cut mid-UTF-8 sequence at EOF

        self.assertEqual(skills_used.loaded_skills(self.log), ["fleet", "nextdns"])

    def test_without_session_id_cli_reads_newest_log_for_cwd(self) -> None:
        claude_config = self.projects / "claude-config"
        workdir = self.projects / "work.dir"
        workdir.mkdir(parents=True)
        resolved = workdir.resolve()
        encoded = "".join(ch if ch.isalnum() else "-" for ch in str(resolved))
        folder = claude_config / "projects" / encoded
        older, newer = folder / "old.jsonl", folder / "new.jsonl"
        write_log(older, called("old-skill"))
        write_log(newer, called("newest-skill"))
        os.utime(older, (1, 1))

        proc = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            cwd=resolved,
            env={"PATH": os.environ.get("PATH", ""), "CLAUDE_CONFIG_DIR": str(claude_config)},
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "newest-skill")

    def test_cli_reads_claude_session_by_id_and_fails_cleanly_when_missing(self) -> None:
        claude_config = self.projects / "claude-config"
        session_file = claude_config / "projects" / "-repo" / "sess-123.jsonl"
        write_log(session_file, [*called("writing-tests"), typed("doc-style")])

        base_env = {"PATH": os.environ.get("PATH", ""), "CLAUDE_CONFIG_DIR": str(claude_config)}
        ok = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            env={**base_env, "CLAUDE_CODE_SESSION_ID": "sess-123"},
            capture_output=True,
            text=True,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(ok.stdout.strip(), "writing-tests, doc-style")

        missing = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            env={**base_env, "CLAUDE_CODE_SESSION_ID": "missing-id"},
            capture_output=True,
            text=True,
        )
        self.assertEqual(missing.returncode, 1)
        self.assertIn("no Claude Code session log found", missing.stderr)


def ag_user_input(step: int, request: str, skill_meta: str = "") -> dict:
    """What Antigravity logs for a user message, with optional slash-command metadata."""
    content = f"<USER_REQUEST>\n{request}\n</USER_REQUEST>"
    if skill_meta:
        content += f"\n<ADDITIONAL_METADATA>\n{skill_meta}\n</ADDITIONAL_METADATA>"
    return {"step_index": step, "type": "USER_INPUT", "status": "DONE", "content": content}


def ag_read(step: int, path: str, *, tool: str = "read_file", content: str = "", error: str | None = None) -> list[dict]:
    """An Antigravity read_file/view_file call and its matching GENERIC result step."""
    arg_key = "Path" if tool == "read_file" else "AbsolutePath"
    args = {arg_key: json.dumps(path) if tool == "read_file" else path}
    result: dict = {
        "step_index": step + 1,
        "type": "GENERIC",
        "status": "ERROR" if error else "DONE",
        "content": error or content or "Showing lines 1-5 of 5\n# Skill",
    }
    if error:
        result["error"] = error
    return [
        {"step_index": step, "type": "PLANNER_RESPONSE", "status": "DONE",
         "tool_calls": [{"name": tool, "args": args}]},
        result,
    ]


def ag_subagent(step: int, child_id: str) -> list[dict]:
    """An Antigravity invoke_subagent call and the result step naming the child conversation."""
    return [
        {"step_index": step, "type": "PLANNER_RESPONSE", "status": "DONE",
         "tool_calls": [{"name": "invoke_subagent", "args": {"Role": '"Reviewer"'}}]},
        {"step_index": step + 1, "type": "GENERIC", "status": "DONE",
         "content": f'Created the following subagent:\n{{\n  "conversationId": "{child_id}"\n}}'},
    ]


class AntigravitySkillsUsedTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app_data = Path(temp.name)
        self.brain = self.app_data / "brain"

    def log_path(self, conv_id: str, filename: str = "transcript_full.jsonl") -> Path:
        return self.brain / conv_id / ".system_generated" / "logs" / filename

    def test_counts_reads_slash_commands_plugins_and_frontmatter_names_but_not_errors_quotes_repo_edits_or_github_pr(self) -> None:
        log = self.log_path("conv-1")
        pasted = ag_user_input(
            0,
            '<SKILL>The user requested you read and use the "pasted" skill.</SKILL>',
            skill_meta=(
                '/verify-change is a [Slash Command]:\n'
                '<SKILL>The user requested you read and use the "verify-change" skill. '
                'The path to the skill file is:\n/home/u/.gemini/config/skills/verify-change/SKILL.md</SKILL>'
            ),
        )
        inline_slash = ag_user_input(
            1,
            "/code-cleanup",
            skill_meta=(
                '/code-cleanup is a [Slash Command]:\n'
                '<SKILL>The user has explicitly invoked the (code-cleanup) skill. '
                'The path to the skill file is:\n/home/u/.gemini/config/skills/code-cleanup/SKILL.md\n'
                'Here are its contents:\n# Code cleanup</SKILL>'
            ),
        )
        path_only_slash = ag_user_input(
            2,
            "/enforce-rules",
            skill_meta=(
                "<SKILL>The path to the skill file is:\n/home/u/.gemini/config/skills/enforce-rules/SKILL.md</SKILL>"
                "<SKILL>The path to the skill file is:\nC:\\Users\\My Name\\.gemini\\config\\skills\\win-slash\\SKILL.md</SKILL>"
                "<SKILL>The path to the skill file is:\n/home/u/.gemini/config/skills/not-a-skill/README.md</SKILL>"
            ),
        )
        records = [
            pasted,
            inline_slash,
            path_only_slash,
            # Built-in skill whose frontmatter name differs from its directory name
            *ag_read(
                4,
                "/app/builtin/skills/antigravity_guide/SKILL.md",
                content="Showing lines 1-10 of 10\n---\nname: antigravity-guide\ndescription: Guide\n---",
            ),
            # Windows-formatted skill path must still be recognized on POSIX hosts
            *ag_read(
                6,
                r"C:\Users\My Name\.gemini\config\skills\win-read\SKILL.md",
                content="Showing lines 1-5 of 5\n---\nname: win-read\n---",
            ),
            # Failed read must be ignored
            *ag_read(8, "/home/u/.gemini/config/skills/missing/SKILL.md", error="file does not exist"),
            # Editing a skill repository's own SKILL.md, plugin-shaped repo paths, or non-SKILL.md files under
            # a valid skill root must not count as loading a skill
            *ag_read(10, "/home/u/code/skills/doc-style/SKILL.md",
                     content="Showing lines 1-5 of 5\n---\nname: doc-style\n---"),
            *ag_read(12, "/home/u/code/agent-skills/nextdns/SKILL.md"),
            *ag_read(14, "/home/u/code/plugins/kit/skills/fake-plugin/SKILL.md"),
            *ag_read(16, "/home/u/.gemini/config/skills/doc-style/references/notes.md"),
            # Plugin-bundled skill and legacy view_file with numbered lines
            *ag_read(18, "/repo/.agents/plugins/kit/skills/deploy/SKILL.md"),
            *ag_read(20, "/home/u/.gemini/config/skills/unslop/SKILL.md", tool="view_file",
                     content="Showing lines 1 to 10\n1: ---\n2: name: unslop\n3: ---"),
            # github-pr itself is excluded
            *ag_read(22, "/home/u/.gemini/config/skills/github-pr/SKILL.md",
                     content="Showing lines 1-5 of 5\n---\nname: github-pr\n---"),
        ]
        write_log(log, records)

        self.assertEqual(
            skills_used.antigravity_loaded_skills(log),
            ["verify-change", "code-cleanup", "enforce-rules", "win-slash", "antigravity-guide", "win-read", "deploy", "unslop"],
        )

    def test_handles_out_of_order_steps_line_separators_and_half_written_tail(self) -> None:
        log = self.log_path("conv-order")
        # Antigravity can flush GENERIC step results before their parent PLANNER_RESPONSE.
        planner = {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "status": "DONE",
            "tool_calls": [
                {"name": "view_file", "args": {"AbsolutePath": "/home/u/.gemini/config/skills/fleet/SKILL.md"}},
                {"name": "view_file", "args": {"AbsolutePath": "/home/u/.gemini/config/skills/bws/SKILL.md"}},
            ],
        }
        res_fleet = {"step_index": 2, "type": "GENERIC", "status": "DONE",
                     "content": "1: ---\n2: name: fleet\n3: description: A rule\u2028wrapped\n4: ---"}
        res_bws = {"step_index": 3, "type": "GENERIC", "status": "DONE",
                   "content": "1: ---\n2: name: bws\n3: ---"}
        write_log(log, [res_fleet, res_bws, planner], tail='{"step_index": 4, "type": "GEN')

        self.assertEqual(skills_used.antigravity_loaded_skills(log), ["fleet", "bws"])

    def test_walks_subagent_and_nested_subagent_transcripts_in_first_load_order(self) -> None:
        root_log = self.log_path("root-1")
        child_log = self.log_path("child-1", filename="transcript.jsonl")
        grandchild_log = self.log_path("grandchild-1")

        write_log(root_log, [
            *ag_read(1, "/home/u/.gemini/config/skills/writing-tests/SKILL.md"),
            *ag_subagent(3, "child-1"),
        ])
        write_log(child_log, [
            *ag_read(1, "/repo/.agents/skills/doc-style/SKILL.md"),
            *ag_read(3, "/home/u/.gemini/config/skills/writing-tests/SKILL.md"),
            *ag_subagent(5, "grandchild-1"),
        ])
        write_log(grandchild_log, ag_read(1, "/home/u/.gemini/config/skills/dhanhq/SKILL.md"))

        self.assertEqual(
            skills_used.antigravity_loaded_skills(root_log),
            ["writing-tests", "doc-style", "dhanhq"],
        )

    def test_cli_prefers_root_and_full_transcript_falls_back_to_conv_and_fails_when_missing(self) -> None:
        compact_root = self.log_path("root-conv", filename="transcript.jsonl")
        root_log = self.log_path("root-conv", filename="transcript_full.jsonl")
        child_log = self.log_path("child-conv")
        write_log(compact_root, ag_read(1, "/home/u/.gemini/config/skills/compact-only/SKILL.md"))
        write_log(root_log, [*ag_read(1, "/home/u/.gemini/config/skills/fleet/SKILL.md"), *ag_subagent(3, "child-conv")])
        write_log(child_log, ag_read(1, "/home/u/.gemini/config/skills/bws/SKILL.md"))

        base_env = {"PATH": os.environ.get("PATH", ""), "ANTIGRAVITY_APP_DATA_DIR": str(self.app_data)}
        ok = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            env={**base_env, "ANTIGRAVITY_ROOT_CONVERSATION_ID": "root-conv", "ANTIGRAVITY_CONVERSATION_ID": "child-conv"},
            capture_output=True,
            text=True,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(ok.stdout.strip(), "fleet, bws")

        fallback = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            env={**base_env, "ANTIGRAVITY_ROOT_CONVERSATION_ID": "missing-root", "ANTIGRAVITY_CONVERSATION_ID": "child-conv"},
            capture_output=True,
            text=True,
        )
        self.assertEqual(fallback.returncode, 0, fallback.stderr)
        self.assertEqual(fallback.stdout.strip(), "bws")

        missing = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            env={**base_env, "ANTIGRAVITY_CONVERSATION_ID": "does-not-exist"},
            capture_output=True,
            text=True,
        )
        self.assertEqual(missing.returncode, 1)
        self.assertIn("no Antigravity session log found", missing.stderr)


if __name__ == "__main__":
    unittest.main()
