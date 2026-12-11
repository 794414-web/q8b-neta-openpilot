#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lon_plan.py —— 自己造上升沿 engage，然后实时打印纵向 plan 全链

链条：MuteSeatbelt=1 → 等 D → force=3(压低) → force=1+SetSpeed(抬升)
      → 采样 longitudinalPlan / radarState / carControl.actuators
收尾：恢复 MuteSeatbelt 原值、YJForceAccEnabled=0、YJForceAccSetSpeed=0

用法
----
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_plan.py --secs 14 --speed 30
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging
from openpilot.common.params import Params


def gv(obj, name, default=0):
  try:
    v = getattr(obj, name)
    return default if v is None else v
  except Exception:
    return default


def gear_name(cs):
  try:
    return str(cs.gearShifter)
  except Exception:
    return "?"


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=14.0)
  ap.add_argument("--speed", type=float, default=30.0, help="km/h")
  ap.add_argument("--wait", type=float, default=30.0)
  args = ap.parse_args()

  p = Params()
  mute_old = p.get_bool("MuteSeatbelt")

  sm = messaging.SubMaster(["carState", "carControl", "selfdriveState",
                            "longitudinalPlan", "radarState", "modelV2",
                            "controlsState", "carParams"])
  sm.update(1000)
  cp = sm["carParams"]

  print("=" * 122)
  print("openpilotLongitudinal=%s  experimentalLongitudinalAvailable=%s  minEnableSpeed=%.2f"
        % (gv(cp, "openpilotLongitudinalControl", False),
           gv(cp, "experimentalLongitudinalAvailable", False),
           gv(cp, "minEnableSpeed", -1.0)))
  print("MuteSeatbelt 原值=%s -> 写 1" % mute_old)
  p.put_bool("MuteSeatbelt", True)

  print("[0] 等 gearShifter==drive，最多 %.0fs" % args.wait)
  t0 = time.monotonic()
  ok = False
  while time.monotonic() - t0 < args.wait:
    sm.update(100)
    if gear_name(sm["carState"]).lower() == "drive":
      ok = True
      break
    time.sleep(0.03)
  print("    gear=%s  %s" % (gear_name(sm["carState"]), "OK" if ok else "TIMEOUT（继续照跑）"))

  print("[1] 压低 YJForceAccEnabled=3")
  p.put_int("YJForceAccEnabled", 3)
  t0 = time.monotonic()
  while time.monotonic() - t0 < 3.0:
    sm.update(100)
    if not bool(gv(gv(sm["carState"], "cruiseState", None), "enabled", False)):
      break
    time.sleep(0.02)
  cs_en_low = bool(gv(gv(sm["carState"], "cruiseState", None), "enabled", False))
  print("    cs_en=%d" % cs_en_low)

  print("[2] 抬升 YJForceAccEnabled=1, SetSpeed=%.0f km/h" % args.speed)
  p.put_int("YJForceAccSetSpeed", int(args.speed))
  p.put_int("YJForceAccEnabled", 1)

  t0 = time.monotonic()
  la_ok = False
  while time.monotonic() - t0 < 6.0:
    sm.update(100)
    if bool(gv(sm["carControl"], "longActive", False)):
      la_ok = True
      break
    time.sleep(0.02)
  print("    longActive=%d  %s" % (int(la_ok), "OK" if la_ok else "未激活"))
  print("-" * 122)
  print("    t    vego  gear     la    acc  aTgt  vTgt0  vTgtN stop  lSt   dRel    vLead  lProb  gas  brake")
  print("-" * 122)

  t0 = time.monotonic()
  last = -1.0
  rows = []
  while time.monotonic() - t0 < args.secs:
    sm.update(100)
    now = time.monotonic() - t0
    if now - last < 0.5:
      time.sleep(0.01)
      continue
    last = now

    cs = sm["carState"]
    cc = sm["carControl"]
    lp = sm["longitudinalPlan"]
    rs = sm["radarState"]
    act = gv(cc, "actuators", None)

    speeds = list(gv(lp, "speeds", []))
    v0 = speeds[0] if speeds else -1.0
    vn = speeds[-1] if speeds else -1.0
    a_target = float(gv(lp, "aTarget", -99.0))
    should_stop = int(bool(gv(lp, "shouldStop", False)))

    lo = gv(rs, "leadOne", None)
    lstat = int(bool(gv(lo, "status", False)))
    drel = float(gv(lo, "dRel", -1.0))
    vlead = float(gv(lo, "vLead", -1.0))
    lprob = float(gv(lo, "modelProb", -1.0))

    acc = float(gv(act, "accel", 0.0))
    gas = float(gv(act, "gas", 0.0))
    brake = float(gv(act, "brake", 0.0))
    rows.append((acc, a_target, v0, vn, should_stop, lstat, drel))

    print("%5.1f  %5.2f  %-6s  %2d  %6.3f %5.2f  %5.2f  %5.2f  %3d  %3d  %6.2f  %6.2f  %6.3f  %4.2f  %5.3f" % (
      now, float(gv(cs, "vEgo", 0.0)), gear_name(cs),
      int(bool(gv(cc, "longActive", False))),
      acc, a_target, v0, vn, should_stop,
      lstat, drel, vlead, lprob, gas, brake))
    time.sleep(0.02)

  print("=" * 122)
  if rows:
    accs = [r[0] for r in rows]
    stops = sum(r[4] for r in rows)
    leads = sum(r[5] for r in rows)
    print("汇总  accel[%.3f, %.3f]  shouldStop=%d/%d  leadStatus=%d/%d  dRel末=%.2f  vTgt末=%.2f" % (
      min(accs), max(accs), stops, len(rows), leads, len(rows), rows[-1][6], rows[-1][3]))
    print("判读：")
    print("  leadStatus=1 且 dRel<15    ⇒ 前车/障碍刹停，属正常跟车，换空旷路段")
    print("  leadStatus=0 且 vTgt末=0   ⇒ plan 自己压 0，查 standstill 锁存")
    print("  leadStatus=0 且 vTgt末>0   ⇒ 目标有速度但 accel<0，查 carState.accel 反馈符号")

  p.put_int("YJForceAccEnabled", 0)
  p.put_int("YJForceAccSetSpeed", 0)
  p.put_bool("MuteSeatbelt", mute_old)
  print("已恢复 MuteSeatbelt=%s, YJForceAccEnabled=0, YJForceAccSetSpeed=0" % mute_old)


if __name__ == "__main__":
  main()
