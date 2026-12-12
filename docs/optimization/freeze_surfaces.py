#!/usr/bin/env python3
"""Freeze literal compatibility surfaces without importing project modules."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "evidence" / "baseline" / "compatibility-surfaces.json"
inputs = {}


def parsed(path):
    data = (ROOT / path).read_bytes()
    inputs[path] = hashlib.sha256(data).hexdigest()
    return ast.parse(data, filename=path)


def literal(tree, name):
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets))
    return ast.literal_eval(node.value)


cfif = parsed("selfdrive/carrot/cfif.py")
base = literal(cfif, "CONFIG_DEFS")
extra = literal(cfif, "APILOT_DEFS")
config = {**base, **extra}
assert all(re.fullmatch(r"[A-Za-z0-9_]{1,64}", key) for key in config)
assert all(v["type"] in {"int", "bool", "enum"} for v in config.values())
models = literal(parsed("selfdrive/modeld/modeld.py"), "MODEL_NAMES")
capnp_path = "cereal/custom.capnp"
raw = (ROOT / capnp_path).read_bytes()
inputs[capnp_path] = hashlib.sha256(raw).hexdigest()
body = re.search(r"struct AmapNavi\s+(@0x[0-9a-f]+)\s*\{([^}]+)\}", raw.decode(), re.S)
fields = [{"name": n, "ordinal": int(o), "type": t} for n, o, t in re.findall(r"(\w+)\s+@(\d+)\s*:\s*(\w+);", body[2])]
assert len(fields) == 15 and [f["ordinal"] for f in fields] == list(range(15))
services_tree = parsed("cereal/services.py")
registry = next(n for n in services_tree.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == "_services")
service_names = [ast.literal_eval(k) for k in registry.value.keys]
result = {
    "captured_at_utc": datetime.now(timezone.utc).isoformat(),
    "source_sha256": inputs,
    "scope": "literal AST/schema extraction only; no project imports, socket, params, hardware or model load",
    "cfif": {"base_definitions": len(base), "apilot_definitions": len(extra), "merged_definitions": len(config), "duplicate_overwritten_keys": sorted(set(base) & set(extra)), "definitions": config},
    "model_names": models,
    "amap_navi": {"schema_id": body[1], "fields": fields},
    "service_names": service_names,
}
OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"cfif_definitions": len(config), "model_directories": len(models), "amap_fields": len(fields), "services": len(service_names)}))
