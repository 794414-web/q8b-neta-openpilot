#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lon_chain.py —— 纵向链路逐环探针（车上跑，只读）

把"没速度"拆成 6 个环，每环打印实际值，一眼看出断在哪：
  R1 CP.openpilotLongitudinalControl   车辆是否配置为 OP 控纵向
  R2 CC.enabled                        selfdrived 是否允许控制
  R3 CC.longActive                     controlsd 是否真的在控纵向
  R4 onroadEvents 里 overrideLongitudinal 是否有阻塞事件
  R5 carState.gasPressed / brakePressed / cruiseState.idbEPBActive  屏蔽条件
  R6 actuators.accel + 0x08E 实际 b13/b14（accel 命令是否发出、值多少）

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_chain.py --secs 10
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging, car  # noqa: E402

ACCEL_K = 0.0106875
ENC0 = 1023
ADDR = 0x08E


def dec_accel(d):
  if len(d) < 15:
    return None
  enc = ((d[13] << 3) | (d[14] >> 5))
  return (enc - ENC0) * ACCEL_K, enc


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=10.0)
  a = ap.parse_args()

  sm = messaging.SubMaster(["carState", "carControl", "controlsState", "onroadEvents",
                            "selfdriveState", "sendcan", "carParams"])
  sm.update(0)

  cp = sm["carParams"]
  print("=" * 78)
  print("R1 CP.openpilotLongitudinalControl =", cp.openpilotLongitudinalControl)
  print("   CP.steerControlType            =", str(cp.steerControlType))
  print("   CP.steerRatio                  =", cp.steerRatio)
  print("   CP.wheelbase                   =", cp.wheelbase)
  print("   CP.mass                        =", cp.mass)
  print("=" * 78)

  last08e = None
  t0 = time.monotonic()
  n = 0
  ev_seen = {}
  print("t     en  lat long  gas  brk  epb  accel  cmd   enc  vEgo  nEv")
  while time.monotonic() - t0 < a.secs:
    sm.update(100)
    if not sm.updated["carState"]:
      continue
    n += 1
    cs = sm["carState"]
    cc = sm["carControl"]
    for c in sm["sendcan"]:
      if c.address == ADDR and getattr(c, "src", 0) == 0:
        last08e = bytes(c.dat)
    for e in sm["onroadEvents"]:
      if e.overrideLongitudinal:
        ev_seen[e.name] = ev_seen.get(e.name, 0) + 1

    ac, enc = dec_accel(last08e) if last08e else (None, None)
    if n % 10 == 0:
      print("%4.1f  %2d  %3d  %4d  %4.2f  %3d  %3d  %+6.3f  %s  %s  %5.2f  %d" % (
        time.monotonic() - t0,
        int(bool(cc.enabled)), int(bool(cc.latActive)), int(bool(cc.longActive)),
        cs.gasPressed, int(bool(cs.brakePressed)), int(bool(cs.cruiseState.idbEPBActive)),
        cc.actuators.accel,
        ("%+.3f" % ac) if ac is not None else "  n/a",
        str(enc) if enc is not None else "n/a",
        cs.vEgo,
        sum(ev_seen.values())))

  print("\n" + "=" * 78)
  print("R4 overrideLongitudinal 事件计数:", ev_seen if ev_seen else "无（未阻塞）")
  cs = sm["carState"]
  cc = sm["carControl"]
  print("R2 CC.enabled    =", bool(cc.enabled))
  print("R3 CC.longActive =", bool(cc.longActive))
  print("R5 gasPressed=%s brakePressed=%s idbEPBActive=%s" % (
    cs.gasPressed, cs.brakePressed, cs.cruiseState.idbEPBActive))
  print("   cruiseState.available=%s enabled=%s speed=%.2f" % (
    cs.cruiseState.available, cs.cruiseState.enabled, cs.cruiseState.speed))
  print("R6 actuators.accel = %+.3f" % cc.actuators.accel)
  if last08e:
    ac, enc = dec_accel(last08e)
    print("   0x08E = %s   accel=%.3f enc=%d  b0=%02X b1=%02X b12=%02X" % (
      last08e.hex(), ac, enc, last08e[0], last08e[1], last08e[12]))
  print("\n判定：")
  print("  R1 False -> 车辆没配 OP 纵向，0x08E 根本不会发")
  print("  R2 False -> 没 enabled，按 SET 没被识别")
  print("  R3 False -> 被 R4 事件或 R1 挡住")
  print("  R5 任一项 True -> 我方主动让出纵向")
  print("  R6 enc==1023 且 longActive=True -> 纵向字段被别的分支清零")


if __name__ == "__main__":
  main()
