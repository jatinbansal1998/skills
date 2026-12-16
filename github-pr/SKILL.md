---
name: github-pr
description: >-
  File a concise pull request, or several. Use when about to open any PR: the
  user asks to raise, file, open, create a PR or says ship it, finished work is
  ready for review, screenshots must go on a PR, or a branch mixes a refactor
  with a behaviour change. Not for reviewing or merging PRs.
---

# GitHub PR

Checked, finished work gets its PR without asking; merge only when the user
says so. Where the repo's own agent rules (AGENTS.md, CLAUDE.md) differ from
this skill, they win.

## Hard rules

- **Never a draft.** Never pass `--draft`, override tools that default to it, and `gh pr ready` any draft that slipped through.
- Never PR from or commit to the base branch: on it, `git switch -c <branch>`, verify `git log origin/<base>..<branch>` lists every commit, then `git branch -f <base> origin/<base>`. Pick the base from `gh repo view --json defaultBranchRef` (or `gh pr list --state merged -L 10 --json baseRefName` when recent PRs target another branch) and state it.
- Never `--no-verify`. A failing hook is a failing check. Never turn a check green by relaxing an assertion, adding a retry, widening a timeout, skipping a test or re-running a flaky one: a flake is a defect to fix or report. Name any test weakened for another reason under the body's `What the tests cover`.
- Open and update PRs with `gh` (step 4, or `gh stack` per [references/stacks.md](references/stacks.md)), never a harness PR tool (e.g. T3 Code's `pull_request_create`/`pull_request_update`, which skip assign, attach and this skill's checks). If the harness tracks PRs, link the PR afterwards (T3 Code: `link_pull_request`).
- **PR artifacts are for clarity, not a quota:** publish one only when it conveys something prose cannot ([references/artifacts.md](references/artifacts.md)). Screenshots go there or inline with `--attach` ([references/screenshots.md](references/screenshots.md)); never claim an upload is impossible without checking `--help`.

## Title

Say why the change matters, ≤72 chars:
❌ `perf(server): negotiate permessage-deflate on the websocket`
✅ `perf(server): cut websocket frame size by 70%+ with gzipping`

## Body

```markdown
## Why
<1–3 sentences in the user's terms from the session's prompt/corrections ("Reports were bloating
git", not "Adds a gitignore entry"). No-behaviour-change PRs (refactor, cleanup) open with
`No behaviour change:`. Linked issues: `Closes #<n>` once per resolved issue (e.g.
`Closes #12, closes #15`); `Part of #<n>` if a later PR finishes it.>

## What changed
<short bullets, highest-impact first>

## Before and after
<per output that moved (screen, log line, metric with unit, command result, behaviour under a
condition): the input, the old output, the new. Quote real output from this session; label a
sketch illustrative. Screens/diagrams/heavy diffs: references/screenshots.md, references/artifacts.md. Omit when output is unchanged.>

## Risk and rollout
<only when deploying needs more than a plain deploy (migration, config/env change, deploy order,
feature flag, breaking change): steps in order and rollback, in a `> [!WARNING]` alert.>

## What the tests cover
<only when the PR adds or changes tests beyond renames or fixture updates: one row per behaviour,
from what the assertions check, not what the test names claim. Append "(failed before)" to a Case
only when this session saw its test fail without the fix.>

| Case | Checks | Guards against |
|---|---|---|
| <input or condition> | <outcome the assertions check> | <bug or risk> |

<"Not covered: …" only when a reviewer would expect a case no test checks: the case and why.>

## How it was checked
<each command actually run and its result, including the real binary, CLI or service where there
is one (unit tests alone are not proof); what stays unproven until after merge; "not run" if
nothing was>
```

- Coverage rows describe behaviour, not methods:
  ❌ `| testValidateZeroQty | passes | regression |`
  ✅ `| Quantity is 0 (failed before) | Rejected with 400; broker never called | Zero-quantity orders reaching the broker |`
- Over about 8 rows: keep the riskiest rows in the body and publish the full table as a `Test report` artifact ([references/artifacts.md](references/artifacts.md)); fold into `<details>` (with blank lines around the table) only as fallback.
- Tests-only PR: the coverage table carries the body, "Why" names the risk that had no test, and "Before and after" holds only coverage figures a tool reported (JaCoCo, coverage.py).
- A repo PR template is the structure when one exists: fill these sections into its headings, tick only true checklist items.
- Never paste customer data.
- End with `Created with <model> in <harness>, using skills: <skills>.` using the model names the harness reports (subagents included), or only the harness if unknown. On Claude Code, run `python3 -I ~/.agents/skills/github-pr/scripts/skills_used.py` from the session's start directory (minus github-pr); elsewhere, list loaded skills (drop `, using skills: …` if none). Replaces `Co-Authored-By`: never add one.

## References

| File | Read when | Holds |
|---|---|---|
| [references/artifacts.md](references/artifacts.md) | Cross-layer, flow, schema, state, contract or multi-viewport UI work, >8 test rows, heavy benchmarks, or user asks | Code tours, diagrams, contracts, visual previews/diffs, heavy reports via `gh pr-artifact` |
| [references/screenshots.md](references/screenshots.md) | The user asks for screenshots, or the change visibly affects UI | Capture, native `--attach` upload, verification |
| [references/stacks.md](references/stacks.md) | Step 3's intent check finds more than one intent, or the user asks for a stack | Splitting a branch into PRs; raising layers with `gh stack` |

## Steps

1. If the branch already has an open PR (`gh pr view --json url,state`), update it instead of creating one: steps 2–3, step 4's push, the body (below), then steps 6–7. Dirty tree: ask what to include.
2. Rebase on the freshly fetched base and run what CI runs (`.github/workflows/`). Red stops the PR: fix it or tell the user.
3. Check the diff against `origin/<base>`:
   - Secrets: `git diff -i --name-only -G '(api[_-]?key|secret|token|passw|PRIVATE KEY)' origin/<base>...HEAD` prints only file names. Check each without printing any part of a value: `git diff -U0 origin/<base>...HEAD -- <file> | grep '^+' | grep -iE '(api[_-]?key|secret|token|passw)[^=:]*[=:]|PRIVATE KEY' | grep -viE '[=:][[:space:]]*.?(\$|os\.|process\.env)' | grep -oiE '(api[_-]?key|secret|token|passw)[^=:]*|PRIVATE KEY'` drops references (`$VAR`, `${VAR}`, `os.`, `process.env`) and prints only the key name of each remaining match. Each name printed is a literal to remove. No `.env`, build output or reports: drop them and add them to `.gitignore`.
   - Self-review: read the whole diff once as its reviewer. Remove debug output, commented-out code, stray TODOs, scratch checks kept as tests, unrelated reformatting and files committed by accident.
   - Intent: one PR per intent, so the user can judge what it is for before reading code. The `Why` states one outcome; needing "and also" means two intents. Size is no reason to split.
     - Cleanups and refactors from one session are one intent: a single PR for all of them, with one commit and one `What changed` bullet per item.
     - A behaviour change and the refactor it needs are two intents, the refactor first.
     - A change the user might reject on its own (a migration, a config or deploy change, dropping a feature, changing a default) is its own intent.
     - More than one intent: split per [references/stacks.md](references/stacks.md) instead of steps 4–5. One PR only when the user says so.
4. Push (`git push --force-with-lease` after rebasing a pushed branch, never `--force`), then `gh pr create --assignee @me --title "..." --body-file <file>`, then publish and link any artifact that adds clarity ([references/artifacts.md](references/artifacts.md)).
   - Reviewers: none by hand when the repo has `CODEOWNERS`; otherwise only ones the user names.
   - Labels: only when recent merged PRs carry them, and only from `gh label list`.
5. On lines a reviewer would question (a deliberate retry, an odd ordering, a workaround), leave a PR review comment saying why: `gh api 'repos/{owner}/{repo}/pulls/<n>/comments' -f body='<why>' -f commit_id="$(git rev-parse HEAD)" -f path=<file> -F line=<line> -f side=RIGHT`.
6. `gh pr checks <pr-url> --watch --fail-fast`. Read each failure's log (`gh run view <run-id> --log-failed`; the run ID is in the check's link), then fix and push until green. A failure the base's latest CI run has too is pre-existing: leave it and tell the user why. Never report while a check is pending: after a failure, `gh pr checks <pr-url> --watch` without `--fail-fast` waits for the rest.
7. Review-bot comments are claims: check each against the code, then fix it or reply why (`gh api 'repos/{owner}/{repo}/pulls/<n>/comments/<databaseId>/replies' -f body='<reply>'`), and resolve its thread. If a bot the repo uses (recent PRs show it) has not reviewed yet, say the PR waits on it. Report the URL with the result.

   ```bash
   gh api graphql -F owner='{owner}' -F repo='{repo}' -F n=<n> -f query='query($owner:String!,$repo:String!,$n:Int!){repository(owner:$owner,name:$repo){pullRequest(number:$n){reviewThreads(first:100){nodes{id isResolved comments(first:1){nodes{databaseId author{login} path line body}}}}}}}'
   gh api graphql -f id=<thread-id> -f query='mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{isResolved}}}'
   ```

## Updating an open PR

The body describes the branch as it is now. After pushes that change what the PR does, what its tests cover or how it was checked, rewrite the stale sections with `gh pr edit <pr-url> --body-file <file>` and republish affected PR artifacts under the same name. Keep the footer's skills and add new ones the script prints.
