---
name: optimize-repo
description: >-
  Periodic repo optimization sweep across enforceable rules, dead code,
  architecture, test suite hygiene, CI speed and cost, and performance. Invoked
  explicitly only.
disable-model-invocation: true
---

# Optimize repo

Periodic sweep to tighten a repository across six axes. Where the repo's own
agent rules (AGENTS.md, CLAUDE.md) differ from this skill, they win.

## Modes

| Mode | Axis | What it does |
|---|---|---|
| `audit` (default) | All 6 axes | Diagnose read-only and propose ranked cuts/fixes before editing |
| `rules` | Enforceable rules | Load `enforce-rules` |
| `cleanup` | Dead code, orphans, shallow layers | Load `code-cleanup` |
| `architecture` | Modules that are hard to change or test | Follow **Architecture mode** below |
| `tests` | Test suite hygiene and speed | Load `writing-tests` |
| `ci` | CI waiting time and cost | Load `tune-ci` and follow [references/ci.md](references/ci.md) |
| `perf` | Runtime, build, or startup speed | Follow **CI and perf rules** below |

## Sibling skills

Load the skill an axis names yourself; never hand the user a command to type.
In `audit` mode, tell it to list findings only. After applying a fix on any axis,
prove it with `verify-change`.

If a needed skill is missing, **ask** the user to install it with one of these;
never install it yourself:

```bash
gh skill install jatinbansal1998/skills <name> --scope user
npx skills add jatinbansal1998/skills -g -s <name>
# For architecture and ci modes:
npx skills add mattpocock/skills -g -s codebase-design -s grilling
npx skills add vincentkoc/vstack -g -s tune-ci
```

If the user prefers not to install it, handle that axis directly using its goal
in the Modes table.

## Audit mode

- Stay strictly read-only until the user picks items to execute.
- Measure every axis instead of guessing: CI minutes and waiting time, slowest
  tests, dead-code finder output, files that change most often, hotspot
  profiles, and repeated fixup/lint failures, citing the exact command behind
  each number.
- Present one ranked menu by impact against risk, with a clear default pick.
- Apply each selected axis as its own isolated change so behavior and timing
  diffs stay easy to verify.

## Architecture mode

1. Load `codebase-design` for its vocabulary and its deletion test.
2. Start where changes concentrate: the area the user named, else the files
   that change most often in `git log`. Read the repo's glossary and design
   decisions (ADRs) first, and do not reopen a settled one without new evidence.
3. Look for modules whose interface is as complex as their code, one concept
   spread over many files, and code that is hard to test from outside.
4. List each candidate with its files, the friction and its evidence, the
   proposed shape, what gets easier to test, and the risk. Recommend one.
5. Once the user picks, settle the design with `grilling` before editing.

## CI and perf rules

- **`ci`**: measure before editing YAML, and say whether a change saves waiting
  time, cost or both. Never drop checks that guard correctness just to save
  seconds; move heavy release-only checks off the PR path instead.
- **`perf`**: profile the real workload first and fix one bottleneck at a time.
  Report before/after numbers from the same input and hardware, and revert any
  optimization whose measured gain does not justify its complexity.
  - Split the time first: working or waiting (disk, network, locks)? A CPU
    profile does not show waiting.
  - Look for repeated work before slow work: a query or file read per item, the
    same parse twice, results nobody uses.
