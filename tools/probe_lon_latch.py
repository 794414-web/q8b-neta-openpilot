#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lon_latch.py —— 验证 YJ-FIX38 锁存后能否真正 engage

不写任何 Param、不造边沿，纯观察：
  等实档 D → acc_enabled 应由 carstate 自己锁存为 1 → selfdrived 捕到上升沿
  → pcmEnable → selfdriveState.enabled=1 → longActive=1
若 MuteSeatbelt / 安全带仍阻断，会打印 onroadEvents 名字。

用法
----
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_latch.py --wait 90 --secs 20
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging


def gv(obj, name, default=0):
  try:
    v = getattr(obj, name)
    return default if v is None else v
  except Exception:
    return default


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--wait", type=float, default=90.0)
  ap.add_argument("--secs", type=float, default=20.0)
  args = ap.parse_args()

  sm = messaging.SubMaster(["carState", "carControl", "selfdriveState",
                            "longitudinalPlan", "radarState"])

  print("等实档 D（最多 %.0fs），期间不写任何 Param" % args.wait)
  t0 = time.monotonic()
  got_d = False
  while time.monotonic() - t0 < args.wait:
    sm.update(100)
    if str(sm["carState"].gearShifter).lower() == "drive":
      got_d = True
      break
    time.sleep(0.05)
  print("gear=%s  %s" % (str(sm["carState"].gearShifter), "D 已挂" if got_d else "TIMEOUT"))
  print("-" * 108)
  print("   t   gear      v    cs_en cs_av  cs_sp  ss_en  la   acc   ev")
  print("-" * 108)

  t0 = time.monotonic()
  last = -1.0
  engaged_at = None
  la_frames = 0
  rows = 0
  while time.monotonic() - t0 < args.secs:
    sm.update(100)
    now = time.monotonic() - t0
    if now - last < 0.5:
      time.sleep(0.01)
      continue
    last = now
    rows += 1

    cs = sm["carState"]
    cc = sm["carControl"]
    ss = sm["selfdriveState"]
    cr = cs.cruiseState
    la = int(bool(gv(cc, "longActive", False)))
    la_frames += la
    if la and engaged_at is None:
      engaged_at = now

    evs = ",".join(e.name for e in gv(ss, "alertList", []) if True) if False else ""
    try:
      evs = ",".join(str(e) for e in ss.onroadEvents) if hasattr(ss, "onroadEvents") else ""
    except Exception:
      evs = ""
    if evs:
      evs = evs.replace(" ", "")[:34]

    print("%5.1f  %-7s %5.2f  %5d %5d %6.2f  %5d %3d %6.3f  %s" % (
      now, str(cs.gearShifter), cs.vEgo, int(bool(cr.enabled)), int(bool(cr.available)),
      float(cr.speed), int(bool(ss.enabled)), la,
      float(gv(gv(cc, "actuators", None), "accel", 0.0)), evs))
    time.sleep(0.02)

  print("-" * 108)
  if la_frames:
    print("结果：longActive=1 占 %d/%d 帧，首次 @%.1fs" % (la_frames, rows, engaged_at or -1))
  else:
    print("结果：全程 longActive=0 —— 看上面 ev 列哪个 NO_ENTRY 事件挡着")


if __name__ == "__main__":
  main()
