---
name: optimize-repo
description: >-
  Periodic repo optimization sweep across enforceable rules, CI speed,
  performance, dead code, and test suite hygiene. Invoked explicitly only.
disable-model-invocation: true
---

# Optimize repo

Periodic sweep to tighten a repository across five axes. Where the repo's own
agent rules (AGENTS.md, CLAUDE.md) differ from this skill, they win.

## Modes

| Mode | Axis | What it does |
|---|---|---|
| `audit` (default) | All 5 axes | Diagnose read-only and propose ranked cuts/fixes before editing |
| `rules` | Enforceable rules | Delegate to `enforce-rules` |
| `cleanup` | Dead code, orphans, shallow layers | Delegate to `code-cleanup` |
| `tests` | Test suite hygiene and speed | Delegate to `writing-tests` |
| `ci` | CI speed and workflow hygiene | Scope path triggers, parallelize independent steps, shard slow suites, skip duplicate pushes (`concurrency`), split fast PR profiles from release profiles, lint workflows (`actionlint`, `shellcheck`) |
| `perf` | Runtime, build, or startup speed | Measure a baseline first, attack the top bottleneck (I/O, startup, cold path, bundle, redundant work), verify before/after with real numbers |

## Sibling skills

`rules`, `cleanup`, and `tests` delegate to standalone sibling skills
(`enforce-rules`, `code-cleanup`, `writing-tests`) when installed. If a needed
sibling skill is missing, **ask** the user to install it — never run an install
command yourself:

```bash
gh skill install jatinbansal1998/skills <name> --scope user
# or:
npx skills add jatinbansal1998/skills -g -s <name>
```

If the user prefers not to install it, handle that axis directly using its goal
in the Modes table.

## Audit mode

- Stay strictly read-only until the user picks items to execute.
- Measure every axis instead of guessing: workflow wall time, slowest test
  files, dead-code finder output, hotspot profiles, and repeated fixup/lint
  failures, citing the exact command behind each number.
- Present one ranked menu by impact against risk, with a clear default pick.
- Apply each selected axis as its own isolated change so behavior and timing
  diffs stay easy to verify.

## CI and perf rules

- **`ci`**: inspect recent workflow runs to locate the true critical path
  before editing YAML. Never drop checks that guard correctness just to save
  seconds; move heavy release-only checks off the PR path instead.
- **`perf`**: profile the real workload first and fix one bottleneck at a time.
  Report before/after numbers from the same input and hardware, and revert any
  optimization whose measured gain does not justify its complexity.
