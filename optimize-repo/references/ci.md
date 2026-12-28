# Faster and cheaper CI

Last verified: 2026-12-29

Examples are GitHub Actions; the order of attack holds for any CI.

Waiting time and cost are different goals, and one change often trades one for
the other: more shards cut the wait and add billed setup. Public repos pay nothing for standard runners, so there only
the wait and the concurrency limit matter.

## Measure

```bash
~/.agents/skills/optimize-repo/scripts/ci-usage.sh <owner/repo> 7   # days; needs gh and jq, read-only
```

| It shows | Go to |
|---|---|
| Many cancelled or failed minutes, or a trigger that gates nothing | 1. Run less |
| High `queue_p50` or `queue_p95` | 2. Stop queueing |
| Many jobs of a minute or less | 3. Cut setup |
| One job is `slowest` in most runs | 4. Shorten the slowest job |
| All of that is done and the bill is still high | 5. Change the runner |

Then read the slowest job's steps
(`gh run view <run id> -R <owner/repo> --json jobs`) and its log: is the time
setup, waiting, or work?

Track minutes per PR and p50/p95 wait, not the monthly total: the total moves
with the number of PRs. Add up minutes by how each run ended, because a healthy
median of passing runs hides the cancelled ones.

## 1. Run less

- Cancel superseded PR runs, never runs on the default branch or a deploy:

  ```yaml
  concurrency:
    group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.run_id }}
    cancel-in-progress: ${{ github.event_name == 'pull_request' }}
  ```

- Cancelled minutes are still billed. Fewer pushes beat faster cancelling: run
  the affected checks locally and push review fixes together.
- A flaky test wastes a whole run each time. Fix it instead of retrying it.
- Drop the `push` run after a merge when the PR ran the same checks and nothing
  waits for it. Two costs: PRs merged back to back are never tested together
  (a merge queue closes that gap), and the shared cache goes stale (step 3).
- Skip by path only what cannot change the result. A workflow skipped by
  `paths` leaves a **required** check pending forever; a job skipped by `if:`
  counts as passed. With required checks, use a `changes` job and `if:`.
- A final gate job over `needs` runs with `if: always()` and fails on any
  `failure` or `cancelled` result. Without `always()` it is skipped when a job
  fails, and skipped counts as passed.
- Run only the tests a change can reach when the test runner or build tool
  knows the dependency graph. Files read from disk or run as subprocesses are
  not in that graph: list them. Keep a full run before release, and first
  replay past failures to see that the selection would have caught them.

## 2. Stop queueing

- Count the jobs one PR starts, across all workflows, against the account's
  limit (GitHub Free: 20 at once, 5 of them macOS, shared by every repo). Past
  the limit, another shard makes the wait longer.
- Run macOS and Windows on PRs only for code that differs there; run the rest
  before release.

## 3. Cut setup

- Each job is billed rounded up to a minute and repeats checkout and install.
  Merge short jobs, and run independent commands in parallel inside one job
  (keep each exit code: `wait "$pid"` per process).
- Prove each cache hits: read the restore line in the log of a second run. A
  wrong `path` only warns, and a cache can cost more to download than it saves.
- A cache saved by a `pull_request` run can be read only by that same PR. Shared
  caches must be saved on the default branch, so keep one small `push` job there
  that checks with `lookup-only` and fills a missing one. Entries unread for 7
  days are deleted.
- Cache keys never change content: bump the key when `path` changes.
- Let one job save a cache that several jobs restore, or they race.
- Docker: put rarely changed layers first, and export the cache with
  `mode=max` for multi-stage builds.

## 4. Shorten the slowest job

- Only the longest chain of `needs` sets the wait. Remove a `needs` that passes
  no artifact and guards nothing: lint need not finish before tests start.
- Before sharding, remove waste inside the job: fixed sleeps, polling
  intervals, a browser, container or app context started per test, the same
  suite run twice for a second report format. This cuts wait and cost together.
- Tests that mostly wait can use far more workers than cores. Try 2x and 4x on
  the real runner and compare.
- Then shard, balanced by measured time, not by file count. Stop when setup is
  a large part of each shard or the slowest single test sets the time.
- Move reports, uploads and comments off the path that gates the merge.

## 5. Change the runner

- Compare cost per finished job (minutes x rate), not the rate. A runner at
  twice the rate is cheaper when it takes less than half the time. Trial both
  sizes on the real job.
- Labels, API calls and other light jobs fit the 1-core `ubuntu-slim` (15-minute
  limit, no Docker). Arm Linux costs less than x64 where the build supports it.
- Third-party runners can be cheaper or faster. Check how they round minutes,
  and that they may see the job's secrets. Some report the host's CPU count, so
  set test workers explicitly.

## Prove it

- Compare the same job over several runs before and after, with run IDs. One
  run is noise, and a cache needs a second run.
- Run `ci-usage.sh` again a week later. An unchanged number means the fix did
  nothing: revert it.
- To stop minutes creeping back, make adding a job or shard a reviewed change,
  such as a check that fails when the job count passes a recorded limit.

## Sources

Rates and limits change: read them here instead of trusting a number above.

| Official | Read for |
|---|---|
| [Runner prices](https://docs.github.com/en/billing/reference/actions-runner-pricing) | Rate per runner size |
| [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) | What each plan includes, storage |
| [Limits](https://docs.github.com/en/actions/reference/limits) | Jobs at once per plan |
| [Hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) | CPU and memory per label; private repos get smaller machines |
| [Caching](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching) | Which branch can read which cache, eviction |
| [Required checks](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks) | Skipped against pending |
| [Docker cache](https://docs.docker.com/build/cache/optimize/) | Layer order, cache mounts, external cache |
| [Gradle on CI](https://docs.gradle.org/current/userguide/gradle_on_ci.html) | Build cache, configuration cache |
| [Spring context caching](https://docs.spring.io/spring-framework/reference/testing/testcontext-framework/ctx-management/caching.html) | Why a test suite starts the app many times |

| Teams that published numbers | What to take from it |
|---|---|
| [Matt Bernier](https://mbernier.com/articles/cut-ci-bill-by-two-thirds) | Small private repo, $0.56 to $0.16 per PR. More shards raised the bill; dropping staging re-runs and a cheaper runner cut it |
| [Floo](https://getfloo.com/blog/how-we-cut-github-actions-usage-by-66-percent) | 67 to 23 runner-minutes per PR. 59% of minutes went to runs a later push cancelled, so CI now runs once, when a draft is marked ready; a bigger runner was cheaper (sells runners) |
| [Proofline](https://proofline.sh/blog/fast-and-cheap-ci/) | Median 18.4 to 8.0 min. Counting minutes by outcome exposed waste the median hid |
| [ProntoPro](https://prontopro.engineering/blog/cutting-our-ci-p-95-from-54-to-13-minutes-without-nx-cloud) | P95 54 to 13 min. Faster tools gave the first half at lower cost; shards gave the rest at a higher one |
| [Cal.com](https://cal.com/blog/how-we-cut-our-ci-wall-time-from-30-minutes-to-5-minutes) | 30 to 5 min. Fewer `needs`, caches checked without downloading them, then shards |
| [Shopify](https://shopify.engineering/spark-joy-by-running-fewer-tests) | Test selection saved about 25% of compute, and how they measured missed failures |
| [Slack](https://slack.engineering/handling-flaky-tests-at-scale-auto-detection-suppression/) | What flaky tests cost at scale (their fix hides them; prefer fixing) |
