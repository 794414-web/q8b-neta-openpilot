#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lon_force.py —— 定位 YJForceAccEnabled 触发链断在哪一环（车上跑）

为什么需要它
------------
probe_lon_downstream.py --auto 写了 YJForceAccEnabled=1，但 10 秒内
longActive 一直是 0，0x08E 的纵向字段始终 idle。可能是：
  (1) Param 写进去了但 carstate 没读到（_param_read_counter 未到 / 类型不对）
  (2) 读到了但 acc_available=False，force==1 分支不执行
  (3) force 分支执行了但 acc_enabled 又被后面的逻辑打回 False
  (4) acc_enabled=True 但 CC.longActive 被上层（card/carControl）判掉

本工具逐环打印，一次看清断点在哪。
carstate 每 100 帧（100Hz ⇒ 1s）才读一次 Param，所以观察窗口取 6 秒。

用法
----
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_force.py
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_force.py --set-speed 12

参数
----
  --secs     观察秒数（默认 6）
  --hz       打印频率（默认 5）
  --set-speed  同时写 YJForceAccSetSpeed（km/h，int），默认不写
  --no-auto  不自己写 YJForceAccEnabled，只观察
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging
from openpilot.common.params import Params

FIELDS = [
  "vego", "gear", "brake", "gas", "cs_en", "cs_av", "cs_sp",
  "ss_en", "ss_act", "ss_state", "la", "aa", "acc", "gasp", "brakep",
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


def snapshot(sm, p):
  cs = sm["carState"]
  cc = sm["carControl"]
  try:
    ss = sm["selfdriveState"]
  except Exception:
    ss = None
  cs_cruise = gv(cs, "cruiseState", None)
  act = gv(cc, "actuators", None)
  return {
    "vego": round(float(gv(cs, "vEgo", 0.0)), 3),
    "gear": enum_int(gv(cs, "gearShifter", -1)),
    "brake": int(bool(gv(cs, "brakePressed", False))),
    "gas": int(bool(gv(cs, "gasPressed", False))),
    "cs_en": int(bool(gv(cs_cruise, "enabled", False))) if cs_cruise is not None else -1,
    "cs_av": int(bool(gv(cs_cruise, "available", False))) if cs_cruise is not None else -1,
    "cs_sp": round(float(gv(cs_cruise, "speed", 0.0)), 3) if cs_cruise is not None else -1,
    "ss_en": int(bool(gv(ss, "enabled", False))) if ss is not None else -1,
    "ss_act": int(bool(gv(ss, "active", False))) if ss is not None else -1,
    "ss_state": enum_int(gv(ss, "state", -1)) if ss is not None else -1,
    "la": int(bool(gv(cc, "longActive", False))),
    "aa": int(bool(gv(cc, "latActive", False))),
    "acc": round(float(gv(act, "accel", 0.0)), 3),
    "gasp": round(float(gv(act, "gas", 0.0)), 3),
    "brakep": round(float(gv(act, "brake", 0.0)), 3),
    "force": p.get_int("YJForceAccEnabled"),
    "setspeed": p.get_int("YJForceAccSetSpeed"),
  }


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  ap.add_argument("--hz", type=float, default=5.0)
  ap.add_argument("--set-speed", type=int, default=-1)
  ap.add_argument("--no-auto", action="store_true")
  args = ap.parse_args()

  p = Params()
  sm = messaging.SubMaster([
    "carState", "carControl", "selfdriveState", "pandaStates",
  ])

  print("=" * 118)
  print("写入前 Param 状态: YJForceAccEnabled=%d  YJForceAccSetSpeed=%d" % (
      p.get_int("YJForceAccEnabled"), p.get_int("YJForceAccSetSpeed")))

  if not args.no_auto:
    p.put_int("YJForceAccEnabled", 1)
    print("已写 YJForceAccEnabled=1")
    if args.set_speed > 0:
      p.put_int("YJForceAccSetSpeed", args.set_speed)
      print("已写 YJForceAccSetSpeed=%d (km/h)" % args.set_speed)

  print("=" * 118)
  hdr = "%-6s " % "t" + " ".join("%7s" % k for k in FIELDS)
  print(hdr)
  print("-" * len(hdr))

  t0 = time.monotonic()
  period = 1.0 / max(args.hz, 0.5)
  nxt = t0
  written_cleared = None
  last = None
  while True:
    now = time.monotonic()
    if now - t0 > args.secs:
      break
    sm.update(0)
    if now >= nxt:
      snap = snapshot(sm, p)
      last = snap
      row = "%-6.1f " % (now - t0) + " ".join("%7s" % snap[k] for k in FIELDS)
      print(row)
      if written_cleared is None and not args.no_auto and snap["force"] == 0:
        written_cleared = now - t0
        print("    >>> Param 已被 carstate 清 0（force==1 分支已执行），t=%.1fs" % written_cleared)
      nxt += period
    time.sleep(0.01)

  print("=" * 118)
  if last is not None:
    if args.no_auto:
      print("仅观察模式，未写 Param。")
    elif written_cleared is None:
      print("Param 仍为 %d —— 没有任何消费方读取它。" % last["force"])
      print("  · carstate 只在 _handle_force_acc_params 每 100 帧读一次；若 force 保持 1，")
      print("    说明要么 carstate 没在跑新代码，要么 acc_available=False 让整段跳过。")
      print("  · 先看 cs_av 列：若为 0/False，force 分支根本不会进。")
    else:
      print("Param 在 %.1fs 被清 0 ⇒ force==1 分支执行了。" % written_cleared)
    print()
    print("断点判据：")
    print("  cs_av=0            -> acc_available=False，force 分支不执行（入口/档位问题）")
    print("  cs_en=0 而 force 已清 -> acc_enabled 被后续逻辑打回（看 brakePressed / gear_pos）")
    print("  cs_en=1 而 la=0    -> CC.longActive 由上层 card 判掉（看 ss_en/ss_act）")
    print("  la=1 而 acc 恒 0   -> 纵向控制环输出 0（设定值 == 当前车速，FIX36 未生效）")
    print("  la=1 且 acc!=0     -> 控制层没问题，回到 probe_lon_downstream 看下游")

  # 清理：不留触发标志
  if not args.no_auto:
    p.put_int("YJForceAccEnabled", 0)
  return 0


if __name__ == "__main__":
  sys.exit(main())
