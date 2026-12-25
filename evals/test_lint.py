"""Regression checks for Markdown examples in skill references."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import lint


class MarkdownLinksTest(unittest.TestCase):
    def test_example_links_are_not_treated_as_shipped_files(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "example"
            skill.mkdir()
            document = skill / "SKILL.md"
            document.write_text(
                "```markdown\n![Example](./example.png)\n```\n"
                "[Missing reference](./missing.md)\n"
            )
            with patch.object(lint, "REPO", root):
                findings = lint.check_file(skill, document, {"example"})
            self.assertEqual(
                [finding.message for finding in findings],
                ["link to missing file ./missing.md"],
            )


class PluginManifestTest(unittest.TestCase):
    def test_every_skill_folder_is_listed_and_every_entry_exists(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("listed", "unlisted"):
                (root / name).mkdir()
                (root / name / "SKILL.md").write_text("---\nname: x\n---\n")
            (root / ".claude-plugin").mkdir()
            (root / ".claude-plugin" / "plugin.json").write_text(
                '{"name": "x", "skills": ["./listed", "./gone"]}'
            )
            findings = lint.check_plugin_manifest(root)
            self.assertEqual(
                [finding.message for finding in findings],
                [
                    "`unlisted` is not in `skills`: `skills list` shows it under General",
                    "`skills` lists ./gone, which has no SKILL.md",
                ],
            )


class RootDocsDriftTest(unittest.TestCase):
    def test_flags_missing_links_and_repo_relative_paths_in_readme_and_agents(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets").mkdir()
            (root / "assets" / "icon.svg").write_text("<svg/>")
            (root / "evals").mkdir()
            (root / "evals" / "lint.py").write_text("")
            (root / "evals" / "test_lint.py").write_text("")
            (root / ".claude-plugin").mkdir()
            (root / ".claude-plugin" / "plugin.json").write_text("{}")
            (root / "good-skill").mkdir()
            (root / "good-skill" / "SKILL.md").write_text("---\nname: good-skill\n---\n")

            (root / "README.md").write_text(
                '# <img src="assets/icon.svg"><img src="assets/gone.svg">\n'
                "Read `SKILL.md` on skills.sh or `jatinbansal1998/skills` and `github/gh-stack`.\n"
                "[good](good-skill/SKILL.md) [broken](missing-skill/SKILL.md)\n"
                "Check `~/.agents/skills/missing/scripts/x.py` and https://example.com/a/b.py\n"
                "```bash\n"
                "python3 -I evals/lint.py\n"
                "python3 -I evals/gone.py\n"
                "python3 -I -m unittest discover -s evals -p test_lint.py\n"
                "python3 -I -m unittest discover -s evals -p missing_test.py\n"
                "python3 -I -m unittest discover -s old-skill/tests\n"
                "```\n"
            )
            (root / "AGENTS.md").write_text(
                "- Top-level `<name>/SKILL.md` and `./<name>` update `.claude-plugin/plugin.json`.\n"
                "- Broken paths: `.claude-plugin/missing.json`, `./removed-dir`, `good-skill/missing-sub`.\n"
                "- Valid: `evals/lint.py`, `github/*`, `github/gh-pr-artifact`.\n"
            )

            findings = lint.check_root_docs(root)
            self.assertEqual(
                [(finding.where, finding.message) for finding in findings],
                [
                    ("README.md:1", "reference to missing file assets/gone.svg"),
                    ("README.md:3", "link to missing file missing-skill/SKILL.md"),
                    ("README.md:7", "path `evals/gone.py` does not exist in the repo"),
                    ("README.md:9", "path `evals/missing_test.py` does not exist in the repo"),
                    ("README.md:10", "path `old-skill/tests` does not exist in the repo"),
                    ("AGENTS.md:2", "path `.claude-plugin/missing.json` does not exist in the repo"),
                    ("AGENTS.md:2", "path `./removed-dir` does not exist in the repo"),
                    ("AGENTS.md:2", "path `good-skill/missing-sub` does not exist in the repo"),
                ],
            )

    def test_ignores_markdown_links_inside_fenced_code_blocks_and_passes_clean_docs(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evals").mkdir()
            (root / "evals" / "lint.py").write_text("")
            (root / "README.md").write_text(
                "Run `evals/lint.py`.\n"
                "```markdown\n"
                "[Example](./example-only-not-a-real-file)\n"
                "```\n"
            )
            (root / "AGENTS.md").write_text("Only valid `evals/lint.py` and `jatinbansal1998/skills`.\n")

            findings = lint.check_root_docs(root)
            self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
