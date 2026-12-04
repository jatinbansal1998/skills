# Dead-code finders per language

Last verified: 2026-12-04

Prefer the repo's own dead-code or lint script (`lint`, `knip` in the
manifest), since it carries the repo's config, but not a `check` or `verify`
script that also runs the test suite: some repos forbid local test runs.
Otherwise run the tool without adding it to the project. Every finding is a candidate: confirm it with the rules in
[proving-unused.md](proving-unused.md) before cutting.

## JavaScript and TypeScript

```bash
npx knip --no-progress                 # unused files, exports, types, dependencies
npx knip --production --no-progress    # same, ignoring tests and devDependencies: code only tests use shows up
npx -p typescript tsc --noEmit --noUnusedLocals --noUnusedParameters   # plain `npx tsc` fetches an unrelated package when TypeScript is not installed
```

Use `bunx` in a Bun repo. A knip finding in a file the project loads by
convention (routes, config files a tool reads) needs that entry in knip's
config, not a deletion.

## Python

```bash
SRC=src   # the package's source directory, without tests
uvx ruff check --select F401,F841 .              # unused imports and variables
uvx ruff check --select ARG "$SRC"               # unused arguments, outside tests
uvx ruff check --extend-select RUF100 .          # noqa comments that suppress nothing, under the repo's own rules
uvx vulture "$SRC"                               # unused functions, classes, variables; code only tests use shows up
uv run --locked --with deptry deptry . --known-first-party <import name>   # declared dependencies nothing imports
```

- `uvx` leaves the checkout alone; `uv run` creates `.venv` there, and
  `--locked` stops it rewriting `uv.lock`.
- Vulture's `--min-confidence 80` hides unused functions and classes (they
  score 60%); run on the whole repo it also reports `.venv` unless excluded.
- `ARG` flags arguments a signature must keep (callbacks, overrides, framework
  hooks, pytest fixtures requested for their setup); only the rest are
  candidates. `RUF100` with a narrow `--select` flags every `noqa` for a rule
  not selected, hence `--extend-select`.
- deptry needs the project's environment (through `uvx` it misreads pyyaml and
  beautifulsoup4), the project's own import name in `--known-first-party` when
  it differs from the package name, and a check by hand of anything a framework
  loads by name (jinja2 and python-multipart under Starlette).

## Go

```bash
go run golang.org/x/tools/cmd/deadcode@latest ./...   # functions unreachable from main
go run honnef.co/go/tools/cmd/staticcheck@latest -checks U1000 ./...   # unused identifiers
```

`deadcode` follows calls from `main` packages and stops with "no main
packages" in a library; `-test` adds test executables as roots.

## Java and Maven

```bash
./mvnw -B dependency:analyze        # "Unused declared dependencies found"
./mvnw -B org.apache.maven.plugins:maven-pmd-plugin:3.28.0:check -Dpmd.failOnViolation=false -Dpmd.printFailingErrors=true
```

- `dependency:analyze` lists every Spring Boot starter, JDBC driver and Flyway
  module as unused: they load by name at runtime, not by import. Only plain
  library jars are candidates. Its "Used undeclared" list is not cleanup.
- PMD's default rules flag unused private methods and fields, locals,
  parameters and imports (`Unused*`, `UnnecessaryImport`). It also prints
  unrelated rules; keep those lines only.
- No command here finds unused public classes or methods. Use `git grep` and
  the Spring wiring checks in [proving-unused.md](proving-unused.md).
- Prove with `./mvnw clean verify`. Use `mvn` where the repo has no `./mvnw`
  wrapper.
