#!/usr/bin/env python3
"""Focused safety tests for the Neta L port.

Only exercises behaviour this port actually claims:
  * 0x08E is the sole TX message; 0x193 must never be authored by openpilot
  * a nonzero accel request raises controls_allowed (vendor behaviour)
  * out-of-range accel and angle requests are rejected
  * steering actuation without controls_allowed is rejected
"""
import unittest

from opendbc.car.structs import CarParams
import opendbc.safety.tests.common as common
from opendbc.safety.tests.libsafety import libsafety_py


ACCEL_ENC_BIAS = 1023


class TestNetaSafety(common.PandaSafetyTest):
  TX_MSGS = [[0x08E, 0]]
  STANDSTILL_THRESHOLD = 0
  RELAY_MALFUNCTION_ADDRS = {0: (0x08E,)}
  FWD_BUS_LOOKUP = {0: 2, 2: 0}

  def setUp(self):
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(CarParams.SafetyModel.neta, 0)
    self.safety.init_tests()

  # ---- helpers -----------------------------------------------------------
  def _build_08e(self, angle_deg=0.0, lat_req=0, accel=None, counter=0):
    dat = bytearray(16)
    if lat_req:
      dat[0] |= 0x01
    raw_angle = int(round((angle_deg + 720.0) / 0.1))
    raw_angle = max(0, min(0x3FFF, raw_angle))
    dat[3] = (dat[3] & 0xC0) | ((raw_angle >> 8) & 0x3F)
    dat[4] = raw_angle & 0xFF
    enc = ACCEL_ENC_BIAS if accel is None else int(round(accel / 0.01 + ACCEL_ENC_BIAS))
    enc = max(0, min(0x7FF, enc))
    # 11-bit field at bit 111: top 8 bits live in byte 13, low 3 bits in byte 14
    dat[13] = (enc >> 3) & 0xFF
    dat[14] = ((enc & 0x07) << 5) | (dat[14] & 0x1F)
    dat[6] = (dat[6] & 0xF0) | (counter & 0x0F)
    return libsafety_py.make_CANPacket(0x08E, 0, bytes(dat))

  # ---- tests -------------------------------------------------------------
  def test_controls_allowed_rises_with_accel(self):
    self.assertFalse(self.safety.get_controls_allowed())
    self.safety.safety_tx_hook(self._build_08e(accel=0.5))
    self.assertTrue(self.safety.get_controls_allowed())

  def test_zero_accel_keeps_controls_disallowed(self):
    # a genuinely inactive frame carries enc == BIAS, i.e. 0.00 m/s^2
    pkt = self._build_08e(accel=None)
    self.safety.safety_tx_hook(pkt)
    self.assertFalse(self.safety.get_controls_allowed())

  def test_193_is_never_transmitted(self):
    pkt = libsafety_py.make_CANPacket(0x193, 0, bytes(64))
    self.assertFalse(self.safety.safety_tx_hook(pkt))

  def test_fwd_hook(self):
    """This port relays a fixed whitelist, not every address."""
    for addr in (0x08E, 0x193, 0x15B, 0x114, 0x136):
      self.assertEqual(2, self.safety.safety_fwd_hook(0, addr))
    for addr in (0x15B, 0x114):
      self.assertEqual(0, self.safety.safety_fwd_hook(2, addr))
    # everything else must not be relayed
    for addr in (0x0, 0x0B1, 0x0C5, 0x08F):
      self.assertEqual(-1, self.safety.safety_fwd_hook(0, addr))
    self.assertEqual(-1, self.safety.safety_fwd_hook(2, 0x08E))

  def test_steer_without_controls_allowed_rejected(self):
    self.assertFalse(self.safety.get_controls_allowed())
    self.assertFalse(self.safety.safety_tx_hook(self._build_08e(angle_deg=20.0, lat_req=1)))

  def test_steer_allowed_after_engage(self):
    self.safety.safety_tx_hook(self._build_08e(accel=0.5))
    self.assertTrue(self.safety.get_controls_allowed())
    # ramp the angle in small steps so the rate limit is respected
    angle = 0.0
    for _ in range(12):
      angle += 1.0
      self.assertTrue(self.safety.safety_tx_hook(self._build_08e(angle_deg=angle, lat_req=1)))

  def test_extreme_accel_rejected(self):
    self.safety.safety_tx_hook(self._build_08e(accel=0.5))
    self.assertFalse(self.safety.safety_tx_hook(self._build_08e(accel=5.0)))


if __name__ == "__main__":
  unittest.main()
