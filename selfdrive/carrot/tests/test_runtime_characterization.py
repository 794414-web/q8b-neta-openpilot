"""Offline characterization of real source bodies, never service constructors."""
from __future__ import annotations

import copy
import itertools
import json
import math
from pathlib import Path
import queue
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/optimization"))
from runtime_harness import BASELINE, FakeClock, Source, amap, cfif, characterize, model_resolver, outcome, radar

FIXTURE = ROOT / "tools/optimization/fixtures/runtime-inputs.json"


class RuntimeCharacterization(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    cls.base = Source(ROOT, BASELINE)
    cls.candidate = Source(ROOT)
    cls.inputs = json.loads(FIXTURE.read_text(encoding="utf-8"))

  def test_frozen_input_and_actual_behavior_witness(self):
    from make_runtime_inputs import build
    self.assertEqual(self.inputs, build())
    before = characterize(self.base, self.inputs)
    after = characterize(self.candidate, self.inputs)
    self.assertEqual(before, after)
    self.assertEqual(before["commands"][0]["state"], [11, "LANECHANGE", "LEFT"])
    self.assertEqual(before["commands"][1], before["commands"][0])
    self.assertEqual(before["commands"][4]["state"][0], 10)
    self.assertEqual(before["commands"][8]["state"][2], "LEFT")

  def test_rows_exhaustive_gaps_duplicates_order_and_thresholds(self):
    old, _ = radar(self.base)
    new, _ = radar(self.candidate)
    for minimum, continuous, bin_size in itertools.product((0, 1, 3, 6), (False, True), (0.5, 2.0, -2.0)):
      override = {"min_points": minimum, "use_continuous_bins": continuous, "bin_size": bin_size}
      old.detect_params.update(override)
      new.detect_params.update(override)
      for size in range(5):
        for ds in itertools.product((-10.0, -8.0, -7.999999999, 0.0, 4.0), repeat=size):
          self.assertEqual(outcome(old._is_row, ds), outcome(new._is_row, ds))

  def test_rows_nonfinite_signed_zero_and_error_semantics(self):
    old, _ = radar(self.base)
    new, _ = radar(self.candidate)
    for ds in ([0.0, -0.0, 0.0], [float("inf"), 1.0, 2.0], [float("nan"), 1.0, 2.0],
               [1.0, 2.0, float("nan")], ["1", "2", "3"], [None, 1.0, 2.0]):
      self.assertEqual(outcome(old._is_row, ds), outcome(new._is_row, ds))
    for count in (0, 2, 3):
      old.detect_params["bin_size"] = new.detect_params["bin_size"] = 0.0
      self.assertEqual(outcome(old._is_row, [0.0] * count), outcome(new._is_row, [0.0] * count))

  def test_radar_filter_and_independent_switches(self):
    points = [SimpleNamespace(dRel=d, yRel=y, vRel=v, vLead=lead, typeclass=tc)
              for d, y, v, lead, tc in itertools.product((-10.0, -8.0, 0.0, 30.0, 30.001),
                                                        (-4.001, -4.0, -1.0, 0.0, 1.0, 4.0, 4.001),
                                                        (-1000.0, -999.0, 0.0), (0.0, 1.0), (None, 1, 2))]
    old, _ = radar(self.base)
    new, _ = radar(self.candidate)
    for enabled, whitelist in itertools.product((True, False), (None, {1}, set())):
      for bs in (old, new):
        bs.detect_params.update(radar_enable=enabled, type_whitelist=whitelist)
      for side in ("left", "right"):
        self.assertEqual(old._detect_side(points, side), new._detect_side(points, side))

  def test_sr_timeout_rectangle_and_zero_disable(self):
    old, _ = radar(self.base)
    new, _ = radar(self.candidate)
    objects = self.inputs["sr_objects"]
    for bs in (old, new):
      bs.sr = SimpleNamespace(latest=lambda: (0.0, objects))
    for age in (0.599, 0.6, 0.601):
      self.assertEqual(old._sr_frame(age), new._sr_frame(age))
    self.assertIsNotNone(new._sr_frame(0.6))
    self.assertIsNone(new._sr_frame(0.601))
    for radar_enable, sr_enable, width in itertools.product((False, True), (False, True), (0.0, 1.0, 4.0)):
      for bs in (old, new):
        bs.detect_params.update(radar_enable=radar_enable, sr_side_enable=sr_enable, sr_lat_max=width)
      for side in ("left", "right"):
        self.assertEqual(old._detect_sr_side(objects, side), new._detect_sr_side(objects, side))
    self.assertEqual(new._detect_sr_side(objects, "left"), (True, 5, 4.3))

  def test_distance_none_zero_and_freshness_boundaries(self):
    for source in (self.base, self.candidate):
      clock = FakeClock(0.0)
      obj, ns = amap(source, clock)
      estimator = ns["RadarSpeedEstimator"]()
      self.assertIsNone(estimator.update(1000, 0))
      self.assertEqual(estimator.update(None, 499), 0.0)
      self.assertIsNone(estimator.update(None, 500))
      for age in (0.999, 1.0, 1.001, 1.999, 2.0, 2.001):
        info = {"lf_drel": 0, "lf_drel_time": 0.0, "lidar_lblind": True, "lidar_lblind_time": 0.0}
        clock.now = age
        obj.lidar_data_timeout("192.0.2.10", info)
        self.assertEqual(info["lf_drel"], None if age > 1.0 else 0)
        self.assertEqual(info["lidar_lblind"], age <= 2.0)

  def test_packet_order_and_partial_failure_do_not_replay_command(self):
    for source in (self.base, self.candidate):
      obj, _ = amap(source)
      order = []
      obj._update_blinker = lambda *a: order.append("blinker")
      obj._update_command = lambda *a: order.append("command")
      def failing(*args):
        order.append("control")
        raise ValueError("injected")
      obj._update_control = failing
      obj._update_sensors = lambda *a: order.append("sensors")
      obj._process_single_packet(b'{"cmd":"TURN","arg":"LEFT","index":1}', ("192.0.2.10", 4210))
      self.assertEqual(order, ["blinker", "command", "control"])

  def test_client_fifo_drains_before_inactive_cleanup(self):
    for source in (self.base, self.candidate):
      obj, _ = amap(source)
      order = []
      obj._process_single_packet = lambda data, addr: order.append(data)
      ip = "192.0.2.10"
      q = queue.Queue()
      for k in range(512):
        q.put((k, (ip, 4210)))
      obj.client_queues[ip], obj.client_active[ip] = q, False
      thread = threading.Thread(target=obj._client_worker, args=(ip,), daemon=True)
      thread.start()
      thread.join(3)
      self.assertFalse(thread.is_alive())
      self.assertEqual(order, list(range(512)))
      self.assertEqual(obj.client_queues, {})
      self.assertEqual(obj.client_active, {})

  def test_actual_invalid_first_packet_lifecycle_residual(self):
    from characterize_load import lifecycle
    before, after = lifecycle(self.base), lifecycle(self.candidate)
    self.assertEqual(before, after)
    self.assertEqual(after['queues_after_bad_packets_and_cleanup'], 64)
    self.assertEqual(after['active_flags_after_cleanup'], 64)
    self.assertEqual(after['accepted_sensor_clients'], 0)
    self.assertEqual(after['slow_consumer']['queued'], 100000)

  def test_reconnect_waves_cleanup_known_clients_without_residual_threads(self):
    from characterize_load import EndReplay
    for source in (self.base, self.candidate):
      clock = FakeClock(100.0)
      obj, _ = amap(source, clock)
      clock.sleep = lambda *_: (_ for _ in ()).throw(EndReplay())
      for wave in range(3):
        observed = []
        done = threading.Event()
        owned_lock = threading.Lock()
        def process(data, addr):
          with owned_lock:
            observed.append((addr[0], data))
            if len(observed) == 256:
              done.set()
        obj._process_single_packet = process
        threads = []
        for client in range(4):
          ip = f'192.0.2.{10 + client}'
          obj.clients[ip] = {'last_seen': 0.0}
          obj.client_active[ip] = True
          obj.client_queues[ip] = queue.Queue()
          for index in range(64):
            obj.client_queues[ip].put((index, (ip, 4210)))
          thread = threading.Thread(target=obj._client_worker, args=(ip,), daemon=True)
          threads.append(thread)
          thread.start()
        self.assertTrue(done.wait(3), 'all real worker callbacks must finish')
        try:
          obj._clean_clients_thread()
        except EndReplay:
          pass
        for thread in threads:
          thread.join(3)
          self.assertFalse(thread.is_alive())
        self.assertEqual(obj.client_queues, {})
        self.assertEqual(obj.client_active, {})
        self.assertEqual(obj.clients, {})
        for client in range(4):
          ip = f'192.0.2.{10 + client}'
          self.assertEqual([index for address, index in observed if address == ip], list(range(64)))

  def test_queue_unbounded_slow_consumer_is_preserved_residual(self):
    # Characterize the unresolved risk. This is not a new overflow policy or a
    # test asserting production safety: maxsize=0 accepts every queued command.
    q = queue.Queue()
    self.assertEqual(q.maxsize, 0)
    for k in range(10000):
      q.put(k)
    self.assertEqual(q.qsize(), 10000)
    self.assertEqual([q.get_nowait() for _ in range(10000)], list(range(10000)))

  def test_cfif_all_definitions_and_temp_files_w3(self):
    with tempfile.TemporaryDirectory(prefix="q8b-param-test-") as directory:
      before, after = cfif(self.base, directory), cfif(self.candidate, directory)
      self.assertEqual(before["CONFIG_DEFS"], after["CONFIG_DEFS"])
      for key, definition in before["CONFIG_DEFS"].items():
        values = list(definition.get("values", []))
        if definition["type"] == "int":
          values += [str(v) for v in (definition["min"] - 1, definition["min"], definition["max"], definition["max"] + 1)]
        values += ["", "0", "true", "off", "x" * 64, "x" * 65, "\x01", "../path"]
        for value in values:
          self.assertEqual(before["normalize_value"](key, value), after["normalize_value"](key, value))
      key = "CruiseButtonMode"
      for ns in (before, after):
        ns["write_param"](key, "1")
        self.assertEqual(ns["read_param"](key), "1")
        with self.assertRaises(ValueError):
          ns["write_param"]("../escape", "1")

  def test_cfif_body_csrf_legacy_order_and_fake_power(self):
    import io
    import secrets
    import urllib.parse
    traces = []
    for source in (self.base, self.candidate):
      with tempfile.TemporaryDirectory(prefix='q8b-cfif-http-') as directory:
        ns = cfif(source, directory)
        ns.update(json=json, secrets=secrets, urllib=urllib)
        source.selected('selfdrive/carrot/cfif.py', {'_safe_echo'}, ns)
        handler = source.methods('selfdrive/carrot/cfif.py', 'Handler',
                                 {'_cookie_token', '_csrf_ok', '_read_json_body', '_handle_legacy', 'do_POST'}, ns)
        obj = handler()
        responses, powers, writes = [], [], []
        obj._send_json = lambda code, data: responses.append((code, data))
        obj._power_action = powers.append
        obj._send_page = lambda: responses.append(('page', None))
        obj._send_all_configs = lambda: responses.append(('configs', None))
        ns['write_param'] = lambda key, value: writes.append((key, value))
        for headers, expected in (({}, False), ({'Cookie': 'cfif_csrf=x'}, False),
                                  ({'Cookie': 'cfif_csrf=x', 'X-CSRF-Token': 'y'}, False),
                                  ({'Cookie': 'a=b; cfif_csrf=x', 'X-CSRF-Token': 'x'}, True)):
          obj.headers = headers
          self.assertEqual(obj._csrf_ok(), expected)
        for raw in (b'{}', b'[]', b'null', b'true', b'3', b'"text"', b'\xff', b'{',
                    b'{"x":"' + b'a' * (32768 - 8) + b'"}', b' ' * 32769):
          obj.headers = {'Content-Type': 'application/json', 'Content-Length': str(len(raw))}
          obj.rfile = io.BytesIO(raw)
          responses.clear()
          value = obj._read_json_body()
          responses.append(('return', value))
          if len(raw) > 32768:
            self.assertEqual(responses[0][0], 413)
        obj._handle_legacy({'CruiseButtonMode': ['1'], 'CancelButtonMode': ['0']})
        self.assertEqual(writes, [('CruiseButtonMode', '1')])
        obj._handle_legacy({'device_go_off_road': ['2']})
        self.assertEqual(powers, ['reboot'])
        raw = b'{"action":"poweroff"}'
        obj.path = '/api/action'
        obj.headers = {'Content-Type': 'application/json', 'Content-Length': str(len(raw)),
                       'Cookie': 'cfif_csrf=x', 'X-CSRF-Token': 'x'}
        obj.rfile = io.BytesIO(raw)
        obj.do_POST()
        self.assertEqual(powers, ['reboot', 'poweroff'])
        traces.append((responses.copy(), powers.copy(), writes.copy()))
    self.assertEqual(*traces)

  def test_cfif_short_write_and_fsync_error_are_preserved_residuals(self):
    import os
    for source in (self.base, self.candidate):
      with tempfile.TemporaryDirectory(prefix='q8b-cfif-fault-') as directory:
        ns = cfif(source, directory)
        real_os = ns['os']
        fake_os = SimpleNamespace(**{name: getattr(real_os, name) for name in (
          'path', 'makedirs', 'open', 'close', 'O_WRONLY', 'O_CREAT', 'O_TRUNC')})
        fake_os.O_NOFOLLOW = getattr(real_os, 'O_NOFOLLOW', 0)
        fake_os.write = lambda fd, data: os.write(fd, data[:1])
        fake_os.fsync = os.fsync
        ns['os'] = fake_os
        ns['write_param']('CruiseButtonMode', '12')
        self.assertEqual(ns['read_param']('CruiseButtonMode'), '1')
        fake_os.write = os.write
        def failed_sync(fd):
          raise OSError('injected fsync failure')
        fake_os.fsync = failed_sync
        with self.assertRaisesRegex(OSError, 'injected fsync failure'):
          ns['write_param']('CruiseButtonMode', '2')
        self.assertEqual(ns['read_param']('CruiseButtonMode'), '2')

  def test_model_resolver_w4_no_load_or_asset_access(self):
    for value in [None, b"", "", b"\xff", "bad", -2, -1, 0, 8, 9] + [str(n) for n in range(9)] + [str(n).encode() for n in range(9)]:
      for missing_index in range(-1, 4):
        paths = model_resolver(self.base, value)
        missing = () if missing_index == -1 else (paths[missing_index],)
        self.assertEqual(model_resolver(self.base, value, missing), model_resolver(self.candidate, value, missing))


if __name__ == "__main__":
  unittest.main()
