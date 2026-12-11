#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lon_auto.py —— 等安全带系上，自动造上升沿 engage，验证纵向控制环

背景（本轮已定位）
------------------
1. selfdrived 只在 cruiseState.enabled 的**上升沿**发 pcmEnable。
   哪吒没有原厂 ACC，0x15B（SET/RES 键）整帧不在总线，按键路径是死的。
2. carstate 在 D 档 + gear_pos==5 + 未踩刹车时把 acc_enabled 恒置 True，
   上电时车已在 D ⇒ 第一帧就是 True ⇒ 没有 0→1 边沿。
   ⇒ 用 YJForceAccEnabled=3（压低）再 =1（抬起）自己造边沿。
3. 边沿造出来了（cs_en 1→0→1），但 selfdriveState.enabled 仍 0，
   onroadEvents 里有 seatbeltNotLatched —— 它是 ET.NO_ENTRY，
   安全带没系状态机一步都不让进。

所以本工具干三件事：
  阶段 0  等安全带系上（最多 --wait s）
  阶段 1  force=3 压低 → 等 cs_en 掉 0
  阶段 2  force=1 + SetSpeed 抬升 → 等 la=1
  阶段 3  la=1 期间抓 accel / csp / vego，看纵向环有没有真的输出

用法
----
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_auto.py --wait 120 --speed 30
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging
from openpilot.common.params import Params

COLS = [("t", 6), ("vego", 7), ("gear", 5), ("belt", 5), ("brk", 4),
        ("cs_en", 6), ("cs_av", 6), ("cs_sp", 7), ("ss_en", 6), ("la", 4),
        ("aa", 4), ("acc", 7), ("gas", 7), ("brake", 7)]


def gv(obj, name, default=0):
  try:
    v = getattr(obj, name)
    return default if v is None else v
  except Exception:
    return default


def enum_int(v):
  try:
    return int(v)
  except Exception:
    return -1


class Monitor:
  def __init__(self):
    self.sm = messaging.SubMaster(["carState", "carControl", "selfdriveState", "pandaStates"])

  def snap(self):
    self.sm.update(0)
    cs = self.sm["carState"]
    cc = self.sm["carControl"]
    try:
      ss = self.sm["selfdriveState"]
    except Exception:
      ss = None
    cr = gv(cs, "cruiseState", None)
    act = gv(cc, "actuators", None)
    return {
      "vego": round(float(gv(cs, "vEgo", 0.0)), 3),
      "gear": enum_int(gv(cs, "gearShifter", -1)),
      "belt": int(not bool(gv(cs, "seatbeltUnlatched", True))),  # 1=已系 0=未系
      "brk": int(bool(gv(cs, "brakePressed", False))),
      "cs_en": int(bool(gv(cr, "enabled", False))) if cr is not None else -1,
      "cs_av": int(bool(gv(cr, "available", False))) if cr is not None else -1,
      "cs_sp": round(float(gv(cr, "speed", 0.0)), 3) if cr is not None else -1,
      "ss_en": int(bool(gv(ss, "enabled", False))) if ss is not None else -1,
      "la": int(bool(gv(cc, "longActive", False))),
      "aa": int(bool(gv(cc, "latActive", False))),
      "acc": round(float(gv(act, "accel", 0.0)), 3),
      "gas": round(float(gv(act, "gas", 0.0)), 3),
      "brake": round(float(gv(act, "brake", 0.0)), 3),
    }


def header():
  return " ".join("%*s" % (w, n) for n, w in COLS)


def row(t, s):
  return " ".join("%*s" % (w, ("%.1f" % t) if n == "t" else s[n]) for n, w in COLS)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--wait", type=float, default=120.0, help="等安全带系上的秒数")
  ap.add_argument("--speed", type=int, default=30, help="目标设定速度 km/h")
  ap.add_argument("--hold", type=float, default=12.0, help="la=1 后观察秒数")
  args = ap.parse_args()

  p = Params()
  m = Monitor()

  print("=" * 104)
  print("[0] 等安全带系上（seatbeltUnlatched=0，连续 20 帧稳定），最多 %.0fs" % args.wait)
  print(header())
  # 预热：carState 首帧可能是默认值（seatbelt_unlatched 初值 False），
  # 必须先丢掉这几帧，否则会误判"已系上"。
  warm_t = time.monotonic()
  while time.monotonic() - warm_t < 1.5:
    m.snap()
    time.sleep(0.02)

  t0 = time.monotonic()
  belted = False
  last_print = 0.0
  streak = 0
  STREAK_NEED = 20
  while time.monotonic() - t0 < args.wait:
    s = m.snap()
    now = time.monotonic() - t0
    if now - last_print >= 2.0:
      print(row(now, s))
      last_print = now
    streak = streak + 1 if s["belt"] == 1 else 0
    if streak >= STREAK_NEED:
      belted = True
      print("    >>> 安全带已系上（连续 %d 帧），t=%.1fs" % (streak, now))
      break
    time.sleep(0.02)

  if not belted:
    print("! %.0fs 内安全带仍显示未系（seatbeltUnlatched=1），无法 engage。" % args.wait)
    print("  先系好安全带再重跑：.venv/bin/python tools/probe_lon_auto.py --wait 60")
    return 2

  print("-" * 104)
  print("[1] 压低 —— YJForceAccEnabled=3")
  p.put_int("YJForceAccEnabled", 3)
  t1 = time.monotonic()
  low_ok = False
  while time.monotonic() - t1 < 6.0:
    s = m.snap()
    if s["cs_en"] == 0:
      low_ok = True
      break
    time.sleep(0.02)
  print("    cs_en 掉 0 = %s" % low_ok)
  if not low_ok:
    print("! 压低失败，force==3 分支没生效（acc_available=False？）")
    p.put_int("YJForceAccEnabled", 0)
    return 2

  print("-" * 104)
  print("[2] 抬升 —— YJForceAccEnabled=1, YJForceAccSetSpeed=%d km/h" % args.speed)
  p.put_int("YJForceAccSetSpeed", args.speed)
  p.put_int("YJForceAccEnabled", 1)
  t2 = time.monotonic()
  engaged = False
  la_on = False
  last_print = 0.0
  while time.monotonic() - t2 < 12.0:
    s = m.snap()
    now = time.monotonic() - t2
    if now - last_print >= 0.5:
      print(row(now, s))
      last_print = now
    if s["la"] == 1:
      la_on = True
      engaged = True
      break
    if s["ss_en"] == 1:
      engaged = True
    time.sleep(0.02)

  print("-" * 104)
  print("[3] 观察 %.0fs（la=%s）" % (args.hold, la_on))
  print(header())
  t3 = time.monotonic()
  last_print = 0.0
  accs = []
  while time.monotonic() - t3 < args.hold:
    s = m.snap()
    now = time.monotonic() - t3
    accs.append(s["acc"])
    if now - last_print >= 0.5:
      print(row(now, s))
      last_print = now
    time.sleep(0.02)

  print("=" * 104)
  print("[4] 判决")
  if la_on:
    nz = [a for a in accs if abs(a) > 1e-6]
    print("    longActive = 1  ⇒ 纵向控制环已激活")
    print("    accel 范围 [%+.3f, %+.3f]  非零样本 %d/%d" % (min(accs), max(accs), len(nz), len(accs)))
    print("      - 非零 ⇒ LongControl 正常输出，接着跑 probe_lon_downstream.py --no-auto 看下游消费")
    print("      - 恒 0 ⇒ 设定值仍等于车速，回查 carstate FIX36")
  elif engaged:
    print("    OP 已 engage（ss_en=1）但 longActive=0 ⇒ 卡在 controlsd:")
    print("      CC.longActive = CC.enabled and not overrideLongitudinal and CP.openpilotLongitudinalControl")
  else:
    print("    仍未 engage ⇒ 还有别的 NO_ENTRY/NO_ENTRY 事件，跑 probe_entry_gate.py --secs 8 看全量")

  p.put_int("YJForceAccEnabled", 0)
  return 0


if __name__ == "__main__":
  sys.exit(main())
