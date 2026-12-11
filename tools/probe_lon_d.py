#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lon_d.py —— 等挂 D，自动造上升沿 engage，验证纵向控制环输出

本轮已定位的完整链条
--------------------
1. 0x15B（SET/RES 键）整帧不在总线 ⇒ 方向盘按键路径是死的。
2. selfdrived 只在 cruiseState.enabled 的**上升沿**发 pcmEnable。
   carstate 在 D 档 + gear_pos==5 + 未踩刹车时把 acc_enabled 恒置 True，
   上电时车已在 D ⇒ 第一帧就是 True ⇒ 没有 0→1 边沿。
   ⇒ 用 YJForceAccEnabled=3（压低）再 =1（抬起）自己造边沿。
3. 边沿造出来后仍不 engage，onroadEvents 里只剩 seatbeltNotLatched。
   它是 ET.NO_ENTRY，状态机一步不让进。
   carrot 已有现成开关 MuteSeatbelt —— 打开它就不再产生该事件，
   停车台架调试不需要真系安全带。

本工具：
  阶段 0  写 MuteSeatbelt=1，等 gearShifter==drive（最多 --wait 秒）
  阶段 1  force=3 压低 → cs_en 掉 0
  阶段 2  force=1 + SetSpeed 抬升 → 等 la=1
  阶段 3  la=1 期间抓 acc / csp / vego
  收尾    恢复 MuteSeatbelt 原值、清 YJForceAccEnabled

用法
----
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_d.py --wait 170 --speed 30
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging
from openpilot.common.params import Params

COLS = [("t", 6), ("vego", 7), ("gear", 8), ("belt", 5), ("brk", 4),
        ("cs_en", 6), ("cs_av", 6), ("cs_sp", 7), ("ss_en", 6), ("la", 4),
        ("aa", 4), ("acc", 7), ("gas", 7), ("brake", 7)]


def gv(obj, name, default=0):
  try:
    v = getattr(obj, name)
    return default if v is None else v
  except Exception:
    return default


class Monitor:
  def __init__(self):
    self.sm = messaging.SubMaster(["carState", "carControl", "selfdriveState"])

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
    try:
      gear = str(cs.gearShifter)
    except Exception:
      gear = "?"
    return {
      "vego": round(float(gv(cs, "vEgo", 0.0)), 3),
      "gear": gear,
      "belt": int(not bool(gv(cs, "seatbeltUnlatched", True))),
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
  ap.add_argument("--wait", type=float, default=170.0, help="等挂 D 的秒数")
  ap.add_argument("--speed", type=int, default=30, help="目标设定速度 km/h")
  ap.add_argument("--hold", type=float, default=10.0, help="la=1 后观察秒数")
  ap.add_argument("--keep-mute", action="store_true", help="结束时不恢复 MuteSeatbelt")
  args = ap.parse_args()

  p = Params()
  m = Monitor()

  old_mute = p.get_bool("MuteSeatbelt")
  print("=" * 104)
  print("MuteSeatbelt 原值=%s" % old_mute)
  p.put_bool("MuteSeatbelt", True)
  print("已写 MuteSeatbelt=1（安全带不再阻断 engage，仅本次台架调试）")
  print("-" * 104)
  print("[0] 等 gearShifter==drive，最多 %.0fs" % args.wait)
  print(header())

  warm_t = time.monotonic()
  while time.monotonic() - warm_t < 1.0:
    m.snap()
    time.sleep(0.02)

  t0 = time.monotonic()
  in_d = False
  last_print = 0.0
  streak = 0
  while time.monotonic() - t0 < args.wait:
    s = m.snap()
    now = time.monotonic() - t0
    if now - last_print >= 2.0:
      print(row(now, s))
      last_print = now
    streak = streak + 1 if s["gear"] == "drive" else 0
    if streak >= 20:
      in_d = True
      print("    >>> 已挂 D（连续 %d 帧），t=%.1fs" % (streak, now))
      break
    time.sleep(0.02)

  if not in_d:
    print("! %.0fs 内档位不是 drive（最后=%s）。挂 D 后重跑。" % (args.wait, row(0, s).split()[2]))
    if not args.keep_mute:
      p.put_bool("MuteSeatbelt", old_mute)
      print("已恢复 MuteSeatbelt=%s" % old_mute)
    return 2

  print("-" * 104)
  print("[1] 压低 —— YJForceAccEnabled=3")
  p.put_int("YJForceAccEnabled", 3)
  t1 = time.monotonic()
  low_ok = False
  while time.monotonic() - t1 < 6.0:
    if m.snap()["cs_en"] == 0:
      low_ok = True
      break
    time.sleep(0.02)
  print("    cs_en 掉 0 = %s" % low_ok)

  print("-" * 104)
  print("[2] 抬升 —— YJForceAccEnabled=1, SetSpeed=%d km/h" % args.speed)
  p.put_int("YJForceAccSetSpeed", args.speed)
  p.put_int("YJForceAccEnabled", 1)
  t2 = time.monotonic()
  la_on = False
  ss_on = False
  last_print = 0.0
  while time.monotonic() - t2 < 12.0:
    s = m.snap()
    now = time.monotonic() - t2
    if now - last_print >= 0.5:
      print(row(now, s))
      last_print = now
    ss_on = ss_on or s["ss_en"] == 1
    if s["la"] == 1:
      la_on = True
      break
    time.sleep(0.02)

  print("-" * 104)
  print("[3] 观察 %.0fs（la=%s）" % (args.hold, la_on))
  print(header())
  t3 = time.monotonic()
  last_print = 0.0
  accs = []
  sps = []
  while time.monotonic() - t3 < args.hold:
    s = m.snap()
    now = time.monotonic() - t3
    accs.append(s["acc"])
    sps.append(s["cs_sp"])
    if now - last_print >= 0.5:
      print(row(now, s))
      last_print = now
    time.sleep(0.02)

  print("=" * 104)
  print("[4] 判决")
  if la_on:
    nz = [a for a in accs if abs(a) > 1e-6]
    print("    longActive=1 ⇒ 纵向控制环已激活")
    print("    accel [%+.3f, %+.3f]  非零 %d/%d   csp 末值=%.3f" % (
        min(accs), max(accs), len(nz), len(accs), sps[-1] if sps else -1))
    if nz:
      print("    ⇒ LongControl 正常输出。接着跑 probe_lon_downstream.py --no-auto 找 0x08E 的下游消费者。")
    else:
      print("    ⇒ accel 恒 0：设定值仍等于车速，回查 carstate FIX36。")
  elif ss_on:
    print("    OP 已 engage（ss_en=1）但 longActive=0 ⇒ 卡在 controlsd 的 longActive 条件。")
  else:
    print("    仍未 engage。再跑 probe_entry_gate.py --secs 8 看剩余 NO_ENTRY 事件。")

  p.put_int("YJForceAccEnabled", 0)
  p.put_int("YJForceAccSetSpeed", 0)
  if not args.keep_mute:
    p.put_bool("MuteSeatbelt", old_mute)
    print("已恢复 MuteSeatbelt=%s" % old_mute)
  return 0


if __name__ == "__main__":
  sys.exit(main())
