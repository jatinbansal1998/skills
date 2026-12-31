"""Real-git integration tests for pr-review-guide/scripts/triage.py."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "triage.py"


def run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def commit_all(repo: Path, message: str) -> str:
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", message)
    return run_git(repo, "rev-parse", "HEAD")


def write_file(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


class TriageIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        run_git(self.repo, "init", "-b", "main")
        run_git(self.repo, "config", "user.name", "Test User")
        run_git(self.repo, "config", "user.email", "test@example.com")

    def run_triage(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
        )

    def parse_rows(self, stdout: str) -> dict[str, tuple[str, str, str, str, str]]:
        rows: dict[str, tuple[str, str, str, str, str]] = {}
        for line in stdout.splitlines():
            if not line.startswith("| ") or line.startswith("| kind |") or line.startswith("| ---"):
                continue
            cols = [part.strip() for part in line.strip("|").split("|")]
            kind, status, file_col, added, removed, moved = cols
            rows[file_col.strip("`")] = (kind, status, added, removed, moved)
        return rows

    def test_rejects_wrong_argument_count_and_handles_empty_diff(self) -> None:
        proc = self.run_triage("HEAD")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("usage: triage.py <merge-base> <pr-head>", proc.stderr)

        write_file(self.repo / "README.md", "# Empty diff\n")
        base = commit_all(self.repo, "initial")
        empty = self.run_triage(base, base)
        self.assertEqual(empty.returncode, 0, empty.stderr)
        self.assertEqual(self.parse_rows(empty.stdout), {})
        self.assertIn("read closely (code, migration, config, build): 0 of 0 lines in 0 files", empty.stdout)

    def test_classifies_all_kinds_boundaries_precedence_and_bucket_totals(self) -> None:
        moved_block = "".join(f"def helper_{i}(value):\n    return value + {i}\n" for i in range(6))
        small_move = (
            "def tiny_moved_helper(input_value):\n"
            "    computed_result = input_value + 1\n"
            "    return computed_result\n"
        )
        stationary = "".join(f"CONST_{i} = {i}\n" for i in range(20))
        write_file(
            self.repo / ".gitattributes",
            "custom/auto.py linguist-generated=true\ncustom/manual.py linguist-generated=false\n",
        )
        write_file(self.repo / "src/app.py", "def main():\n    return 1\n")
        write_file(self.repo / "src/ws.py", "def keep():\n    return 42\n")
        write_file(self.repo / "src/move_me.py", moved_block + stationary)
        write_file(self.repo / "src/café_move.py", moved_block + stationary)
        write_file(self.repo / "src/small_move.py", small_move + stationary)
        write_file(self.repo / "src/partial_move.py", moved_block + stationary)
        write_file(self.repo / "src/rename_only.py", "VALUE = 1\n")
        write_file(self.repo / "src/rename_edit.py", "A = 1\nB = 2\nC = 3\nD = 4\nE = 5\n")
        write_file(self.repo / "src/obsolete.py", "OLD = True\n")
        base = commit_all(self.repo, "base")

        # Read-closely kinds: code (plus boundary negatives that must stay code), migration, config, build
        write_file(self.repo / "src/app.py", "def main():\n    return 2\n")
        # Multi-clause boundary negatives:
        # 1) Small move (churn < 10, 100% moved) must stay code.
        write_file(self.repo / "src/small_move.py", stationary + small_move)
        # 2) Large change with <80% moved (churn >= 10, moved/churn < 0.8) must stay code.
        write_file(
            self.repo / "src/partial_move.py",
            stationary + moved_block + "".join(f"NEW_{i} = {i}\n" for i in range(10)),
        )
        # 3) DO NOT EDIT on line 6 (past top-5-line header scan) must stay code.
        write_file(
            self.repo / "src/late_comment.py",
            "LINE_1 = 'alpha'\nLINE_2 = 'beta'\nLINE_3 = 'gamma'\nLINE_4 = 'delta'\nLINE_5 = 'epsilon'\n# DO NOT EDIT note in body\n",
        )
        # 4) linguist-generated=false must stay code.
        write_file(self.repo / "custom/manual.py", "MANUAL = 1\n")
        # 5) Newly added whitespace-only file (not status M) must stay code.
        write_file(self.repo / "src/blank_new.py", "\n   \n")

        write_file(self.repo / "db/migration/V1__init.sql", "CREATE TABLE items (id INT);\n")
        write_file(self.repo / "config/service.yaml", "timeout_ms: 500\n")
        # Build beats config for files matching both (package.json / .github/workflows/*.yml).
        write_file(self.repo / "Makefile", "all:\n\t@echo ok\n")
        write_file(self.repo / "package.json", '{"name": "demo"}\n')
        # Match-to-behaviour kinds: test, docs (with space in filename), deleted
        write_file(self.repo / "tests/test_app.py", "def test_ok():\n    assert True\n")
        write_file(self.repo / "docs/my guide.md", "# Guide\n\nDetails.\n")
        (self.repo / "src/obsolete.py").unlink()
        # Skim-or-skip kinds: test-data, moved, whitespace-only, rename-only, generated (all 4 detectors)
        write_file(self.repo / "tests/fixtures/sample.json", '{"ok": true}\n')
        write_file(self.repo / "src/ws.py", "def keep():\n\n        return 42\n")
        write_file(self.repo / "src/move_me.py", stationary + moved_block)
        write_file(self.repo / "src/café_move.py", stationary + moved_block)
        run_git(self.repo, "mv", "src/rename_only.py", "src/renamed_only.py")
        run_git(self.repo, "mv", "src/rename_edit.py", "src/renamed_edit.py")
        write_file(self.repo / "src/renamed_edit.py", "A = 1\nB = 2\nC = 3\nD = 4\nE = 6\n")
        write_file(self.repo / "uv.lock", "version = 1\n")
        write_file(self.repo / "gen/schema.pb.go", "package gen\n")
        write_file(self.repo / "custom/auto.py", "AUTO = 1\n")
        write_file(self.repo / "src/header_gen.py", "# Code generated by tool. DO NOT EDIT.\nX = 1\n")
        # Binary file
        write_file(self.repo / "assets/blob.bin", b"\x00\x01\x02\xffbinary\x00data")
        head = commit_all(self.repo, "changes")

        # Verify moved detection still works when git has diff.noprefix=true and for non-ASCII filenames
        run_git(self.repo, "config", "diff.noprefix", "true")
        proc = self.run_triage(base, head)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = self.parse_rows(proc.stdout)

        for code_path in (
            "src/app.py",
            "src/rename_edit.py → src/renamed_edit.py",
            "assets/blob.bin",
            "src/small_move.py",
            "src/partial_move.py",
            "src/late_comment.py",
            "custom/manual.py",
            "src/blank_new.py",
        ):
            with self.subTest(code=code_path):
                self.assertEqual(rows[code_path][0], "code")
        self.assertEqual(rows["assets/blob.bin"][2:4], ("bin", "bin"))
        self.assertEqual(rows["db/migration/V1__init.sql"][0], "migration")
        self.assertEqual(rows["config/service.yaml"][0], "config")
        self.assertEqual(rows["Makefile"][0], "build")
        self.assertEqual(rows["package.json"][0], "build")
        self.assertEqual(rows["tests/test_app.py"][0], "test")
        self.assertEqual(rows["docs/my guide.md"][0], "docs")
        self.assertEqual(rows["src/obsolete.py"][0], "deleted")
        self.assertEqual(rows["tests/fixtures/sample.json"][0], "test-data")
        self.assertEqual(rows["src/move_me.py"][0], "moved")
        self.assertGreaterEqual(int(rows["src/move_me.py"][4]), 20)
        self.assertEqual(rows["src/café_move.py"][0], "moved")
        self.assertGreaterEqual(int(rows["src/café_move.py"][4]), 20)
        self.assertGreaterEqual(int(rows["src/small_move.py"][4]), 6)
        self.assertGreater(int(rows["src/partial_move.py"][4]), 0)
        self.assertEqual(rows["src/ws.py"][0], "whitespace-only")
        self.assertEqual(rows["src/rename_only.py → src/renamed_only.py"][0], "rename-only")
        for gen_path in ("uv.lock", "gen/schema.pb.go", "custom/auto.py", "src/header_gen.py"):
            with self.subTest(generated=gen_path):
                self.assertEqual(rows[gen_path][0], "generated")

        # Verify table ordering follows KINDS priority (code before docs before generated)
        ordered_kinds = [row[0] for row in rows.values()]
        self.assertLess(ordered_kinds.index("code"), ordered_kinds.index("docs"))
        self.assertLess(ordered_kinds.index("docs"), ordered_kinds.index("generated"))

        # Verify exact kind and bucket summary totals match the parsed rows
        self.assertEqual(len(rows), 24)
        by_kind: dict[str, tuple[int, int]] = {}
        for kind, _status, added, removed, _moved in rows.values():
            churn = 0 if added == "bin" else int(added) + int(removed)
            files, lines = by_kind.get(kind, (0, 0))
            by_kind[kind] = (files + 1, lines + churn)
        total_lines = sum(lines for _, lines in by_kind.values())
        for kind, (files, lines) in by_kind.items():
            self.assertIn(f"{kind}: {files} files, {lines} changed lines", proc.stdout)
        for label, kinds in (
            ("read closely (code, migration, config, build)", ("code", "migration", "config", "build")),
            ("match to behaviour (test, docs, deleted)", ("test", "docs", "deleted")),
            ("skim or skip (test-data, moved, whitespace-only, rename-only, generated)", ("test-data", "moved", "whitespace-only", "rename-only", "generated")),
        ):
            b_files = sum(by_kind.get(k, (0, 0))[0] for k in kinds)
            b_lines = sum(by_kind.get(k, (0, 0))[1] for k in kinds)
            self.assertIn(f"{label}: {b_lines} of {total_lines} lines in {b_files} files", proc.stdout)


if __name__ == "__main__":
    unittest.main()
