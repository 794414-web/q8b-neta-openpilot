#!/usr/bin/env python3
"""verify_08e_bitmap.py —— 用车上同一份 DBC 反查 0x08E 每个信号的**实际落位字节/掩码**。

不用猜 Motorola 位序：直接用 CANPacker 单独置 1 个信号，看哪一位变。
这是判断「b12 的 0x10 到底是 DriveOff 还是 DecToStop」的唯一可靠办法。

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_bitmap.py
"""
import sys

sys.path.insert(0, "opendbc_repo")

from opendbc.can.packer import CANPacker  # noqa: E402
from opendbc.car import Bus  # noqa: E402
from opendbc.car.neta.values import DBC  # noqa: E402

MSG = "ADCS_Fr02_08E"

WANT = [
  "ADCS2_ADAS_EPSAngleReqSt",
  "ADCS2_ADAS_EPSLateralCtrlType",
  "ADCS2_longitudCtrlType",
  "ADCS2_LongitudCtrlAccelCtrlReq",
  "ADCS2_LongitudCtrlDecToStopReq",
  "ADCS2_LongitudCtrlDriveOff",
  "ADCS2_ADAS_EPSAngleReq",
  "ADCS2_ACC_EpbReq",
  "ADCS2_ALCDirection",
  "ADCS2_ADAS_IHBCSysState",
  "ADCS2_MsgCounter0",
  "ADCS2_Checksum0",
]


def diff(a, b):
  out = []
  for i in range(min(len(a), len(b))):
    x = a[i] ^ b[i]
    if x:
      for bit in range(8):
        if x & (1 << bit):
          out.append("b%d.bit%d" % (i, bit))
  return out


def pick_dbc():
  for fp in DBC:
    try:
      names = DBC[fp][Bus.pt]
    except Exception:  # noqa: BLE001
      continue
    print("fingerprint candidate:", fp, "->", names)
    return names
  raise SystemExit("no dbc")


def main() -> None:
  pk = CANPacker(pick_dbc())
  _, base, _ = pk.make_can_msg(MSG, 0, {})
  base = bytearray(base)
  print("base(全 0):", bytes(base).hex())

  for name in WANT:
    for val in (1, 2, 3):
      try:
        _, payload, _ = pk.make_can_msg(MSG, 0, {name: val})
      except Exception as e:  # noqa: BLE001
        print("%-40s val=%d  ERR %s" % (name, val, e))
        continue
      changed = diff(base, payload)
      # 只关心非 checksum 位
      changed = [c for c in changed if not c.startswith("b7.") and not c.startswith("b6.bit4")
                 and not c.startswith("b6.bit5") and not c.startswith("b6.bit6") and not c.startswith("b6.bit7")]
      print("%-40s val=%d -> %s   [%s]" % (name, val, changed, bytes(payload).hex()))

  # 反过来：把 DriveOff / DecToStop 各自的完整字节打印出来
  for name in ("ADCS2_LongitudCtrlDecToStopReq", "ADCS2_LongitudCtrlDriveOff"):
    _, payload, _ = pk.make_can_msg(MSG, 0, {name: 1})
    d = decode_byte(dict(zip(range(16), bytes(payload))))
    print("\n== 只置 %s=1 时 b12=0x%02X" % (name, payload[12]))


def decode_byte(_d):
  return None


if __name__ == "__main__":
  main()
