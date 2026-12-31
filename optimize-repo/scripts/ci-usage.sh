#!/usr/bin/env bash
# Where a GitHub repo's Actions minutes and waiting time go. Read-only.
# Usage: ci-usage.sh <owner/repo> [days, default 7]
set -euo pipefail

REPO=${1:?usage: ci-usage.sh <owner/repo> [days]}
DAYS=${2:-7}
OUT=$(mktemp -d)
SINCE=$(jq -rn --argjson days "$DAYS" 'now - $days * 86400 | todate')

gh api --paginate "repos/$REPO/actions/runs?per_page=100&created=%3E%3D$SINCE" \
  --jq '.workflow_runs[] | {id, event, head: "\(.head_repository.full_name):\(.head_branch)"}' > "$OUT/runs"
RUNS=$(wc -l < "$OUT/runs" | tr -d ' ')
[ "$RUNS" -gt 0 ] || { echo "no workflow runs in $REPO since $SINCE" >&2; exit 1; }

# A job that never got a runner (skipped, or cancelled in the queue) costs nothing.
mkdir -p "$OUT/jobs"
JOB_JQ='.jobs[] | select((.runner_name // "") != "" and .completed_at != null)
  | {run: .run_id, attempt: .run_attempt, wf: .workflow_name, job: .name, label: (.labels | join("+")),
     end: .conclusion, start: .started_at,
     sec: ((.completed_at | fromdate) - (.started_at | fromdate)),
     queue: ([(.started_at | fromdate) - (.created_at | fromdate), 0] | max)}'
jq -r .id "$OUT/runs" | xargs -P 8 -I{} bash -c \
  'set -euo pipefail; gh api --paginate "repos/$1/actions/runs/$2/jobs?filter=all&per_page=100" --jq "$4" > "$3/$2.jsonl"' \
  _ "$REPO" {} "$OUT/jobs" "$JOB_JQ"
find "$OUT/jobs" -name '*.jsonl' -exec cat {} + > "$OUT/raw"

# Re-running failed jobs lists the finished ones again, hence unique_by.
jq -s --slurpfile runs "$OUT/runs" '
  ($runs | map({key: (.id | tostring), value: .event}) | from_entries) as $event
  | unique_by([.run, .job, .start])
  | map(. + {event: $event[.run | tostring], min: ([.sec / 60 | ceil, 1] | max)})' "$OUT/raw" > "$OUT/jobs.json"

# Branches with a PR run, not PRs opened: older PRs pushed in the window cost minutes too.
PRS=$(jq -s 'map(select(.event == "pull_request") | .head) | unique | length' "$OUT/runs")
jq -r --arg repo "$REPO" --arg since "$SINCE" --arg runs "$RUNS" --argjson prs "$PRS" '
  (map(.min) | add // 0) as $all
  | (map(select(.event == "pull_request") | .min) | add // 0) as $pr
  | "\($repo) since \($since): \($runs) runs, \(length) jobs, \($all) job minutes; \($prs) PR branches"
    + (if $prs > 0 then ", \($pr / $prs * 10 | round / 10) pull_request minutes each" else "" end)' "$OUT/jobs.json"
[ "$RUNS" -lt 1000 ] || echo "WARNING: GitHub returns at most 1000 runs here; use fewer days"

echo; echo "Job minutes, each job rounded up as GitHub bills it, and how many went to cancelled or failed jobs"
echo "(standard runners on public repos and self-hosted runners are not charged)"
jq -r 'def minutes: map(.min) | add // 0;
  ["minutes", "cancelled", "failed", "runs", "workflow", "trigger", "runner"],
  (group_by([.wf, .event, .label]) | sort_by(-minutes)[]
   | [minutes, (map(select(.end == "cancelled")) | minutes), (map(select(.end == "failure")) | minutes),
      (map(.run) | unique | length), .[0].wf, .[0].event, .[0].label])
  | @tsv' "$OUT/jobs.json" | column -t -s $'\t'

echo; echo "Successful jobs in seconds; slowest = runs where queue + run time was the longest of the run"
jq -r 'def p(q): sort | .[(length * q | ceil) - 1];
  (group_by([.run, .attempt]) | map(max_by(.sec + .queue) | [.wf, .job] | tojson)
   | group_by(.) | map({key: .[0], value: length}) | from_entries) as $slowest
  | ["p50", "p95", "queue_p50", "queue_p95", "slowest", "jobs", "workflow", "job"],
  (map(select(.end == "success")) | group_by([.wf, .job]) | sort_by(-(map(.sec) | p(0.5)))[]
   | [(map(.sec) | p(0.5)), (map(.sec) | p(0.95)), (map(.queue) | p(0.5)), (map(.queue) | p(0.95)),
      ($slowest[[.[0].wf, .[0].job] | tojson] // 0), length, .[0].wf, .[0].job])
  | @tsv' "$OUT/jobs.json" | column -t -s $'\t'

echo; echo "Raw jobs: $OUT/jobs.json"
