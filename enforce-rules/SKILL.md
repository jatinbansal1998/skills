---
name: enforce-rules
description: >-
  Turn repeated PR comments, CI failures, agent mistakes and broken prose rules
  into deterministic checks. Use when auditing a repo or logs for enforceable
  rules, replacing prose with lints/hooks/tests, or preventing recurring bugs.
  Not for cleanup (code-cleanup) or retros (agent-retrospective).
---

# Enforce rules

Replace prose reminders with checks a machine runs. Where the repo's own agent
rules (AGENTS.md, CLAUDE.md) differ from this skill, they win.

## Mine evidence first

- Start from real failures: git fixup or revert commits, repeated PR review
  threads, CI failures, agent session logs, and prose rules in `AGENTS.md` or
  `CLAUDE.md` that keep getting broken.
- Never invent speculative rules from guesses or a single one-off incident.
- To mine local agent session logs, use the `agent-retrospective` skill if
  installed; if not, ask the user to install it (`gh skill install jatinbansal1998/skills agent-retrospective --scope user` or `npx skills add jatinbansal1998/skills -g -s agent-retrospective`) — never install it yourself.

## Climb the enforcement ladder

Push every constraint as far left as possible. Pick the earliest rung that
catches the failure cheaply:

1. **OS, Git, or tool defaults** — universal, covers every agent and human
   (`git config pull.ff only`, file permissions, `.gitattributes`, read-only
   mounts).
2. **Compiler, linter, or static convention tests** — versioned with the repo,
   run locally and in CI, harness-agnostic (lint rules, import-boundary checks,
   schema/migration validators, socket guards).
3. **CI and PR gates** — repo/forge-owned backstop across all harnesses and
   contributors (`actionlint`, `shellcheck`, branch protection, required checks,
   PR hygiene).
4. **Agent `PreToolUse` hooks** — harness-specific (other agents, IDEs, and
   forks skip them). Use only for live, out-of-repo actions CI never sees
   (shell self-kills, polling loops, installed-copy edits, live hosts, pre-PR
   skill checks), or as a fast local guard backed by CI—never as the sole check
   for code rules.
5. **Prose** (`AGENTS.md`, `CLAUDE.md`, skill docs) — only for judgment calls
   no machine can decide. A prose rule that was broken anyway needs a check,
   not rewording.

## Prove and delete

- Prove every new rule fails on a real past violation (a historical commit,
  PR diff, or fixture lifted from the incident) and passes on clean code.
- Delete or shorten the prose rule it replaced in the same change so one owner
  enforces the constraint.

## Share upstream

- Put reusable checks in the owning shared lint package, global hook/config,
  or reusable CI workflow instead of copy-pasting them per repo.
- For tools or repos you do not own, keep the local guard narrow and draft the
  upstream issue.

## Ratchet legacy debt

- Enable strict rules on all new code immediately.
- Fence existing violations with explicit per-file ignores, inline annotations,
  or a baseline that only shrinks; never disable a check repo-wide because
  legacy files fail it.
