# Faster and cheaper CI

Last verified: 2026-12-29

Waiting time and cost are different goals, and one change often trades one for
the other: more shards cut the wait and add billed setup. Public repos pay
nothing for standard GitHub runners, so there only the wait matters.

## Measure

`scripts/ci-usage.sh <owner/repo> [days]` in this skill's folder (read-only)
shows job minutes by workflow and trigger, minutes lost to cancelled and failed
jobs, minutes per PR branch, and run and queue time per job.

- Track minutes per PR and p50/p95 wait, not the monthly total, which moves with
  the number of PRs.
- A healthy median of passing runs hides the cancelled ones: look at minutes by
  how each run ended.

## Order of attack

Work down the list; earlier steps usually save both time and money.

1. **Run less.** Cancel superseded PR runs, but push less often too: cancelled
   minutes are still billed. Fix flaky tests instead of retrying. Drop runs that
   gate nothing. Run only what a change can reach, with a full run before release.
2. **Stop queueing.** If jobs wait for a runner, start fewer jobs. The limit is
   shared by every repo in the account, so another shard makes it worse.
3. **Cut setup.** Every job repeats checkout and install and is billed rounded up
   to a minute, so merge short jobs. Prove each cache hits and saves more time
   than it costs to download.
4. **Shorten the slowest job.** Only the longest chain of dependent jobs sets the
   wait. Remove waste inside it (sleeps, one app or browser start per test)
   before sharding, then balance shards by measured time.
5. **Change the runner.** Compare cost per finished job, not the rate: a machine
   at twice the price is cheaper when it takes less than half the time.

## GitHub Actions traps

- A workflow skipped by `paths` leaves a **required** check pending forever; a
  job skipped by `if:` counts as passed.
- A final gate job needs `if: always()` and must fail on failed or cancelled
  jobs. Without it, it is skipped, which counts as passed.
- Make that gate the only required check. A skipped matrix job never reports its
  per-shard names, so requiring them blocks the PR.
- A cache saved by a PR run is readable only by that PR. If nothing runs on the
  default branch, no PR shares a cache.
- Dropping the run after a merge means PRs merged back to back are never tested
  together; a merge queue closes that gap.

## Prove it

Compare the same job over several runs before and after, with run IDs, and
measure again a week later. If the number did not move, revert.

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
| [Cal.com](https://cal.com/blog/how-we-cut-our-ci-wall-time-from-30-minutes-to-5-minutes) | 30 to 5 min. Fewer `needs`, caches checked without downloading them, then shards |
| [Shopify](https://shopify.engineering/spark-joy-by-running-fewer-tests) | Test selection saved about 25% of compute, and how they measured missed failures |
| [Slack](https://slack.engineering/handling-flaky-tests-at-scale-auto-detection-suppression/) | What flaky tests cost at scale (their fix hides them; prefer fixing) |

### A live example: t3code

[pingdotgg/t3code](https://github.com/pingdotgg/t3code) is a busy public monorepo
that keeps tuning its CI. Its [ci.yml](https://github.com/pingdotgg/t3code/blob/main/.github/workflows/ci.yml)
comments say why each job is shaped as it is, and its
[CI pull requests](https://github.com/pingdotgg/t3code/pulls?q=is%3Apr+is%3Amerged+ci+in%3Atitle)
record measurements and mistakes. Copy the reasoning, not the YAML: it runs on
paid third-party runners at far higher volume than most repos.

| Pull request | Idea |
|---|---|
| [#66047](https://github.com/pingdotgg/t3code/pull/66047), then [#67331](https://github.com/pingdotgg/t3code/pull/67331) | Decide what a change affects once, before starting the shards. The follow-up fixes the required checks this left pending |
| [#65056](https://github.com/pingdotgg/t3code/pull/65056), [#64444](https://github.com/pingdotgg/t3code/pull/64444) | Drop caches that cost more to save than they win back; PRs restore but do not save, so they stop evicting shared caches |
| [#65196](https://github.com/pingdotgg/t3code/pull/65196) | Reuse test results the default branch already passed, without giving forks credentials |
| [#65197](https://github.com/pingdotgg/t3code/pull/65197) | Run independent checks side by side in one job instead of one after another |
| [#49319](https://github.com/pingdotgg/t3code/pull/49319) | Deleted about half the tests by one rubric, reviewed the cuts and restored sole guards; local suite time fell 46% |
