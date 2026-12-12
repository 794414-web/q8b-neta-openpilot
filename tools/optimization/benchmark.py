#!/usr/bin/env python3
"""Exact-ref/candidate synthetic A/B microbench; no project imports or services.

Default is 30 paired micro runs, not the 7 x 1200 s paced/full-system protocol.
Linux workers execute actual selected function bodies with in-memory adapters.
A Windows orchestrator uses the existing WSL Python when available; otherwise
PSS and Linux-only metrics remain unknown. Raw per-event latencies are retained.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import tokenize
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runtime_harness import AMAP, BASELINE, RADAR, SERV, Source, amap, characterize, cfif, model_resolver, radar, sha256, tbt

PATHS = (AMAP, RADAR, SERV, "selfdrive/carrot/cfif.py", "selfdrive/modeld/modeld.py")
UNKNOWN = "unknown"


def read_json(path):
  return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, value):
  path = Path(path)
  path.parent.mkdir(parents=True, exist_ok=True)
  path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def percentile(values, q):
  ordered = sorted(values)
  return ordered[max(0, math.ceil(q * len(ordered)) - 1)] if ordered else None


def describe(values):
  return {"median": statistics.median(values), "p95": percentile(values, .95),
          "p99": percentile(values, .99), "max": max(values), "min": min(values),
          "cv": statistics.pstdev(values) / statistics.mean(values) if statistics.mean(values) else 0}


def parse_proc_status(text):
  """Parse only required resources; unrelated fields such as Groups may be empty.

  Linux reports memory in kB and thread count without a unit. Missing, duplicate
  or malformed required fields invalidate this sample; they are never filled
  with zero. An explicit zero memory value is distinct from a missing field.
  """
  units = {"VmRSS": "kB", "VmHWM": "kB", "Threads": None}
  fields = {}
  for line in text.splitlines():
    key, separator, value = line.partition(":")
    if not separator or key not in units:
      continue
    tokens = value.split()
    unit = units[key]
    valid = len(tokens) == (2 if unit else 1)
    valid = valid and tokens[0].isascii() and tokens[0].isdecimal()
    valid = valid and (unit is None or tokens[1] == unit)
    if not valid or key in fields:
      raise ValueError(f"invalid required /proc/self/status field {key}: {value!r}")
    fields[key] = int(tokens[0])
    if key == "Threads" and fields[key] < 1:
      raise ValueError("invalid required /proc/self/status field Threads: must be positive")
  missing = units.keys() - fields.keys()
  if missing:
    raise ValueError(f"missing required /proc/self/status fields: {', '.join(sorted(missing))}")
  return fields


def proc_sample(include_pss=True):
  if sys.platform != "linux":
    return {"rss_bytes": UNKNOWN, "pss_bytes": UNKNOWN, "hwm_bytes": UNKNOWN,
            "threads": threading.active_count(), "thread_count_method": "Python threads only"}
  status = parse_proc_status(Path("/proc/self/status").read_text())
  pss = UNKNOWN
  try:
    if include_pss:
      for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
        if line.startswith("Pss:"):
          pss = int(line.split()[1]) * 1024
  except OSError:
    pass
  return {"rss_bytes": int(status["VmRSS"]) * 1024, "pss_bytes": pss,
          "hwm_bytes": int(status["VmHWM"]) * 1024, "threads": int(status["Threads"])}


def environment():
  result = {"platform": platform.platform(), "machine": platform.machine(), "python": sys.version,
            "executable": sys.executable, "logical_cpus": os.cpu_count(),
            "clock": vars(time.get_clock_info("perf_counter")), "dependencies": "stdlib only",
            "gpu_driver": "not used; unknown", "compiler_flags": "interpreter build only; unknown",
            "temperature": UNKNOWN, "governor": UNKNOWN, "frequency_khz": UNKNOWN,
            "container_image_digest": UNKNOWN, "cold_cache": "not controlled; fresh process, hot code/cache",
            "affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else UNKNOWN}
  if sys.platform == "linux":
    result["cpuinfo"] = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")), UNKNOWN)
    result["memory_total"] = Path("/proc/meminfo").read_text().splitlines()[0]
    for name, path in (("temperature", "/sys/class/thermal/thermal_zone0/temp"),
                       ("governor", "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
                       ("frequency_khz", "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")):
      try:
        result[name] = Path(path).read_text().strip()
      except OSError:
        pass
  return result


def worker(request_file):
  request = read_json(request_file)
  inputs = request["inputs"]
  # Only literal source strings are read from the request; no import from the
  # repository, HOME, message namespace, device path or parameter fallback.
  with tempfile.TemporaryDirectory(prefix="q8b-runtime-isolated-") as directory:
    source = Source(directory)
    source._raw = {name: text.encode("utf-8") for name, text in request["sources"].items()}
    source.hashes = {name: sha256(raw) for name, raw in source._raw.items()}
    bs, _ = radar(source)
    app, ns = amap(source)
    ns["print"] = lambda *a, **kw: None
    nav = tbt(source)
    nav.nTBTDist, nav.nTBTDistNext, nav.xDistToTurn, nav.xDistToTurnNext = 100, 200, -1, -1
    nav.nTBTTurnType, nav.nTBTTurnTypeNext = 12, 13
    config = cfif(source, directory)
    command = {"cmd": "TURN", "arg": "LEFT_TURN", "index": 11}
    ds16, ds256 = inputs["rows"][50]["distances"], inputs["rows"][55]["distances"]
    points = [SimpleNamespace(**point) for point in inputs["points"][2]]
    jobs = {
      "row_0": lambda: bs._is_row([]), "row_16": lambda: bs._is_row(ds16),
      "row_256": lambda: bs._is_row(ds256), "radar_side_256": lambda: bs._detect_side(points, "left"),
      "app_command": lambda: app._update_command(command, "192.0.2.10"),
      "app_json": app.make_navi_message, "navigation_tbt": nav._update_tbt,
      "cfif_normalize": lambda: config["normalize_value"]("CruiseButtonMode", "1"),
    }
    # Precompute the pure W4 function once; repeated AST parsing/path setup is
    # harness overhead and is deliberately not presented as resolver CPU.
    model_paths = [model_resolver(source, value) for value in (-1, 0, 8)]
    functional = characterize(source, inputs)
    result = {"mode": "micro", "classification": "local synthetic exact function bodies; not full services/W5",
              "source_hashes": source.hashes.copy(), "environment": environment(), "model_resolver_witness": model_paths,
              "behavior_sha256": sha256(json.dumps(functional, sort_keys=True, ensure_ascii=False).encode()),
              "isolation": {"project_imports": False, "network": False, "devices": False, "params": "memory/temp only",
                            "messages": "memory only", "subprocess_in_worker": False}, "workloads": {}}
    # Deny network, subprocess, device/production opens after startup. /proc and
    # readonly system metadata are for the collector; writes stay in private tmp.
    violations = []
    private = str(Path(directory).resolve())
    def audit(event, args):
      denied = event.startswith("socket.") or event in {"subprocess.Popen", "os.system", "os.fork", "os.posix_spawn"}
      if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        path = os.fsdecode(args[0])
        if path.startswith(("/dev/", "/data/", "/home/", "/root/")) and not path.startswith(private + os.sep):
          denied = True
      if denied:
        violations.append(event)
        raise PermissionError(f"isolated benchmark rejected {event}")
    sys.addaudithook(audit)
    stop = threading.Event()
    samples = []
    sample_errors = []
    def sample_loop():
      # This thread owns the append lists. The main thread reads only after
      # join(), so a collection error cannot become a silent missing sample.
      tick = 0
      try:
        while not stop.is_set():
          sample = proc_sample(include_pss=tick % 10 == 0)
          sample["t_ns"] = time.monotonic_ns()
          samples.append(sample)
          tick += 1
          stop.wait(.1)
      except BaseException as error:
        sample_errors.append(error)
        stop.set()
    sampler = threading.Thread(target=sample_loop, name="offline-metric-sampler", daemon=True)
    sampler.start()
    count = request["events"]
    raw = {}
    try:
      for name, fn in [("timer_empty", lambda: None), *jobs.items()]:
        # Identical call-count warmup in both sides; no 60 s warmup is claimed.
        for _ in range(1000):
          fn()
        stamps = []
        cpu0, wall0, times0 = time.process_time_ns(), time.perf_counter_ns(), os.times()
        for _ in range(count):
          start = time.perf_counter_ns()
          fn()
          stamps.append(time.perf_counter_ns() - start)
        cpu1, wall1, times1 = time.process_time_ns(), time.perf_counter_ns(), os.times()
        duration = (wall1 - wall0) / 1e9
        cpu = (cpu1 - cpu0) / 1e9
        result["workloads"][name] = {"accepted": count, "processed": count, "failed": 0, "dropped": 0,
          "latency_ns": describe(stamps), "cpu_seconds": cpu, "cpu_seconds_per_event": cpu / count,
          "user_seconds": times1.user - times0.user, "system_seconds": times1.system - times0.system,
          "wall_seconds": duration, "cpu_percent_one_core": 100 * cpu / duration,
          "throughput_events_per_second": count / duration}
        raw[name] = stamps
    finally:
      stop.set()
      sampler.join(2)
    if sampler.is_alive():
      raise RuntimeError("resource sampler did not stop; benchmark result is invalid")
    if sample_errors:
      raise RuntimeError("resource sampler failed; benchmark result is invalid") from sample_errors[0]
    if not samples:
      raise RuntimeError("resource sampler produced no samples; benchmark result is invalid")
    if violations:
      raise RuntimeError(f"invalid isolated sample: {violations}")
    result["resource_samples"] = samples
    result["final_process"] = proc_sample()
    result["collector"] = {"rss_period_s": .1, "pss_period_s": 1.0,
      "pss_note": "PSS on every tenth RSS sample; unknown on intervening samples",
      "sample_count": len(samples), "max_gap_s": max(((b["t_ns"] - a["t_ns"]) / 1e9 for a, b in zip(samples, samples[1:])), default=None),
      "peak_note": "VmHWM is single-process lifetime peak including setup/fixtures/latency lists; no children",
      "cgroup_memory_peak": UNKNOWN, "cgroup_cpu_stat": UNKNOWN,
      "rusage": UNKNOWN, "tree": "single worker process; sampler is one counted instrumentation thread"}
    result["residual_threads"] = threading.active_count()
    result["raw_latencies_ns"] = raw
    # The only durable worker output is returned over stdout to its parent.
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


def git(root, *args):
  return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True).stdout


def static_metrics(root, base):
  frozen = read_json(root / "docs/optimization/evidence/baseline/source-metrics.json")
  totals = {"all_python": 0, "business_python": 0, "target_python": 0}
  before = {row["path"]: row for row in frozen}
  def count(raw):
    tree = ast.parse(raw)
    docs = {id(node.body[0]) for node in ast.walk(tree) if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)}
    stmt = sum(isinstance(node, ast.stmt) and id(node) not in docs for node in ast.walk(tree))
    tokens = [tok for tok in tokenize.tokenize(io.BytesIO(raw).readline)
              if tok.type not in {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER}]
    return {"ast_statements_excluding_docstrings": stmt, "tokens_including_strings": len(tokens), "bytes": len(raw)}
  for row in frozen:
    number = row.get("ast_statements_excluding_docstrings", 0)
    totals["all_python"] += number
    if row["category"] == "authored_business_candidate":
      totals["business_python"] += number
    if row["target"]:
      totals["target_python"] += number
  changes = []
  paths = git(root, "diff", "--name-only", "--diff-filter=ACDMRT", base, "--").decode().splitlines()
  additions = git(root, "ls-files", "--others", "--exclude-standard", "--", "*.py").decode().splitlines()
  candidate = totals.copy()
  for name in sorted(set(paths + additions)):
    if not name.endswith(".py") or name.startswith("docs/optimization/"):
      continue
    path = root / name
    old = before.get(name)
    new_count = count(path.read_bytes()) if path.exists() else {"ast_statements_excluding_docstrings": 0, "tokens_including_strings": 0, "bytes": 0}
    old_n = old.get("ast_statements_excluding_docstrings", 0) if old else 0
    new_n = new_count["ast_statements_excluding_docstrings"]
    tooling = name.startswith("tools/optimization/")
    test = any(part in {"tests", "test", "fixtures", "examples"} for part in path.parts)
    category = old["category"] if old else "measurement_tool" if tooling else "tests_examples" if test else "authored_business_candidate"
    candidate["all_python"] += new_n - old_n
    if category == "authored_business_candidate":
      candidate["business_python"] += new_n - old_n
    if old and old["target"]:
      candidate["target_python"] += new_n - old_n
    changes.append({"path": name, "category": category, "baseline_ast": old_n,
                    "candidate": new_count, "sha256": sha256(path.read_bytes()) if path.exists() else None})
  return {"metric": "Python AST structural proxy using frozen v1 docstring exclusions",
          "baseline": totals, "candidate": candidate, "changed_and_added_files": changes,
          "whole_language_effective_business_logic": UNKNOWN, "20x_global_status": "unknown; multi-language semantics unavailable",
          "tooling_in_all_source_view": True, "tooling_claimed_as_business_saving": False,
          "baseline_source_metrics_sha256": sha256((root / "docs/optimization/evidence/baseline/source-metrics.json").read_bytes())}


def compare(runs):
  paired = []
  by_workload = {}
  for index in range(len(runs) // 2):
    pair = {run["side"]: run for run in runs[2 * index:2 * index + 2]}
    if set(pair) != {"baseline", "candidate"}:
      raise ValueError("not an A/B pair")
    base, candidate = pair["baseline"], pair["candidate"]
    if base["behavior_sha256"] != candidate["behavior_sha256"]:
      raise ValueError("functional output changed between A/B")
    values = {}
    for name, metric in base["workloads"].items():
      other = candidate["workloads"][name]
      if [metric[k] for k in ("accepted", "processed", "failed", "dropped")] != [other[k] for k in ("accepted", "processed", "failed", "dropped")]:
        raise ValueError("event loss/count mismatch")
      ratio = other["cpu_seconds"] / metric["cpu_seconds"]
      values[name] = {"cpu_ratio": ratio, "p95_ratio": other["latency_ns"]["p95"] / metric["latency_ns"]["p95"],
                      "p99_ratio": other["latency_ns"]["p99"] / metric["latency_ns"]["p99"]}
      by_workload.setdefault(name, []).append(ratio)
    paired.append({"pair": index, "ratios_B_over_A": values})
  summary = {}
  for name, values in by_workload.items():
    rng = random.Random(339)
    bootstrap = [statistics.median(rng.choices(values, k=len(values))) for _ in range(10000)]
    summary[name] = {"cpu_ratio": describe(values), "paired_bootstrap_95_ci": [percentile(bootstrap, .025), percentile(bootstrap, .975)],
                     "10x_cpu_achieved": percentile(bootstrap, .975) <= .1}
  return {"paired_runs": paired, "summary": summary}


def wsl_path(path):
  path = str(Path(path).resolve()).replace("\\", "/")
  if len(path) > 2 and path[1] == ":":
    return "/mnt/" + path[0].lower() + path[2:]
  return path


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--baseline-ref", default=BASELINE)
  parser.add_argument("--candidate-root", type=Path, default=HERE.parents[1])
  parser.add_argument("--output", type=Path, default=Path("docs/optimization/runtime-results.json"))
  parser.add_argument("--mode", choices=("micro",), default="micro")
  parser.add_argument("--rounds", type=int, default=30)
  parser.add_argument("--events", type=int, default=10080)
  parser.add_argument("--prechange", action="store_true")
  parser.add_argument("--backend", choices=("auto", "local", "wsl"), default="auto")
  parser.add_argument("--worker", type=Path)
  args = parser.parse_args()
  if args.worker:
    worker(args.worker)
    return
  if args.rounds < 30 or args.events < 10000:
    raise SystemExit("micro requires >=30 rounds and >=10000 successful events per metric")
  root = args.candidate_root.resolve()
  ref = git(root, "rev-parse", args.baseline_ref).decode().strip()
  source_a, source_b = Source(root, ref), Source(root, ref if args.prechange else None)
  sources = {side: {path: source.read(path).decode("utf-8") for path in PATHS}
             for side, source in (("baseline", source_a), ("candidate", source_b))}
  raw_inputs = (root / "tools/optimization/fixtures/runtime-inputs.json").read_bytes()
  inputs = json.loads(raw_inputs)
  before, after = characterize(source_a, inputs), characterize(source_b, inputs)
  if before != after:
    raise SystemExit("behavior regression before benchmark; inspect actual source traces")
  if args.prechange and source_a.hashes != source_b.hashes:
    raise SystemExit("prechange capture requires all selected production bytes equal exact baseline")
  out = args.output.resolve()
  artifact_dir = root / "tools/optimization/evidence" / ("prechange" if args.prechange else "candidate")
  artifact_dir.mkdir(parents=True, exist_ok=True)
  # Preserve the prechange evidence across later candidate runs.
  if args.prechange and (artifact_dir / "manifest.json").exists():
    raise SystemExit("prechange capture exists; never overwrite baseline evidence")
  wsl = args.backend == "wsl" or args.backend == "auto" and os.name == "nt" and shutil.which("wsl.exe")
  if wsl:
    command = ["wsl.exe", "-d", "Ubuntu-24.04", "--exec", "python3", wsl_path(__file__), "--worker"]
  else:
    command = [sys.executable, str(Path(__file__).resolve()), "--worker"]
  result = {"format": 1, "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "baseline_ref": ref, "candidate_head": git(root, "rev-parse", "HEAD").decode().strip(),
            "candidate_diff_sha256": sha256(git(root, "diff", "--binary", ref)),
            "mode": "micro", "prechange": args.prechange, "paired_run_count": 0 if args.prechange else args.rounds,
            "baseline_round_count": args.rounds, "event_count_per_metric_per_round": args.events,
            "input_sha256": sha256(raw_inputs), "seed": inputs["seed"], "schedule": inputs["schedule"],
            "schedule_note": "1200 seconds are virtual functional schedule; measured micro runs are unpaced and use identical call counts",
            "tool_hashes": {p.name: sha256(p.read_bytes()) for p in (Path(__file__).resolve(), HERE / "runtime_harness.py")},
            "source_hashes": {"baseline": source_a.hashes, "candidate": source_b.hashes},
            "behavior_equal": True, "behavior_trace_sha256": sha256(json.dumps(before, sort_keys=True, ensure_ascii=False).encode()),
            "runs": [], "full_system_W5": {"status": UNKNOWN, "reason": "no approved same-version Q8B input/environment"},
            "global_targets": {"effective_logic_20x": UNKNOWN, "memory_10x": UNKNOWN, "cpu_10x": UNKNOWN,
                               "logical_payload_disk_10x": "not achieved; preserved model bytes alone exceed 10% payload",
                               "installed_disk_10x": UNKNOWN, "cold_download_10x": UNKNOWN},
            "limitations": ["isolated function bodies, fake messages/params; no real service/transport/model run",
                            "PSS/RSS include interpreter, harness, fixture and latency arrays; no tracemalloc used",
                            "no temperature/frequency control on WSL; unknown fields remain unknown",
                            "1 instrumentation sampling thread included; no child processes in workers",
                            "formal 7x1200s paced protocol and W5 not executed"]}
  for index in range(args.rounds):
    order = ["baseline"] if args.prechange else ["baseline", "candidate"] if index % 2 == 0 else ["candidate", "baseline"]
    for side in order:
      request_path = artifact_dir / "worker-request.json"
      dump(request_path, {"sources": sources[side], "inputs": inputs, "events": args.events})
      worker_argv = command + [wsl_path(request_path) if wsl else str(request_path)]
      run = subprocess.run(worker_argv, capture_output=True, text=True, encoding="utf-8")
      if run.returncode:
        raise RuntimeError(f"worker failed {side}/{index}: {run.stderr[-4000:]}")
      measurement = json.loads(run.stdout)
      measurement.update(side=side, round=index,
                         command={"argv": worker_argv, "cwd": os.getcwd(),
                                  "exit_code": run.returncode, "stderr": run.stderr})
      raw = measurement.pop("raw_latencies_ns")
      raw_path = artifact_dir / f"{index:02}-{side}-latencies.json.gz"
      with gzip.open(raw_path, "wt", encoding="utf-8") as stream:
        json.dump(raw, stream, separators=(",", ":"))
      measurement["raw_latency_artifact"] = {"path": raw_path.relative_to(root).as_posix(), "sha256": sha256(raw_path.read_bytes())}
      result["runs"].append(measurement)
    print(f"micro round {index + 1}/{args.rounds} complete", flush=True)
  if not args.prechange:
    result["comparison"] = compare(result["runs"])
  result["code_metrics"] = static_metrics(root, ref)
  dump(out, result)
  dump(artifact_dir / "manifest.json", {"result": str(out.relative_to(root)), "result_sha256": sha256(out.read_bytes()),
                                       "input_sha256": result["input_sha256"], "prechange": args.prechange})
  print(json.dumps({"output": str(out), "behavior_equal": True, "mode": result["mode"], "runs": len(result["runs"])}))


if __name__ == "__main__":
  main()
