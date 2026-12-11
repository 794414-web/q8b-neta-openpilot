#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""neta/interface.py —— 明文还原版（替代 pyarmor 加密的 interface.py）。

来源：交付包 `interface.py.1shot.cdc.py` + `interface.py.1shot.das`。
`_get_params` 在 `.das` 里是普通函数（`Object Name: _get_params`，7 个位置参数），
pycdc 把它误判成了 lambda，这里按函数写。
"""
import os

from cereal import car
from panda import Panda

from opendbc.car import STD_CARGO_KG, create_button_events, get_safety_config, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.neta.carcontroller import CarController
from opendbc.car.neta.carstate import CarState
from opendbc.car.neta.radar_interface import RadarInterface
from opendbc.car.neta.values import (CAR, CanBus, CruiseButtons, GearShifter,
                                     NetworkLocation, TransmissionType, read_dbc_file)


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController
  RadarInterface = RadarInterface

  @staticmethod
  def _get_params(ret, candidate, fingerprint, car_fw, experimental_long, is_release, docs=False):
    ret.brand = 'neta'
    ret.radarUnavailable = True
    ret.safetyConfigs = [get_safety_config(car.CarParams.SafetyModel.neta)]
    ret.enableBsm = False
    ret.transmissionType = TransmissionType.manual
    ret.networkLocation = NetworkLocation.fwdCamera
    ret.steerActuatorDelay = 0.1
    ret.steerLimitTimer = 0.4
    ret.steerRatio = 15.6
    ret.alphaLongitudinalAvailable = True
    ret.openpilotLongitudinalControl = True

    if experimental_long:
      ret.openpilotLongitudinalControl = True
      if ret.transmissionType == TransmissionType.manual:
        ret.minEnableSpeed = 4.5

    ret.pcmCruise = True   # YJ: 走 pcmEnable 路径，配合 carstate acc_enabled 锁存
    ret.startingState = True
    ret.startAccel = 1
    ret.stopAccel = -0.55
    ret.vEgoStarting = 0.2
    ret.vEgoStopping = 0.5
    ret.longitudinalTuning.kpV = [0.5]
    ret.longitudinalTuning.kiV = [0.03]
    ret.longitudinalTuning.kf = 1

    # .das 里 682-686 只有 `radarUnavailable = False` 一句在 if 内；
    # 696 之后全部无条件执行（所以 VISION 和 MOCK 也会拿到 15.84 / angle / 两条 safetyConfigs）。
    if candidate == CAR.NETA_L_ARS513 or candidate == CAR.NETA_L_CH:
      ret.radarUnavailable = False

    ret.openpilotLongitudinalControl = True
    ret.steerControlType = structs.CarParams.SteerControlType.angle
    ret.safetyConfigs = [
      get_safety_config(car.CarParams.SafetyModel.neta),
      get_safety_config(car.CarParams.SafetyModel.neta),
    ]
    ret.mass = 2070 + STD_CARGO_KG
    ret.wheelbase = 2.81
    ret.steerRatio = 15.84
    _steer_delay = 0.8
    ret.steerActuatorDelay = 0.15
    ret.steerLimitTimer = 0.8
    # 雷达没接线时不能声称 radarUnavailable=False：
    #   - radard 会一直发空 radarState，controlsd 拿不到雷达目标；
    #   - 更糟的是 CP.radarTimeStep 默认 0，一旦雷达真出点、进到
    #     radard.py 的 (cnt>=20 and prob>=0.97) 分支，
    #     `v_rel = (dRel - dRel_last) / self.radar_ts` 直接 ZeroDivisionError。
    # 所以这里显式给数据率，并按「雷达线是否接到 panda CAN1」决定可用性。
    # 接线后：建一个 /data/data/neta_radar.txt 内容为 1，重启即可打开雷达。
    # 用文件而不是 Params：这个 fork 的 Params 有 key 白名单，
    # 新键会抛 UnknownKeyName；redpanda.txt 本来也是同一套做法。
    ret.radarTimeStep = 0.05          # ARS513 20 Hz
    _radar_flag = read_dbc_file('/data/data/neta_radar.txt')
    ret.radarUnavailable = not (isinstance(_radar_flag, str) and _radar_flag.strip() == '1')
    ret.stoppingDecelRate = 0.8
    ret.autoResumeSng = True
    ret.centerToFront = ret.wheelbase * 0.55

    return ret
