#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lon_engage.py —— 用 Param 制造 cruiseState.enabled 上升沿，逼 OP engage

为什么需要它
------------
selfdrived 只在 `CS.cruiseState.enabled` 的**上升沿**发 pcmEnable 事件：

    if CS.cruiseState.enabled and not CS_prev.cruiseState.enabled and allow_enable:
      events.add(EventName.pcmEnable)

哪吒没有原厂 ACC（CP.pcmCruise 走的是 carstate 自造的 acc_enabled），
而 carstate 在 D 档 + gear_pos==5 + 未踩刹车时把 acc_enabled 直接置 True。
如果上电时车已经在 D，enabled 从第一帧就是 True ⇒ 永远没有 0→1 边沿
⇒ pcmEnable 永不产生 ⇒ selfdriveState.enabled 永远 False
⇒ CC.longActive 永远 False ⇒ 0x08E 纵向恒 idle。

而方向盘 SET 键所在的 0x15B 根本不在这台车的 CAN 流里（51580 帧无该 ID），
按键路径也是死的。所以唯一能自己造边沿的入口就是 YJForceAccEnabled：

    force==3 -> acc_enabled = False   （压低）
    force==1 -> acc_enabled = True    （抬起，本帧就产生上升沿）

carstate 每 100 帧（100Hz ⇒ 1s）读一次，所以两段之间要等 2s。

用法
----
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_engage.py
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_engage.py --set-speed 12 --secs 12

参数
----
  --secs        抬升后观察秒数（默认 10）
  --set-speed   抬升后写 YJForceAccSetSpeed（km/h，int），默认不写
  --skip-low    跳过压低段（只抬，不造边沿，用于复测）

输出
----
  [1] 压低段：确认 cs_en 掉到 0
  [2] 抬升段：确认 cs_en 回到 1，且 selfdriveState.enabled 是否跟着起来
  [3] 判决：la / acc 是否出现非零
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging
from openpilot.common.params import Params

COLS = [
  ("t", 6), ("vego", 7), ("gear", 5), ("brk", 4), ("cs_en", 6), ("cs_av", 6),
  ("cs_sp", 7), ("ss_en", 6), ("ss_act", 6), ("la", 4), ("aa", 4), ("acc", 7),
]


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


def snap(sm, p):
  cs = sm["carState"]
  cc = sm["carControl"]
  try:
    ss = sm["selfdriveState"]
  except Exception:
    ss = None
  cr = gv(cs, "cruiseState", None)
  act = gv(cc, "actuators", None)
  return {
    "vego": round(float(gv(cs, "vEgo", 0.0)), 3),
    "gear": enum_int(gv(cs, "gearShifter", -1)),
    "brk": int(bool(gv(cs, "brakePressed", False))),
    "cs_en": int(bool(gv(cr, "enabled", False))) if cr is not None else -1,
    "cs_av": int(bool(gv(cr, "available", False))) if cr is not None else -1,
    "cs_sp": round(float(gv(cr, "speed", 0.0)), 3) if cr is not None else -1,
    "ss_en": int(bool(gv(ss, "enabled", False))) if ss is not None else -1,
    "ss_act": int(bool(gv(ss, "active", False))) if ss is not None else -1,
    "la": int(bool(gv(cc, "longActive", False))),
    "aa": int(bool(gv(cc, "latActive", False))),
    "acc": round(float(gv(act, "accel", 0.0)), 3),
    "force": p.get_int("YJForceAccEnabled"),
  }


def header():
  return " ".join("%*s" % (w, n) for n, w in COLS)


def row(t, s):
  return " ".join("%*s" % (w, s[n]) for n, w in COLS if n in s) if False else \
         " ".join("%*s" % (w, (("%.1f" % t) if n == "t" else s[n])) for n, w in COLS)


def wait_until(sm, secs, hz, label):
  t0 = time.monotonic()
  period = 1.0 / max(hz, 0.5)
  nxt = t0
  samples = []
  while time.monotonic() - t0 < secs:
    sm.update(0)
    now = time.monotonic()
    if now >= nxt:
      samples.append(snap(sm, PARAMS))
      nxt += period
    time.sleep(0.01)
  return samples


PARAMS = Params()


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=10.0)
  ap.add_argument("--hz", type=float, default=4.0)
  ap.add_argument("--set-speed", type=int, default=-1)
  ap.add_argument("--skip-low", action="store_true")
  args = ap.parse_args()

  sm = messaging.SubMaster(["carState", "carControl", "selfdriveState", "pandaStates"])

  print("=" * 100)
  print("初始 Param: YJForceAccEnabled=%d  YJForceAccSetSpeed=%d" % (
      PARAMS.get_int("YJForceAccEnabled"), PARAMS.get_int("YJForceAccSetSpeed")))
  print(header())

  if not args.skip_low:
    print("-" * 100)
    print("[1] 压低段 —— 写 YJForceAccEnabled=3，等 cs_en 掉到 0")
    PARAMS.put_int("YJForceAccEnabled", 3)
    low = wait_until(sm, 3.0, args.hz, "low")
    for i, s in enumerate(low):
      print(row(i * (1.0 / args.hz), s))
    ok_low = any(s["cs_en"] == 0 for s in low)
    print("    压低结果: cs_en 出现 0 = %s" % ok_low)
    if not ok_low:
      print("    ! 压低失败：carstate 没把 acc_enabled 置 False")
      print("      —— 检查 carstate.py 的 force==3 分支是否还在，或 acc_available 是否 False")
      PARAMS.put_int("YJForceAccEnabled", 0)
      return 2

  print("-" * 100)
  print("[2] 抬升段 —— 写 YJForceAccEnabled=1，制造上升沿")
  PARAMS.put_int("YJForceAccEnabled", 1)
  if args.set_speed > 0:
    PARAMS.put_int("YJForceAccSetSpeed", args.set_speed)
    print("    同时写 YJForceAccSetSpeed=%d km/h" % args.set_speed)
  high = wait_until(sm, args.secs, args.hz, "high")
  for i, s in enumerate(high):
    print(row(i * (1.0 / args.hz), s))

  print("=" * 100)
  ss_en = [s["ss_en"] for s in high]
  la = [s["la"] for s in high]
  acc = [s["acc"] for s in high]
  cs_en = [s["cs_en"] for s in high]
  print("[3] 判决")
  print("    cs_en  最后=%s  出现过 1 = %s" % (cs_en[-1] if cs_en else "-", any(v == 1 for v in cs_en)))
  print("    ss_en  最后=%s  出现过 1 = %s" % (ss_en[-1] if ss_en else "-", any(v == 1 for v in ss_en)))
  print("    la     最后=%s  出现过 1 = %s" % (la[-1] if la else "-", any(v == 1 for v in la)))
  if acc:
    nonzero = [v for v in acc if abs(v) > 1e-6]
    print("    acc    范围 [%+.3f, %+.3f]  非零样本 %d/%d" % (
        min(acc), max(acc), len(nonzero), len(acc)))
  print()
  if any(v == 1 for v in la):
    print("结论: longActive 起来了 ⇒ 纵向控制环已激活。用 probe_lon_downstream.py --no-auto 复测下游。")
  elif any(v == 1 for v in ss_en):
    print("结论: OP 已 engage（ss_en=1）但 la=0 ⇒ 卡在 controlsd 的 longActive 条件：")
    print("      CC.longActive = CC.enabled and not overrideLongitudinal and CP.openpilotLongitudinalControl")
    print("      查 onroadEvents 里有没有 overrideLongitudinal（pcmDisable / cruiseDisabled 等）。")
  else:
    print("结论: 上升沿没让状态机 engage ⇒ pcmEnable 被拦。用下面这条看 NO_ENTRY 原因：")
    print("      cd /home/sxq/zuixin && .venv/bin/python tools/probe_entry_gate.py --secs 8")

  PARAMS.put_int("YJForceAccEnabled", 0)
  return 0


if __name__ == "__main__":
  sys.exit(main())
