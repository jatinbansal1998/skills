---
name: integration-tests
description: >-
  Test with integration tests only: real wiring and real dependencies, never
  unit tests or mocks of the program's own code. Use when writing, adding,
  fixing or reviewing tests, adding test coverage, proving a change or bug fix
  works, or a test fails.
---

# Integration tests only

Unit tests are not allowed. Every test runs the program's real wiring against
real dependencies and enters through an entry point a caller uses. Where the
repo's own agent rules (AGENTS.md, CLAUDE.md) differ from this skill, they win.

## What counts

| Allowed: integration test | Not allowed: unit test |
|---|---|
| Runs the real application context or module wiring, in-process (`@SpringBootTest`, a FastAPI `TestClient`, the app factory) or as a started process | Constructs one class or function alone, with its collaborators hand-built or replaced |
| Enters through an entry point: an HTTP or gRPC endpoint, a CLI command, a message listener, a library's public API, a scheduled job's run method | Calls private, package-private or internal helpers directly |
| Runs the dependencies the program owns for real: database, cache and broker in containers (Testcontainers, `docker compose`); a real temp directory for files | Mocks, stubs or spies on the program's own code (Mockito `@Mock`/`@MockBean`, `jest.mock`, `vi.mock`, `unittest.mock.patch`) |
| Asserts on what a caller sees: responses and status codes, stdout and exit code, rows read back through the program, files written, messages published | Asserts on calls made to a mock, or on internal state |

The one stand-in allowed: a third-party system the test cannot run (a payment
provider, a remote SaaS API) is replaced by a stub server on the network
(WireMock, a local HTTP server). The program reaches it through its normal
config, such as a base-URL setting.

Production code gets no test-only paths: no `if (test)` branches, no internals
made public for a test, no interface added only so a test can swap it. Adding
a config setting that production also reads (a base URL, a clock or seed
setting) is fine.

## Workflow

Reviewing or asked only to check: report unit tests and mocks of the
program's own code as findings, with `file:line`, and edit nothing.

1. **Find the repo's integration harness**: how its tests start the
   application and its dependencies. The CI workflow shows how the suite
   really runs.
2. **No harness?** Add the smallest one in the repo's existing test runner:
   start the dependencies (Testcontainers or `docker compose`), start the
   application wired to them, run the tests, tear down.
3. **Write one test per behavior** (rules below).
4. **Prove the test catches the bug**: break the code it covers, see the test
   fail, restore the code, see it pass.
5. **Run the whole suite** from a clean build, the way CI runs it.
6. **Deliver on a branch.** On the default branch, create one first. Open a
   ready-for-review pull request (the github-pr skill does this:
   `npx skills add jatinbansal1998/skills -g -s github-pr`); merge only when
   the user says so.

## Writing a test

- **Set up state through entry points**: create the user with the signup
  call, not an SQL insert. Seed the database directly only for state no entry
  point can create, and say why in a comment.
- **Isolate each test's data**: unique IDs, names or tenants per test, so tests
  run in any order and in parallel against one running instance.
- **Start the application and containers once per suite run and
  configuration**, not per test.
- **Wait for results, never sleep**: poll the observable outcome (a response,
  a row read back, a file) until a deadline, then fail.
- **Control time and randomness through the program's config** (a clock or
  seed setting), not by mocking them.
- **Assert the full answer a caller gets**: status, body fields, error
  message. A bare "status is 200" passes on a wrong body.

## Existing unit tests

- A change that breaks an existing unit test, or needs it edited: cover the
  same behavior with an integration test that passes step 4, then delete the
  unit test in the same change. Do not rewrite it as another unit test.
- Leave unit tests the change does not touch. Offer to replace them as a
  separate piece of work; do not delete them unasked.
- A unit test of code the change deletes goes with that code.

## Red tests

- Never relax an assertion, add a retry, widen a timeout or skip a test to get
  green. If you weaken a test for any reason, say so in the PR.
- Run a failing test on the base branch. Red there too means pre-existing: say
  so and what broke it. Red only after the change means the change broke it.
- A flaky test is a defect: find the cause (data shared between tests, a sleep
  instead of a wait, ordering) and fix it. Do not re-run until green.
- Never hand back a pull request while its CI is pending or red: wait on the
  checks (`gh pr checks <url> --watch`), read each failure's log, then fix it
  or report whether it is new or pre-existing.

## Reporting

In the PR body, list the harness if you added one, each integration test
added or changed and the behavior it proves, each unit test deleted and the
test that now covers it, and the suite command with its output. The github-pr
skill's "What the tests cover" table fits this.
