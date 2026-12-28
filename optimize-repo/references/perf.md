# Finding the bottleneck

Last verified: 2026-12-29

## Rules

- Time the real command on real input, several runs, first run apart (cold
  caches). Record the spread: a gain smaller than the spread is not a gain.
- Split the time first: working (CPU) or waiting (disk, network, locks, sleep,
  child processes)? A CPU profile does not show waiting. In `time` output,
  `real` far above `user` + `sys` means waiting.
- Look for repeated work before slow work: a query, process or file read per
  item, the same parse twice, results nobody uses.
- Profile a build like the one users run: release flags, production config.
- Compare the output as well as the time after a change.

## Commands

```bash
# Any program
time <command>
perf stat -r 10 <command>                      # Linux: mean and spread over 10 runs
strace -f -c -w <command>                      # Linux: wall time per system call, so waiting shows

# Java
java -XX:StartFlightRecording=filename=/tmp/app.jfr -jar app.jar
jfr view hot-methods /tmp/app.jfr              # `jfr help view` lists the others: GC, locks, socket reads

# Python
uvx py-spy record -o /tmp/profile.svg -- python3 app.py   # flame graph; add --idle to include waiting
python3 -X importtime -c 'import <package>' 2>&1 | sort -t'|' -k2 -n | tail -20   # slow start-up

# Node.js
node --cpu-prof --cpu-prof-dir=/tmp app.js     # open the .cpuprofile in Chrome DevTools, Performance tab

# Go
go test -run '^$' -bench . -cpuprofile /tmp/cpu.out . && go tool pprof -top /tmp/cpu.out

# Rust
cargo build --release --timings                # which crates make the build slow

# Gradle
./gradlew build --profile                      # report under build/reports/profile/
```

```sql
EXPLAIN (ANALYZE, BUFFERS) SELECT ...;  -- PostgreSQL; ANALYZE runs the statement, so never on a write
```

## Skills that go deeper

Use `rust-best-practices` for Rust and `modern-web-guidance` for web pages
(loading, layout shift, slow input). If one is missing, ask the user to install
it; never install it yourself:

```bash
npx skills add apollographql/skills -g -s rust-best-practices
npx skills add GoogleChrome/modern-web-guidance -g
```
