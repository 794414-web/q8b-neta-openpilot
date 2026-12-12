#!/usr/bin/env bash
# Prepare Python dependencies in this release's .venv. Never start openpilot.
# 安装验收只接受独立 Linux aarch64/CPython3.12、无生产挂载的新副本。
# 复用已有 .venv 仅是日常维护；不得据此宣称 fresh install 已通过。
# 全新安装需另记日志、pip check 与下载量；成功安装不认证 GPU/车辆行为。
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then
  printf '%s\n' 'Run this script with bash; do not source it.' >&2
  return 2
fi
set -euo pipefail

usage() {
  printf '%s\n' \
    'Usage: bash setup_python.sh [--python /path/to/python3.12]' \
    'Create/reuse .venv beside this script and install the device-pinned packages.' \
    'Requires an existing CPython 3.12 on Linux aarch64 (device: 3.12.16).' \
    'No sudo, OS packages, udev, firmware, service, build, uv sync or OP startup.'
}
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

python_bin="${Q8B_PYTHON:-python3.12}"
while (($#)); do
  case "$1" in
    --python)
      (($# >= 2)) || fail '--python needs an executable path or command name'
      [[ -n "$2" && "$2" != -* ]] || fail 'invalid --python value'
      python_bin="$2"
      shift 2
      ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; fail "unknown argument: $1" ;;
  esac
done

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
venv="$root/.venv"
requirements="$root/release_support/requirements-device.txt"
[[ -f "$root/pyproject.toml" && -f "$requirements" ]] || \
  fail 'place this script at the release root; release_support/requirements-device.txt is required'
[[ "$(uname -s)" == Linux ]] || fail 'dependency installation is intended for Linux aarch64'
case "$(uname -m)" in
  aarch64|arm64) ;;
  *) fail 'this device dependency snapshot targets aarch64; use the source-only verifier on other hosts' ;;
esac
[[ ! -L "$venv" ]] || fail '.venv must be a local directory, not a symlink'
[[ ! -e "$venv" || -d "$venv" ]] || fail '.venv exists but is not a directory'
command -v "$python_bin" >/dev/null 2>&1 || \
  fail 'CPython 3.12 not found; supply --python /absolute/path/to/python3.12 (no interpreter is downloaded)'

# Do not inherit another project's Python/pip destination or cache settings.
unset PYTHONHOME PYTHONPATH PIP_TARGET PIP_PREFIX PIP_USER
export PYTHONDONTWRITEBYTECODE=1
export PIP_CONFIG_FILE=/dev/null
export PIP_REQUIRE_VIRTUALENV=true
export PIP_NO_INPUT=1
export PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_NO_CACHE_DIR=1

"$python_bin" -I -B -c '
import sys
if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
    raise SystemExit("CPython 3.12 is required; do not use the OS default Python 3.14")
print("Selected interpreter:", sys.version.split()[0])
if sys.version_info[:3] != (3, 12, 16):
    print("NOTE: the recorded device used 3.12.16; this patch version has not been runtime-tested")
'

if [[ ! -e "$venv" ]]; then
  "$python_bin" -I -B -m venv "$venv" || \
    fail 'venv creation failed; arrange CPython 3.12 with its venv/ensurepip support separately'
fi
venv_python="$venv/bin/python"
[[ -x "$venv_python" && -f "$venv/pyvenv.cfg" ]] || \
  fail 'existing .venv is incomplete; inspect it manually (this script never deletes an existing environment)'
"$venv_python" -I -B -c '
from pathlib import Path
import sys
expected = Path(sys.argv[1]).resolve()
if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
    raise SystemExit("Existing .venv must use CPython 3.12; it was not replaced")
if sys.prefix == sys.base_prefix or Path(sys.prefix).resolve() != expected:
    raise SystemExit("Refusing an interpreter outside this release .venv")
config = (expected / "pyvenv.cfg").read_text(encoding="utf-8").lower()
if "include-system-site-packages = true" in config:
    raise SystemExit("Use an isolated .venv with include-system-site-packages = false")
' "$venv"

# Keep installer scratch files in .venv; never cache/download into the source tree.
[[ ! -L "$venv/.tmp" ]] || fail '.venv/.tmp must not be a symlink'
mkdir -p -- "$venv/.tmp"
export TMPDIR="$venv/.tmp"
"$venv_python" -I -B -m pip --version >/dev/null 2>&1 || \
  fail 'pip is missing from .venv; provide a CPython 3.12 venv with ensurepip support'

# The inventory includes distribution metadata for openpilot itself. Install the
# external pins only: importing the in-tree code uses PYTHONPATH in run_q8b.sh.
"$venv_python" -I -B - "$requirements" "$venv" <<'PY'
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source, venv = map(Path, sys.argv[1:])
pins = []
seen = set()
skipped = []
for line_no, raw in enumerate(source.read_text(encoding="utf-8-sig").splitlines(), 1):
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    line = line.split(" #", 1)[0].strip()
    match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)", line)
    if match is None:
        raise SystemExit(f"{source.name}:{line_no}: expected an exact name==version pin")
    name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
    if name == "openpilot":
        skipped.append(line)
        continue
    if name in seen:
        raise SystemExit(f"{source.name}:{line_no}: duplicate package {name}")
    seen.add(name)
    pins.append(line)
if not pins:
    raise SystemExit("No external dependency pins found; nothing was installed")
print(f"Installing {len(pins)} exact external pins; skipped project metadata: {skipped or 'none'}", flush=True)
with tempfile.TemporaryDirectory(prefix="q8b-pip-", dir=venv / ".tmp") as temp:
    filtered = Path(temp) / "requirements-external.txt"
    filtered.write_text("\n".join(pins) + "\n", encoding="utf-8")
    # The complete device inventory is already pinned. Do not resolve an extra
    # dependency graph or silently switch to pyproject.toml / the old uv.lock.
    subprocess.run([
        sys.executable, "-I", "-B", "-m", "pip", "install",
        "--disable-pip-version-check", "--no-input", "--no-cache-dir",
        "--no-compile", "--no-deps", "--requirement", str(filtered),
    ], check=True)
subprocess.run([sys.executable, "-I", "-B", "-m", "pip", "check"], check=True)
PY

printf '%s\n' \
  'Python dependencies prepared in this release .venv.' \
  'No project build, firmware flash or service startup was performed.' \
  'Next: bash run_q8b.sh  (integrity/environment preflight only).' \
  'Native assets, OpenCL/USB drivers and device permissions are separate prerequisites.'
