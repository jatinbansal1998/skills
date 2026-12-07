---
name: writing-tests
description: >-
  Use when writing, adding, fixing or reviewing tests, adding test coverage,
  proving a change or bug fix works, or making a test suite faster or smaller.
---

# Writing tests

Where the repo's own agent rules (AGENTS.md, CLAUDE.md) or its written testing
policy (a testing section in README.md or CONTRIBUTING.md) differ from this
skill, they win.

## Integration tests, not unit tests

- Every test runs the program's real wiring against its real dependencies
  (database, cache, broker in containers) and enters through an entry point a
  caller uses: an endpoint, a CLI command, a message listener, a library's
  public API.
- No unit tests: never mock, stub or spy on the program's own code.
- When a change breaks an existing unit test, replace it with an integration
  test of the same behavior and delete it. Leave unit tests the change does
  not touch.
- One exception: a direct table of input → output cases for a pure function
  (no I/O, no clock) with many edge cases, such as rounding, parsing or time
  boundaries, or for a timing constant (a backoff schedule) the launcher
  shortens end to end. It adds to an integration test of the behavior; it
  never replaces one.

## Mock only what you cannot run

- The only stand-in is for a third-party service (a broker, a payment
  provider, a remote API): a stub server on the network. The program reaches it
  through its config, or through a test launcher that rebinds only its clock
  and network targets.
- Build the stub from recorded real traffic, not from API docs: docs drift
  from what the service really sends. Keep each capture's source and date
  beside it, never edit one by hand, and strip secrets before committing.
- A stub proves the program handles what was recorded, not what the real
  service accepts today. Report stub and live evidence separately.
- Production code gets no test-only paths, and no interface added only so a
  test can swap it.

## Time

- No test waits out wall-clock time it does not assert: the launcher moves the
  clock and shortens backoffs; a test that asserts real spacing keeps real time.
- Wait for a signal (an event, a status, a request the stub received), never a
  sleep; before asserting something did not happen, wait for the signal that
  it would have (the next poll ran). A stub that must stall holds the reply
  until the test releases it.

## Proof

- Prove each new test catches its bug: break the code, see it fail, restore.
  A break that stays green means the assertion cannot fail or another path
  masks it: fix the test or name that path.
- Run a new test 20 times at the suite's full parallelism before trusting it.
- Never relax an assertion, add a retry, widen a timeout or skip a test to get
  green. When a change forces weakening or dropping an assertion, list it in
  the PR. A flaky test is a defect to fix, not to re-run.

## Cost

- One scenario per behavior; parametrize only on what the code branches on.
- Drop or merge a test only when a kept test fails on a break of what it
  guarded; a merged test keeps every assertion. Delete tests of a path no real
  input reaches, and propose deleting the path.
- A speed-up may change the clock, backoffs and start-up only, never inputs,
  wiring or dependencies; keep one test that starts the program without it.

## Delivery

- Work on a branch and open a ready-for-review pull request; merge only when
  the user says so. Do not hand it back while CI is pending or red
  (`gh pr checks <url> --watch`).
