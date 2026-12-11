#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""force_acc_toggle.py —— 绕开 SET 按键，直接验证纵向链路（车上跑）

背景：`YJForceAccEnabled` 是 carstate 里已有的旁路开关（_handle_force_acc_params）：
  1 = 强制打开 ACC/LCC（要求 acc_available，即挂 D 且未踩刹车）
  2 = 只在 acc_off==0 时打开 ACC
  3 = 强制关闭
它会在下一帧被自写回 0，是一次性触发的。

用途：把"按键没被识别"和"纵向执行链断了"彻底分开。
  · 按本工具 --on 后 longActive 变 True 且 0x08E b12=1、b13/b14 有 accel
      → 纵向链路通，问题只在按键识别
  · --on 后仍 longActive=False
      → 执行链还有别的门（看 R2/R3/R4 输出）

用法（车必须挂 D、脚离开刹车）：
  cd /home/sxq/zuixin && .venv/bin/python tools/force_acc_toggle.py --status
  cd /home/sxq/zuixin && .venv/bin/python tools/force_acc_toggle.py --on
  cd /home/sxq/zuixin && .venv/bin/python tools/force_acc_toggle.py --off
  cd /home/sxq/zuixin && .venv/bin/python tools/force_acc_toggle.py --on --watch 8
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")

ACCEL_K = 0.0106875
ENC0 = 1023


def dec_08e(d):
  if len(d) < 15:
    return None, None, None
  enc = (d[13] << 3) | (d[14] >> 5)
  accel = (enc - ENC0) * ACCEL_K
  long_active = (d[1] >> 3) & 1
  handshake = d[12] & 1
  long_enable = (d[1] >> 4) & 1
  return accel, long_active, (handshake, long_enable, enc)


def get_params():
  from openpilot.common.params import Params
  return Params()


def show_status(p):
  keys = ["YJForceAccEnabled", "YJForceAccSetSpeed", "YJForceAccSetSpeedOffset",
          "YJ193Enable", "YJ08EDualBus", "YJcontrollervalue", "YJsteerc",
          "YJminLongV", "YJminLongD", "YJminLongAg", "YJDblClickLC"]
  print("=" * 78)
  for k in keys:
    try:
      print("  %-24s = %s" % (k, p.get(k)))
    except Exception as e:
      print("  %-24s = <读取失败 %s>" % (k, e))
  print("=" * 78)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--on", action="store_true", help="YJForceAccEnabled=1（强制开 ACC+LCC）")
  ap.add_argument("--acc-only", action="store_true", help="YJForceAccEnabled=2（只开 ACC）")
  ap.add_argument("--off", action="store_true", help="YJForceAccEnabled=3（强制关）")
  ap.add_argument("--status", action="store_true", help="只打印参数")
  ap.add_argument("--set-speed", type=int, default=0,
                  help="配合 --on：写 YJForceAccSetSpeed（kph），0=不写")
  ap.add_argument("--watch", type=float, default=0.0, help="触发后盯 N 秒链路")
  a = ap.parse_args()

  p = get_params()
  show_status(p)

  trig = 0
  if a.on:
    trig = 1
  elif a.acc_only:
    trig = 2
  elif a.off:
    trig = 3

  if trig:
    if a.set_speed > 0:
      p.put_int("YJForceAccSetSpeed", a.set_speed)
      print("写 YJForceAccSetSpeed =", a.set_speed, "kph")
    p.put_int("YJForceAccEnabled", trig)
    print("已写 YJForceAccEnabled =", trig, "（下一帧 carstate 会自写回 0）")

  if a.watch <= 0:
    return 0

  from cereal import messaging
  sm = messaging.SubMaster(["carState", "carControl", "controlsState", "selfdriveState",
                            "sendcan", "carParams", "onroadEvents"])
  sm.update(0)
  cp = sm["carParams"]
  print("")
  print("CP.openpilotLongitudinalControl =", cp.openpilotLongitudinalControl,
        " pcmCruise =", cp.pcmCruise)
  print("")
  print("%6s %3s %4s %5s %5s %5s %4s %8s %8s %4s %4s %4s" %
        ("t", "en", "lat", "long", "accEn", "avail", "epb",
         "setSpd", "act.accel", "b12", "b11", "enc"))
  t0 = time.monotonic()
  last = None
  while time.monotonic() - t0 < a.watch:
    sm.update(100)
    for fr in (sm["sendcan"] or []):
      if fr.address == 0x08E:
        last = bytes(fr.dat)
    cs = sm["carState"]
    cc = sm["carControl"]
    accel, la, extra = dec_08e(last) if last else (None, None, None)
    print("%6.2f %3d %4d %5d %5d %5d %4d %8.1f %8.3f %4s %4s %4s" % (
      time.monotonic() - t0,
      int(bool(sm["selfdriveState"].enabled)),
      int(bool(cc.latActive)),
      int(bool(cc.longActive)),
      int(bool(cs.cruiseState.enabled)),
      int(bool(cs.cruiseState.available)),
      int(bool(cs.cruiseState.idbEPBActive)),
      cs.cruiseState.speed * 3.6,
      cc.actuators.accel,
      "-" if extra is None else extra[0],
      "-" if extra is None else extra[1],
      "-" if extra is None else extra[2],
    ))
  return 0


if __name__ == "__main__":
  sys.exit(main())
