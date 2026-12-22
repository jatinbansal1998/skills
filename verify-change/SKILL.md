---
name: verify-change
description: >-
  Prove a change works by running the real program the way its users do, with
  the repo's recorded check and run steps. Use when a change is finished,
  before committing or opening a PR, or when asked whether it works. Not for
  writing tests (writing-tests).
---

# Verify a change

Where the repo's own agent rules differ, they win.

## Find the repo's steps

Use the first that exists:

1. A `## Verify` section in the repo's `AGENTS.md` or `CLAUDE.md`.
2. A project skill that says how to run or verify the program.
3. `<repo>/scripts/check.sh`.

Otherwise work them out, then propose recording what you used (below).

## Run it

- Run the checks first. A red check stops here.
- For wording-only edits, the repo's checks are enough; skip the real run and the
  failing input.
- Run the real program (built binary, installed CLI, running service, the page
  in a browser) through the part that changed. Passing tests do not show that
  the feature works.
- Try one input that should fail, and confirm it fails the way the change
  intends.
- Quote each command with its output and exit code.
- Use a dry run, or ask first, for anything that moves money, changes a live
  device or service, or messages someone.
- When the real run can only happen after a merge or deploy, say what stays
  unproven.

## Record missing steps

When the repo had no recorded steps, propose them to the user and write them
only after a yes. Include only commands that ran in this session.

- A `## Verify` section in the repo's `AGENTS.md` (Claude Code reads it when
  there is no `CLAUDE.md`), or in `CLAUDE.md` if the repo has only that. It
  holds the prerequisites, the commands to install, start and load test
  data, the check command, and one failure case worth trying.
- A `<repo>/scripts/check.sh` that runs every check in under about two
  minutes; slower checks stay in CI.
