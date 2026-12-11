#!/usr/bin/env python3
"""probe_08e_state.py —— 只读探针：看纵向激活门控与最终 accel，不写任何 Param。

打印字段：
  t     : 相对第 1 帧的秒数
  vEgo  : 车速 m/s
  gear  : 档位字符串
  std   : standstill
  gas/brk : 油门/刹车
  epb   : cruiseState.idbEPBActive（会直接掐掉 acc_req）
  lonA/latA : carControl.longActive / latActive
  lst   : actuators.longControlState 数值
  acc   : actuators.accel
  csEn  : cruiseState.enabled
  xs    : carrot xState（若 controlsState 里有）
"""
import sys
import time

sys.path.insert(0, "opendbc_repo")

import cereal.messaging as msg  # noqa: E402


def main() -> None:
  secs = 10.0
  for i, a in enumerate(sys.argv):
    if a == "--secs" and i + 1 < len(sys.argv):
      secs = float(sys.argv[i + 1])

  sm = msg.SubMaster(["carState", "carControl", "controlsState"])
  sm.update(0)
  t0 = None
  n = 0
  lon_active = 0
  acc_req_est = 0
  print("   t   vEgo  gear  std gas brk  epb lonA latA lst   acc   csEn  csSp")
  while True:
    sm.update(100)
    if not sm.updated["carControl"]:
      if t0 is not None and time.monotonic() - t0 > secs:
        break
      continue
    cs = sm["carState"]
    cc = sm["carControl"]
    cst = sm["controlsState"]
    now = time.monotonic()
    if t0 is None:
      t0 = now
    n += 1
    if cc.longActive:
      lon_active += 1
    # 复刻 carcontroller._compute_accel_request 的门控
    if cc.longActive and not cs.cruiseState.idbEPBActive and not cs.gasPressed:
      acc_req_est += 1
    print("%5.2f %5.2f %6s %4d %3d %3d %4d %4d %4d %3d %6.3f %5d %5.2f" % (
      now - t0, cs.vEgo, str(cs.gearShifter), int(cs.standstill), int(cs.gasPressed),
      int(cs.brakePressed), int(cs.cruiseState.idbEPBActive), int(cc.longActive),
      int(cc.latActive), cc.actuators.longControlState.raw, cc.actuators.accel,
      int(cs.cruiseState.enabled), cs.cruiseState.speed))
    if now - t0 > secs:
      break

  print("\nframes=%d longActive=%d acc_req_est=%d" % (n, lon_active, acc_req_est))
  if n:
    print("ratio longActive=%.2f acc_req=%.2f" % (lon_active / n, acc_req_est / n))


if __name__ == "__main__":
  main()
