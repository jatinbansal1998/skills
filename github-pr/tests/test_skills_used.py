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


def loaded(name: str) -> dict:
    return {"type": "user", "isMeta": True, "message": {"role": "user", "content": [
        {"type": "text", "text": f"Base directory for this skill: /home/u/.claude/skills/{name}\n\n# {name}"}]}}


def write_log(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records))


class SkillsUsedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.projects = Path(tempfile.mkdtemp())

    def test_lists_main_and_subagent_loads_once_in_order_without_github_pr(self) -> None:
        log = self.projects / "-repo" / "abc.jsonl"
        pasted = {"type": "user", "message": {"role": "user", "content": "Base directory for this skill: /x/pasted"}}
        write_log(log, [loaded("writing-tests"), pasted, loaded("github-pr"), loaded("writing-tests")])
        write_log(log.with_suffix("") / "subagents" / "agent-1.jsonl", [loaded("doc-style"), loaded("writing-tests")])

        self.assertEqual(skills_used.loaded_skills(log), ["writing-tests", "doc-style"])

    def test_without_session_id_reads_newest_log_for_the_directory(self) -> None:
        cwd = Path("/home/u/.t3/repo")
        older, newer = self.projects / "-home-u--t3-repo" / "old.jsonl", self.projects / "-home-u--t3-repo" / "new.jsonl"
        write_log(older, [])
        write_log(newer, [])
        os.utime(older, (1, 1))

        self.assertEqual(skills_used.session_log(self.projects, None, cwd), newer)


if __name__ == "__main__":
    unittest.main()
