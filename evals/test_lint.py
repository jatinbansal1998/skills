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


if __name__ == "__main__":
    unittest.main()
