# Pull request artifacts

Last verified: 2026-12-16

Pull request artifacts live in a PR's **Artifacts** tab as Markdown (`generic`) or self-contained
HTML (`embedded_html`) documents, versioned by name and stamped with a commit hash. Never put
secrets, credentials, private screens or customer data in an artifact; uploaded asset URLs are
shareable.

## Setup

Uses the official `github/gh-pr-artifact` extension and `gh-pr-artifact` skill. If
`gh pr-artifact --help` fails, install both from GitHub's official repo:

```bash
gh extension install github/gh-pr-artifact
gh skill install github/gh-pr-artifact gh-pr-artifact --scope user --agent universal
# Add --agent claude-code when running in Claude Code.
```

Follow the `gh-pr-artifact` skill (or `gh pr-artifact publish --help`) for publishing,
attachments and partial-upload recovery. If the repo is not on GitHub.com or publishing fails
because the account has not enabled Pull Request Artifacts (Profile → Feature preview → Pull
Request Artifacts), tell the user and fall back to the PR body (`--attach` or `<details>`).

## What belongs in an artifact

Keep short before-and-after diffs (a few log lines, one metric or one simple screenshot) in the
PR body. Publish an artifact—and link its URL from the matching body section—only when evidence
is visual, diagrammatic, interactive or long:

| Change | Suggested name | Format |
|---|---|---|
| Cross-layer or multi-file change where alphabetical diff order hides the core logic | `Code tour` | Markdown reading order (start here → core change → boilerplate to skim), key files/symbols and where the risky logic sits |
| Call flow, async/retry, webhook, auth or service-to-service change | `Flow diff` | Markdown with **Before** and **After** Mermaid `sequenceDiagram` (or `flowchart`) |
| Database migration or schema change | `Schema diff` | Markdown with **Before** and **After** Mermaid `erDiagram` |
| Lifecycle or state machine change | `State diff` | Markdown with **Before** and **After** Mermaid `stateDiagram-v2` |
| HTTP/gRPC/event/webhook contract change with multiple endpoints or status cases | `Contract diff` | Markdown with **Before** and **After** request/response or event payload examples across success and error cases |
| Multi-viewport UI change, video or layout rework | `Visual diff` | Interactive HTML before/after slider (base64-inlined images; HTML artifacts reject `--attach`) or Markdown with `--attach` screenshots/videos |
| Large backend output (SQL `EXPLAIN` plans, latency/throughput benchmarks) | `Benchmarks` or `Before and after` | Markdown tables/diffs or interactive HTML chart |
| More than ~8 test coverage cases | `Test report` | Full Markdown coverage table (keep the riskiest rows in the PR body) |

Artifact names are free-form titles (not reserved by GitHub); avoid all-digit names. Scope diagrams
to the touched path (never the whole system) and call out the exact arrows, tables, columns or
transitions that changed. Never draw a trivial diagram for a small fix, rename or config tweak.

## Link and refresh

- Create the PR first (`gh pr create`), then publish its artifact(s) to that PR URL.
- Fetch each artifact URL (`gh pr-artifact list <pr-url> --json name,url`) and link it in the PR
  body's `Before and after` or `What the tests cover` section with `gh pr edit`.
- On follow-up pushes that change what an artifact shows, republish under the **same name** so
  GitHub saves a new version stamped with the new head commit instead of creating a duplicate.
