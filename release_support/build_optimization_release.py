#!/usr/bin/env python3
"""Deterministic candidate source/full archives from a clean, committed inventory.

This never changes the historical release manifest, downloads assets or starts OP.
The manifest excludes its own hash. The external build receipt binds its bytes and
the actual source commit, avoiding commit/hash self-reference.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile


def git(root, *argv):
    return subprocess.check_output(["git", "-C", str(root), *argv])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root, out = args.root.resolve(), args.out.resolve()
    if out.exists():
        parser.error("exclusive new output directory required; refusing overwrite")
    # Resolve identities before copying any payload. Avoid revision suffix
    # quoting differences in Git-for-Windows command wrappers.
    commit = git(root, "rev-parse", "HEAD").decode().strip()
    source_tree = git(root, "show", "-s", "--format=%T", "HEAD").decode().strip()
    spec = importlib.util.spec_from_file_location("candidate_inventory", root / "docs/optimization/verify_candidate.py")
    v = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v)
    manifest = v.load(root / v.MANIFEST)
    tracked = git(root, "ls-files", "-z").decode().split("\0")[:-1]
    changed = git(root, "diff", "--name-only", "HEAD", "-z").decode().split("\0")[:-1]
    if changed:
        parser.error("stable committed source required; tracked source differs from HEAD")
    expected = {x["path"] for x in manifest["files"] if x.get("distribution", True) and not x["asset"]} | {v.MANIFEST}
    if set(tracked) != expected:
        raise RuntimeError("Git source membership differs from complete candidate inventory")
    untracked = set(git(root, "ls-files", "--others", "--exclude-standard", "-z").decode().split("\0")[:-1])
    asset_paths = {x["path"] for x in manifest["files"] if x["asset"]}
    if untracked - asset_paths:
        raise RuntimeError("untracked non-asset path is not in the source commit: " + ", ".join(sorted(untracked - asset_paths)[:10]))
    index = {}
    for line in git(root, "ls-tree", "-rz", "HEAD").split(b"\0")[:-1]:
        meta, name = line.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        index[name.decode()] = (mode, oid)
    inputs = v.preservation(root)
    files = [x for x in manifest["files"] if x.get("distribution", True)]
    raw_manifest = (root / v.MANIFEST).read_bytes()
    files.append({"path": v.MANIFEST, "type": "file", "mode": 0o644, "size": len(raw_manifest), "sha256": v.sha(raw_manifest), "asset": False})
    for item in files:
        path = root / item["path"]
        if item["type"] == "symlink":
            raw = item["target"].encode()
            if path.is_symlink():
                assert os.readlink(path).encode("utf-8") == raw, item["path"]
            else:
                assert path.read_bytes() == raw, item["path"]
        else:
            assert path.stat().st_size == item["size"] and v.digest(path) == item["sha256"], item["path"]
        if not item["asset"]:
            mode, oid = index[item["path"]]
            assert mode == ("120000" if item["type"] == "symlink" else "100755" if item["mode"] & 0o111 else "100644"), item["path"]
            original = git(root, "cat-file", "blob", oid)
            current = item["target"].encode() if item["type"] == "symlink" else (root / item["path"]).read_bytes()
            assert original == current, item["path"]
    out.mkdir(parents=True, exist_ok=False)
    receipts = []
    for label in ("source", "full"):
        name = "q8b-optimization-candidate-" + label + "-20261212.tar.gz"
        selected = sorted((x for x in files if label == "full" or not x["asset"]), key=lambda x: x["path"])
        destination = out / name
        with destination.open("xb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0, compresslevel=6) as compressed:
                with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as archive:
                    for item in selected:
                        info = tarfile.TarInfo(item["path"])
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mtime = 0
                        info.mode = item["mode"]
                        if item["type"] == "symlink":
                            info.type = tarfile.SYMTYPE
                            info.linkname = item["target"]
                            archive.addfile(info)
                        else:
                            info.size = item["size"]
                            with (root / item["path"]).open("rb") as stream:
                                archive.addfile(info, stream)
        receipts.append({"name": name, "bytes": destination.stat().st_size, "sha256": v.digest(destination),
                         "members": len(selected), "logical_regular_bytes": sum(x["size"] for x in selected if x["type"] == "file")})
    receipt = {"source_commit": commit, "source_tree": source_tree,
               "manifest_sha256": v.sha(raw_manifest), "candidate_files": len(files), "archives": receipts,
                "format": "sorted POSIX paths; uid/gid/mtime=0; recorded modes/link text; PAX; gzip level6 mtime0 empty filename",
                "preserved_external_paths": sum(not x.get("distribution", True) for x in manifest["files"]),
                "release_assets_outside_git": len(asset_paths), "visible_preserved_untracked_assets": len(untracked),
               "fresh_network_download": "not measured; these are newly built local archive bytes", "preservation": inputs}
    (out / "build.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
