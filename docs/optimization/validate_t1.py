#!/usr/bin/env python3
"""Validate t1 documents and retained identities; writes only local evidence.

This is a requirements artifact check, not self-review of a production patch.
It fails on any original file modification, asset drift, broken document link,
missing unknown result, or internally inconsistent frozen count.
"""
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EVIDENCE = HERE / "evidence" / "baseline"
BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
checks = []


def check(name, condition, detail):
    checks.append({"criterion": name, "status": "passed" if condition else "failed", "evidence": detail})


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


def git(*args):
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True)
    return result.stdout


summary = load("summary.json")
entries = load("git-tree.json")
assets = load("assets.json")
untracked = load("untracked-preserved.json")
metrics = load("source-metrics.json")
remote = load("remote-public.json")
surfaces = load("compatibility-surfaces.json")
existing = load("existing-checks.json")
witnesses = load("contract-witnesses.json")

check("head/main/optimization ref", git("rev-parse", "HEAD").decode().strip() == BASE and git("rev-parse", "main").decode().strip() == BASE and git("branch", "--show-current").decode().strip() == "optimization/339dc5d-contract-baseline", "HEAD/main remain at baseline; only a new optimization branch was created")
check("original tracked diff unchanged", git("diff", "--binary", "HEAD") == b"" and git("diff", "--cached", "--binary", "HEAD") == b"", "All original tracked files unchanged; no stage/reset/clean operations")

changed_original = []
for item in entries:
    p = ROOT / item["path"]
    if item["mode"] == "120000":
        actual = os.readlink(p) if p.is_symlink() else p.read_text(encoding="utf-8") if p.is_file() else None
        if actual != item["link_text"]:
            changed_original.append(item["path"])
    elif not p.is_file() or p.is_symlink() or p.stat().st_size != item["bytes"] or digest(p) != item["sha256"]:
        changed_original.append(item["path"])
check("all baseline tracked contents and link text retained", not changed_original, {"tree_entries": len(entries), "drift": changed_original, "symlink_semantics": "Windows text placeholders retained; Linux actual links not claimed"})
asset_drift = [a["path"] for a in assets if not (ROOT / a["path"]).is_file() or digest(ROOT / a["path"]) != a["sha256"] or (ROOT / a["path"]).stat().st_size != a["size"]]
check("122 runtime assets retained", len(assets) == 122 and all(a["match"] for a in assets) and not asset_drift and not any(a["tracked_at_ref"] for a in assets), {"count": len(assets), "drift": asset_drift, "all_outside_tracked_payload": not any(a["tracked_at_ref"] for a in assets)})
untracked_drift = [u["path"] for u in untracked if not (ROOT / u["path"]).is_file() or digest(ROOT / u["path"]) != u["sha256"]]
current_untracked = [p.decode() for p in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p]
non_document = [p for p in current_untracked if not p.startswith("docs/optimization/")]
check("30 original untracked files retained", len(untracked) == 30 and all(u["listed_asset"] for u in untracked) and not untracked_drift and set(non_document) == {u["path"] for u in untracked}, {"count": len(untracked), "drift": untracked_drift, "unexpected_outside_scope": sorted(set(non_document) - {u["path"] for u in untracked})})

check("public remote refs and Release captured", len(remote["requests"]) == 3 and all(r["status"] == "passed" and r["http_status"] == 200 for r in remote["requests"]) and all(r["data"]["object"]["sha"] == BASE for r in remote["requests"][:2]) and remote["requests"][2]["data"]["draft"] is False and remote["requests"][2]["data"]["prerelease"] is True, "Unauthenticated HTTPS GET only; main/tag exact SHA, published prerelease metadata")
check("asset manifest and lower bounds consistent", len(entries) == summary["tracked_entries"] == 4035 and sum(a["size"] for a in assets) == summary["asset_expected_bytes"] == 599228061 and sum(a["size"] for a in assets if a["path"].endswith((".pkl", ".onnx"))) == 333265287 and summary["tracked_regular_bytes"] + summary["asset_expected_bytes"] == 745828214, "Fixed payload 745828214 B; model floor exceeds payload/10")
expected = {
    "global_all_tracked_python": (1525, 336287),
    "first_party_all_python": (570, 54042),
    "first_party_authored_business_candidate_python": (444, 45125),
    "target_all_python": (13, 6879),
}
metric_mismatch = []
for key, (files, statements) in expected.items():
    check(key, summary["scopes"][key]["files"] == files and summary["scopes"][key]["ast_statements_excluding_docstrings"] == statements and summary["scopes"][key]["parse_failures"] == 0, "Python-only structural proxy; full-language business metric remains unknown")
for row in metrics:
    if row["path"].endswith(".py") and "parse_error" in row:
        metric_mismatch.append(row["path"])
check("metric raw inputs and source hash consistent", not metric_mismatch and hashlib.sha256("".join(sorted(r["path"] + "\0" + r["sha256"] + "\n" for r in metrics)).encode()).hexdigest() == summary["source_input_sha256"], {"parse_failures": metric_mismatch})
check("compatibility literals frozen", surfaces["cfif"]["merged_definitions"] == 255 and len(surfaces["model_names"]) == 9 and len(surfaces["amap_navi"]["fields"]) == 15 and len(surfaces["service_names"]) == 86, "255 parameter definitions, 9 model directories, 15 ordinal/type fields, 86 service names")
check("existing failures preserved", [r["exit_code"] for r in existing["checks"]] == [1, 1, 0, 0] and all(len(json.loads(r["stdout"])["errors"]) == 23 for r in existing["checks"][:2]), "Windows source/full verifier expected-Linux-link failures recorded; Bash syntax only passed")
check("characterization limits explicit", witnesses["passed"] and len(witnesses["traces"]) == 13 and not witnesses["project_imported"] and not witnesses["hardware_opened"] and not witnesses["socket_opened"], "Executed synthetic excerpts, not imported modules or native runtime")
check("runtime metrics unknown", all("unknown" in value for value in summary["runtime_metrics"].values()), summary["runtime_metrics"])

broken_links, syntax_errors, json_errors = [], [], []
for p in HERE.rglob("*"):
    if not p.is_file():
        continue
    if p.suffix == ".md":
        for target in re.findall(r"\]\(<([^>]+)>\)", p.read_text(encoding="utf-8")):
            if "://" in target:
                continue
            target_path = target.split("#", 1)[0]
            if target_path and not (p.parent / target_path).exists():
                broken_links.append({"file": str(p.relative_to(ROOT)), "target": target})
    elif p.suffix == ".py":
        try:
            ast.parse(p.read_bytes(), filename=str(p))
        except (ValueError, SyntaxError, UnicodeError) as exc:
            syntax_errors.append({"file": str(p), "error": str(exc)})
    elif p.suffix == ".json":
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError) as exc:
            json_errors.append({"file": str(p), "error": str(exc)})
check("document local links resolve", not broken_links, broken_links)
check("all new Python syntax valid", not syntax_errors, syntax_errors)
check("all evidence/specification JSON valid", not json_errors, json_errors)
workload = json.loads((HERE / "workloads.json").read_text(encoding="utf-8"))
check("20/10 objectives and W5 unknown preserved", workload["target_ratios"] == {"business_effective_logic": 0.05, "memory": 0.1, "cpu": 0.1, "disk": 0.1, "download": 0.1} and workload["global_runtime_result"] == "unknown" and workload["workloads"][-1]["status"] == "blocked" and not workload["quality_regression_allowed"], workload["target_ratios"])
required_docs = ("README.md", "BASELINE.md", "CONTRACT.md", "BENCHMARK.md", "DIAGNOSIS.md", "IMPLEMENTATION_PLAN.md")
check("required requirements artifacts complete", all((HERE / n).is_file() for n in required_docs), list(required_docs))
result = {"captured_at_utc": datetime.now(timezone.utc).isoformat(), "scope": "t1 requirements artifacts, static identities and preserved user files only", "production_logic_changed": False, "new_installer_executed": False, "manager_started": False, "hardware_opened": False, "passed": all(r["status"] == "passed" for r in checks), "checks": checks, "new_file_manifest": [{"path": str(p.relative_to(ROOT)).replace("\\", "/"), "bytes": p.stat().st_size, "sha256": digest(p)} for p in sorted(HERE.rglob("*")) if p.is_file() and p.name != "t1-validation.json"]}
(EVIDENCE / "t1-validation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"passed": result["passed"], "checks": len(checks), "failed": [r for r in checks if r["status"] == "failed"], "new_files": len(result["new_file_manifest"])}, ensure_ascii=False, indent=2))
raise SystemExit(0 if result["passed"] else 1)
