#!/usr/bin/env python3
"""最小复现：验证 neta_s_canfd DBC 下 0x08E 的 LateralCtrlType / LDPState / Angle 编码。

判据（neta_s_canfd.dbc）：
  ADCS2_ADAS_EPSAngleReqSt      : 0|1@0+
  ADCS2_EPS_LDPState            : 3|3@0+      -> byte0 bit3..5
  ADCS2_ADAS_EPSLateralCtrlType : 14|4@0+     -> byte1 bit6..7 + byte2 bit0..1
  ADCS2_ADAS_EPSAngleReq        : 29|14@0+ (0.1,-720) -> byte3 bit0..5 + byte4

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/check_08e_pack.py
"""
import sys

sys.path.insert(0, "opendbc_repo")

from opendbc.can.packer import CANPacker


def dec_ldp(b0):
  return (b0 >> 3) & 0x07


def dec_lct(b1, b2):
  return ((b1 >> 6) & 0x03) | ((b2 & 0x03) << 2)


def dec_angle(d):
  raw = ((d[3] & 0x3F) << 8) | d[4]
  return raw * 0.1 - 720.0


def main():
  p = CANPacker("neta_s_canfd")

  base = {
    "ADCS2_ADAS_EPSAngleReqSt": 1,
    "ADCS2_ADAS_EPSLateralCtrlType": 3,
    "ADCS2_ADAS_EPSAngleReq": 3.35,
    "ADCS2_MsgCounter0": 5,
  }
  d = p.make_can_msg("ADCS_Fr02_08E", 1, base)[1]
  print("LCT=3 :", d.hex().upper())
  print("        b0=%02X b1=%02X b2=%02X  LDPState=%d  LateralCtrlType=%d  angle=%.2f"
        % (d[0], d[1], d[2], dec_ldp(d[0]), dec_lct(d[1], d[2]), dec_angle(d)))

  b2 = dict(base)
  b2["ADCS2_ADAS_EPSLateralCtrlType"] = 0
  d2 = p.make_can_msg("ADCS_Fr02_08E", 1, b2)[1]
  print("LCT=0 :", d2.hex().upper())
  print("        b1=%02X b2=%02X  LateralCtrlType=%d" % (d2[1], d2[2], dec_lct(d2[1], d2[2])))

  b3 = dict(base)
  b3["ADCS2_EPS_LDPState"] = 2
  d3 = p.make_can_msg("ADCS_Fr02_08E", 1, b3)[1]
  print("LDP=2 :", d3.hex().upper())
  print("        b0=%02X  LDPState=%d" % (d3[0], dec_ldp(d3[0])))

  b4 = dict(base)
  b4["ADCS2_ADAS_EPSAngleReq"] = -12.5
  d4 = p.make_can_msg("ADCS_Fr02_08E", 1, b4)[1]
  print("ang=-12.5:", d4.hex().upper(), " readback=%.2f" % dec_angle(d4))

  print()
  print("判据：")
  print("  LCT=3 行 LateralCtrlType 必须等于 3，否则 packer 未写入该信号")
  print("  LDP=2 行 LDPState 必须等于 2，否则 LDPState 信号不可写（模板值恒为 0）")
  print("  ang=-12.5 行 readback 必须约为 -12.5")


if __name__ == "__main__":
  main()
