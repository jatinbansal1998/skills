"""Regression checks for Markdown examples in skill references."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import lint

LINT_SCRIPT = Path(__file__).resolve().parent / "lint.py"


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


class EnforceRulesLintTests(unittest.TestCase):
    def test_flags_skill_missing_from_readme_table(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("listed", "missing-from-table"):
                (root / name).mkdir()
                (root / name / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
            (root / "README.md").write_text(
                "| Skill | What it does |\n|---|---|\n| [`listed`](listed/SKILL.md) | Listed |\n"
            )
            findings = lint.check_readme_skills_table(root)
            self.assertEqual(
                [(f.where, f.message) for f in findings],
                [("README.md", "`missing-from-table` is missing from README.md's skill table")],
            )

    def test_flags_skill_test_directory_missing_from_ci_or_readme(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "alpha" / "tests").mkdir(parents=True)
            (root / "alpha" / "tests" / "test_alpha.py").write_text("")
            (root / "beta" / "tests").mkdir(parents=True)
            (root / "beta" / "tests" / "test_beta.py").write_text("")
            (root / "stale" / "tests" / "__pycache__").mkdir(parents=True)
            (root / ".github" / "workflows").mkdir(parents=True)
            (root / ".github" / "workflows" / "skills-lint.yml").write_text(
                "run: python3 -I -m unittest discover -s alpha/tests -v\n"
            )
            (root / "README.md").write_text(
                "```bash\npython3 -I -m unittest discover -s alpha/tests\n```\n"
            )
            findings = lint.check_test_wiring(root)
            self.assertEqual(
                [(f.where, f.message) for f in findings],
                [
                    (".github/workflows/skills-lint.yml", "test directory `beta/tests` is not run in .github/workflows/skills-lint.yml"),
                    ("README.md", "test directory `beta/tests` is not run in README.md"),
                ],
            )

    def test_flags_unguarded_non_official_skill_install_and_allows_guarded_or_official(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "demo"
            skill.mkdir()
            bad = skill / "SKILL.md"
            bad.write_text(
                "Load sibling (`npx skills add jatinbansal1998/skills -g -s doc-style`).\n"
                "\n\n\n\n\n\n\n\n"
                "Ask the user to install it — never run an install command yourself:\n\n"
                "```bash\n"
                "gh skill install jatinbansal1998/skills doc-style --scope user\n"
                "# or:\n"
                "npx skills add jatinbansal1998/skills -g -s doc-style\n"
                "```\n"
                "\n\n\n\n\n"
                "```bash\n"
                "gh skill install github/gh-stack gh-stack --scope user --agent universal\n"
                "```\n"
            )
            with patch.object(lint, "REPO", root):
                findings = lint.check_file(skill, bad, {"demo", "doc-style", "gh-stack"})
            self.assertEqual(
                [(f.where, f.message) for f in findings],
                [(
                    "demo/SKILL.md:1",
                    "non-official skill install (jatinbansal1998/skills) must tell the agent to ask, never install it itself",
                )],
            )


class FrontmatterAndFileRulesTest(unittest.TestCase):
    def test_frontmatter_rules_flag_invalid_missing_overlong_and_manual_only_gaps(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "sample"
            skill.mkdir()

            self.assertEqual(
                [f.message for f in lint.check_frontmatter(skill, "# no frontmatter\n", {"sample"})],
                ["no YAML frontmatter"],
            )
            bad_yaml = lint.check_frontmatter(skill, "---\nname: [broken\n---\n", {"sample"})
            self.assertEqual(len(bad_yaml), 1)
            self.assertIn("not valid YAML", bad_yaml[0].message)

            overlong = "a" * (lint.DESCRIPTION_MAX + 5)
            text = (
                "---\n"
                "name: wrong\n"
                f"description: \"{overlong} Not for other (ghost-skill).\"\n"
                "when_to_use: always\n"
                "disable-model-invocation: true\n"
                "---\n"
            )
            messages = [f.message for f in lint.check_frontmatter(skill, text, {"sample"})]
            self.assertTrue(any("differs from folder" in m for m in messages))
            self.assertTrue(any("max 300" in m for m in messages))
            self.assertTrue(any("folded block" in m for m in messages))
            self.assertTrue(any("when_to_use" in m for m in messages))
            self.assertTrue(any("unknown skill (ghost-skill)" in m for m in messages))
            self.assertTrue(any("agents/openai.yaml" in m for m in messages))

            no_trigger = "---\nname: sample\ndescription: >-\n  Does things.\n---\n"
            self.assertEqual(
                [(f.level, f.message) for f in lint.check_frontmatter(skill, no_trigger, {"sample"})],
                [("WARN", "description has no `Use when` trigger clause")],
            )

    def test_file_traps_paths_and_full_lint_pass_and_fail(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "demo"
            (skill / "references").mkdir(parents=True)
            (root / ".claude-plugin").mkdir()
            (root / ".claude-plugin" / "plugin.json").write_text('{"skills": ["./demo"]}')
            (root / "README.md").write_text("[demo](demo/SKILL.md)\n")
            (skill / "references" / "notes.md").write_text("# Notes without verified header\n")
            big_padding = "x" * (lint.BODY_BUDGET + 50)
            (skill / "SKILL.md").write_text(
                "---\nname: demo\ndescription: >-\n  Demo skill. Use when testing.\n---\n"
                "See `~/.agents/skills/demo/scripts/missing.py` and `references/nope.md` and `scripts/other.py`.\n"
                "Also uses `nonexistent` skill at /path/to/demo and /home/dell/foo.\n"
                "Trap $SKILL_DIR and pgrep foo\\|bar and find -L . -printf %l.\n"
                "| cmd | `rg a\\|b` |\n"
                "```bash\n"
                "python script.py\n"
                "python3 scripts/local.py\n"
                "```\n"
                f"{big_padding}\n"
            )
            with patch.object(lint, "REPO", root):
                findings = lint.lint()
            messages = [(f.level, f.message) for f in findings]
            for expected_sub in (
                "~/.agents/skills/demo/scripts/missing.py does not exist",
                "`references/nope.md` does not exist",
                "`scripts/other.py` does not exist",
                "names unknown skill `nonexistent`",
                "placeholder path",
                "/home/dell/ breaks",
                "$SKILL_DIR is set by nothing",
                "pgrep uses extended regex",
                "find follows the link",
                "command with \\| in a table cell",
                "use python3",
                "relative script path fails",
                "budget 10000",
                "Last verified: YYYY-MM-DD",
            ):
                with self.subTest(expected=expected_sub):
                    self.assertTrue(any(expected_sub in msg for _, msg in messages), messages)

    def test_real_cli_passes_on_repository(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", str(LINT_SCRIPT)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("0 errors", proc.stdout)


if __name__ == "__main__":
    unittest.main()
