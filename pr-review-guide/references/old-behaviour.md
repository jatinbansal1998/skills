# Why the old behaviour exists

Last verified: 2026-12-07

A PR may change a behaviour someone chose on purpose, and an agent that read only the code cannot
tell that from a bug. Gather the evidence; the user decides whether to keep the behaviour (close
the PR) or let the PR change it.

## Where the old behaviour came from

Take `<start>,<end>` from the old side of `git diff "$MB" "$HEAD_SHA" -- <path>`: a hunk header
`@@ -<start>,<count>` gives end = start + count − 1. A PR that only inserts lines (an early return,
a guard) removes nothing: blame the old lines whose behaviour it now skips or wraps.

```bash
MB=<from step 1>; HEAD_SHA=<from step 1>
git blame -w -C -L <start>,<end> "$MB" -- <path>             # the commit behind each line
git log --no-patch --format='%h %ad %an %s' --date=short -L <start>,<end>:<path> "$MB"   # every change to them
SHA=<commit from blame>
git show --no-patch --format='%H%n%B' "$SHA"                 # the full message: its reason
gh api "repos/{owner}/{repo}/commits/$SHA/pulls" --jq '.[] | {number,title,url:.html_url}'   # empty: no PR; the commit message is the only record
```

Read the PR found (`gh pr view <n> --json body,closingIssuesReferences`) and its issues for the
reason the behaviour was added. Then find tests and docs that state it at the merge base:

```bash
MB=<from step 1>
git grep -nw '<symbol or literal>' "$MB" -- ':(icase)*test*' ':(icase)*spec*' '*.md' '*.rst' '*.adoc' | sed "s/^$MB://"
```

Run it again without the path filters for comments, config and callers.

## Reading the evidence

Points to intended:

- the commit, PR or issue that added it gives a reason
- a test at the merge base asserts it, above all one this PR edits or deletes to pass
- a comment, doc, ADR, changelog or config flag describes it
- it was added after the code around it (a guard from a fix commit)
- callers, other services or stored data depend on it

Points to accidental:

- it arrived inside a change about something else, never mentioned
- it contradicts a test, doc or ticket at the merge base
- a report shows someone affected by it
- the same case is handled the other way everywhere else

Give each changed behaviour one reading, `intended`, `accidental` or `unknown`, with the
strongest evidence and its commit, PR or `path:line`. Never `intended` or `accidental` without a
pointer; with none, it is `unknown`.

## If the user closes the PR

Draft a closing comment that names the purpose and where it is recorded (commit, PR, test), so
the author does not raise the same change again. Then suggest a follow-up so the next agent sees
the reason in the code: a comment at the line saying why, or a test named for the purpose that
fails if the behaviour changes.
