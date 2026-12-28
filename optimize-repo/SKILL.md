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
| `cleanup` | Dead code, orphans, shallow layers | Hand over to `/code-cleanup` |
| `architecture` | Modules that are hard to change or test | Hand over to `/improve-codebase-architecture` |
| `tests` | Test suite hygiene and speed | Load `writing-tests` |
| `ci` | CI waiting time and cost | Follow [references/ci.md](references/ci.md) |
| `perf` | Runtime, build, or startup speed | Follow [references/perf.md](references/perf.md) |

| File | Read when | Holds |
|---|---|---|
| [references/ci.md](references/ci.md) | Auditing or changing CI | `ci-usage.sh`, the order of attack, traps, sources with published numbers |
| [references/perf.md](references/perf.md) | Auditing or changing speed | Profiling rules and a command per language |

## Sibling skills

- **Load** `enforce-rules` and `writing-tests` yourself.
- **Hand over** `code-cleanup` and `improve-codebase-architecture`: only the
  user can start them, and agents are blocked from loading them. Give the user
  the command to type and the area to name (`/code-cleanup src/billing`), then
  stop. Do not read their files to run them another way.
- After applying a fix on any axis, prove it with `verify-change`.

If a needed skill is missing, **ask** the user to install it with one of these;
never install it yourself:

```bash
gh skill install jatinbansal1998/skills <name> --scope user
npx skills add jatinbansal1998/skills -g -s <name>
# improve-codebase-architecture and the skills it calls:
npx skills add mattpocock/skills -g -s improve-codebase-architecture -s codebase-design -s domain-modeling -s grilling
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
  For an axis that is handed over, the item is the command to type.
- Apply each selected axis as its own isolated change so behavior and timing
  diffs stay easy to verify.

## CI and perf rules

- **`ci`**: measure before editing YAML, and say whether a change saves waiting
  time, cost or both. Never drop checks that guard correctness just to save
  seconds; move heavy release-only checks off the PR path instead.
- **`perf`**: profile the real workload first and fix one bottleneck at a time.
  Report before/after numbers from the same input and hardware, and revert any
  optimization whose measured gain does not justify its complexity.
