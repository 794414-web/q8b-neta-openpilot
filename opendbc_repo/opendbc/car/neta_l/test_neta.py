#!/usr/bin/env python3
import unittest

from opendbc.car.neta_l.values import NetaSafetyFlags
from opendbc.car.structs import CarParams
from opendbc.safety.tests.libsafety import libsafety_py
import opendbc.safety.tests.common as common
from opendbc.safety.tests.common import CANPackerPanda

from opendbc.car.neta_l import neta_lcan


def make_dat(addr, dat, bus=0):
  return common.make_msg(bus, addr, len(dat), dat)


make_msg = common.make_msg

class TestNetaSafety(common.PandaCarSafetyTest, common.AngleSteeringSafetyTest):

  TX_MSGS = [[0x08E, 0], [0x193, 0]]
  SCANNED_ADDRS = [0x08E, 0x193, 0x15B, 0x114, 0x136, 0x0B1, 0x0C5, 0x0E3, 0x0E5, 0x123]
  # no relay-malfunction content trigger: 0x193/0x114/0x15B normally arrive on
  # bus0 in this in-line-harness topology (check_relay=true mirrors as rx_checks
  # lag/count watchdogs instead)
  RELAY_MALFUNCTION_ADDRS = {}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  EPS_BUS = 0
  GAS_PRESSED_THRESHOLD = 5

  # Angle control limits (mirror CarControllerParams and safety_neta.h)
  STEER_ANGLE_MAX = 355.  # deg (wire range -720..+918, generic suite sweeps to +-2x max)
  DEG_TO_CAN = 10         # 0.1 deg per CAN LSB
  ANGLE_RATE_BP = [0., 5., 15.]
  ANGLE_RATE_UP = [5., 0.8, 0.15]   # windup limit
  ANGLE_RATE_DOWN = [5., 3.5, 0.4]  # unwind limit

  def setUp(self):
    self.packer = CANPackerPanda("neta_l")
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(CarParams.SafetyModel.netaL, 0)
    self.safety.init_tests()
    self._rx_ck_counter = 0

  def _rx_msg(self, name, values, bus=0):
    """Build an RX frame with cycling counter and a valid fitted checksum."""
    self._rx_ck_counter = (self._rx_ck_counter + 1) & 0xF
    values = dict(values)
    if "COUNTER" not in values:
      for c in ("EPS1_MsgCounter", "IDB3_CNT", "IDB4_CNT", "VCU5_ALIVE_CNT", "IDB1_FR01_CNT", "BDCS1_CNT", "DDCU1_AliveCounter"):
        if c in values or True:
          values.setdefault(c, self._rx_ck_counter)
    addr, dat, _bus = self.packer.make_can_msg(name, bus, values)
    dat = neta_lcan.fix_rx_checksum(addr, bytes(dat))
    return make_dat(addr, dat, bus)

  # ---- frame builders ----

  def _angle_cmd_msg(self, angle: float, enabled: bool):
    addr, dat, _bus = neta_lcan.create_steering_control(self.packer, angle, 0, enabled)
    return make_dat(addr, dat)

  def _angle_meas_msg(self, angle: float):
    return self._rx_msg("EPS_Fr01_0B1", {"STEER_ANGLE": angle}, self.EPS_BUS)

  def _speed_msg(self, speed):
    return self._rx_msg("IDB_Fr03_0C5", {"VEHICLE_SPEED": speed * 3.6}, self.EPS_BUS)

  def _user_gas_msg(self, gas):
    return self._rx_msg("VCU_Fr05_0E3", {"ACCEL_POS": int(gas * 100.)}, self.EPS_BUS)

  def _user_brake_msg(self, brake):
    return self._rx_msg("IDB_Fr01_0E5", {"BRAKE_PRESSED": int(brake)}, self.EPS_BUS)

  def _pcm_status_msg(self, enable):
    return self._rx_msg("ADCS_Fr08_193",
                        {"acc_state": 2 if enable else 1, "lcc_state": 2 if enable else 5,
                         "frame_valid": 1}, self.EPS_BUS)

  def _long_cmd_msg(self, accel_ms2: float, long_active=True, long_enable=True, lat_req=False, raw_enc=None):
    # raw_enc overrides the clamped conversion so tests can build out-of-range frames
    enc = neta_lcan.accel_to_enc(accel_ms2) if raw_enc is None else raw_enc
    dat = bytearray(16)
    dat[0] = 0x01 if lat_req else 0
    dat[1] = (0x10 if long_enable else 0) | (0x08 if long_active else 0)
    dat[2] = 0x00
    dat[3] = 0x1C        # angle wire raw 7200 == 0 deg (centered)
    dat[4] = 0x20
    dat[5] = 0x02
    dat[6] = 0x00
    dat[10] = 0x7F
    dat[12] = 0x02
    raw11 = enc + 1023
    dat[13] = (raw11 >> 3) & 0xFF
    dat[14] = ((raw11 & 7) << 5) & 0xFF
    dat[7] = neta_lcan.checksum_08e(bytes(dat))
    return make_dat(0x08E, bytes(dat))

  def _193_msg(self, b3=0x02):
    # byte3 = acc_state(low3) | takeover_req(bit3); the C check inspects the full byte
    values = {"acc_state": b3 & 7, "takeover_req": (b3 >> 3) & 1, "lcc_state": 2, "frame_valid": 1}
    return self.packer.make_can_msg_panda("ADCS_Fr08_193", 0, values)

  # ---- port-specific tests ----

  def test_fwd_hook(self):
    # Exact mirror of the extracted mode-29 forwarding table: rows define the
    # SOURCE bus. 0x08E/0x193/0x136 have bus0 rows only (bus2->bus0 relay would
    # inject domain-side frames onto the chassis segment, R105); 0x15B/0x114 are
    # mirrored both ways (whitelisted on both buses).
    fwd_0to2 = (0x08E, 0x193, 0x15B, 0x114, 0x136)
    fwd_2to0 = (0x15B, 0x114)
    for bus in range(3):
      for addr in self.SCANNED_ADDRS:
        expected = -1
        if bus == 0 and addr in fwd_0to2:
          expected = 2
        elif bus == 2 and addr in fwd_2to0:
          expected = 0
        self.assertEqual(expected, self.safety.safety_fwd_hook(bus, addr), f"{addr=:#x} {bus=}")

  def test_tx_whitelist(self):
    for controls in (True, False):
      self.safety.set_controls_allowed(controls)
      # inert 0x08E always passes (100 Hz stream continuity); bus2 row does not exist.
      # use a VALID inert payload on bus2: a malformed frame would pollute
      # desired_angle_last via tx_hook before the table rejects it (upstream semantics)
      addr, dat, _bus = neta_lcan.create_steering_control(self.packer, 0, 0, False)
      self.assertTrue(self._tx(make_dat(addr, dat)))
      self.assertFalse(self._tx(make_dat(addr, dat, bus=2)))
      # actuation requires controls_allowed (checked inside steer_angle_cmd_checks)
      self._set_prev_desired_angle(0)  # init_tests does not reset desired_angle_last
      self.assertEqual(controls, self._tx(self._angle_cmd_msg(0, True)))
      # 0x193 echo allowed on bus0
      self.assertTrue(self._tx(self._193_msg(0x02)))
      # relayed-only addresses are NOT host TX (mode-29 table: fwd only)
      for addr in (0x15B, 0x114, 0x136):
        self.assertFalse(self._tx(make_dat(addr, bytes(8))))
      self.assertFalse(self._tx(make_dat(0x123, bytes(8))))

  def test_engagement_gate(self):
    """The mode-29 fix: actuation without controls_allowed must be rejected."""
    self.safety.set_controls_allowed(False)
    self.assertFalse(self._tx(self._angle_cmd_msg(0, True)))
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._angle_cmd_msg(0, True)))

  def test_08e_checksum_enforced(self):
    self.safety.set_controls_allowed(True)
    addr, dat, _bus = neta_lcan.create_steering_control(self.packer, 0, 0, True)
    self.assertTrue(self._tx(make_dat(addr, dat)))
    # corrupt b5 (has nonzero checksum weight, no other check reads it) without fixing checksum
    corrupted = bytearray(dat)
    corrupted[5] = 0x03
    self.assertFalse(self._tx(make_dat(0x08E, bytes(corrupted))))

  def test_longitudinal_denied_without_param(self):
    """safetyParam=0: any LONG_ACTIVE or nonzero accel rejected (mode-29 fix)."""
    self.safety.set_controls_allowed(True)
    self.assertFalse(self._tx(self._long_cmd_msg(0.5)))
    self.assertFalse(self._tx(self._long_cmd_msg(0.0, long_active=True)))
    self.assertFalse(self._tx(self._long_cmd_msg(-1.2)))
    # neutral lateral-only frame passes
    self.assertTrue(self._tx(self._long_cmd_msg(0.0, long_active=False, long_enable=False)))

  def test_longitudinal_with_param(self):
    self.safety.set_controls_allowed(True)
    self.safety.set_safety_hooks(CarParams.SafetyModel.netaL, NetaSafetyFlags.LONGITUDINAL.value)
    self.safety.init_tests()
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._long_cmd_msg(1.0)))
    self.assertTrue(self._tx(self._long_cmd_msg(-1.5)))
    self.assertFalse(self._tx(self._long_cmd_msg(0, raw_enc=200)))                   # over clamp
    self.assertFalse(self._tx(self._long_cmd_msg(0, raw_enc=-200)))                  # over clamp
    self.assertFalse(self._tx(self._long_cmd_msg(0.5, long_enable=False, long_active=False)))
    self.assertFalse(self._tx(self._long_cmd_msg(0.5, long_enable=True, long_active=False)))

  def test_rx_checksum_enforced(self):
    """A corrupt RX checksum must drop controls_allowed (upstream is_msg_valid)."""
    self.safety.set_controls_allowed(True)
    good = self._angle_meas_msg(0)
    self.assertTrue(self._rx(good))
    self.assertTrue(self.safety.get_controls_allowed())
    # flip byte7 of the same frame -> checksum mismatch -> immediate disengage
    corrupt = common.make_msg(0, 0x0B1, 8, bytes([b for b in (0, 0, 0, 0x1C, 0x20, 0, 0, 0)]))
    self.assertFalse(self._rx(corrupt) is None)  # rx hook runs; verdict is via tick state
    # drive the invalid state through: 6 more corrupt frames
    for _ in range(6):
      self._rx(corrupt)
    self.assertFalse(self.safety.get_controls_allowed())

  def test_193_form_whitelist(self):
    self.safety.set_controls_allowed(True)
    for b3 in (0x01, 0x02, 0x03, 0x04, 0x07):
      self.assertTrue(self._tx(self._193_msg(b3)))
    for b3 in (0x00, 0x05, 0x08, 0xFF):
      self.assertFalse(self._tx(self._193_msg(b3)))


if __name__ == "__main__":
  unittest.main()
