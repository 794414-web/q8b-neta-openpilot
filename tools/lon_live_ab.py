#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lon_live_ab.py -- 滑行中的纵向 A/B 自动实验（FIX53/FIX54 实车验收）。

做了什么：
  1. 等条件：gear=drive、vEgo>=V_MIN、EPB 松开、无刹车无油门，持续 DWELL 秒
  2. 基线段 BASE 秒：YJ08EAccelOvr=0（纯滑行，记自然减速度）
  3. 施加段 TEST 秒：YJ08EAccelOvr=ACCEL（1/100 m/s^2），openpilot 自行把
     0x08E accel 与 0x193 b3=0x02 一起发到 bus0
  4. 立刻复位 YJ08EAccelOvr=0

判据：
  dA = a(test) - a(base) > 0.20 m/s^2  -> 纵向打通

安全：进入 base/test 后，任一条件破坏（档位非 D、踩刹车/油门、EPB 拉起、
车速 < 0.3 m/s）立即复位 override、记录原因、退出。

用法：
  .venv/bin/python tools/lon_live_ab.py                      # 默认 1.5 m/s^2
  .venv/bin/python tools/lon_live_ab.py --accel 80           # 温和 0.8 m/s^2
  .venv/bin/python tools/lon_live_ab.py --dry                # 只等条件，不施加
  .venv/bin/python tools/lon_live_ab.py --accel 150 --base 2 --test 3 --out /tmp/ab.csv
"""
import argparse
import csv
import sys
import time

sys.path.insert(0, "opendbc_repo")

from common.params import Params  # noqa: E402
from cereal import messaging  # noqa: E402

OVR_KEY = "YJ08EAccelOvr"


def slope(samples):
  """最小二乘斜率 dv/dt。"""
  n = len(samples)
  if n < 3:
    return 0.0
  st = sum(s[0] for s in samples)
  sv = sum(s[1] for s in samples)
  stt = sum(s[0] * s[0] for s in samples)
  stv = sum(s[0] * s[1] for s in samples)
  den = n * stt - st * st
  if abs(den) < 1e-9:
    return 0.0
  return (n * stv - st * sv) / den


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--accel", type=int, default=150, help="override 值，1/100 m/s^2")
  ap.add_argument("--base", type=float, default=2.0, help="基线时长 s")
  ap.add_argument("--test", type=float, default=3.0, help="施加时长 s")
  ap.add_argument("--vmin", type=float, default=1.2, help="最低车速 m/s")
  ap.add_argument("--dwell", type=float, default=1.0, help="条件持续时间 s")
  ap.add_argument("--timeout", type=float, default=300.0, help="总等待上限 s")
  ap.add_argument("--dry", action="store_true", help="只等条件，不施加")
  ap.add_argument("--out", default="/tmp/lon_live_ab.csv")
  a = ap.parse_args()

  P = Params()
  put_err = [False]

  def set_ovr(v):
    try:
      P.put(OVR_KEY, int(v))
      return True
    except Exception as e:
      print("!! put %s=%d 失败: %s" % (OVR_KEY, v, e))
      put_err[0] = True
      return False

  set_ovr(0)
  sm = messaging.SubMaster(["carState", "can"], poll="carState")

  tx193 = {}
  tx08e = {}
  base_pts = []
  test_pts = []
  rows = []
  t0 = time.monotonic()
  last = t0
  phase = "wait"
  dwell = 0.0
  pt = t0
  reason = None
  ovr_now = 0

  print("== lon_live_ab ==")
  print("施加: %.2f m/s^2 (override=%d)  base=%.1fs test=%.1fs vmin=%.1f m/s"
        % (a.accel / 100.0, a.accel, a.base, a.test, a.vmin))
  print("等条件: gear=drive  vEgo>=%.1f  EPB 松  无踏板  持续 %.1fs" % (a.vmin, a.dwell))
  print("安全: 进入 base/test 后任一条件破坏 -> 立即复位 override 并退出")
  print("")

  while True:
    sm.update(50)
    now = time.monotonic()
    dt = now - last
    last = now
    cs = sm["carState"]
    gear = str(cs.gearShifter)
    v = float(cs.vEgo)
    brake = bool(cs.brakePressed)
    gas = bool(cs.gasPressed)
    epb = bool(cs.cruiseState.idbEPBActive)

    if sm.updated.get("can"):
      for m in sm["can"]:
        s = int(m.src)
        if not (s & 0x80):
          continue
        bus = s & 0x7F
        addr = int(m.address)
        d = bytes(m.dat)
        if addr == 0x193 and len(d) > 6:
          k = (bus, d[3])
          tx193[k] = tx193.get(k, 0) + 1
        elif addr == 0x08E and len(d) > 14:
          k = (bus, d[13])
          tx08e[k] = tx08e.get(k, 0) + 1

    if now - t0 > a.timeout:
      reason = "超时 %.0fs" % a.timeout
      break

    if phase in ("base", "test"):
      if gear != "drive":
        reason = "档位变 %s" % gear
        break
      if brake or gas:
        reason = "踏板 brake=%s gas=%s" % (brake, gas)
        break
      if epb:
        reason = "EPB 拉起"
        break
      if v < 0.3:
        reason = "车速过低 v=%.2f" % v
        break

    ok = (gear == "drive") and (v >= a.vmin) and (not epb) and (not brake) and (not gas)

    if phase == "wait":
      if ok:
        dwell += dt
        if dwell >= a.dwell:
          if a.dry:
            print("[%6.2fs] 条件满足 v=%.2f  (--dry 不施加)" % (now - t0, v))
            phase = "done"
            break
          phase = "base"
          pt = now
          print("[%6.2fs] 条件满足 v=%.2f -> 基线 %.1fs" % (now - t0, v, a.base))
      else:
        if dwell > 0:
          print("[%6.2fs] 条件断开 v=%.2f gear=%s epb=%s brake=%s gas=%s"
                % (now - t0, v, gear, epb, brake, gas))
        dwell = 0.0
      continue

    if phase == "base":
      base_pts.append((now - pt, v))
      rows.append((round(now - t0, 3), "base", round(v, 4), 0, 0))
      if now - pt >= a.base:
        if not set_ovr(a.accel):
          reason = "写 override 失败"
          break
        ovr_now = a.accel
        phase = "test"
        pt = now
        print("[%6.2fs] 施加 override=%d (%.2f m/s^2) -> %.1fs"
              % (now - t0, a.accel, a.accel / 100.0, a.test))
      continue

    if phase == "test":
      test_pts.append((now - pt, v))
      rows.append((round(now - t0, 3), "test", round(v, 4), a.accel, 0))
      if now - pt >= a.test:
        phase = "done"
        break
      continue

  set_ovr(0)

  if not put_err[0]:
    print("[%6.2fs] override 已复位 0" % (time.monotonic() - t0))

  ab = slope(base_pts)
  at = slope(test_pts)
  da = at - ab

  print("")
  print("== 结果 ==")
  print("base  样本 %3d  v %.2f -> %.2f  a = %+.3f m/s^2"
        % (len(base_pts),
           base_pts[0][1] if base_pts else 0.0,
           base_pts[-1][1] if base_pts else 0.0, ab))
  print("test  样本 %3d  v %.2f -> %.2f  a = %+.3f m/s^2"
        % (len(test_pts),
           test_pts[0][1] if test_pts else 0.0,
           test_pts[-1][1] if test_pts else 0.0, at))
  print("dA = %+.3f m/s^2" % da)
  if reason:
    print("中止原因: %s" % reason)
  if len(base_pts) >= 3 and len(test_pts) >= 3:
    print("判定: %s (阈值 +0.20)" % ("PASS 纵向打通" if da > 0.20 else "FAIL"))
  else:
    print("判定: 数据不足，未跑完 base/test")

  print("")
  print("== 我方 bus0 TX ==")
  if tx193:
    for k in sorted(tx193):
      print("  0x193 bus%d b3=0x%02x : %d 帧" % (k[0], k[1], tx193[k]))
  else:
    print("  0x193 无 TX")
  if tx08e:
    for k in sorted(tx08e):
      print("  0x08E bus%d b13=0x%02x : %d 帧" % (k[0], k[1], tx08e[k]))
  else:
    print("  0x08E 无 TX")

  try:
    with open(a.out, "w", newline="") as f:
      w = csv.writer(f)
      w.writerow(["t", "phase", "vEgo", "ovr", "x"])
      w.writerows(rows)
    print("")
    print("CSV:", a.out, "(%d 行)" % len(rows))
  except Exception as e:
    print("!! CSV 写失败:", e)

  return 0


if __name__ == "__main__":
  sys.exit(main())
