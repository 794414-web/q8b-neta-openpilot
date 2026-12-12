#!/usr/bin/env python3
"""Offline native evidence runner. Never starts openpilot or instantiates Panda.

Run on a disposable Linux host (WSL is sufficient for this x86_64 diagnostic).
The parent only snapshots sources/dependencies. All builds/imports/tests run as
nobody in new mount/network/PID namespaces and a chroot with four harmless
pseudo devices, no /sys, /data, /mnt, home directory or host network.
--prepare-deps is an explicit, separate package-download step into private deps;
subsequent runs reuse it and the build/test namespace itself stays offline.
"""
import argparse
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time

BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
REL = Path("opendbc_repo/opendbc/safety/tests/optimization")
ARCHIVE_PATHS = ["opendbc_repo", "panda/__init__.py", "panda/python", "panda/board/jungle", "selfdrive/carrot/amap_navi.py"]


def sha(path):
  return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(argv, cwd=None, env=None):
  started = time.time_ns()
  p = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, errors="replace")
  return {"argv": argv, "cwd": str(cwd), "exit_code": p.returncode, "started_ns": started,
          "duration_seconds": (time.time_ns() - started) / 1e9, "stdout": p.stdout, "stderr": p.stderr}


def require(argv):
  result = run(argv)
  if result["exit_code"]:
    raise RuntimeError(json.dumps(result))
  return result


def namespace(root):
  root = Path(root).resolve()
  require(["mount", "--make-rprivate", "/"])
  (root / "usr").mkdir()
  require(["mount", "--bind", "/usr", str(root / "usr")])
  require(["mount", "-o", "remount,bind,ro", str(root / "usr")])
  for name in ("bin", "sbin", "lib", "lib64"):
    (root / name).symlink_to("usr/" + name)
  (root / "proc").mkdir()
  require(["mount", "-t", "proc", "proc", str(root / "proc")])
  (root / "dev").mkdir()
  for name, minor in (("null", 3), ("zero", 5), ("random", 8), ("urandom", 9)):
    os.mknod(root / "dev" / name, stat.S_IFCHR | 0o666, os.makedev(1, minor))
    (root / "dev" / name).chmod(0o666)
  (root / "etc").mkdir()
  shutil.copy2("/etc/ld.so.cache", root / "etc/ld.so.cache")
  for name in ("tmp", "home"):
    (root / name).mkdir(mode=0o777)
    (root / name).chmod(0o777)
  for path in (root / "work", *(root / "work").rglob("*")):
    if not path.is_symlink():
      os.chown(path, 65534, 65534)
  os.chroot(root)
  os.chdir("/work/source/opendbc_repo")
  os.setgroups([])
  os.setgid(65534)
  os.setuid(65534)
  env = {"PATH": "/work/bin:/usr/local/bin:/usr/bin:/bin", "HOME": "/home/nobody", "LC_ALL": "C.UTF-8",
         "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "PYTHONPATH": "/work/source/opendbc_repo/opendbc/safety/tests/libsafety:/work/deps:/work/source/opendbc_repo:/work/source",
         "NETA_CHARACTERIZATION_MANIFEST": "/work/manifest.json", "NETA_CHARACTERIZATION_OBSERVATIONS": "/work/observations.jsonl"}
  os.execve("/usr/bin/python3", ["python", "/work/runner.py", "--inside"], env)


def inside():
  source = Path("/work/source")
  repo = source / "opendbc_repo"
  lib = repo / "opendbc/safety/tests/libsafety/libsafety.so"
  result = {"environment": {"uname": list(os.uname()), "python": sys.version, "uid": os.getuid(),
            "network_interfaces": sorted(p.name for p in Path("/proc/net").glob("*")),
            "net_dev": Path("/proc/net/dev").read_text(), "mounts": Path("/proc/mounts").read_text(),
            "device_entries": sorted(p.name for p in Path("/dev").iterdir()),
            "absent_paths": {p: not Path(p).exists() for p in ("/sys", "/data", "/mnt", "/root")},
            "packages": {k: importlib.metadata.version(k) for k in ("scons", "cffi", "numpy", "pycapnp", "parameterized", "libusb1", "pycryptodome", "crcmod")}},
            "compiler": run(["gcc", "--version"]), "commands": []}
  # The archived .so is evidence only. Removing it and the object makes reuse
  # impossible; -B then forces SCons through compile AND link on this source.
  result["archived_library_sha256"] = sha(lib) if lib.exists() else None
  for p in (lib, lib.with_name("safety.os")):
    if p.exists():
      p.unlink()
  result["library_absent_before_build"] = not lib.exists()
  build = run(["python", "-m", "scons", "-B", "opendbc/safety/tests/libsafety/libsafety.so"], repo)
  result["commands"].append(build)
  if build["exit_code"] and "No module named scons" in build["stderr"]:
    # Preserve the documented-command failure, then use the installed package's
    # canonical case to distinguish invocation trouble from C compilation.
    build = run(["python", "-m", "SCons", "-B", "opendbc/safety/tests/libsafety/libsafety.so"], repo)
    result["commands"].append(build)
  if build["exit_code"] and "has no attribute 'coverage'" in build["stderr"] and json.loads(Path("/work/manifest.json").read_text())["label"] == "baseline":
    # Exact baseline SCons configuration cannot finish parsing. Build those
    # UNMODIFIED C/header bytes with its own SConscript's flags for a native
    # reference; keep the failing SCons logs rather than patching the baseline.
    result["baseline_scons_blocked"] = "unregistered coverage option"
    flags = ["-Wall", "-Werror", "-nostdlib", "-fno-builtin", "-std=gnu11", "-Wfatal-errors", "-Wno-pointer-to-int-cast", "-fPIC", "-I.", "-I../../board", "-I../.."]
    build = run(["gcc", "-o", "safety.os", "-c", *flags, "safety.c"], lib.parent)
    result["commands"].append(build)
    if build["exit_code"] == 0:
      build = run(["gcc", "-o", "libsafety.so", "-shared", "safety.os"], lib.parent)
      result["commands"].append(build)
  if build["exit_code"] == 0 and json.loads(Path("/work/manifest.json").read_text())["label"] == "candidate":
    # Verify -B really recompiles/relinks even when both outputs already exist.
    before = {"sha256": sha(lib), "mtime_ns": lib.stat().st_mtime_ns}
    build = run(["python", "-m", "scons", "-B", "opendbc/safety/tests/libsafety/libsafety.so"], repo)
    result["commands"].append(build)
    result["force_rebuild_probe"] = {"before": before, "after": {"sha256": sha(lib), "mtime_ns": lib.stat().st_mtime_ns},
                                     "compile_and_link_seen": " -c " in build["stdout"] and " -shared " in build["stdout"]}
  result["built_library"] = {"path": str(lib), "exists": lib.exists(), "sha256": sha(lib) if lib.exists() else None,
                              "size": lib.stat().st_size if lib.exists() else None}
  if build["exit_code"] == 0:
    manifest_path = Path("/work/manifest.json")
    manifest = json.loads(manifest_path.read_text())
    manifest["built_library_sha256"] = sha(lib)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    # Run the ORIGINAL suite exactly, including inherited tests and failures.
    result["commands"].append(run(["python", "-m", "unittest", "-v", "opendbc.safety.tests.test_neta"], repo))
    if (repo / "opendbc/safety/tests/optimization/test_neta_characterization.py").exists():
      result["commands"].append(run(["python", "-m", "unittest", "discover", "-s", "opendbc/safety/tests/optimization", "-p", "test_*.py", "-v"], repo))
    replay = repo / "opendbc/safety/tests/optimization/replay_original_assertions.py"
    if replay.exists():
      result["commands"].append(run(["python", str(replay)], repo))
    result["commands"].append(run(["python", "-c", "import hashlib,json; from opendbc.safety.tests.libsafety import libsafety_py as l; print(json.dumps({'loaded_path':l.libsafety_fn,'sha256':hashlib.sha256(open(l.libsafety_fn,'rb').read()).hexdigest()}))"], repo))
  observations = Path("/work/observations.jsonl")
  result["observations"] = [json.loads(line) for line in observations.read_text().splitlines()] if observations.exists() else []
  Path("/work/result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
  required = [build] + [item for item in result["commands"] if "discover" in item["argv"] or "-c" in item["argv"] and item["argv"][0] == "python"]
  return int(any(item["exit_code"] for item in required))


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--source", type=Path)
  parser.add_argument("--label", choices=("baseline", "candidate"))
  parser.add_argument("--deps", type=Path)
  parser.add_argument("--prepare-deps", action="store_true")
  parser.add_argument("--namespace", type=Path)
  parser.add_argument("--inside", action="store_true")
  args = parser.parse_args()
  if args.namespace:
    namespace(args.namespace)
  if args.inside:
    return inside()
  if not (args.source and args.deps and args.label):
    parser.error("--source, --deps and --label are required")
  source = args.source.resolve()
  deps = args.deps.resolve()
  if args.prepare_deps:
    deps.mkdir(parents=True, exist_ok=False)
    # Existing base packages remain read-only; missing test dependencies go ONLY
    # into this new private directory, not the system or any production venv.
    install = run(["python3", "-m", "pip", "install", "--target", str(deps), "--no-deps", "scons==4.9.1", "parameterized==0.8.1", "libusb1==3.3.1", "crcmod==1.7", "pycryptodome==3.23.0"])
    (deps / "setup-result.json").write_text(json.dumps(install, indent=2) + "\n")
    if install["exit_code"]:
      print(json.dumps(install))
      return install["exit_code"]
  if not (deps / "SCons").exists():
    parser.error("private deps missing: use --prepare-deps once, or supply a prepared directory")
  scratch = Path(tempfile.mkdtemp(prefix="neta-opt-t2-", dir="/var/tmp"))
  root = scratch / "root"
  work = root / "work"
  tree = work / "source"
  tree.mkdir(parents=True)
  data = subprocess.check_output(["git", "-C", str(source), "archive", BASE, *ARCHIVE_PATHS])
  with tarfile.open(fileobj=io.BytesIO(data)) as archive:
    archive.extractall(tree, filter="data")
  # Candidate is a byte-for-byte current working-tree snapshot of the archived
  # tracked inputs, plus new in-scope tests. No historical .so.new is copied.
  if args.label == "candidate":
    for p in list(tree.rglob("*")):
      rel = p.relative_to(tree)
      original = source / rel
      if p.is_file() and not p.is_symlink() and original.is_file():
        shutil.copyfile(original, p)
    adapter = Path("opendbc_repo/opendbc/safety/tests/libsafety/scons.py")
    if (source / adapter).exists():
      shutil.copyfile(source / adapter, tree / adapter)
    shutil.copytree(source / REL, tree / REL, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("evidence", "__pycache__", "*.pyc"))
  manifest = {}
  for p in sorted(tree.rglob("*")):
    if p.is_file() and not p.is_symlink():
      manifest[p.relative_to(tree).as_posix()] = sha(p)
  metadata = {"baseline_commit": BASE, "candidate_head": require(["git", "-C", str(source), "rev-parse", "HEAD"])["stdout"].strip(),
              "label": args.label, "source_files": manifest, "archive_sha256": hashlib.sha256(data).hexdigest(),
              "source_manifest_sha256": hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
              "starting_tracked_diff": require(["git", "-C", str(source), "diff", "--", "opendbc_repo/opendbc/safety", "panda"])["stdout"],
              "scratch": str(scratch), "runner_sha256": sha(__file__)}
  (work / "bin").mkdir()
  (work / "bin/python").symlink_to("/usr/bin/python3")
  (work / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
  shutil.copyfile(__file__, work / "runner.py")
  shutil.copytree(deps, work / "deps")
  result = run(["unshare", "--mount", "--net", "--pid", "--fork", "python3", str(work / "runner.py"), "--namespace", str(root)])
  metadata["namespace_command"] = result
  if (work / "result.json").exists():
    metadata.update(json.loads((work / "result.json").read_text()))
  out = source / REL / "evidence" / args.label
  out.mkdir(parents=True, exist_ok=True)
  if (out / "native.json").exists():
    shutil.copyfile(out / "native.json", out / f"previous-{time.time_ns()}.json")
  (out / "native.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n")
  print(json.dumps({"label": args.label, "exit_code": result["exit_code"], "evidence": str(out / "native.json"),
                    "scratch": str(scratch), "commands": [{"argv": x["argv"], "exit_code": x["exit_code"]} for x in metadata.get("commands", [])]}))
  return result["exit_code"]


if __name__ == "__main__":
  raise SystemExit(main())
