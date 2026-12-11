#!/usr/bin/env python3
"""0x08E 位落点差分验证：逐信号改值 -> 观察帧 bit 变化 -> 与 DBC 声明位比对。

不依赖任何解码库，只用 packer 编码 + bit 差分，结论唯一。

DBC 声明（neta_s_canfd.dbc）：
  ADCS2_ADAS_EPSAngleReqSt        0|1@0+
  ADCS2_EPS_LDPState              3|3@0+
  ADCS2_ADAS_EPSLateralCtrlType   14|4@0+
  ADCS2_ADAS_EPSAngleReq          29|14@0+ (0.1,-720)
  ADCS2_MsgCounter0               51|4@0+
  ADCS2_longitudCtrlType          98|3@0+
  ADCS2_LongitudCtrlDecToStopReq  99|1@0+
  ADCS2_LongitudCtrlDriveOff      100|1@0+
  ADCS2_LongitudCtrlAccelCtrlReq  116|1@0+
  ADCS2_LongitudCtrlTargetAccel   111|11@0+ (0.01,-10.23)

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_bits.py
"""
import sys

sys.path.insert(0, "opendbc_repo")

from opendbc.can.packer import CANPacker

DBC = "neta_s_canfd"
MSG = "ADCS_Fr02_08E"

DECLARED = {
  "ADCS2_ADAS_EPSAngleReqSt": (0, 1),
  "ADCS2_EPS_LDPState": (3, 3),
  "ADCS2_ADAS_EPSLateralCtrlType": (14, 4),
  "ADCS2_ADAS_EPSAngleReq": (29, 14),
  "ADCS2_MsgCounter0": (51, 4),
  "ADCS2_longitudCtrlType": (98, 3),
  "ADCS2_LongitudCtrlDecToStopReq": (99, 1),
  "ADCS2_LongitudCtrlDriveOff": (100, 1),
  "ADCS2_LongitudCtrlAccelCtrlReq": (116, 1),
  "ADCS2_LongitudCtrlTargetAccel": (111, 11),
}


def bit_indexes(a, b):
  out = []
  for i in range(len(a)):
    x = a[i] ^ b[i]
    for bit in range(8):
      if x >> bit & 1:
        out.append(i * 8 + bit)
  return sorted(out)


def motorola_bits(start, length):
  """DBC 声明位 -> 绝对 bit 集合（Motorola: 从 start 起向低位走，逐字节内 MSB->LSB）。"""
  bits = []
  pos = start
  for _ in range(length):
    bits.append(pos)
    pos = pos - 1 if pos % 8 != 0 else pos + 15
  return sorted(bits)


def main():
  p = CANPacker(DBC)
  base = {"ADCS2_MsgCounter0": 0}
  b0 = p.make_can_msg(MSG, 1, base)[1]

  print("baseline:", b0.hex().upper())
  print()
  print("%-34s %-16s %-10s %s" % ("signal", "declared_bits", "hit_bits", "verdict"))
  print("-" * 100)

  for sig, (start, length) in DECLARED.items():
    if "AngleReq" in sig:
      test_val = 12.5
    elif "Accel" in sig and "Ctrl" not in sig:
      test_val = 2.5
    else:
      test_val = 2 if length > 1 else 1
    m = dict(base)
    m[sig] = test_val
    d = p.make_can_msg(MSG, 1, m)[1]
    hit = bit_indexes(b0, d)
    declared = motorola_bits(start, length)
    ok = "WRITABLE" if hit else "NOT WRITTEN"
    if hit and set(declared) != set(hit):
      ok = "OK(bits match)" if set(declared) == set(hit) else "MISMATCH"
    print("%-34s %-16s %-10s %s" % (sig, f"{start}|{length}", str(hit)[:40], ok))
    if hit and set(declared) != set(hit):
      print("    declared bits:", declared)
      print("    actual   bits:", hit)


if __name__ == "__main__":
  main()
