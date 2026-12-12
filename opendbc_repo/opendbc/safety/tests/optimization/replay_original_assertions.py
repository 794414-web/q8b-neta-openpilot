#!/usr/bin/env python3
"""Replay only the original NETA class's seven explicit assertion methods.

This is ADDITIONAL evidence, never a replacement for running test_neta.py. The
unmodified full command is separately retained, including its import failure.
We compile the unchanged method AST with unittest.TestCase as the isolated base
so unrelated CANPacker -> Hyundai -> native Params imports are unnecessary.
Inherited PandaSafetyTest methods are NOT covered by this replay. Assertion
failures keep their real nonzero exit code; there are no xfail/skip conversions.
"""
import ast
import hashlib
import json
from pathlib import Path
import unittest

from opendbc.car.structs import CarParams
from opendbc.safety.tests.libsafety import libsafety_py

source = Path(__file__).resolve().parents[1] / "test_neta.py"
tree = ast.parse(source.read_text(encoding="utf-8"))
original = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "TestNetaSafety")
methods = [node for node in original.body if isinstance(node, ast.FunctionDef)]
constants = [node for node in tree.body if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "ACCEL_ENC_BIAS" for t in node.targets)]
scope = {"CarParams": CarParams, "libsafety_py": libsafety_py}
exec(compile(ast.Module(body=constants + methods, type_ignores=[]), str(source), "exec"), scope)
replay = type("TestOriginalNetaExplicitAssertionReplay", (unittest.TestCase,), {node.name: scope[node.name] for node in methods})
print(json.dumps({"scope": "explicit-method-AST-replay-only", "original_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                  "methods": [node.name for node in methods if node.name.startswith("test_")],
                  "inherited_test_coverage": "unknown; see separate full-suite import failure"}), flush=True)
result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(replay))
raise SystemExit(not result.wasSuccessful())
