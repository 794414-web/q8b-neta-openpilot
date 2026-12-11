#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lat_units.py —— 横向单位一致性探针（车上跑，只读）

核心判据：openpilot 的 carState.steeringAngleDeg 应该是【前轮角】，
EPS 0x0B1 的 EPS1_SteeringAngle 是【方向盘角】（scale 0.0345, offset -780，
范围 ±780，语料实测 ±490）。

若二者数值相同 => carstate 没除 steerRatio => 
  · 命令发出去少 15.84 倍 => 打不动方向盘 => 出车道
  · now_angle(方向盘角) 与 apply_angle(前轮角) 相减恒 >25° => 
    FIX23 模型失效逻辑每 0.3s 开/关一次 => 方向盘抽动

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lat_units.py --secs 12
  打方向盘到 90°，再回正，再打到 -90°，全程运行
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402

RATIO = 15.84
ANGLE_K = 0.0345
ANGLE_B = -780.0
ADDR_B1 = 0x0B1
ADDR_08E = 0x08E


def dec_angle(d):
  if len(d) < 4:
    return None
  raw = (d[2] << 8) | d[3]
  return raw * ANGLE_K + ANGLE_B


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=12.0)
  a = ap.parse_args()

  sm = messaging.SubMaster(["carState", "carControl", "controlsState", "sendcan", "can"])
  last_b1 = None
  last_08e = None
  t0 = time.monotonic()
  n = 0
  rows = []

  print("t      cs.steerAngle  b1.steerAngle   cs/ratio    act.steerAngle  08E.angleCmd  latActive  longActive  enabled")
  while time.monotonic() - t0 < a.secs:
    sm.update(100)
    if not sm.updated["carState"]:
      continue
    n += 1
    cs = sm["carState"]
    cc = sm["carControl"]
    ctrl = sm["controlsState"]

    for c in sm["can"]:
      if c.address == ADDR_B1:
        last_b1 = bytes(c.dat)
      elif c.address == ADDR_08E:
        last_08e = bytes(c.dat)
    for c in sm["sendcan"]:
      if c.address == ADDR_08E and getattr(c, "src", 0) == 0:
        last_08e = bytes(c.dat)

    b1a = dec_angle(last_b1) if last_b1 else float("nan")
    cmd = None
    if last_08e and len(last_08e) >= 5:
      raw = ((last_08e[3] & 0x3F) << 8) | last_08e[4]
      cmd = raw * 0.1 - 720.0

    if n % 5 == 0:
      rows.append((cs.steeringAngleDeg, b1a, cc.actuators.steeringAngleDeg,
                   cmd if cmd is not None else float("nan"),
                   bool(cc.latActive), bool(cc.longActive), bool(cs.cruiseState.enabled)))
      print("%5.2f  %13.2f  %13.2f  %11.2f  %15.2f  %11.2f  %-9d  %-10d  %d" % (
        time.monotonic() - t0, cs.steeringAngleDeg, b1a,
        cs.steeringAngleDeg / RATIO, cc.actuators.steeringAngleDeg,
        cmd if cmd is not None else float("nan"),
        int(bool(cc.latActive)), int(bool(cc.longActive)), int(bool(cs.cruiseState.enabled))))

    if n > 4000:
      break

  print("\n" + "=" * 78)
  if not rows:
    print("无数据")
    return
  import statistics
  xs = [r[0] for r in rows]
  bs = [r[1] for r in rows if r[1] == r[1]]
  print("cs.steeringAngleDeg  min=%8.2f max=%8.2f  span=%7.2f" % (min(xs), max(xs), max(xs) - min(xs)))
  if bs:
    print("b1.steeringAngle     min=%8.2f max=%8.2f  span=%7.2f" % (min(bs), max(bs), max(bs) - min(bs)))
    diffs = [abs(r[0] - r[1]) for r in rows if r[1] == r[1]]
    print("|cs - b1|  mean=%7.3f  max=%7.3f   => 接近 0 表示 carstate 直接照抄方向盘角" % (
      sum(diffs) / len(diffs), max(diffs)))
    cosc = [(r[0], r[1]) for r in rows if r[1] == r[1]]
    if len(cosc) > 2:
      mx = sum(p[0] for p in cosc) / len(cosc)
      my = sum(p[1] for p in cosc) / len(cosc)
      cov = sum((p[0] - mx) * (p[1] - my) for p in cosc) / len(cosc)
      sx = (sum((p[0] - mx) ** 2 for p in cosc) / len(cosc)) ** 0.5
      sy = (sum((p[1] - my) ** 2 for p in cosc) / len(cosc)) ** 0.5
      print("corr(cs, b1) = %+.4f   (接近 1.0 = 同一个数)" % (cov / (sx * sy + 1e-12)))
  print("\n判定：")
  print("  |cs-b1| ≈ 0 且 corr ≈ 1  => carstate 未除 steerRatio(15.84)，单位错位已确认")
  print("  |cs-b1| ≈ |b1|/15.84     => 已除，单位正确")
  print("  期望口径：cs.steeringAngleDeg 应 ≈ b1/15.84，actuators 与 cs 同单位，")
  print("           0x08E.angleCmd 应是【方向盘角】= actuators * 15.84（语料实测同量级）")


if __name__ == "__main__":
  main()
