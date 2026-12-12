"""Characterization of 339dc5d NETA behavior, NOT a safety certification.

Packets are synthetic byte arrays in host memory. Raw accel counts and 0.1-deg
angle encoding come from this source, not physical calibration or firmware
identity. Tests never instantiate Panda, open CAN, or use vehicle parameters.
Use run_native_diagnosis.py so the .so is forced-built from the matching input.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

if not os.environ.get("NETA_CHARACTERIZATION_MANIFEST"):
  raise RuntimeError("Use run_native_diagnosis.py before loading any libsafety artifact")

from opendbc.safety.tests.libsafety import libsafety_py as native

HERE = Path(__file__).resolve().parent
MODE_NETA = 35  # safety.h and car.capnp both register this value in this baseline.


def record(name, value):
  target = os.environ.get("NETA_CHARACTERIZATION_OBSERVATIONS")
  if target:
    with open(target, "a", encoding="utf-8") as stream:
      stream.write(json.dumps({"name": name, "value": value}, sort_keys=True) + "\n")


def packet(angle_raw=0, accel_raw=0, lat_req=False, bus=0, addr=0x08E, length=16):
  """Raw fields only: angle 0.1 degree/count with 7200 bias; accel bias 1023.

  The 0.01 m/s^2/count used by the old Python test is not independently
  calibrated here. We exercise the C source's integer limits [-350, 200].
  Packet DLC and bus are local harness indices, not a verified wiring map.
  """
  data = bytearray(length)
  if addr == 0x08E and length >= 16:
    encoded_angle = angle_raw + 7200
    encoded_accel = accel_raw + 1023
    assert 0 <= encoded_angle <= 0x3FFF
    assert 0 <= encoded_accel <= 0x7FF
    data[0] = int(lat_req)
    data[3], data[4] = (encoded_angle >> 8) & 0x3F, encoded_angle & 0xFF
    data[13], data[14] = encoded_accel >> 3, (encoded_accel & 7) << 5
  return native.make_CANPacket(addr, bus, data)


class TestNetaCurrentBehaviorCharacterization(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    manifest_path = os.environ.get("NETA_CHARACTERIZATION_MANIFEST")
    if not manifest_path:
      raise RuntimeError("Run with run_native_diagnosis.py; old snapshot .so is not admissible evidence")
    cls.manifest = json.loads(Path(manifest_path).read_text())
    actual = hashlib.sha256(Path(native.libsafety_fn).read_bytes()).hexdigest()
    if actual != cls.manifest["built_library_sha256"]:
      raise RuntimeError("Loaded libsafety.so differs from this run's freshly built artifact")
    cls.temp = tempfile.TemporaryDirectory(prefix="neta-observer-")
    lib = Path(cls.temp.name) / "neta_observer.so"
    argv = ["gcc", "-shared", "-fPIC", "-Wall", "-Werror", "-nostdlib", "-fno-builtin", "-std=gnu11",
            "-Wfatal-errors", "-Wno-pointer-to-int-cast", "-I", str(HERE.parent / "libsafety"),
            "-I", str(HERE.parents[1] / "board"), "-I", str(HERE.parents[1]), str(HERE / "neta_observer.c"), "-o", str(lib)]
    compiled = subprocess.run(argv, capture_output=True, text=True)
    record("observer_build", {"argv": argv, "exit_code": compiled.returncode,
                              "stdout": compiled.stdout, "stderr": compiled.stderr})
    if compiled.returncode:
      raise RuntimeError(compiled.stderr)
    native.ffi.cdef("""
      void characterization_reset_observers(void);
      unsigned int characterization_angle_calls(void);
      unsigned int characterization_accel_calls(void);
      bool characterization_angle_violation(void);
      bool characterization_accel_violation(void);
      int characterization_rx_checks_len(void);
      int characterization_tx_msgs_len(void);
      bool characterization_canfd(void);
    """)
    cls.probe = native.ffi.dlopen(str(lib))
    record("identity", {"commit": cls.manifest["baseline_commit"], "source_manifest_sha256": cls.manifest["source_manifest_sha256"],
                        "native_path": native.libsafety_fn, "native_sha256": actual,
                        "observer_sha256": hashlib.sha256(lib.read_bytes()).hexdigest()})

  @classmethod
  def tearDownClass(cls):
    native.ffi.dlclose(cls.probe)
    cls.temp.cleanup()

  def reset(self, lib, param=0, controls=None):
    self.assertEqual(lib.set_safety_hooks(MODE_NETA, param), 0)
    lib.init_tests()
    if controls is not None:
      lib.set_controls_allowed(controls)

  def setUp(self):
    self.reset(native.libsafety)
    self.reset(self.probe)
    self.probe.characterization_reset_observers()

  def test_initial_authorization_is_true_for_both_param_bits(self):
    rows = []
    for param in (0, 1):
      for lib in (native.libsafety, self.probe):
        self.reset(lib, param)
        self.assertTrue(lib.get_controls_allowed())
        self.assertEqual(lib.get_current_safety_mode(), MODE_NETA)
      rows.append({"param": param, "controls_allowed": True})
    self.assertEqual(self.probe.characterization_rx_checks_len(), 0)
    self.assertEqual(self.probe.characterization_tx_msgs_len(), 11)
    self.assertFalse(native.libsafety.safety_config_valid())
    record("initial_authorization_and_checks", {"cases": rows, "rx_checks_len": 0, "tx_msgs_len": 11, "config_valid": False})

  def test_tx_bus_dlc_and_193_current_whitelist(self):
    cases = [(0x08E, 0, 16, True), (0x08E, 2, 16, True), (0x08E, 1, 16, False), (0x08E, 0, 8, False),
             (0x193, 0, 64, True), (0x193, 2, 64, False), (0x193, 0, 48, False), (0x08F, 0, 16, False),
             (0x15B, 0, 8, True), (0x15B, 2, 8, True), (0x114, 0, 8, True), (0x114, 2, 8, True),
             (0x136, 0, 16, True), (0x110, 0, 8, True), (0x110, 2, 8, True), (0x0B1, 2, 8, True)]
    rows = []
    for controls in (False, True):
      for addr, bus, dlc_bytes, expected in cases:
        with self.subTest(controls=controls, addr=addr, bus=bus, length=dlc_bytes):
          self.reset(native.libsafety, controls=controls)
          actual = bool(native.libsafety.safety_tx_hook(packet(addr=addr, bus=bus, length=dlc_bytes)))
          self.assertEqual(actual, expected)
          rows.append({"controls_before": controls, "addr": hex(addr), "bus": bus, "bytes": dlc_bytes, "tx": actual})
    record("tx_bus_length_matrix", rows)

  def test_fwd_current_default_and_relay_fault(self):
    rows = []
    for relay in (False, True):
      native.libsafety.set_relay_malfunction(relay)
      for bus in (0, 1, 2):
        for addr in (0x08E, 0x193, 0x15B, 0x114, 0, 0x0B1, 0x0C5, 0x08F):
          expected = -1 if relay or bus == 1 or (bus == 2 and addr in (0x08E, 0x193)) else {0: 2, 2: 0}[bus]
          actual = native.libsafety.safety_fwd_hook(bus, addr)
          self.assertEqual(actual, expected, (relay, bus, hex(addr)))
          rows.append({"relay_fault": relay, "bus": bus, "addr": hex(addr), "fwd_bus": actual})
      if relay:
        self.assertFalse(native.libsafety.safety_tx_hook(packet()))
    record("fwd_default_macro_matrix", rows)

  def test_helper_accel_boundary_return_is_discarded(self):
    self.assertTrue(self.probe.characterization_canfd())
    rows = []
    for accel in (-351, -350, -349, -1, 0, 1, 199, 200, 201):
      with self.subTest(raw_accel=accel):
        self.reset(self.probe, controls=False)
        self.probe.characterization_reset_observers()
        tx = bool(self.probe.safety_tx_hook(packet(accel_raw=accel)))
        self.assertEqual(self.probe.characterization_angle_calls(), 1)
        self.assertEqual(self.probe.characterization_accel_calls(), 1)
        violation = bool(self.probe.characterization_accel_violation())
        self.assertEqual(violation, accel < -350 or accel > 200)
        self.assertTrue(tx)
        controls = bool(self.probe.get_controls_allowed())
        self.assertEqual(controls, accel != 0)
        self.reset(native.libsafety, controls=False)
        self.assertEqual(bool(native.libsafety.safety_tx_hook(packet(accel_raw=accel))), tx)
        self.assertEqual(bool(native.libsafety.get_controls_allowed()), controls)
        rows.append({"raw_accel": accel, "helper_violation": violation, "hook_tx": tx, "controls_after": controls,
                     "angle_calls": 1, "accel_calls": 1})
    record("helper_accel_raw_boundaries", rows)

  def test_helper_angle_rate_boundary_return_is_discarded(self):
    rows = []
    # At zero sampled speed, the helper computes 5 deg * 10 + 1 = 51 counts.
    # No real speed sample, sensor age or physical driver permission is implied.
    for angle in (-52, -51, -50, 0, 50, 51, 52, 3551):
      self.reset(self.probe, controls=False)
      self.probe.characterization_reset_observers()
      tx = bool(self.probe.safety_tx_hook(packet(angle_raw=angle, lat_req=True)))
      violation = bool(self.probe.characterization_angle_violation())
      self.assertEqual(violation, abs(angle) > 51)
      self.assertEqual(self.probe.characterization_angle_calls(), 1)
      self.assertEqual(self.probe.characterization_accel_calls(), 1)
      self.assertTrue(tx)
      self.assertEqual(self.probe.get_desired_angle_last(), angle)
      self.assertFalse(self.probe.get_controls_allowed())
      self.reset(native.libsafety, controls=False)
      self.assertTrue(native.libsafety.safety_tx_hook(packet(angle_raw=angle, lat_req=True)))
      self.assertEqual(native.libsafety.get_desired_angle_last(), angle)
      self.assertFalse(native.libsafety.get_controls_allowed())
      rows.append({"angle_0p1_deg_counts": angle, "helper_violation": violation, "hook_tx": tx, "controls_after": False})
    record("helper_angle_rate_boundaries", rows)

  def test_193_does_not_call_08e_helpers(self):
    for lib in (native.libsafety, self.probe):
      self.reset(lib, controls=False)
      self.assertTrue(lib.safety_tx_hook(packet(addr=0x193, length=64)))
      self.assertFalse(lib.get_controls_allowed())
    self.assertEqual(self.probe.characterization_angle_calls(), 0)
    self.assertEqual(self.probe.characterization_accel_calls(), 0)
    record("193_helpers", {"angle_calls": 0, "accel_calls": 0, "tx": True, "controls_after": False})

  def test_rx_eps_ready_bit_only_raises_on_bus0_and_does_not_revoke(self):
    rows = []
    for bus in (0, 2):
      self.reset(native.libsafety, controls=False)
      for value, expected in zip((0, 1, 0), ((False, True, True) if bus == 0 else (False, False, False)), strict=True):
        data = bytes([value]) + bytes(7)
        self.assertTrue(native.libsafety.safety_rx_hook(native.make_CANPacket(0xB2, bus, data)))
        actual = bool(native.libsafety.get_controls_allowed())
        self.assertEqual(actual, expected)
        rows.append({"bus": bus, "ready_bit": value, "controls_after": actual})
    record("rx_eps_ready_sequence", rows)

  def test_rx_speed_raw_threshold_and_bus_scope(self):
    rows = []
    for bus in (0, 2):
      for raw in (15, 16, 17):
        self.reset(native.libsafety, controls=False)
        data = bytearray(8)
        data[0], data[1], data[2] = (raw >> 11) & 7, (raw >> 3) & 0xFF, (raw & 7) << 5
        self.assertTrue(native.libsafety.safety_rx_hook(native.make_CANPacket(0xC5, bus, data)))
        moving = bool(native.libsafety.get_vehicle_moving())
        self.assertEqual(moving, bus == 0 and raw > 16)
        rows.append({"bus": bus, "raw_speed": raw, "source_kph": raw / 32, "vehicle_moving": moving})
    record("rx_speed_boundary_source_units", rows)

  def test_empty_rx_table_does_not_revoke_after_elapsed_timer(self):
    # Synthetic microsecond counter; tests no received-frame age policy because
    # this baseline has zero registered RX checks. Real freshness is unknown.
    native.libsafety.set_controls_allowed(True)
    native.libsafety.set_timer(2_000_001)
    native.libsafety.safety_tick_current_safety_config()
    self.assertTrue(native.libsafety.get_controls_allowed())
    self.assertFalse(native.libsafety.safety_config_valid())
    record("rx_empty_table_tick", {"elapsed_us": 2_000_001, "controls_after": True, "config_valid": False})


if __name__ == "__main__":
  unittest.main()
