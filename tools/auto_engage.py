#!/usr/bin/env python3
"""D 档自动进 ACC（ADAS 对话）——不需要按任何按键。

原理：
  原厂 carstate 的硬约束是「D/S 档 + 不踩刹车」才允许 acc_enabled 为真
  （P/R/N 或踩刹车一律清零，见 carstate.py.1shot.cdc.py L427-431）。
  所以只要进入这个窗口，就周期性下发 YJForceAccEnabled=1，
  让 acc_enabled=True -> CS.cruiseState.enabled=True -> controlsd engage
  -> CC.longActive=True -> 0x08E 带纵向请求 / 0x193 b3=0x02。

判据（脚本自己打印）：
  gear=drive  brake=False  cruiseEn 由 False -> True 即成功。

用法：
  python tools/auto_engage.py --secs 120
  python tools/auto_engage.py --secs 120 --speed 40
"""
import argparse
import time

from cereal import messaging
from openpilot.common.params import Params


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=120.0, help="守护总时长（秒）")
  ap.add_argument("--speed", type=int, default=40, help="强制设定速度 kph，默认 40")
  ap.add_argument("--every", type=float, default=2.0, help="重发间隔（秒）")
  ap.add_argument("--dry", action="store_true", help="只观察不下发")
  args = ap.parse_args()

  sm = messaging.SubMaster(["carState", "carControl", "selfdriveState"])
  params = Params()

  t0 = time.monotonic()
  last_push = 0.0
  engaged_at = None
  prev_en = False

  print("t     gear   brake  vEgo  cruiseEn  CC.enabled  longAct  spd  action")
  print("-" * 82)

  while time.monotonic() - t0 < args.secs:
    sm.update(100)
    if not sm.updated["carState"]:
      continue

    cs = sm["carState"]
    cc = sm["carControl"]
    gear = str(cs.gearShifter)
    en = bool(cs.cruiseState.enabled)
    in_window = (gear == "drive") and (not cs.brakePressed)

    action = "-"
    now = time.monotonic()
    if in_window and not en and not args.dry and (now - last_push) >= args.every:
      params.put("YJForceAccEnabled", 1)
      params.put("YJForceAccSetSpeed", args.speed)
      last_push = now
      action = "PUSH force=1 speed=%d" % args.speed
    elif en and not prev_en:
      engaged_at = now
      action = "*** ACC ENABLED ***"
    elif not in_window:
      action = "wait window(P/R/N or brake)"

    if sm.frame % 25 == 0 or action.startswith("PUSH") or action.startswith("***"):
      print("%5.1f %-6s %-6s %5.2f  %-8s  %-10s  %-7s %4.0f  %s" % (
        now - t0, gear, str(cs.brakePressed), cs.vEgo,
        str(en), str(cc.enabled), str(cc.longActive),
        cs.cruiseState.speed * 3.6, action))

    prev_en = en
    if engaged_at is not None and now - engaged_at > 5.0:
      print("保持 5 秒确认稳定，退出")
      return 0

  print("结束：cruiseEn=%s" % prev_en)
  return 0 if prev_en else 4


if __name__ == "__main__":
  raise SystemExit(main())
