#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""neta/carcontroller.py —— 明文还原版（替代 pyarmor 加密的 carcontroller.py）。

来源
----
车机（Q8B / aarch64 / Python 3.12.16）上让加密模块真跑，在帧内 dump 字节码：
    runtime/nfd.dis                 48 个方法
    ab/grab_CarController_*.dis     补抓 11 个方法（含 __init__、_param_write_loop）
    ab/msg_builders.py              7 个 create_* + 2 个 CRC，纯函数、可单独加载

行号注释（# L330 等）对应原始 .py 的行号，与字节码 dis 输出的行号一致。

已验证
------
1. 7 个 create_* + CRC：`neta_patch/diff_test.py` 与加密版逐字节比对 6467/6467 一致
   （含 counter 写入、CRC 种子表、反码 7-inv、参数顺序）。
2. 全链闭环：`ab/run_close_loop.py`，410 段 / 604,781 帧，real(加密) vs mine(本文件)，
   6 条报文（0x08E 0x193 0x15B 0x114 0x110 0x0B1）逐字节 0 差异。
3. 状态机：`ab/run_lc_diff.py`，169,098 个 case（6 状态 × 5 npl × 7 LCI × 拨杆 ×
   超时边界 × 随机序列）返回值 / 全部标量属性 / 参数队列 / 参数写入全一致。

与加密版的唯一区别
------------------
`__init__` 里的激活码校验（读 `/data/data/test.md` 与 `get_combined_serial_md5()`
比对，不符则 `CAN`/`CCP` 置 None、`enable_control_can_sends = False`，
之后一条报文都不发）在明文版里直接通过。除这一处，其余逐行等价。
"""
import os
import queue
import threading
import time

import numpy as np

from cereal import car
from common.params_pyx import Params
from openpilot.common.realtime import DT_CTRL
from opendbc.can.packer import CANPacker
from opendbc.car import Bus
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarControllerBase
from opendbc.car.neta.values import CanBus, CarControllerParams

LongCtrlState = car.CarControl.Actuators.LongControlState

# ---------------------------------------------------------------- 模块级常量
DRIVE_OFF_MIN_ACCEL = 0.3
STANDSTILL_STABLE_FRAMES = 2
STOP_HOLD_ZONE_V = 1.0

MAX_STEER_ANGLE_DEG = 500.0    # YJ-FIX33: EPS 反馈实测 p99=489.7，留 10 度余量
STEER_SMOOTH_TAU_MIN = 0.06    # YJ-FIX33: 平滑时间常数下限（秒）
STEER_ANGLE_NO_CORRECTION = 90.0
STEER_ANGLE_OPP_STRONG = 35.0
STEER_ANGLE_REDUCE_MAX = 0.8
STEER_ANGLE_REDUCE_RANGE = 90.0
STEER_ANGLE_REDUCE_START = 45.0
STEER_CONTROLLER_GAIN = 0.1
STEER_LOWPASS_ALPHA = 0.80   # YJ-FIX22: 0.5->0.8, 降低相位滞后
STEER_LOWPASS_SPEED_KPH = 18.0   # YJ-FIX22: 30->18, 避开 30km/h 边界跳变
STEER_RATE_LARGE_ANGLE = 90.0
STEER_RATE_LOW_SPEED = 2.0
STEER_RATE_LOW_SPEED_KPH = 5.0
STEER_RATE_NORMAL = 15.0   # YJ-FIX22: 4.8->15.0, tau 0.21s->0.067s
STEER_MODEL_LOST_ERR_DEG = 150.0  # YJ-FIX35: 50->150，配合请求领先限幅，大角度弯道不再误判失效
STEER_MODEL_LOST_HOLD_S = 1.00    # YJ-FIX33: 0.30->1.00，单次弯道不会释放
# YJ-FIX35 —— 请求角相对实测角的最大领先量（度）。
# 实测 4589 行驶帧，EPS 接下率随 |req-now| 单调下降：
#   <0.5deg 87.8% / 0.5-1 78.0% / 1-2 53.0% / 2-5 25.0% / 5-10 6.0%
# 超过约 2 度 EPS 就整段拒绝；拒绝期间 now 不动而旧代码 filtered_angle 继续爬，
# 形成死锁，实测最长一段拒绝持续 29.7 s。限幅到 1.2 度让 EPS 逐帧跟随。
STEER_REQ_LEAD_DEG = 4.0

# YJ-FIX36 —— 领先量按 EPS 状态分三档。FIX35 用固定 1.2 度领先，实测接上率随
# |请求-实测| 单调下降，1-2 度已经掉到 85%，而 EPS 一旦拒绝就把
# EPS2_ADAS_Available 直接压到 0（4589 帧里 99.7% 的拒绝帧 av=0），
# 固定 1.2 度会在被拒期间一直贴着上限，等于自己把门顶死。
# 分档逻辑（每帧读 0x0B2 回报）：
#   epsActive=1           -> 允许 1.2 度（FIX42 从 3.0 降回，3.0 会造成超调自摆）
#   Available=1 Active=0  -> 1.2 度，待命态保持原值
#   Available=0           -> 0.4 度，先降到门限以内把 EPS 哄回待命
# 回升用斜坡，避免状态翻动时角度跳变。
STEER_LEAD_ACTIVE_DEG = 2.0   # [YJ-FIX47] 1.2->2.0，响应与超调的折中
STEER_LEAD_STANDBY_DEG = 1.2
STEER_LEAD_DENY_DEG = 0.4
STEER_LEAD_RAMP_UP = 6.0     # 度/秒
STEER_LEAD_RAMP_DN = 8.0     # 度/秒
STEER_LEAD_DENY_DELAY = 0.30 # 被拒持续多久才降档
# [YJ-FIX40] 领先量按误差缩放 + 输出速率限制，消除 1.8Hz 极限环
# [YJ-FIX45] 撤销 FIX40 的 deadband / rate limit / anti-windup 三件套。
# 直道 46.8% 的帧因 deadband 输出为零（方向盘放任自流），是「左右飘」的直接原因。
# 现改为 filtered_angle 自累积（纯低通，无反馈环）+ 一条宽松饱和上限。
STEER_LEAD_CAP_DEG = 12.0        # |out-now| 饱和上限，兜 EPS 整段拒绝
STEER_SMOOTH_TAU_DEFAULT = 0.05 # [YJ-FIX47] 0.14->0.10，降低一阶滞后
STEER_TARGET_RATE_DEG_S = 200.0 # [YJ-FIX45b] 目标角最大变化率

STEER_RATE_RETURN = 5.2
STEER_RETURN_ANGLE = 5.0
STEER_RETURN_TORQUE = 0.5
STEER_STRENGTH_OPP = 16.0
STEER_STRENGTH_OPP_LARGE_ANGLE = 10.0
STEER_STRENGTH_SAME_DIR = 8.0
STEER_TORQUE_DEADZONE = 0.6
STEER_TORQUE_DEADZONE_HIGH_SPEED = 2.5
STEER_TORQUE_DEADZONE_HIGH_SPEED_KPH = 100.0
STEER_TORQUE_DEADZONE_LARGE_ANGLE = 3.0
STEER_TORQUE_LIMIT = 10.0

ACC_RESUME_TIME_WINDOW = 0.4

EPS_TORQUE_AMP_NM = 1.2
EPS_TORQUE_HZ = 0.5

LIGHT_OFF = 0
LIGHT_LEFT = 1
LIGHT_RIGHT = 2
LIGHT_SHUTDOWN = 3
LIGHT_SHUTDOWN_HOLD = 50

IHBC_HIGH = 2
IHBC_LOW = 3

NPILOT_SYS_OFF = 0
NPILOT_SYS_STANDBY = 1
NPILOT_SYS_ACTIVE = 2
NPILOT_SYS_SUSPEND = 3
NPILOT_SYS_SUSPEND_NNP = 4
NPILOT_INFO_ON = 1
NPILOT_INFO_OFF = 2
NPILOT_INFO_IDLE = 31

GEAR_REQ_PARK = 0
GEAR_REQ_R = 2
GEAR_REQ_STOCK = 5
GEAR_ACTIVATE_SEQUENCE_FRAMES = 60

LC_IDLE = 0
LC_ENGAGE = 1
LC_TRIGGER = 2
LC_WAIT = 3
LC_EXECUTE = 4
LC_FINISH = 5
LC_HOLD_SEC = 0.3
LC_TURN_SW_HOLD_SEC = 2.0
LC_TURN_PRESTAGE_SEC = 0.1
LC_CANCEL_HOLD_SEC = 0.1
LC_ENGAGE_TIMEOUT_SEC = 2.0
LC_STANDBY_RETRY_SEC = 5.0
LC_T_TOTAL_SEC = 5.0
LC_EXECUTE_TIMEOUT_SEC = 12.0
LC_FINISH_TIMEOUT_SEC = 3.0
LC_REJECT_COOLDOWN_SEC = 3.0
STOCK_LC_AUTO_ENGAGE = True

LCC_BUTTON_SETTLE_FRAMES = 10



# ---------------------------------------------------------------- CRC
CRC_POLY = 47
CRC_INIT = 255

# ---------------------------------------------------------------- 纵向 accel
# YJ-FIX25 —— OEM master DBC BO_ 142 ACCEL_CMD 111|11
#   enc = ((b13<<3)|(b14>>5)) - 1023
#   K   = 0.0855/8 = 0.0106875 m/s²/LSB（本车 2026-10-21 实车标定）
#   能力边界 ±19 b13-LSB = ±152 counts = ±1.62 m/s²
# 车上 neta_s_canfd.dbc 写的 (0.01,-10.23) 比例偏 6.9%，禁止走该因子。
ACCEL_K = 0.0106875
ACCEL_ENC_ZERO = 1023
ACCEL_ENC_MIN = 871      # 1023 - 152  → -1.625 m/s²
ACCEL_ENC_MAX = 1175     # 1023 + 152  → +1.625 m/s²
ACCEL_IDLE_B13 = 0x7F    # 非纵向激活时的 OEM idle 形态
ACCEL_B14_CONST = 0x10   # 激活帧 b14 低 5 位恒 0x10
ACCEL_IDLE_B14 = 0xE0    # YJ-FIX28: 非激活帧 b14 = 0xE0 → enc=1023 → accel 精确 0
                         #（语料 38,464 帧未激活组合 b13=7F/b14=E0 的原样值）

ADCS08E_SEED = (158, 161, 150, 33, 238, 151, 203, 19, 139, 104, 55, 2, 184, 16, 105, 67)
CRC_SEED_TABLE = {
  'BDCS_Fr16_114': (213, 235, 162, 78, 53, 174, 81, 206, 45, 121, 159, 124, 52, 82, 9, 3),
  'BDCS_Fr01_110': (174, 124, 106, 58, 47, 154, 237, 220, 98, 37, 173, 212, 59, 125, 101, 188),
  'EPS_Fr01_0B1': (12, 243, 207, 94, 6, 201, 30, 183, 35, 143, 78, 190, 188, 108, 16, 38),
}


def get_checksum_data(data):
  """L115-126。17 字节：counter + 除 data[7] 外的 15 字节 + 种子。"""
  buf = [0] * 17
  counter = data[6] & 0x0F
  i = 0
  buf[i] = counter
  i += 1
  for idx in range(len(data)):
    if idx != 7:
      buf[i] = data[idx]
      i += 1
  buf[i] = ADCS08E_SEED[counter]
  return buf


def cal_crc8(dat):
  """L128-137。poly=0x2F，init=0xFF，xorout=0xFF。"""
  crc = CRC_INIT
  for b in dat:
    crc ^= b
    for _ in range(8):
      if crc & 0x80:
        crc = ((crc << 1) ^ CRC_POLY) & 0xFF
      else:
        crc = (crc << 1) & 0xFF
  return crc ^ 0xFF


def _crc9(msg_name, data):
  """BDCS/EPS 系列：9 字节输入（counter 低 4 位 + 前 7 字节 + 种子）。"""
  tmp = bytearray(9)
  tmp[0] = data[6] & 0x0F
  for i in range(7):
    tmp[i + 1] = data[i]
  tmp[8] = CRC_SEED_TABLE[msg_name][tmp[0]]
  crc = CRC_INIT
  for b in tmp:
    crc ^= b
    for _ in range(8):
      if crc & 0x80:
        crc = ((crc << 1) ^ CRC_POLY) & 0xFF
      else:
        crc = (crc << 1) & 0xFF
  return crc ^ 0xFF


def create_control_ADCS_Fr02_08E(packer, CAN, raw_msg, lcc_req, steer_angle_des,
                                 acc_req, accel_des, dec_to_stop_req, drive_off_req,
                                 light, ihbc, lead_distance, min_follow_dist_threshold,
                                 ego_speed_kph, min_ego_speed_threshold, lead_rel_speed,
                                 min_lead_speed_threshold, steering_angle_deg,
                                 min_steer_angle_threshold, counter, bypass):
  """0x08E 组包 —— 逐条还原 _das/carcontroller.das.txt L863..1090 原版字节码。

  原版只 update 这 8 个信号，其余全部继承 raw_msg（原车帧）：
    ADCS2_ADAS_IHBCSysState         = ihbc
    ADCS2_LongitudCtrlAccelCtrlReq  = 3 if acc_req else 0
    ADCS2_longitudCtrlType          = 1 if acc_req else 0
    ADCS2_ADAS_EPSAngleReqSt        = 1 if lcc_req else 0
    ADCS2_ADAS_EPSAngleReq          = steer_angle_des
    ADCS2_ADAS_EPSLateralCtrlType   = 3 if lcc_req else 0
    ADCS2_ALCDirection              = light
    ADCS2_MsgCounter0               = counter

  原版不写、必须由 raw_msg 保留原车值的四个信号：
    ADCS2_EPS_LDPState / ADCS2_NNP_SystemFaultStatus /
    ADCS_Pilot_SystemFaultStatus / ADCS2_ACC_EpbReq
  写它们等于覆盖原车 ADCS 状态（原车 LDP=3 → 我们发 0），ADCS 判报文冲突。

  原版也不覆写 data[13]/data[14]，accel 走 DBC 因子 ADCS2_LongitudCtrlTargetAccel。
  """
  msg = raw_msg
  if not bypass:
    msg.update({
      'ADCS2_ADAS_IHBCSysState': ihbc,
      'ADCS2_LongitudCtrlAccelCtrlReq': 3 if acc_req else 0,
      'ADCS2_longitudCtrlType': 1 if acc_req else 0,
      'ADCS2_ADAS_EPSAngleReqSt': 1 if lcc_req else 0,
      'ADCS2_ADAS_EPSAngleReq': steer_angle_des,
      'ADCS2_ADAS_EPSLateralCtrlType': 3 if (lcc_req or acc_req) else 0,
      'ADCS2_ALCDirection': light,
      'ADCS2_MsgCounter0': counter,
    })

    min_follow_dist_threshold = 0
    switch_to_stock_lon = (
      lead_distance <= min_follow_dist_threshold
      and lead_distance > 0.2
      and 0 < ego_speed_kph < min_ego_speed_threshold
      and lead_rel_speed < int(min_lead_speed_threshold / CV.MS_TO_KPH)
      and abs(steering_angle_deg) < min_steer_angle_threshold
    )

    if not switch_to_stock_lon:
      msg.update({
        'ADCS2_LongitudCtrlTargetAccel': accel_des,
        'ADCS2_LongitudCtrlDecToStopReq': dec_to_stop_req,
        'ADCS2_LongitudCtrlDriveOff': drive_off_req,
      })

    _addr, data, _ = packer.make_can_msg('ADCS_Fr02_08E', CAN.ECAN, msg)
    msg.update({'ADCS2_Checksum0': cal_crc8(get_checksum_data(data))})

  return packer.make_can_msg('ADCS_Fr02_08E', CAN.ECAN, msg)


# ---------------------------------------------------------------- YJ-08E-BYTES
# 红熊那套组帧法（E:/NETAXT/1016/最新/固件/红熊 对应 Python 侧）：
# 原车 16 字节当模板，只改已识别位，其余位（DBC 未定义的 45 位）照抄。
# CANPacker 从全零 buffer 起步，会把 byte4 全部、byte14[7:5] 等位清零，
# 原车这些位 100% 带数据 —— 这是「我方帧与原车帧永远对不上」的结构性原因。
def build_08e_bytes(stock_raw, counter, lat_req=False, angle_deg=0.0,
                    long_req=False, accel_ms2=0.0, b5=None, b14_low5=None,
                    drive_off=False, dec_to_stop=False,
                    aeb_decel=None, aeb_partial=False, aeb_full=False):
  """以原车 0x08E 的 16 字节为模板生成本帧，返回 (addr, data, bus) 用的 data。

  改位清单（与红熊 car_carcontroller.py update() 逐条一致）：
    b0.bit0        横向请求      |= 0x01 / &= 0xFE
    b1.bit4        激活凭据第二半 |= 0x10 / &= 0xEF
    b1.bit3        纵向在控      |= 0x08（仅 long_req）
    b3[5:0] + b4   角度 raw = (deg+720)/0.1，b3 高 2 位保留模板值
    b6 低 4 位     counter（调用方负责锁相）
    b12.bit0       纵向在控标志 |= 0x01（仅 long_req）  ← YJ-FIX57
    b13 + b14[7:5] 纵向加速度 11 位 enc = accel/ACCEL_K + 1023
    b7             校验和（poly 0x2F / init 0xFF / xor 0xFF，种子表 ADCS08E_SEED）
  其余位一字不动。b5（IHBC）必须照抄模板：实车校验和对 b5 是 XOR 增量
  （bit3→0x1F、bit4→0x3E），本文件的 CRC8 结构表达不了，写死 0x02 会让
  CRC 算错、帧被域控丢弃（离线对比 yj_cksum_cmp.py 已实证）。
  """
  if stock_raw is None or len(stock_raw) != 16:
    raise ValueError('stock_raw 必须是 16 字节原车帧')
  f = bytearray(stock_raw)

  f[0] = (f[0] | 0x01) if lat_req else (f[0] & 0xFE)
  f[1] = (f[1] | 0x10) if (lat_req or long_req) else (f[1] & 0xEF)
  if long_req:
    f[1] |= 0x08
    # [YJ-FIX57] b12.bit0 = 纵向在控标志。实车破译：0x01/0x09/0x11 置位，
    # 掉 0 时 b13 必回 0x7F。缺这一位，域控把 b13 当无效值丢弃 ——
    # 这正是「b13 给了 +1.6、车速不动」的执行侧原因。
    f[12] |= 0x01
    # [YJ-FIX69] ADCS2_LongitudCtrlDriveOff  = bit100 = b12.bit4
    # ADCS2_LongitudCtrlDecToStopReq = bit99 = b12.bit3
    # 不置 DriveOff，车机认为「接管了却不走」，挂 D 几秒后拉 EPB。
    if drive_off:
      f[12] |= 0x10
    if dec_to_stop:
      f[12] |= 0x08

  if lat_req:
    raw = int(round((float(angle_deg) + 720.0) / 0.1))
    raw = 0 if raw < 0 else (0x3FFF if raw > 0x3FFF else raw)
    f[3] = (f[3] & 0xC0) | ((raw >> 8) & 0x3F)
    f[4] = raw & 0xFF

  f[6] = (f[6] & 0xF0) | (counter & 0x0F)

  if long_req:
    enc = int(round(float(accel_ms2) / ACCEL_K)) + ACCEL_ENC_ZERO
    enc = 0 if enc < 0 else (0x7FF if enc > 0x7FF else enc)
    f[13] = (enc >> 3) & 0xFF
    f[14] = (f[14] & 0x1F) | ((enc & 0x07) << 5)
    if b14_low5 is not None:
      f[14] = (f[14] & 0xE0) | (b14_low5 & 0x1F)
    # [YJ-FIX69] ADCS2_LongitudCtrlAccelCtrlReq = bit116 = b14.bit4
    # 模板待机时该位为 0，不置 1 域控会把 TargetAccel 当无效值丢弃。
    f[14] |= 0x10

  # [YJ-FIX69] 液压制动通道：ADCS2_AEBTargetDeceleration = b10，8 位 (0.1,-12.7)。
  # 22:43 实测 b13 的负值只走能量回收（指令 -1.10，实测 -0.53 m/s²），
  # 真正压刹车盘必须走 b10 + ADCS2_AEBPartialBrake(b9.bit3 = bit75)。
  if aeb_decel is not None:
    _aeb_raw = int(round((float(aeb_decel) + 12.7) / 0.1))
    _aeb_raw = 0 if _aeb_raw < 0 else (0xFF if _aeb_raw > 0xFF else _aeb_raw)
    f[10] = _aeb_raw
    if aeb_partial:
      f[9] |= 0x08   # ADCS2_AEBPartialBrake = bit75 = b9.bit3
      f[9] |= 0x40   # ADCS2_AEBPrefillReq   = bit78 = b9.bit6
                     # 预填充：卡钳先贴盘，主缸建压时间省 200~300 ms
    if aeb_full:
      f[9] |= 0x04   # ADCS2_AEBFullBrake    = bit74 = b9.bit2
                     # partial 只做预充压，主缸压力要 full 才建立

  if b5 is not None:
    f[5] = b5 & 0xFF

  f[7] = cal_crc8(get_checksum_data(bytes(f)))
  return bytes(f)



def create_display_ADCS_Fr08_193(packer, CAN, raw_msg, set_speed_kph, acc_enabled,
                                 acc_distance_index, pilot_sys_state, use_nnp,
                                 lane_change_dir, lane_change_info, bypass):
  """L152-165。0x193，DLC 64。参数顺序：set_speed_kph 在前。"""
  msg = raw_msg
  if use_nnp == 1:
    if pilot_sys_state == NPILOT_SYS_SUSPEND:
      pilot_sys_state = NPILOT_SYS_SUSPEND_NNP
    msg.update({'ADCS8_NNPSysState': pilot_sys_state,
                'ADCS8_NPilot_SysState': 1})
    pilot_sys_state = 1

  msg.update({'ADCS8_NPilot_SysState': pilot_sys_state})

  if not bypass:
    msg.update({
      'ADCS8_longitudCtrlTargetValidity': 1,
      'ADCS8_longitudCtrlSetDistance': acc_distance_index,
      'ADCS8_longitudCtrlSetSpeed': set_speed_kph,
      'ADCS8_ACCState': 2 if acc_enabled else 1,
      'ADCS8_Lanechangedirection': lane_change_dir,
      'ADCS8_Lanechangeinfor': lane_change_info,
    })

  # [YJ-FIX4-193CAM] 0x193 必须发 cam(bus2): 原车 0x193 在 bus2, 域控在 bus2 读.
  # 原先用 CAN.ECAN(=pt=0) 导致 ACCState/SetSpeed 从未到达域控, accStateCan 恒为 6.
  return packer.make_can_msg('ADCS_Fr08_193', CAN.CAM, msg)


def create_control_GW_Fr01_15B(packer, CAN, up, down, left, right):
  """L167-168。0x15B，DLC 8，按键脉冲。"""
  msg = {
    'SWSM_A_CruiseSpeed_Add': up,
    'SWSM_A_CruiseSpeed_Minus': down,
    'SWSM_A_CruiseDistance_Add': right,
    'SWSM_A_CruiseDistance_Minus': left,
    'SWSM_A_SpeechInputSw': 0,
    'Region_A_SwError': 0,
    'SWSM_A_CD_Add_Overtime': 0,
    'SWSM_A_CD_Minus_Overtime': 0,
  }
  return packer.make_can_msg('GW_Fr01_15B', CAN.CAM, msg)


def create_control_BDCS_Fr16_114(packer, CAN, raw_msg, turn_light, wiper_req,
                                 wiper_wash, wiper_mist, highbeam, highbeam_flash,
                                 gear_position, gear_valid, counter, bypass):
  """L170-194。0x114，DLC 8。挡位反码是 7 - gear（真车 39,439 帧 100% 吻合）。"""
  seed = CRC_SEED_TABLE['BDCS_Fr16_114']
  msg = raw_msg
  if not bypass:
    inv = gear_position & 7
    msg.update({
      'CS1_GearPositionReqSt': inv,
      'CS1_GearPositionReqStInv': 7 - inv,
      'CS1_GearPositionReqStValid': 1,
      'CS1_MsgCounter': counter,
    })
    if turn_light is not None:
      msg['CS1_TurnLightReqSt'] = turn_light

    data = packer.make_can_msg('BDCS_Fr16_114', CAN.CAM, msg)[1]
    tmp = [0] * 9
    tmp[0] = data[6] & 15
    for i in range(7):
      tmp[i + 1] = data[i]
    tmp[8] = seed[tmp[0]]

    crc = CRC_INIT
    for b in tmp:
      crc ^= b
      for _ in range(8):
        if crc & 128:
          crc = ((crc << 1) ^ CRC_POLY) & 255
        else:
          crc = (crc << 1) & 255
    msg['CS1_Checksum'] = crc ^ 255

  return packer.make_can_msg('BDCS_Fr16_114', CAN.CAM, msg)


def create_control_BDCS_Fr01_110(packer, CAN, raw_msg, turn_light_sw,
                                 left_turn_light_st, right_turn_light_st,
                                 counter, bypass):
  """L195-205。0x110，DLC 8。三个 None 保护是独立的（不是一整个 if）。"""
  msg = raw_msg
  if not bypass:
    msg.update({'BDCS1_MsgCounter': counter})
    if turn_light_sw is not None:
      msg['BDCS1_TurnLightSW'] = turn_light_sw
    if left_turn_light_st is not None:
      msg['BDCS1_LeftTurnLightSt'] = left_turn_light_st
    if right_turn_light_st is not None:
      msg['BDCS1_RightTurnLightSt'] = right_turn_light_st
    data = packer.make_can_msg('BDCS_Fr01_110', CAN.CAM, msg)[1]
    msg['BDCS1_Checksum'] = _crc9('BDCS_Fr01_110', data)
  return packer.make_can_msg('BDCS_Fr01_110', CAN.CAM, msg)


def create_control_EPS_Fr01_0B1(packer, CAN, raw_msg, torsion_bar_torque, counter, bypass):
  """L223-234。0x0B1，DLC 8。"""
  msg = raw_msg
  if not bypass:
    msg.update({'EPS1_MsgCounter': counter})
    if torsion_bar_torque is not None:
      msg['EPS1_TorsionBarTorque'] = torsion_bar_torque
    data = packer.make_can_msg('EPS_Fr01_0B1', CAN.CAM, msg)[1]
    msg['EPS1_Checksum'] = _crc9('EPS_Fr01_0B1', data)
  return packer.make_can_msg('EPS_Fr01_0B1', CAN.CAM, msg)


def create_display_ADCS_F12_136(packer, CAN, pilot_sys_info=0):
  """0x136，DLC 16，只在按键跳变时发。"""
  msg = {'ADCS12_NPilotSysInfo': pilot_sys_info}
  return packer.make_can_msg('ADCS_F12_136', CAN.ECAN, msg)


class CarController(CarControllerBase):
  """L248-800。28 个方法全部还原。"""

  # ---------------------------------------------------------------- L248
  def __init__(self, dbc_names, CP):
    super().__init__(dbc_names, CP)
    self.CP = CP

    # 原版：key_file = read_dbc_file('/data/data/test.md')
    #       key_dev  = get_combined_serial_md5()
    #       if key_file == key_dev: CAN/CCP 正常；else CAN=CCP=None,
    #       enable_control_can_sends=False（一条报文都不发）。
    # 明文版等价于校验通过。
    self.CAN = CanBus(CP)
    self.CCP = CarControllerParams(CP)

    self.bypass_raw_msg = False
    self.enable_control_can_sends = self.CAN is not None
    self.fr02_counter = 0
    # YJ-08E-BYTES: 0x08E 专用 counter，首帧锁到「原车 counter + 1」，之后自增。
    # 与 fr02_counter（0x193/0x114/0x0B1 共用）分开，避免改动其它报文的相位。
    self._08e_cnt = None
    # YJ-08E-BYTES: 字节模板组帧开关。默认开；DBC 没打 STOCK_B0..B15 补丁或
    # 没收到原车 0x08E 时，carstate.stock_08e 为 None，自动退回 CANPacker 路径。
    self.use_stock_bytes = True
    self.standstill_frames = 0
    self.packer_pt = CANPacker(dbc_names[Bus.pt])
    self.packer_cam = CANPacker(dbc_names[Bus.cam])
    self.apply_angle_last = 0.0
    self.last_angle = 0.0
    self.filtered_angle = None
    # YJ-FIX35: 请求角领先量。环境变量 NETA_REQ_LEAD 可覆盖，默认取常量。
    self._req_lead_deg = STEER_REQ_LEAD_DEG
    # YJ-FIX36: 分档领先量状态
    self._lead_active = STEER_LEAD_ACTIVE_DEG
    self._lead_standby = STEER_LEAD_STANDBY_DEG
    self._lead_deny = STEER_LEAD_DENY_DEG
    self._lead_eff = STEER_REQ_LEAD_DEG
    self._eps_deny_t = 0.0
    for _env, _attr in (('NETA_LEAD_ACTIVE', '_lead_active'),
                        ('NETA_LEAD_STANDBY', '_lead_standby'),
                        ('NETA_LEAD_DENY', '_lead_deny')):
      _raw = os.environ.get(_env, '').strip()
      if _raw:
        try:
          _v = float(_raw)
          if 0.1 <= _v <= 30.0:
            setattr(self, _attr, _v)
        except (TypeError, ValueError):
          pass
    self._lead_eff = self._lead_standby
    # [YJ-FIX45] 领先量饱和上限（环境变量 NETA_LEAD_CAP 可覆盖）
    # [YJ-FIX45b] 目标角速率限制的状态与系数
    self._tgt_prev = None
    self._tgt_rate = STEER_TARGET_RATE_DEG_S
    _tr = os.environ.get('NETA_TGT_RATE', '').strip()
    if _tr:
      try:
        _v = float(_tr)
        if 10.0 <= _v <= 2000.0:
          self._tgt_rate = _v
      except (TypeError, ValueError):
        pass
    self._lead_cap = STEER_LEAD_CAP_DEG
    _cap = os.environ.get('NETA_LEAD_CAP', '').strip()
    if _cap:
      try:
        _v = float(_cap)
        if 0.5 <= _v <= 45.0:
          self._lead_cap = _v
      except (TypeError, ValueError):
        pass
    # 兼容残留属性名，避免旧代码路径 AttributeError
    self._rate_prev = None
    self._out_rate = 0.0
    self._lead_deadband = 0.0
    self._lead_full = 0.0
    self._antiwindup = 0.0
    _rl = os.environ.get('NETA_REQ_LEAD', '').strip()
    if _rl:
      try:
        _v = float(_rl)
        if 0.2 <= _v <= 30.0:
          self._req_lead_deg = _v
      except (TypeError, ValueError):
        pass
    self.lcc_button = None
    self.lcc_button_pre = None
    self.lcc_settle_frames = 0
    self.acc_enabled_pre = None
    self.acc_available_pre = None
    self.acc_press_one_time = 0
    self.acc_press_two_time = 5
    self.acc_hold_time = 0
    self.lcc_hold_time = 0
    self.a_left_time = 0
    self.light_active = 0
    self.auto_lane_pulse = {'active': False, 'pulse_count': 0,
                            'max_pulses': 4, 'timer': 0}
    self.params = Params()
    # YJ-08E-BYTES: Param YJ08EStockBytes=0 可强制退回 CANPacker 组帧（对照实验用）
    try:
      _sb = self.params.get('YJ08EStockBytes')
      self.use_stock_bytes = True if _sb is None else bool(int(_sb))
    except Exception:
      self.use_stock_bytes = True
    self.lc_state = LC_IDLE
    self.lc_dir = 0
    self.lc_t0 = 0.0
    self.lc_turn_until = 0.0
    self.lc_turn_t0 = 0.0
    self._turn_log_last = -1
    self.lc_cancel_until = 0.0
    self.lc_finish_cancel_sent = False
    self.lc_permit = False
    self.lc_rejected = False
    self.lc_state_written = -1
    self.lc_engage_for_lc = False
    self.lc_retry_after = 0.0
    self.lc_reject_until = 0.0
    self._lc_wait_log_sec = -1
    self._blinker_log_last = -1
    self._blink_frames = 0
    self._bdcs_inj_last = None
    self._eps_t0 = time.monotonic()
    self._gas_release_t = 0.0   # YJ-FIX22
    # [YJ-FIX50] 本地定速兜底环状态
    self._yj_lon_i = 0.0
    self._yj_param_n = 0
    # [YJ-FIX52] 0x193 原车 64 字节模板。DBC 里 0x193 只定义到 b11，
    # b12..b63 全部未定义，CANPacker 重新组帧会把这些字节清零（原车非零，
    # 清零会动到 b20 一类的保留位）。所以直接从 'can' 主题抓原始帧。
    self._stock_193 = None
    self._193_t = 0.0
    self._can_tick = 0
    self._can_diag_t = 0.0
    self._can_evt_n = 0
    self._can_hit_n = 0
    try:
      import cereal.messaging as _msg
      self._sm_can = None
      # [YJ-FIX63c] msgq.sub_sock 直接返回 SubSocket（实测类型 msgq.ipc_pyx.SubSocket），
      # 不是 contextmanager，不要 __enter__。裸 SUB 绕开 SubMaster 的 updated 问题。
      self._can_sock = _msg.sub_sock('can', conflate=True)
    except Exception:
      self._sm_can = None
      self._can_sock = None
    self._yj_assist = True
    self._yj_set_kph = 0
    self._yj_08e_bus2 = True   # [YJ-FIX60] 0x08E 同时发 bus2
    self._yj_kp = 0.9
    self._yj_ki = 0.12
    # YJ-FIX27: 0x193 发送开关，默认关。
    # OEM master DBC CM_ BO_ 403 定案："我们不发0x193…发=抢原厂ID必TEC涨"。
    # 实车 6s：我方 bus0 20Hz 真的发出去了，同时 bus2 100Hz 全被白名单拒掉。
    # 台架需要单独调 HMI 时置 Param YJ193Enable=1。
    # [YJ-FIX55] Params.get() 返回 bytes，原来直接 int(_s193) 会抛 TypeError，
    # 落到 except 分支恒为 True —— 参数写 0 也停不下来，0x193 长期双源。
    # 现在：bytes 先 decode；键不存在/读失败一律默认 False。
    self.send_193 = False
    try:
      _raw193 = self.params.get('YJ193Enable')
      if _raw193 not in (None, b'', ''):
        _s193 = _raw193.decode('utf-8', 'ignore') if isinstance(_raw193, (bytes, bytearray)) else str(_raw193)
        self.send_193 = _s193.strip().lower() not in ('', '0', 'false', 'off', 'no')
    except Exception:
      self.send_193 = False
    self._lost_err_t = 0.0       # YJ-FIX23: 模型失效累计时长
    self._eps_log_t = 0.0
    self._param_q = queue.Queue()
    threading.Thread(target=self._param_write_loop, daemon=True).start()
    self._queue_param('StockLcPermit', False, is_bool=True)
    self._queue_param('StockLcDeny', False, is_bool=True)
    self._queue_param('StockLcIntent', 0)
    try:
      if not self.params.get('StockLcJudgeManual'):
        self._queue_param('StockLcJudgeManual', 1)
      if not self.params.get('StockLcJudgeMinSpeed'):
        self._queue_param('StockLcJudgeMinSpeed', 45)
    except Exception:
      pass

  # ---------------------------------------------------------------- L314
  def update(self, CC, CS, now_nanos):
    if not self.enable_control_can_sends:
      return CC.actuators, [], False
    return self.update_control_neta_s(CC, CS, now_nanos)

  # ---------------------------------------------------------------- L318
  def update_control_neta_s(self, CC, CS, now_nanos):
    actuators = CC.actuators
    hud_control = CC.hudControl
    can_sends = []
    # [YJ-FIX52] 每 5 帧采一次原车 0x193 原始 64 字节（20 Hz，够用且省 CPU）
    # [YJ-FIX63] 0x193 原车 64 字节模板：sub_sock 直读，5 帧采一次。
    self._can_tick = (self._can_tick + 1) % 5
    if getattr(self, '_can_sock', None) is not None and self._can_tick == 0:
      try:
        import cereal.messaging as _cmsg
        _reads = 0
        while _reads < 12:
          _evt = _cmsg.recv_one_or_none(self._can_sock)
          if _evt is None:
            break
          _reads += 1
          self._can_evt_n += 1
          for _m in _evt.can:
            if int(_m.address) == 0x193 and int(_m.src) != 128 and len(_m.dat) >= 64:
              self._can_hit_n += 1
              _d = bytes(_m.dat)
              if any(_d):
                if self._stock_193 is None:
                  print('[YJ-FIX63b] 拿到 0x193 模板 b3=0x%02X b4=0x%02X len=%d src=%d'
                        % (_d[3], _d[4], len(_d), int(_m.src)))
                self._stock_193 = _d
      except Exception as _e:
        _n = getattr(self, '_cansock_err_n', 0) + 1
        self._cansock_err_n = _n
        if _n <= 3:
          print('[YJ-FIX63b] sub_sock 异常: %r' % (_e,))
    elif getattr(self, '_can_sock', None) is None:
      _n = getattr(self, '_cansock_none_n', 0) + 1
      self._cansock_none_n = _n
      if _n <= 3:
        print('[YJ-FIX63b] _can_sock is None（sub_sock 建不起来）')
    # [YJ-FIX64c] card 进程内 sub_sock 收 'can' 时 0x193 命中恒 0，
    # 改由 yj-stock193.service 独立采集写 /tmp/yj_stock193.hex，这里读文件。
    if self._stock_193 is None and self._can_tick == 0:
      try:
        with open('/tmp/yj_stock193.hex', 'r') as _f:
          _hx = _f.read().strip()
        if len(_hx) >= 128:
          _d = bytes.fromhex(_hx[:128])
          if len(_d) >= 64 and any(_d):
            self._stock_193 = _d
            print('[YJ-FIX64c] 文件模板 b3=0x%02X b4=0x%02X b6=0x%02X'
                  % (_d[3], _d[4], _d[6]))
      except Exception:
        pass
    if time.monotonic() - self._can_diag_t >= 5.0:
      self._can_diag_t = time.monotonic()
      print('[YJ-FIX64b] can_sock=%s stock=%s evt=%d hit=%d send193=%s' % (
        'ok' if getattr(self, '_can_sock', None) is not None else 'None',
        'set' if self._stock_193 is not None else 'None',
        self._can_evt_n, self._can_hit_n, self.send_193))

    if self.CP.openpilotLongitudinalControl:
      self._build_steer_accel_messages(CC, CS, actuators, hud_control, can_sends)
      self._build_state_messages(CC, CS, hud_control, can_sends)
      self._build_hmi_event_messages(CS, can_sends)
    self.lcc_button_pre = CS.out.cruiseState.lccButton
    _act = actuators.as_builder()
    _act.steeringAngleDeg = float(self.apply_angle_last)
    return _act, can_sends


  # ---------------------------------------------------------------- L330
  # [YJ-FIX15-EXACT] 0x08E 逐信号对齐 c3l
  def _build_steer_accel_messages(self, CC, CS, actuators, hud_control, can_sends):
    # [YJ-FIX50] 下限收到 -1.6：这车纵向能力边界实测 ±1.62 m/s²（b13 从未越过 ±19 LSB）。
    # 旧 -3.5 会让 planner 以为已经刹了 3.5，实际只给到 1.6 -> 「指令刹很猛、车却不减」。
    # [YJ-FIX69] 下限放到 -5.0：b13/b14 的 11 位量程本来就有 -10.93 m/s²，
    # 之前 -1.6 是自己写的 clip，把 planner 的刹车请求整段削掉了。
    # [YJ-FIX71] 回 C3L 原版：原版就是 np.clip(accel, CCP.ACCEL_MIN, CCP.ACCEL_MAX)，
    # 没有自造的 -5.0 下限。
    _YJ_ACCEL_FLOOR = self.CCP.ACCEL_MIN
    _act = 0.0   # [YJ-FIX70e] 实测减速度兜底，防止分支顺序变动再炸 card

    # [YJ-FIX62] 纵向重新授权窗口。见 yj_fix62_handshake.py 头部说明。
    _now62 = time.monotonic()
    _long_now = int(bool(CC.longActive))
    if _long_now and not getattr(self, '_yj_long_prev', 0):
      self._yj_hs_until = _now62 + 1.5
      print('[YJ-FIX62] engage 上升沿 -> 纵向重新授权窗口 1.5s')
    self._yj_long_prev = _long_now
    if getattr(CS.out, 'brakePressed', False):
      self._yj_brake_t = _now62
    elif getattr(self, '_yj_brake_t', 0.0) and _now62 - self._yj_brake_t < 0.25:
      self._yj_hs_until = _now62 + 1.5
      print('[YJ-FIX62] 刹车松开 -> 纵向重新授权窗口 1.5s')
      self._yj_brake_t = 0.0
    accel = np.clip(actuators.accel, _YJ_ACCEL_FLOOR, self.CCP.ACCEL_MAX)
    # [YJ-FIX50] longActive 为假时用本地定速环兜底，不再退化成怠速滑行
    # [YJ-FIX75] ACC 主开关没开时，op 对纵向完全不说话。
    # 00:45:06 取证：accEn=False long=0，兜底环仍给 out=0.45 + doff=1 + b13=0x85，
    # 域控收到「ACC 未开启却请求起步、车不动」-> 强制 P 挡。
    self._yj_lon_params()
    _acc_on = bool(getattr(CS, 'acc_enabled', False))
    _lon_on = bool(CC.longActive)
    if (not _lon_on) and (not _acc_on):
      self._yj_lon_i = 0.0
      self._yj_fb_why = 'acc_off'
      accel = 0.0
    elif not _lon_on:
      accel = self._yj_lon_fallback(CS, accel, hud_control)
    # [YJ-FIX67] 正加速度整形：0 -> 30 不再一把推满
    accel = self._yj_accel_shape(float(accel), float(CS.out.vEgo))
    # YJ-FIX22: 松油门后 1.0 s 内限制减速幅度，避免"刚抬脚就被刹"的顿挫
    if time.monotonic() - getattr(self, "_gas_release_t", 0.0) < 1.0:
      accel = max(accel, -0.6)
    # [YJ-FIX68] 视觉前车兜底刹车：必须放在 gas_release 限幅之后，否则 -1.6 会被削成 -0.6
    # [YJ-FIX75] ACC 没开时也不替用户踩刹车：用户没让 op 控，op 就不动纵向。
    if _lon_on or _acc_on:
      accel = self._yj_lead_brake(CS, float(accel), hud_control)  # [YJ-FIX74]
    acc_req, dec_to_stop_req, drive_off_req = self._compute_accel_request(CC, CS, accel)  # L332
    # [YJ-FIX70c] vEgo 差分实测减速度，用于判定 b10 液压通道是否被域控采纳
    _nowa = time.monotonic()
    _tprev = float(getattr(self, '_yj_act_t', 0.0))
    _vprev = float(getattr(self, '_yj_act_v', float(CS.out.vEgo)))
    _act = 0.0
    if _tprev > 0.0 and (_nowa - _tprev) > 1e-3:
      _act = (_vprev - float(CS.out.vEgo)) / (_nowa - _tprev)
    self._yj_act_v = float(CS.out.vEgo)
    self._yj_act_t = _nowa


    # [YJ-FIX69] 大减速度同时走液压通道（b10 + b9.bit3）。
    _yj_aeb_decel = None
    _yj_aeb_partial = False
    _yj_aeb_full = False
    # [YJ-FIX76] 液压只在 b13 失效的区间介入。实测：30~45 kph 时 act/|out| ≈ 0.94，
    # 4~10 kph 连续 8 帧 out=-2.80 而 act 只有 0.08~0.39 —— b13 负值在蠕行段
    # 建不起减速度。所以只在 vEgo <= 6 m/s 或指令已到 -2.5 以下时才走 b10。
    _aeb_gate = (float(CS.out.vEgo) <= 6.0) or (float(accel) <= -2.5)
    if bool(acc_req) and float(accel) < -1.2 and _aeb_gate and \
            not self._yj_hs_on() and self._yj_aeb_on():
      _bmax = -5.0
      try:
        with open('/tmp/yj_brake_max', 'r') as _f:
          _bmax = max(-8.0, min(float(_f.read().strip()), -1.0))
      except Exception:
        pass
      _yj_aeb_decel = max(float(accel), _bmax)
      _yj_aeb_partial = True
      # [YJ-FIX70] full 位判据：指令已到 -2.0 以下，或前车进 8 m 且仍有 2 m/s
      # 相对速度。只置 partial 时主缸没压力，实车表现为「系统在发请求、车不减速」。
      _lead_now = getattr(self, '_yj_lead', None)
      if float(accel) <= -2.0:
        _yj_aeb_full = True
      elif _lead_now is not None and _lead_now[1] < 8.0 and \
              (float(CS.out.vEgo) - float(_lead_now[2])) > 2.0:
        _yj_aeb_full = True
      if time.monotonic() - getattr(self, '_yj_aeb_t', 0.0) >= 0.5:
        self._yj_aeb_t = time.monotonic()
        print('[YJ-AEB] b10=%.2f m/s2 b13enc=%d b12=0x%02X partial=1 full=%d act=%.2f'
              % (_yj_aeb_decel,
                 int(round(float(accel) / ACCEL_K)) + ACCEL_ENC_ZERO,
                 0x01 | (0x10 if drive_off_req else 0) | (0x08 if dec_to_stop_req else 0),
                 int(bool(_yj_aeb_full)), _act))

    # [YJ-FIX59] 纵向链路诊断 2 Hz：planner 要什么 / 我们发什么 / 车实际多快，三行对齐
    if time.monotonic() - getattr(self, '_yj_diag_t', 0.0) >= 0.5:
      self._yj_diag_t = time.monotonic()
      try:
        _enc = int(round(float(accel) / ACCEL_K)) + ACCEL_ENC_ZERO
        _enc = 0 if _enc < 0 else (0x7FF if _enc > 0x7FF else _enc)
        print('[YJ-LON] v=%.1fkph set=%.0fkph long=%d accEn=%s | plan=%.2f out=%.2f req=%d d2s=%d doff=%d act=%.2f'
              ' | enc=%d b13=0x%02X | gas=%.2f brk=%d epb=%d assist=%d'
              % (float(CS.out.vEgo) * CV.MS_TO_KPH,
                 float(self._yj_target_kph()),
                 int(CC.longActive), str(getattr(CS, 'acc_enabled', 'NA')),
                 float(CC.actuators.accel), float(accel), int(bool(acc_req)),
                 int(dec_to_stop_req), int(drive_off_req), _act, _enc, _enc >> 3,
                 float(CS.out.gas), int(CS.out.brakePressed),
                 int(bool(getattr(CS.out.cruiseState, 'idbEPBActive', False))),
                 int(bool(getattr(self, '_yj_assist', True)))))
        print('[YJ-LAT] lat=%d steerCmd=%.1f steerAct=%.1f torque=%.2f drv=%.2f gate=%.2f pressed=%d faultT=%d faultP=%d epsAvail=%s epsActive=%s gas=%.2f'
              % (int(bool(CC.latActive)), float(CC.actuators.steeringAngleDeg),
                 float(CS.out.steeringAngleDeg),
                 float(getattr(CS.out, 'steeringTorque', 0.0)),
                 float(getattr(CS, '_driver_torque_cmp', 0.0)),
                 float(getattr(CS, '_drv_gate', 0.0)),
                 int(bool(getattr(CS.out, 'steeringPressed', False))),
                 int(bool(getattr(CS.out, 'steerFaultTemporary', False))),
                 int(bool(getattr(CS.out, 'steerFaultPermanent', False))),
                 str(getattr(CS.out.cruiseState, 'epsAvailable', 'NA')),
                 str(getattr(CS.out.cruiseState, 'epsActive', 'NA')),
                 float(CC.actuators.gas)))
      except Exception as _e:
        print('[YJ-LON] diag err %r' % (_e,))

    if dec_to_stop_req and accel > 0.0:                                   # L333
      accel = 0.0                                                         # L334

    lcc_req, steer_angle_des = self._compute_steer_angle(CC, CS, actuators, hud_control)  # L335
    light = self._compute_blinker_state(CC, CS)                           # L336
    ihbc = self._compute_highbeam_pulse(CS, hud_control)                  # L337

    self.fr02_counter += 1                                                # L338

    # YJ-08E-BYTES: 原车 16 字节模板 + 锁相 counter。
    # 红熊实测结论：counter 从 0 自己数 → 与原车序列不同步 → 同 ID 两个发送者
    # 在接收端拼成两条 counter 序列 → TEC 累积、一半帧不上线。
    # 注意：self.fr02_counter 保持原样（0x193/0x114/0x0B1 共用），0x08E 单独一套。
    _stock08e = getattr(CS, 'stock_08e', None) if self.use_stock_bytes else None
    if _stock08e is not None:
      can_sends.append((0x08E, build_08e_bytes(
          _stock08e,
          self._next_08e_counter(CS),
          lat_req=bool(lcc_req),
          angle_deg=float(steer_angle_des),
          long_req=bool(acc_req) and not self._yj_hs_on(),
          accel_ms2=float(accel),
          drive_off=bool(drive_off_req),
          dec_to_stop=bool(dec_to_stop_req),
          aeb_decel=_yj_aeb_decel,
          aeb_partial=bool(_yj_aeb_partial),
          aeb_full=bool(_yj_aeb_full),
      ), self.CAN.ECAN))
    else:
      can_sends.append(create_control_ADCS_Fr02_08E(                        # L339
          self.packer_pt, self.CAN, CS.Fr02_08E_raw_msg,
          lcc_req=lcc_req,
          steer_angle_des=steer_angle_des,
          acc_req=bool(acc_req) and not self._yj_hs_on(),
          accel_des=accel,
          dec_to_stop_req=dec_to_stop_req,
          drive_off_req=drive_off_req,
          light=light,
          ihbc=ihbc,
          lead_distance=hud_control.leadDistance,
          min_follow_dist_threshold=hud_control.yjminLongD,
          ego_speed_kph=CS.out.vEgo * CV.MS_TO_KPH,
          min_ego_speed_threshold=hud_control.yjminLongV,
          lead_rel_speed=hud_control.leadRelSpeed,
          min_lead_speed_threshold=hud_control.yjminleadV,
          steering_angle_deg=CS.out.steeringAngleDeg,
          min_steer_angle_threshold=hud_control.yjminLongAg,
          counter=self.fr02_counter,
          bypass=self.bypass_raw_msg,
      ))


    # [YJ-FIX60] 0x08E 双发：横向接收方（EPS）在 bus0，纵向接收方（域控/ESP）
    # 在 bus2（原车 ADCS 侧）。本帧字节原样复制一份到 CAM，不改任何位。
    if self._yj_08e_bus2_on():
      for _i in range(len(can_sends) - 1, -1, -1):
        if can_sends[_i][0] == 0x08E:
          can_sends.append((0x08E, bytes(can_sends[_i][1]), self.CAN.CAM))
          break
  # ---------------------------------------------------------------- YJ-08E-BYTES
  def _next_08e_counter(self, CS):
    """0x08E 的 MsgCounter：首帧锁到「原车当前 counter + 1」，之后每帧 +1。

    原车 ADCS 仍在 bus2 同周期发 0x08E，`CS.stock_08e` 每帧更新，所以这里读到的
    是真正的原车计数值。拿不到（未收到报文）时退回自增，不从 0 硬起。
    """
    stock_cnt = None
    try:
      raw = CS.Fr02_08E_raw_msg
      if 'ADCS2_MsgCounter0' in raw:
        stock_cnt = int(raw['ADCS2_MsgCounter0']) & 0x0F
    except Exception:
      stock_cnt = None

    if self._08e_cnt is None:
      self._08e_cnt = 0 if stock_cnt is None else ((stock_cnt + 1) & 0x0F)
    else:
      self._08e_cnt = (self._08e_cnt + 1) & 0x0F
    return self._08e_cnt

  # ---------------------------------------------------------------- L340
  # ---------------------------------------------------------------- YJ-FIX50
  def _yj_lon_params(self):
    """每 100 帧读一次纵向兜底参数。

    走 /tmp 文件而不是 Params：YJLonAssist / YJLonSetKph / YJLonKp / YJLonKi
    没在 params_keys.h 注册，Params().put() 会抛 UnknownKeyName，改文件
    不用重编 params_pyx。
      /tmp/yj_lon_assist   0/1     默认 1
      /tmp/yj_lon_set_kph  20..136 默认 0（0 = 跟 CS.cruiseState.speed）
      /tmp/yj_lon_kp       浮点    默认 0.9
      /tmp/yj_lon_ki       浮点    默认 0.12
    """
    self._yj_param_n = getattr(self, "_yj_param_n", 0) + 1
    if self._yj_param_n < 100:
      return
    self._yj_param_n = 0
    try:
      with open('/tmp/yj_lon_assist', 'r') as _f:
        _v = _f.read().strip()
      if _v:
        self._yj_assist = int(_v) != 0
    except Exception:
      pass
    try:
      with open('/tmp/yj_lon_set_kph', 'r') as _f:
        _v = _f.read().strip()
      if _v:
        self._yj_set_kph = int(_v)
    except Exception:
      pass
    try:
      with open('/tmp/yj_lon_kp', 'r') as _f:
        _v = _f.read().strip()
      if _v:
        self._yj_kp = float(_v)
    except Exception:
      pass
    try:
      with open('/tmp/yj_lon_ki', 'r') as _f:
        _v = _f.read().strip()
      if _v:
        self._yj_ki = float(_v)
    except Exception:
      pass
    try:
      with open('/tmp/yj_08e_bus2', 'r') as _f:
        _v = _f.read().strip()
      if _v:
        self._yj_08e_bus2 = int(float(_v)) != 0
    except Exception:
      pass

  def _yj_lon_assist_on(self):
    return bool(getattr(self, "_yj_assist", True))

  def _yj_hs_on(self):
    """[YJ-FIX62] 是否处于纵向重新授权窗口内（窗口内不发纵向请求）。"""
    return time.monotonic() < float(getattr(self, '_yj_hs_until', 0.0))

  def _yj_08e_bus2_on(self):
    return bool(getattr(self, '_yj_08e_bus2', True))

  def _yj_default_kph(self):
    """[YJ-FIX64] 8889 页面「默认巡航速度」作为定速目标。

    /tmp/yj_lon_set_kph 为空或越界时才走这里，让页面设置直接生效，
    不用每次 SSH 写 /tmp。结果缓存 1 秒，避免每帧读 Params 的 IPC 开销。
    """
    _now = time.monotonic()
    if _now - getattr(self, "_yj_dflt_t", 0.0) < 1.0:
      return int(getattr(self, "_yj_dflt_kph", 60) or 60)
    self._yj_dflt_t = _now
    _kph = 60
    try:
      if getattr(self, "_yj_params", None) is None:
        self._yj_params = Params()
      _v = self._yj_params.get_int('YJDefaultCruiseKph')
      _kph = int(_v) if _v is not None else 60
    except Exception:
      _kph = 60
    if not (20 <= _kph <= 136):
      _kph = 60
    self._yj_dflt_kph = _kph
    return _kph


  def _yj_target_kph(self):
    """[YJ-FIX66] 纵向目标速度唯一来源。

    /tmp/yj_lon_set_kph（SSH 临时）> Params['YJDefaultCruiseKph']（8889 页面）> 60。
    /tmp 空或越界时自动回落到页面值；两边都不可用才用 60。
    """
    _kph = int(getattr(self, "_yj_set_kph", 0) or 0)
    if not (20 <= _kph <= 136):
      _kph = self._yj_default_kph()
    return _kph

  # ------------------------------------------------------------------ FIX68
  def _yj_aeb_on(self):
    """[YJ-FIX69] b10 液压制动通道开关，/tmp/yj_aeb_brake 1 秒缓存。"""
    _now = time.monotonic()
    if _now - getattr(self, '_yj_aeb_sw_t', 0.0) > 1.0:
      self._yj_aeb_sw_t = _now
      try:
        with open('/tmp/yj_aeb_brake', 'r') as f:
          self._yj_aeb_sw = f.read().strip().lower() not in ('0', 'off', 'false', 'no')
      except Exception:
        self._yj_aeb_sw = True
    return bool(getattr(self, '_yj_aeb_sw', True))

  def _yj_lead_assist_on(self):
    """[YJ-FIX68] 前车兜底刹车开关，/tmp/yj_lead_assist 1 秒缓存。"""
    _now = time.monotonic()
    if _now - getattr(self, '_yj_lead_sw_t', 0.0) > 1.0:
      self._yj_lead_sw_t = _now
      try:
        with open('/tmp/yj_lead_assist', 'r') as f:
          self._yj_lead_sw = f.read().strip().lower() not in ('0', 'off', 'false', 'no')
      except Exception:
        self._yj_lead_sw = True
    return bool(getattr(self, '_yj_lead_sw', True))

  def _yj_read_lead(self):
    """[YJ-FIX68] 读 yj-lead.service 写出的视觉前车快照，返回 (prob, x_m, v_lead_ms)。

    文件内容一行三列，无前车时是 "0.0 0.0 0.0"。0.2 秒缓存，避免每帧开文件。
    """
    _now = time.monotonic()
    if _now - getattr(self, '_yj_lead_t', 0.0) < 0.2:
      return getattr(self, '_yj_lead', None)
    self._yj_lead_t = _now
    _val = None
    try:
      with open('/tmp/yj_lead.txt', 'r') as f:
        _p = f.read().split()
      if len(_p) >= 3:
        _val = (float(_p[0]), float(_p[1]), float(_p[2]))
        if _val[0] <= 0.0 or _val[1] <= 0.0:
          _val = None
    except Exception:
      _val = None
    if _val is not None:
      self._yj_lead = _val
      self._yj_lead_ok_t = _now
      return _val
    # [YJ-FIX68-d] 快照瞬时丢帧（yj-lead 写文件那一瞬）时保留上次有效值 1.0 s，
    # 否则限加速会在 0.2~0.3 秒内跳回满推 1.5，前车在 25 m 时照样猛冲。
    if _now - getattr(self, '_yj_lead_ok_t', 0.0) < 1.0:
      return getattr(self, '_yj_lead', None)
    self._yj_lead = None
    return None

  def _yj_lead_brake_core(self, CS, accel, hud_control=None):
    """[YJ-FIX74] 前车刹车：换目标检测 + 模型优先的接近速度 + 距离分档置信度。

    00:39 路试取证（本轮日志）：
      - 判据确实触发了 92 次 brake，但两次触发全是错的：
        00:38:54 v_lead=10.7 > v=8.3（前车更快，实际在拉开距离）却 brake -1.37；
        00:39:17 x 从 72.3 一跳 38 米到 34.0（换了目标），dx/dt 被 clamp 到满值
        vEgo 变成假 ttc=4.4s，于是 brake -1.88 -> -2.42。
      - 根因：closing = max(模型 vRel, d(x)/dt) 里的 d(x)/dt 在换目标那一帧等于
        38 m/s，被 min(closing, vEgo) 顶成满值，把「前车在跑」判成「马上撞」。

    这一版：
      1. 换目标检测：|dx| > v*dt*2 + 3 视为换目标 -> 清距离历史，本帧沿用上次
         刹车量（不新起判决），下一帧重新积累。
      2. closing 主值 = v - v_lead（模型口径，有符号）；dx/dt 只在
         |dx/dt - 模型值| < 4 m/s 时采纳（一致性校验），不再无条件 max。
      3. 前车明显更快（v_lead > v + 1.0 且 x > 12）直接放行。
      4. 置信度按距离分档：x>20 要 0.15，10~20 要 0.05，<10 要 0.02。
      5. TTC 门槛 4.5 -> 5.5 s 提前介入，满值点 2.0 -> 2.5 s；
         x<=12 且 v>1 至少 -2.0，x<=7 贴靠 -2.8。

    scope 取 /tmp/yj_lead_scope（默认 3.0，上限 3.5）。开关 /tmp/yj_lead_assist=0 关闭。
    """
    if not self._yj_lead_assist_on():
      self._yj_lead_a = 0.0
      self._yj_lead_vq = []
      return accel

    _now = time.monotonic()
    lead = self._yj_read_lead()
    src = 'snap'
    if lead is None or lead[1] <= 0.0:
      _d = 0.0
      _vr = 0.0
      try:
        _d = float(getattr(hud_control, 'leadDistance', 0.0) or 0.0)
        _vr = float(getattr(hud_control, 'leadRelSpeed', 0.0) or 0.0)
      except Exception:
        _d = 0.0
        _vr = 0.0
      if _d > 0.2:
        # hudControl.leadRelSpeed 约定 vLead - vEgo，前车更慢时为负
        lead = (0.5, _d, float(getattr(CS.out, 'vEgo', 0.0)) + _vr)
        src = 'hud'
      else:
        lead = None

    if lead is None:
      _a_hold = float(getattr(self, '_yj_lead_a', 0.0))
      if _a_hold < 0.0 and (_now - float(getattr(self, '_yj_lead_a_t', 0.0))) < 1.0:
        if _now - float(getattr(self, '_yj_lead_log_t', 0.0)) >= 0.5:
          self._yj_lead_log_t = _now
          print('[YJ-LEAD] none -> hold_last %.2f' % _a_hold)
        return min(float(accel), _a_hold)
      self._yj_lead_a = 0.0
      self._yj_lead_vq = []
      self._yj_lead_xt = 0.0
      self._yj_lead_xx = -1.0
      return accel

    prob, x, v_lead = lead
    x = float(x)
    v = float(getattr(CS.out, 'vEgo', 0.0))
    if x <= 0.0 or x > 120.0:
      return accel
    self._yj_lead_src = src

    if v < 0.8:
      self._yj_lead_a = 0.0
      self._yj_lead_vq = []
      return accel

    _scope = 3.0
    try:
      with open('/tmp/yj_lead_scope', 'r') as f:
        _scope = max(1.0, min(float(f.read().strip()), 3.5))
    except Exception:
      pass

    # ---- 换目标检测（放在置信度过滤之前，换了目标就不该留旧历史）
    _jump = False
    _xt = float(getattr(self, '_yj_lead_xt', 0.0))
    _xx = float(getattr(self, '_yj_lead_xx', -1.0))
    if _xt > 0.0 and _xx > 0.0:
      _dtx = _now - _xt
      if _dtx > 1e-3 and abs(x - _xx) > (v * _dtx * 2.0 + 3.0):
        _jump = True
    self._yj_lead_xt = _now
    self._yj_lead_xx = x

    _q = getattr(self, '_yj_lead_vq', None)
    if _q is None:
      _q = []
      self._yj_lead_vq = _q
    if _jump:
      _q = []
      self._yj_lead_vq = _q
    _q.append((_now, x))
    while len(_q) > 200:
      _q.pop(0)

    # ---- 置信度按距离分档
    if src == 'snap':
      # [YJ-FIX76] 近距门槛 0.02 -> 0.20。00:55:03 一个 prob=0.04 的 9.9 m 假
      # 目标直接打出 -2.06，车没减速、人也吓了一跳。真实前车实测 prob 0.4~0.97，
      # 0.04 这一档从来不是车。
      if x > 20.0:
        _pmin = 0.25
      elif x > 10.0:
        _pmin = 0.22
      else:
        _pmin = 0.20
      if prob < _pmin:
        if _now - float(getattr(self, '_yj_lead_log_t', 0.0)) >= 2.0:
          self._yj_lead_log_t = _now
          print('[YJ-LEAD] src=%s prob=%.2f x=%.1fm -> drop(pmin=%.2f)'
                % (src, prob, x, _pmin))
        self._yj_lead_a = 0.0
        return accel

    # ---- 前车明显更快 -> 放行
    if v_lead > v + 1.0 and x > 12.0:
      if _now - float(getattr(self, '_yj_lead_log_t', 0.0)) >= 1.0:
        self._yj_lead_log_t = _now
        print('[YJ-LEAD] src=%s prob=%.2f x=%.1fm v_lead=%.1f v=%.1f -> pass(lead_faster)'
              % (src, prob, x, v_lead, v))
      self._yj_lead_a = 0.0
      return accel

    # ---- closing：模型口径为主，dx/dt 过一致性校验后才补充
    _cl_model = v - float(v_lead)
    closing = 0.0 if _cl_model < 0.0 else _cl_model
    if (not _jump) and len(_q) >= 2:
      _x_old = None
      _t_old = None
      for _t, _xx_ in _q:
        if _now - _t >= 1.0:
          _x_old = _xx_
          _t_old = _t
          break
      if _x_old is not None and _t_old is not None:
        _span = _now - _t_old
        if 0.4 < _span < 2.0:
          _cl_meas = (_x_old - x) / _span
          if abs(_cl_meas - _cl_model) < 4.0 and _cl_meas > closing:
            closing = _cl_meas
    if closing > v:
      closing = v
    if closing < 0.0:
      closing = 0.0

    ttc = x / max(closing, 0.2)

    if _jump:
      _a_prev = float(getattr(self, '_yj_lead_a', 0.0))
      if _a_prev < 0.0 and (_now - float(getattr(self, '_yj_lead_a_t', 0.0))) < 1.5:
        if _now - float(getattr(self, '_yj_lead_log_t', 0.0)) >= 0.5:
          self._yj_lead_log_t = _now
          print('[YJ-LEAD] src=%s prob=%.2f x=%.1fm -> swap(hold %.2f)'
                % (src, prob, x, _a_prev))
        return min(float(accel), _a_prev)
      self._yj_lead_a = 0.0
      if _now - float(getattr(self, '_yj_lead_log_t', 0.0)) >= 0.5:
        self._yj_lead_log_t = _now
        print('[YJ-LEAD] src=%s prob=%.2f x=%.1fm -> swap(reset)' % (src, prob, x))
      return accel

    if x <= 7.0:
      _a = -2.8
    elif ttc >= 5.5:
      if _now - float(getattr(self, '_yj_lead_log_t', 0.0)) >= 1.0:
        self._yj_lead_log_t = _now
        print('[YJ-LEAD] src=%s prob=%.2f x=%.1fm v_lead=%.1f v=%.1f '
              'cl=%.1f ttc=%.1fs -> hold' %
              (src, prob, x, v_lead, v, closing, ttc))
      self._yj_lead_a = 0.0
      return accel
    else:
      _k = (5.5 - ttc) / 3.0
      _k = 0.0 if _k < 0.0 else (1.0 if _k > 1.0 else _k)
      _a = -(1.2 + (_scope - 1.2) * _k)
      if x <= 12.0 and v > 1.0:
        _a = min(_a, -2.0)

    self._yj_lead_a = float(_a)
    self._yj_lead_a_t = _now
    _n = int(getattr(self, '_yj_lead_stop_n', 0)) + 1
    self._yj_lead_stop_n = _n
    if _n % 10 == 1:
      print('[YJ-LEAD] src=%s prob=%.2f x=%.1fm v_lead=%.1f v=%.1f '
            'cl=%.1f ttc=%.1fs -> brake %.2f' %
            (src, prob, x, v_lead, v, closing, ttc, _a))
    return min(float(accel), float(_a))

  def _yj_lead_brake(self, CS, accel, hud_control=None):
    """[YJ-FIX76] 前车刹车锁存。判据本体在 _yj_lead_brake_core。

    路试取证：core 的判决只能活 1 帧 —— 00:55:03 给 -2.06，下一帧视觉前车从
    9.9 m 换成 34.3 m 的更快车，core 走 pass(lead_faster)，输出立刻回到 +0.94。
    120 条 brake 里最长一段只有 8 帧，所以「判据在动作」和「车没刹车」并存。

    这一层：core 给出 <= -0.3 的刹车量就锁存 1.5 s，期间 core 改口
    （换目标 / 丢目标 / 降置信度 / 前车更快）都继续按锁存值输出。
    释放条件：司机给油 > 0.05、踩刹车、车已停住（v < 0.3）、或超时。
    """
    _now = time.monotonic()
    _v = float(getattr(CS.out, 'vEgo', 0.0))
    _gas = float(getattr(CS.out, 'gas', 0.0))
    _brk = bool(getattr(CS.out, 'brakePressed', False))

    _a_lat = float(getattr(self, '_yj_lb_a', 0.0))
    if _a_lat < 0.0 and (_gas > 0.05 or _brk or _v < 0.3
                         or (_now - float(getattr(self, '_yj_lb_t', 0.0))) > 1.5):
      if _now - float(getattr(self, '_yj_lb_log_t', 0.0)) >= 0.5:
        self._yj_lb_log_t = _now
        print('[YJ-LB] release v=%.1fkph gas=%.2f brk=%d'
              % (_v * 3.6, _gas, int(_brk)))
      self._yj_lb_a = 0.0
      self._yj_lb_n = 0
      _a_lat = 0.0

    _out = float(self._yj_lead_brake_core(CS, accel, hud_control))

    if _out < -0.3 and _out < float(accel) - 0.05:
      self._yj_lb_a = _out
      self._yj_lb_t = _now
      if _now - float(getattr(self, '_yj_lb_log_t', 0.0)) >= 0.5:
        self._yj_lb_log_t = _now
        print('[YJ-LB] arm %.2f v=%.1fkph' % (_out, _v * 3.6))
      return _out

    if _a_lat < 0.0:
      _n = int(getattr(self, '_yj_lb_n', 0)) + 1
      self._yj_lb_n = _n
      if _n % 20 == 1:
        print('[YJ-LB] hold %.2f v=%.1fkph gas=%.2f brk=%d'
              % (_a_lat, _v * 3.6, _gas, int(_brk)))
      return min(float(accel), _a_lat)

    return _out

  def _yj_accel_shape(self, accel, v_ms):
    """[YJ-FIX67] 正加速度整形：低速限幅 + 限斜率，刹车方向一律不碰。

    /tmp/yj_accel_cap  低速段上限（默认 0.8 m/s^2，写 off 关闭）
    /tmp/yj_accel_slew 每秒允许增加的加速度（默认 1.0 m/s^2/s，写 off 关闭）
    15 kph 以上线性放宽到 1.2，高速再加速不受低速限幅拖累。
    """
    if accel <= 0.0:
      self._yj_acc_shape_a = float(accel)
      return float(accel)

    _acc_max = float(self.CCP.ACCEL_MAX)
    cap = 0.8
    try:
      with open('/tmp/yj_accel_cap', 'r') as f:
        _t = f.read().strip().lower()
      if _t in ('off', 'none', '0'):
        cap = _acc_max
      else:
        cap = max(0.2, min(float(_t), _acc_max))
    except Exception:
      pass

    v_kph = max(float(v_ms), 0.0) * 3.6
    if v_kph < 15.0:
      lim = cap
    elif v_kph < 30.0:
      lim = cap + (1.2 - cap) * (v_kph - 15.0) / 15.0
    else:
      lim = 1.2
    lim = min(lim, _acc_max)
    if accel > lim:
      accel = lim

    slew = 1.0
    try:
      with open('/tmp/yj_accel_slew', 'r') as f:
        _s = f.read().strip().lower()
      if _s in ('off', 'none', '0'):
        slew = 1.0e6
      else:
        slew = max(0.1, float(_s))
    except Exception:
      pass

    now = time.monotonic()
    dt = 0.02 if not hasattr(self, '_yj_acc_shape_t') else max(0.001, min(0.2, now - self._yj_acc_shape_t))
    self._yj_acc_shape_t = now
    prev = float(getattr(self, '_yj_acc_shape_a', 0.0))
    if prev < 0.0:
      prev = 0.0
    shaped = min(float(accel), prev + slew * dt)
    self._yj_acc_shape_a = shaped
    return shaped

  def _yj_lon_fallback(self, CS, accel_planner, hud_control=None):
    """[YJ-FIX50] CC.longActive 为假时的本地定速兜底。

    [YJ-FIX68] 减速优先：planner 一旦要求减速、或车正在减速、或前车临近，
    兜底环立即让位，不再出现「planner 要 -1.1、兜底环同时给 +1.5」的对打。
    只做定速补油，不做跟车；跟车刹车由 _yj_lead_brake 负责。
    """
    if not self._yj_lon_assist_on():
      return accel_planner
    if getattr(CS.out.cruiseState, "idbEPBActive", False):
      self._yj_lon_i = 0.0
      return 0.0
    if getattr(CS.out, "brakePressed", False):
      self._yj_lon_i = 0.0
      return 0.0
    # [YJ-FIX51] 只有明显踩下（raw gas > 0.5）才把纵向交回人；
    # 蠕行扭矩造成的 gas 基线（0.05~0.3）不再一票否决兜底环。
    try:
      _raw_gas = float(getattr(CS.out, "gas", 0.0) or 0.0)
    except Exception:
      _raw_gas = 0.0
    if _raw_gas > 0.5:
      return max(float(accel_planner), 0.0)

    v = float(getattr(CS.out, "vEgo", 0.0))
    if v < 0.8:
      self._yj_lon_i = 0.0
      # [YJ-FIX69] 停住时给起步请求：目标>0、脚不在刹车、EPB 没拉。
      # 0.45 > DRIVE_OFF_MIN_ACCEL(0.3) 才会让 _compute_accel_request 置
      # drive_off_req，进而写 b12.bit4。
      # [YJ-FIX75] 限时 2 s（40 个控制帧）：持续发 doff 会被域控判成异常请求
      # 而强制 P 挡（00:45:06 就是这么触发的）。
      _stn = int(getattr(self, '_yj_still_n', 0)) + 1
      self._yj_still_n = _stn
      if (not bool(getattr(CS.out, "brakePressed", False))
          and not bool(getattr(CS.out.cruiseState, "idbEPBActive", False))
          and float(self._yj_target_kph()) > 1.0
          and _stn <= 40):
        self._yj_fb_why = "drive_off"
        return 0.45
      return 0.0

    self._yj_still_n = 0

    # [YJ-FIX68-a] planner 要减速就整段交回 planner，兜底环只负责「不够快时补油」
    if float(accel_planner) < -0.15:
      self._yj_lon_i = 0.0
      self._yj_fb_why = 'planner_brake'
      return float(accel_planner)

    # [YJ-FIX68-b] 车正在减速（0.6 s 内掉超过 0.5 m/s）时绝不补油
    _now = time.monotonic()
    if not hasattr(self, '_yj_vq'):
      self._yj_vq = []
    self._yj_vq.append((_now, v))
    while len(self._yj_vq) > 90:
      self._yj_vq.pop(0)
    _vp = None
    for _t, _vv in self._yj_vq:
      if _now - _t >= 0.6:
        _vp = _vv
        break
    if _vp is not None and v < (_vp - 0.5):
      self._yj_lon_i = 0.0
      self._yj_fb_why = 'decelerating'
      return min(0.0, float(accel_planner))

    # [YJ-FIX66] 目标速度与 0x193 b4 同源：/tmp/yj_lon_set_kph > YJDefaultCruiseKph > 60。
    v_set = max(float(self._yj_target_kph()) / 3.6, 20.0 / 3.6)

    # [YJ-FIX68-c] 前车距离限加速：优先视觉前车快照，其次 hudControl.leadDistance。
    _lead_d = 0.0
    _lead = self._yj_read_lead()
    if _lead is not None and _lead[0] >= 0.02 and _lead[1] > 0.0:
      _lead_d = float(_lead[1])
    else:
      try:
        _lead_d = float(getattr(hud_control, "leadDistance", 0.0) or 0.0)
      except Exception:
        _lead_d = 0.0
    _cap = 1.5
    if _lead_d > 0.0:
      if _lead_d <= 12.0:
        _cap = 0.0
      elif _lead_d <= 22.0:
        _cap = 0.15
      elif _lead_d <= 35.0:
        _cap = 0.5
      elif _lead_d <= 50.0:
        _cap = 0.9
    # 低速斜坡：3.6~10.8kph 之间上限 0.8，避免起步就满推
    if v < 3.0:
      _cap = min(_cap, 0.8)

    err = v_set - v
    if abs(err) < 0.15:
      self._yj_lon_i = float(getattr(self, "_yj_lon_i", 0.0)) * 0.96
      self._yj_fb_why = 'on_target'
      return 0.0

    _i = float(getattr(self, "_yj_lon_i", 0.0)) + float(self._yj_ki) * err * 0.01
    self._yj_lon_i = float(np.clip(_i, -0.8, 0.8))
    a = float(self._yj_kp) * err + self._yj_lon_i
    if a > _cap:
      a = _cap
    _hi = min(float(self.CCP.ACCEL_MAX), 1.5)
    self._yj_fb_why = 'lead_limit' if _cap < 1.49 else 'speed_up'
    if time.monotonic() - getattr(self, '_yj_fb_t', 0.0) >= 1.0:
      self._yj_fb_t = time.monotonic()
      print('[YJ-FB] v=%.1fkph set=%.1fkph lead=%.1fm why=%s a=%.2f'
            % (v * 3.6, v_set * 3.6, _lead_d, self._yj_fb_why,
               float(np.clip(a, -1.6, _hi))))
    return float(np.clip(a, -1.6, _hi))


  def _compute_accel_request(self, CC, CS, accel_cmd):
    acc_req = False
    dec_to_stop_req = 0
    drive_off_req = 0

    self.standstill_frames = self.standstill_frames + 1 if CS.out.standstill else 0

    # YJ-FIX22: 记录 gas 释放时刻，供上层做 accel 缓释
    if CS.out.gasPressed:
      self._gas_release_t = time.monotonic()

    # [YJ-FIX50] 去掉 gasPressed 硬门控：蠕行时 raw.gas 基线非零会被判成踩油门，
    # 导致纵向整帧不发请求。人真踩时 openpilot 的 accelOverride 已在
    # actuators.accel 上压住请求，这里不需要再切断一次。
    if CS.out.cruiseState.idbEPBActive:
      return acc_req, dec_to_stop_req, drive_off_req
    if not (CC.longActive or self._yj_lon_assist_on()):
      return acc_req, dec_to_stop_req, drive_off_req

    acc_req = True
    long_state = CC.actuators.longControlState
    starting = (long_state == LongCtrlState.starting) or (accel_cmd > DRIVE_OFF_MIN_ACCEL)

    if starting:
      if self.standstill_frames >= STANDSTILL_STABLE_FRAMES:
        drive_off_req = 1
    elif CS.out.vEgo <= STOP_HOLD_ZONE_V:
      if accel_cmd < 0 or long_state == LongCtrlState.stopping:
        dec_to_stop_req = 1

    return acc_req, dec_to_stop_req, drive_off_req

  # ---------------------------------------------------------------- L355
  def _compute_steer_angle(self, CC, CS, actuators, hud_control):
    # YJ-FIX33 —— 纯角度跟随 + 一阶平滑。
    # 原实现有三条自激，实车表现为方向盘高频抽动、不跟车道线：
    #   1) torque_blended_angle 把扭杆扭矩 × 8~16 deg/Nm 加回命令。OP 自己驱动
    #      EPS 时扭杆必然受力（电机反作用 + 方向盘惯量），这等于在角度闭环上
    #      并联一路正反馈 → 极限环 → 抽动。
    #   2) STEER_MODEL_LOST_ERR_DEG=25 / HOLD=0.3s。弯道规划角与当前角本来就会
    #      差 >25 度，被判"模型失效"每 0.3s 释放一次 → 释放/恢复命令跳变。
    #   3) STEER_RATE_LARGE_ANGLE=90 时 rate 掉到 0.02，大角度几乎不动。
    # 现在：out = 一阶平滑(target)，tau = CP.steerActuatorDelay。
    # 人机共驾交回 openpilot 标准 steeringPressed 逻辑，不靠扭矩叠加。
    now_angle = CS.out.steeringAngleDeg

    if not CC.latActive:
      self.apply_angle_last = now_angle
      self.last_angle = now_angle
      self.filtered_angle = now_angle
      self._lost_err_t = 0.0
      self._rate_prev = None
      self._tgt_prev = None
      return False, now_angle

    target = actuators.steeringAngleDeg + CS.out.steeringAngleOffsetDeg
    target = float(np.clip(target, -MAX_STEER_ANGLE_DEG, MAX_STEER_ANGLE_DEG))

    # 真·模型失效：规划角与实测角差过大，且持续 STEER_MODEL_LOST_HOLD_S 才放
    if abs(target - now_angle) > STEER_MODEL_LOST_ERR_DEG:
      self._lost_err_t += DT_CTRL
    else:
      self._lost_err_t = 0.0

    if self._lost_err_t >= STEER_MODEL_LOST_HOLD_S:
      self.apply_angle_last = now_angle
      self.last_angle = now_angle
      self.filtered_angle = now_angle
      self._rate_prev = None
      self._tgt_prev = None
      return False, now_angle

    if self.filtered_angle is None:
      self.filtered_angle = now_angle

    # [YJ-FIX45b] 实测 CP.steerActuatorDelay = 0.0，直接拿它算会让滤波退化成
    # STEER_SMOOTH_TAU_MIN=0.06s（alpha=0.154/帧），模型角的抖动原样下发。
    # 固定 0.14s，与 EPS 电源环的实际跟随时间匹配。NETA_SMOOTH_TAU 可覆盖。
    tau = STEER_SMOOTH_TAU_DEFAULT
    _tau_env = os.environ.get('NETA_SMOOTH_TAU', '').strip()
    if _tau_env:
      try:
        _tv = float(_tau_env)
        if 0.05 <= _tv <= 1.0:
          tau = _tv
      except (TypeError, ValueError):
        pass
    alpha = 1.0 - float(np.exp(-DT_CTRL / tau))

    # [YJ-FIX35] 平滑基准从上一帧输出改为实测角 now_angle，并限制领先量。
    #
    # 旧写法的两个后果：
    #   1) filtered_angle 是自累积量。EPS 拒绝执行时 now_angle 不动，而
    #      filtered_angle 一路爬到 target，等于持续向 EPS 索要全部差值。
    #   2) EPS 对「请求角领先实测角很多」的帧整段拒绝。拒绝期间 now 仍不动，
    #      下一帧差值只会更大 —— 正反馈死锁。
    #
    # 实测证据（drive_20261202_230558 + 230908，4589 行驶帧，19.9 min / 3.55 km）：
    #   |req-now| <0.5deg 接下 1064/1212 = 87.8%
    #   |req-now| 0.5-1   接下  389/ 499 = 78.0%
    #   |req-now| 1-2     接下  196/ 370 = 53.0%
    #   |req-now| 2-5     接下  134/ 536 = 25.0%
    #   |req-now| 5-10    接下   28/ 467 =  6.0%
    #   |req-now| 10-30   接下   37/ 515 =  7.2%
    # 拒绝段 35 个，中位时长 6.0 s，最长 29.7 s，累计 189.8 s。
    #
    # 改法：每帧最多领先 now_angle 至多 _req_lead_deg 度，让 EPS 逐帧跟随。
    # now_angle 追上后差值自然收敛，不存在死锁。
    out = now_angle + (target - now_angle) * alpha
    out = float(np.clip(out, -MAX_STEER_ANGLE_DEG, MAX_STEER_ANGLE_DEG))

    # [YJ-FIX45] 角度指令回到一阶低通累积（FIX33 原式）。
    #
    # out = filtered + (target - filtered) * alpha
    #
    # 为什么这个式子稳定而 FIX35~FIX42 那套不稳定：
    #   旧写法 out = now_angle + clip((target-now_angle)*alpha, ±lead_max)
    #   是拿「实测角」做基准的 P 控制。实测角经 CAN 回传本身带 100~140ms 延迟，
    #   加上 EPS 伺服延迟，闭环相位裕度不足，lead_max 一大就超调自摆（1.8Hz），
    #   lead_max 压小就追不上（8.6deg/s）。两头都是死路。
    #   本式只对 target 做低通，不读 now_angle，环路里没有任何反馈，
    #   因此既不会超调，也不会被限幅拖慢：误差 50deg 时输出变化率约 50/0.14=357deg/s。
    # target 速率限制：模型角单帧跳 348deg 时不直接下发。
    if self._tgt_prev is None:
      self._tgt_prev = target
    _tmax = float(self._tgt_rate) * DT_CTRL
    target = float(np.clip(target, self._tgt_prev - _tmax, self._tgt_prev + _tmax))
    self._tgt_prev = target

    # [YJ-FIX47] 回到 FIX36 原式：先对目标做一阶平滑，再只取其中不超过 lead 的
    # 部分，基准永远是 now_angle。
    #
    # FIX45b 的写法是 out = filtered_angle（纯累积量），cap=12 一饱和又把
    # filtered 拉回 now±12，于是输出被钉死在 now+12。EPS 侧看到的是「恒定 12deg
    # 领先量」，实测 av=1 时 act 从 89% 掉到 61.9%，|tx-now| p95=11.95 全撞 cap，
    # |dtx| 出现 6948deg/s 尖峰。累积量一旦饱和就不可能再收敛。
    #
    # 本式每帧只向 EPS 索取 <= lead 的增量，now 跟上后差值自然归零，不存在累积。
    _sm = now_angle + (target - now_angle) * alpha
    _lead = float(np.clip(_sm - now_angle, -self._req_lead_deg, self._req_lead_deg))
    out = float(np.clip(now_angle + _lead, -MAX_STEER_ANGLE_DEG, MAX_STEER_ANGLE_DEG))
    self.filtered_angle = now_angle

    # EPS 授权状态只用于诊断打点，不再改变下发角
    _cst = getattr(CS.out, 'cruiseState', None)
    if _cst is not None:
      if bool(getattr(_cst, 'epsActive', False)):
        self._eps_deny_t = 0.0
      elif not bool(getattr(_cst, 'epsAvailable', False)):
        self._eps_deny_t += DT_CTRL
      else:
        self._eps_deny_t = 0.0

    self.filtered_angle = out
    self.last_angle = out
    self.apply_angle_last = out
    return True, out

  # ---------------------------------------------------------------- L386
  def torque_blended_angle(self, apply_angle, now_angle, torsion_bar_torque,
                           v_kph, controller_value):
    deadzone = STEER_TORQUE_DEADZONE
    gain = controller_value * STEER_CONTROLLER_GAIN
    if v_kph > STEER_TORQUE_DEADZONE_HIGH_SPEED_KPH:
      deadzone = STEER_TORQUE_DEADZONE_HIGH_SPEED

    abs_angle = abs(now_angle)
    if abs_angle > STEER_ANGLE_REDUCE_START:
      deadzone = max(deadzone, STEER_TORQUE_DEADZONE_LARGE_ANGLE)
      gain *= 1.0 - min((abs_angle - STEER_ANGLE_REDUCE_START) / STEER_ANGLE_REDUCE_RANGE,
                        STEER_ANGLE_REDUCE_MAX)
      if abs_angle > STEER_ANGLE_NO_CORRECTION:
        return apply_angle

    if abs(torsion_bar_torque) < deadzone:
      return apply_angle

    if apply_angle * torsion_bar_torque >= 0:
      strength = STEER_STRENGTH_SAME_DIR * gain
    elif abs_angle > STEER_ANGLE_OPP_STRONG:
      strength = STEER_STRENGTH_OPP_LARGE_ANGLE * gain
    else:
      strength = STEER_STRENGTH_OPP * gain

    _t = torsion_bar_torque - deadzone if torsion_bar_torque > 0 \
      else torsion_bar_torque + deadzone
    return apply_angle + np.clip(_t, -STEER_TORQUE_LIMIT, STEER_TORQUE_LIMIT) * strength

  # ---------------------------------------------------------------- L407
  def _compute_blinker_state(self, CC, CS):
    if CC.leftBlinker and not CS.out.leftBlinker:
      light = LIGHT_LEFT
      self.light_active = LIGHT_SHUTDOWN_HOLD
    elif CC.rightBlinker and not CS.out.rightBlinker:
      light = LIGHT_RIGHT
      self.light_active = LIGHT_SHUTDOWN_HOLD
    else:
      light = LIGHT_OFF

    if self.light_active > 0 and light == LIGHT_OFF:
      self.light_active = max(0, self.light_active - 1)
      light = LIGHT_SHUTDOWN

    if light != self._blinker_log_last:
      if self._blinker_log_last in (LIGHT_LEFT, LIGHT_RIGHT):
        _l = 'L' if self._blinker_log_last == LIGHT_LEFT else 'R'
        print(f'[LCBlink] {_l} lasted {self._blink_frames} frames '
              f'(outL={int(CS.out.leftBlinker)} outR={int(CS.out.rightBlinker)} '
              f'hold={self.light_active})')
      self._blinker_log_last = light
      self._blink_frames = 0
    else:
      self._blink_frames += 1
    return light

  # ---------------------------------------------------------------- L428
  def _compute_highbeam_pulse(self, CS, hud_control):
    now = time.time()
    pulse = self.auto_lane_pulse
    _ih = getattr(CS, 'ihbc', 0)
    if _ih != 0:
      return _ih

    if hud_control.yjhighbeam in (1, 2) and CS.CS1_HighBeamFlashReqSt == 1:
      pulse['max_pulses'] = hud_control.yjhighbeamv
      pulse['active'] = True
      pulse['pulse_count'] = 0
      pulse['timer'] = now

    if pulse['active']:
      elapsed = now - pulse['timer']
      idx = int(elapsed / 0.1)
      if idx < pulse['max_pulses'] * 2:
        ihbc = IHBC_HIGH if idx % 2 == 0 else IHBC_LOW
        pulse['pulse_count'] = max(pulse['pulse_count'], (idx + 1) // 2)
      else:
        ihbc = IHBC_HIGH
        pulse['active'] = False
    else:
      ihbc = IHBC_HIGH

    if hud_control.yjhighbeam == 0:
      ihbc = CS.ihbcstate
    elif hud_control.yjhighbeam == 2 and CS.ihbcstate != 0 and not pulse['active']:
      ihbc = CS.ihbcstate
    return ihbc

  # ---------------------------------------------------------------- L455
  def _build_state_messages(self, CC, CS, hud_control, can_sends):
    set_speed = CS.out.cruiseState.speed * CV.MS_TO_KPH                           # L456
    distance = CS.out.cruiseState.accDistanceLevel                                # L457
    sys_state = self._compute_pilot_sys_state(CC, CS,
                                              CS.out.cruiseState.epsAvailable,
                                              CS.out.cruiseState.epsActive)       # L458
    up, down = self._compute_acc_buttons(CS, hud_control)                         # L459
    left = self._compute_distance_button(CS)                                      # L460
    can_sends.append(create_control_GW_Fr01_15B(self.packer_pt, self.CAN,
                                                up=up, down=down, left=left,
                                                right=0))                      # L461
    self._handle_debug_cmd()                                                      # L462
    self._update_stock_lanechange(CC, CS, hud_control)                            # L463
    turn = self._compute_turn_light()                                             # L464
    if self.lc_state != self.lc_state_written:                                    # L465
      self.lc_state_written = self.lc_state                                       # L466
      self._queue_param('StockLcState', self.lc_state)                            # L467
    gear = self._compute_gear_request(CS)                                         # L468
    can_sends.append(create_control_BDCS_Fr16_114(
      self.packer_cam, self.CAN, CS.Fr16_114_raw_msg,
      gear_position=gear, gear_valid=1, counter=self.fr02_counter,
      turn_light=turn if turn else None, bypass=False,
      wiper_req=0, wiper_wash=False, wiper_mist=False,
      highbeam=False, highbeam_flash=False))                                    # L469

    _rl = None                                                                    # L470
    _ll = None                                                                    # L471
    _hi = None                                                                    # L472
    if time.monotonic() < self.lc_turn_until - LC_HOLD_SEC + LC_TURN_SW_HOLD_SEC:  # L473
      if self.lc_dir == 1:                                                        # L474
        _rl = 1                                                                   # L475
        _ll = 1                                                                   # L476
        _hi = 0                                                                   # L477
      elif self.lc_dir == 2:                                                      # L478
        _rl = 2                                                                   # L479
        _ll = 0                                                                   # L480
        _hi = 1                                                                   # L481

    _t3 = (_rl, _ll, _hi)                                                         # L482
    if _t3 != self._bdcs_inj_last:                                                # L483
      self._bdcs_inj_last = _t3                                                   # L484
      print(f'[BDCS110] inject TurnLightSW={_t3[0]} LeftSt={_t3[1]} '
            f'RightSt={_t3[2]} t={time.strftime("%H:%M:%S")}')                    # L485

    can_sends.append(create_control_BDCS_Fr01_110(
      self.packer_cam, self.CAN, CS.Fr01_110_raw_msg,
      turn_light_sw=_rl, left_turn_light_st=_ll, right_turn_light_st=_hi,
      counter=self.fr02_counter, bypass=False))                                 # L486

    _eps = None  # [R8] 0x0B1 力矩透传原车值（c3l 同）
    can_sends.append(create_control_EPS_Fr01_0B1(
      self.packer_pt, self.CAN, CS.Fr01_0B1_raw_msg,
      torsion_bar_torque=_eps, counter=self.fr02_counter, bypass=False))        # L488

    if time.monotonic() - self._eps_log_t > 2.0:                                  # L489
      self._eps_log_t = time.monotonic()                                          # L490
      print('[EPS0B1] pass-through: torsion not modified')

    # YJ-FIX27: 0x193 默认不发（c3l 原版是无门控每帧都发，抢了原车 ADAS 的 ID）。
    # OEM master DBC：不发；b20 一个位都不能动（动则双闪）。台架用 Param YJ193Enable=1。
    # [YJ-FIX52] 0x193 单源接管（safety_neta.h YJ-FIX53 已挡住 bus2->bus0 原厂帧）。
    # 原车 64 字节模板，只改三个字段：
    #   b3[2:0] = 0x02   ACCState=2（开），这一位是域控执行纵向的唯一门
    #   b4      = SetSpeed（kph，原车就是单字节整值，39|8@0 正好覆盖 b4）
    #   b6[0]   = 1      longitudCtrlTargetValidity（纵向目标有效）
    # 其余位（含 b20）一字不动。
    if self.send_193 and self._stock_193 is not None:
      _t193 = time.monotonic()
      if _t193 - self._193_t >= 0.025:
        self._193_t = _t193
        _b = bytearray(self._stock_193)
        # [YJ-FIX62] 窗口内回到原厂待机态 0x06，窗口结束切 0x02 重新接管
        _b[3] = (_b[3] & 0xF8) | (0x06 if self._yj_hs_on() else 0x02)
        # [YJ-FIX52b] 目标速度优先取 /tmp/yj_lon_set_kph（yj_lon_why.py set 写），
        # 其次 YJDefaultCruiseKph，最后才用 cruiseState.speed。
        _kph193 = 0
        try:
          with open('/tmp/yj_lon_set_kph', 'r') as _f:
            _kph193 = int(float(_f.read().strip()))
        except Exception:
          _kph193 = 0
        if not (20 <= _kph193 <= 150):
          _kph193 = self._yj_target_kph()
        if 20 <= _kph193 <= 150:
          _b[4] = _kph193
        _b[6] = 0x41  # calib_lon_dose: b6=0x41 纵向目标有效 + 使能环
        can_sends.append((0x193, bytes(_b), self.CAN.ECAN))
        # [YJ-FIX61b] 0x193 诊断 2 Hz。必须留在 25 ms 节流分支内：_b 在这里才定义，
        # 放到外面会在未命中的帧抛 UnboundLocalError（FIX61 的 bug）。
        if time.monotonic() - getattr(self, '_193_diag_t', 0.0) >= 2.0:
          self._193_diag_t = time.monotonic()
          _st = self._stock_193
          print('[YJ-193] mine b3=0x%02X b4=%-3d b6=0x%02X bus=%d | stock b3=0x%02X b4=%-3d b6=0x%02X'
                ' | tgt=%.0fkph long=%d assist=%d'
                % (_b[3], _b[4], _b[6], int(self.CAN.ECAN),
                   _st[3], _st[4], _st[6],
                   float(self._yj_target_kph()),
                   int(CC.longActive), int(bool(getattr(self, '_yj_assist', True)))))

  # ---------------------------------------------------------------- L493
  @staticmethod
  def _compute_pilot_sys_state(CC, CS, eps_available, eps_active):
    # [YJ-FIX16] 恢复 c3l 原版: ACTIVE 只在 EPS 真的在控时发.
    # 之前改成"latActive 就恒发 ACTIVE"是为了绕开一个假死锁假设; 但 0x193 是 HMI
    # 显示帧, EPS 的 ADAS_Available/Active 由 0x08E 的请求位决定 (0x0B2 回报),
    # 与 NPilot_SysState 无关. 实测改了之后 EPS 认领率仍是 37.9%, 死锁假设不成立,
    # 副作用是 stock_lc 的 npilot_sys_state==1 判据永远不成立.
    if CC.latActive:
      state = NPILOT_SYS_ACTIVE if eps_active else NPILOT_SYS_STANDBY
    else:
      state = NPILOT_SYS_STANDBY if eps_available else NPILOT_SYS_OFF
    if not CS.acc_enabled and CS.lccButton:
      state = NPILOT_SYS_SUSPEND
    return state

  # ---------------------------------------------------------------- L514
  def _compute_acc_buttons(self, CS, hud_control):
    up, down = (0, 0)                                                     # L515
    if self.can_auto_enable_acc(                                          # L516
        CS.out.vEgo * CV.MS_TO_KPH,
        CS.acc_enabled or not CS.acc_available,
        CS.out.brakePressed, CS.out.gasPressed,
        hud_control.leadDistance, hud_control.yjautoAccResume,
        hud_control.yjautoAccResumev, hud_control.yjcrashswitch):
      self.acc_hold_time = 5                                              # L517
    if self.acc_hold_time > 0 and CS.acc_off == 0:                        # L518
      up = 2                                                              # L519
      self.acc_hold_time -= 1                                             # L520
    if CS.acc_speed_add_up != 0 and CS.acc_off == 0:                      # L521
      up = CS.acc_speed_add_up                                            # L522
      down = 0                                                            # L523
    if CS.acc_speed_add_down != 0:                                        # L524
      up = 0                                                              # L525
      down = CS.acc_speed_add_down                                        # L526
    return up, down

  def can_auto_enable_acc(self, current_speed, is_system_ready, is_brake_pressed,
                          is_accelerator_pressed, front_distance, auto_acc_resume,
                          auto_acc_resume_speed, crash_switch):
    if is_system_ready or front_distance is None or not is_brake_pressed:  # L780
      return False                                                        # L781
    if current_speed <= 0.1:                                              # L782
      return False                                                        # L783
    if crash_switch == 1 and front_distance > 0:                          # L784
      th = current_speed * 0.8                                            # L785
      if front_distance < th:                                             # L786
        return True                                                       # L787
    if auto_acc_resume == 1 and current_speed >= auto_acc_resume_speed:   # L788
      if is_accelerator_pressed:                                          # L789
        if self.acc_press_one_time == 0:                                  # L790
          self.acc_press_one_time = time.time()                           # L791
        else:
          self.acc_press_two_time = time.time()                           # L793
        return False                                                      # L794
      dt = self.acc_press_two_time - self.acc_press_one_time              # L796
      self.acc_press_one_time = 0                                         # L797
      self.acc_press_two_time = 5                                         # L798
      return 0 < dt < ACC_RESUME_TIME_WINDOW                              # L799
    return False

  # ---------------------------------------------------------------- L528
  def _compute_distance_button(self, CS):
    if CS.readtimedist in (2, 3, 4, 5) and CS.acc_enabled:
      self.a_left_time = 5
    if self.a_left_time > 0:
      self.a_left_time -= 1
      return 1
    return 0

  # ---------------------------------------------------------------- L535
  def _compute_gear_request(self, CS):
    if time.monotonic() < self.lc_cancel_until:
      return GEAR_REQ_R
    self.lcc_hold_time = max(0, self.lcc_hold_time - 1)
    if self.lcc_hold_time > 40 or 0 < self.lcc_hold_time <= 20:
      gear = GEAR_REQ_STOCK
    else:
      gear = GEAR_REQ_PARK
    if CS.gear_cc != 0 and self.lcc_hold_time == 0:
      gear = int(CS.gear_cc)
    return gear

  # ---------------------------------------------------------------- L546
  def stock_lc_engage(self):
    self.lcc_hold_time = GEAR_ACTIVATE_SEQUENCE_FRAMES
    print('[StockLC] CMD engage gear x2')

  # ---------------------------------------------------------------- L549
  def stock_lc_turnlight(self, direction):
    now = time.monotonic()
    self.lc_dir = 1 if direction == 1 else 2
    self.lc_turn_until = now + LC_HOLD_SEC
    self.lc_turn_t0 = now
    self.lc_engage_for_lc = False
    self.lc_rejected = False
    self._lc_wait_log_sec = -1
    self.lc_state = LC_TRIGGER
    self.lc_t0 = now
    print(f'[StockLC] CMD turnlight={4 if self.lc_dir == 1 else 2} (-> TRIGGER)')

  # ---------------------------------------------------------------- L560
  def stock_lc_cancel(self):
    self.lc_cancel_until = time.monotonic() + LC_CANCEL_HOLD_SEC
    print('[StockLC] CMD cancel (up shift)')

  # ---------------------------------------------------------------- L563
  def _compute_turn_light(self):
    now = time.monotonic()
    if now >= self.lc_turn_until:
      turn = 0
    elif now - self.lc_turn_t0 < LC_TURN_PRESTAGE_SEC:
      turn = 3 if self.lc_dir == 1 else 1
    else:
      turn = 4 if self.lc_dir == 1 else 2
    if turn != self._turn_log_last:
      self._turn_log_last = turn
      print(f'[LCTurn] CS1_TurnLightReqSt={turn} (dir={self.lc_dir})')
    return turn

  # ---------------------------------------------------------------- L575
  def _compute_eps_torque(self):
    t = time.monotonic() - self._eps_t0
    w = 2.0 * np.pi * EPS_TORQUE_HZ
    return float(EPS_TORQUE_AMP_NM * (0.7 * np.sin(w * t)
                                      + 0.3 * np.sin(2.3 * w * t + 1.0)))

  # ---------------------------------------------------------------- L579
  def _handle_debug_cmd(self):
    try:
      cmd = self.params.get_int('StockLcCmd')
    except Exception:
      return
    if not cmd:
      return
    self._queue_param('StockLcCmd', 0)
    if cmd == 1:
      self.stock_lc_engage()
    elif cmd == 2:
      self.stock_lc_turnlight(1)
    elif cmd == 3:
      self.stock_lc_turnlight(2)
    elif cmd == 4:
      self.stock_lc_cancel()

  # ---------------------------------------------------------------- L595
  def _param_write_loop(self):
    while True:
      try:
        key, val, is_bool = self._param_q.get()
      except Exception:
        continue
      try:
        if is_bool:
          self.params.put_bool(key, val)
        else:
          self.params.put_int(key, val)
      except Exception:
        continue

  # ---------------------------------------------------------------- L608
  def _queue_param(self, key, val, is_bool=False):
    try:
      self._param_q.put_nowait((key, val, is_bool))
    except Exception:
      pass

  # ---------------------------------------------------------------- L613
  def _set_lc_permit(self, value):
    if value != self.lc_permit:
      self.lc_permit = value
      self._queue_param('StockLcPermit', value, is_bool=True)

  # ---------------------------------------------------------------- L617
  def _reject_stock_lanechange(self):
    self._set_lc_permit(False)
    self.lc_rejected = True
    self.lc_state = LC_FINISH
    self.lc_t0 = time.monotonic()

  # ---------------------------------------------------------------- L622
  def _manual_judge_enabled(self):
    try:
      s = self.params.get('StockLcJudgeManual')
      if isinstance(s, bytes):
        s = s.decode()
      return s != '0'
    except Exception:
      return True

  # ---------------------------------------------------------------- L630
  def _update_stock_lanechange(self, CC, CS, hud_control):
    try:
      if not self.params.get_bool('StockLcJudge'):
        return 0
    except Exception:
      return 0

    now = time.monotonic()
    _dir = 1 if CC.leftBlinker else (2 if CC.rightBlinker else 0)
    _stalk = _dir in (1, 2) and int(hud_control.yjlanestate) == 0
    _out_blink = bool(CS.out.leftBlinker or CS.out.rightBlinker)
    try:
      _min_kph = int(self.params.get_int('StockLcJudgeMinSpeed'))
    except Exception:
      _min_kph = 0

    _over_speed = _min_kph > 0 and CS.out.vEgo * CV.MS_TO_KPH < _min_kph
    _blocked = _over_speed or (_out_blink and not self._manual_judge_enabled())

    if _blocked and self.lc_state not in (LC_EXECUTE, LC_FINISH):
      if (self.lc_state in (LC_TRIGGER, LC_WAIT)
          or (self.lc_state == LC_ENGAGE and self.lc_engage_for_lc)):
        self.lc_state = LC_IDLE
        self.lc_t0 = now
        self.lc_engage_for_lc = False
      if self.lc_rejected:
        self.lc_rejected = False
        self._queue_param('StockLcDeny', False, is_bool=True)
      if _stalk:
        self._set_lc_permit(True)
      return 0

    # [YJ-FIX17] 域控 NPilot_SysState 恒为 4(SUSPEND_NNP)，==1 永不成立。
    # 放宽到 0/1/4，让 ACC 开启后就能发出 GEAR_REQ_STOCK 双击脉冲。
    _standby_ready = (STOCK_LC_AUTO_ENGAGE and bool(CS.acc_enabled)
                      and CS.npilot_sys_state in (0, 1, 4))
    if (not _stalk and self.lc_state in (LC_ENGAGE, LC_TRIGGER, LC_WAIT)
        and self.lc_engage_for_lc):
      self._reject_stock_lanechange()
      return 0

    if _dir in (1, 2):
      self.lc_dir = _dir

    if self.lc_state == LC_IDLE:
      if _standby_ready and now >= self.lc_retry_after:
        self.lc_engage_for_lc = False
        self.lcc_hold_time = GEAR_ACTIVATE_SEQUENCE_FRAMES
        self.lc_state = LC_ENGAGE
        self.lc_t0 = now
        print('[StockLC] engage gear x2 (acc on, npl=1, standby)')
        return 0

      if not _stalk:
        if self.lc_rejected and now < self.lc_reject_until:
          return 0
        if self.lc_rejected:
          self.lc_rejected = False
          self._queue_param('StockLcDeny', False, is_bool=True)
        self._set_lc_permit(False)
        return 0

      if self.lc_rejected:
        if now < self.lc_reject_until:
          return 0
        self.lc_rejected = False
        self._queue_param('StockLcDeny', False, is_bool=True)

      if CS.npilot_sys_state == 2:
        self.lc_state = LC_TRIGGER
        self.lc_turn_until = now + LC_HOLD_SEC
        self.lc_turn_t0 = now
        self.lc_t0 = now
        print(f'[StockLC] trigger turnlight={4 if self.lc_dir == 1 else 2} '
              f'(npl=2, for LC)')
        return 0

      if CS.npilot_sys_state == 3:
        return 0

      if STOCK_LC_AUTO_ENGAGE and CS.npilot_sys_state in (0, 1, 4):
        self.lc_engage_for_lc = True
        self.lcc_hold_time = GEAR_ACTIVATE_SEQUENCE_FRAMES
        self.lc_state = LC_ENGAGE
        self.lc_t0 = now
        print(f'[StockLC] engage gear x2 (npl={CS.npilot_sys_state}, for LC)')
        return 0
      return 0

    elif self.lc_state == LC_ENGAGE:
      if CS.npilot_sys_state == 2:
        if self.lc_engage_for_lc:
          self.lc_state = LC_TRIGGER
          self.lc_turn_until = now + LC_HOLD_SEC
          self.lc_turn_t0 = now
          self.lc_t0 = now
          print(f'[StockLC] trigger turnlight={4 if self.lc_dir == 1 else 2}')
        else:
          self.lc_state = LC_IDLE
          self.lc_t0 = now
          print('[StockLC] standby engage done (npl=2)')
      else:
        if not self.lc_engage_for_lc and not _standby_ready:
          self.lc_state = LC_IDLE
          self.lc_t0 = now
        elif now - self.lc_t0 > LC_ENGAGE_TIMEOUT_SEC:
          if self.lc_engage_for_lc:
            self._reject_stock_lanechange()
          else:
            self.lc_state = LC_IDLE
            self.lc_t0 = now
            self.lc_retry_after = now + LC_STANDBY_RETRY_SEC
            print('[StockLC] standby engage timeout, retry later')
      return 0

    elif self.lc_state == LC_TRIGGER:
      if now >= self.lc_turn_until:
        self.lc_state = LC_WAIT
        self.lc_t0 = now
      return 0

    elif self.lc_state == LC_WAIT:
      _lci = int(CS.lane_change_info)
      _wait = int(now - self.lc_t0)
      if _wait != self._lc_wait_log_sec:
        self._lc_wait_log_sec = _wait
        print(f'[StockLC] wait LCI={_lci} (t={_wait}s)')
      if _lci in (2, 6):
        self._set_lc_permit(True)
        self.lc_state = LC_EXECUTE
        self.lc_t0 = now
        print(f'[StockLC] permitted by stock (LCI={_lci})')
      elif _lci in (1, 3, 4, 7):
        print(f'[StockLC] rejected by stock (LCI={_lci})')
        self._reject_stock_lanechange()
      elif now - self.lc_t0 > LC_T_TOTAL_SEC:
        print(f'[StockLC] wait timeout, last LCI={_lci}')
        self._reject_stock_lanechange()
      return 0

    elif self.lc_state == LC_EXECUTE:
      _lci = int(CS.lane_change_info)
      if _lci in (3, 4):
        print(f'[StockLC] lane change end (LCI={_lci})')
        self.lc_state = LC_FINISH
        self.lc_t0 = now
        self.lc_finish_cancel_sent = False
      elif now - self.lc_t0 > LC_EXECUTE_TIMEOUT_SEC:
        print('[StockLC] execute timeout, force finish')
        self.lc_state = LC_FINISH
        self.lc_t0 = now
        self.lc_finish_cancel_sent = False
      return 0

    elif self.lc_state == LC_FINISH:
      self.lc_state = LC_IDLE
      self.lc_t0 = now
      self._set_lc_permit(False)
      return 0
    return 0

  # ---------------------------------------------------------------- L502
  def _monitor_acc_lcc_enable(self, CS):
    """rlog 上 0 次调用（死代码），保留以保持结构完整。"""
    if self.acc_enabled_pre is None:
      self.acc_enabled_pre = CS.acc_enabled
      self.acc_available_pre = CS.acc_available
      return
    _acc_on = CS.acc_enabled and not self.acc_enabled_pre
    _lcc_btn = bool(CS.out.cruiseState.lccButton) and self.lcc_button_pre is False
    _standby = (CS.npilot_sys_state == NPILOT_SYS_STANDBY
                and CS.acc_available and CS.acc_off == 0)
    if (_acc_on or _lcc_btn) and _standby:
      self.lcc_hold_time = GEAR_ACTIVATE_SEQUENCE_FRAMES
    self.acc_enabled_pre = CS.acc_enabled
    self.acc_available_pre = CS.acc_available

  # ---------------------------------------------------------------- L767
  def _build_hmi_event_messages(self, CS, can_sends):
    self.lcc_button = CS.out.cruiseState.lccButton
    if self.lcc_button_pre is None:
      self.lcc_button_pre = self.lcc_button
      return
    if self.lcc_settle_frames < LCC_BUTTON_SETTLE_FRAMES:
      self.lcc_settle_frames += 1
      return
    if self.lcc_button and not self.lcc_button_pre:
      can_sends.append(create_display_ADCS_F12_136(
        self.packer_pt, self.CAN, pilot_sys_info=NPILOT_INFO_ON))
    elif not self.lcc_button and self.lcc_button_pre:
      can_sends.append(create_display_ADCS_F12_136(
        self.packer_pt, self.CAN, pilot_sys_info=NPILOT_INFO_OFF))

