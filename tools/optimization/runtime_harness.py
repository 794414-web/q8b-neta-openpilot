#!/usr/bin/env python3
"""Load exact production function bodies behind explicit offline adapters.

No project module is imported: constructors with message, parameter or socket side
 effects are not called. AST compilation is a test seam, not a replacement for a
 full service/vehicle test. Every selected body retains its original source hash.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import queue
import subprocess
import threading
from types import SimpleNamespace

BASELINE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
AMAP = "selfdrive/carrot/amap_navi.py"
RADAR = "selfdrive/carrot/blindspot_radar_lib.py"
SERV = "selfdrive/carrot/carrot_serv.py"


def sha256(raw):
  return hashlib.sha256(raw).hexdigest()


class Source:
  """Read either immutable Git blobs or an explicitly selected candidate tree."""
  def __init__(self, root, ref=None):
    self.root, self.ref = Path(root).resolve(), ref
    self.hashes = {}
    self._raw = {}

  def read(self, path):
    if path not in self._raw:
      if self.ref:
        result = subprocess.run(["git", "-C", str(self.root), "show", f"{self.ref}:{path}"],
                                capture_output=True, check=True)
        raw = result.stdout
      else:
        raw = (self.root / path).read_bytes()
      self._raw[path] = raw
      self.hashes[path] = sha256(raw)
    return self._raw[path]

  def selected(self, path, names, namespace):
    """Keep exact requested classes/functions, excluding imports and main()."""
    tree = ast.parse(self.read(path), filename=path)
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    if {n.name for n in nodes} != set(names):
      raise ValueError(f"missing source seam in {path}: {names}")
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec"), namespace)
    return namespace

  def methods(self, path, cls, names, namespace):
    tree = ast.parse(self.read(path), filename=path)
    parent = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    methods = [n for n in parent.body if isinstance(n, ast.FunctionDef) and n.name in names]
    if {n.name for n in methods} != set(names):
      raise ValueError(f"missing method seam in {path}: {names}")
    node = ast.ClassDef(name=cls, bases=[], keywords=[], body=methods, decorator_list=[], type_params=[])
    ast.fix_missing_locations(node)
    exec(compile(ast.Module(body=[node], type_ignores=[]), path, "exec"), namespace)
    return namespace[cls]


class FakeClock:
  def __init__(self, now=100.0):
    self.now = now

  def time(self):
    return self.now

  def monotonic(self):
    return self.now


class FakeParams:
  """In-memory values only; no production path or fallback is reachable."""
  def __init__(self, values=None):
    self.values = dict(values or {})

  def get_bool(self, key):
    return bool(self.values.get(key, False))

  def get(self, key):
    return self.values.get(key)

  def get_int(self, key):
    return int(self.values.get(key, 0))


class FakeMessages(dict):
  def __init__(self, **values):
    super().__init__(values)
    self.alive = {name: True for name in values}

  def update(self, timeout):
    assert timeout == 0


class FakePublisher:
  def __init__(self):
    self.sent = []

  def send(self, name, message):
    self.sent.append((name, message))


class FakeMessaging:
  @staticmethod
  def new_message(name):
    return SimpleNamespace(valid=False, **{name: SimpleNamespace()})


def amap(source, clock=None, logs=None):
  clock = clock or FakeClock()
  logs = logs if logs is not None else []
  ns = {"time": clock, "json": json, "threading": threading, "queue": queue,
        "lock": threading.Lock(), "messaging": FakeMessaging,
        "BLINKER_NONE": 0, "BLINKER_LEFT": 1, "BLINKER_RIGHT": 2, "BLINKER_BOTH": 3,
        "print": lambda *args, **kwargs: logs.append(" ".join(map(str, args)))}
  source.selected(AMAP, {"SharedData", "RadarSpeedEstimator", "f1", "f2"}, ns)
  cls = source.methods(AMAP, "AmapNaviServ", {
    "_process_single_packet", "_update_command", "_update_blinker", "_update_control", "_update_sensors",
    "_client_worker", "_udp_recv_thread", "_clean_clients_thread",
    "public_amap_navi", "camera_data_timeout", "lidar_data_timeout", "left_blindspot", "right_blindspot",
    "make_navi_message", "make_lidar_message", "make_blinker_message", "_capnp_list_to_list"
  }, ns)
  obj = cls()
  obj.shared_data = ns["SharedData"]()
  obj.params = FakeParams({"IsOnroad": True})
  obj.sm = FakeMessages()
  obj.sm.alive = {name: False for name in ("radarState", "carrotMan", "modelV2", "selfdriveState")}
  obj.pm = FakePublisher()
  obj.clients, obj.client_queues, obj.client_active = {}, {}, {}
  obj.local_ip_address, obj.listen_port, obj.broadcast_port = "0.0.0.0", 4211, 4210
  obj.disableBlindSpot = False
  obj.lane_online = False
  obj.blinker_alive = obj.blinker_ctrl_alive = False
  obj.blinker_time = obj.blinker_ctrl_time = clock.now
  obj.model_event_type = obj.sec_count_down = 0
  obj.stockBlinkerCtrl = 0
  return obj, ns


def radar(source, clock=None):
  clock = clock or FakeClock()
  ns = {"time": clock, "SR_FRONT_OFFSET": 3.7, "SR_VEHICLE_TYPES": (4, 5, 6, 7, 9),
        "messaging": SimpleNamespace(SubMaster=lambda names: FakeMessages()),
        "threading": threading, "print": lambda *args, **kwargs: None}
  # This constructor only receives the fake message adapter. It sets the exact
  # production defaults, without a socket, parameter read or background task.
  source.selected(RADAR, {"RadarBlindspot"}, ns)
  return ns["RadarBlindspot"](), ns


def tbt(source):
  cls = source.methods(SERV, "CarrotServ", {"_update_tbt"}, {})
  return cls()


def outcome(fn, *args):
  try:
    return {"value": fn(*args)}
  except Exception as exc:
    return {"error": type(exc).__name__, "message": str(exc)}


def cfif(source, parameter_dir):
  """Only literal definitions, regexes and pure/file helpers; no HTTP server."""
  import html
  import os
  import re
  path = "selfdrive/carrot/cfif.py"
  tree = ast.parse(source.read(path), filename=path)
  ns = {"os": os, "re": re, "html": html, "threading": threading,
        "PARAM_DIR": str(parameter_dir), "_param_lock": threading.Lock()}
  globals_wanted = {"MAX_BODY", "MAX_VALUE_LEN", "MAX_READ_LEN", "KEY_RE", "INT_RE", "CTRL_RE", "LABEL_RE",
                    "CONFIG_DEFS", "EXTRA_DEFS", "APILOT_DEFS"}
  nodes = []
  for node in tree.body:
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in globals_wanted for t in node.targets):
      nodes.append(node)
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
      call = node.value
      if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) and call.func.value.id == "CONFIG_DEFS" and call.func.attr == "update":
        nodes.append(node)
  exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec"), ns)
  source.selected(path, {"normalize_value", "_param_path", "read_param", "write_param", "enum_labels", "option_values"}, ns)
  return ns


def model_resolver(source, value, missing=()):
  """Pure path adapter: exists() observes a set, never the asset filesystem."""
  from pathlib import PurePosixPath
  path = "selfdrive/modeld/modeld.py"
  tree = ast.parse(source.read(path), filename=path)
  names = next(node for node in tree.body if isinstance(node, ast.Assign) and any(
    isinstance(t, ast.Name) and t.id == "MODEL_NAMES" for t in node.targets))
  class FakePath(PurePosixPath):
    def exists(self):
      return str(self) not in missing
  ns = {"Path": FakePath, "__file__": "/isolated/selfdrive/modeld/modeld.py",
        "Params": lambda: FakeParams({"modelid": value}), "print": lambda *a, **kw: None}
  exec(compile(ast.Module(body=[names], type_ignores=[]), path, "exec"), ns)
  source.selected(path, {"get_model_paths"}, ns)
  return tuple(map(str, ns["get_model_paths"]()))


def characterize(source, inputs):
  """Actual method replay, including outputs, exceptions and partial updates."""
  out = {"commands": [], "rows": [], "sides": [], "sr": [], "tbt": []}
  obj, ns = amap(source)
  for packet in inputs["commands"]:
    observed = outcome(obj._update_command, packet, "192.0.2.10")
    out["commands"].append({"outcome": observed, "state": [obj.shared_data.cmd_index,
                            obj.shared_data.remote_cmd, obj.shared_data.remote_arg]})
  bs, _ = radar(source)
  for case in inputs["rows"]:
    saved = bs.detect_params.copy()
    bs.detect_params.update(case["params"])
    out["rows"].append(outcome(bs._is_row, case["distances"]))
    bs.detect_params = saved
  for case in inputs["points"]:
    points = [SimpleNamespace(**p) for p in case]
    out["sides"].append([outcome(bs._detect_side, points, side) for side in ("left", "right")])
  for age in inputs["boundary_seconds"]:
    bs.sr = SimpleNamespace(latest=lambda: (0.0, inputs["sr_objects"]))
    frame = bs._sr_frame(age)
    out["sr"].append({"age": age, "alive": bs.stats["sr_alive"],
                      "sides": [outcome(bs._detect_sr_side, frame, side) for side in ("left", "right")]})
  nav = tbt(source)
  for kind in inputs["turn_types"]:
    nav.nTBTTurnType, nav.nTBTTurnTypeNext = kind, kind
    nav.nTBTDist, nav.nTBTDistNext = 100, 200
    nav.xDistToTurn, nav.xDistToTurnNext = -1, -1
    result = outcome(nav._update_tbt)
    out["tbt"].append({"kind": kind, "outcome": result, "state": vars(nav).copy()})
  estimator = ns["RadarSpeedEstimator"]()
  out["speed"] = [outcome(estimator.update, dist, stamp) for dist, stamp in inputs["speed"]]
  clock = ns["time"]
  out["timeouts"] = []
  for age in inputs["boundary_seconds"]:
    clock.now = age
    info = {"last_seen": 0.0, "l_blindspot_time": 0.0, "r_blindspot_time": 0.0,
            "left_blind": True, "right_blind": True,
            "lf_drel": 0, "lf_drel_time": 0.0, "lidar_lblind": True, "lidar_lblind_time": 0.0}
    obj.clients["192.0.2.10"] = info
    obj.camera_data_timeout("192.0.2.10", info)
    obj.lidar_data_timeout("192.0.2.10", info)
    out["timeouts"].append(info.copy())
  out["bitmap"] = []
  for mask in range(64):
    for side, names in (("left", ("lidar_lblind", "left_blind", "lidar_car_lblind", "left_lane_blind", "lidar_lfblind", "lidar_lbblind")),
                        ("right", ("lidar_rblind", "right_blind", "lidar_car_rblind", "right_lane_blind", "lidar_rfblind", "lidar_rbblind"))):
      for bit, name in enumerate(names):
        setattr(obj.shared_data, name, bool(mask & (1 << bit)))
    obj.public_amap_navi()
    out["bitmap"].append(vars(obj.pm.sent[-1][1].amapNavi).copy())
  out["messages"] = [obj.make_navi_message(), obj.make_lidar_message(), obj.make_blinker_message()]
  return out
