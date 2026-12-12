"""Real benchmark /proc parser and worker error propagation regressions.

Only /proc read_text is adapted for parser inputs. The worker negative control
runs a fresh interpreter and executes the actual sampler thread and main path;
its functions are not replaced by a stand-in collector.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/optimization"))
import benchmark

GOOD = "Name:\tpython3\nGroups:\t65534\nVmRSS:\t123 kB\nVmHWM:\t456 kB\nThreads:\t2\n"
PSS = "Rss: 123 kB\nPss:\t99 kB\n"


class ResourceParserTests(unittest.TestCase):
  def sample(self, status, include_pss=True, pss=PSS):
    def read(path, *args, **kwargs):
      if path.as_posix() == "/proc/self/status":
        return status
      if path.as_posix() == "/proc/self/smaps_rollup":
        if isinstance(pss, BaseException):
          raise pss
        return pss
      raise AssertionError(f"unexpected parser read: {path}")
    with patch.object(benchmark.sys, "platform", "linux"), patch.object(benchmark.Path, "read_text", read):
      return benchmark.proc_sample(include_pss=include_pss)

  def test_real_parser_normal_resources(self):
    self.assertEqual(self.sample(GOOD), {"rss_bytes": 123 * 1024, "pss_bytes": 99 * 1024,
                                         "hwm_bytes": 456 * 1024, "threads": 2})

  def test_empty_groups_and_other_unrelated_empty_fields(self):
    for suffix in ("", "NSpgid:\t\nMems_allowed_list:\nUnknownFutureField:\t\n", "NoColonField\n"):
      status = GOOD.replace("Groups:\t65534", "Groups:\t") + suffix
      for include_pss in (False, True):
        with self.subTest(suffix=suffix, include_pss=include_pss):
          sample = self.sample(status, include_pss)
          self.assertEqual(sample["rss_bytes"], 123 * 1024)
          self.assertEqual(sample["hwm_bytes"], 456 * 1024)
          self.assertEqual(sample["threads"], 2)
          self.assertEqual(sample["pss_bytes"], 99 * 1024 if include_pss else "unknown")

  def test_required_missing_and_empty_fields_fail_visibly(self):
    for field in ("VmRSS", "VmHWM", "Threads"):
      lines = GOOD.splitlines(keepends=True)
      line = next(item for item in lines if item.startswith(field + ":"))
      for status in (GOOD.replace(line, ""), GOOD.replace(line, field + ":\t\n")):
        with self.subTest(field=field, status=status):
          with self.assertRaisesRegex(ValueError, field):
            self.sample(status)

  def test_illegal_units_numbers_and_duplicates_are_not_zero_samples(self):
    for field in ("VmRSS", "VmHWM", "Threads"):
      original = next(line for line in GOOD.splitlines(keepends=True) if line.startswith(field + ":"))
      invalid = ["bad", "-1", "+1", "1.5", "١٢٣", "123 MB", "123 kB extra"]
      invalid += ["123", ""] if field != "Threads" else ["0", "2 kB"]
      for value in invalid:
        with self.subTest(field=field, value=value):
          with self.assertRaisesRegex(ValueError, field):
            self.sample(GOOD.replace(original, field + ":\t" + value + "\n"))
      with self.assertRaisesRegex(ValueError, field):
        self.sample(GOOD + original)

  def test_explicit_zero_memory_is_not_a_missing_field(self):
    status = GOOD.replace("123 kB", "0 kB").replace("456 kB", "0 kB")
    sample = self.sample(status)
    self.assertEqual(sample["rss_bytes"], 0)
    self.assertEqual(sample["hwm_bytes"], 0)

  def test_unavailable_pss_preserves_unknown_semantics(self):
    self.assertEqual(self.sample(GOOD, pss=PermissionError("isolated PSS denied"))["pss_bytes"], "unknown")
    self.assertEqual(self.sample(GOOD, pss="Rss: 123 kB\n")["pss_bytes"], "unknown")

  def test_status_read_error_does_not_become_low_memory(self):
    with patch.object(benchmark.sys, "platform", "linux"), patch.object(benchmark.Path, "read_text", side_effect=OSError("injected status failure")):
      with self.assertRaisesRegex(OSError, "injected status failure"):
        benchmark.proc_sample()

  def test_live_linux_without_supplementary_groups(self):
    if sys.platform != "linux":
      self.skipTest("live /proc requires Linux; deterministic real-parser tests still run")
    import os
    sample = benchmark.proc_sample()
    self.assertGreater(sample["rss_bytes"], 0)
    self.assertGreater(sample["hwm_bytes"], 0)
    self.assertGreater(sample["threads"], 0)
    if os.environ.get("OPENPILOT_PREFIX") == "t5-only":
      self.assertEqual(os.getuid(), 65534)
      self.assertEqual(os.getgid(), 65534)
      self.assertEqual(os.getgroups(), [])
      groups = next(line.partition(":")[2] for line in Path("/proc/self/status").read_text().splitlines()
                    if line.startswith("Groups:"))
      self.assertEqual(groups.strip(), "")

  def test_background_parser_failure_invalidates_actual_worker_result(self):
    fixture = json.loads((ROOT / "tools/optimization/fixtures/runtime-inputs.json").read_text())
    sources = {name: (ROOT / name).read_text(encoding="utf-8") for name in benchmark.PATHS}
    with tempfile.TemporaryDirectory(prefix="q8b-sampler-negative-") as directory:
      request = Path(directory) / "request.json"
      request.write_text(json.dumps({"inputs": fixture, "sources": sources, "events": 1}), encoding="utf-8")
      # Fresh child avoids leaking benchmark's audit hook into the test process.
      # A normal main-thread final sample would succeed. Only a real sampler
      # thread read is malformed, so nonzero exit proves failure propagation.
      script = r'''
import sys
from pathlib import Path
import threading
sys.path.insert(0, sys.argv[1])
import benchmark
real_read = benchmark.Path.read_text
def read(path, *args, **kwargs):
    if path.as_posix() == "/proc/self/status":
        if threading.current_thread().name == "offline-metric-sampler":
            return "Name:\tpython3\nGroups:\t\nVmRSS:\t\nVmHWM:\t456 kB\nThreads:\t2\n"
        return "Name:\tpython3\nGroups:\t\nVmRSS:\t123 kB\nVmHWM:\t456 kB\nThreads:\t2\n"
    if path.as_posix() == "/proc/self/smaps_rollup":
        return "Pss:\t99 kB\n"
    if path.as_posix() == "/proc/cpuinfo":
        return "model name: offline regression adapter\n"
    if path.as_posix() == "/proc/meminfo":
        return "MemTotal: 1024 kB\n"
    return real_read(path, *args, **kwargs)
benchmark.Path.read_text = read
benchmark.sys.platform = "linux"
benchmark.worker(Path(sys.argv[2]))
'''
      result = subprocess.run([sys.executable, "-B", "-c", script, str(ROOT / "tools/optimization"), str(request)],
                              cwd=ROOT, capture_output=True, text=True, timeout=30)
    self.assertNotEqual(result.returncode, 0)
    self.assertEqual(result.stdout, "")
    self.assertIn("invalid required /proc/self/status field VmRSS", result.stderr)
    self.assertIn("resource sampler failed; benchmark result is invalid", result.stderr)
    self.assertNotIn('"resource_samples"', result.stdout)


if __name__ == "__main__":
  unittest.main()
