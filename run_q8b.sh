#!/usr/bin/env bash
# No arguments: standard-library preflight only. --start explicitly runs manager.
# 默认从任意 cwd 只执行 verifier；静态 SONAME/ICD 提示不证明 native/GPU 可运行。
# --start 保留 manager 对 cfif:8889 的现有归属以及原 Panda/CAN 副作用。
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then
  printf '%s\n' 'Run this script with bash; do not source it.' >&2
  return 2
fi
set -euo pipefail

usage() {
  printf '%s\n' \
    'Usage: bash run_q8b.sh [--root DIRECTORY] [--start [--road-cam N|/dev/PATH] [--wide-cam N|/dev/PATH]]' \
    'Default: run release_support/verify.py --environment and exit with its status.' \
    '--start: after preflight and local conflict/device-node checks, exec manager.' \
    'Default camera indices: ROAD_CAM=4, WIDE_CAM=2; explicit /dev paths are accepted.' \
    'Environment camera paths: ROAD_CAM_PATH and WIDE_ROAD_CAM_PATH (native USB camerad).' \
    'WARNING: manager starts pandad, which may automatically flash connected Panda firmware.' \
    'This launcher never installs dependencies, builds, or installs/enables systemd services.'
}
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
start=0
camera_option=0
road="${ROAD_CAM_PATH:-${ROAD_CAM:-4}}"
wide="${WIDE_ROAD_CAM_PATH:-${WIDE_CAM:-2}}"
while (($#)); do
  case "$1" in
    --start) start=1; shift ;;
    --root|--road-cam|--wide-cam)
      (($# >= 2)) || fail "$1 needs a value"
      [[ -n "$2" && "$2" != -* ]] || fail "invalid value for $1"
      case "$1" in
        --root) root="$2" ;;
        --road-cam) road="$2"; camera_option=1 ;;
        --wide-cam) wide="$2"; camera_option=1 ;;
      esac
      shift 2
      ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; fail "unknown argument: $1" ;;
  esac
done
((start || !camera_option)) || fail 'camera options require --start; default mode only runs the verifier'
[[ -d "$root" ]] || fail 'release root directory does not exist'
root="$(cd -- "$root" && pwd -P)"
verify="$root/release_support/verify.py"
[[ -f "$verify" ]] || fail 'release_support/verify.py not found; use the release root or --root DIRECTORY'

# The verifier uses only the standard library, with no project imports or probes.
# Disable bytecode and unrelated PYTHONPATH/startup customization in this process.
unset PYTHONHOME PYTHONPATH
export PYTHONDONTWRITEBYTECODE=1
python_bin="$root/.venv/bin/python"
if [[ ! -x "$python_bin" ]]; then
  (( !start )) || fail 'prepare the local CPython 3.12 .venv with setup_python.sh before --start'
  if command -v python3.12 >/dev/null 2>&1; then
    python_bin="$(command -v python3.12)"
  elif command -v python3 >/dev/null 2>&1; then
    python_bin="$(command -v python3)"
  else
    fail 'Python is required for the standard-library verifier'
  fi
fi
if (( !start )); then
  exec "$python_bin" -I -B "$verify" --root "$root" --environment
fi

printf '%s\n' \
  'WARNING: --start runs the original control stack and can send CAN.' \
  'pandad may automatically flash/recover Panda firmware when its signature differs.' \
  'The snapshot has unresolved safety, firmware identity and bus errors; see KNOWN_ISSUES.md.' \
  'The release preparation did not test this startup path or validate vehicle control.' >&2
"$python_bin" -I -B "$verify" --root "$root" --environment

case "$root" in
  *:*|*$'\n'*) fail 'runtime PYTHONPATH cannot represent a release root containing colon or newline' ;;
esac
[[ ! -L "$root/.venv" ]] || fail 'runtime .venv must be local to the release, not a symlink'
"$python_bin" -I -c '
from pathlib import Path
import sys
if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
    raise SystemExit("The runtime requires CPython 3.12")
if sys.prefix == sys.base_prefix or Path(sys.prefix).resolve() != Path(sys.argv[1]).resolve():
    raise SystemExit("Use the .venv belonging to this release")
' "$root/.venv"
[[ -f "$root/system/manager/manager.py" && -d "$root/openpilot" && -d "$root/opendbc" ]] || \
  fail 'missing manager/package paths or broken Linux symlinks'
for executable in tools/webcam/camerad system/sensord/ch347t selfdrive/pandad/pandad; do
  [[ -x "$root/$executable" ]] || fail "missing executable runtime asset: $executable (fetch assets first)"
done

# Resolve only numeric video nodes or explicit V4L2 device paths. Never eval a
# camera argument. stat/access checks do not open/capture a camera stream.
resolve_camera() {
  local label="$1" value="$2"
  if [[ "$value" =~ ^[0-9]+$ && ${#value} -le 4 ]]; then
    value="/dev/video$((10#$value))"
  else
    case "$value" in
      /dev/video[0-9]*|/dev/v4l/by-id/*|/dev/v4l/by-path/*) ;;
      *) fail "$label must be a video index or an absolute V4L2 /dev path" ;;
    esac
  fi
  [[ -c "$value" ]] || fail "$label is not an existing character device: $value"
  [[ -r "$value" && -w "$value" ]] || fail "$label needs existing read/write permissions: $value (no udev or chmod is applied)"
  camera_path="$value"
}
resolve_camera ROAD_CAM "$road"
road_path="$camera_path"
resolve_camera WIDE_CAM "$wide"
wide_path="$camera_path"
[[ ! "$road_path" -ef "$wide_path" ]] || fail 'road and wide camera paths refer to the same device'

# Prevent two copies of this wrapper from starting manager simultaneously.
# This is a local process lock; no service is installed or stopped.
command -v flock >/dev/null 2>&1 || fail 'flock is required for the manual-start lock'
[[ ! -L "$root/.venv/.q8b-manager.lock" ]] || fail 'the manager lock must not be a symlink'
exec 9>"$root/.venv/.q8b-manager.lock"
flock -n 9 || fail 'another manual manager session holds this release lock'

# Best-effort local conflict checks: inspect process command lines and test port
# availability, without contacting cfif, touching params, or stopping anything.
"$python_bin" -I - <<'PY'
from pathlib import Path
import os
import socket

markers = (
    "openpilot.system.manager.manager", "system.manager.manager",
    "openpilot.selfdrive.carrot.cfif", "selfdrive.carrot.cfif",
)
native_names = {"manager", "manager.py", "pandad", "cfif", "cfif.py", "camerad", "usbcamerad", "webcamerad", "modeld", "ch347t"}
conflicts = []
for entry in Path("/proc").iterdir():
    if not entry.name.isdigit() or int(entry.name) in {os.getpid(), os.getppid()}:
        continue
    try:
        args = (entry / "cmdline").read_bytes().split(b"\0")
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        continue
    words = [word.decode("utf-8", "replace") for word in args if word]
    if not words:
        continue
    if any(word in markers or Path(word).name in native_names for word in words):
        conflicts.append(entry.name)
if conflicts:
    raise SystemExit("Existing manager/cfif/hardware processes detected (PIDs " + ", ".join(conflicts) + "). Arrange an isolated session manually; nothing was stopped.")
try:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("0.0.0.0", 8889))
except OSError as exc:
    raise SystemExit(f"cfif port 8889 is unavailable: {exc}; no service was stopped")
PY

# These presence flags select native USB camerad and headless operation in the
# recorded process_config.py; assigning 0 would still count as enabled there.
export DISABLE_UI=1 USE_WEBCAM=1 USE_USBCAM=1
export ROAD_CAM="$road" WIDE_CAM="$wide"
export ROAD_CAM_PATH="$road_path" WIDE_ROAD_CAM_PATH="$wide_path"
unset USE_CAMPATH
export DISABLE_MICD=1 PYTHONUNBUFFERED=1
export VIRTUAL_ENV="$root/.venv"
export PATH="$VIRTUAL_ENV/bin:$PATH"
export PYTHONPATH="$root:$root/openpilot:$root/opendbc_repo:$root/rednose_repo"
# Snapshot ELF RUNPATHs refer to the source device. Prefer this release's
# acados libraries after relocation without rewriting the original binaries.
export LD_LIBRARY_PATH="$root/third_party/acados/aarch64/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
printf 'Manual manager startup: root=%s road=%s wide=%s\n' "$root" "$road_path" "$wide_path"
printf '%s\n' 'Checks do not prove camera frames, CH347/OpenCL operation, firmware compatibility, or safe vehicle control.'
# manager.main uses ../../opendbc paths; use its own directory as the CWD.
cd -- "$root/system/manager"
exec "$python_bin" -u -B -m openpilot.system.manager.manager
