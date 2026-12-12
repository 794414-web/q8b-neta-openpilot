#!/usr/bin/env python3
"""Produce the t2 JSON summary and source diff from retained native evidence."""
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
LIBDIR = Path("opendbc_repo/opendbc/safety/tests/libsafety")


def digest(path):
  return hashlib.sha256(path.read_bytes()).hexdigest()


def command_summary(item):
  text = item["stderr"]
  count = re.search(r"Ran (\d+) tests?", text)
  return {"argv": item["argv"], "exit_code": item["exit_code"], "test_count": int(count[1]) if count else None,
          "failure_names": re.findall(r"^FAIL: ([^\n]+)", text, re.M),
          "error_names": re.findall(r"^ERROR: ([^\n]+)", text, re.M),
          "stdout_sha256": hashlib.sha256(item["stdout"].encode()).hexdigest(),
          "stderr_sha256": hashlib.sha256(item["stderr"].encode()).hexdigest()}


def main():
  reports = {label: json.loads((HERE / "evidence" / label / "native.json").read_text(encoding="utf-8")) for label in ("baseline", "candidate")}
  baseline, candidate = reports["baseline"], reports["candidate"]
  allowed = (LIBDIR / "SConscript").as_posix()
  protected = [{"path": path, "baseline_sha256": sha, "candidate_sha256": candidate["source_files"].get(path),
                "current_sha256": digest(ROOT / path), "match": sha == candidate["source_files"].get(path) == digest(ROOT / path)}
               for path, sha in baseline["source_files"].items() if path != allowed]
  source_paths = [ROOT / LIBDIR / "SConscript", ROOT / LIBDIR / "scons.py"] + [p for p in HERE.iterdir() if p.is_file()]
  patch = []
  code_manifest = {}
  for path in sorted(source_paths):
    rel = path.relative_to(ROOT).as_posix()
    old = subprocess.run(["git", "-C", str(ROOT), "show", BASE + ":" + rel], capture_output=True)
    # Normalize line endings in the REVIEW diff only; exact byte hashes remain
    # separately available. SConscript was normalized to LF for diff --check.
    old_text = old.stdout.decode("utf-8").splitlines(keepends=True) if old.returncode == 0 else []
    new_text = path.read_text(encoding="utf-8").splitlines(keepends=True)
    old_text = [s.replace("\r\n", "\n") for s in old_text]
    patch.extend(difflib.unified_diff(old_text, new_text, fromfile="a/" + rel if old_text else "/dev/null", tofile="b/" + rel))
    code_manifest[rel] = {"current_sha256": digest(path), "baseline_git_blob_exists": old.returncode == 0}
  evidence = HERE / "evidence"
  (evidence / "source-changes.patch").write_text("".join(patch), encoding="utf-8", newline="\n")
  old_assets = json.loads((ROOT / "docs/optimization/evidence/baseline/assets.json").read_text())
  preserved = []
  for row in old_assets:
    if row["path"].startswith(LIBDIR.as_posix() + "/libsafety.so"):
      actual = digest(ROOT / row["path"])
      preserved.append({"path": row["path"], "baseline_sha256": row["sha256"], "current_sha256": actual, "match": actual == row["sha256"]})
  verify = subprocess.run(["git", "-C", str(ROOT), "diff", "--check"], capture_output=True, text=True)
  violations = []
  for path in source_paths:
    for line, value in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
      if value.rstrip() != value:
        violations.append({"path": path.relative_to(ROOT).as_posix(), "line": line})
  summary = {"kind": "offline-characterization-not-safety-certification", "baseline_commit": BASE,
             "candidate_head": candidate["candidate_head"], "uncommitted_candidate": True,
             "production_policy_modified": False, "hardware_or_vehicle_operations": False,
             "reports": {label: {"path": (HERE / "evidence" / label / "native.json").relative_to(ROOT).as_posix(),
                                  "sha256": digest(HERE / "evidence" / label / "native.json"),
                                  "source_manifest_sha256": report["source_manifest_sha256"],
                                  "runner_sha256": report["runner_sha256"], "environment": report["environment"],
                                  "library": report["built_library"], "library_absent_before_build": report["library_absent_before_build"],
                                  "commands": [command_summary(item) for item in report["commands"]]}
                         for label, report in reports.items()},
             "baseline_library_equals_candidate": baseline["built_library"]["sha256"] == candidate["built_library"]["sha256"],
             "candidate_force_rebuild": candidate["force_rebuild_probe"], "protected_inputs": protected,
             "protected_inputs_all_match": all(row["match"] for row in protected), "preserved_snapshot_libraries": preserved,
             "source_changes": code_manifest, "source_diff": "opendbc_repo/opendbc/safety/tests/optimization/evidence/source-changes.patch",
             "source_diff_sha256": digest(evidence / "source-changes.patch"),
             "observations": candidate["observations"],
             "verify_diff_check": {"exit_code": verify.returncode, "stdout": verify.stdout, "stderr": verify.stderr,
                                   "new_source_trailing_whitespace": violations},
             "residual_blockers": ["原完整test_neta.py导入链依赖openpilot.common.params，本隔离包未提供，原命令exit1保留；继承测试完整执行unknown",
                                   "初始controls_allowed、物理驾驶员授权来源未有获批车辆契约",
                                   "0x193真实语义、同车型同软件版本、接收方行为unknown",
                                   "bus0/2本地索引与真实线束映射、生产板端firmware/mode35身份unknown",
                                   "RX新鲜度/checksum/counter目标策略未确认；当前空RX表不提供这些保证",
                                   "D05生产接收循环仍会因非对象JSON退出；本任务只characterization",
                                   "未进行aarch64/Q8B/台架/停车/车辆或全局性能测试"]}
  (ROOT / "docs/optimization/safety-results.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
  checks = {"protected_inputs_all_match": summary["protected_inputs_all_match"],
            "same_native_library_bytes": summary["baseline_library_equals_candidate"],
            "force_compile_and_link": candidate["force_rebuild_probe"]["compile_and_link_seen"],
            "force_mtime_advanced": candidate["force_rebuild_probe"]["after"]["mtime_ns"] > candidate["force_rebuild_probe"]["before"]["mtime_ns"],
            "preserved_libraries": bool(preserved) and all(row["match"] for row in preserved),
            "diff_check": verify.returncode == 0, "new_source_whitespace": not violations}
  print(json.dumps({"checks": checks, "protected_count": len(protected), "commands": {label: [command_summary(x) for x in report["commands"]] for label, report in reports.items()}}, ensure_ascii=False))
  return int(not all(checks.values()))


if __name__ == "__main__":
  raise SystemExit(main())
