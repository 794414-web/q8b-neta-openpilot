"""AST-isolated current receive-loop behavior; no actual socket is created.

This describes D05 in the precise source copied by run_native_diagnosis.py.
A passing test that observes AttributeError means the defect is present;
passing these characterization tests is NOT approval of that behavior.
"""
import ast
from collections import deque
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[5] / "selfdrive/carrot/amap_navi.py"


class EndOfSyntheticInput(BaseException):
  """Escape the production infinite loop without its Exception handlers."""


class FakeSocket:
  def __init__(self, payloads):
    self.pending = deque(payloads)
    self.sent = []

  def __enter__(self):
    return self

  def __exit__(self, *_args):
    return False

  def settimeout(self, _value):
    pass

  def setsockopt(self, *_args):
    pass

  def recvfrom(self, _size):
    if not self.pending:
      raise EndOfSyntheticInput
    return self.pending.popleft(), ("192.0.2.10", 50123)

  def sendto(self, data, target):
    self.sent.append((json.loads(data), target))


def extract_loop(name, sock):
  """Compile unchanged method AST only; never import the service constructor."""
  module = ast.parse(SOURCE.read_text(encoding="utf-8"))
  cls = next(node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "AmapNaviServ")
  method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == name)
  code = ast.Module(body=[method], type_ignores=[])
  fake_module = SimpleNamespace(socket=lambda *_args: sock, timeout=TimeoutError,
                                AF_INET=2, SOCK_DGRAM=2, SOL_SOCKET=1, SO_REUSEADDR=2, SO_BROADCAST=6)
  scope = {"socket": fake_module, "json": json, "NAVI_PUSH_PORT": 7705, "print": lambda *_a, **_kw: None,
           "time": SimpleNamespace(sleep=lambda *_a: (_ for _ in ()).throw(AssertionError("unexpected retry sleep")))}
  exec(compile(code, str(SOURCE), "exec"), scope)
  return scope[name]


def container():
  commands = []
  return SimpleNamespace(_bind_udp=lambda *_args: None, broadcast_port=4210,
                         local_ip_address="192.0.2.20", navi_port=7706,
                         navi_get_local_ip=lambda: "192.0.2.20",
                         _update_command=lambda obj, ip: commands.append((obj, ip))), commands


def record(name, value):
  target = os.environ.get("NETA_CHARACTERIZATION_OBSERVATIONS")
  if target:
    with open(target, "a", encoding="utf-8") as stream:
      stream.write(json.dumps({"name": name, "value": value}, sort_keys=True) + "\n")


class TestAmapCurrentReceiveBoundaryCharacterization(unittest.TestCase):
  def valid(self, method):
    return {"cmd": "getinfo", "index": 7, "ip": "198.51.100.8", "port": 5510} if method == "_discovery_thread" else {"cmd": "TURN", "arg": "LEFT", "index": 7}

  def test_nonobject_json_terminates_before_following_valid_packet(self):
    rows = []
    for method in ("_cmd_recv_thread", "_discovery_thread"):
      for invalid in (None, [], True, 42, "text"):
        valid = self.valid(method)
        sock = FakeSocket([json.dumps(invalid).encode(), json.dumps(valid).encode()])
        service, commands = container()
        with self.subTest(method=method, json_top_type=type(invalid).__name__):
          with self.assertRaises(AttributeError):
            extract_loop(method, sock)(service)
          self.assertEqual(len(sock.pending), 1)
          self.assertEqual(commands, [])
          self.assertEqual(sock.sent, [])
        rows.append({"method": method, "invalid_json": invalid, "exception": "AttributeError", "remaining_valid_packets": 1})
    record("D05_nonobject_loop_termination", rows)

  def test_bad_utf8_and_bad_json_continue_to_valid_packet(self):
    rows = []
    for method in ("_cmd_recv_thread", "_discovery_thread"):
      for invalid in (b"\xff", b"{"):
        sock = FakeSocket([invalid, json.dumps(self.valid(method)).encode()])
        service, commands = container()
        with self.subTest(method=method, invalid_hex=invalid.hex()):
          with self.assertRaises(EndOfSyntheticInput):
            extract_loop(method, sock)(service)
          self.assertEqual(len(sock.pending), 0)
          if method == "_cmd_recv_thread":
            self.assertEqual(commands, [(self.valid(method), "192.0.2.10")])
          else:
            self.assertEqual(len(sock.sent), 2)
            self.assertEqual([target for _, target in sock.sent], [("192.0.2.10", 5510), ("198.51.100.8", 5510)])
            self.assertTrue(all(reply["index"] == 7 and reply["port"] == 7706 for reply, _ in sock.sent))
        rows.append({"method": method, "invalid_hex": invalid.hex(), "following_valid_packet_processed": True})
    record("D05_decode_errors_are_caught", rows)

  def test_command_whitelist_and_status_packet_filter_are_preserved(self):
    packets = [{"cmd": cmd, "arg": "LEFT", "index": i} for i, cmd in enumerate(("TURN", "OVERTAKE", "LANECHANGE", "getinfo", "status"))]
    sock = FakeSocket([json.dumps(obj).encode() for obj in packets])
    service, commands = container()
    with self.assertRaises(EndOfSyntheticInput):
      extract_loop("_cmd_recv_thread", sock)(service)
    self.assertEqual(commands, [(p, "192.0.2.10") for p in packets[:3]])
    self.assertEqual(sock.sent, [])
    record("D05_valid_command_gate", {"input_commands": [p["cmd"] for p in packets], "forwarded_commands": [p["cmd"] for p, _ in commands]})

  def test_discovery_echoes_index_and_deduplicates_same_target(self):
    request = {"cmd": "getinfo", "index": 123, "ip": "192.0.2.10", "port": 5510}
    sock = FakeSocket([json.dumps(request).encode()])
    service, commands = container()
    with self.assertRaises(EndOfSyntheticInput):
      extract_loop("_discovery_thread", sock)(service)
    self.assertEqual(commands, [])
    self.assertEqual(sock.sent, [({"cmd": "getinfo", "index": 123, "ip": "192.0.2.20", "port": 7706,
                                  "device": "op", "device_id": "openpilot-neta", "version": "0.9.7", "board": "neta",
                                  "registered": True, "detect_side": 3}, ("192.0.2.10", 5510))])
    record("D05_valid_discovery_echo", {"index": 123, "target_count": 1, "reply_port": 7706})


if __name__ == "__main__":
  unittest.main()
