#!/usr/bin/env python3
"""dump_carparams.py —— 从 /data/params/d/CarParams 解析真实运行时 CarParams。

用途：controlsd 启动时从 Params 读 CarParams（不是从 msgq 订阅），
所以必须走 Params 才能拿到真实值。cereal 的 Event.from_bytes 是
contextmanager，必须在 with 里取值。
"""
import sys

sys.path.insert(0, "opendbc_repo")

from cereal import car  # noqa: E402
from openpilot.common.params import Params  # noqa: E402


def main() -> None:
  p = Params()
  b = p.get("CarParams")
  if not b:
    print("CarParams: EMPTY / MISSING")
    return
  print("raw len:", len(b))
  with car.CarParams.from_bytes(b) as cp:

    print("brand=", repr(cp.brand))
    print("mass=", cp.mass, "wheelbase=", cp.wheelbase, "steerRatio=", cp.steerRatio)
    print("centerToFront=", cp.centerToFront)
    print("startingState=", cp.startingState)
    print("startAccel=", cp.startAccel)
    print("stopAccel=", cp.stopAccel)
    print("vEgoStarting=", cp.vEgoStarting)
    print("vEgoStopping=", cp.vEgoStopping)
    print("minEnableSpeed=", cp.minEnableSpeed)
    print("openpilotLongitudinalControl=", cp.openpilotLongitudinalControl)
    print("pcmCruise=", cp.pcmCruise)
    print("stoppingDecelRate=", cp.stoppingDecelRate)
    print("autoResumeSng=", cp.autoResumeSng)
    print("radarUnavailable=", cp.radarUnavailable)
    print("steerControlType=", cp.steerControlType)
    print("steerActuatorDelay=", cp.steerActuatorDelay)
    print("steerLimitTimer=", cp.steerLimitTimer)
    print("safetyConfigs=", [(str(s.safetyModel), s.safetyParam) for s in cp.safetyConfigs])
    lt = cp.longitudinalTuning
    print("longitudinalTuning.kpV=", list(lt.kpV), "kiV=", list(lt.kiV), "kf=", lt.kf)
    print("alternativeExperience=", cp.alternativeExperience)
    print("flags=", cp.flags)


if __name__ == "__main__":
  main()
