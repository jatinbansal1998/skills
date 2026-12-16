# Splitting a branch into PRs

Last verified: 2026-12-16

One PR per intent (SKILL.md step 3). Tell the user the intents and which files each takes.
Never push or open a PR for the big branch itself; delete it only when the user says so.
`git restore --source` carries deletions; `git checkout "$big" -- <paths>` fails on them. When
two intents share a file, write the earlier one's version of it by hand; restoring the file
for the later one brings the rest.

## Independent intents

No intent's code needs another's: one branch each from the base, then SKILL.md steps 2–7 each.

```bash
base=main; big=my-big-branch
git fetch origin
git switch -c "$big-<intent>" "origin/$base"
git restore --source "$big" --staged --worktree -- <its paths> && git commit -m "<title>"
```

Every path in `git diff --name-only "origin/$base" "$big"` goes into some branch.

## Stack

Only when a later intent's code depends on an earlier one. Uses the official `github/gh-stack`
extension and `gh-stack` skill. If `gh stack --help` fails, install both from GitHub's official
repo:

```bash
gh extension install github/gh-stack
gh skill install github/gh-stack gh-stack --scope user --agent universal
# Add --agent claude-code when running in Claude Code.
```

Follow the `gh-stack` skill for stack navigation, `sync`, `rebase`, conflict recovery and
troubleshooting. On top of it, apply these PR rules:

1. Plan layers bottom to top, one intent each, each passing checks on its own.
2. One branch per layer. `gh stack init --base` branches from the *local* base, so update it:

   ```bash
   base=main; big=my-big-branch
   git fetch origin && git switch "$base" && git pull --ff-only
   gh stack init --base "$base" "$big-1"
   git restore --source "$big" --staged --worktree -- <layer 1 paths> && git commit -m "<title>"
   gh stack add "$big-2"
   git restore --source "$big" --staged --worktree -- <layer 2 paths> && git commit -m "<title>"
   git diff "$big" HEAD --stat       # after the top layer: empty means nothing was left behind
   ```

3. Run the secret scan and checks on each layer against the layer below. Never `git rebase` a
   layer by hand. A workflow whose `pull_request: branches:` filter names only the default
   branch runs no CI on upper layers, and `gh pr checks` showing none is not a pass: tell the
   user their checks ran only locally.
4. `gh stack submit --auto --open`. A non-interactive shell forces `--auto`, which alone
   opens drafts.
5. Give each PR (`gh stack view --json`) a real title and body with
   `gh pr edit <pr-url> --title "<title>" --body-file <file>`, opening with its place, e.g.
   `Part 2 of 3: builds on #171, followed by #173.` Watch each PR's checks and review bots per SKILL.md steps 6–7.

If `gh stack` is unavailable or `submit` fails, tell the user and raise the same layers with
`gh pr create --base <branch below>`, bottom first.
