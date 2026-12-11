#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lon_rolling_ab.py —— 车已经在动的时候做 0x08E 的 A/B 差分。

为什么静止起步测不出来
----------------------
2026-11-30 21:3x 原地实测（全部逐帧抓包确认）：
  * 0x08E 激活帧 b0=0x00 b1=0x18 b5=0x02 b12=0x01 b13=0x86(=0.60 m/s²)
  * bus2 上 200 Hz（双发），CRC 与原厂 100% 一致（400/400 原车帧命中）
  * 0x193 b3=0x02 在 bus2 上 68 Hz，已超过原厂 40.5 Hz
  * vEgo 恒 0.000，standstill 恒 True
结论：整车在静止时根本不接受纵向加速度请求（AVH/蠕行锁止），
      命令对错无法用"车动不动"来判定。

所以判据要从"能不能起步"换成"在动的时候能不能改变加速度"：
  A 段 override=0   -> 车按自身蠕行/滑行减速
  B 段 override=80  -> 我方要求 +0.80 m/s²
比较两段的 vEgo 斜率差。

前提：
  * D 档、EPB 松开、两踏板都不踩
  * vEgo 在 1.5 ~ 8.0 m/s（先让车自己走起来，人不要扶方向盘以外的操作）
  * YJ08EAccelOvr 可写（YJ-FIX47 已打）

用法：
  .venv/bin/python tools/lon_rolling_ab.py --segs 3 --accel 80
  .venv/bin/python tools/lon_rolling_ab.py --precheck

默认值：--segs 3 --dur 1.5 --settle 0.35 --accel 80 --vmin 1.0 --vmax 9.0
"""
import argparse
import csv
import sys
import time

from cereal import messaging
from common.params_pyx import Params

A_08E = 0x08E
A_193 = 0x193
OVR_KEY = "YJ08EAccelOvr"


def g(obj, name, default=None):
  try:
    return getattr(obj, name)
  except Exception:
    return default


def slope(ts, vs):
  n = len(ts)
  if n < 8:
    return None
  mt = sum(ts) / n
  mv = sum(vs) / n
  num = sum((t - mt) * (v - mv) for t, v in zip(ts, vs))
  den = sum((t - mt) ** 2 for t in ts)
  return num / den if den > 1e-9 else None


def scan(can_msg, acc):
  for m in can_msg:
    a = int(g(m, "address", -1))
    if a not in (A_08E, A_193):
      continue
    s = int(g(m, "src", -1))
    if not (s & 0x80) or (s & 0x7F) != 2:
      continue
    d = bytes(g(m, "dat", b""))
    if a == A_08E and len(d) >= 15:
      acc["b13"] = d[13]
    elif a == A_193 and len(d) >= 4:
      acc["b3"] = d[3]


def precheck(sm, vmin, vmax):
  sm.update(0)
  cs = sm["carState"]
  gear = str(g(cs, "gearShifter", "?"))
  v = float(g(cs, "vEgo", 0.0))
  brake = bool(g(cs, "brakePressed", False))
  gas = float(g(cs, "gas", 0.0)) > 0.01 or bool(g(cs, "gasPressed", False))
  cr = g(cs, "cruiseState", None)
  epb = bool(g(cr, "idbEPBActive", False)) if cr is not None else True

  print("=" * 78)
  print("前置检查")
  print("  gear=%s  vEgo=%.2f m/s  EPB=%s  brake=%s  gas=%s" % (gear, v, epb, brake, gas))
  bad = []
  if gear != "drive":
    bad.append("档位 = %s（必须 D 档）" % gear)
  if epb:
    bad.append("EPB 仍拉起（必须松开）")
  if brake:
    bad.append("刹车被踩住（松脚，车要能自己滑）")
  if gas:
    bad.append("油门被踩住（松脚，否则污染差分）")
  if v < vmin:
    bad.append("vEgo=%.2f < %.1f m/s（先让车走起来，轻踩油门到 5 km/h 再松）" % (v, vmin))
  if v > vmax:
    bad.append("vEgo=%.2f > %.1f m/s（太快，先减速）" % (v, vmax))
  for b in bad:
    print("  !! " + b)
  print("  结论: " + ("前置条件满足" if not bad else "前置条件不满足"))
  print("=" * 78)
  return not bad


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--segs", type=int, default=3)
  ap.add_argument("--dur", type=float, default=1.5)
  ap.add_argument("--settle", type=float, default=0.35)
  ap.add_argument("--accel", type=int, default=80, help="B 段命令 0.01 m/s²（80 = 0.80）")
  ap.add_argument("--vmin", type=float, default=1.0)
  ap.add_argument("--vmax", type=float, default=9.0)
  ap.add_argument("--precheck", action="store_true")
  ap.add_argument("--wait", type=float, default=0.0,
                  help="最多等这么多秒让驾驶员把车滑到窗口内（松油门/松刹车/保持 D），0=不等")
  ap.add_argument("--maxsteer", type=float, default=25.0,
                  help="窗口内允许的最大方向盘角度（度），超过说明在转弯，不开始测试")
  ap.add_argument("--out", default="/tmp/lon_rolling_ab.csv")
  args = ap.parse_args()

  p = Params()
  sm = messaging.SubMaster(["carState", "can"])

  try:
    p.put(OVR_KEY, 0)
    if p.get(OVR_KEY) is None:
      raise RuntimeError("readback None")
  except Exception as e:
    print("!! 写 %s 失败：%s（先打 YJ-FIX47 并重编 params_pyx.so）" % (OVR_KEY, e))
    return 2

  if args.wait > 0:
    print("等待窗口：最多 %.0fs，需要 D 档 / EPB 松开 / 两踏板不踩 / vEgo %.1f~%.1f m/s"
          % (args.wait, args.vmin, args.vmax))
    tw = time.monotonic()
    streak = 0
    last_report = 0.0
    while time.monotonic() - tw < args.wait:
      sm.update(50)
      cs = sm["carState"]
      gear = str(g(cs, "gearShifter", "?"))
      v = float(g(cs, "vEgo", 0.0))
      brake = bool(g(cs, "brakePressed", False))
      gas = float(g(cs, "gas", 0.0)) > 0.01 or bool(g(cs, "gasPressed", False))
      cr = g(cs, "cruiseState", None)
      epb = bool(g(cr, "idbEPBActive", False)) if cr is not None else True
      steer = abs(float(g(cs, "steeringAngleDeg", 0.0) or 0.0))
      ok = (gear == "drive" and not epb and not brake and not gas
            and args.vmin <= v <= args.vmax and steer <= args.maxsteer)
      streak = streak + 1 if ok else 0
      if ok and streak >= 5:
        print("  条件满足（等待 %.1fs，vEgo=%.2f m/s，方向盘 %.1f°）"
              % (time.monotonic() - tw, v, steer))
        break
      if time.monotonic() - last_report > 1.0:
        last_report = time.monotonic()
        print("  ... gear=%s vEgo=%.2f EPB=%s brake=%s gas=%s steer=%.0f°"
              % (gear, v, epb, brake, gas, steer))
      time.sleep(0.05)
    if streak < 5:
      print("  等待超时，仍按当前状态做一次前置检查")

  if not precheck(sm, args.vmin, args.vmax):
    return 3
  if args.precheck:
    return 0

  def stop(code, why):
    try:
      p.put(OVR_KEY, 0)
    except Exception:
      pass
    print("\n!! 中止: %s  （%s 已复位 0）" % (why, OVR_KEY))
    return code

  plan = []
  for i in range(args.segs):
    plan.append(("A%d" % i, 0))
    plan.append(("B%d" % i, args.accel))

  rows, seg = [], []
  print("\n开始：%d 段 × (%.2fs 稳定 + %.2fs 采样)，B 段 %.2f m/s²"
        % (len(plan), args.settle, args.dur, args.accel / 100.0))
  print("-" * 78)

  for label, ovr in plan:
    p.put(OVR_KEY, int(ovr))
    t_sw = time.monotonic()
    while time.monotonic() - t_sw < args.settle:
      sm.update(10)
      cs = sm["carState"]
      if bool(g(cs, "brakePressed", False)) or bool(g(cs, "gasPressed", False)):
        return stop(4, "踏板被踩 (%s)" % label)
      if str(g(cs, "gearShifter", "?")) != "drive":
        return stop(6, "档位离开 D (%s)" % label)

    ts, vs = [], []
    seen = {"b13": None, "b3": None}
    t0 = time.monotonic()
    while time.monotonic() - t0 < args.dur:
      sm.update(10)
      cs = sm["carState"]
      t = time.monotonic() - t0
      v = float(g(cs, "vEgo", 0.0))
      ts.append(t)
      vs.append(v)
      scan(sm["can"], seen)
      if bool(g(cs, "brakePressed", False)) or bool(g(cs, "gasPressed", False)):
        return stop(4, "踏板被踩 (%s)" % label)
      if v > args.vmax:
        return stop(5, "vEgo=%.2f 超过 %.1f (%s)" % (v, args.vmax, label))
      if str(g(cs, "gearShifter", "?")) != "drive":
        return stop(6, "档位离开 D (%s)" % label)
      st = abs(float(g(cs, "steeringAngleDeg", 0.0) or 0.0))
      if st > args.maxsteer + 15.0:
        return stop(8, "方向盘转角 %.0f° 超过 %.0f° (%s)" % (st, args.maxsteer + 15.0, label))
      rows.append([round(time.monotonic() - t0, 4), label, int(ovr), round(v, 4),
                   -1 if seen["b13"] is None else int(seen["b13"]),
                   -1 if seen["b3"] is None else int(seen["b3"])])

    a = slope(ts, vs)
    dv = (vs[-1] - vs[0]) if vs else 0.0
    seg.append((label, int(ovr), a, dv, seen["b13"], seen["b3"]))
    print("  %-4s ovr=%-4d n=%-4d a=%s  Δv=%+.3f  b13=%-6s b3=%s"
          % (label, ovr, len(vs), " n/a" if a is None else "%+.3f" % a, dv,
             "-" if seen["b13"] is None else hex(seen["b13"]),
             "-" if seen["b3"] is None else hex(seen["b3"])))

  p.put(OVR_KEY, 0)

  def avg(tag):
    vals = [r[2] for r in seg if r[0].startswith(tag) and r[2] is not None]
    return sum(vals) / len(vals) if vals else None

  aA, aB = avg("A"), avg("B")
  print("=" * 78)
  print("汇总（%s 已复位 0）" % OVR_KEY)
  if aA is None or aB is None:
    print("  样本不足")
    return 7
  d = aB - aA
  print("  A 段（我方不请求）平均加速度 : %+.3f m/s²" % aA)
  print("  B 段（请求 %+.2f）平均加速度 : %+.3f m/s²" % (args.accel / 100.0, aB))
  print("  Δa = %+.3f m/s²" % d)
  print("-" * 78)
  if d > 0.20:
    print("  结论: 行驶中 0x08E 纵向命令生效（Δa > 0.20）。纵向链打通。")
  elif d > 0.08:
    print("  结论: 弱响应（0.08 < Δa ≤ 0.20）。命令被部分采纳，加大 --accel 复测。")
  else:
    print("  结论: 行驶中也无效（Δa ≤ 0.08）。0x08E 通道不被采纳，转 0x08F / 别的纵向入口。")
  print("=" * 78)

  try:
    with open(args.out, "w", newline="") as f:
      w = csv.writer(f)
      w.writerow(["t_s", "phase", "ovr_raw", "vEgo", "b13_08e", "b3_193"])
      w.writerows(rows)
    print("逐帧数据: %s (%d 行)" % (args.out, len(rows)))
  except Exception as e:
    print("写 CSV 失败: %s" % e)

  return 0 if d > 0.20 else 1


if __name__ == "__main__":
  sys.exit(main())
