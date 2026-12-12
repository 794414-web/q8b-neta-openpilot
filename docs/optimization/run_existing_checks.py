#!/usr/bin/env python3
"""Run existing integrity/syntax checks only; no project imports or startup."""
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
out = Path(__file__).resolve().parent / "evidence" / "baseline"
out.mkdir(parents=True, exist_ok=True)
checks = (
    ("source-only", [sys.executable, "-I", "-B", "release_support/verify.py", "--source-only"]),
    ("full-file-integrity", [sys.executable, "-I", "-B", "release_support/verify.py"]),
    ("installer-bash-syntax", ["bash", "-n", "setup_python.sh"]),
    ("launcher-bash-syntax", ["bash", "-n", "run_q8b.sh"]),
)
results = {"captured_at_utc": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(), "python": sys.version, "project_imported": False, "manager_started": False, "hardware_opened": False, "checks": []}
for label, argv in checks:
    completed = subprocess.run(argv, cwd=root, capture_output=True, timeout=90)
    receipt = {"name": label, "argv": argv, "exit_code": completed.returncode, "stdout": completed.stdout.decode("utf-8", "replace"), "stderr": completed.stderr.decode("utf-8", "replace"), "status": "passed" if completed.returncode == 0 else "failed"}
    results["checks"].append(receipt)
    print(label + ": " + receipt["status"] + " (exit " + str(completed.returncode) + ")")
(out / "existing-checks.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
# The wrapper returns a failing status when any underlying check failed.
raise SystemExit(1 if any(r["exit_code"] for r in results["checks"]) else 0)
