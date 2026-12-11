#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_193_enable.py —— 验收 YJ-FIX43：0x193 纵向使能环到底有没有发出去。

同时看三条：
  · TX 0x08E —— 我方的纵向请求帧（bus0）
  · TX 0x193 —— 我方使能帧（bus2），b3 应为 0x02
  · RX 0x193 —— 原厂使能帧（bus2），b3 应为 0x06/0x07

判定：
  纵向上电（CC.longActive=1）时 TX 0x193 计数应 ≈ acc 帧数 / 5（20Hz vs 100Hz）
  TX 0x193 的 b3 应恒为 0x02，b20 应与原厂完全相同

用法：
  .venv/bin/python tools/probe_193_enable.py --secs 8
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
  ap.add_argument("--secs", type=float, default=8.0)
  args = ap.parse_args()

  sm = messaging.SubMaster(["can", "carState", "carControl", "controlsState"])
  sm.update(0)

  tx08e = 0
  tx193 = 0
  rx08e = 0
  rx193 = 0
  tx08e_first = None
  tx193_b3 = Counter()
  tx193_b20 = Counter()
  rx193_b3 = Counter()
  rx193_b6 = Counter()
  rx193_b20 = Counter()
  tx193_first = None
  long_frames = 0
  cc_frames = 0

  t0 = time.monotonic()
  while time.monotonic() - t0 < args.secs:
    sm.update(20)
    for fr in sm["can"]:
      a = int(fr.address)
      src = int(fr.src)
      d = bytes(fr.dat)
      is_tx = bool(src & 0x80)
      if a == A_08E and len(d) == 16:
        if is_tx:
          tx08e += 1
          if tx08e_first is None:
            tx08e_first = d
        else:
          rx08e += 1
      elif a == A_193 and len(d) >= 24:
        if is_tx:
          tx193 += 1
          tx193_b3[d[3]] += 1
          tx193_b20[d[20]] += 1
          if tx193_first is None:
            tx193_first = d
        else:
          rx193 += 1
          rx193_b3[d[3]] += 1
          rx193_b6[d[6]] += 1
          rx193_b20[d[20]] += 1
    if sm.updated["carControl"]:
      cc_frames += 1
      if sm["carControl"].latActive or sm["carControl"].cruiseControl.override:
        pass
    if sm.updated["controlsState"]:
      cs = sm["controlsState"]
      if cs.longControlState.raw >= 1:
        long_frames += 1

  cs = sm["carState"]
  print("=" * 78)
  print("车辆: gear=%s vEgo=%.2f standstill=%d brake=%d gas=%.2f EPB=%d"
        % (cs.gearShifter, cs.vEgo, cs.standstill, cs.brakePressed, cs.gas,
           cs.cruiseState.idbEPBActive))
  print("=" * 78)
  print("0x08E  TX %-5d  RX %-5d" % (tx08e, rx08e))
  if tx08e_first is not None:
    enc = ((tx08e_first[13] << 3) | (tx08e_first[14] >> 5)) - 1023
    print("   TX 首帧 %s" % tx08e_first.hex())
    print("           b0=0x%02X b1=0x%02X b5=0x%02X b12=0x%02X  enc=%+d (%.3f m/s²)"
          % (tx08e_first[0], tx08e_first[1], tx08e_first[5], tx08e_first[12],
             enc, enc * 0.0106875))
  print()
  print("0x193  TX %-5d  RX %-5d" % (tx193, rx193))
  if tx193:
    print("   TX b3 分布: %s" % dict(tx193_b3))
    print("   TX b20 分布: %s" % dict(tx193_b20))
    print("   TX 首帧 %s" % tx193_first.hex())
  else:
    print("   !! 我方没有发出 0x193 —— FIX43 路径未触发（需 CC.longActive 且 acc_req）")
  print("   RX b3 分布: %s" % dict(rx193_b3))
  print("   RX b6 分布: %s" % dict(rx193_b6))
  print("   RX b20 分布: %s" % dict(rx193_b20))
  print()
  print("longControlState>=1 帧数: %d   carControl 帧数: %d" % (long_frames, cc_frames))
  return 0


if __name__ == "__main__":
  sys.exit(main())
