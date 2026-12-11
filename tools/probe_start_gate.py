#!/usr/bin/env python3
"""
probe_start_gate.py -- 起步闸门探针（纯字节手解，不依赖 DBC/CANParser）

场景：D 档、松 EPB、静止，OP 已发出 +1.5 m/s^2，但 vEgo 不动。
读全部可能拦住起步的原车信号，判断是「闸门」还是「帧内容」。

信号（DBC neta_s_canfd.dbc 位定义，Motorola @0）：
  0x0E3  VCU_Fr05_0E3   VCU5_ActGear 2|3, ActGearValid 3|1, HVReady 11|1,
                        AccelPosition 39|8, AccelPositionValid 15|1
  0x108  VCU_Fr0E_108   VCU14_ACC_Ready 2|1
  0x136  ADCS_F12_136   ADCS12_ADAS_DriveOffinhibition 80|1
  0x193  ADCS_Fr08_193  ADCS8_ADAS_DriveOffPossilbe 211|1,
                        ADCS8_DriveOffinhibitionObjType 222|3
  0x12B  IDB_Fr06_12B   IDB6_EPBStatus 34|3, IDB6_EPBAvailable 37|3
  0x12D  IDB_Fr07_12D   IDB7_DynParkBrkByIDBActive 21|1
  0x08E  ADCS_Fr02_08E  ADCS2_ACC_EpbReq 47|2, ADCS2_LongitudCtrlDriveOff 100|1, 99|1

用法：
  .venv/bin/python tools/probe_start_gate.py --secs 6
"""
from __future__ import annotations

import argparse
import sys
import time
from collections import Counter

sys.path.insert(0, "opendbc_repo")

from cereal import messaging  # noqa: E402

GEAR = {0: "Default", 1: "Park", 2: "Reverse", 3: "Neutral", 4: "Drive", 5: "S", 7: "Invalid"}
EPB = {0: "Released", 1: "Applying", 2: "Applied", 3: "Releasing"}


def moto(data: bytes, start: int, length: int) -> int:
  """Motorola (@0) 位段取值。

  本车 DBC 的起始位编号规则（已实测校准）：
    编号 n 对应 byte (n//8) 的 bit (n%8)，即字节内 LSB=0；
    start 是该信号的 MSB，取位顺序为 bit 号递减，跨字节时跳到下一字节 bit7。
  校准依据：VCU5_ActGear 2|3 在 D 档得 4(Drive)、VCU5_AccelPosition 39|8 未踩油门得 0、
            IDB6_EPBStatus 34|3 松手刹得 0(Released)。
  """
  val = 0
  byte = start // 8
  bit = start % 8
  for _ in range(length):
    if byte >= len(data):
      return val
    val = (val << 1) | ((data[byte] >> bit) & 1)
    if bit == 0:
      byte += 1
      bit = 7
    else:
      bit -= 1
  return val


WATCH = {
  0x0E3: ("VCU_Fr05", [("ActGear", 2, 3), ("ActGearValid", 3, 1), ("HVReady", 11, 1),
                       ("AccelPosValid", 15, 1), ("AccelPos", 39, 8)]),
  0x108: ("VCU_Fr0E", [("ACC_Ready", 2, 1)]),
  0x136: ("ADCS_F12", [("DriveOffInhibition", 80, 1)]),
  0x193: ("ADCS_Fr08", [("DriveOffPossible", 211, 1), ("DriveOffInhibObjType", 222, 3)]),
  0x12B: ("IDB_Fr06", [("EPBStatus", 34, 3), ("EPBAvailable", 37, 3)]),
  0x12D: ("IDB_Fr07", [("DynParkBrkActive", 21, 1)]),
  0x08E: ("ADCS_Fr02", [("ACC_EpbReq", 47, 2), ("longType", 100, 1), ("DriveOff", 99, 1)]),
}


def main() -> None:
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  args = ap.parse_args()

  sm = messaging.SubMaster(["can", "carState"])
  sm.update(0)

  t0 = time.monotonic()
  seen = Counter()
  latest = {}
  last_line = None

  while (time.monotonic() - t0) < args.secs:
    sm.update(20)
    for fr in sm["can"]:
      addr = int(fr.address)
      if addr not in WATCH:
        continue
      d = bytes(fr.dat)
      tx = bool(int(fr.src) & 0x80)
      if not tx:
        latest[addr] = d
      seen[(addr, "TX" if tx else "RX")] += 1

    line = []
    g = moto(latest.get(0x0E3, b"\x00" * 8), 2, 3)
    line.append("gear=%s/%s" % (GEAR.get(g, g), moto(latest.get(0x0E3, b"\x00" * 8), 3, 1)))
    line.append("hv=%d" % moto(latest.get(0x0E3, b"\x00" * 8), 11, 1))
    line.append("accPos=%d" % moto(latest.get(0x0E3, b"\x00" * 8), 39, 8))
    line.append("vcuACCReady=%d" % moto(latest.get(0x108, b"\x00" * 8), 2, 1))
    e = moto(latest.get(0x12B, b"\x00" * 8), 34, 3)
    line.append("epb=%s" % EPB.get(e, e))
    line.append("dynParkBrk=%d" % moto(latest.get(0x12D, b"\x00" * 16), 21, 1))
    line.append("dfoInhib=%d" % moto(latest.get(0x136, b"\x00" * 16), 80, 1))
    line.append("dfoPoss=%d" % moto(latest.get(0x193, b"\x00" * 64), 211, 1))
    line.append("dfoObj=%d" % moto(latest.get(0x193, b"\x00" * 64), 222, 3))
    line.append("txEpbReq=%d" % moto(latest.get(0x08E, b"\x00" * 16), 47, 2))
    line.append("txDrvOff=%d" % moto(latest.get(0x08E, b"\x00" * 16), 99, 1))
    line.append("txLonType=%d" % moto(latest.get(0x08E, b"\x00" * 16), 100, 1))

    cur = "  ".join(line)
    if cur != last_line:
      cs = sm["carState"]
      print("%6.2f  %s  | vEgo=%.2f standstill=%d brk=%d gas=%d"
            % (time.monotonic() - t0, cur, cs.vEgo, cs.standstill, cs.brakePressed, int(cs.gas > 0)))
      last_line = cur

  print("\n=== 帧计数 ===")
  for (addr, kind), n in sorted(seen.items()):
    print("0x%03X %s  n=%d" % (addr, kind, n))

  print("\n=== 原始帧 ===")
  for addr in sorted(latest):
    print("0x%03X  %s" % (addr, latest[addr].hex()))

  print("\n=== 判定 ===")
  d3 = latest.get(0x0E3, b"\x00" * 8)
  g = moto(d3, 2, 3)
  e = moto(latest.get(0x12B, b"\x00" * 8), 34, 3)
  inhib = moto(latest.get(0x136, b"\x00" * 16), 80, 1)
  ready = moto(latest.get(0x108, b"\x00" * 8), 2, 1)
  hv = moto(d3, 11, 1)

  if g != 4:
    print("否决：VCU5_ActGear=%s，原车 VCU 未确认 Drive" % GEAR.get(g, g))
  elif e in (1, 2):
    print("否决：EPBStatus=%s，电子手刹未释放" % EPB.get(e))
  elif inhib == 1:
    print("否决：ADAS_DriveOffinhibition=1，原车明确禁止 ADAS 起步")
  elif ready != 1:
    print("可疑：VCU14_ACC_Ready=%d，VCU 未报 ACC 就绪" % ready)
  elif hv != 1:
    print("可疑：VCU5_HVReady=%d，高压未就绪" % hv)
  else:
    print("闸门全开（档位 Drive / EPB Released / 无抑制 / VCU ACC Ready / HV Ready）")


if __name__ == "__main__":
  main()
