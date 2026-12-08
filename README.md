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

## Install

With the [`skills` CLI](https://github.com/vercel-labs/skills):

```bash
npx skills add jatinbansal1998/skills -g                                           # pick from the list
npx skills add jatinbansal1998/skills -g -s github-pr                              # one skill
npx skills add jatinbansal1998/skills -g -a claude-code -a codex -s github-pr      # one skill, for Claude Code
npx skills add jatinbansal1998/skills -g -a claude-code -a codex --skill '*' -y    # every skill, for Claude Code
```

The CLI's agent prompt does not tick Claude Code: it reads `~/.claude/skills`,
not the shared `~/.agents/skills`. Tick it, or name it with `-a claude-code`.

Use `-g`, and don't pass `-a claude-code` alone (add `-a codex`):
`pr-review-guide` and `agent-retrospective` run their scripts from
`~/.agents/skills/`, which a project install, or a global one for Claude Code
only, does not create.

## Develop

```bash
python -m pip install pyyaml==6.0.2
python -I evals/lint.py                                   # static checks over every skill
python -I -m unittest discover -s evals -p test_lint.py   # lint tests
python -I -m unittest discover -s agent-retrospective/tests
python -I -m unittest discover -s github-pr/tests
```

CI runs the same on every pull request.
