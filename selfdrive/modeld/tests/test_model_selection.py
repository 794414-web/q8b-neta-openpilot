"""Offline path/handoff tests: execute production AST with fake infrastructure leaves.

Never import modeld (its imports initialize native/GPU dependencies), write Params,
create VisionIPC, or unpickle release assets. ModelState itself is not mocked: its
real constructor and the real main prefix run against temporary files and fake
array/frame/pickle leaves. The main prefix ends immediately after construction.
"""
import ast
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "modeld.py"
NAMES = ("driving_vision_tinygrad.pkl", "driving_policy_tinygrad.pkl",
         "driving_vision_metadata.pkl", "driving_policy_metadata.pkl")
# Independent expected mapping: a missing/renamed model entry must fail this test.
EXPECTED_DIRS = ("0-tr16", "1-dtr", "2-firehose", "3-gwm", "4-pp", "5-ds", "6-dsv2", "7-wmi", "8-cd210")


class FakeArray:
  def __init__(self, shape, dtype):
    self.shape, self.dtype = tuple(shape) if isinstance(shape, (tuple, list)) else (shape,), dtype


class FakeTensor:
  def __init__(self, value, device):
    self.value, self.device = value, device

  def realize(self):
    return self


def offline_namespace(models, raw):
  tree = ast.parse(SOURCE.read_bytes(), filename=str(SOURCE))
  keep_functions = {"get_model_paths", "load_model_pickle"}
  keep_classes = {"InputQueues", "ModelState"}
  keep_assignments = {"MODEL_NAMES", "VISION_PKL_PATH", "POLICY_PKL_PATH", "VISION_METADATA_PATH", "POLICY_METADATA_PATH"}
  nodes = [ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)]
  for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in keep_functions:
      nodes.append(node)
    elif isinstance(node, ast.ClassDef) and node.name in keep_classes:
      nodes.append(node)
    elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in keep_assignments for t in node.targets):
      nodes.append(node)
  main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
  end = next(i for i, n in enumerate(main.body) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
             and isinstance(n.value.func, ast.Name) and n.value.func.id == "ModelState")
  # Keep the exact production call, including its argument binding. Only stop the
  # hardware/message loop after ModelState has consumed the chosen files.
  main.body = main.body[:end + 1] + [ast.Return(value=ast.Name(id="model", ctx=ast.Load()))]
  nodes.append(main)
  log = SimpleNamespace(warning=lambda *a, **k: None, bind=lambda *a, **k: None)
  ns = {
    "__file__": str(models.parent / "modeld.py"), "Path": Path, "os": os,
    "Params": lambda: SimpleNamespace(get=lambda key: raw),
    "np": SimpleNamespace(zeros=lambda shape, dtype: FakeArray(shape, dtype), float32="float32"),
    "DrivingModelFrame": lambda context, ratio: (context, ratio), "Tensor": FakeTensor,
    "ModelConstants": SimpleNamespace(MODEL_RUN_FREQ=20, MODEL_CONTEXT_FREQ=20, N_FRAMES=2, DESIRE_LEN=8),
    "Parser": lambda: "parser", "cloudlog": log, "sentry": SimpleNamespace(set_tag=lambda *a: None),
    "setproctitle": lambda *a: None, "config_realtime_process": lambda *a: None,
    "PROCESS_NAME": "offline-test", "USBGPU": True,
    "time": SimpleNamespace(monotonic=lambda: 0), "CLContext": lambda: "fake-context",
  }
  exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(SOURCE), "exec"), ns)
  return ns


def metadata(label, policy=False):
  return {"input_shapes": {"desire_pulse": (1, 2, 8), "features_buffer": (1, 2, 4)} if policy else {label: (1, 12, 128, 256)},
          "output_slices": {label: slice(0, 4)}, "output_shapes": {"outputs": (1, 4)}}


class TestModelSelection(unittest.TestCase):
  def setUp(self):
    self.temp = tempfile.TemporaryDirectory()
    self.addCleanup(self.temp.cleanup)
    self.models = Path(self.temp.name) / "models"
    for base in [self.models, *(self.models / name for name in EXPECTED_DIRS)]:
      base.mkdir(parents=True)
      for name in NAMES:
        (base / name).write_bytes(b"synthetic fixture; never unpickled")

  def construct(self, raw, *, expected=None, direct=False, load_error=None, bad_metadata=None):
    ns = offline_namespace(self.models, raw)
    opened = []
    def load(stream):
      path = Path(stream.name)
      opened.append(path)
      if load_error is not None and path.name == load_error[1]:
        raise load_error[0]
      if bad_metadata is not None and "metadata" in path.name:
        return bad_metadata
      if path.name == NAMES[2]:
        return metadata(path.parent.name)
      if path.name == NAMES[3]:
        return metadata(path.parent.name, policy=True)
      return "runner:" + str(path)
    ns["pickle"] = SimpleNamespace(load=load)
    output = io.StringIO()
    with redirect_stdout(output):
      model = ns["ModelState"]("fake-context") if direct else ns["main"]()
    if expected is not None:
      paths = tuple(expected / name for name in NAMES)
      self.assertEqual(model.model_paths, paths)
      self.assertEqual(opened, [paths[2], paths[3], paths[0], paths[1]])
      self.assertEqual(model.vision_run, "runner:" + str(paths[0]))
      self.assertEqual(model.policy_run, "runner:" + str(paths[1]))
      self.assertEqual(model.vision_input_names, [expected.name])
    return model, output.getvalue()

  def test_every_id_and_param_representation_reaches_real_consumer(self):
    for i, directory in enumerate(EXPECTED_DIRS):
      for raw in (i, str(i), f" {i} ", str(i).encode()):
        with self.subTest(raw=raw):
          self.construct(raw, expected=self.models / directory)

  def test_default_empty_invalid_and_out_of_range(self):
    for raw in (-1, b"-1", "-1", None, b"", "", "invalid", b"\xff", 9, -2, 999999, " "):
      with self.subTest(raw=raw):
        self.construct(raw, expected=self.models)

  def test_each_missing_selected_file_falls_back_as_a_complete_group(self):
    base = self.models / EXPECTED_DIRS[1]
    for name in NAMES:
      with self.subTest(missing=name):
        path = base / name
        path.unlink()
        try:
          _, log = self.construct(1, expected=self.models)
          self.assertIn("fallback to default", log)
          self.assertIn(f"modelid=1 base={self.models}\n", log)
        finally:
          path.write_bytes(b"synthetic")

  def test_missing_default_is_still_a_visible_failure(self):
    (self.models / NAMES[2]).unlink()
    with self.assertRaises(FileNotFoundError) as cm:
      self.construct(-1)
    self.assertIn(str(self.models / NAMES[2]), " ".join(cm.exception.__notes__))

  def test_old_constructor_without_paths_retains_default(self):
    self.construct(1, expected=self.models, direct=True)

  def test_corrupt_pickle_and_backend_error_preserve_original_exception(self):
    for error, name in ((ValueError("corrupt synthetic metadata pickle"), NAMES[2]),
                        (RuntimeError("synthetic backend mismatch"), NAMES[0])):
      with self.subTest(error=str(error)):
        with self.assertRaises(type(error)) as cm:
          self.construct(1, load_error=(error, name))
        self.assertIs(cm.exception, error)
        self.assertIn(str(self.models / EXPECTED_DIRS[1] / name), " ".join(error.__notes__))
        self.assertIn("GPU backend", " ".join(error.__notes__))

  def test_wrong_metadata_keeps_existing_keyerror_instead_of_fake_fallback(self):
    with self.assertRaises(KeyError) as cm:
      self.construct(1, bad_metadata={"wrong": "schema"})
    self.assertEqual(cm.exception.args, ("input_shapes",))

  def test_no_hardware_imports_or_real_pickle_are_needed(self):
    ns = offline_namespace(self.models, 0)
    self.assertEqual(ns["MODEL_NAMES"], list(EXPECTED_DIRS))
    self.assertNotIn("messaging", ns)
    self.assertNotIn("pickle", ns)


if __name__ == "__main__":
  unittest.main()
