#!/usr/bin/env python3
"""Read-only Q8B source/asset census. Writes evidence ONLY below this directory.

No project imports, downloads, installs, sockets, devices, manager, or pickle loads.
AST counts are Python-only structural proxies, never a whole-system performance result.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tokenize

BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
TARGETS = (
    "selfdrive/carrot/amap_navi.py", "selfdrive/carrot/carrot_man.py",
    "selfdrive/carrot/carrot_serv.py", "selfdrive/carrot/cfif.py",
    "selfdrive/carrot/config.py", "selfdrive/carrot/blindspot_radar_lib.py",
    "selfdrive/controls/lib/desire_helper.py", "selfdrive/modeld/modeld.py",
    "release_support/verify.py", "release_support/fetch_assets.py",
    "release_support/ci_verify_release.py", "setup_python.sh", "run_q8b.sh",
    "opendbc_repo/opendbc/car/neta/carstate.py",
    "opendbc_repo/opendbc/car/neta/carcontroller.py",
    "opendbc_repo/opendbc/safety/safety/safety_neta.h",
)
FIRST = ("common/", "cereal/", "selfdrive/", "system/", "tools/", "release_support/")
NETA = ("opendbc_repo/opendbc/car/neta/", "opendbc_repo/opendbc/car/neta_l/", "opendbc_repo/opendbc/safety/safety/safety_neta.h", "opendbc_repo/opendbc/safety/tests/test_neta.py")
SOURCE_SUFFIXES = {".py", ".pyx", ".pxd", ".c", ".cc", ".cpp", ".h", ".hpp", ".sh", ".js", ".ts", ".capnp", ".cl", ".s", ".S"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(root, *args, check=True):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if check and result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace"))
    return result


def is_first(path):
    return path.startswith(FIRST + NETA) or "/" not in path


def category(path):
    parts = path.split("/")
    if any(p in {"test", "tests", "examples", "example", "fixtures"} for p in parts) or Path(path).name.startswith("test_"):
        return "tests_examples"
    if any(p in {"autogen", "c_generated_code", "generated"} for p in parts) or Path(path).name.startswith("moc_"):
        return "generated_candidate"
    if Path(path).suffix == ".py" and is_first(path):
        return "authored_business_candidate"
    return "other_source"


def parse_python(data, path):
    if b"future_fstrings" in data[:200]:
        data = data.replace(b"coding: future_fstrings", b"coding: utf-8", 1).replace(b"coding=future_fstrings", b"coding=utf-8", 1)
    tree = ast.parse(data, filename=path)
    # Count syntax statements, not physical lines. Exclude docstring statements.
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first))
    stmt = sum(isinstance(n, ast.stmt) and id(n) not in docs for n in ast.walk(tree))
    decisions = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.While, ast.IfExp, ast.Assert)):
            decisions.append((node.lineno, ast.dump(node.test, include_attributes=False)))
    funcs = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        nodes = []
        def visit(node):
            nodes.append(node)
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    continue
                visit(child)
        for item in fn.body:
            visit(item)
        # Defined CC proxy: 1 + if/for/while/except/conditional-expression + bool operands-1
        # + comprehension generators + comprehension filters + non-wildcard match cases.
        cc = 1
        for n in nodes:
            if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)):
                cc += 1
            if isinstance(n, ast.BoolOp):
                cc += len(n.values) - 1
            if isinstance(n, ast.comprehension):
                cc += 1 + len(n.ifs)
            if isinstance(n, ast.match_case) and not (isinstance(n.pattern, ast.MatchAs) and n.pattern.pattern is None):
                cc += 1
        funcs.append({"name": fn.name, "line": fn.lineno, "cc_proxy": cc})
    token_lines = set()
    for tok in tokenize.tokenize(io.BytesIO(data).readline):
        if tok.type not in {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER}:
            token_lines.update(range(tok.start[0], tok.end[0] + 1))
    return {"ast_statements_excluding_docstrings": stmt, "token_bearing_physical_lines_including_strings": len(token_lines), "functions": funcs}, decisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--ref", default=BASE)
    parser.add_argument("--label", default="baseline")
    args = parser.parse_args()
    root = args.root.resolve()
    out = Path(__file__).resolve().parent / "evidence" / args.label
    if not args.label or any(x not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for x in args.label):
        raise SystemExit("label must be one ASCII path component")
    out.mkdir(parents=True, exist_ok=True)
    ref = git(root, "rev-parse", args.ref).stdout.decode().strip()
    entries = []
    for raw in git(root, "ls-tree", "-rz", ref).stdout.split(b"\0"):
        if not raw:
            continue
        meta, name = raw.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        entries.append({"path": name.decode("utf-8"), "mode": mode, "kind": kind, "git_oid": oid})
    # Read immutable Git objects; working-tree symlink stubs do not affect source counts.
    proc = subprocess.Popen(["git", "-C", str(root), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    def blob(oid):
        proc.stdin.write((oid + "\n").encode())
        proc.stdin.flush()
        header = proc.stdout.readline().decode().split()
        if len(header) != 3 or header[1] != "blob":
            raise RuntimeError("unexpected git cat-file header")
        length = int(header[2])
        data = proc.stdout.read(length)
        if len(data) != length or proc.stdout.read(1) != b"\n":
            raise RuntimeError("short git blob")
        return data
    metrics, duplicate = [], defaultdict(list)
    input_rows = []
    by_suffix = Counter()
    for entry in entries:
        if entry["kind"] != "blob":
            continue
        path = entry["path"]
        data = blob(entry["git_oid"])
        entry["bytes"] = len(data)
        entry["sha256"] = sha(data)
        if entry["mode"] == "120000":
            entry["link_text"] = data.decode("utf-8")
            continue
        if Path(path).suffix not in SOURCE_SUFFIXES and Path(path).name not in {"SConstruct", "SConscript"}:
            continue
        by_suffix[Path(path).suffix or Path(path).name] += 1
        row = {"path": path, "sha256": sha(data), "bytes": len(data), "first_party_by_frozen_rule": is_first(path), "category": category(path), "target": path in TARGETS, "physical_lines": len(data.splitlines())}
        if Path(path).suffix == ".py":
            try:
                stats, decisions = parse_python(data, path)
                row.update(stats)
                for line, tree_dump in decisions:
                    duplicate[sha(tree_dump.encode())].append({"path": path, "line": line, "first_party": is_first(path), "business_candidate": category(path) == "authored_business_candidate", "target": path in TARGETS})
            except (SyntaxError, UnicodeError, ValueError, LookupError, tokenize.TokenError) as exc:
                row["parse_error"] = str(exc)
        metrics.append(row)
        input_rows.append(path + "\0" + row["sha256"] + "\n")
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("git cat-file failed")
    manifest = json.loads((root / "release_support/files.json").read_text(encoding="utf-8"))
    assets = []
    for item in manifest["files"]:
        if not item.get("asset"):
            continue
        p = root / item["path"]
        result = {**item, "tracked_at_ref": item["path"] in {e["path"] for e in entries}}
        if p.is_symlink():
            result["observed_type"] = "symlink"
            result["match"] = False
        elif p.is_file():
            h = hashlib.sha256()
            with p.open("rb") as stream:
                for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
                    h.update(block)
            result.update(observed_type="file", observed_size=p.stat().st_size, observed_sha256=h.hexdigest())
            result["match"] = result["observed_size"] == item["size"] and result["observed_sha256"] == item["sha256"]
        else:
            result.update(observed_type="missing", match=False)
        assets.append(result)
    status = git(root, "status", "--porcelain=v1", "--untracked-files=all").stdout.decode("utf-8")
    untracked = []
    for raw in git(root, "ls-files", "--others", "--exclude-standard", "-z").stdout.split(b"\0"):
        if not raw:
            continue
        name = raw.decode("utf-8")
        if name.startswith("docs/optimization/"):
            continue
        p = root / name
        # All starting untracked files are retained; a separate asset ledger holds hashes.
        untracked.append({"path": name, "bytes": p.lstat().st_size, "sha256": sha(p.read_bytes()) if p.is_file() and not p.is_symlink() else None, "listed_asset": any(a["path"] == name for a in assets)})
    scopes = {}
    for name, predicate in {
        "global_all_tracked_python": lambda r: True,
        "first_party_all_python": lambda r: r["first_party_by_frozen_rule"],
        "first_party_authored_business_candidate_python": lambda r: r["category"] == "authored_business_candidate",
        "target_all_python": lambda r: r["target"],
    }.items():
        selected = [r for r in metrics if r["path"].endswith(".py") and predicate(r)]
        functions = [dict(f, path=r["path"]) for r in selected for f in r.get("functions", [])]
        groups = [[d for d in ds if any(r["path"] == d["path"] for r in selected)] for ds in duplicate.values()]
        groups = [g for g in groups if len(g) > 1]
        scopes[name] = {"files": len(selected), "parse_failures": sum("parse_error" in r for r in selected), "ast_statements_excluding_docstrings": sum(r.get("ast_statements_excluding_docstrings", 0) for r in selected), "functions": len(functions), "cc_proxy_sum": sum(f["cc_proxy"] for f in functions), "cc_proxy_max": max((f["cc_proxy"] for f in functions), default=0), "duplicate_condition_ast_groups": len(groups), "duplicate_condition_ast_extra_occurrences": sum(len(g) - 1 for g in groups), "semantic_duplicate_decisions": "unknown: AST equality is a candidate, not a shared-policy finding", "multi_language_effective_business_logic": "unknown: non-Python language parsers/ownership adjudication pending"}
    commands = {}
    for key, command in {"head": ["rev-parse", "HEAD"], "branch": ["branch", "--show-current"], "remotes": ["remote", "-v"], "all_refs": ["show-ref"], "status": ["status", "--porcelain=v1", "--untracked-files=all"], "tracked_diff": ["diff", "--binary", "HEAD"], "tracked_staged_diff": ["diff", "--cached", "--binary", "HEAD"], "tracked_files": ["ls-files", "-s"], "git_storage": ["count-objects", "-v"]}.items():
        receipt = git(root, *command, check=False)
        commands[key] = {"argv": ["git", *command], "exit_code": receipt.returncode, "stdout": receipt.stdout.decode("utf-8", "replace"), "stderr": receipt.stderr.decode("utf-8", "replace")}
    expected_bytes = sum(a["size"] for a in assets)
    models_bytes = sum(a["size"] for a in assets if a["path"].endswith((".pkl", ".onnx")))
    summary = {"format": 1, "captured_at_utc": datetime.now(timezone.utc).isoformat(), "ref": ref, "environment": {"system": platform.platform(), "machine": platform.machine(), "python": sys.version, "executable": sys.executable}, "source_input_sha256": sha("".join(sorted(input_rows)).encode()), "script_sha256": sha(Path(__file__).read_bytes()), "tracked_entries": len(entries), "tracked_regular_bytes": sum(e.get("bytes", 0) for e in entries if e["mode"] != "120000"), "source_files_by_suffix": dict(sorted(by_suffix.items())), "manifest_sha256": sha((root / "release_support/files.json").read_bytes()), "manifest_entries": len(manifest["files"]), "asset_count": len(assets), "asset_matching": sum(a["match"] for a in assets), "asset_expected_bytes": expected_bytes, "model_pkl_onnx_bytes": models_bytes, "runtime_archive": json.loads((root / "release_support/assets.json").read_text()), "starting_non_document_untracked_count": len(untracked), "scopes": scopes, "runtime_metrics": {k: "unknown: no workload executed; Windows census only" for k in ("rss", "pss", "peak_rss", "cpu_seconds", "cpu_percent", "threads", "throughput", "p95", "p99", "allocated_disk", "full_download_bytes")}, "commands": commands}
    for name, content in {"summary.json": summary, "git-tree.json": entries, "assets.json": assets, "untracked-preserved.json": untracked, "source-metrics.json": metrics, "duplicate-condition-candidates.json": [{"condition_sha256": k, "occurrences": v} for k, v in sorted(duplicate.items()) if len(v) > 1]}.items():
        (out / name).write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "starting-tracked.patch").write_text(commands["tracked_diff"]["stdout"], encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("ref", "tracked_entries", "manifest_entries", "asset_count", "asset_matching", "asset_expected_bytes", "model_pkl_onnx_bytes", "starting_non_document_untracked_count", "scopes")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
