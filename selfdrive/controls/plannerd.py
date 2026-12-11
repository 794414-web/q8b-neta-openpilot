#!/usr/bin/env python3
from cereal import car
from openpilot.common.params import Params
from openpilot.common.realtime import Priority, config_realtime_process
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.ldw import LaneDepartureWarning
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner
from openpilot.selfdrive.controls.lib.lateral_planner import LateralPlanner
import cereal.messaging as messaging
from openpilot.selfdrive.carrot.carrot_functions import CarrotPlanner


def main():
  # 注意：本进程原先与 card 同挤 core5（fork 的历史配置）。card 以 SCHED_FIFO(53) 运行，
  # 且要吃满约七成的一个核，本进程只有 51，只能捡它剩下的空隙 —— 实测 radarState /
  # lateralPlan 因此掉到 12~17Hz（设计 20Hz）。
  # 现移到 core0（银核）：该核没有高优先级大块头，而本进程是 RT(51)，高于同核的
  # ui / carrot(SCHED_OTHER)，一被唤醒即可运行，不再整拍丢失。
  # (core6/core7 是内核 isolcpus 隔离核，专供 camerad / modeld，不可使用。)
  config_realtime_process(0, Priority.CTRL_LOW)

  cloudlog.info("plannerd is waiting for CarParams")
  params = Params()
  CP = messaging.log_from_bytes(params.get("CarParams", block=True), car.CarParams)
  cloudlog.info("plannerd got CarParams: %s", CP.brand)

  ldw = LaneDepartureWarning()
  longitudinal_planner = LongitudinalPlanner(CP)
  lateral_planner = LateralPlanner(CP, debug=False)

  pm = messaging.PubMaster(['longitudinalPlan', 'driverAssistance', 'lateralPlan'])
  sm = messaging.SubMaster(['carControl', 'carState', 'controlsState', 'liveParameters', 'radarState', 'modelV2', 'selfdriveState', 'carrotMan', 'liveTracks'],
                           poll='modelV2', ignore_avg_freq=['radarState', 'liveTracks'])
  carrot = CarrotPlanner()

  while True:
    sm.update()
    if sm.updated['modelV2']:
      lateral_planner.update(sm, carrot)
      lateral_planner.publish(sm, pm, carrot)
      longitudinal_planner.update(sm, carrot)
      longitudinal_planner.publish(sm, pm, carrot)

      ldw.update(sm.frame, sm['modelV2'], sm['carState'], sm['carControl'])
      msg = messaging.new_message('driverAssistance')
      msg.valid = sm.all_checks(['carState', 'carControl', 'modelV2', 'liveParameters'])
      msg.driverAssistance.leftLaneDeparture = ldw.left
      msg.driverAssistance.rightLaneDeparture = ldw.right
      pm.send('driverAssistance', msg)


if __name__ == "__main__":
  main()
