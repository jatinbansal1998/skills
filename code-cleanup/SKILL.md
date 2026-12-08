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
to check or plan, list the cuts and stop. Where the repo's own agent rules
(AGENTS.md, CLAUDE.md) differ from this skill, they win.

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
   - Layers with one implementation the branch added (the **shallow layers**
     rule in Repo mode, step 2).
   - Newly orphaned: code from before the branch whose last caller the branch
     removed. Only removed lines can orphan anything: if
     `git diff "$BASE"...HEAD | grep '^-[^-]'` shows no removed call, skip this.
     Otherwise check each removed callee: `git grep -n '<name>'` finds no caller
     left on HEAD, but `git grep -n '<name>' "$BASE" -- .` did.
   - Litter: debug output, commented-out code, finished TODOs, summary files
     nobody asked for, comments that restate the code, tests of code that is
     gone.

   Code the branch says a later PR wires in or removes (in a commit message or
   the PR body) is groundwork, not a leftover: list it under **Keeps**. Code
   only the branch's own tests use, with no such note, is a leftover.
3. **Shrink check**, when the change is over about 400 lines without tests,
   lockfiles and generated code. Count lines per piece
   (`git diff --numstat "$BASE"...HEAD`) and look for a signal:
   - two mechanisms for one job;
   - a third special case (a flag, `if` or `switch` case) on one path;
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
4. **Delete** the leftovers in this branch (on the default branch, create a
   branch first), one commit per item, once the **Unused** rules hold (for a
   collapsed layer: the **Proof** output is unchanged). If the user only asked
   to check, report them in the repo-mode **Menu** format instead, with the
   shrink-check result.
5. **Prove** it (**Proof** below), then push. A branch without a PR gets one,
   ready for review (github-pr, or `gh pr create`); merge only when the user
   says so.

## Repo mode

1. **Measure** the named area, largest first, and where it keeps changing:

   ```bash
   AREA=.   # the directory the user named
   git ls-files -z -- "$AREA" | xargs -0 wc -l | sort -rn | head -30
   git log --since=6.months --name-only --format= -- "$AREA" | sort | uniq -c | sort -rn | head -20
   ```

2. **Audit read-only**, one subagent per angle in parallel (one pass per angle
   without subagents). Each returns `file:line`, the evidence (a command and
   its output where one applies), and the lines a cut removes:
   - dead code and unused dependencies (finder first, then the **Unused** rules);
   - duplication, and hand-written versions of what the platform or an existing
     dependency already does; prove the swap with a one-line probe
     (`bun -e '<expr>'`, `python3 -c '<expr>'`, `echo '<expr>' | jshell -s -`)
     before proposing it;
   - shallow layers: pass-throughs, options no caller passes, and any
     interface, adapter, wrapper or config toggle with one implementation. A
     test fake counts as a second implementation only at an I/O edge tests
     cannot run for real (a broker, a remote API);
   - tests that test nothing: they pass when the behavior breaks, or exercise
     only their own fixtures. Also a test whose every assertion another test
     already makes: delete it, keep the other;
   - stale docs, config, CI or scripts for what is gone, and text that
     restates code: comments, AGENTS.md, CLAUDE.md, rule files. A rule a
     lint, test or type could enforce goes once that check ships, red on a
     violation; a judgement stays, shortened.
3. **Menu.** Numbered, ranked by lines saved against risk, each item with its
   evidence and a counted range. Count the lines a cut removes; do not
   estimate from file sizes (estimates have run 2x high). If the user's target
   (say 50%) is out of reach, say so and say what is reachable. Add **Looks bad,
   keeps:** what you checked and decided to leave, with the reason. End with
   one default, such as "Do 1–6?".
4. **Ship** the picked items as one PR, one commit per item, with the proof
   for each, through the github-pr skill from this skill's own repo, if
   installed. Do not install it yourself; the user can, with
   `npx skills add jatinbansal1998/skills -g -s github-pr`. Without it: one
   branch from the freshly fetched default branch (name it), opened ready
   for review with `gh pr create`, its Why opening with `No behaviour change:`.
   Merge only when the user says so.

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
  files and reports, screenshots of pages the cut touches in light and dark.
  Each difference must be a removed dead path. Unit tests alone are not this
  proof.
  Keep the snapshots outside the repo (a clean build wipes ignored files).
  Capture only read-only output: ask before running anything that writes
  data, sends messages, moves money or changes a live service. For output you
  cannot capture before merge (a cron job, a webhook), say what stays
  unproven.
- **Run the repo's checks from a clean build.** Stale build output has given a
  false green.
- **A cut that needs a test changed is a behavior change: put it back.** So
  is one that needs an assertion relaxed, a retry, a longer timeout or a
  skipped test to go green. The exception is a test of only the removed code,
  which goes with it.
- **A red check, local or in CI: run it on the base** (locally, or its latest
  CI run). Red there too means pre-existing: say so and leave it. Red only
  after the cut: finish the cut if the failure is its own leftover (an unused
  import, a test of only the removed code); otherwise put the code back. A
  flaky test is a defect to report, not a reason to re-run. Never hand back a
  PR while its CI is pending; read each failure's log.
- **A bug found while cleaning stays out of the cleanup diff.** A small,
  certain fix is a behaviour change: its own PR, off the base unless it needs
  the cleanup; report it either way.
- **After deleting, `git grep -n -i '<name>'`** across code, docs, config, CI
  and scripts. Nothing may still point at it.
- **A fresh-context reviewer**, another model when one is available, reads the
  diff and names, for each deleted line, what it enforced and where that
  behavior lives now. Its findings are claims: check each against the code
  before acting on it.
- **Report the net lines** from `git diff --shortstat` against the base (in a
  check, the lines each cut would remove), what was kept and why, and each
  proof command with its output.
