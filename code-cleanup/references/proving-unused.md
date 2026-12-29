# Proving code is unused

Last verified: 2026-12-29

For one candidate the current branch did not add: a file, function, class,
route, job, flag branch, config key or package. The **Unused** rules in
SKILL.md apply first; this adds what code search alone cannot settle.

## Dead-code finders

- Use the repo's own finder script first, since it carries the repo's config.
  Otherwise run the language's usual tool without adding it to the project.
- A finding is a candidate, not proof. Finders miss what is loaded by name at
  runtime: framework starters, drivers, plugins, routes, config files, test
  fixtures. They also flag arguments a callback or override must keep.
- Run it a second time without tests: code only tests use shows up then.
- No findings is not proof either. Check that the tool covers the kind of code
  in question (many skip public classes and methods) and that its confidence
  threshold hides nothing.

## 1. Every name it answers to

List the file path, exported names, the route path, the job, template or event
name as a string, the package name and its import name, and the kebab, snake
and camel spellings. `git grep -n` all of them, and run a dead-code finder.

## 2. Ways in that skip the name

- The name built up as a string (`'jobs/' + name`, template literals).
- Discovery by naming convention: jobs, commands, listeners, migrations,
  plugins. A file in a scanned folder is loaded.
- Dockerfiles, crontabs, systemd units, infrastructure code.
- Spring `@Component`, `@Bean`, `@Scheduled` and `@EventListener`, service
  loaders.

## 3. Callers outside the repo

Public routes and endpoints, webhooks from third parties, links in emails and
notifications, files served as-is, a library's exported API, other services,
mobile or desktop clients that update late. If something outside could call
it and you cannot see every caller, code alone cannot prove it unused.

## 4. Runtime evidence

Use what exists: access logs, job histories, metrics, flag values in
production (not the local default), coverage from the full test suite. The
window must cover the slowest cycle the code runs on: 30 days of logs say
nothing about a year-end job.

## 5. Why it was added

```bash
NAME='<candidate name>'
FILE='<candidate file>'
git log --follow --format='%h %ad %s' --date=short -- "$FILE"
git log -S "$NAME" --format='%h %ad %s' --date=short
```

Read the commit that added it and anything it links to. Code added on purpose
(an incident fix, a migration shim) stays until that reason is gone.

## 6. A fresh-context defence

Before deciding, hand this brief, without your findings, to a subagent or a
second session, and wait for it:

```text
In the repository at <repo root>, find any evidence that <candidate> is still
used or still needed: imports and calls, its name as a string, folder scans
that would load it, config, scripts, CI, framework wiring, routes or files
something outside the repo could call, links in emails, docs, why git history
says it was added, and any production evidence. Do not decide whether it is
dead. Give each piece of evidence as file:line, a command with its output, or a
commit hash. If you find none, say so and list where you looked.
```

## Verdict

- **Unused:** no caller, no other way in, nothing outside can reach it (or
  runtime evidence covers its full cycle), the history explains why it is
  left over, and the defence found nothing. Delete it with only its own tests,
  fixtures and registrations, one commit per candidate.
- **Used:** a check found a real use or a live reason. Name it. A use with a
  known end (a migration window) is listed under **Keeps** with a dated
  removal note to add, such as
  `// Remove after 2027-03-01: v1 clients still call this.` Outside a check,
  add the note in its own commit.
- **Not proven:** nothing uses it in the code, but a check could not be
  finished. Keep it and add a tombstone: one dated log line in the repo's
  language that fires if the path runs, such as
  `log.warn("[tombstone 2026-12-04] legacy feed route still called")`. The
  tombstone adds log output, so it ships in its own commit, outside the
  cleanup. Delete the code once it stays silent for the full cycle.
