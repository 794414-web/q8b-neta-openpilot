#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_control_state.py —— 只读 cereal，打印控车链路关键状态，零干扰。

看的东西：
  carState     : vEgo / steeringAngleDeg / steeringTorque / accEnabled / gearShifter
  carControl   : enabled / latActive / longActive / actuators 角度与 accel / hudControl 里的 YJ 参数
  selfdriveState: active / alert 文本
  pandaState   : safetyTxBlocked / canState / controlsAllowed

用法：
  .venv/bin/python tools/probe_control_state.py --secs 10
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=10.0)
  ap.add_argument("--every", type=float, default=0.5)
  a = ap.parse_args()

  from cereal import messaging
  sm = messaging.SubMaster(["carState", "carControl", "selfdriveState", "pandaStates"])

  t0 = time.monotonic()
  hdr = "t     vEgo  ang   tq    gear  accEn lat long en  angCmd accel   txBlk rxInv ctlOk"
  print(hdr)
  print("-" * len(hdr))
  nxt = 0.0
  while time.monotonic() - t0 < a.secs:
    sm.update(100)
    now = time.monotonic() - t0
    if now < nxt:
      continue
    nxt = now + a.every

    cs = sm["carState"]
    cc = sm["carControl"]
    ss = sm["selfdriveState"]
    psl = sm["pandaStates"]
    ps = psl[0] if len(psl) > 0 else None

    print("%5.1f %6.2f %6.1f %5.2f %5s %5d %3d %4d %2d %7.1f %5.2f %5d %5d %5d" % (
      now, cs.vEgo, cs.steeringAngleDeg, cs.steeringTorque,
      str(cs.gearShifter)[:5], 1 if cs.cruiseState.enabled else 0,
      cc.latActive, cc.longActive, 1 if ss.active else 0,
      cc.actuators.steeringAngleDeg, cc.actuators.accel,
      ps.safetyTxBlocked if ps else -1, ps.safetyRxInvalid if ps else -1,
      ps.controlsAllowed if ps else -1,
    ))
    if len(ss.alertText1) > 0:
      print("      alert: %s %s" % (ss.alertText1, ss.alertText2))

  print("-" * len(hdr))
  psl = sm["pandaStates"]
  if len(psl) > 0:
    print("canState0/1/2: %s / %s / %s" % (psl[0].canState0, psl[0].canState1, psl[0].canState2))
  else:
    print("pandaStates 为空：pandad 未发布该服务")


if __name__ == "__main__":
  main()
