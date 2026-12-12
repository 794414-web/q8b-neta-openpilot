# t5 independent evidence tools

These scripts belong to the independent verification task. They do not modify
production implementation or the original S/P/F evidence. All execution tests
require the no-device Linux namespace/chroot documented in the
[verification report](<../../../docs/optimization/verification.md>).

- [run_isolated.py](<run_isolated.py>) snapshots the exact Git baseline plus raw
  candidate changes, checks 122 assets/30 preserved files, copies private test
  dependencies, runs the reviewed safety build in a NEW clone, and runs function
  tests with private Params/HOME/cache/message adapters. The first original
  benchmark worker returned **1**, retained as V-T3-001. Do not treat the parent
  native runner's exit 0 as the original safety suite passing; command exits
  inside each native JSON remain authoritative.
- [run_micro.py](<run_micro.py>) collects the independent supplementary 30 pairs.
  It uses its own selected-field `/proc` parser on both sides. It is **not** a
  production/benchmark implementation fix and does not clear V-T3-001.
- [probe_timeouts.py](<probe_timeouts.py>) re-enters the prior isolated snapshot in
  a NEW namespace and exercises real methods with fake socket leaves; output
  records actual timeout, stale-input and bitmap behavior.
- [test_independent.py](<test_independent.py>) adds Linux temporary-file,
  permission/symlink/FD/concurrency, full HTML/CSP and real model consumer tests.
  The baseline model negative control demonstrates the original path handoff
  defect; fake pickle leaves never deserialize release assets.
- [summarize_independent.py](<summarize_independent.py>) checks every raw micro
  array/count/SHA and recomputes paired summaries, exact baseline Python AST and
  frozen storage denominators. The first t5 static scope mistake is preserved in
  a separate JSON with its correction, not silently removed.
- [render_report.py](<render_report.py>) renders the report from the independent
  JSON; it does not run tests or change another team's artifacts.
- [validate_final.py](<validate_final.py>) is a read-only terminal verification
  of source/evidence/report bindings and records the required `git diff --check`.

The completed runs use distinct evidence directories:

| Run | Result |
| --- | --- |
| [t5a](<evidence/run-20261212-t5a/namespace-command.json>) | Tests/build diagnostics and fake schedule complete; original benchmark worker failed with empty `Groups:` IndexError. |
| [t5b](<evidence/run-20261212-t5b-micro/namespace-command.json>) | Independent supplementary 30 pairs complete. |
| [t5c](<evidence/run-20261212-t5c-boundaries/command.json>) | Additional timeout and bitmap probes complete. |

Each output directory must be new. Never invoke an existing collector at its
shared default output path in the original repository. Set `REPO`, `PRIVATE_DEPS`
and new `NEW_T5A/B/C` paths explicitly. All original argv/cwd/environment and
nonzero exits are retained in the linked results. No fresh aarch64 install,
full-system W5, vehicle result, target attainment or release approval is claimed.

The JSON payload/addition byte count is a named census-time snapshot. Later t5
report/validation evidence adds files, so this number is not a final package or
installation size. All additions and test tooling remain visible in source/disk
views; they are never claimed as business logic savings.
