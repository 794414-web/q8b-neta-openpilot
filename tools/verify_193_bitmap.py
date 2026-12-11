#!/usr/bin/env python3
"""verify_193_bitmap.py —— 反查 0x193 关键信号的落位字节/掩码。

和 verify_08e_bitmap.py 同一手法：CANPacker 单独置 1 个信号，看哪一位变。
重点信号：
  ADCS8_ACCState                     —— 原厂 ACC 状态（1=待机 2=激活）
  ADCS8_longitudCtrlTargetValidity   —— 纵向目标有效
  ADCS8_longitudCtrlSetSpeed         —— 设定车速
  ADCS8_ADAS_DriveOffPossilbe        —— 允许起步（起步闸门嫌疑点）
  ADCS8_DriveOffinhibitionObjType    —— 起步抑制原因
  ADCS12_DriveOffBroadcast           —— 起步广播
"""
import sys

sys.path.insert(0, "opendbc_repo")

from opendbc.can.packer import CANPacker  # noqa: E402
from opendbc.car import Bus  # noqa: E402
from opendbc.car.neta.values import DBC  # noqa: E402

MSG = "ADCS_Fr08_193"

WANT = [
  "ADCS8_ACCState",
  "ADCS8_NPilot_SysState",
  "ADCS8_NNPSysState",
  "ADCS8_longitudCtrlTargetValidity",
  "ADCS8_longitudCtrlSetSpeed",
  "ADCS8_longitudCtrlSetDistance",
  "ADCS8_ADAS_DriveOffPossilbe",
  "ADCS8_DriveOffinhibitionObjType",
  "ADCS8_Lanechangedirection",
  "ADCS8_Lanechangeinfor",
]


def masks(base: bytes, payload: bytes):
  out = []
  for i in range(min(len(base), len(payload))):
    x = base[i] ^ payload[i]
    for bit in range(8):
      if x & (1 << bit):
        out.append("b%d.bit%d(0x%02X)" % (i, bit, 1 << bit))
  return out


def main() -> None:
  fp = None
  for k in DBC:
    fp = k
    break
  print("fingerprint:", fp, "dbc:", DBC[fp][Bus.pt])
  pk = CANPacker(DBC[fp][Bus.pt])
  _, base, _ = pk.make_can_msg(MSG, 0, {})
  base = bytes(base)
  print("base len:", len(base), "head:", base[:24].hex())

  for name in WANT:
    for val in (1, 2, 3, 0x41):
      try:
        _, payload, _ = pk.make_can_msg(MSG, 0, {name: val})
      except Exception as e:  # noqa: BLE001
        print("%-36s val=%-4s ERR %s" % (name, val, e))
        continue
      m = masks(base, bytes(payload))
      print("%-36s val=%-4s -> %s" % (name, val, m))


if __name__ == "__main__":
  main()
