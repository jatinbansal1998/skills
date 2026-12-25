# PreToolUse hook

Last verified: 2026-12-25

`~/.agents/skills/github-pr/scripts/require_github_pr_hook.py` blocks PR-creation
tool calls until the current session transcript shows `github-pr` was loaded.
It uses Python 3 stdlib only, auto-detects the harness from stdin JSON, and
fails open if stdin is invalid JSON or the transcript path is missing or
unreadable.

## What it checks

- **Blocked until loaded**: `gh pr create`, `gh stack submit`, `gh api` POST to
  `repos/.../pulls`, `gh api graphql` with `createPullRequest`, `curl` POST to
  `api.github.com/repos/.../pulls` or GraphQL `createPullRequest`, `acp-mcp-call`
  for `pull_request_create`/`create_pull_request`, and MCP
  `pull_request_create`/`create_pull_request`/`tool_call(pull_request_create)`.
  Heredoc bodies, quotes, shell wrappers (`env`, `timeout`, `bash -lc`), and
  command substitutions are parsed; `--help`/`-h` and read-only commands pass.
- **Counts as loaded**: reading `github-pr/SKILL.md`, Claude Code `Skill` tool
  `"github-pr"` / `<command-name>/github-pr` / `Base directory for this skill`,
  Codex `<name>github-pr</name>` user skill block, or Antigravity
  `<SKILL>..."github-pr"` metadata. Available-skill catalogs and failed loads
  do not count.

## Antigravity (`~/.gemini/config/hooks.json`)

Add this top-level entry to `~/.gemini/config/hooks.json`:

```json
{
  "require-github-pr": {
    "PreToolUse": [
      {
        "matcher": "run_command|.*(__|_)(tool_call|pull_request_create|create_pull_request)$|^(tool_call|pull_request_create|create_pull_request)$",
        "hooks": [
          {
            "type": "command",
            "command": "python3 -I ~/.agents/skills/github-pr/scripts/require_github_pr_hook.py",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

## Claude Code (`~/.claude/settings.json`)

Installing this repository as a Claude Code plugin loads `hooks/hooks.json`
automatically. When installing `github-pr` standalone, add this `PreToolUse`
entry under `hooks` in `~/.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|.*(__|_)(tool_call|pull_request_create|create_pull_request)$|^(tool_call|pull_request_create|create_pull_request)$",
        "hooks": [
          {
            "type": "command",
            "command": "python3 -I ~/.agents/skills/github-pr/scripts/require_github_pr_hook.py",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

## Codex (`~/.codex/hooks.json`)

Add this `PreToolUse` entry under `hooks` in `~/.codex/hooks.json` (run `/hooks`
in Codex if prompted to trust the hook):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|exec_command|shell_command|.*(__|_)(tool_call|pull_request_create|create_pull_request)$|^(tool_call|pull_request_create|create_pull_request)$",
        "hooks": [
          {
            "type": "command",
            "command": "python3 -I ~/.agents/skills/github-pr/scripts/require_github_pr_hook.py",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

## Smoke test

```bash
tmp=$(mktemp)
printf '{"toolCall":{"name":"run_command","args":{"CommandLine":"gh pr create --fill"}},"transcriptPath":"%s"}\n' "$tmp" \
  | python3 -I ~/.agents/skills/github-pr/scripts/require_github_pr_hook.py
rm -f "$tmp"
```

Expect `{"decision": "deny", "reason": "..."}` on stdout.
