#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lon_creep_ab.py —— 原地起步 A/B 差分：证明 0x08E 加速度命令真的在控车。

为什么必须差分
--------------
自动挡挂 D 档松刹车，车自己会蠕行（约 0.1~0.3 m/s²）。所以「看到 vEgo 动了」
证明不了任何事 —— 可能是变速箱蠕行，也可能是我方在控。Mac 报告里的归因表
之所以可信，就是因为它做了「同一 0x08E 帧型 / 只改一个变量」的对照。

做法：把 0x08E 的 accel 命令在 0（A 段）和设定值（B 段）之间交替，各自采样
一段 vEgo，对时间做最小二乘求斜率，比较两段加速度差。

前提（脚本自己检查，不满足直接退出，不会发任何东西）：
  * gearShifter == drive
  * 电子手刹已松开（idbEPBActive == False）
  * 油门、刹车都没踩
  * vEgo < 1.0 m/s（还在起步区）
  * 能写 YJ08EAccelOvr（= YJ-FIX47 已打过并重编过 params_pyx.so）

需要配合的代码状态：
  * YJ-FIX43/44/45/46：0x193 使能环 b3=0x02 落在 bus2
  * YJ-FIX47：YJ08EAccelOvr 生效
  * CP.openpilotLongitudinalControl == True、ACC 已接合（或 YJForceAccEnabled=1）

用法：
  .venv/bin/python tools/lon_creep_ab.py --precheck
  .venv/bin/python tools/lon_creep_ab.py --segs 3 --accel 60
  .venv/bin/python tools/lon_creep_ab.py --segs 4 --accel 80 --vmax 3.0 --out /tmp/creep_ab.csv

默认值：--segs 3、--dur 1.8、--settle 0.45、--accel 60（0.60 m/s²）、--vmax 3.0
"""
import argparse
import csv
import sys
import time

from cereal import messaging
from common.params_pyx import Params

A_08E = 0x08E
OVR_KEY = "YJ08EAccelOvr"


def g(obj, name, default=None):
  try:
    return getattr(obj, name)
  except Exception:
    return default


def slope(ts, vs):
  """最小二乘斜率，单位 m/s²。"""
  n = len(ts)
  if n < 8:
    return None
  mt = sum(ts) / n
  mv = sum(vs) / n
  num = sum((t - mt) * (v - mv) for t, v in zip(ts, vs))
  den = sum((t - mt) ** 2 for t in ts)
  if den <= 1e-9:
    return None
  return num / den


def read_08e_b13(can_msg):
  """bus0 上的 0x08E 就是我方发的（原厂 0x08E 在 bus2）。返回 b13 或 None。"""
  for m in can_msg:
    if int(g(m, "address", -1)) == A_08E and int(g(m, "src", -1)) == 0:
      dat = bytes(g(m, "dat", b""))
      if len(dat) >= 14:
        return dat[13]
  return None


def precheck(sm):
  sm.update(0)
  cs = sm["carState"]
  gear = str(g(cs, "gearShifter", "?"))
  v = float(g(cs, "vEgo", 0.0))
  brake = bool(g(cs, "brakePressed", False))
  gas = float(g(cs, "gas", 0.0)) > 0.01 or bool(g(cs, "gasPressed", False))
  cr = g(cs, "cruiseState", None)
  epb = bool(g(cr, "idbEPBActive", False)) if cr is not None else True
  en = bool(g(cr, "enabled", False)) if cr is not None else False

  print("=" * 78)
  print("前置检查")
  print("  gear=%s  vEgo=%.2f m/s  EPB=%s  brake=%s  gas=%s  ACC_enabled=%s"
        % (gear, v, epb, brake, gas, en))
  bad = []
  if gear != "drive":
    bad.append("档位 = %s（必须 D 档）" % gear)
  if epb:
    bad.append("电子手刹 EPB 仍拉起（必须松开）")
  if brake:
    bad.append("刹车被踩住（必须松开，否则不会动）")
  if gas:
    bad.append("油门被踩住（会污染差分）")
  if v > 1.0:
    bad.append("vEgo=%.2f m/s > 1.0（已经不在起步区，先停稳）" % v)
  for b in bad:
    print("  !! " + b)
  print("  结论: " + ("前置条件满足" if not bad else "前置条件不满足"))
  print("=" * 78)
  return not bad


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--segs", type=int, default=3, help="A/B 组数")
  ap.add_argument("--dur", type=float, default=1.8, help="每段采样时长（秒）")
  ap.add_argument("--settle", type=float, default=0.45, help="切换后丢弃的稳定时间（秒）")
  ap.add_argument("--accel", type=int, default=60, help="B 段命令，单位 0.01 m/s²（60 = 0.60）")
  ap.add_argument("--vmax", type=float, default=3.0, help="看门狗：vEgo 超过多少 m/s 立刻退出")
  ap.add_argument("--precheck", action="store_true", help="只做前置检查")
  ap.add_argument("--out", default="/tmp/lon_creep_ab.csv")
  args = ap.parse_args()

  p = Params()
  sm = messaging.SubMaster(["carState", "can"])

  # ---- Param 是否可用（FIX47 是否真的生效） ----
  try:
    p.put(OVR_KEY, 0)
    back = p.get(OVR_KEY)
    ovr_ok = (back is not None and int(back) == 0)
  except Exception as e:
    print("!! 写 %s 失败：%s" % (OVR_KEY, e))
    print("   说明 YJ-FIX47 没打、或 params_pyx.so 没重编。先跑：")
    print("   python3 tools/patch_08e_accel_override_fix47.py")
    print("   export PATH=/home/sxq/zuixin/.venv/bin:$PATH && scons -u common/params_pyx.so -j4")
    return 2
  print("%s 可写: %s" % (OVR_KEY, ovr_ok))

  if not precheck(sm):
    return 3
  if args.precheck:
    return 0

  def stop(code, why):
    try:
      p.put(OVR_KEY, 0)
    except Exception:
      pass
    print("\n!! 中止: %s  （%s 已复位为 0）" % (why, OVR_KEY))
    return code

  plan = []
  for i in range(args.segs):
    plan.append(("A%d" % i, 0))
    plan.append(("B%d" % i, args.accel))

  rows = []
  seg_rows = []
  t0 = time.monotonic()
  print("\n开始：%d 段 × (%.2fs 稳定 + %.2fs 采样)，B 段命令 %.2f m/s²"
        % (len(plan), args.settle, args.dur, args.accel / 100.0))
  print("-" * 78)

  for label, ovr in plan:
    p.put(OVR_KEY, int(ovr))
    ts_switch = time.monotonic()
    # ---- 稳定期（丢弃） ----
    while time.monotonic() - ts_switch < args.settle:
      sm.update(10)
      cs = sm["carState"]
      if bool(g(cs, "brakePressed", False)) or bool(g(cs, "gasPressed", False)):
        return stop(4, "踏板被踩 (%s)" % label)
      if float(g(cs, "vEgo", 0.0)) > args.vmax:
        return stop(5, "vEgo 超过 %.1f m/s (%s)" % (args.vmax, label))
      if str(g(cs, "gearShifter", "?")) != "drive":
        return stop(6, "档位离开 D (%s)" % label)

    # ---- 采样期 ----
    ts, vs = [], []
    b13_last = None
    t_start = time.monotonic()
    while time.monotonic() - t_start < args.dur:
      sm.update(10)
      cs = sm["carState"]
      t = time.monotonic() - t_start
      v = float(g(cs, "vEgo", 0.0))
      ts.append(t)
      vs.append(v)
      b = read_08e_b13(sm["can"])
      if b is not None:
        b13_last = b
      if bool(g(cs, "brakePressed", False)) or bool(g(cs, "gasPressed", False)):
        return stop(4, "踏板被踩 (%s)" % label)
      if v > args.vmax:
        return stop(5, "vEgo=%.2f 超过 %.1f m/s (%s)" % (v, args.vmax, label))
      if str(g(cs, "gearShifter", "?")) != "drive":
        return stop(6, "档位离开 D (%s)" % label)
      rows.append([round(time.monotonic() - t0, 4), label, int(ovr),
                   round(v, 4), -1 if b13_last is None else int(b13_last)])

    a = slope(ts, vs)
    dv = (vs[-1] - vs[0]) if vs else 0.0
    seg_rows.append((label, int(ovr), a, dv, b13_last, len(vs)))
    print("  %-4s ovr=%-4d  n=%-4d  a=%s m/s²  Δv=%+.3f  b13=%s"
          % (label, ovr, len(vs),
             "  n/a " if a is None else "%+.3f" % a,
             dv, "-" if b13_last is None else hex(b13_last)))

  p.put(OVR_KEY, 0)

  # ---- 汇总 ----
  def avg_of(tag):
    vals = [r[2] for r in seg_rows if r[0].startswith(tag) and r[2] is not None]
    return sum(vals) / len(vals) if vals else None

  aA, aB = avg_of("A"), avg_of("B")
  print("=" * 78)
  print("汇总（%s 已复位为 0）" % OVR_KEY)
  if aA is None or aB is None:
    print("  样本不足，无法判定")
    return 7
  d = aB - aA
  print("  A 段（纯蠕行）平均加速度 : %+.3f m/s²" % aA)
  print("  B 段（命令 %+.2f）平均加速度: %+.3f m/s²" % (args.accel / 100.0, aB))
  print("  差值 Δa = %+.3f m/s²" % d)

  # B 段 b13 必须离开 idle 0x7F，否则说明 acc_req 根本没强制上
  b13s = [r[4] for r in seg_rows if r[0].startswith("B") and r[4] is not None]
  a13s = [r[4] for r in seg_rows if r[0].startswith("A") and r[4] is not None]
  if a13s and b13s:
    print("  0x08E b13: A 段 %s / B 段 %s"
          % ({hex(x) for x in a13s}, {hex(x) for x in b13s}))
    if all(x == 0x7F for x in b13s):
      print("  !! B 段 b13 仍是 0x7F(idle) —— acc_req 没强制上，先查 FIX47 与 ACC 接合")

  print("-" * 78)
  if d > 0.25:
    print("  结论: 0x08E 纵向命令生效（Δa > 0.25 m/s²）。纵向链打通。")
  elif d > 0.10:
    print("  结论: 弱响应（0.10 < Δa ≤ 0.25）。剂量或使能强度不够，加大 --accel 复测。")
  else:
    print("  结论: 无效（Δa ≤ 0.10）。0x08E 没被采纳，转 0x08F b13 第二条通道。")
  print("=" * 78)

  try:
    with open(args.out, "w", newline="") as f:
      w = csv.writer(f)
      w.writerow(["t_s", "phase", "ovr_raw", "vEgo", "b13_08e"])
      w.writerows(rows)
    print("逐帧数据: %s  (%d 行)" % (args.out, len(rows)))
  except Exception as e:
    print("写 CSV 失败: %s" % e)

  return 0 if d > 0.25 else 1


if __name__ == "__main__":
  sys.exit(main())
