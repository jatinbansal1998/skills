---
name: code-cleanup
description: >-
  Cut dead code, orphans and needless layers from the current branch or a whole
  repo, with proof that behavior did not change. Invoked explicitly only.
disable-model-invocation: true
---

# Code cleanup

Less code, same behavior. Every cut is either proven unused or proven
equivalent; a cleanup never changes what the code does. If the user only asked
to check or plan, list the cuts and stop.

| Asked | Mode |
|---|---|
| Nothing, "this branch", "this PR is too big" | **Branch**: what the branch added or orphaned since its base |
| "Clean up this repo or module", "reduce the code by N%" | **Repo**: a menu of cuts across the named area |

| File | Read when | Holds |
|---|---|---|
| [references/proving-unused.md](references/proving-unused.md) | A candidate the current branch did not add | Callers outside the repo, runtime evidence, history, the defence brief, the verdicts |
| [references/tools.md](references/tools.md) | Running a dead-code finder | Commands per language and their false positives |

## Branch mode

1. **Collect.** A commit that "switches to" or "replaces" something often left
   the first attempt behind.

   ```bash
   # The PR's own base (a stacked PR's is the layer below), else the default branch, unless the user named one.
   BASE=$(gh pr view --json baseRefName --jq '"origin/" + .baseRefName' 2>/dev/null \
     || git symbolic-ref --quiet --short refs/remotes/origin/HEAD || echo origin/main)
   git diff --stat "$BASE"...HEAD; git status --short; git log --oneline "$BASE"..HEAD
   ```

2. **Find leftovers:**
   - First attempts: two ways of doing one job, only one wired up.
   - Duplicates: a new helper that does what an existing one does. Search for
     the job, not the name.
   - Unused additions: files, exports, functions, parameters, options, config
     keys and dependencies nothing in the final code uses. Run the repo's
     dead-code finder ([references/tools.md](references/tools.md)) and keep
     findings in files the branch touched.
   - Newly orphaned: code from before the branch whose last caller the branch
     removed. Only removed lines can orphan anything: if
     `git diff "$BASE"...HEAD | grep '^-[^-]'` shows no removed call, skip this.
     Otherwise check each removed callee: `git grep -n '<name>'` finds no caller
     left on HEAD, but `git grep -n '<name>' "$BASE" -- .` did.
   - Litter: debug output, commented-out code, finished TODOs, summary files
     nobody asked for, comments that restate the code, tests of code that is
     gone.

   Code the branch says a later PR wires in (in a commit message or the PR
   body) is groundwork, not a leftover: list it under **Keeps**. Code only the
   branch's own tests use, with no such note, is a leftover.
3. **Shrink check**, when the change is over about 400 lines without tests,
   lockfiles and generated code (the github-pr skill's split size). Count lines
   per piece
   (`git diff --numstat "$BASE"...HEAD`) and look for a signal:
   - two mechanisms for one job;
   - a piece that is mostly plumbing (new fields, wrappers, locks, caches) to
     move data to where it is needed, which means the data lives in the wrong
     place;
   - a module that fails the deletion test: delete it in your head; if the
     complexity vanishes instead of spreading to callers, it was a
     pass-through.

   On a signal, propose the rework; do not build it unasked. Give each piece's
   lines now and after as ranges, the one design change, every behavior
   difference, and the delivery: code that is not merged yet is rebuilt from
   the base rather than landed and deleted later. Keep the rework inside the
   modules the branch already changes, and only where integration or parity tests cover
   it (or the first PR adds them). Anything wider is an architecture review
   (`improve-codebase-architecture` from mattpocock/skills), not this branch.
4. **Delete** the leftovers in this branch, one commit per item, once the
   **Unused** rules hold. If the user only asked to check, report them in the
   repo-mode **Menu** format instead, with the shrink-check result.
5. **Prove** it (**Proof** below).

## Repo mode

1. **Measure** the named area, largest first, and where it keeps changing:

   ```bash
   AREA=.   # the directory the user named
   git ls-files -z -- "$AREA" | xargs -0 wc -l | sort -rn | head -30
   git log --since=6.months --name-only --format= -- "$AREA" | sort | uniq -c | sort -rn | head -20
   ```

2. **Audit read-only**, one subagent per angle in parallel. Each returns
   `file:line`, the evidence, and the lines a cut removes:
   - dead code and unused dependencies (finder first, then the **Unused** rules);
   - duplication, and hand-written versions of what the platform or an existing
     dependency already does; prove the swap with a one-line probe
     (`bun -e '<expr>'`, `python3 -c '<expr>'`, `echo '<expr>' | jshell -s -`)
     before proposing it;
   - shallow layers: wrappers, single-implementation interfaces, pass-throughs,
     options no caller passes;
   - tests that test nothing: they pass when the behavior breaks, or exercise
     only their own fixtures;
   - stale docs, comments that restate code, and config, CI or scripts for
     things that are gone.
3. **Menu.** Numbered, ranked by lines saved against risk, each item with its
   evidence and a counted range. Count the lines a cut removes; do not
   estimate from file sizes (estimates have run 2x high). If the user's target
   (say 50%) is out of reach, say so and say what is reachable. Add **Looks bad,
   keeps:** what you checked and decided to leave, with the reason. End with
   one default, such as "Do 1–6?".
4. **Ship** each picked item as its own PR in a stack (the github-pr skill),
   each with its own proof.

## Unused

- Searching the name and finding nothing is not proof. Also check the name as
  a string, folder scans and globs, config, scripts, CI, framework wiring
  (dependency injection, routes, reflection), and callers outside the repo.
- These are not callers: the code's own tests, other unused code, comments
  and docs.
- A shim, guard, fallback, option or flag branch that no input can reach any
  more is dead even though it is still called. Remove the path.
- Unproven means keep. Never round "not proven" up to "unused". Every
  candidate the current branch did not add goes through
  [references/proving-unused.md](references/proving-unused.md).

## Proof

- **Before cutting, save what the code puts out**, then diff after: CLI
  `--help` and command output, the JSON of each read API route, generated
  files and reports. Each difference must be a removed dead path.
- **Run the repo's checks from a clean build.** Stale build output has given a
  false green.
- **A cut that needs a test changed is a behavior change: put it back.** The
  exception is a test of only the removed code, which goes with it.
- **A bug found while cleaning stays out of the cleanup diff.** A small,
  certain fix gets its own commit or PR in the stack; report it either way.
- **After deleting, `git grep -n -i '<name>'`** across code, docs, config, CI
  and scripts. Nothing may still point at it.
- **A fresh-context reviewer**, another model when one is available, reads the
  diff and names, for each deleted line, what it enforced and where that
  behavior lives now.
- **Report the net lines** from `git diff --shortstat` against the base (in a
  check, the lines each cut would remove), and what was kept and why.
