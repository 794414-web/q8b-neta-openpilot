#!/usr/bin/env python3
"""Candidate integration receipts. All runtime tests use a disposable offline chroot.

Historical receipts and manifests are inputs only. Every permanent output is an
explicit --out file in optimization_output. Temporary build/test trees remain in
/var/tmp so Windows link placeholders never become a Linux installation claim.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time

BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
REL = "docs/optimization/run_integration.py"
ASSET_MANIFEST = "release_support/files.json"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, value, exclusive=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x" if exclusive else "w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def command(argv, cwd=None, env=None, timeout=1200):
    started = time.time()
    result = subprocess.run(list(map(str, argv)), cwd=cwd, env=env, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return {"argv": list(map(str, argv)), "cwd": str(cwd), "exit_code": result.returncode,
            "seconds": time.time() - started, "stdout": result.stdout, "stderr": result.stderr}


def checked(argv):
    result = command(argv)
    if result["exit_code"]:
        raise RuntimeError(json.dumps(result))
    return result["stdout"]


def verifier(root):
    spec = importlib.util.spec_from_file_location("candidate_verifier", root / "docs/optimization/verify_candidate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def legacy(root, out):
    result = command([sys.executable, "-B", "release_support/verify.py", "--source-only"], root)
    raw = json.loads(result["stdout"])
    known = {"opendbc_repo/opendbc/safety/tests/libsafety/SConscript", "release_support/verify.py", "run_q8b.sh",
             "selfdrive/carrot/blindspot_radar_lib.py", "selfdrive/modeld/modeld.py", "setup_python.sh",
             "README.md", "INSTALL.md", "KNOWN_ISSUES.md", ".github/workflows/release-integrity.yml",
             ".github/workflows/release-bundle-check.yml"}
    allowed = all((": expected Linux symlink" in error) or
                  (error.endswith(": SHA-256 or size mismatch") and error.split(":", 1)[0] in known)
                  for error in raw["errors"])
    receipt = {"passed": result["exit_code"] == 1 and not raw["passed"] and allowed,
               "expected_exit": 1, "actual_command": result, "reason": "historical release manifest describes BASE, not this candidate; Windows link placeholders are also retained",
               "original_check_passed": False, "errors_match_declared_changes_only": allowed}
    dump(out, receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if receipt["passed"] else 1


def safe_extract(archive_path, destination, inventory):
    # Do not trust archive paths, member types, duplicates, hashes or metadata.
    by = {x["path"]: x for x in inventory}
    seen = set()
    destination.mkdir(parents=True, exist_ok=False)
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive:
            rel = PurePosixPath(member.name)
            if rel.is_absolute() or ".." in rel.parts or str(rel) != member.name or member.name not in by or member.name in seen:
                raise RuntimeError("unexpected/unsafe/duplicate archive member: " + member.name)
            item = by[member.name]
            if member.mode != item["mode"] or member.uid or member.gid or member.mtime:
                raise RuntimeError("unexpected archive metadata: " + member.name)
            target = destination / member.name
            target.parent.mkdir(parents=True, exist_ok=True)
            # Reject symlink parents even if the symlink target is internal.
            if any(parent.is_symlink() for parent in target.parents if parent != destination.parent):
                raise RuntimeError("symlink archive parent: " + member.name)
            if item["type"] == "symlink":
                if not member.issym() or member.linkname != item["target"]:
                    raise RuntimeError("incorrect link: " + member.name)
                resolved = (target.parent / member.linkname).resolve()
                if not resolved.is_relative_to(destination.resolve()):
                    raise RuntimeError("link escapes extracted root: " + member.name)
                target.symlink_to(member.linkname)
            else:
                if not member.isfile() or member.size != item["size"]:
                    raise RuntimeError("incorrect regular member: " + member.name)
                with archive.extractfile(member) as source, target.open("xb") as stream:
                    shutil.copyfileobj(source, stream, length=1024 * 1024)
                target.chmod(item["mode"])
            seen.add(member.name)
    if seen != set(by):
        raise RuntimeError("incomplete archive")


def namespace(root, task):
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
    for name in ("tmp", "home", "home/nobody", "private", "private/params", "private/logs", "private/cache", "dev/shm"):
        (root / name).mkdir(mode=0o777)
        (root / name).chmod(0o777)
    for path in (root / "work", *(root / "work").rglob("*")):
        if not path.is_symlink():
            os.chown(path, 65534, 65534)
    checked(["mount", "--bind", root / "work/deps", root / "work/deps"])
    checked(["mount", "-o", "remount,bind,ro", root / "work/deps"])
    os.chroot(root)
    os.chdir("/work/source")
    os.setgroups([])
    os.setgid(65534)
    os.setuid(65534)
    env = {"PATH": "/work/bin:/usr/local/bin:/usr/bin:/bin", "HOME": "/home/nobody", "LC_ALL": "C.UTF-8",
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "TMPDIR": "/tmp",
           "PYTHONPATH": "/work/source/opendbc_repo/opendbc/safety/tests/libsafety:/work/deps:/work/source/opendbc_repo:/work/source",
           "NETA_CHARACTERIZATION_MANIFEST": "/work/manifest.json", "NETA_CHARACTERIZATION_OBSERVATIONS": "/work/observations.jsonl",
           "PARAMS_ROOT": "/private/params", "CFIF_PARAM_DIR": "/private/params", "LOG_ROOT": "/private/logs",
           "OPENPILOT_PREFIX": "t5-only", "XDG_CACHE_HOME": "/private/cache", "COMMA_CACHE": "/private/cache",
           "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": "/work/source"}
    os.execve("/usr/bin/python3", ["python3", "-B", "/work/runner.py", "inside", "--task", task], env)


def inside(task):
    source = Path("/work/source")
    result = {"isolation": {"uid": os.getuid(), "gid": os.getgid(), "groups": os.getgroups(),
               "status": Path("/proc/self/status").read_text(), "mounts": Path("/proc/mounts").read_text(),
               "network": Path("/proc/net/dev").read_text(), "devices": sorted(p.name for p in Path("/dev").iterdir()),
               "absent": {p: not Path(p).exists() for p in ("/sys", "/data", "/mnt", "/root")}}, "commands": []}
    assert (os.getuid(), os.getgid(), os.getgroups()) == (65534, 65534, [])
    for folder, pattern in (("selfdrive/carrot/tests", "test_*.py"), ("selfdrive/modeld/tests", "test_model_selection.py"),
                            ("release_support/tests", "test_*.py"), ("tools/optimization/independent_tests", "test_independent.py")):
        result["commands"].append(command(["python3", "-B", "-m", "unittest", "discover", "-s", folder, "-p", pattern], source))
    for name in ("setup_python.sh", "run_q8b.sh"):
        result["commands"].append(command(["bash", "-n", name], source))
    independent_output = Path("/work/output/independent-observations.jsonl")
    result["independent_observations"] = [json.loads(line) for line in independent_output.read_text().splitlines()] if independent_output.exists() else []
    if task == "native":
        repo = source / "opendbc_repo"
        lib = repo / "opendbc/safety/tests/libsafety/libsafety.so"
        # This path is a NEW disposable copy, never the recorded runtime asset.
        result["archived_library_sha256"] = hashlib.sha256(lib.read_bytes()).hexdigest() if lib.exists() else None
        if lib.exists():
            lib.unlink()
        object_file = lib.with_name("safety.os")
        if object_file.exists():
            object_file.unlink()
        result["library_absent_before_build"] = not lib.exists()
        build = command(["python", "-m", "scons", "-B", "opendbc/safety/tests/libsafety/libsafety.so"], repo)
        result["commands"].append(build)
        if build["exit_code"] == 0:
            digest = hashlib.sha256(lib.read_bytes()).hexdigest()
            assert digest == "a90295777f14611dd6572f8d20309e3cc6f92cd39dc9d0d42173ce82dec36b41"
            manifest = load("/work/manifest.json")
            manifest["built_library_sha256"] = digest
            dump("/work/manifest.json", manifest, exclusive=False)
            result["built_library"] = {"sha256": digest, "bytes": lib.stat().st_size, "path": str(lib)}
            result["native_discover"] = command(["python", "-m", "unittest", "discover", "-s", "opendbc/safety/tests/optimization", "-p", "test_*.py"], repo)
            result["original_full"] = command(["python", "-m", "unittest", "-v", "opendbc.safety.tests.test_neta"], repo)
            result["original_replay"] = command(["python", "opendbc/safety/tests/optimization/replay_original_assertions.py"], repo)
            result["actual_load"] = command(["python", "-c", "import hashlib,json; from opendbc.safety.tests.libsafety import libsafety_py as l; print(json.dumps({'loaded_path':l.libsafety_fn,'sha256':hashlib.sha256(open(l.libsafety_fn,'rb').read()).hexdigest()}))"], repo)
            result["observations"] = [json.loads(x) for x in Path("/work/observations.jsonl").read_text().splitlines()]
    successful = all(x["exit_code"] == 0 for x in result["commands"]) and len(result["independent_observations"]) == 5
    if task == "native":
        successful = successful and result.get("native_discover", {}).get("exit_code") == 0 and result.get("actual_load", {}).get("exit_code") == 0
        # Record the actual import/strategy failure from this COMPLETE candidate
        # source. It may reach farther than t5's deliberately sparse native tree.
        successful = successful and result.get("original_full", {}).get("exit_code") == 1
        successful = successful and result.get("original_replay", {}).get("exit_code") == 1 and "FAILED (failures=6)" in result.get("original_replay", {}).get("stderr", "")
    result["passed_limited_scope"] = successful
    result["safety_certified"] = False
    dump("/work/result.json", result)
    return 0 if successful else 1


def private_deps(root):
    # Reuse already-authorized private test packages; do not install or download.
    identity = load(root / "tools/optimization/independent_tests/evidence/run-20261212-t5a/native-candidate.json")
    source = Path(identity["scratch"]) / "root/work/deps"
    if not (source / "SCons").is_dir():
        raise RuntimeError("prepared private native test dependencies unavailable")
    return source


def isolate(root, source_tree, task):
    if sys.platform != "linux" or os.getuid() != 0:
        raise RuntimeError("Linux root namespace/chroot privileges required; no weaker fallback")
    scratch = Path(tempfile.mkdtemp(prefix="q8b-t9-offline-", dir="/var/tmp"))
    tree = scratch / "root/work/source"
    tree.parent.mkdir(parents=True)
    shutil.copytree(source_tree, tree, symlinks=True)
    # Baseline-vs-candidate AST tests require Git blobs. Attach an independent
    # object store fetched locally, never bind the caller's .git into the chroot.
    checked(["git", "-C", tree, "init", "-q"])
    checked(["git", "-C", tree, "fetch", "--no-tags", root, BASE, "HEAD"])
    commit = checked(["git", "-C", root, "rev-parse", "HEAD"]).strip()
    checked(["git", "-C", tree, "update-ref", "refs/heads/candidate", commit])
    checked(["git", "-C", tree, "symbolic-ref", "HEAD", "refs/heads/candidate"])
    shutil.copytree(private_deps(root), tree.parent / "deps", symlinks=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copyfile(root / REL, tree.parent / "runner.py")
    # Existing independent tests write this exact private path. Prepare it
    # before namespace() recursively assigns /work ownership to uid/gid 65534.
    (tree.parent / "output").mkdir(mode=0o700)
    (tree.parent / "bin").mkdir()
    (tree.parent / "bin/python").symlink_to("/usr/bin/python3")
    v = verifier(root)
    sources = [x for x in v.rows(tree) if x["path"].startswith("opendbc_repo/")]
    dump(tree.parent / "manifest.json", {"baseline_commit": BASE, "source_manifest_sha256": v.sha(v.canonical(sources))})
    result = command(["unshare", "--mount", "--net", "--pid", "--fork", "python3", tree.parent / "runner.py",
                      "namespace", "--root", scratch / "root", "--task", task])
    receipt = {"scratch": str(scratch), "namespace_command": result,
               "source_manifest_sha256": v.sha(v.canonical(v.rows(source_tree)))}
    if (tree.parent / "result.json").exists():
        receipt["result"] = load(tree.parent / "result.json")
    return receipt


def isolated_tests(root, out):
    if out.exists():
        raise RuntimeError("exclusive new receipt required")
    # git archive restores exact link text/mode from the stable candidate commit.
    scratch = Path(tempfile.mkdtemp(prefix="q8b-t9-source-", dir="/var/tmp"))
    archive = subprocess.check_output(["git", "-C", str(root), "archive", "HEAD"])
    source = scratch / "source"
    source.mkdir()
    manifest = load(root / "docs/optimization/candidate-manifest.json")
    recorded_links = {x["path"]: x["target"] for x in manifest["files"] if x["type"] == "symlink"}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        def filter_member(member, destination):
            checked_member = tarfile.data_filter(member, destination)
            if member.issym():
                assert recorded_links[member.name] == member.linkname
                checked_member = checked_member.replace(linkname=member.linkname)
            return checked_member
        tar.extractall(source, filter=filter_member)
    commit = checked(["git", "-C", root, "rev-parse", "HEAD"]).strip()
    receipt = {"source_commit": commit,
               "source_manifest_sha256": verifier(root).sha(verifier(root).canonical(verifier(root).rows(source))),
               "source_layout_verify": command(
                   ["python3", "-B", str(source / "docs/optimization/verify_candidate.py"),
                    "--root", str(source), "--source-only"], source)}
    # This is deliberately before private dependency setup/chroot/native work:
    # a source archive with a bad mode/hash must not start any later test.
    if receipt["source_layout_verify"]["exit_code"] != 0:
        dump(out, receipt)
        print(json.dumps({"exit_code": receipt["source_layout_verify"]["exit_code"], "receipt": str(out)}))
        return receipt["source_layout_verify"]["exit_code"]
    receipt.update(isolate(root, source, "native"))
    dump(out, receipt)
    print(json.dumps({"exit_code": receipt["namespace_command"]["exit_code"], "receipt": str(out)}))
    return receipt["namespace_command"]["exit_code"]


def archives(root, out, verify_only, build_a=None, build_b=None):
    v = verifier(root)
    if verify_only:
        receipt = load(out)
        destination = Path(receipt["extractions"]["source" if verify_only == "source-only" else "full"]["path"])
        if not destination.is_dir():
            raise RuntimeError("recorded temporary extraction unavailable; refusing reconstruction")
        argv = ["python3", "-B", str(destination / "docs/optimization/verify_candidate.py"), "--root", str(destination)]
        if verify_only == "source-only":
            argv.append("--source-only")
        result = command(argv, destination)
        receipt.setdefault("fresh_verify_only", []).append(result)
        dump(out, receipt, exclusive=False)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return result["exit_code"]
    if out.exists():
        raise RuntimeError("exclusive new archive receipt required")
    build_a = (build_a or out.parent / "build-a").resolve()
    build_b = (build_b or out.parent / "build-b").resolve()
    a, b = load(build_a / "build.json"), load(build_b / "build.json")
    assert a == b, "reproducible build metadata differs"
    commit = checked(["git", "-C", root, "rev-parse", "HEAD"]).strip()
    assert commit == a["source_commit"]
    manifest = load(root / "docs/optimization/candidate-manifest.json")
    self_file = root / "docs/optimization/candidate-manifest.json"
    files = [*(x for x in manifest["files"] if x.get("distribution", True)), {"path": "docs/optimization/candidate-manifest.json", "type": "file", "mode": 0o644,
             "size": self_file.stat().st_size, "sha256": v.digest(self_file), "asset": False}]
    scratch = Path(tempfile.mkdtemp(prefix="q8b-t9-archives-", dir="/var/tmp"))
    receipt = {"source_commit": commit, "manifest_sha256": v.digest(self_file), "builds_equal": True,
               "build_a": a, "extractions": {}, "git_blob_comparison": []}
    for kind in ("source", "full"):
        name = "q8b-optimization-candidate-" + kind + "-20261212.tar.gz"
        aa, bb = build_a / name, build_b / name
        expected = next(x for x in a["archives"] if x["name"] == name)
        assert v.digest(aa) == v.digest(bb) == expected["sha256"]
        selected = [x for x in files if kind == "full" or not x["asset"]]
        destination = scratch / kind
        safe_extract(aa, destination, selected)
        result = v.verify(destination, kind == "source")
        assert result["passed"], result
        by_path = {item["path"]: item for item in selected}
        actual_files = v.rows(destination)
        for item in actual_files:
            path = destination / item["path"]
            expected_item = by_path[item["path"]]
            item["actual_mode"] = stat.S_IMODE(path.lstat().st_mode)
            item["expected_mode"] = expected_item["mode"]
            item["actual_type"] = "symlink" if path.is_symlink() else "file" if path.is_file() else "other"
            item["expected_type"] = expected_item["type"]
            item["metadata_matched"] = item["actual_mode"] == item["expected_mode"] and item["actual_type"] == item["expected_type"]
            if path.is_symlink():
                item["actual_target"] = os.readlink(path)
                item["expected_target"] = expected_item["target"]
                item["metadata_matched"] = item["metadata_matched"] and item["actual_target"] == item["expected_target"]
            assert item["metadata_matched"], item["path"]
        receipt["extractions"][kind] = {"path": str(destination), "archive_sha256": expected["sha256"],
                                          "files": actual_files, "verification": result}
    source = Path(receipt["extractions"]["source"]["path"])
    for line in subprocess.check_output(["git", "-C", str(root), "ls-tree", "-rz", commit]).split(b"\0")[:-1]:
        meta, raw_name = line.split(b"\t", 1)
        mode, _, oid = meta.decode().split()
        name = raw_name.decode()
        path = source / name
        raw = os.readlink(path).encode() if mode == "120000" else path.read_bytes()
        original = subprocess.check_output(["git", "-C", str(root), "cat-file", "blob", oid])
        assert raw == original, name
        assert mode == "120000" or (path.stat().st_mode & 0o777) == (0o755 if mode == "100755" else 0o644), name
        receipt["git_blob_comparison"].append({"path": name, "git_mode": mode, "git_blob": oid, "sha256": v.sha(raw), "matched": True})
    # Rerun applicable tests on the newly unpacked source; no on-device chain.
    receipt["unpacked_regression"] = isolate(root, source, "regression")
    receipt["passed"] = receipt["unpacked_regression"]["namespace_command"]["exit_code"] == 0
    dump(out, receipt)
    print(json.dumps({"passed": receipt["passed"], "source_commit": commit, "receipt": str(out), "temporary_root": str(scratch)}))
    return 0 if receipt["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("legacy-check", "isolated-tests", "archives", "namespace", "inside"))
    parser.add_argument("--root", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--build-a", type=Path)
    parser.add_argument("--build-b", type=Path)
    parser.add_argument("--verify-only", choices=("source-only", "full"))
    parser.add_argument("--task", choices=("native", "regression"), default="native")
    args = parser.parse_args()
    if args.mode == "inside":
        return inside(args.task)
    if args.mode == "namespace" and args.root is None:
        parser.error("namespace requires its explicit disposable --root")
    # Internal inside mode has no repository root argument. All host operations
    # resolve the ordinary script layout only after that mode is dispatched.
    root = (args.root or Path(__file__).resolve().parents[2]).resolve()
    if args.mode == "namespace":
        return namespace(root, args.task)
    if not args.out:
        parser.error("--out required")
    out = args.out.resolve()
    if args.mode == "legacy-check":
        return legacy(root, out)
    if args.mode == "isolated-tests":
        return isolated_tests(root, out)
    return archives(root, out, args.verify_only, args.build_a, args.build_b)


if __name__ == "__main__":
    raise SystemExit(main())
