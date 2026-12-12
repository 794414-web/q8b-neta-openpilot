#!/usr/bin/env python3
"""Run the repaired original benchmark in a NEW t5-equivalent private chroot.

This runner never replaces benchmark.proc_sample/worker. It snapshots historical
files, clones the source, runs the original CLI as uid/gid65534 with no groups in
mount/network/PID namespaces, and copies only NEW results to its exclusive out.
No manager, device chain, network service or model load is started.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time

BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
OLD_TOOL_SHA = "5698d9a526a6512adb1f02ecba0f5a008926a1fd5d1c54d37a86d99cfbbc972c"
INPUT_SHA = "d47abc4b5659a50f90879bc30773dac9d9bed354e1c98d76aedd84d9ef31153c"
OWN = Path("tools/optimization")
PRODUCTION = ("selfdrive/carrot/amap_navi.py", "selfdrive/carrot/blindspot_radar_lib.py",
              "selfdrive/carrot/carrot_serv.py", "selfdrive/carrot/cfif.py", "selfdrive/modeld/modeld.py")
ADDITIONS = ("benchmark.py", "runtime_harness.py", "characterize_load.py", "make_runtime_inputs.py",
             "run_runtime_repair.py")


def sha(path):
  digest = hashlib.sha256()
  with Path(path).open("rb") as stream:
    for block in iter(lambda: stream.read(1024 * 1024), b""):
      digest.update(block)
  return digest.hexdigest()


def raw_sha(raw):
  return hashlib.sha256(raw).hexdigest()


def dump(path, value):
  path = Path(path)
  path.parent.mkdir(parents=True, exist_ok=True)
  path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def command(argv, cwd=None, timeout=1200):
  started = time.time_ns()
  try:
    result = subprocess.run(list(map(str, argv)), cwd=cwd, capture_output=True,
                            text=True, errors="replace", timeout=timeout)
    return {"argv": list(map(str, argv)), "cwd": str(cwd), "exit_code": result.returncode,
            "started_ns": started, "duration_seconds": (time.time_ns() - started) / 1e9,
            "stdout": result.stdout, "stderr": result.stderr}
  except subprocess.TimeoutExpired as error:
    text = lambda value: value.decode(errors="replace") if isinstance(value, bytes) else value or ""
    return {"argv": list(map(str, argv)), "cwd": str(cwd), "exit_code": 124,
            "started_ns": started, "duration_seconds": (time.time_ns() - started) / 1e9,
            "stdout": text(error.stdout), "stderr": text(error.stderr), "timeout": True}


def checked(argv, cwd=None):
  result = command(argv, cwd)
  if result["exit_code"]:
    raise RuntimeError(json.dumps(result))
  return result["stdout"]


def rows_for(root, names):
  rows = []
  for name in sorted(set(names)):
    path = root / name
    if path.is_symlink():
      raw = os.readlink(path).encode()
      rows.append({"path": name, "kind": "symlink", "bytes": len(raw), "sha256": raw_sha(raw)})
    elif path.is_file():
      rows.append({"path": name, "kind": "file", "bytes": path.stat().st_size, "sha256": sha(path)})
    else:
      raise RuntimeError(f"preserved file missing: {name}")
  return rows


def historical_names(root, out):
  # Freeze the prior reports, all original/supplemental/failure evidence and
  # untouched production/asset bytes. Only THIS new output is excluded, so an
  # earlier failed repair directory remains immutable input to a later attempt.
  output_prefix = out.relative_to(root).as_posix() + "/"
  names = []
  for prefix in ("docs/optimization", "tools/optimization/evidence", "tools/optimization/independent_tests",
                 "opendbc_repo/opendbc/safety/tests/optimization"):
    for path in (root / prefix).rglob("*"):
      rel = path.relative_to(root).as_posix()
      if "__pycache__" in path.parts or rel.startswith(output_prefix):
        continue
      if rel == "docs/optimization/runtime-repair-results.md":
        continue
      if path.is_file() or path.is_symlink():
        names.append(rel)
  for path in (root / OWN).glob("*.py"):
    if path.name not in {"benchmark.py", "run_runtime_repair.py"}:
      names.append(path.relative_to(root).as_posix())
  names += checked(["git", "-C", root, "ls-tree", "-rz", "--name-only", BASE]).split("\0")[:-1]
  for name in ("assets.json", "untracked-preserved.json"):
    records = json.loads((root / "docs/optimization/evidence/baseline" / name).read_text())
    names += [record["path"] for record in records]
  return sorted(set(names))


def recover_old_tool(root):
  # A previous repair snapshot is a durable byte carrier. On the first attempt
  # only, read t5's retained private source copy; never edit that copy.
  preserved = root / OWN / "evidence/repair-round-2/preservation-before.json"
  if preserved.is_file():
    record = json.loads(preserved.read_text())["original_tool"]
    raw = base64.b64decode(record["original_tool_bytes_base64"], validate=True)
    origin = preserved
  else:
    identity = json.loads((root / OWN / "independent_tests/evidence/run-20261212-t5b-micro/identity.json").read_text())
    origin = Path(identity["scratch"]) / "root/work/source/tools/optimization/benchmark.py"
    raw = origin.read_bytes()
  if raw_sha(raw) != OLD_TOOL_SHA:
    raise RuntimeError("preserved original benchmark SHA mismatch")
  encoded = base64.b64encode(raw).decode("ascii")
  if base64.b64decode(encoded, validate=True) != raw:
    raise AssertionError("original tool JSON encoding is not byte exact")
  return {"original_path": "tools/optimization/benchmark.py", "recovered_from": str(origin),
          "bytes": len(raw), "sha256": OLD_TOOL_SHA, "original_tool_bytes_base64": encoded}


def prepare(original, out):
  out.mkdir(parents=True, exist_ok=False)
  old = recover_old_tool(original)
  names = historical_names(original, out)
  before = rows_for(original, names)
  dump(out / "preservation-before.json", {"captured_at_utc": datetime.now(timezone.utc).isoformat(),
       "original_tool": old, "files": before, "file_count": len(before),
       "set_sha256": raw_sha(json.dumps(before, sort_keys=True, separators=(",", ":")).encode())})
  scratch = Path(tempfile.mkdtemp(prefix="q8b-t11-original-", dir="/var/tmp"))
  source = scratch / "root/work/source"
  source.parent.mkdir(parents=True)
  clone = command(["git", "clone", "--no-local", "--no-checkout", original, source])
  if clone["exit_code"]:
    raise RuntimeError(json.dumps(clone))
  checkout = command(["git", "-C", source, "-c", "core.symlinks=true", "checkout", "--detach", BASE])
  if checkout["exit_code"]:
    raise RuntimeError(json.dumps(checkout))
  changed = checked(["git", "-C", original, "diff", "--name-only", "-z", BASE]).split("\0")[:-1]
  for name in changed:
    path = original / name
    if not path.is_file() or path.is_symlink():
      raise RuntimeError(f"unexpected candidate deletion/link: {name}")
    shutil.copyfile(path, source / name)
  additions = [OWN / name for name in ADDITIONS]
  additions += [OWN / "fixtures/runtime-inputs.json", Path("docs/optimization/evidence/baseline/source-metrics.json")]
  additions += [path.relative_to(original) for path in (original / "selfdrive/carrot/tests").glob("test_*.py")]
  for rel in additions:
    (source / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(original / rel, source / rel)
  prior = json.loads((original / "docs/optimization/runtime-results.json").read_text())
  sys.path.insert(0, str(source / OWN))
  from runtime_harness import Source
  sources = {}
  for label, ref in (("baseline", BASE), ("candidate", None)):
    seam = Source(source, ref)
    sources[label] = {name: raw_sha(seam.read(name)) for name in PRODUCTION}
  fixture = source / OWN / "fixtures/runtime-inputs.json"
  if sources != prior["source_hashes"] or sha(fixture) != INPUT_SHA:
    raise RuntimeError("fixed source/input changed since the reviewed original A/B")
  identity = {"scratch": str(scratch), "isolated_source": str(source), "baseline": BASE,
              "candidate_head": checked(["git", "-C", original, "rev-parse", "HEAD"]).strip(),
              "candidate_diff_sha256": raw_sha(checked(["git", "-C", original, "diff", "--binary", BASE]).encode()),
              "source_hashes": sources, "input_sha256": sha(fixture), "events_per_metric_per_run": 10080,
              "pairs": 30, "warmup_calls": 1000, "seed": 339,
              "tool_hashes": {str(rel): sha(source / rel) for rel in additions if rel.suffix == ".py"},
              "source_copy_commands": [clone, checkout], "collector_replacement": False}
  dump(out / "identity.json", identity)
  return scratch, source, before


def namespace(root):
  root = Path(root).resolve()
  checked(["mount", "--make-rprivate", "/"])
  (root / "usr").mkdir()
  checked(["mount", "--bind", "/usr", root / "usr"])
  checked(["mount", "-o", "remount,bind,ro", root / "usr"])
  for name in ("bin", "sbin", "lib", "lib64"):
    (root / name).symlink_to("usr/" + name)
  (root / "proc").mkdir()
  checked(["mount", "-t", "proc", "proc", root / "proc"])
  (root / "dev").mkdir()
  for name, minor in (("null", 3), ("zero", 5), ("random", 8), ("urandom", 9)):
    os.mknod(root / "dev" / name, stat.S_IFCHR | 0o666, os.makedev(1, minor))
    (root / "dev" / name).chmod(0o666)
  (root / "etc").mkdir()
  shutil.copyfile("/etc/ld.so.cache", root / "etc/ld.so.cache")
  for name in ("tmp", "home", "private", "dev/shm"):
    (root / name).mkdir(mode=0o777)
    (root / name).chmod(0o777)
  for name in ("params", "logs", "cache"):
    (root / "private" / name).mkdir(mode=0o777)
    (root / "private" / name).chmod(0o777)
  for path in (root / "work", *(root / "work").rglob("*")):
    if not path.is_symlink():
      os.chown(path, 65534, 65534)
  os.chroot(root)
  os.chdir("/work/source")
  os.setgroups([])
  os.setgid(65534)
  os.setuid(65534)
  env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/home/t5", "LC_ALL": "C.UTF-8",
         "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "TMPDIR": "/tmp",
         "LOG_ROOT": "/private/logs", "PARAMS_ROOT": "/private/params", "CFIF_PARAM_DIR": "/private/params",
         "XDG_CACHE_HOME": "/private/cache", "COMMA_CACHE": "/private/cache", "OPENPILOT_PREFIX": "t5-only",
         "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": "/work/source"}
  os.execve("/usr/bin/python3", ["python3", str(Path("/work/source") / OWN / "run_runtime_repair.py"), "--inside"], env)


def validate_result(source, result):
  if result["mode"] != "micro" or result["paired_run_count"] != 30 or len(result["runs"]) != 60:
    raise AssertionError("not all 30 original CLI pairs completed")
  if result["input_sha256"] != INPUT_SHA or result["seed"] != 339 or result["event_count_per_metric_per_round"] != 10080:
    raise AssertionError("fixed input/denominator changed")
  checked_raw = []
  for index, run in enumerate(result["runs"]):
    pair, position = divmod(index, 2)
    expected_order = ("baseline", "candidate") if pair % 2 == 0 else ("candidate", "baseline")
    if run["round"] != pair or run["side"] != expected_order[position]:
      raise AssertionError("A-B/B-A order changed")
    if run["command"]["exit_code"] != 0 or run["command"]["stderr"]:
      raise AssertionError("worker exit or diagnostics are not clean")
    if run["source_hashes"] != result["source_hashes"][run["side"]]:
      raise AssertionError("worker source hash mismatch")
    if not run["resource_samples"] or run["residual_threads"] != 1:
      raise AssertionError("missing samples or sampler did not terminate")
    for sample in [*run["resource_samples"], run["final_process"]]:
      for key in ("rss_bytes", "hwm_bytes", "threads"):
        if type(sample[key]) is not int or sample[key] <= 0:
          raise AssertionError(f"invalid resource field: {key}")
    if not any(type(sample["pss_bytes"]) is int for sample in run["resource_samples"]):
      raise AssertionError("no actual PSS collected under isolation")
    artifact = source / run["raw_latency_artifact"]["path"]
    if sha(artifact) != run["raw_latency_artifact"]["sha256"]:
      raise AssertionError("raw latency hash mismatch")
    with gzip.open(artifact, "rt", encoding="utf-8") as stream:
      raw = json.load(stream)
    if set(raw) != set(run["workloads"]):
      raise AssertionError("workload set mismatch")
    for name, stamps in raw.items():
      metric = run["workloads"][name]
      if len(stamps) != 10080 or metric["accepted"] != 10080 or metric["processed"] != 10080 or metric["failed"] or metric["dropped"]:
        raise AssertionError("event loss or denominator mismatch")
    checked_raw.append({"path": run["raw_latency_artifact"]["path"], "sha256": sha(artifact),
                        "workloads": len(raw), "samples_per_workload": 10080,
                        "resource_samples": len(run["resource_samples"]), "side": run["side"], "round": pair})
  return {"raw_files": checked_raw, "raw_file_count": len(checked_raw), "samples_per_metric_per_side": 302400,
          "source_hashes": result["source_hashes"], "tool_hashes": result["tool_hashes"],
          "input_sha256": result["input_sha256"], "collector_replacement": False,
          "all_workers_returned_valid_json_and_resources": True, "behavior_equal": result["behavior_equal"],
          "comparison": result["comparison"], "classification": "local synthetic only; W5/global targets unchanged"}


def inside():
  source, out = Path("/work/source"), Path("/work/output")
  out.mkdir(exist_ok=False)
  isolation = {"uid": os.getuid(), "gid": os.getgid(), "groups": os.getgroups(), "uname": list(os.uname()),
               "status": Path("/proc/self/status").read_text(), "network": Path("/proc/net/dev").read_text(),
               "mounts": Path("/proc/mounts").read_text(), "devices": sorted(p.name for p in Path("/dev").iterdir()),
               "absent_paths": {p: not Path(p).exists() for p in ("/sys", "/data", "/mnt", "/root")},
               "private_env": {key: os.environ.get(key) for key in ("HOME", "PARAMS_ROOT", "CFIF_PARAM_DIR", "LOG_ROOT", "OPENPILOT_PREFIX", "XDG_CACHE_HOME")}}
  dump(out / "isolation.json", isolation)
  if isolation["uid"] != 65534 or isolation["gid"] != 65534 or isolation["groups"]:
    raise AssertionError("isolation identity mismatch")
  regression = command(["python3", "-B", "-m", "unittest", "discover", "-s", "selfdrive/carrot/tests", "-p", "test_*.py"], source)
  dump(out / "regression-command.json", regression)
  if regression["exit_code"]:
    raise RuntimeError("real-parser/worker regressions failed")
  measured = command(["python3", "tools/optimization/benchmark.py", "--baseline-ref", BASE,
                      "--candidate-root", ".", "--output", "docs/optimization/runtime-results.json"], source)
  dump(out / "benchmark-command.json", measured)
  if measured["exit_code"]:
    raise RuntimeError("repaired original CLI failed")
  result_file = source / "docs/optimization/runtime-results.json"
  result = json.loads(result_file.read_text())
  validation = validate_result(source, result)
  dump(out / "validation.json", validation)
  shutil.copyfile(result_file, out / "runtime-results.json")
  shutil.copytree(source / OWN / "evidence/candidate", out / "artifacts")


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--source", type=Path)
  parser.add_argument("--out", type=Path)
  parser.add_argument("--namespace", type=Path)
  parser.add_argument("--inside", action="store_true")
  args = parser.parse_args()
  if args.namespace:
    return namespace(args.namespace)
  if args.inside:
    return inside()
  original, out = args.source.resolve(), args.out.resolve()
  if out.exists():
    raise SystemExit("new exclusive evidence directory required; refusing any overwrite")
  if not sys.platform.startswith("linux") or os.getuid() != 0:
    raise SystemExit("Linux root namespace/chroot privilege required; no fallback to weaker isolation")
  scratch, source, before = prepare(original, out)
  result = command(["unshare", "--mount", "--net", "--pid", "--fork", "python3",
                    source / OWN / "run_runtime_repair.py", "--namespace", scratch / "root"])
  dump(out / "namespace-command.json", result)
  child = scratch / "root/work/output"
  if child.exists():
    shutil.copytree(child, out / "linux")
  after = rows_for(original, [row["path"] for row in before])
  equal = before == after
  dump(out / "preservation-after.json", {"files": after, "file_count": len(after), "unchanged": equal,
       "set_sha256": raw_sha(json.dumps(after, sort_keys=True, separators=(",", ":")).encode())})
  verification = {"exit_code": result["exit_code"] if equal else 1, "historical_bytes_unchanged": equal,
                  "namespace_command_sha256": sha(out / "namespace-command.json"),
                  "identity_sha256": sha(out / "identity.json"), "scratch": str(scratch),
                  "collector_replacement": False}
  dump(out / "verification-command.json", verification)
  print(json.dumps({"output": str(out), **verification}))
  return verification["exit_code"]


if __name__ == "__main__":
  raise SystemExit(main())
