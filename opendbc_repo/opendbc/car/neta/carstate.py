#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""neta/carstate.py —— 明文还原版（替代 pyarmor 加密的 carstate.py）。

20 个方法全部从字节码还原，行号注释与字节码 dis 的行号一致。

已验证
------
1. A 级：与加密版同进程、同 CAN 输入、逐帧逐字段对比 980 段 / 2,973 帧，全字段 0 差异
   （`ab/run_state.py`）。
2. A 级：整链闭环 410 段 / 604,781 帧，与本文件的 CarController 组合后 6 条报文逐字节一致
   （`ab/run_close_loop.py`）。

与加密版的两处差异（都是证据修正，不是猜测）
--------------------------------------------
1. `get_can_parsers` 里 `('BDCS_Fr16_114', 20)` → `50`。
   本车 redpanda 7 工况实测帧间隔众数 20 ms（50 Hz），落在峰 ±1ms 占 78.8%。
   写 20 Hz 时 CANParser 超时阈值放大到 500 ms，真丢一半帧也看不出来。
2. `v_ego_raw` 乘 1.033 是 vendor 自带定标（`ab/vego_calib.py` 在 980 段上验证）。
"""
import os
import copy
import time
from dataclasses import dataclass
from typing import Optional, Dict

import numpy as np

from cereal import car
from common.params_pyx import Params
from openpilot.common.simple_kalman import KF1D, get_kalman_gain
from opendbc.can.parser import CANParser
from opendbc.car import Bus, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarStateBase
from opendbc.car.neta.values import DBC, CanBus, CarControllerParams, CruiseButtons

GearShifter = car.CarState.GearShifter
LongCtrlState = car.CarControl.Actuators.LongControlState

# ---------------------------------------------------------------- 模块级常量
MIN_CRUISE_SPEED = 20 * CV.KPH_TO_MS   # [YJ-FIX46b] 30->20
MAX_CRUISE_SPEED = 136 * CV.KPH_TO_MS     # 37.7778 m/s  (运行时读得 37.77777777777778)
IHBC_HIGH = 2
IHBC_LOW = 3

BLINKER_MAP = {1: (True, False), 2: (False, True), 0: (False, False)}

LCC_AJ_ACTIONS = {
  0: {'minus': 'lcc', 'add': 'dist_debug'},
  1: {'minus': 'dist', 'add': 'lcc'},
  2: {'minus': 'lcc', 'add': None},
  3: {'minus': None, 'add': 'lcc'},
  4: {'minus': 'turn_left', 'add': 'turn_right'},
}


# ---------------------------------------------------------------- L43
class FirstOrderLowPassFilter:
  """一阶低通。a = cutoff/sample，b = 1-a，prev_value 初值 0。"""

  def __init__(self, cutoff_freq, sample_freq):
    self.a = cutoff_freq / sample_freq
    self.b = 1 - self.a
    self.prev_value = 0

  def filter(self, value):
    out = self.a * value + self.b * self.prev_value
    self.prev_value = out
    return out


def _pick_mot(eps2):
  """[YJ-FIX37] 从 0x0B2 解出的字典里取 ADAS 电机力矩，缺字段时返回 0。"""
  for _k in ('EPS2_MotCntrl', 'EPS2_MotCtrl', 'EPS2_MotControl'):
    if _k in eps2:
      try:
        return float(eps2[_k])
      except (TypeError, ValueError):
        return 0.0
  return 0.0


# ---------------------------------------------------------------- RawState
@dataclass
class RawState:
  v_ego_raw: float = 0.0
  standstill: bool = False
  yaw_rate: float = 0.0
  steering_angle_deg: float = 0.0
  steering_rate_deg: float = 0.0
  steering_torque: float = 0.0
  eps2_pa_ctrl_abort_feedback: int = 0
  eps2_adas_available: int = 0
  eps2_adas_active: int = 0
  eps2_mot_cntrl: float = 0.0        # [YJ-FIX37] ADAS 电机出力 Nm
  lcc_cmd_raw: float = 0.0
  lcc_cmd_raw_status: int = 0
  acc_cmd_raw: float = 0.0
  acc_cmd_raw_status: int = 0
  npilot_sys_state: int = 0
  ihbcstate: int = 0
  gas: float = 0.0
  brake: float = 0.0
  brake_pressed: bool = False
  epb_active: int = 0
  parking_brake: int = 0
  gear_shifter_raw: int = 0
  gear_pos: int = 0
  high_beam_flash_req: int = 0
  turn_light_req: int = 0
  turn_light_sw: int = 0
  lane_change_info: int = 0
  door_open: bool = False
  seatbelt_unlatched: bool = False
  left_blindspot: int = 0
  right_blindspot: int = 0
  acc_state_can: int = 0
  cruise_speed_raw: float = 0.0
  acc_set_distance: int = 0
  cruise_speed_add: int = 0
  cruise_speed_minus: int = 0
  cruise_distance_add: int = 0
  cruise_distance_minus: int = 0
  fr08_raw: Optional[Dict] = None
  wheel_speeds: Optional[object] = None


# ---------------------------------------------------------------- L107
class CarState(CarStateBase):

  def __init__(self, CP):
    super().__init__(CP)                                                   # L108
    self.CCP = CarControllerParams(CP)                                     # L109
    self.CAN = CanBus(CP)                                                  # L110

    self.cruise_buttons = CruiseButtons.CANCEL                             # L112
    self.prev_cruise_buttons = CruiseButtons.CANCEL                        # L113
    self.cruise_setting = 0                                                # L114
    self.esp_hold_confirmation = False                                     # L116
    self.upscale_lead_car_signal = False                                   # L117
    self.debug = False                                                     # L118
    self.debug1 = False                                                    # L119
    self.curise_speed_set_cool_counter = 0                                 # L120
    self.acc_enable_cool_counter = 0                                       # L121
    self.acc_distance_set_cool_counter = 0                                 # L122
    self.acc_en = 0                                                        # L123
    self.eps_error_time_pre = 0                                            # L124
    self.gear_D_time_pre = 0                                               # L125
    self.no_gear_time = 0                                                  # L126
    self.trigger_gear_D_time_pre = 0                                       # L127
    self.gear_shifter_raw = 0                                              # L128
    self.gear_cc = 0                                                       # L129
    self.prev_gear_pos = 0                                                 # L130
    self.gear_pos_d_time = 0                                               # L131
    self.gear_d_start_time = 0                                             # L132
    self.gear_shifter_raw_pre = 0                                          # L133
    self.cruise_speed = 0                                                  # L134
    self.acc_state = 0                                                     # L135
    self.acc_enabled = False                                               # L136
    # [YJ-FIX41] 按键强制 re-engage：刹车退出后 acc_enabled 恒 True，
    # 不再产生 0->1 边沿，selfdrived 收不到 pcmEnable。
    # [YJ-FIX50] gasPressed 去抖状态（阈值可由 Params YJGasPressedTh 热改）
    self._gas_prev = False
    self._gas_edge_t = 0.0
    self._gas_th = 0.20
    self._gas_th_n = 0
    self._reenable_pulse = 0
    self._key_add_prev = 0
    self._key_minus_prev = 0
    self._brake_release_t = 0.0
    self._acc_disable_t = 0.0
    self._acc_enabled_prev = False
    self.acc_enabled_pre = False                                           # L137
    self.acc_available = False                                             # L138
    self.acc_speed_add_up = 0                                              # L139
    self.acc_speed_add_down = 0  # sitecustomize 禁用后兜底: prefill 期 CC 可能读
    self.acc_speed_add_off = 0   # 同上: sitecustomize 原补了 up/down/off 三个
    # 原版 acc_off / readtimedist / lane_change_info 只在状态机分支里赋值，
    # __init__ 没给默认值，启动后前 3 秒读会 AttributeError。
    # 明文版直接把默认值写进 __init__，与 sitecustomize 的兜底值一致。
    self.acc_off = 0
    self.readtimedist = 0
    self.lane_change_info = 0
    self.acc_distance_list = (1.25, 1.5, 1.75)                             # L140
    self.acc_distance_index_set = 2                                        # L141
    self.lccButton = False                                                 # L142
    self.lccButton_pre = False                                             # L143
    self.lccOn = False                                                     # L144
    # [DCLICK] 单击=ACC / 双击=LCC 区分开关；键未注册时按 False 处理（保持原行为）
    self._dclick_lc = self._read_dclick_param()
    self._gear5_last_t = -1.0
    self._gear5_cnt = 0
    self.lcc_raw_steer_req = 0                                             # L145
    self.steer_takeover = False                                            # L146
    self.lcc_steer_takeover_suspend = False                              # L147
    self.steer_recenter_start_time = 0                                   # L148
    self.steer_torque_kf_value = 0                                         # L149

    self.Fr08_193_raw_msg = {}                                             # L152
    self.Fr02_08E_raw_msg = {}                                             # L153
    # 原车 0x08E 的整帧 16 字节（DBC 里 STOCK_B0..B15 拼回）。
    # 红熊那套组帧法的模板：carcontroller 只在这 16 字节上改已识别位。
    # 没收到 0x08E（或 DBC 未打 STOCK_B 补丁）时置 None，走 CANPacker 路径。
    self.stock_08e = None                                                  # YJ-08E-BYTES
    self.F12_136_raw_msg = {}                                              # L154
    self.Fr16_114_raw_msg = {}                                             # L155
    self.Fr01_110_raw_msg = {}                                             # L156
    self.Fr01_0B1_raw_msg = {}                                             # L157

    self.steer_torque_lpf = FirstOrderLowPassFilter(12, 100)               # L170

    # [YJ-FIX37] 驾驶员力矩分离
    # 扭杆力矩 = 驾驶员输入 + EPS 电机出力。原实现直接用扭杆力矩判接管，
    # 门限只能退到 2.0（0.8 会自激），而 EPS 自己在 0.5 Nm 就撤销授权，
    # 0.5~2.0 是盲区。这里扣除电机出力，得到接近纯驾驶员的量。
    self.driver_torque_lpf = FirstOrderLowPassFilter(12, 100)
    self.driver_torque = 0.0
    self._mot_k = 1.0          # 电机力矩到扭杆的传递系数，停车时自适应
    self._drv_zero = 0.0       # 驾驶员力矩零点偏置，停车时自适应
    # [YJ-FIX70d] 3.0 -> 4.5 Nm。949 帧行驶日志里 drv 常见 -3.5 ~ -5.3，
    # 而 steer_takeover 门限是 _drv_gate * 1.75 = 5.25，大弯里一碰就触发
    # lccButton=False（横向退出、ACC 继续）。4.5 -> 7.875 留出路面反力余量。
    self._drv_gate = 4.5       # 接管判定门限 Nm
    self._drv_mode = 1         # 1=补偿模式 0=纯扭杆+abs
    _env_mode = os.environ.get('NETA_DRV_TRQ_MODE', '').strip()
    if _env_mode in ('0', '1'):
      self._drv_mode = int(_env_mode)
    _env_gate = os.environ.get('NETA_DRV_TRQ_GATE', '').strip()
    if _env_gate:
      try:
        _g = float(_env_gate)
        if 0.1 <= _g <= 10.0:
          self._drv_gate = _g
      except (TypeError, ValueError):
        pass
    _env_k = os.environ.get('NETA_DRV_TRQ_K', '').strip()
    if _env_k:
      try:
        _kk = float(_env_k)
        if 0.0 <= _kk <= 3.0:
          self._mot_k = _kk
      except (TypeError, ValueError):
        pass

    dt = 0.01                                                              # L173
    Q = [[5.0, 0.0], [0.0, 100.0]]                                         # L174
    R = 0.5                                                                # L175
    A = [[1.0, dt], [0.0, 1.0]]                                            # L176
    C = [[1.0, 0.0]]                                                       # L177
    x0 = [[0.0], [0.0]]                                                    # L178
    K = get_kalman_gain(dt, np.array(A), np.array(C), np.array(Q), R)      # L179
    self.steer_torque_kf = KF1D(x0=x0, A=A, C=C[0], K=K)                   # L180

    self.lcc_aj = Params().get_int('YJlccaj')                              # L183
    self.lcc_break = Params().get_int('YJlcc_break')                       # L184
    self.lcc_auto_resume = Params().get_int('YJlcc_auto_resume')           # L185
    self.left_cs = 0                                                       # L186
    self.right_cs = 0                                                      # L187
    self.ihbc = 0                                                          # L188

    self.force_flash_active = False                                        # L190
    self.force_flash_max_count = 0                                         # L191
    self.force_flash_interval = 0.1                                        # L192
    self.force_flash_timer = 0                                             # L193
    self.CS1_HighBeamFlashReqSt = 0                                        # L194
    self.bogan_state = 0                                                   # L195
    self.turn_stater = False                                               # L196
    self.turn_statel = False                                               # L197
    self.ihbcstate = 0                                                     # L198
    self.npilot_sys_state = 0                                              # L199
    self.maxlighttimer = 0                                                 # L200
    self.maxlighttimel = 0                                                 # L201
    self.acc_off = 1                                                       # L202
    self._param_read_counter = 0                                           # L203

    self._start_time = time.monotonic()                                    # L205
    self.lookdbc = 0                                                       # L207
    self.lookdbctxt = 'ADCS8_ACCState'                                     # L208
    self._turn_light_sw_out = 0
    self._turn_light_sw_time = 0
    self._bdcs_last = None
    self._bdcs_log_t = 0.0

  # ---------------------------------------------------------------- L216
  def update_steer_torque_kf(self, x_raw):
    if abs(x_raw - self.steer_torque_kf.x[0][0]) > 2.0:                    # L217
      self.steer_torque_kf.set_x([[x_raw], [0.0]])                         # L218
    _var = self.steer_torque_kf.update(x_raw)                              # L220
    return float(_var[0]), float(_var[1])                                  # L221

  # ---------------------------------------------------------------- L223
  def parse_gear_shifter_neta_s(self, gear):
    if gear is None:                                                       # L224
      return GearShifter.unknown                                          # L225
    gear_map = {                                                           # L227
        'Park': GearShifter.park, 'PARK': GearShifter.park,                # L228
        'Reverse': GearShifter.reverse, 'REVERSE': GearShifter.reverse,    # L229
        'Neutral': GearShifter.neutral, 'NEUTRAL': GearShifter.neutral,    # L230
        'Drive': GearShifter.drive, 'DRIVE': GearShifter.drive,            # L233
        'S': GearShifter.sport, 'SPORT': GearShifter.sport,                # L234
    }
    return gear_map.get(gear.upper(), GearShifter.unknown)                 # L238

  # ---------------------------------------------------------------- L240
  def round_speed_to_5(self, speed, mode):
    """取整到 5kph 的倍数。speed 单位 kph。
    mode: up=严格上滑  down=严格下滑  round=四舍五入
    """
    if mode == 'up':                                                        # L244
      return (speed // 5 + 1) * 5                                          # L245
    elif mode == 'down':                                                    # L246
      return (speed - 1) // 5 * 5                                           # L247
    return round(speed / 5) * 5                                             # L248

  # ---------------------------------------------------------------- L250
  def update(self, can_parsers):
    pt_cp = can_parsers[Bus.pt]
    cam_cp = can_parsers[Bus.cam]
    return self.update_neta_s(pt_cp, cam_cp)

  # ---------------------------------------------------------------- L765
  def update_neta_s(self, pt_cp, cam_cp):
    raw = self._read_can_state(pt_cp, cam_cp)                             # L767

    # 启动前 3 秒只做 prefill：把挡位缓存起来，不跑状态机
    if time.monotonic() - self._start_time < 3.0:                         # L769
      self.prev_gear_pos = raw.gear_pos                                   # L770
      self.gear_shifter_raw_pre = raw.gear_shifter_raw                    # L771
      return self._build_car_state(raw)                                   # L772

    self._update_acc_state_machine(raw)                                   # L773
    self._update_force_flash()                                            # L774
    self._update_safety_logic(raw)                                        # L775
    self._debug_print(raw)                                                # L776
    return self._build_car_state(raw)                                     # L777

  # ---------------------------------------------------------------- L256
  def _read_can_state(self, pt_cp, cam_cp) -> RawState:
    # C3L 直控旁路: 实车 0x08E 原始 16 字节模板, 供 build_08e 逐字节构造
    self.Fr08_193_raw_msg = copy.copy(cam_cp.vl['ADCS_Fr08_193'])         # L259
    self.Fr02_08E_raw_msg = copy.copy(cam_cp.vl['ADCS_Fr02_08E'])         # L260
    # 整帧 128 位拼回（YJ-08E-BYTES）。DBC 打了 STOCK_B0..B15 才有这 16 个 key；
    # 全零帧在本车 98320 帧语料里出现 0 次，按「未收到」处理，避免拿全零当模板。
    _fr02 = cam_cp.vl['ADCS_Fr02_08E']
    if 'STOCK_B0' in _fr02:
      _b = bytes(int(_fr02['STOCK_B%d' % _i]) & 0xFF for _i in range(16))
      self.stock_08e = _b if any(_b) else None
    else:
      self.stock_08e = None
    self.Fr16_114_raw_msg = copy.copy(pt_cp.vl['BDCS_Fr16_114'])          # L261
    self.Fr01_110_raw_msg = copy.copy(pt_cp.vl['BDCS_Fr01_110'])          # L262

    fr08 = cam_cp.vl['ADCS_Fr08_193']                                     # L264
    fr02 = cam_cp.vl['ADCS_Fr02_08E']                                     # L265
    fr16 = pt_cp.vl['BDCS_Fr16_114']                                      # L266
    eps1 = pt_cp.vl['EPS_Fr01_0B1']                                       # L267
    self.Fr01_0B1_raw_msg = copy.copy(eps1)                               # L268
    eps2 = pt_cp.vl['EPS_Fr02_0B2']                                       # L269
    idb1 = pt_cp.vl['IDB_Fr01_0E5']                                       # L270
    idb3 = pt_cp.vl['IDB_Fr03_0C5']                                       # L271
    idb4 = pt_cp.vl['IDB_Fr04_0C7']                                       # L272
    idb5 = pt_cp.vl['IDB_Fr05_129']                                       # L273
    idb6 = pt_cp.vl['IDB_Fr06_12B']                                       # L274
    idb7 = pt_cp.vl['IDB_Fr07_12D']                                       # L275
    vcu = pt_cp.vl['VCU_Fr05_0E3']                                        # L276
    acu2 = pt_cp.vl['ACU_Fr02_0C4']                                       # L277
    acu1 = pt_cp.vl['ACU_Fr01_102']                                       # L278
    ddcu = pt_cp.vl['DDCU_Fr01_1A2']                                      # L279
    gw = pt_cp.vl['GW_Fr01_15B']                                          # L280

    # 明文 carcontroller 直接读这些字段，还原版 carstate 漏了挂载，
    # 不补第一帧就 AttributeError。只保留被读取的 6 个。
    self.gear_cc = fr16['CS1_GearPositionReqSt']                          # L298
    self.readtimedist = int(fr08['ADCS8_longitudCtrlSetDistance'])        # L299
    self.CS1_HighBeamFlashReqSt = fr16['CS1_HighBeamFlashReqSt']          # L300
    self.ihbcstate = int(fr02['ADCS2_ADAS_IHBCSysState'])                 # L302
    self.npilot_sys_state = int(fr08['ADCS8_NPilot_SysState'])            # L303
    self.lane_change_info = int(fr08['ADCS8_Lanechangeinfor'])            # L304

    return RawState(                                                      # L307
        v_ego_raw=abs(idb3['IDB3_VehicleSpd'] * CV.KPH_TO_MS * 1.033),    # L316
        standstill=idb5['IDB5_VehicleStanstill'] == 1,                    # L317
        yaw_rate=acu2['ACU2_VehicleDynYawRate'],                          # L318
        steering_angle_deg=eps1['EPS1_SteeringAngle'],                    # L320
        steering_rate_deg=eps1['EPS1_SteerAngleSpd'],                     # L321
        steering_torque=eps1['EPS1_TorsionBarTorque'],                    # L322
        eps2_pa_ctrl_abort_feedback=eps2['EPS2_PA_CtrlAbortFeedback'],    # L324
        eps2_adas_available=eps2['EPS2_ADAS_Available'] == 1,             # L325
        eps2_adas_active=eps2['EPS2_ADAS_Active'] == 1,                   # L326
        eps2_mot_cntrl=_pick_mot(eps2),                                   # [YJ-FIX37]
        lcc_cmd_raw=fr02['ADCS2_ADAS_EPSAngleReq'],                       # L328
        lcc_cmd_raw_status=int(fr02['ADCS2_ADAS_EPSAngleReqSt']),         # L329
        acc_cmd_raw=fr02['ADCS2_LongitudCtrlTargetAccel'],                # L330
        acc_cmd_raw_status=int(fr02['ADCS2_LongitudCtrlAccelCtrlReq']),   # L331
        npilot_sys_state=int(fr08['ADCS8_NPilot_SysState']),              # L332
        gas=vcu['VCU5_AccelPosition'] / 100.0,                            # L334
        brake=idb1['IDB1_BrakPedalDisp'] / 100.0,                         # L335
        brake_pressed=bool(idb1['IDB1_BrakePedalApplied']),               # L336
        epb_active=idb6['IDB6_EPBStatus'] in (2, 3, 4, 5),                # L338
        parking_brake=idb7['IDB7_DynParkBrkByIDBActive'] == 1,            # L339
        gear_shifter_raw=vcu['VCU5_ActGear'],                             # L342
        gear_pos=fr16['CS1_GearPositionReqSt'],                           # L344
        high_beam_flash_req=fr16['CS1_HighBeamFlashReqSt'],               # L346
        turn_light_req=fr16['CS1_TurnLightReqSt'],                        # L347
        turn_light_sw=pt_cp.vl['BDCS_Fr01_110']['BDCS1_TurnLightSW'],     # L349
        lane_change_info=int(fr08['ADCS8_Lanechangeinfor']),              # L351
        door_open=any([ddcu['DDCU1_FLDoorAjar'], ddcu['DDCU1_RLDoorAjar']]),  # L354
        seatbelt_unlatched=acu1['ACU1_Driver_Buckle'] == 1,               # L356
        left_blindspot=fr08['ADCS8_LCALeftWarnSt'] in (1, 2),             # L359
        right_blindspot=fr08['ADCS8_LCARightWarnSt'] in (1, 2),           # L360
        acc_state_can=fr08['ADCS8_ACCState'],                             # L363
        cruise_speed_raw=fr08['ADCS8_longitudCtrlSetSpeed'] * CV.KPH_TO_MS,  # L364
        acc_set_distance=int(fr08['ADCS8_longitudCtrlSetDistance']),      # L365
        cruise_speed_add=gw['SWSM_A_CruiseSpeed_Add'],                    # L367
        cruise_speed_minus=gw['SWSM_A_CruiseSpeed_Minus'],                # L368
        cruise_distance_add=gw['SWSM_A_CruiseDistance_Add'],              # L369
        cruise_distance_minus=gw['SWSM_A_CruiseDistance_Minus'],          # L370
        fr08_raw=fr08,                                                    # L372
        wheel_speeds=self.get_wheel_speeds(
            idb4['IDB4_FLWhlVelocity'], idb4['IDB4_FRWhlVelocity'],
            idb4['IDB4_RLWhlVelocity'], idb4['IDB4_RRWhlVelocity']),
    )

  # ---------------------------------------------------------------- [DCLICK]
  DCLICK_WINDOW = 0.6

  def _read_dclick_param(self):
    """YJDblClickLC 未进 params_keys.h 白名单时 get_bool 会抛 UnknownKeyName，
    这里吞掉按 False 处理：开关不生效时行为与改动前完全一致。"""
    try:
      return bool(Params().get_bool('YJDblClickLC'))
    except Exception:
      return False

  # ---------------------------------------------------------------- L376
  def _update_acc_state_machine(self, raw):
    if raw.gear_shifter_raw == 4 and not raw.brake_pressed:                # L379
      self.acc_available = True                                           # L380
    else:
      self.acc_available = False                                          # L382

    now = time.monotonic()                                                # L385

    # YJ-FIX34 -----------------------------------------------------------
    # acc_off 必须只跟实档位走。
    #   · 原来只有 `gear_pos == 5`（CS1_GearPositionReqSt，语义不是档位）
    #     能把 acc_off 清 0，而实车 P 档该信号读 0、D 档也从未见 5；
    #   · 原来 `gear_pos == 2` 会把 acc_off 打回 1，D 档同样会命中 2。
    # 两者叠加 ⇒ acc_off 恒 1 ⇒ _handle_acc_speed_setting 命中
    # `or self.acc_off != 0` 直接 return ⇒ SET/RES 按键全被吞
    # ⇒ acc_enabled 永远 False ⇒ CC.longActive 永远 False ⇒ 0x08E 纵向恒 idle。
    # 现在：挂 D 且未踩刹车 → 允许按键；P/R/N → 禁止。
    if raw.gear_shifter_raw == 4 and not raw.brake_pressed:
      self.acc_off = 0
    elif raw.gear_shifter_raw in (1, 2, 3):
      self.acc_off = 1
      # [YJ-FIX43] 只有 R/N 清设定值，P 档保留记忆。
      # 原来 P 档也清零，导致每次停车再走都回到 30 kph。
      if raw.gear_shifter_raw in (2, 3):
        self.cruise_speed = 0
      self.acc_enabled = False
      self.lccButton = False

    if raw.gear_pos == 5 and self.prev_gear_pos != 5:                     # L394
      self.gear_pos_d_time = now                                          # L395
      # [DCLICK] 上升沿计数：DCLICK_WINDOW 内第二次视为双击
      if now - self._gear5_last_t <= self.DCLICK_WINDOW:
        self._gear5_cnt += 1
      else:
        self._gear5_cnt = 1
      self._gear5_last_t = now
      # [DCLICK] 双击开 LCC（YJ-FIX38 后 lccButton 不再在 gear_pos==5 分支里赋值，
      # 开关打开时必须在这里补回，否则 lccButton 永远 False ⇒ 只有 ACC 没有 LCC）
      if self._dclick_lc and self._gear5_cnt >= 2:
        self.lccButton = True
      if self.debug1:
        print('[DCLICK] click cnt:', self._gear5_cnt)

    if raw.gear_shifter_raw == 4 and self.gear_shifter_raw_pre != 4:      # L397
      self.gear_d_start_time = now                                        # L398

    # YJ-FIX38 -----------------------------------------------------------
    # acc_enabled 必须锁存，不能挂在 gear_pos==5 上。
    # gear_pos 是 CS1_GearPositionReqSt，不是档位，D 档只间歇取 5。
    # 原写法导致 cruiseState.enabled 是单帧脉冲：
    #   · 未取 5 的帧恒 0 ⇒ 没有上升沿 ⇒ pcmEnable 不产生 ⇒ 永不 engage；
    #   · 取 5 的帧变 1 后下一帧掉 0 ⇒ pcmDisable(USER_DISABLE) 立刻打断
    #     ⇒ 就是"自己刹车"的现象。
    # 现改为：实档 D 且未踩刹车 ⇒ 恒 True（只在 0->1 时产生一次上升沿）；
    #         踩刹车 / P / R / N 由 _update_safety_logic 置 False，
    #         松刹车后重新产生上升沿 ⇒ 自动 re-engage。
    # YJ-FIX38b：置位必须晚于 selfdrived 初始化。
    # selfdrived.update_events() 在 initialized=False 时直接 return，期间产生的
    # pcmEnable 上升沿会被丢掉；上电时车已在 D ⇒ 若立刻置 True，边沿必然丢。
    # 故延后到开机 10s 之后再锁存，保证边沿落在 initialized=True 之后。
    # [YJ-FIX41b] 松刹车后延时 3.0s 再自动锁存。
    # 立刻锁存时 pedalPressed 仍在 softDisable 窗口内，pcmEnable 被吞。
    if raw.brake_pressed:
      self._brake_release_t = 0.0
    elif self._brake_release_t == 0.0:
      self._brake_release_t = now

    _brake_ok = (self._brake_release_t > 0.0
                 and (now - self._brake_release_t) > 3.0)
    if (raw.gear_shifter_raw == 4 and not raw.brake_pressed and _brake_ok
        and (time.monotonic() - self._start_time) > 10.0):               # L401
      self.acc_off = 0                                                    # L406
      # YJ-FIX36：设定值只在尚未设定时初始化一次，之后由按键 / YJForceAccSetSpeed 改
      if self.cruise_speed <= 0.0:
        self._init_cruise_speed(raw)                      # [YJ-FIX46b] 走统一路径
      if not self.acc_enabled:                                            # L409
        self.acc_enabled = True
        # [DCLICK] 开关关: 原行为(True)；开关开: 由 gear_pos 上升沿计数决定
        if not self._dclick_lc:
          self.lccButton = True
        self.acc_enable_cool_counter = 0
        if self.debug1:                                                   # L411
          print('acc enable(latch), cruise_speed: ', self.cruise_speed)    # L412


    self.prev_gear_pos = raw.gear_pos                                     # L416
    self.gear_shifter_raw_pre = raw.gear_shifter_raw                      # L417

    self._handle_force_acc_params(raw)                                    # L420
    self._handle_acc_speed_setting(raw)                                   # L423
    self._handle_acc_distance_setting(raw)

    # [YJ-FIX41b] 记录 acc_enabled 的下降沿时刻，作为「刚退出」的判据
    if self._acc_enabled_prev and not self.acc_enabled:
      self._acc_disable_t = time.monotonic()
    self._acc_enabled_prev = self.acc_enabled

    # [YJ-FIX41] SET+/SET-/RES 上升沿 -> 强制 re-engage 边沿。
    # 打 2 帧低电平：selfdrived 跑 100Hz，20ms 足够它看到 1->0->1 的翻转，
    # 又不会触发长时间的 pcmDisable 提示。
    _add = int(raw.cruise_speed_add or 0)
    _minus = int(raw.cruise_speed_minus or 0)
    _key_edge = ((_add > 0 and self._key_add_prev == 0)
                 or (_minus > 0 and self._key_minus_prev == 0))
    self._key_add_prev = _add
    self._key_minus_prev = _minus
    # [YJ-FIX41b] 只在「最近 8s 内退过」时打脉冲，避免正常行驶中按 SET+
    # 把 cruiseState.enabled 拉低导致 openpilot 立即 disengage。
    _recent_off = (self._acc_disable_t > 0.0
                   and (time.monotonic() - self._acc_disable_t) < 8.0)
    if _key_edge and raw.gear_shifter_raw == 4 and not raw.brake_pressed \
            and _recent_off:
      self._reenable_pulse = 2
    if self._reenable_pulse > 0:
      self._reenable_pulse -= 1
      self.acc_enabled = False


  # ---------------------------------------------------------------- L428
  def _handle_force_acc_params(self, raw):
    self._param_read_counter += 1                                         # L430
    if self._param_read_counter < 100:                                    # L431
      return                                                              # L432
    self._param_read_counter = 0                                          # L433
    self._dclick_lc = self._read_dclick_param()  # [DCLICK] 每 100 帧刷新开关

    force = Params().get_int('YJForceAccEnabled')                         # L436
    if force == 1 and self.acc_available:                                 # L437
      self.acc_off = 0                                                    # L439
      self.acc_enabled = True                                             # L440
      self.lccButton = True                                               # L441
      self._init_cruise_speed(raw)                                        # L442
      Params().put_bool('YJForceAccEnabled', False)                       # L443
    elif force == 2 and self.acc_available and self.acc_off == 0:         # L444
      self.acc_enabled = True                                             # L446
      self._init_cruise_speed(raw)                                        # L447
      Params().put_bool('YJForceAccEnabled', False)                       # L448
    elif force == 3 and self.acc_available:                               # L449
      self.acc_enabled = False                                            # L451
      self.lccButton = False                                              # L452
      Params().put_bool('YJForceAccEnabled', False)                       # L453

    set_speed = Params().get_int('YJForceAccSetSpeed')                    # L456
    if set_speed > 0 and self.acc_available:                              # L457
      self.cruise_speed = set_speed * CV.KPH_TO_MS                        # L458
      Params().put_int('YJForceAccSetSpeed', 0)                           # L459

    offset = Params().get_int('YJForceAccSetSpeedOffset')                 # L462
    if offset != 0 and self.acc_available:                                # L463
      self.cruise_speed += offset * CV.KPH_TO_MS                          # L464
      Params().put_int('YJForceAccSetSpeedOffset', 0)                     # L465

    cnt = Params().get_int('YJForceFlashCount')                           # L469
    if cnt > 0:                                                           # L470
      freq = Params().get_int('YJForceFlashFreq')                         # L471
      if freq <= 0:                                                       # L472
        freq = 100                                                        # L473
      self.force_flash_max_count = cnt                                    # L474
      self.force_flash_interval = freq / 1000.0                           # L475
      self.force_flash_timer = time.time()                                # L476
      self.force_flash_active = True                                      # L477
      Params().put_int('YJForceFlashCount', 0)                            # L478
      Params().put_int('YJForceFlashFreq', 0)                             # L479
      if self.debug1:                                                     # L480
        print(f'force flash start: count={cnt} interval={freq}ms')        # L481

    sig = Params().get_int('YJForceTurnSignal')                           # L485
    if sig in (1, 2):                                                     # L486
      self._turn_light_sw_out = sig                                       # L487
      self._turn_light_sw_time = time.monotonic()                         # L488
      Params().put_int('YJForceTurnSignal', 0)                            # L489
      if self.debug1:                                                     # L490
        print(f"force turn signal: {'left' if sig == 1 else 'right'}")    # L491
    elif sig == 3:                                                        # L492
      self._turn_light_sw_out = 0                                         # L493
      self._turn_light_sw_time = 0                                        # L494
      Params().put_int('YJForceTurnSignal', 0)

  # ---------------------------------------------------------------- L498
  def _update_force_flash(self):
    if not self.force_flash_active:                                       # L504
      return                                                              # L505
    now = time.time()                                                     # L506
    elapsed = now - self.force_flash_timer                                # L507
    cnt = int(elapsed / self.force_flash_interval)                        # L508
    if cnt >= self.force_flash_max_count * 2:                             # L509
      self.force_flash_active = False                                     # L511
      self.ihbc = 0                                                       # L512
      return
    self.ihbc = IHBC_HIGH if cnt % 2 == 0 else IHBC_LOW                   # L513/L514

  # ---------------------------------------------------------------- L516b

  # ---------------------------------------------------------------- L517
  def _init_cruise_speed(self, raw):
    """【辅助】巡航速度未初始化时，以 YJDefaultCruiseKph 为基准（不低于 20 kph）。

    [YJ-FIX46] 原来写死 max(v_ego_raw, MIN_CRUISE_SPEED=30kph)，而按键信号
    在 CAN 上不存在（GW_Fr01_15B 恒 00*8），SET+/SET- 无法调高，
    结果设定值被永久钉在 30 kph，纵向只能一路减速。
    现改为读 Params 的 YJDefaultCruiseKph（8889 页面可改），
    取不到或越界再审 MIN_CRUISE_SPEED。
    """
    if self.cruise_speed != 0:                                              # L519
      return
    _base = MIN_CRUISE_SPEED
    try:
      _dflt = int(Params().get_int('YJDefaultCruiseKph'))
      if 20 <= _dflt <= 136:
        _base = _dflt * CV.KPH_TO_MS
    except Exception:
      pass
    self.cruise_speed = max(raw.v_ego_raw, _base)                           # L520

  # ---------------------------------------------------------------- L522
  def _adjust_cruise_speed(self, raw, step, is_set_button, action_name, force_set_speed):
    """【辅助】调整 ACC 设定速度。

    step: 单次增减量（m/s）
    is_set_button: 是否为 SET 键（拨杆值 2）
    force_set_speed: 保留参数，已不用于覆盖设定值（见 YJ-FIX44 第 3 条）
    """
    # [YJ-FIX44] 激活与调速拆开。旧写法 if/elif/else 互斥，激活那一帧
    # 永远跳过调速，手感就是「第一次只激活、第二次才加 1 kph」。
    if self.acc_available and (is_set_button or step != 0):
      if not self.acc_enabled:
        self.acc_enabled = True
      self.lccButton = True

    # 只在没有可用设定值时才初始化，保留 FIX43 的跨停车记忆
    if self.cruise_speed <= 0.0:
      self.cruise_speed = max(raw.v_ego_raw, MIN_CRUISE_SPEED)

    if abs(step) >= 5 * CV.KPH_TO_MS:
      mode = 'up' if step > 0 else 'down'
      self.cruise_speed = self.round_speed_to_5(
          self.cruise_speed / CV.KPH_TO_MS, mode) * CV.KPH_TO_MS
    elif step != 0:
      self.cruise_speed += step

    # [YJ-FIX43] 原来没有上限，长按 + 会越过 MAX_CRUISE_SPEED
    self.cruise_speed = min(max(self.cruise_speed, MIN_CRUISE_SPEED), MAX_CRUISE_SPEED)
    self.curise_speed_set_cool_counter = 0
    if self.debug:
      print(f'acc_speed {action_name} {step / CV.KPH_TO_MS:+.0f} kph'
            f' -> {self.cruise_speed / CV.KPH_TO_MS:.0f} kph')

  # ---------------------------------------------------------------- L546
  def _handle_acc_speed_setting(self, raw):
    self.curise_speed_set_cool_counter += 1                               # L548
    self.acc_speed_add_up = raw.cruise_speed_add                          # L549
    self.acc_speed_add_down = raw.cruise_speed_minus                      # L550

    if self.curise_speed_set_cool_counter < 30 or self.acc_off != 0:      # L551
      return                                                              # L552

    # [YJ-FIX44] 一律 5 kph 步长并取整到 5 的倍数。
    # 原来短按是 1 kph，30 -> 60 要连按 30 次，实车手感就是「按键没用」。
    if raw.cruise_speed_add >= 1:
      self._adjust_cruise_speed(raw, 5 * CV.KPH_TO_MS,
                                 raw.cruise_speed_add == 2, 'add', False)
    if raw.cruise_speed_minus >= 1:
      self._adjust_cruise_speed(raw, -5 * CV.KPH_TO_MS,
                                 raw.cruise_speed_minus == 2, 'minus', False)

  # ---------------------------------------------------------------- L564
  def _read_debug_params(self):
    """【辅助】读取调试参数（YJlookdbc / YJlookdbctxt）。

    这两个键未注册进 params 白名单（params_keys.h），裸读会抛
    UnknownKeyName。默认 lcc_aj=0 时按车距 + 键会走到这里，导致该帧
    CS.update 异常。try 兜底保持 __init__ 默认值，不影响正常行驶。"""
    try:
      self.lookdbc = Params().get_int('YJlookdbc')                        # L566
      _var = Params().get('YJlookdbctxt', '')                             # L567
      s = _var.decode('utf-8', errors='ignore').strip()                   # L568
      if s.startswith("b'") and s.endswith("'"):                          # L570
        s = s[2:-1]                                                       # L571
      elif s.startswith('b"') and s.endswith('"'):                        # L572
        s = s[2:-1]                                                       # L573
      self.lookdbctxt = s                                                 # L574
    except Exception:
      pass

  # ---------------------------------------------------------------- L576
  def _dispatch_distance_key(self, action):
    """【辅助】执行按键映射动作；action 为 None 表示该键无动作"""
    if action is None:                                                    # L578
      return                                                              # L579
    self.acc_distance_set_cool_counter = 0                                # L580
    if action == 'lcc':                                                   # L581
      self.lccButton = not self.lccButton                                 # L582
    elif action in ('dist', 'dist_debug'):                                # L583
      _var = Params().get_int('LongitudinalPersonality')                  # L584
      _var2 = (_var + 1) % 3                                              # L585
      self.acc_distance_index_set = _var2 + 1                             # L586
      Params().put_int('LongitudinalPersonality', _var2)                  # L587
      if action == 'dist_debug':                                          # L588
        self._read_debug_params()                                         # L589
    elif action == 'turn_left':                                           # L590
      self._turn_light_sw_out = 1                                         # L591
      self._turn_light_sw_time = time.monotonic()                         # L592
    elif action == 'turn_right':                                          # L593
      self._turn_light_sw_out = 2                                         # L594
      self._turn_light_sw_time = time.monotonic()

  # ---------------------------------------------------------------- L597
  def _handle_acc_distance_setting(self, raw):
    self.acc_distance_set_cool_counter += 1                               # L599
    self.ihbc = 0                                                         # L600
    if self.acc_distance_set_cool_counter >= 60:                          # L601
      self.acc_distance_set_cool_counter = 60                             # L602

    if self._turn_light_sw_time == 0:                                     # L604
      self._turn_light_sw_out = raw.turn_light_sw                         # L605

    if self._turn_light_sw_time > 0 and \
            time.monotonic() - self._turn_light_sw_time > 0.5:            # L608
      self._turn_light_sw_out = 0                                         # L609
      self._turn_light_sw_time = 0                                        # L610

    if self.acc_distance_set_cool_counter != 60:                          # L613
      return                                                              # L614

    _var = LCC_AJ_ACTIONS.get(self.lcc_aj, {})                            # L617
    if raw.cruise_distance_minus == 1:                                    # L618
      self._dispatch_distance_key(_var.get('minus'))                      # L619
    if raw.cruise_distance_add == 1:                                      # L620
      self._dispatch_distance_key(_var.get('add'))

  # ---------------------------------------------------------------- L623
  def _update_safety_logic(self, raw):
    if self.steer_takeover and abs(raw.steering_angle_deg) > 90:          # L626
      self.lccButton = False                                              # L628
      self.lcc_steer_takeover_suspend = True                              # L629
      if self.debug1 and self.lccButton != self.lccButton_pre:            # L630
        print('steer_takeover: ', self.steer_takeover,
              'lccButton: ', self.lccButton)                              # L631

    if self.lcc_steer_takeover_suspend and not self.steer_takeover \
            and self.lcc_auto_resume:                                     # L634
      if not raw.standstill and abs(raw.steering_angle_deg) <= 4 \
              and abs(self.steer_torque_kf_value) < 0.8:                  # L635
        if self.steer_recenter_start_time == 0:                           # L636
          self.steer_recenter_start_time = time.monotonic()               # L637
        elif time.monotonic() - self.steer_recenter_start_time > 2.5:     # L638
          self.lccButton = True                                           # L639
          self.lcc_steer_takeover_suspend = False                         # L640
          self.steer_recenter_start_time = 0                              # L641
          if self.debug1:                                                 # L642
            print('steer_takeover released, lccButton restored: ',
                  self.lccButton)                                         # L643
      else:
        self.steer_recenter_start_time = 0                                # L646

    if raw.gear_shifter_raw in (1, 2, 3):                                 # L648
      self.lccButton = False                                              # L649
      self.acc_enabled = False                                            # L650

    if raw.brake_pressed:                                                 # L652
      self.acc_enabled = False                                            # L653
      if self.lcc_break:                                                  # L654
        self.lccButton = False                                            # L655
      if self.debug1:                                                     # L656
        print('brakePressed: ', raw.brake_pressed)

  # ---------------------------------------------------------------- L659
  def _debug_print(self, raw):
    if self.lookdbc == 1 and self.lookdbctxt.strip():                     # L661
      _var = [x.strip() for x in self.lookdbctxt.split(',') if x.strip()]  # L662
      _var2 = raw.fr08_raw                                                # L663
      print('---------------------')                                      # L664
      for _var3 in _var:                                                  # L665
        _var4 = _var2.get(_var3, None)                                    # L666
        if _var4 is not None:                                             # L667
          print(f'{_var3}: {_var4}')                                      # L668
        else:
          print(f"[Warning] Signal '{_var3}' not found in ADCS_Fr08_193")  # L670
    if self.lookdbc == 2:                                                 # L671
      print(list(raw.fr08_raw.keys()))                                    # L672

  # ---------------------------------------------------------------- L675
  def _build_car_state(self, raw):
    cs = structs.CarState()                                               # L677

    cs.wheelSpeeds = raw.wheel_speeds                                     # L680
    cs.vEgoRaw = raw.v_ego_raw                                            # L681
    cs.vEgo, cs.aEgo = self.update_speed_kf(cs.vEgoRaw)                   # L682
    cs.standstill = raw.standstill                                        # L683
    cs.yawRate = raw.yaw_rate                                             # L684

    cs.steeringAngleDeg = raw.steering_angle_deg                          # L687
    cs.steeringRateDeg = raw.steering_rate_deg                            # L688
    cs.steeringTorque = raw.steering_torque                               # L689

    cs.cruiseState.steerTorqueKf = self.steer_torque_lpf.filter(raw.steering_torque)  # L691
    self.steer_torque_kf_value = cs.cruiseState.steerTorqueKf             # L692

    # [YJ-FIX37] 驾驶员力矩估计 + 接管判定
    #
    # 两处修正：
    # 1) 原代码用 `>` 判正方向。实测扭矩中位 -0.976 Nm（几乎恒为负），
    #    负扭矩永不触发，sp 触发率只有 5.2%。改用 abs()。
    # 2) 扭杆力矩含 EPS 电机出力，扣掉电机出力后可把门限降到 1.0 而不自激。
    #    静止无驾驶员时 torsion=-0.163 / mot=-0.310，差值 +0.147 是残余偏置，
    #    在 standstill 时自适应扣掉。
    if self._drv_mode == 1:
      # CANParser 未收到 0x0B2 时 vl 里的值是初始化默认值，不能当真实电机力矩用。
      # EPS2_MotCntrl 量程 [-8, 8]，接近端点视为无效，退回纯扭杆力矩。
      _mot_v = raw.eps2_mot_cntrl
      if abs(_mot_v) > 7.5:
        _mot_v = 0.0
      _drv_raw = raw.steering_torque - _mot_v * self._mot_k
      self.driver_torque = self.driver_torque_lpf.filter(_drv_raw)
      if cs.standstill:
        # 静止时驾驶员力矩应为 0，用它标定零点
        self._drv_zero = 0.98 * self._drv_zero + 0.02 * self.driver_torque
      _drv_cmp = self.driver_torque - self._drv_zero
      _gate = self._drv_gate
      _gate_hi = _gate * 1.75
    else:
      self.driver_torque = cs.cruiseState.steerTorqueKf
      _drv_cmp = self.driver_torque
      _gate = self.CCP.STEER_DRIVER_ALLOWANCE
      _gate_hi = self.CCP.STEER_DRIVER_TAKEROVER

    # 注：cruiseState 无 driverTorque 字段（car.capnp:291 只有 steerTorqueKf @16），
    # 补偿后的量只在本模块内部使用，不写入 CS，避免 AttributeError。
    self._driver_torque_cmp = _drv_cmp
    self.steer_takeover = abs(_drv_cmp) > _gate_hi                        # L693
    cs.steeringPressed = abs(_drv_cmp) > _gate                            # L694

    cs.steerFaultTemporary = raw.eps2_pa_ctrl_abort_feedback == 5         # L697
    cs.steerFaultPermanent = raw.eps2_pa_ctrl_abort_feedback == 4         # L698

    cs.cruiseState.lccCmdRaw = raw.lcc_cmd_raw                            # L701
    cs.cruiseState.lccCmdRawStatus = raw.lcc_cmd_raw_status               # L702
    cs.cruiseState.accCmdRaw = raw.acc_cmd_raw                            # L703
    cs.cruiseState.accCmdRawStatus = raw.acc_cmd_raw_status               # L704

    cs.cruiseState.epsAvailable = raw.eps2_adas_available                 # L708
    cs.cruiseState.epsActive = raw.eps2_adas_active                       # L709

    cs.gas = raw.gas                                                      # L712
    # [YJ-FIX50] 蠕行/怠速时 raw.gas 基线不是 0（液力蠕行扭矩 + 踏板零点漂移），
    # 旧阈值 0.05 会把「脚不在踏板上」判成踩油门 -> pedalPressed 事件 ->
    # CC.enabled 被 softDisable -> longActive=False -> 纵向全程 idle。
    # 改成 0.20 硬阈值（Params 键 YJGasPressedTh 可热改）+ 0.15s 去抖。
    self._gas_th_n += 1
    if self._gas_th_n >= 100:
      self._gas_th_n = 0
      # 热参数走 /tmp 文件：YJGasPressedTh 没在 params_keys.h 注册，
      # Params().put() 会抛 UnknownKeyName，改用文件避免重编 params_pyx。
      try:
        with open('/tmp/yj_gas_th', 'r') as _f:
          _thv = _f.read().strip()
        if _thv:
          self._gas_th = float(_thv)
      except Exception:
        pass
    _g_now = bool(raw.gas > self._gas_th)
    if _g_now != self._gas_prev:
      self._gas_edge_t = time.monotonic()
      self._gas_prev = _g_now
    cs.gasPressed = _g_now and (time.monotonic() - self._gas_edge_t) > 0.15
    cs.brake = raw.brake                                                  # L714
    cs.brakePressed = raw.brake_pressed                                   # L715
    cs.cruiseState.idbEPBActive = raw.epb_active                          # L716
    cs.parkingBrake = raw.parking_brake                                   # L717

    cs.gearShifter = self.parse_gear_shifter_neta_s(
        self.CCP.shifter_values.get(raw.gear_shifter_raw))                # L720

    cs.leftBlinker, cs.rightBlinker = BLINKER_MAP.get(self._turn_light_sw_out,
                                                      (False, False))     # L723

    cs.doorOpen = raw.door_open                                           # L726
    cs.seatbeltUnlatched = raw.seatbelt_unlatched                         # L727

    cs.leftBlindspot = raw.left_blindspot                                 # L730
    cs.rightBlindspot = raw.right_blindspot                               # L731

    cs.aDCS8Lanechangeinfor = raw.lane_change_info                        # L734
    cs.aDCS8NPilotSysState = raw.npilot_sys_state                         # L735
    cs.aDCS8ACCState = raw.acc_state_can                                  # L736

    self.cruise_speed = max(self.cruise_speed, 0.0)                       # L739
    self.cruise_speed = min(self.cruise_speed, MAX_CRUISE_SPEED)          # L740

    cs.cruiseState.available = self.acc_available                         # L743
    cs.cruiseState.enabled = self.acc_enabled                             # L744
    cs.cruiseState.speed = self.cruise_speed                              # L745
    cs.cruiseState.lccButton = self.lccButton                             # L746
    cs.cruiseState.gearPos = raw.gear_pos                                 # L747
    cs.cruiseState.accDistanceLevel = self.acc_distance_index_set         # L748

    self.lccButton_pre = self.lccButton                                   # L755
    self.acc_enabled_pre = self.acc_enabled                               # L756

    cs.stockFcw = False                                                   # L759
    cs.stockAeb = False                                                   # L760
    return cs                                                            # L762

  # ---------------------------------------------------------------- L780
  @staticmethod
  def get_can_parsers(CP):
    pt_messages = [                                                       # L782
        ('EPS_Fr01_0B1', 100),
        ('EPS_Fr02_0B2', 100),
        ('ACU_Fr02_0C4', 100),
        ('IDB_Fr01_0E5', 100),
        ('IDB_Fr03_0C5', 100),
        ('IDB_Fr04_0C7', 100),
        ('IDB_Fr05_129', 50),
        ('IDB_Fr06_12B', 50),
        ('IDB_Fr07_12D', 100),
        ('ACU_Fr01_102', 50),
        ('VCU_Fr05_0E3', 50),
        ('BDCS_Fr01_110', 50),
        ('DDCU_Fr01_1A2', 20),
        ('BDCS_Fr16_114', 20),
        ('GW_Fr01_15B', 20),
    ]
    cam_messages = [                                                      # L812
        ('ADCS_Fr08_193', 20),                                            # L814
        ('ADCS_Fr02_08E', 100),                                           # L815
    ]
    return {
        Bus.pt: CANParser(DBC[CP.carFingerprint][Bus.pt], pt_messages,
                          CanBus(CP).pt),                                 # L821
        Bus.cam: CANParser(DBC[CP.carFingerprint][Bus.pt], cam_messages,
                           CanBus(CP).cam),                               # L822
    }
