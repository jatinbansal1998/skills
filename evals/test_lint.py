"""CLI integration tests for evals/lint.py."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

LINT_SCRIPT = Path(__file__).resolve().parent / "lint.py"


def run_lint(root: Path) -> subprocess.CompletedProcess[str]:
    target = root / "evals" / "lint.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(LINT_SCRIPT, target)
    return subprocess.run(
        [sys.executable, "-I", str(target)],
        capture_output=True,
        text=True,
    )


def parse_findings(stdout: str) -> list[tuple[str, str, str]]:
    findings: list[tuple[str, str, str]] = []
    for line in stdout.splitlines():
        if line.startswith(("ERROR ", "WARN  ")):
            level = line[:5].strip()
            where, message = line[6:].split("  ", 1)
            findings.append((level, where, message))
    return findings


def make_clean_repo(root: Path, skills: tuple[str, ...] = ("demo",)) -> None:
    (root / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (root / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "x", "skills": [f"./{name}" for name in skills]})
    )
    rows = "\n".join(f"| [`{name}`]({name}/SKILL.md) | {name} skill |" for name in skills)
    (root / "README.md").write_text(f"| Skill | What it does |\n|---|---|\n{rows}\n")
    for name in skills:
        skill = root / name
        skill.mkdir(parents=True, exist_ok=True)
        (skill / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: >-\n  {name} skill. Use when testing.\n---\n"
        )


class MarkdownLinksAndReferencesTest(unittest.TestCase):
    def test_example_links_references_own_paths_and_last_verified_window(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            make_clean_repo(root, ("example",))
            skill = root / "example"
            (skill / "references").mkdir()
            (skill / "SKILL.md").write_text(
                "---\nname: example\ndescription: >-\n  Example skill. Use when testing.\n---\n"
                "```markdown\n![Example](./example.png)\n```\n"
                "[Missing reference](./missing.md)\n"
                "Placeholder `scripts/<name>.py` is allowed.\n"
            )
            # In references/*.md, bare scripts/ paths may belong to another repo, so only SKILL.md checks OWN_PATH;
            # broken local links and Last verified past line 5 must still fail.
            (skill / "references" / "notes.md").write_text(
                "Last verified: 2026-12-01\n\n"
                "Another repo's `scripts/other-repo.py` is fine here.\n"
                "[Broken link](./gone.md)\n"
            )
            (skill / "references" / "late.md").write_text(
                "line 1\nline 2\nline 3\nline 4\nline 5\nLast verified: 2026-12-01\n"
            )

            proc = run_lint(root)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual(
                parse_findings(proc.stdout),
                [
                    ("ERROR", "example/SKILL.md:9", "link to missing file ./missing.md"),
                    ("ERROR", "example/references/notes.md:4", "link to missing file ./gone.md"),
                    ("ERROR", "example/references/late.md", "no `Last verified: YYYY-MM-DD` in the first 5 lines"),
                ],
            )


class PluginManifestTest(unittest.TestCase):
    def test_flags_missing_manifest_unlisted_skill_and_stale_entry(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            make_clean_repo(root, ("listed", "unlisted"))
            manifest = root / ".claude-plugin" / "plugin.json"
            manifest.unlink()

            missing = run_lint(root)
            self.assertEqual(missing.returncode, 1, missing.stdout + missing.stderr)
            self.assertEqual(
                parse_findings(missing.stdout),
                [("ERROR", ".claude-plugin/plugin.json", "missing: `skills list` shows these skills under General")],
            )

            manifest.write_text('{"name": "x", "skills": ["./listed", "./gone"]}')
            drift = run_lint(root)
            self.assertEqual(drift.returncode, 1, drift.stdout + drift.stderr)
            self.assertEqual(
                parse_findings(drift.stdout),
                [
                    ("ERROR", ".claude-plugin/plugin.json", "`unlisted` is not in `skills`: `skills list` shows it under General"),
                    ("ERROR", ".claude-plugin/plugin.json", "`skills` lists ./gone, which has no SKILL.md"),
                ],
            )


class RootDocsDriftTest(unittest.TestCase):
    def test_flags_missing_links_and_repo_relative_paths_in_readme_and_agents(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            make_clean_repo(root, ("good-skill",))
            (root / "assets").mkdir()
            (root / "assets" / "icon.svg").write_text("<svg/>")
            (root / "evals").mkdir(exist_ok=True)
            (root / "evals" / "test_lint.py").write_text("")

            (root / "README.md").write_text(
                '# <img src="assets/icon.svg"><img src="assets/gone.svg">\n'
                "| [`good-skill`](good-skill/SKILL.md) | Good |\n"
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

            proc = run_lint(root)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual(
                parse_findings(proc.stdout),
                [
                    ("ERROR", "README.md:1", "reference to missing file assets/gone.svg"),
                    ("ERROR", "README.md:4", "link to missing file missing-skill/SKILL.md"),
                    ("ERROR", "README.md:8", "path `evals/gone.py` does not exist in the repo"),
                    ("ERROR", "README.md:10", "path `evals/missing_test.py` does not exist in the repo"),
                    ("ERROR", "README.md:11", "path `old-skill/tests` does not exist in the repo"),
                    ("ERROR", "AGENTS.md:2", "path `.claude-plugin/missing.json` does not exist in the repo"),
                    ("ERROR", "AGENTS.md:2", "path `./removed-dir` does not exist in the repo"),
                    ("ERROR", "AGENTS.md:2", "path `good-skill/missing-sub` does not exist in the repo"),
                ],
            )

    def test_ignores_markdown_links_inside_fenced_code_blocks_and_passes_clean_docs(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            make_clean_repo(root, ("demo",))
            (root / "README.md").write_text(
                "| [`demo`](demo/SKILL.md) | Demo |\n"
                "Run `evals/lint.py`.\n"
                "```markdown\n"
                "[Example](./example-only-not-a-real-file)\n"
                "```\n"
            )
            (root / "AGENTS.md").write_text("Only valid `evals/lint.py` and `jatinbansal1998/skills`.\n")

            proc = run_lint(root)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(parse_findings(proc.stdout), [])


class EnforceRulesLintTests(unittest.TestCase):
    def test_flags_skill_missing_or_mismatched_label_in_readme_table(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            make_clean_repo(root, ("listed", "missing-from-table", "mismatched-label"))
            (root / "README.md").write_text(
                "| Skill | What it does |\n|---|---|\n"
                "| [`listed`](listed/SKILL.md) | Listed |\n"
                "| [`wrong-name`](mismatched-label/SKILL.md) | Label disagrees with folder |\n"
            )
            proc = run_lint(root)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual(
                parse_findings(proc.stdout),
                [
                    ("ERROR", "README.md", "`mismatched-label` is missing from README.md's skill table"),
                    ("ERROR", "README.md", "`missing-from-table` is missing from README.md's skill table"),
                ],
            )

    def test_flags_skill_test_directory_missing_from_ci_or_readme_independently(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            make_clean_repo(root, ("alpha", "ci-only", "readme-only"))
            (root / "alpha" / "tests").mkdir(parents=True)
            (root / "alpha" / "tests" / "test_alpha.py").write_text("")
            (root / "ci-only" / "tests").mkdir(parents=True)
            (root / "ci-only" / "tests" / "test_ci.py").write_text("")
            (root / "readme-only" / "tests").mkdir(parents=True)
            (root / "readme-only" / "tests" / "test_readme.py").write_text("")
            (root / "stale" / "tests" / "__pycache__").mkdir(parents=True)
            (root / ".github" / "workflows").mkdir(parents=True)
            (root / ".github" / "workflows" / "skills-lint.yml").write_text(
                "run: python3 -I -m unittest discover -s alpha/tests -v\n"
                "run: python3 -I -m unittest discover -s ci-only/tests -v\n"
            )
            (root / "README.md").write_text(
                "| [`alpha`](alpha/SKILL.md) | A |\n"
                "| [`ci-only`](ci-only/SKILL.md) | C |\n"
                "| [`readme-only`](readme-only/SKILL.md) | R |\n"
                "```bash\n"
                "python3 -I -m unittest discover -s alpha/tests\n"
                "python3 -I -m unittest discover -s readme-only/tests\n"
                "```\n"
            )
            proc = run_lint(root)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual(
                parse_findings(proc.stdout),
                [
                    ("ERROR", ".github/workflows/skills-lint.yml", "test directory `readme-only/tests` is not run in .github/workflows/skills-lint.yml"),
                    ("ERROR", "README.md", "test directory `ci-only/tests` is not run in README.md"),
                ],
            )

    def test_flags_unguarded_non_official_skill_install_and_allows_guarded_or_official(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            make_clean_repo(root, ("demo", "doc-style"))
            (root / "demo" / "SKILL.md").write_text(
                "---\nname: demo\ndescription: >-\n  Demo skill. Use when testing.\n---\n"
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
            proc = run_lint(root)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual(
                parse_findings(proc.stdout),
                [(
                    "ERROR",
                    "demo/SKILL.md:6",
                    "non-official skill install (jatinbansal1998/skills) must tell the agent to ask, never install it itself",
                )],
            )


class FrontmatterAndFileRulesTest(unittest.TestCase):
    def test_frontmatter_rules_flag_invalid_missing_overlong_and_manual_only_gaps(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            skills = ("no-front", "bad-yaml", "empty-front", "scalar-front", "no-desc", "bad-fields", "bad-openai", "valid-manual")
            make_clean_repo(root, skills)

            (root / "no-front" / "SKILL.md").write_text("# no frontmatter\n")
            (root / "bad-yaml" / "SKILL.md").write_text("---\nname: [broken\n---\n")
            (root / "empty-front" / "SKILL.md").write_text("---\n\n---\n")
            (root / "scalar-front" / "SKILL.md").write_text("---\njust-a-string\n---\n")
            (root / "no-desc" / "SKILL.md").write_text("---\nname: no-desc\n---\n")

            overlong = "a" * 305
            (root / "bad-fields" / "SKILL.md").write_text(
                "---\n"
                "name: wrong\n"
                f'description: "{overlong} Not for other (ghost-skill)."\n'
                "when_to_use: always\n"
                "disable-model-invocation: true\n"
                "---\n"
            )

            # agents/openai.yaml exists (passes existence clause) but omits allow_implicit_invocation: false.
            (root / "bad-openai" / "agents").mkdir()
            (root / "bad-openai" / "agents" / "openai.yaml").write_text("allow_implicit_invocation: true\n")
            (root / "bad-openai" / "SKILL.md").write_text(
                "---\nname: bad-openai\ndescription: >-\n  Manual skill.\ndisable-model-invocation: true\n---\n"
            )

            # Valid manual-only skill needs no `Use when` trigger clause.
            (root / "valid-manual" / "agents").mkdir()
            (root / "valid-manual" / "agents" / "openai.yaml").write_text("allow_implicit_invocation: false\n")
            (root / "valid-manual" / "SKILL.md").write_text(
                "---\nname: valid-manual\ndescription: >-\n  Manual skill.\ndisable-model-invocation: true\n---\n"
            )

            proc = run_lint(root)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            findings = parse_findings(proc.stdout)

            self.assertIn(("ERROR", "no-front/SKILL.md", "no YAML frontmatter"), findings)
            self.assertTrue(
                any(lvl == "ERROR" and where == "bad-yaml/SKILL.md" and "not valid YAML" in msg for lvl, where, msg in findings),
                findings,
            )
            self.assertIn(("ERROR", "empty-front/SKILL.md", "frontmatter must be a YAML mapping"), findings)
            self.assertIn(("ERROR", "scalar-front/SKILL.md", "frontmatter must be a YAML mapping"), findings)
            self.assertIn(("ERROR", "no-desc/SKILL.md", "no description"), findings)
            self.assertIn(("WARN", "no-desc/SKILL.md", "description is not a `>-` folded block"), findings)
            self.assertIn(("WARN", "no-desc/SKILL.md", "description has no `Use when` trigger clause"), findings)
            for expected_level, expected_sub in (
                ("ERROR", "differs from folder"),
                ("ERROR", "max 300"),
                ("WARN", "folded block"),
                ("ERROR", "when_to_use"),
                ("ERROR", "unknown skill (ghost-skill)"),
                ("ERROR", "agents/openai.yaml"),
            ):
                with self.subTest(expected=expected_sub):
                    self.assertTrue(
                        any(lvl == expected_level and where == "bad-fields/SKILL.md" and expected_sub in msg
                            for lvl, where, msg in findings),
                        findings,
                    )
            self.assertIn(
                ("ERROR", "bad-openai/SKILL.md", "manual-only skill lacks agents/openai.yaml with allow_implicit_invocation: false"),
                findings,
            )
            self.assertFalse(any(where.startswith("valid-manual/") for _, where, _ in findings), findings)

    def test_warnings_only_exits_zero_and_file_traps_report_exact_levels(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            make_clean_repo(root, ("demo",))
            big_padding = "x" * 10_050
            (root / "demo" / "SKILL.md").write_text(
                "---\nname: demo\ndescription: >-\n  Demo skill without trigger.\n---\n"
                "See `scripts/other.py` and /home/dell/foo.\n"
                "| cmd | `rg a\\|b` |\n"
                f"{big_padding}\n"
            )

            warn_proc = run_lint(root)
            self.assertEqual(warn_proc.returncode, 0, warn_proc.stdout + warn_proc.stderr)
            self.assertIn("0 errors, 5 warnings", warn_proc.stdout)
            warn_findings = parse_findings(warn_proc.stdout)
            for expected_sub in (
                "no `Use when` trigger clause",
                "`scripts/other.py` does not exist",
                "/home/dell/ breaks",
                "command with \\| in a table cell",
                "budget 10000",
            ):
                with self.subTest(warn=expected_sub):
                    self.assertTrue(
                        any(lvl == "WARN" and expected_sub in msg for lvl, _, msg in warn_findings),
                        warn_findings,
                    )

            (root / "demo" / "SKILL.md").write_text(
                "---\nname: demo\ndescription: >-\n  Demo skill. Use when testing.\n---\n"
                "See `~/.agents/skills/demo/scripts/missing.py` and `references/nope.md`.\n"
                "Also uses `nonexistent` skill at /path/to/demo.\n"
                "Trap $SKILL_DIR and pgrep foo\\|bar and find -L . -printf %l.\n"
                "```bash\n"
                "python script.py\n"
                "python3 scripts/local.py\n"
                "```\n"
            )
            err_proc = run_lint(root)
            self.assertEqual(err_proc.returncode, 1, err_proc.stdout + err_proc.stderr)
            err_findings = parse_findings(err_proc.stdout)
            for expected_sub in (
                "~/.agents/skills/demo/scripts/missing.py does not exist",
                "`references/nope.md` does not exist",
                "names unknown skill `nonexistent`",
                "placeholder path",
                "$SKILL_DIR is set by nothing",
                "pgrep uses extended regex",
                "find follows the link",
                "use python3",
                "relative script path fails",
            ):
                with self.subTest(error=expected_sub):
                    self.assertTrue(
                        any(lvl == "ERROR" and expected_sub in msg for lvl, _, msg in err_findings),
                        err_findings,
                    )

    def test_real_cli_passes_on_repository(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", str(LINT_SCRIPT)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("0 errors, 0 warnings", proc.stdout)


if __name__ == "__main__":
    unittest.main()
