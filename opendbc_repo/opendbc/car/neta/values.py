#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""neta/values.py —— 明文还原版（替代 pyarmor 加密的 values.py）。

来源：交付包 `values.py.1shot.cdc.py`（pycdc 反编译）+ `values.py.1shot.das`（反汇编）
      + 运行时 dump（`dump_values2.py`：dataclass fields、CanBus 实例、DBC、FW_QUERY_CONFIG）。

明文版与加密版的差异（只有一处）
--------------------------------
模块末尾原本是：

    key_content = read_dbc_file('/data/data/test.md')
    key_content2 = get_combined_serial_md5()
    if key_content == key_content2:
        DBC = CAR.create_dbc_map()
    else:
        DBC = {'VCU_Fr05_0E3': 'John Doe', 'age': 30, 'is_student': False}   # 假字典

`DBC` 是假字典时 `CarControllerParams.__init__` 里 `CANDefine(DBC[...])` 直接崩，
这就是第三处硬件锁。明文版直接 `DBC = CAR.create_dbc_map()`。

`read_dbc_file` / `get_combined_serial_md5` 保留（其它模块会 import 它们），
但不再参与任何判据。
"""
import hashlib
import os
import subprocess
import time
from dataclasses import dataclass, field
from enum import IntFlag, StrEnum
from typing import Dict, List, Union

from cereal import car
from panda import Panda

from opendbc.can import CANDefine, CANParser
from opendbc.car import (AngleSteeringLimits, Bus, CanBusBase, CarSpecs, DbcDict,
                         PlatformConfig, Platforms)
from opendbc.car.docs_definitions import CarDocs, CarHarness
from opendbc.car.fw_query_definitions import FwQueryConfig, Request, StdQueries

Ecu = car.CarParams.Ecu
NetworkLocation = car.CarParams.NetworkLocation
TransmissionType = car.CarParams.TransmissionType
GearShifter = car.CarState.GearShifter

HUD_MULTIPLIER = 0.718


# ---------------------------------------------------------------- L27
def get_combined_serial_md5():
  """设备指纹：md5(磁盘序列号 + panda 序列号)。只用于原版的激活码判据。

  注意 `wlan` 那行是 vendor 的遗留，算出来的值没进 md5（字节码里 BUILD_STRING
  只有两个占位）。这里照原样保留，不"修"。
  """
  try:
    serial = subprocess.getoutput("lsblk -d -o NAME,SERIAL | awk 'NR==2 {print $2}'").strip()
    panda_cnt = subprocess.getoutput('lsusb | grep "comma.ai panda" | wc -l')
    panda_type = 'unknow'
    panda = ''
    if panda_cnt == '0':
      panda_type = 'C3XL'
      panda = Panda.list()[0]
    if panda_cnt == '2' or panda_cnt == '1':
      panda_type = 'C3L'
      panda = subprocess.getoutput(
        ' sudo udevadm info -q property -n /dev/bus/usb/001/'
        '$(lsusb | grep "Bus 001.*comma.ai panda" | awk \'{gsub(":","",$4); print $4}\') '
        '| grep ID_SERIAL_SHORT | cut -d= -f2 ').strip()
    wlan = subprocess.getoutput(
      "cat /sys/class/net/wlan0/address || ifconfig wlan0 | grep ether | awk '{print $2}'").strip()
    combined = f'{serial}{panda}'
    return hashlib.md5(combined.encode('utf-8')).hexdigest()
  except subprocess.CalledProcessError:
    return None


# ---------------------------------------------------------------- L30
def read_dbc_file(dbc_path):
  """读 DBC 文件内容，并保持 atime/mtime 不变（CarController 的激活码判据用它）。

  Args:
      dbc_path (str): DBC 文件路径（绝对或相对）

  Returns:
      str: 文件内容（失败时返回 None）
  """
  try:
    st = os.stat(dbc_path)
    atime, mtime = st.st_atime, st.st_mtime
    with open(dbc_path, 'r', encoding='utf-8', errors='ignore') as f:
      content = f.read()
    os.utime(dbc_path, (atime, mtime))
    return content
  except Exception:
    return None


# ---------------------------------------------------------------- L90
class CruiseButtons:
  RESUME = 5
  ACCEL = 4
  DECEL = 3
  CANCEL = 2
  SET = 1


# ---------------------------------------------------------------- L99
class RADAR:
  ARS410 = 'ars410_radar'
  ARS513 = 'ars513_radar'
  ChuHangRadar = 'ars513ch_radar'


# ---------------------------------------------------------------- L105
class CarControllerParams:
  STEER_STEP = 1
  ACC_CONTROL_STEP = 1
  STEER_MAX = 300
  STEER_DRIVER_MULTIPLIER = 3
  STEER_DRIVER_FACTOR = 1
  STEER_TIME_MAX = 360
  STEER_TIME_ALERT = STEER_TIME_MAX - 10
  STEER_TIME_STUCK_TORQUE = 1.9

  ACC_limit_scale = 1
  # YJ-FIX24: 0x08E ACCEL_CMD 是 11 位字段，物理能力边界 ±1.62 m/s²
  #（R165 ②；R203 第三方 enc 范围 [-156,+149] counts ×0.01）。
  # 原 3.0 / -3.5 超界，EPS 会裁剪或拒收 —— 实车 accel 最低 -2.79 正是这段。
  ACCEL_MAX = 3.0 * ACC_limit_scale   # [YJ-FIX71] 回 C3L 原版
  ACCEL_MIN = -3.5 * ACC_limit_scale  # [YJ-FIX71] 回 C3L 原版

  ANGLE_LIMITS: AngleSteeringLimits = AngleSteeringLimits(
    450,
    ([0, 5, 25], [2.5, 1.5, 0.2]),
    ([0, 5, 25], [5, 2, 0.3]),
  )
  MAX_STEER_ANGLE = 360

  def __init__(self, CP):
    dv = CANDefine(DBC[CP.carFingerprint][Bus.pt])
    self.STEER_DRIVER_TAKEROVER = 2
    if CP.carFingerprint in NETA_CARS:
      self.LDW_STEP = 5
      self.ACC_HUD_STEP = 4
      self.STEER_DRIVER_ALLOWANCE = 2.0   # 0.8 过小: EPS 扭杆力矩含 ADAS 电机出力, 会自激误判驾驶员接管导致方向盘反复被抢
      self.STEER_DRIVER_TAKEROVER = 3.5
      self.STEER_DELTA_UP = 6
      self.STEER_DELTA_DOWN = 10
      self.shifter_values = dv.dv['VCU_Fr05_0E3']['VCU5_ActGear']


# ---------------------------------------------------------------- L170
class BydFlags(IntFlag):
  GEN1 = 1


# ---------------------------------------------------------------- L175
@dataclass
class NetaPlatformConfig(PlatformConfig):
  dbc_dict: DbcDict = field(
    default_factory=lambda: {Bus.pt: 'neta_s_canfd', Bus.radar: 'ars513_radar'})


# ---------------------------------------------------------------- L180
@dataclass(frozen=True, kw_only=True)
class NetaCarSpecs(CarSpecs):
  centerToFrontRatio: float = 0.45
  steerRatio: float = 15.6
  mass: float = 2100


# ---------------------------------------------------------------- L190
class CAR(Platforms):
  config: NetaPlatformConfig

  NETA_L_ARS513 = NetaPlatformConfig(
    [CarDocs('NETA L ARS513', 'All')],
    CarSpecs(mass=2070, wheelbase=2.81, steerRatio=15.84),
  )
  NETA_L_CH = NetaPlatformConfig(
    [CarDocs('NETA L CH', 'All')],
    CarSpecs(mass=2070, wheelbase=2.81, steerRatio=15.84),
  )
  NETA_L_VISION = NetaPlatformConfig(
    [CarDocs('NETA L VISION', 'All')],
    CarSpecs(mass=2070, wheelbase=2.81, steerRatio=15.84),
  )


NETA_CARS = {CAR.NETA_L_ARS513, CAR.NETA_L_CH, CAR.NETA_L_VISION}
CANFD_CAR = NETA_CARS


# ---------------------------------------------------------------- L225
FW_QUERY_CONFIG = FwQueryConfig(
  requests=[
    Request(
      [StdQueries.TESTER_PRESENT_REQUEST, StdQueries.UDS_VERSION_REQUEST],
      [StdQueries.TESTER_PRESENT_RESPONSE, StdQueries.UDS_VERSION_RESPONSE],
      whitelist_ecus=[Ecu.eps],
      bus=0,
    ),
    Request(
      [StdQueries.TESTER_PRESENT_REQUEST, StdQueries.UDS_VERSION_REQUEST],
      [StdQueries.TESTER_PRESENT_RESPONSE, StdQueries.UDS_VERSION_RESPONSE],
      whitelist_ecus=[Ecu.adas, Ecu.electricBrakeBooster, Ecu.fwdRadar],
      bus=0,
    ),
  ],
)


# ---------------------------------------------------------------- L250
class CanBus(CanBusBase):
  """pt=0 / a=1 / cam=2。`offset` 被 redpanda 车型覆盖（c3l 时为 4，否则 0）。"""

  def __init__(self, CP):
    super().__init__(CP, CP.carFingerprint)
    self.pt = 0
    self.a = 1
    self.cam = 2
    _redpanda = read_dbc_file('/data/data/redpanda.txt')
    _n = 2 if _redpanda == 'c3l' else 1
    self.offset = 4 * (_n - 1)
    # offset 必须落到三条总线上。加密版在 c3l 上是 pt=4/a=5/cam=6（实测），
    # 只在 self.offset 里存着不应用，等于 c3l 车型收发全错总线。
    self.pt += self.offset
    self.a += self.offset
    self.cam += self.offset

  ECAN = property(lambda self: self.pt)
  ACAN = property(lambda self: self.a)
  CAM = property(lambda self: self.cam)


# ---------------------------------------------------------------- L275
# 原版：key_content == key_content2 才建 DBC，否则给假字典（第三处硬件锁）。
DBC = CAR.create_dbc_map()
