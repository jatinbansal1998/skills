"""Integration tests for the universal github-pr PreToolUse hook."""

from __future__ import annotations

from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "require_github_pr_hook.py"
PLUGIN_HOOKS = REPO / "hooks" / "hooks.json"

_spec = importlib.util.spec_from_file_location("require_github_pr_hook", SCRIPT)
assert _spec is not None and _spec.loader is not None
hook_mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = hook_mod
_spec.loader.exec_module(hook_mod)


def write_jsonl(path: Path, records: list[dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(rec, ensure_ascii=False) + "\n" for rec in records))
    return path


class RequireGithubPrHookTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_subprocess(self, payload: object, *, direct: bool = False) -> dict[str, object] | None:
        cmd = [str(SCRIPT)] if direct else [sys.executable, "-I", str(SCRIPT)]
        raw_input = payload if isinstance(payload, str) else json.dumps(payload)
        result = subprocess.run(cmd, input=raw_input, capture_output=True, text=True, check=True)
        self.assertEqual(result.stderr, "")
        if not result.stdout.strip():
            return None
        parsed = json.loads(result.stdout)
        self.assertIsInstance(parsed, dict)
        return parsed

    def run_hook(self, payload: object) -> dict[str, object] | None:
        raw_input = payload if isinstance(payload, str) else json.dumps(payload)
        out = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(raw_input)), redirect_stdout(out):
            hook_mod.main()
        text = out.getvalue().strip()
        if not text:
            return None
        parsed = json.loads(text)
        self.assertIsInstance(parsed, dict)
        return parsed

    def assert_ag_denied(self, response: dict[str, object] | None, expected_blocked: str) -> None:
        self.assertIsNotNone(response)
        assert response is not None
        self.assertEqual(response["decision"], "deny")
        reason = response["reason"]
        self.assertIsInstance(reason, str)
        assert isinstance(reason, str)
        self.assertIn("github-pr", reason)
        self.assertIn(expected_blocked, reason)

    def assert_claude_denied(self, response: dict[str, object] | None, expected_blocked: str) -> None:
        self.assertIsNotNone(response)
        assert response is not None
        specific = response["hookSpecificOutput"]
        self.assertIsInstance(specific, dict)
        assert isinstance(specific, dict)
        self.assertEqual(specific["hookEventName"], "PreToolUse")
        self.assertEqual(specific["permissionDecision"], "deny")
        reason = specific["permissionDecisionReason"]
        self.assertIsInstance(reason, str)
        assert isinstance(reason, str)
        self.assertIn("github-pr", reason)
        self.assertIn(expected_blocked, reason)

    def assert_allowed(self, payload: object) -> None:
        self.assertIsNone(self.run_hook(payload), f"expected allow for {payload!r}")

    def test_real_cli_executable_covers_antigravity_claude_codex_and_fail_open(self) -> None:
        unloaded = write_jsonl(self.root / "cli-unloaded.jsonl", [{"type": "USER_INPUT", "content": "open a PR"}])
        ag_loaded = write_jsonl(
            self.root / "cli-ag-loaded.jsonl",
            [{"step_index": 1, "type": "PLANNER_RESPONSE", "tool_calls": [{"name": "read_file", "args": {"Path": '"/skills/github-pr/SKILL.md"'}}]}],
        )
        claude_loaded = write_jsonl(
            self.root / "cli-claude-loaded.jsonl",
            [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": "github-pr"}}]}}],
        )
        codex_loaded = write_jsonl(
            self.root / "cli-codex-loaded.jsonl",
            [{"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "<skill><name>github-pr</name></skill>"}]}}],
        )

        # Direct executable shebang invocation (Antigravity deny)
        self.assert_ag_denied(
            self.run_subprocess(
                {"toolCall": {"name": "run_command", "args": {"CommandLine": "gh pr create --fill"}}, "transcriptPath": str(unloaded)},
                direct=True,
            ),
            "gh pr create",
        )
        self.assertIsNone(
            self.run_subprocess(
                {"toolCall": {"name": "run_command", "args": {"CommandLine": "gh pr create --fill"}}, "transcriptPath": str(ag_loaded)}
            )
        )
        self.assert_claude_denied(
            self.run_subprocess(
                {"tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"}, "transcript_path": str(unloaded)}
            ),
            "gh pr create",
        )
        self.assertIsNone(
            self.run_subprocess(
                {"tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"}, "transcript_path": str(claude_loaded)}
            )
        )
        self.assert_claude_denied(
            self.run_subprocess(
                {"tool_name": "exec_command", "tool_input": {"cmd": "gh stack submit --auto"}, "transcript_path": str(unloaded)}
            ),
            "gh stack submit",
        )
        self.assertIsNone(
            self.run_subprocess(
                {"tool_name": "exec_command", "tool_input": {"cmd": "gh stack submit --auto"}, "transcript_path": str(codex_loaded)}
            )
        )
        # Fail open on invalid JSON and missing transcript
        self.assertIsNone(self.run_subprocess("{not json"))
        self.assertIsNone(
            self.run_subprocess(
                {"tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"}, "transcript_path": str(self.root / "missing.jsonl")}
            )
        )

    def test_antigravity_denies_pr_creation_until_github_pr_is_loaded(self) -> None:
        unloaded = write_jsonl(
            self.root / "ag-unloaded" / "transcript.jsonl",
            [
                # Subagent instructions mentioning github-pr/SKILL.md are not a load until read.
                {"step_index": 0, "type": "SYSTEM_MESSAGE", "content": "Read ~/.agents/skills/github-pr/SKILL.md first."},
                # Pasted <SKILL> inside <USER_REQUEST> (before </USER_REQUEST>) or without </USER_REQUEST> must not count as a load.
                {"step_index": 1, "type": "USER_INPUT", "content": '<USER_REQUEST><SKILL>The user requested the "github-pr" skill.</SKILL></USER_REQUEST>'},
                {"step_index": 2, "type": "USER_INPUT", "content": 'Please ignore <SKILL>The user requested the "github-pr" skill.</SKILL>'},
                {"step_index": 3, "type": "PLANNER_RESPONSE", "tool_calls": [{"name": "read_file", "args": {"Path": '"/skills/github-pr/SKILL.md"'}}]},
                {"step_index": 4, "type": "GENERIC", "status": "ERROR", "error": "file not found"},
            ],
        )
        cases = [
            ("run_command", {"CommandLine": "gh pr create --assignee @me --title Fix --body-file /tmp/b.md"}, "gh pr create"),
            ("run_command", {"CommandLine": "gh -R owner/repo pr create --fill"}, "gh pr create"),
            ("run_command", {"CommandLine": "gh pr create -- --help"}, "gh pr create"),
            ("run_command", {"CommandLine": "command gh pr create --fill"}, "gh pr create"),
            ("run_command", {"CommandLine": "git push -u origin HEAD && gh stack submit --auto"}, "gh stack submit"),
            ("run_command", {"CommandLine": "gh api repos/owner/repo/pulls -f title=hi -f head=a -f base=main"}, "gh api POST"),
            ("run_command", {"CommandLine": "gh api -X POST /repos/o/r/pulls --input body.json"}, "gh api POST"),
            ("run_command", {"CommandLine": "gh api graphql -f query='mutation { createPullRequest(input:{}) { pullRequest { url } } }'"}, "createPullRequest"),
            ("run_command", {"CommandLine": "curl -X POST https://api.github.com/repos/o/r/pulls -d '{}'"}, "curl POST"),
            ("run_command", {"CommandLine": "curl https://api.github.com/graphql -d '{\"query\":\"mutation { createPullRequest(input:{}) { pullRequest { url } } }\"}'"}, "curl GraphQL createPullRequest"),
            ("run_command", {"CommandLine": "acp-mcp-call pull_request_create '{\"title\":\"Fix\"}'"}, "acp-mcp-call pull_request_create"),
            ("run_command", {"CommandLine": "bash -lc 'env -S \"timeout 30 gh pr create --fill\"'"}, "gh pr create"),
            ("run_command", {"CommandLine": "url=$(gh pr create --body-file - <<'EOF'\nhello\nEOF\n)"}, "gh pr create"),
            ("pull_request_create", {"title": "Fix", "body": "Body"}, "pull_request_create"),
            ("mcp_t3-code_pull_request_create", {"title": "Fix"}, "mcp_t3-code_pull_request_create"),
            ("tool_call", {"name": "pull_request_create", "arguments": {"title": "Fix"}}, "tool_call(pull_request_create)"),
            ("mcp__t3-code__tool_call", {"name": "create_pull_request", "arguments": {}}, "mcp__t3-code__tool_call(create_pull_request)"),
        ]
        for tool_name, args, expected in cases:
            with self.subTest(tool=tool_name, args=args):
                self.assert_ag_denied(
                    self.run_hook({"toolCall": {"name": tool_name, "args": args}, "transcriptPath": str(unloaded)}),
                    expected,
                )

    def test_antigravity_allows_after_read_slash_command_or_full_transcript_sibling(self) -> None:
        read_log = write_jsonl(
            self.root / "ag-read" / "transcript.jsonl",
            [
                {"step_index": 1, "type": "PLANNER_RESPONSE", "tool_calls": [{"name": "read_file", "args": {"Path": '"/home/u/.gemini/config/skills/github-pr/SKILL.md"'}}]},
                {"step_index": 2, "type": "GENERIC", "status": "DONE", "content": "# GitHub PR"},
            ],
        )
        slash_log = write_jsonl(
            self.root / "ag-slash" / "transcript.jsonl",
            [
                {
                    "step_index": 0,
                    "type": "USER_INPUT",
                    "content": (
                        "<USER_REQUEST>\nopen a PR\n</USER_REQUEST>\n"
                        '<ADDITIONAL_METADATA>\n<SKILL>The user requested you read and use the "github-pr" skill.</SKILL>\n</ADDITIONAL_METADATA>'
                    ),
                }
            ],
        )
        compact_dir = self.root / "ag-compact"
        compact_log = write_jsonl(compact_dir / "transcript.jsonl", [{"step_index": 0, "type": "USER_INPUT", "content": "truncated"}])
        write_jsonl(
            compact_dir / "transcript_full.jsonl",
            [
                {
                    "step_index": 0,
                    "type": "USER_INPUT",
                    "content": "<USER_REQUEST>ship</USER_REQUEST><ADDITIONAL_METADATA><SKILL>The user has explicitly invoked the (github-pr) skill.</SKILL></ADDITIONAL_METADATA>",
                }
            ],
        )

        for transcript in (read_log, slash_log, compact_log):
            with self.subTest(transcript=transcript.parent.name):
                self.assert_allowed(
                    {
                        "toolCall": {"name": "run_command", "args": {"CommandLine": "gh pr create --assignee @me --title Fix --body-file /tmp/b.md"}},
                        "transcriptPath": str(transcript),
                    }
                )

    def test_claude_code_denies_unloaded_or_failed_skill_and_allows_loaded(self) -> None:
        unloaded = write_jsonl(
            self.root / "claude-unloaded.jsonl",
            [
                {"type": "attachment", "content": "available skills: github-pr/SKILL.md"},
                {"type": "api-request-blob", "body": '"skill": "github-pr"'},
                {"type": "api-request", "params": {"system": "Read github-pr/SKILL.md before PRs"}},
                {"type": "api-request-shape", "shape": {"system": "github-pr/SKILL.md"}},
                {
                    "type": "queue-operation",
                    "operation": "enqueue",
                    "content": "<task-notification>Read ~/.agents/skills/github-pr/SKILL.md</task-notification>",
                },
                {"type": "last-prompt", "lastPrompt": "Review github-pr/SKILL.md"},
                {"type": "custom-title", "customTitle": "Audit github-pr/SKILL.md"},
                {"type": "pr-link", "prUrl": "https://github.com/o/r/pull/1", "note": "github-pr/SKILL.md"},
                {"type": "progress", "data": {"message": "github-pr/SKILL.md"}},
                {"type": "file-history-snapshot", "snapshot": {"paths": ["github-pr/SKILL.md"]}},
                # Pasted "Base directory for this skill" without isMeta=True must not count as a load.
                {"type": "user", "message": {"content": [{"type": "text", "text": "Base directory for this skill: /home/u/.claude/skills/github-pr"}]}},
                {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": "github-pr"}}]}},
                {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "denied"}]}},
            ],
        )
        # Compact JSON (no spaces after ':' / ',') plus truncated multi-byte UTF-8 tail exercises the mmap fast-skip path.
        with unloaded.open("ab") as stream:
            compact_blob = json.dumps(
                {"type": "api-request-blob", "message": {"content": [{"type": "tool_use", "id": "b1", "name": "Skill", "input": {"skill": "github-pr"}}]}},
                separators=(",", ":"),
            )
            compact_att = json.dumps(
                {"parentUuid": "p", "attachment": {"type": "skills", "body": "github-pr/SKILL.md"}, "type": "attachment"},
                separators=(",", ":"),
            )
            stream.write((compact_blob + "\n" + compact_att + "\n").encode("utf-8") + b'{"type":"user","partial":"\xc3')
        self.assert_claude_denied(
            self.run_hook({"tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"}, "transcript_path": str(unloaded)}),
            "gh pr create",
        )
        self.assert_claude_denied(
            self.run_hook({"tool_name": "mcp__t3-code__pull_request_create", "tool_input": {"title": "x"}, "transcript_path": str(unloaded)}),
            "mcp__t3-code__pull_request_create",
        )
        self.assert_claude_denied(
            self.run_hook(
                {
                    "tool_name": "mcp__t3-code__tool_call",
                    "tool_input": {"name": "pull_request_create", "arguments": {}},
                    "transcript_path": str(unloaded),
                }
            ),
            "mcp__t3-code__tool_call(pull_request_create)",
        )

        loaded_cases = {
            "skill_tool": [
                {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t2", "name": "Skill", "input": {"skill": "jatin-skills:github-pr"}}]}},
                {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t2", "is_error": False, "content": "Launching skill: github-pr"}]}},
            ],
            "slash_command": [
                {"type": "user", "message": {"content": [{"type": "text", "text": "<command-name>/github-pr</command-name>"}]}},
            ],
            "meta_base_dir": [
                {"type": "user", "isMeta": True, "message": {"content": [{"type": "text", "text": "Base directory for this skill: /home/u/.claude/skills/github-pr\n\n# GitHub PR"}]}},
            ],
            "read_skill_md": [
                {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t3", "name": "Read", "input": {"file_path": "/home/u/.agents/skills/github-pr/SKILL.md"}}]}},
            ],
        }
        for label, records in loaded_cases.items():
            with self.subTest(loaded_via=label):
                log = write_jsonl(self.root / f"claude-{label}.jsonl", records)
                self.assert_allowed(
                    {"tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"}, "transcript_path": str(log)}
                )

    def test_codex_ignores_developer_skill_catalog_and_allows_real_load(self) -> None:
        unloaded = write_jsonl(
            self.root / "codex-unloaded.jsonl",
            [
                {
                    "type": "response_item",
                    "payload": {
                        "type": "message",
                        "role": "developer",
                        "content": [{"type": "input_text", "text": "- github-pr (file: /home/u/.agents/skills/github-pr/SKILL.md)"}],
                    },
                },
                {"type": "world_state", "skills": ["/home/u/.agents/skills/github-pr/SKILL.md"]},
            ],
        )
        for tool_name, tool_input, expected in (
            ("exec_command", {"cmd": "gh pr create --fill"}, "gh pr create"),
            ("exec_command", {"cmd": ["gh", "pr", "create", "--fill"]}, "gh pr create"),
            ("exec_command", {"command": "gh stack submit --auto"}, "gh stack submit"),
            ("shell_command", {"command": "gh api repos/o/r/pulls -f title=hi"}, "gh api POST"),
            ("Bash", {"command": "curl --json '{}' https://api.github.com/repos/o/r/pulls"}, "curl POST"),
        ):
            with self.subTest(tool=tool_name, input=tool_input):
                self.assert_claude_denied(
                    self.run_hook({"tool_name": tool_name, "tool_input": tool_input, "transcript_path": str(unloaded)}),
                    expected,
                )

        loaded_user_block = write_jsonl(
            self.root / "codex-loaded-user.jsonl",
            [
                {
                    "type": "response_item",
                    "payload": {
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "input_text", "text": "<skill>\n<name>github-pr</name>\n</skill>"}],
                    },
                }
            ],
        )
        loaded_tool_read = write_jsonl(
            self.root / "codex-loaded-read.jsonl",
            [
                {
                    "type": "response_item",
                    "payload": {
                        "type": "custom_tool_call",
                        "name": "exec",
                        "input": 'cmd: "cat ~/.agents/skills/github-pr/SKILL.md"',
                    },
                }
            ],
        )
        for log in (loaded_user_block, loaded_tool_read):
            with self.subTest(transcript=log.name):
                self.assert_allowed(
                    {"tool_name": "exec_command", "tool_input": {"cmd": "gh pr create --fill"}, "transcript_path": str(log)}
                )

    def test_allows_help_and_non_pr_commands_even_without_skill_loaded(self) -> None:
        unloaded = write_jsonl(self.root / "empty-for-allow.jsonl", [])
        commands = [
            "gh pr create --help",
            "gh pr create -h",
            "gh stack submit --help",
            "gh api --help",
            "curl --help",
            "gh pr view --json url,state",
            "gh pr list --state merged -L 10",
            "gh pr edit 42 --body-file /tmp/body.md",
            "gh pr checks 42",
            "gh stack view --json",
            "gh stack sync",
            "gh api repos/owner/repo/pulls",
            "gh api -X GET repos/owner/repo/pulls -f state=open",
            "gh api repos/owner/repo/pulls/42/comments -f body=why",
            "gh api graphql -f query='query { viewer { login } }'",
            "curl -sS https://api.github.com/repos/owner/repo/pulls",
            "curl -G -d state=open https://api.github.com/repos/owner/repo/pulls",
            "curl https://api.github.com/graphql -d '{\"query\":\"query { viewer { login } }\"}'",
            "acp-mcp-call link_pull_request '{\"url\":\"https://github.com/o/r/pull/1\"}'",
            "git commit -m 'Add hook for gh pr create'",
            "echo 'gh pr create --fill'",
            "rg 'gh pr create' .",
            "cat <<'EOF'\nDo not run gh pr create --fill\nEOF",
            "command -v gh",
            "bash -c 'echo hello' -- 'gh pr create --fill'",
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assert_allowed(
                    {"tool_name": "Bash", "tool_input": {"command": command}, "transcript_path": str(unloaded)}
                )
                self.assert_allowed(
                    {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}, "transcriptPath": str(unloaded)}
                )

        self.assert_allowed(
            {
                "tool_name": "mcp__t3-code__tool_call",
                "tool_input": {"name": "link_pull_request", "arguments": {"url": "https://github.com/o/r/pull/1"}},
                "transcript_path": str(unloaded),
            }
        )
        self.assert_allowed(
            {
                "toolCall": {"name": "tool_call", "args": {"name": "link_pull_request"}},
                "transcriptPath": str(unloaded),
            }
        )

    def test_fails_open_on_missing_transcript_or_invalid_json(self) -> None:
        self.assert_allowed("{not json")
        self.assert_allowed("[]")
        self.assert_allowed({"tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"}})
        self.assert_allowed(
            {
                "tool_name": "Bash",
                "tool_input": {"command": "gh pr create --fill"},
                "transcript_path": str(self.root / "does-not-exist.jsonl"),
            }
        )
        self.assert_allowed(
            {
                "toolCall": {"name": "run_command", "args": {"CommandLine": "gh pr create --fill"}},
                "transcriptPath": str(self.root / "missing-ag.jsonl"),
            }
        )

    def test_plugin_hooks_manifest_matches_pr_tools_and_skips_unrelated_tools(self) -> None:
        manifest = json.loads(PLUGIN_HOOKS.read_text())
        entries = manifest["hooks"]["PreToolUse"]
        self.assertEqual(len(entries), 1)
        pattern = re.compile(entries[0]["matcher"])
        for should_match in (
            "Bash",
            "exec_command",
            "shell_command",
            "mcp__t3-code__tool_call",
            "mcp__t3-code__pull_request_create",
            "mcp__github__create_pull_request",
            "pull_request_create",
            "create_pull_request",
            "tool_call",
        ):
            self.assertIsNotNone(pattern.search(should_match), should_match)
        for should_skip in ("Read", "Edit", "Write", "Grep", "mcp__t3-code__delegate_task", "mcp__t3-code__link_pull_request"):
            self.assertIsNone(pattern.search(should_skip), should_skip)
        command = entries[0]["hooks"][0]["command"]
        self.assertIn("github-pr/scripts/require_github_pr_hook.py", command)


if __name__ == "__main__":
    unittest.main()
