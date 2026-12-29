---
name: writing-tests
description: >-
  Use when writing, adding, fixing, cleaning up or reviewing tests, adding test
  coverage, proving a change or bug fix works, or making a test suite faster or
  smaller.
---

# Writing tests

Where the repo's own agent rules or testing policy differ, they win.

## Test behavior through the real program

- A test enters where a caller does and runs the real wiring and dependencies.
  No unit tests: never mock the program's own code. When a change breaks a
  unit test, replace it with an integration test; leave untouched ones for
  suite cleanup.
- Fake only what you cannot run, a third-party service, built from recorded
  real traffic: keep each recording's source and date, never hand-edit it,
  strip secrets. A fake proves only what was recorded.
- Pure logic with many edge cases may also get a table test; it never
  replaces the behavior test.
- Production code gets no test-only paths.

## Every test must be able to fail

- Break the code, watch the test fail, restore. A test that stays green under
  the break proves nothing.
- Multi-clause checks short-circuit: include inputs that pass every earlier
  clause and fail each later one (same-length mismatch past a length guard).
- Before asserting that something did not happen, wait until it would have.
- Never relax, retry, widen or skip to get green; name any weakening. A flaky
  test is a defect.

## Tests cost time

- Wait on signals, not the clock. Control time instead of waiting it out,
  unless time is what the test asserts.
- Add a test only for a behavior no existing test proves; prefer extending
  an existing scenario to starting a new one. One scenario per behavior.
- Drop or merge a test only when a kept test provably covers it; delete tests
  of paths no real input reaches.
- A speed-up may change time and start-up, never what the program sees.
- To make a suite faster, rank tests by measured time first. If they add up to
  much less than the whole run, the time is in start-up (app contexts,
  containers, browsers): share one instance with isolated state. Then fix
  sleeps, then the slowest tests, then add parallel workers.

## Cleaning up a test suite

- Cover the suite, starting with recently changed code and core caller entry
  points: apply the rules above to untouched tests and add missing integration
  coverage.
- Keep a production bug found during cleanup out of the test-cleanup change.
