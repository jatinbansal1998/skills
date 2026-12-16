# skills

- A skill is a top-level `<name>/SKILL.md`. Adding, renaming or deleting one
  also updates its `./<name>` entry in `.claude-plugin/plugin.json` `skills`
  and its row in README.md's table: `skills list` groups this repo's skills by
  that list, and `evals/lint.py` fails without it.
- Run the checks in README.md's Develop section before a PR.
- These skills are public, and their users do not have the author's
  CLAUDE.md, so a skill never points at it. A skill holds the principles of its
  own subject and nothing around it: no PR, branch, reporting or delivery steps
  unless that process is the skill's subject (as in github-pr), and no detail an
  agent works out by itself. Past drafts that restated the author's workflow
  were cut back by hand every time. A skill may be installed alone, so it
  names any sibling skill it needs with its install commands
  (`gh skill install jatinbansal1998/skills <name> --scope user`, or
  `npx skills add jatinbansal1998/skills -g -s <name>`) for the user to run.
  The skill tells the agent to ask, never to install, for third-party or sibling
  skills: skills.sh's Snyk audit flags an agent-run install as prompt injection
  (critical), and `npx skills` then warns on every install and update. Official
  `github/*` CLI extensions and their bundled skills (`github/gh-pr-artifact`,
  `github/gh-stack`) are the only exception.
