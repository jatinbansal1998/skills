# Finding slow tests

Last verified: 2026-12-29

Rank by measured time before changing anything.

```bash
pytest --durations=20 --durations-min=0.1      # lists setup and teardown apart from the test
go test -json ./... | jq -r 'select(.Action == "pass" and .Test) | [.Elapsed, .Package, .Test] | @tsv' | sort -rn | head -20
```

Most other runners write JUnit XML: Maven in `target/surefire-reports/`, Gradle
in `build/test-results/test/`, others behind a reporter flag. Rank any of them:

```bash
python3 -I - 20 target/surefire-reports/*.xml <<'EOF'
import sys, xml.etree.ElementTree as ET
cases = [case for path in sys.argv[2:] for case in ET.parse(path).iter("testcase")]
for case in sorted(cases, key=lambda c: -float(c.get("time") or 0))[:int(sys.argv[1])]:
    print(case.get("time"), case.get("classname"), case.get("name"))
EOF
```

If the test times add up to much less than the whole run, the time is in
start-up, which these lists miss. Count what gets started: app contexts,
containers, browsers, compiles.

- One shared instance with isolated state (a schema, a browser context, a temp
  directory) replaces one instance per test.
- Spring reuses an app context only for identical test configuration; each
  different set of bean overrides, profiles or properties starts another. Log
  `org.springframework.test.context.cache` at `DEBUG` to count them.

Then fix in this order: shared start-up, sleeps and timeouts, the slowest tests,
parallel workers. Run the suite in a different order after sharing or
parallelising: tests that leaned on each other fail then.
