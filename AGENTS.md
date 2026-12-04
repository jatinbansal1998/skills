# skills

- A skill is a top-level `<name>/SKILL.md`. Adding, renaming or deleting one
  also updates its `./<name>` entry in `.claude-plugin/plugin.json` `skills`
  and its row in README.md's table: `skills list` groups this repo's skills by
  that list, and `evals/lint.py` fails without it.
- Run the checks in README.md's Develop section before a PR.
