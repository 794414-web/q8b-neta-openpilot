#!/usr/bin/env python3
"""Read-only candidate inventory verification; no project imports or hardware."""
from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess

BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
MANIFEST = "docs/optimization/candidate-manifest.json"
INPUTS = "docs/optimization/candidate-inputs.json"
T12_REPORT = "docs/optimization/runtime-review-round-2.md"
T12_SHA = "c39248553d0e3d372d54a0fe375453e5a66371d47cd744d38dfb18d49cc208f6"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def safe_path(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not name or str(path) != name or "\\" in name:
        raise ValueError("unsafe/noncanonical inventory path: " + name)
    return name


def rows(root):
    result = []
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/") or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            raw = os.readlink(path).encode("utf-8")
            result.append({"path": rel, "kind": "symlink", "bytes": len(raw), "sha256": sha(raw)})
        elif path.is_file():
            result.append({"path": rel, "kind": "file", "bytes": path.stat().st_size, "sha256": digest(path)})
    return result


def original_projection(items):
    # This is t12's published ordering, not the canonical() ordering above.
    return [{"bytes": x["bytes"], "kind": x["kind"], "path": x["path"], "sha256": x["sha256"]} for x in items]


def preservation(root):
    evidence = load(root / INPUTS)
    frozen = evidence["t12_tree"]
    baseline_links = evidence["baseline_symlinks"]
    encoded = json.dumps(original_projection(frozen), ensure_ascii=False, separators=(",", ":")).encode()
    assert len(frozen) == 4568 and sum(x["bytes"] for x in frozen) == 1016684679
    assert sha(encoded) == T12_SHA
    allowed = evidence["authorized_document_changes"]
    checked = 0
    for entry in [*frozen, evidence["t12_report"]]:
        path = root / entry["path"]
        if entry["path"] in allowed:
            original = base64.b64decode(allowed[entry["path"]]["original_bytes_base64"], validate=True)
            assert len(original) == entry["bytes"] and sha(original) == entry["sha256"]
            assert digest(path) == allowed[entry["path"]]["candidate_sha256"]
        else:
            expected_link = baseline_links.get(entry["path"])
            if entry["kind"] == "symlink" or expected_link is not None:
                raw = os.readlink(path).encode("utf-8") if path.is_symlink() else path.read_bytes()
                if expected_link is not None:
                    assert raw == expected_link.encode("utf-8"), entry["path"]
                assert len(raw) == entry["bytes"] and sha(raw) == entry["sha256"], entry["path"]
            else:
                assert path.is_file() and not path.is_symlink(), entry["path"]
                assert path.stat().st_size == entry["bytes"] and digest(path) == entry["sha256"], entry["path"]
        checked += 1
    requirements = load(root / "docs/optimization/requirements-identity.json")
    for entry in requirements["frozen_artifacts"]:
        assert digest(root / entry["path"]) == entry["sha256"], entry["path"]
    for name in ("assets.json", "untracked-preserved.json"):
        for entry in load(root / "docs/optimization/evidence/baseline" / name):
            assert digest(root / entry["path"]) == entry["sha256"], entry["path"]
    return {"passed": True, "t12_paths_and_report": checked, "t12_tree_sha256": T12_SHA,
            "requirements": len(requirements["frozen_artifacts"]), "assets": 122,
            "initial_untracked": 30, "authorized_document_changes": sorted(allowed),
            "tool_delivery_gate": "incomplete: 200-path cap, stale historical bindings and old contract snapshot; not cleared"}


def verify(root, source_only=False, placeholders=False):
    manifest = load(root / MANIFEST)
    errors, warnings = [], []
    checked = 0
    names = set()
    for item in manifest["files"]:
        name = safe_path(item["path"])
        if name in names:
            raise ValueError("duplicate inventory member: " + name)
        names.add(name)
        if not item.get("distribution", True) or (source_only and item["asset"]):
            continue
        path = root / name
        try:
            if item["type"] == "symlink":
                if (placeholders or os.name == "nt") and not path.is_symlink():
                    assert path.read_bytes() == item["target"].encode(), "link placeholder differs"
                    warnings.append(name + ": Windows placeholder accepted only for working-tree inspection")
                else:
                    assert path.is_symlink() and os.readlink(path) == item["target"], "incorrect symlink text"
                    if not source_only:
                        assert path.exists(), "broken full-payload link"
            else:
                assert path.is_file() and not path.is_symlink(), "missing regular file"
                assert path.stat().st_size == item["size"] and digest(path) == item["sha256"], "size/hash differs"
                if os.name != "nt":
                    assert path.stat().st_mode & 0o777 == item["mode"], "mode differs"
                if path.suffix == ".py" and not item["asset"]:
                    raw = path.read_bytes()
                    if b"future_fstrings" in raw[:200]:
                        raw = raw.decode("utf-8-sig").replace("coding: future_fstrings", "coding: utf-8", 1).replace("coding=future_fstrings", "coding=utf-8", 1)
                    try:
                        ast.parse(raw, filename=name)
                    except (SyntaxError, ValueError, UnicodeError):
                        if not item.get("syntax_fragment"):
                            raise
                        warnings.append(name + ": frozen archived syntax fragment")
            checked += 1
        except (OSError, AssertionError, SyntaxError, ValueError, UnicodeError) as exc:
            errors.append(name + ": " + str(exc))
    packaged = [x for x in manifest["files"] if x.get("distribution", True) and (not source_only or not x["asset"])]
    expected = {x["path"] for x in packaged} | {MANIFEST}
    actual = {x["path"] for x in rows(root)}
    # A source checkout may carry unchanged old assets and separately preserved
    # user runtime assets. Neither category is required in the source archive.
    permitted = expected | {x["path"] for x in manifest["files"] if not x.get("distribution", True)}
    if source_only:
        permitted |= {x["path"] for x in manifest["files"] if x["asset"]}
    errors += ["unlisted file: " + x for x in sorted(actual - permitted)]
    errors += ["missing inventory member: " + x for x in sorted(expected - actual)]
    return {"passed": not errors, "source_only": source_only, "checked": checked,
            "manifest_sha256": digest(root / MANIFEST), "errors": errors, "warnings": warnings,
            "scope": "candidate file/hash/mode/link/Python syntax only; no runtime, installation or vehicle certification"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--source-only", action="store_true")
    parser.add_argument("--preservation-only", action="store_true")
    parser.add_argument("--allow-windows-placeholders", action="store_true")
    args = parser.parse_args()
    result = preservation(args.root.resolve()) if args.preservation_only else verify(args.root.resolve(), args.source_only, args.allow_windows_placeholders)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
