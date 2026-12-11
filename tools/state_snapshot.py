#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""state_snapshot.py —— 一次性快照：panda / safety / 车辆 / 纵向使能状态。

不改任何东西，只读。用于每次实验前后确认前提条件是否满足。
不依赖 pandaStates 里可能不存在的字段（逐字段 getattr 兜底）。

用法：
  .venv/bin/python tools/state_snapshot.py
  .venv/bin/python tools/state_snapshot.py --secs 3   # 持续看 3 秒
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402, F401

SERVICES = ["pandaStates", "carState", "carControl", "controlsState",
            "selfdriveState", "deviceState", "carParams"]


def g(obj, name, default="-"):
  """安全取字段：cereal struct 访问不存在的成员会抛 AttributeError。"""
  try:
    v = getattr(obj, name)
  except Exception:
    return default
  return v


def fmt_enum(v):
  """capnp 枚举打印成名字，取不到就打原始值。"""
  try:
    return str(v)
  except Exception:
    return "?"


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=0.0,
                  help="持续观察秒数，0 表示只取一次快照")
  args = ap.parse_args()

  sm = messaging.SubMaster(SERVICES)
  sm.update(1000)

  t0 = time.monotonic()
  while time.monotonic() - t0 < args.secs:
    sm.update(100)
    cs = sm["carState"]
    ctl = sm["carControl"]
    csn = sm["controlsState"]
    sys.stdout.write(
      "\rgear=%-8s v=%5.2f brake=%d gas=%.2f EPB=%d long=%2d acc_req=%d lat=%d   "
      % (g(cs, "gearShifter", "?"), float(g(cs, "vEgo", 0.0)),
         int(bool(g(cs, "brakePressed", False))), float(g(cs, "gas", 0.0)),
         int(bool(g(cs, "cruiseState").idbEPBActive)) if g(cs, "cruiseState", None) else -1,
         int(g(csn, "longControlState").raw) if g(csn, "longControlState", None) is not None else -1,
         int(bool(g(ctl, "accActive", False))), int(bool(g(ctl, "latActive", False)))))
    sys.stdout.flush()
  if args.secs:
    print()

  print("=" * 78)
  ps_list = sm["pandaStates"]
  if len(ps_list) == 0:
    print("pandaStates: 空（openpilot 没跑，或 panda 未连接）")
  for i, ps in enumerate(ps_list):
    print("panda[%d]" % i)
    print("  hwType          : 0x%02X" % int(g(ps, "pandaType") if isinstance(g(ps, "pandaType"), int) else 0))
    print("  safetyModel     : %s" % fmt_enum(g(ps, "safetyModel")))
    print("  safetyParam     : %s" % g(ps, "safetyParam"))
    print("  controlsAllowed : %s" % g(ps, "controlsAllowed"))
    print("  safetyTxBlocked : %s" % g(ps, "safetyTxBlocked"))
    print("  safetyRxInvalid : %s" % g(ps, "safetyRxInvalid"))
    print("  faultStatus     : %s" % fmt_enum(g(ps, "faultStatus")))
    print("  faultRelayMalf  : %s" % g(ps, "faultRelayMalfunction"))
    print("  ignitionLine    : %s" % g(ps, "ignitionLine"))
    print("  canRxErrorCount0: %s" % (list(g(ps, "canRxErrorCount", [])) or "-"))
    print("  canTxErrorCount0: %s" % (list(g(ps, "canTxErrorCount", [])) or "-"))

  print("-" * 78)
  cs = sm["carState"]
  cr = g(cs, "cruiseState", None)
  print("车辆")
  print("  gearShifter     : %s" % g(cs, "gearShifter"))
  print("  vEgo            : %.3f m/s (%.2f km/h)" % (float(g(cs, "vEgo", 0.0)), float(g(cs, "vEgo", 0.0)) * 3.6))
  print("  standstill      : %s" % g(cs, "standstill"))
  print("  brakePressed    : %s   brake=%.2f" % (g(cs, "brakePressed"), float(g(cs, "brake", 0.0))))
  print("  gasPressed      : %s   gas=%.2f" % (g(cs, "gasPressed"), float(g(cs, "gas", 0.0))))
  if cr is not None:
    print("  巡航")
    print("    enabled        : %s" % g(cr, "enabled"))
    print("    available      : %s" % g(cr, "available"))
    print("    speed          : %.2f m/s" % float(g(cr, "speed", 0.0)))
    print("    idbEPBActive   : %s" % g(cr, "idbEPBActive"))
    print("    nonAdaptive    : %s" % g(cr, "nonAdaptive"))
  print("  doorOpen        : %s" % g(cs, "doorOpen"))
  print("  seatbeltUnbuckled: %s" % g(cs, "seatbeltUnbuckled"))
  print("  steerAngleDeg   : %.2f" % float(g(cs, "steeringAngleDeg", 0.0)))

  print("-" * 78)
  ctl = sm["carControl"]
  csn = sm["controlsState"]
  print("控制")
  print("  latActive       : %s" % g(ctl, "latActive"))
  print("  longActive      : %s" % g(ctl, "longActive"))
  print("  accActive       : %s" % g(ctl, "accActive", "n/a"))
  print("  enabled         : %s" % g(ctl, "enabled"))
  print("  actuators.accel : %.3f" % float(g(g(ctl, "actuators", None), "accel", 0.0)))
  print("  longControlState: %s" % fmt_enum(g(csn, "longControlState")))
  print("  enabled(CS)     : %s" % g(csn, "enabled"))
  print("  active(CS)      : %s" % g(csn, "active"))

  cp = sm["carParams"]
  print("-" * 78)
  print("carParams")
  print("  carFingerprint  : %s" % g(cp, "carFingerprint"))
  print("  openpilotLongitudinalControl: %s" % g(cp, "openpilotLongitudinalControl"))
  print("=" * 78)

  ok = True
  gear = str(g(cs, "gearShifter", "?"))
  if gear != "drive":
    print("!! 前提不满足: gear=%s（需要 drive）" % gear)
    ok = False
  if cr is not None and bool(g(cr, "idbEPBActive", False)):
    print("!! 前提不满足: EPB 拉起（需松开电子手刹）")
    ok = False
  if bool(g(cs, "brakePressed", False)):
    print("!! 前提不满足: 刹车被踩（需脚离开刹车）")
    ok = False
  print("前提检查: %s" % ("PASS —— 可以跑 FIX43 验收" if ok else "FAIL"))
  return 0


if __name__ == "__main__":
  sys.exit(main())
