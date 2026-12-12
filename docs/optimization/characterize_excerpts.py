#!/usr/bin/env python3
"""Synthetic characterization of selected pure AST excerpts; no project imports.

Does NOT run constructors, sockets, hardware, modeld, manager, or native code.
Observed behavior is a baseline witness, not a correctness/vehicle sign-off.
"""
import ast
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import threading
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "evidence" / "baseline" / "contract-witnesses.json"
inputs = {}


def function(path, class_name, name, namespace):
    raw = (ROOT / path).read_bytes()
    inputs[path] = hashlib.sha256(raw).hexdigest()
    tree = ast.parse(raw, filename=path)
    scope = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name).body if class_name else tree.body
    node = next(n for n in scope if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    # Selected excerpts have no decorators or evaluated argument defaults.
    assert not node.decorator_list and not node.args.defaults and not node.args.kw_defaults
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), path, "exec"), namespace)
    return namespace[name]


traces = []
ns = {"lock": threading.Lock(), "print": lambda *args, **kwargs: None}
update = function("selfdrive/carrot/amap_navi.py", "AmapNaviServ", "_update_command", ns)
service = SimpleNamespace(shared_data=SimpleNamespace(cmd_index=-1, remote_cmd="", remote_arg=""))
for label, packet in (
    ("turn-left", {"cmd": "TURN", "arg": "LEFT_TURN", "index": 11}),
    ("heartbeat-does-not-replay", {"resp": "heartbeat", "index": 12}),
    ("keep-does-not-replay", {"cmd": "TURN", "arg": "KEEP", "index": 13}),
    ("duplicate-index", {"cmd": "TURN", "arg": "LEFT_TURN", "index": 11}),
    ("older-index-baseline-has-no-monotonic-gate", {"cmd": "LANECHANGE", "arg": "RIGHT", "index": 10}),
    ("missing-index-synthesizes-next", {"cmd": "TURN", "arg": "RIGHT"}),
    ("unknown-direction-passes-through", {"cmd": "TURN", "arg": "BOGUS", "index": 14}),
    ("detect-is-not-amap-command", {"cmd": "DETECT", "arg": "Red Light,0.1,0.1,0.9", "index": 15}),
):
    before = vars(service.shared_data).copy()
    update(service, packet, "192.0.2.10")
    after = vars(service.shared_data).copy()
    traces.append({"name": label, "scope": "synthetic isolated method", "input": packet, "before": before, "observed": after})
assert traces[0]["observed"] == {"cmd_index": 11, "remote_cmd": "LANECHANGE", "remote_arg": "LEFT"}
assert traces[1]["before"] == traces[1]["observed"]
assert traces[2]["before"] == traces[2]["observed"]
assert traces[4]["observed"]["cmd_index"] == 10
assert traces[5]["observed"]["cmd_index"] == 11
assert traces[6]["observed"]["remote_arg"] == "BOGUS"
assert traces[7]["before"] == traces[7]["observed"]

side = function("selfdrive/controls/lib/desire_helper.py", None, "amap_side_flags", {})
for value in (None, SimpleNamespace(leftBlind=1, rightBlind=0, lineValid=True), SimpleNamespace(leftBlind=8, rightBlind=8, lineValid=False), SimpleNamespace(leftBlind=16, rightBlind=32, lineValid=True)):
    observed = side(value)
    traces.append({"name": "amap-side-flags", "scope": "synthetic isolated function", "input": None if value is None else vars(value), "observed": observed})
assert side(SimpleNamespace(leftBlind=8, rightBlind=8, lineValid=False)) == (False, False, False, False)
assert side(SimpleNamespace(leftBlind=16, rightBlind=32, lineValid=True)) == (False, False, False, False)

# The actual ModelState initialization cannot be executed without GPU/native work.
# Prove the binding mechanism with the exact selected assignment in main().
path = "selfdrive/modeld/modeld.py"
raw = (ROOT / path).read_bytes()
inputs[path] = hashlib.sha256(raw).hexdigest()
tree = ast.parse(raw, filename=path)
main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
assignment = next(n for n in main.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) and n.value.func.id == "get_model_paths")
assert not any(isinstance(n, ast.Global) for n in ast.walk(main))
names = [n.id for n in assignment.targets[0].elts]
binding_ns = {name: "default/" + name for name in names}
binding_ns["get_model_paths"] = lambda: tuple("selected/" + name for name in names)
probe = ast.FunctionDef(name="binding_probe", args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]), body=[deepcopy(assignment), ast.Return(value=ast.Tuple(elts=[ast.Name(id=name, ctx=ast.Load()) for name in names], ctx=ast.Load()))], decorator_list=[])
exec(compile(ast.fix_missing_locations(ast.Module(body=[probe], type_ignores=[])), "modeld-binding-excerpt", "exec"), binding_ns)
local_values = binding_ns["binding_probe"]()
global_values = tuple(binding_ns[name] for name in names)
assert local_values != global_values
traces.append({"name": "model-path-local-versus-global", "scope": "synthetic exact-assignment binding excerpt; no model load", "selected_locals": local_values, "observed_globals": global_values, "assignment_line": assignment.lineno})

result = {"captured_at_utc": datetime.now(timezone.utc).isoformat(), "inputs_sha256": inputs, "scope": "synthetic AST excerpts only, not imported modules or full processes", "hardware_opened": False, "socket_opened": False, "project_imported": False, "passed": True, "traces": traces}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"passed": True, "traces": len(traces), "scope": result["scope"]}))
