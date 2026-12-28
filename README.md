# <img src="assets/icon.svg" width="28" alt=""> skills

Agent skills for Claude Code, Codex and other agents that read `SKILL.md`.

| Skill | What it does |
|---|---|
| [`github-pr`](github-pr/SKILL.md) | File a concise, ready-for-review pull request, one per intent. |
| [`pr-review-guide`](pr-review-guide/SKILL.md) | Brief you on a PR you must review without knowing the project: the problem, requirements traced to code, why the old behaviour existed (merge or close), then one change at a time. |
| [`sudo-handoff`](sudo-handoff/SKILL.md) | Run root-only commands without giving the agent sudo: it writes a script, you run one line, it reads the output. |
| [`doc-style`](doc-style/SKILL.md) | Write and revise docs tersely: short sentences, nothing said twice, every term defined, only known facts. |
| [`requirements-doc`](requirements-doc/SKILL.md) | Write an early product requirements and phase-planning doc: what each phase delivers, no design. |
| [`agent-retrospective`](agent-retrospective/SKILL.md) | Review recent agent sessions for repeated mistakes and unused skills, and propose rule, skill or tool fixes. |
| [`code-cleanup`](code-cleanup/SKILL.md) | Cut dead code, orphans and needless layers from a branch or a whole repo, with proof that behavior did not change. Run it with `/code-cleanup`. |
| [`writing-tests`](writing-tests/SKILL.md) | Write integration tests, not unit tests: real wiring, real dependencies, and stubs built from recorded traffic for third-party services. |
| [`verify-change`](verify-change/SKILL.md) | Prove a change works by running the real program through what changed, plus one case that should fail, and record the repo's steps where none exist. |
| [`enforce-rules`](enforce-rules/SKILL.md) | Turn repeated PR comments, CI failures, agent mistakes and broken prose rules into deterministic checks. |
| [`optimize-repo`](optimize-repo/SKILL.md) | Periodic repo optimization sweep across enforceable rules, dead code, architecture, test suite hygiene, CI speed and cost, and performance. Run it with `/optimize-repo`. |

## Install

With the [GitHub CLI](https://cli.github.com/):

```bash
gh skill install jatinbansal1998/skills --scope user                              # interactive
gh skill install jatinbansal1998/skills github-pr --scope user --agent universal  # one skill
gh skill install jatinbansal1998/skills --all --scope user --agent universal      # every skill
```

For Claude Code, also pass `--agent claude-code` (Claude Code reads `~/.claude/skills`, while
`pr-review-guide`, `agent-retrospective`, `github-pr` and `optimize-repo` run helper scripts from `~/.agents/skills/`,
which `--agent universal` populates).

`github-pr` uses GitHub's official `gh-pr-artifact` and `gh-stack` extensions and skills for PR
artifacts and stacked PRs:

```bash
gh extension install github/gh-pr-artifact
gh extension install github/gh-stack
gh skill install github/gh-pr-artifact gh-pr-artifact --scope user --agent universal
gh skill install github/gh-stack gh-stack --scope user --agent universal
# Add --agent claude-code for Claude Code too.
```

With the [`skills` CLI](https://github.com/vercel-labs/skills):

```bash
npx skills add jatinbansal1998/skills -g                                           # pick from the list
npx skills add jatinbansal1998/skills -g -s github-pr                              # one skill
npx skills add jatinbansal1998/skills -g -a claude-code -a codex -s github-pr      # one skill, for Claude Code
npx skills add jatinbansal1998/skills -g -a claude-code -a codex --skill '*' -y    # every skill, for Claude Code
```

The `skills` CLI's agent prompt does not tick Claude Code: tick it, or pass both `-a claude-code`
and `-a codex` with `-g` so both `~/.claude/skills/` and `~/.agents/skills/` are populated.

## Develop

```bash
python3 -m pip install pyyaml==6.0.2
python3 -I evals/lint.py                                   # static checks over every skill
python3 -I -m unittest discover -s evals -p test_lint.py   # lint tests
python3 -I -m unittest discover -s agent-retrospective/tests
python3 -I -m unittest discover -s github-pr/tests
python3 -I -m unittest discover -s pr-review-guide/tests
```

CI runs the same on every pull request.
