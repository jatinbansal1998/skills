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

## Picking and writing artifacts

The goal is for someone who neither wrote the code nor remembers the requirements to digest what
is happening and form an opinion on every behaviour change—especially on backend PRs, where there
is no visual output and behaviour shifts are harder to judge from a diff.

Use whatever format communicates that best—prefer self-contained HTML/SVG (`embedded_html`) over
plain Mermaid whenever a richer visual (timelines, before/after comparisons, annotated diagrams,
side-effect bars, interactive explorers) conveys the change more clearly. Do not limit yourself to
the table below—treat it as common starting ideas, not a checklist or closed list, and skip
artifacts when the PR body already makes the change clear:

| Change | Suggested name | Format |
|---|---|---|
| Timing, race, startup/shutdown, probe or rollout behaviour | `Timeline` / `Timeline diff` | Self-contained HTML/SVG showing before/after tracks, failure windows and side effects |
| Cross-layer or multi-file change where alphabetical diff order hides the core logic | `Code tour` | Markdown reading order (start here → core change → boilerplate to skim), key files/symbols and where the risky logic sits |
| New or changed call flow, async/retry, webhook, auth or service-to-service path | `Flow` / `Flow diff` | Self-contained HTML/SVG diagram, or Markdown with Mermaid `sequenceDiagram` / `flowchart` when simple |
| New tables or database migration/schema change | `Schema` / `Schema diff` | Self-contained HTML/SVG or Markdown with Mermaid `erDiagram` |
| New or changed lifecycle or state machine | `State machine` / `State diff` | Self-contained HTML/SVG or Markdown with Mermaid `stateDiagram-v2` |
| New or changed HTTP/gRPC/event/webhook contract across endpoints or status cases | `Contract` / `Contract diff` | Markdown with request/response or event payload examples across success and error cases |
| New or changed multi-viewport UI, video or layout rework | `Visual preview` / `Visual diff` | Interactive HTML (before/after slider for changes; base64-inlined images, since HTML artifacts reject `--attach`) or Markdown with `--attach` screenshots/videos |
| Large backend output (SQL `EXPLAIN` plans, latency/throughput benchmarks) | `Benchmarks` or `Before and after` | Self-contained HTML/SVG chart or Markdown tables/diffs |
| More than ~8 test coverage cases | `Test report` | Full Markdown coverage table (keep the riskiest rows in the PR body) |

For existing behaviour, show **Before** and **After** and call out the exact arrows, tables,
columns or transitions that changed. For a brand-new flow, schema, state machine, contract or
screen, drop "diff" from the title and show only the new design—never add an empty Before section.
Keep HTML/SVG artifacts self-contained (inline CSS, SVG and JS; no external scripts or CDN links)
and add a brief `Sources` footer citing where measurements came from and marking any inferred or
approximate values. Artifact names are free-form titles (not reserved by GitHub); avoid all-digit
names. Scope diagrams to the touched path (never the whole system), skip trivial diagrams for small
fixes, renames or config tweaks, and keep semicolons and raw `<...>` out of Mermaid labels and
notes (they break GitHub's parser).

## Link and refresh

- Create the PR first (`gh pr create`), then publish its artifact(s) to that PR URL.
- Fetch each artifact URL (`gh pr-artifact list <pr-url> --json name,url`) and link it in the PR
  body's `What changed`, `Before and after` or `What the tests cover` section with `gh pr edit`.
- On follow-up pushes that change what an artifact shows, republish under the **same name** so
  GitHub saves a new version stamped with the new head commit instead of creating a duplicate.
