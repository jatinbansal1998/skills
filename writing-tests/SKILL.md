---
name: writing-tests
description: >-
  Use when writing, adding, fixing or reviewing tests, adding test coverage,
  proving a change or bug fix works.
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
- No unit tests: never test one class or function alone, and never mock,
  stub or spy on the program's own code.
- When a change breaks an existing unit test, replace it with an integration
  test of the same behavior and delete it. Leave unit tests the change does
  not touch.
- One exception: a pure function (no I/O, no clock, nothing to mock) with many
  edge cases, such as rounding, parsing or time boundaries, may get a direct
  table of input → output cases. It adds to an integration test of the
  behavior that uses it; it never replaces one.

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

## Proof

- Prove each new test catches its bug: break the code, see it fail, restore.
- Never relax an assertion, add a retry, widen a timeout or skip a test to get
  green. A flaky test is a defect to fix, not to re-run.
- Work on a branch and open a ready-for-review pull request; merge only when
  the user says so. Do not hand it back while CI is pending or red
  (`gh pr checks <url> --watch`).
