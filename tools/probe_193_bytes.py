#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_193_bytes.py —— 抓本车 0x193 原始 64 字节 + 关键字节，并给出使能帧预览。

输出：
  · 0x193 全长 hex（DLC 64）
  · b3 / b6 / b20 现值（b3=0x02 是纵向使能位，b6 版本相关，b20 绝对不能动）
  · 我方拟发帧（只改 b3）与 Mac 定案配方帧（b3=0x02, b6=0x41）对照
  · 同时给出 0x08E 当前帧与 b13 解码

用法：
  .venv/bin/python tools/probe_193_bytes.py --secs 5
"""
import argparse
import sys
import time
from collections import Counter

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402

A_08E = 0x08E
A_193 = 0x193


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=5.0)
  args = ap.parse_args()

  sm = messaging.SubMaster(["can", "carState"])
  sm.update(0)

  cnt193 = Counter()
  cnt08e = Counter()
  t0 = time.monotonic()
  while time.monotonic() - t0 < args.secs:
    sm.update(20)
    for fr in sm["can"]:
      a = int(fr.address)
      src = int(fr.src)
      if a == A_193 and len(fr.dat) >= 24:
        cnt193[(src, bytes(fr.dat))] += 1
      elif a == A_08E and len(fr.dat) == 16:
        cnt08e[(src, bytes(fr.dat))] += 1

  print("=" * 96)
  print("0x193（DLC 64）—— 按 (src, 全字节) 去重前 6 组")
  print("=" * 96)
  if not cnt193:
    print("  !! 没收到 0x193")
  for (src, d), n in cnt193.most_common(6):
    tag = "TX" if src & 0x80 else "RX"
    bus = src & 0x07
    print("  %s bus%d n=%-4d len=%-3d b3=0x%02X b6=0x%02X b7=0x%02X b20=0x%02X"
          % (tag, bus, n, len(d), d[3], d[6], d[7], d[20]))
    print("     %s" % d.hex())

  print()
  print("=" * 96)
  print("0x193 使能帧预览（只动 b3；b20 绝不碰）")
  print("=" * 96)
  if cnt193:
    (src, base), n = cnt193.most_common(1)[0]
    print("  原厂基准帧 b3=0x%02X b6=0x%02X b20=0x%02X" % (base[3], base[6], base[20]))
    d1 = bytearray(base)
    d1[3] = 0x02
    print("  A) 只改 b3=0x02            : %s" % bytes(d1).hex())
    d2 = bytearray(base)
    d2[3] = 0x02
    d2[6] = 0x41
    print("  B) b3=0x02 + b6=0x41 (Mac 定案): %s" % bytes(d2).hex())
    d3 = bytearray(base)
    print("  C) 原样转发（不动）        : %s" % bytes(d3).hex())

  print()
  print("=" * 96)
  print("0x08E 当前帧（按 src 分类）")
  print("=" * 96)
  if not cnt08e:
    print("  !! 没收到 0x08E")
  for (src, d), n in cnt08e.most_common(6):
    tag = "TX" if src & 0x80 else "RX"
    bus = src & 0x07
    enc = ((d[13] << 3) | (d[14] >> 5)) - 1023
    print("  %s bus%d n=%-4d b0=0x%02X b1=0x%02X b5=0x%02X b12=0x%02X b13=0x%02X b14=0x%02X"
          % (tag, bus, n, d[0], d[1], d[5], d[12], d[13], d[14]))
    print("     enc=%+d  accel=%+.3f m/s²  (b13偏置 %+d LSB)" % (enc, enc * 0.0106875, d[13] - 0x7F))
    print("     %s" % d.hex())

  cs = sm["carState"]
  print()
  print("车状态: gear=%s vEgo=%.2f standstill=%d brake=%d gas=%.2f EPB=%d parkBrake=%d"
        % (cs.gearShifter, cs.vEgo, cs.standstill, cs.brakePressed, cs.gas,
           cs.cruiseState.idbEPBActive, cs.parkingBrake))
  return 0


if __name__ == "__main__":
  sys.exit(main())
