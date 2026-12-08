"""Skills listed in the PR footer come from the session's own logs."""

import importlib.util
import json
import os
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
        write_log(self.log, [*called("loop"), *forked, *failed, pasted, typed("doc-style"), *called("jatin-skills:github-pr")])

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

        self.assertEqual(skills_used.loaded_skills(self.log), ["fleet", "nextdns"])

    def test_without_session_id_reads_newest_log_for_the_directory(self) -> None:
        folder = self.projects / "-home-u--t3-repo"
        older, newer = folder / "old.jsonl", folder / "new.jsonl"
        write_log(older, [])
        write_log(newer, [])
        os.utime(older, (1, 1))

        self.assertEqual(skills_used.session_log(self.projects, None, Path("/home/u/.t3/repo")), newer)


if __name__ == "__main__":
    unittest.main()
