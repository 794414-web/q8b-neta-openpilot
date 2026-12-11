import copy
import time

import numpy as np

from opendbc.can import CANDefine, CANParser
from opendbc.car import Bus, structs
from opendbc.car.common.conversions import Conversions as CV
from opendbc.car.interfaces import CarStateBase
from opendbc.car.neta_l.values import DBC, NETA_CARS
from openpilot.common.params import Params

GearShifter = structs.CarState.GearShifter

MIN_CRUISE_SPEED = 8.333333333333334    # 30 kph
MAX_CRUISE_SPEED = 37.77777777777778    # 136 kph
BLINKER_MAP = {1: (True, False), 2: (False, True), 0: (False, False)}
IHBC_HIGH = 2
IHBC_LOW = 3
LCC_AJ_ACTIONS = {
  0: {'minus': 'lcc', 'add': 'dist_debug'},
  1: {'minus': 'dist', 'add': 'lcc'},
  2: {'minus': 'lcc', 'add': None},
}


class FirstOrderLowPassFilter:
  def __init__(self, cutoff_freq, sample_freq):
    self.alpha = 1.0 - np.exp(-2.0 * np.pi * cutoff_freq / sample_freq)
    self.value = None

  def filter(self, value):
    if self.value is None:
      self.value = value
    else:
      self.value = self.alpha * value + (1.0 - self.alpha) * self.value
    return self.value


class RawState:
  pass


class CarState(CarStateBase):
  def __init__(self, CP):
    super().__init__(CP)
    can_define = CANDefine(DBC[CP.carFingerprint][Bus.pt])
    self.gear_values = can_define.dv['VCU_Fr05_0E3']['VCU5_ActGear']
    self.shifter_values = can_define.dv['VCU_Fr05_0E3']['VCU5_ActGear']

    self.params = Params()
    self.steer_torque_lpf = FirstOrderLowPassFilter(2.0, 100.0)

    self.cruise_speed = 0.0
    self.curise_speed_set_cool_counter = 0
    self.acc_enabled = False
    self.acc_available = False
    self.acc_off = False
    self.acc_enable_cool_counter = 0
    self.acc_distance_index_set = 3
    self.acc_distance_set_cool_counter = 0

    self.lccButton = False
    self.lccButton_pre = False
    self.lcc_break = False
    self.lcc_auto_resume = True
    self.lcc_steer_takeover_suspend = False
    self.steer_takeover = False
    self.steer_torque_kf_value = 0.0
    self.steer_recenter_start_time = 0.0

    self._turn_light_sw_out = 0
    self._turn_light_sw_time = 0.0
    self._start_time = 0.0
    self._param_counter = 0
    self.debug1 = False
    self.lookdbc = ''
    self.lookdbctxt = ''

  # ------------------------------------------------------------------
  def update_steer_torque_kf(self, x_raw):
    return float(self.steer_torque_lpf.filter(x_raw))

  def parse_gear_shifter_neta_s(self, gear):
    # the vendor passes the DBC-mapped name (shifter_values.get(raw)), which may
    # still be a raw int when the map misses; handle both.
    if gear is None:
      return GearShifter.unknown
    if isinstance(gear, (int, float)):
      gear = self.shifter_values.get(int(gear), None)
      if gear is None:
        return GearShifter.unknown
    g = str(gear).upper()
    return {
      'PARK': GearShifter.park, 'P': GearShifter.park,
      'REVERSE': GearShifter.reverse, 'R': GearShifter.reverse,
      'NEUTRAL': GearShifter.neutral, 'N': GearShifter.neutral,
      'DRIVE': GearShifter.drive, 'D': GearShifter.drive,
      'SPORT': GearShifter.sport, 'S': GearShifter.sport,
    }.get(g, GearShifter.unknown)

  def round_speed_to_5(self, speed, mode):
    if mode == 'up':
      return ((speed // 5) + 1) * 5
    if mode == 'down':
      return ((speed - 1) // 5) * 5
    return round(speed / 5) * 5

  # ------------------------------------------------------------------
  def update(self, can_parsers):
    return self.update_neta_s(can_parsers[Bus.pt], can_parsers[Bus.cam])

  def _read_debug_params(self):
    try:
      self.lookdbc = self.params.get('YJlookdbc').decode('utf-8', 'ignore').strip()
    except Exception:
      self.lookdbc = ''
    try:
      self.lookdbctxt = self.params.get('YJlookdbctxt').decode('utf-8', 'ignore').strip()
    except Exception:
      self.lookdbctxt = ''

  def _debug_print(self, raw):
    if not self.lookdbc:
      return
    print('---------------------')
    for name in self.lookdbc.split(','):
      name = name.strip()
      if not name:
        continue
      v = raw.fr08_raw.get(name, None)
      if v is None:
        print("[Warning] Signal '%s' not found in ADCS_Fr08_193" % name)
      else:
        print('%s: %s' % (name, v))

  def _dispatch_distance_key(self, action):
    if action is None:
      return
    if action == 'lcc':
      self.lccButton = True
      return
    if action in ('dist', 'dist_debug'):
      self.acc_distance_set_cool_counter = 0
      p = Params()
      try:
        idx = int(p.get('LongitudinalPersonality') or 1)
      except Exception:
        idx = 1
      idx = max(1, min(3, idx))
      self.acc_distance_index_set = idx
      p.put('LongitudinalPersonality', str(idx))
      if action == 'dist_debug':
        self._read_debug_params()
      return
    if action == 'turn_left':
      self._turn_light_sw_out = 1
      self._turn_light_sw_time = time.monotonic()
    elif action == 'turn_right':
      self._turn_light_sw_out = 2
      self._turn_light_sw_time = time.monotonic()

  def _handle_acc_distance_setting(self, raw):
    if self.acc_distance_set_cool_counter > 0:
      self.acc_distance_set_cool_counter -= 1

    if self._turn_light_sw_out != 0 and time.monotonic() - self._turn_light_sw_time > 0.5:
      self._turn_light_sw_out = 0

    mapping = LCC_AJ_ACTIONS.get(self.acc_distance_index_set, {})
    if raw.cruise_distance_minus:
      self._dispatch_distance_key(mapping.get('minus'))
    if raw.cruise_distance_add:
      self._dispatch_distance_key(mapping.get('add'))

  def _update_force_flash(self):
    return None

  def _handle_force_acc_params(self, raw):
    self._param_counter += 1
    if self._param_counter < 100:
      return
    self._param_counter = 0
    try:
      force = self.params.get_int('YJForceAccEnabled')
      speed = self.params.get_int('YJForceAccSetSpeed')
    except Exception:
      force, speed = 0, 0
    if force == 1:
      self.acc_enabled = True
      self.acc_available = True
      if speed > 0:
        self.cruise_speed = speed / 3.6

  def _init_cruise_speed(self, raw):
    if self.cruise_speed == 0:
      self.cruise_speed = max(raw.v_ego_raw, MIN_CRUISE_SPEED)

  def _adjust_cruise_speed(self, raw, step, is_set_button, action_name, force_set_speed):
    if is_set_button and not self.acc_enabled and self.acc_available:
      self.acc_enabled = True
      self.lccButton = True
      if force_set_speed or self.cruise_speed == 0:
        self.cruise_speed = max(raw.v_ego_raw, MIN_CRUISE_SPEED)
    else:
      if abs(step) >= 5 / 3.6:
        mode = 'up' if step > 0 else 'down'
        self.cruise_speed = self.round_speed_to_5(self.cruise_speed * 3.6, mode) / 3.6
      else:
        self.cruise_speed += step

    self.curise_speed_set_cool_counter = 0

  def _handle_acc_speed_setting(self, raw):
    if self.curise_speed_set_cool_counter > 0:
      self.curise_speed_set_cool_counter -= 1
      return
    if raw.cruise_speed_add:
      self._adjust_cruise_speed(raw, 1 / 3.6, False, 'add', False)
    elif raw.cruise_speed_minus:
      self._adjust_cruise_speed(raw, -1 / 3.6, False, 'minus', False)

  def _update_acc_state_machine(self, raw):
    # vendor state codes: 0=boot 1=standby 2=ON 4=available 5=OFF (no 6)
    self.acc_available = raw.acc_state_can == 4
    if raw.acc_state_can == 2:
      self.acc_enabled = True
    elif raw.acc_state_can == 5:
      self.acc_off = True

    gear_d = self.parse_gear_shifter_neta_s(raw.gear_shifter_raw) == GearShifter.drive
    if gear_d and not self.acc_enabled:
      self._init_cruise_speed(raw)

    self._handle_force_acc_params(raw)
    self._handle_acc_speed_setting(raw)
    self._handle_acc_distance_setting(raw)

  def _update_safety_logic(self, raw):
    if self.steer_takeover and abs(raw.steering_angle_deg) > 90:
      self.lccButton = False
      self.lcc_steer_takeover_suspend = True

    if (self.lcc_steer_takeover_suspend and not self.steer_takeover
            and self.lcc_auto_resume):
      if (not raw.standstill and abs(raw.steering_angle_deg) <= 4
              and abs(self.steer_torque_kf_value) < 0.8):
        if self.steer_recenter_start_time == 0:
          self.steer_recenter_start_time = time.monotonic()
        elif time.monotonic() - self.steer_recenter_start_time > 2.5:
          self.lccButton = True
          self.lcc_steer_takeover_suspend = False
          self.steer_recenter_start_time = 0
      else:
        self.steer_recenter_start_time = 0

    if raw.gear_shifter_raw in (1, 2, 3):
      self.lccButton = False
      self.acc_enabled = False

    if raw.brake_pressed:
      self.acc_enabled = False
      if self.lcc_break:
        self.lccButton = False

  def update_neta_s(self, pt_cp, cam_cp):
    self._start_time = time.monotonic()

    raw = self._read_can_state(pt_cp, cam_cp)
    ret = self._build_car_state(raw)
    self._update_acc_state_machine(raw)
    self._update_force_flash()
    self._update_safety_logic(raw)
    self._debug_print(raw)
    return ret

  # ------------------------------------------------------------------
  def _read_can_state(self, pt_cp, cam_cp):
    # raw 0x08E / 0x193 templates for the controller (CANParser.raw_frames bypass)
    self.latest_08e = cam_cp.raw_frames.get(0x08E)
    self.latest_193 = cam_cp.raw_frames.get(0x193)

    fr08 = copy.copy(cam_cp.vl['ADCS_Fr08_193'])
    fr02 = copy.copy(cam_cp.vl['ADCS_Fr02_08E'])
    # NOTE: 0x114 / 0x110 / 0x0B1 live on the pt bus. Reading them from cam_cp
    # would register them on the cam parser (VLDict auto-adds missing keys), and
    # since cam listens on bus 2 it would never see them -> can_valid False.
    fr16 = copy.copy(pt_cp.vl['BDCS_Fr16_114'])
    fr01_110 = copy.copy(pt_cp.vl['BDCS_Fr01_110'])
    fr01_0b1 = pt_cp.vl['EPS_Fr01_0B1']
    fr02_0b2 = copy.copy(pt_cp.vl['EPS_Fr02_0B2'])
    idb1 = pt_cp.vl['IDB_Fr01_0E5']
    idb3 = pt_cp.vl['IDB_Fr03_0C5']
    idb4 = pt_cp.vl['IDB_Fr04_0C7']
    idb5 = pt_cp.vl['IDB_Fr05_129']
    idb6 = pt_cp.vl['IDB_Fr06_12B']
    idb7 = pt_cp.vl['IDB_Fr07_12D']
    vcu5 = pt_cp.vl['VCU_Fr05_0E3']
    acu1 = pt_cp.vl['ACU_Fr01_102']
    acu2 = pt_cp.vl['ACU_Fr02_0C4']
    gw1 = pt_cp.vl['GW_Fr01_15B']
    ddcu1 = pt_cp.vl['DDCU_Fr01_1A2']

    raw = RawState()

    raw.wheel_speeds = self.get_wheel_speeds(
      idb4['IDB4_FLWhlVelocity'], idb4['IDB4_FRWhlVelocity'],
      idb4['IDB4_RLWhlVelocity'], idb4['IDB4_RRWhlVelocity'])
    # IDB3_VehicleSpd is km/h (see neta_s_canfd.dbc). KPH_TO_MS converts to m/s;
    # the 1.033 is the tyre/rolling-radius correction on top of that.
    raw.v_ego_raw = idb3['IDB3_VehicleSpd'] * 1.033 * CV.KPH_TO_MS
    raw.standstill = bool(idb5['IDB5_VehicleStanstill'])

    raw.yaw_rate = acu2['ACU2_VehicleDynYawRate']
    raw.steering_angle_deg = fr01_0b1['EPS1_SteeringAngle']
    raw.steering_rate_deg = fr01_0b1['EPS1_SteerAngleSpd']
    raw.steering_torque = fr01_0b1['EPS1_TorsionBarTorque']

    raw.eps2_pa_ctrl_abort_feedback = int(fr02_0b2['EPS2_PA_CtrlAbortFeedback'])
    raw.eps2_adas_available = int(fr02_0b2['EPS2_ADAS_Available'])
    raw.eps2_adas_active = int(fr02_0b2['EPS2_ADAS_Active'])

    raw.lcc_cmd_raw = fr02['ADCS2_ADAS_EPSAngleReq']
    raw.lcc_cmd_raw_status = fr02['ADCS2_ADAS_EPSAngleReqSt']
    raw.acc_cmd_raw = fr02['ADCS2_LongitudCtrlTargetAccel']
    raw.acc_cmd_raw_status = fr02['ADCS2_LongitudCtrlAccelCtrlReq']

    raw.npilot_sys_state = int(fr08['ADCS8_NPilot_SysState'])

    raw.gas = vcu5['VCU5_AccelPosition'] / 100.0
    raw.brake = idb1['IDB1_BrakPedalDisp']
    raw.brake_pressed = bool(idb1['IDB1_BrakePedalApplied'])
    raw.epb_active = idb6['IDB6_EPBStatus'] in (2, 3, 4, 5)
    raw.parking_brake = bool(idb7['IDB7_DynParkBrkByIDBActive'])

    raw.gear_shifter_raw = int(vcu5['VCU5_ActGear'])
    raw.gear_pos = int(vcu5['VCU5_ActGear'])
    raw.gear_cc = int(vcu5['VCU5_ActGear'])
    raw.high_beam_flash_req = int(fr16['CS1_HighBeamFlashReqSt'])
    raw.turn_light_req = int(fr16['CS1_TurnLightReqSt'])
    raw.turn_light_sw = int(fr01_110['BDCS1_TurnLightSW'])
    raw.lane_change_info = int(fr08['ADCS8_Lanechangeinfor'])

    raw.door_open = bool(ddcu1['DDCU1_FLDoorAjar'] or ddcu1['DDCU1_RLDoorAjar'])
    raw.seatbelt_unlatched = bool(acu1['ACU1_Driver_Buckle'])
    raw.left_blindspot = fr08['ADCS8_LCALeftWarnSt'] in (1, 2)
    raw.right_blindspot = fr08['ADCS8_LCARightWarnSt'] in (1, 2)

    raw.acc_state_can = int(fr08['ADCS8_ACCState'])
    raw.cruise_speed_raw = float(fr08['ADCS8_longitudCtrlSetSpeed'])
    raw.acc_set_distance = int(fr08['ADCS8_longitudCtrlSetDistance'])
    raw.cruise_speed_add = int(gw1['SWSM_A_CruiseSpeed_Add'])
    raw.cruise_speed_minus = int(gw1['SWSM_A_CruiseSpeed_Minus'])
    raw.cruise_distance_add = int(gw1['SWSM_A_CruiseDistance_Add'])
    raw.cruise_distance_minus = int(gw1['SWSM_A_CruiseDistance_Minus'])

    raw.readtimedist = int(gw1.get('SWSM_A_CruiseDistance_Add', 0) or 0)
    raw.fr08_raw = fr08
    return raw

  def _build_car_state(self, raw):
    ret = structs.CarState()

    ret.wheelSpeeds = raw.wheel_speeds
    ret.vEgoRaw = raw.v_ego_raw
    ret.vEgo, ret.aEgo = self.update_speed_kf(raw.v_ego_raw)
    ret.standstill = raw.standstill
    ret.yawRate = raw.yaw_rate

    ret.steeringAngleDeg = raw.steering_angle_deg
    ret.steeringRateDeg = raw.steering_rate_deg
    ret.steeringTorque = raw.steering_torque

    kf = self.update_steer_torque_kf(raw.steering_torque)
    # vendor extension lives on CarState (@108), not CruiseState
    ret.steerTorqueKf = kf
    self.steer_torque_kf_value = kf

    from opendbc.car.neta_l.values import CarControllerParams as CCP
    self.steer_takeover = abs(kf) >= CCP.STEER_DRIVER_TAKEROVER if hasattr(CCP, 'STEER_DRIVER_TAKEROVER') else False
    ret.steeringPressed = abs(kf) >= (CCP.STEER_DRIVER_ALLOWANCE if hasattr(CCP, 'STEER_DRIVER_ALLOWANCE') else 0.8)

    ret.steerFaultTemporary = bool(raw.eps2_pa_ctrl_abort_feedback)
    ret.steerFaultPermanent = False

    ret.lccCmdRaw = raw.lcc_cmd_raw
    ret.lccCmdRawStatus = raw.lcc_cmd_raw_status
    ret.accCmdRaw = raw.acc_cmd_raw
    ret.accCmdRawStatus = raw.acc_cmd_raw_status

    ret.epsAvailable = bool(raw.eps2_adas_available)
    ret.epsActive = bool(raw.eps2_adas_active)

    ret.gas = raw.gas
    ret.gasPressed = bool(raw.gas > 0.03)
    ret.brake = raw.brake
    ret.brakePressed = bool(raw.brake_pressed)
    ret.idbEPBActive = bool(raw.epb_active)
    ret.parkingBrake = bool(raw.parking_brake)

    ret.gearShifter = self.parse_gear_shifter_neta_s(self.shifter_values.get(raw.gear_shifter_raw, raw.gear_shifter_raw))

    left, right = BLINKER_MAP.get(self._turn_light_sw_out, (False, False))
    ret.leftBlinker = left
    ret.rightBlinker = right

    ret.doorOpen = bool(raw.door_open)
    ret.seatbeltUnlatched = bool(raw.seatbelt_unlatched)
    ret.leftBlindspot = bool(raw.left_blindspot)
    ret.rightBlindspot = bool(raw.right_blindspot)

    ret.aDCS8Lanechangeinfor = int(raw.lane_change_info)
    ret.aDCS8NPilotSysState = int(raw.npilot_sys_state)
    ret.aDCS8ACCState = int(raw.acc_state_can)

    ret.cruiseState.speed = max(min(self.cruise_speed, MAX_CRUISE_SPEED), MIN_CRUISE_SPEED)
    ret.cruiseState.available = bool(self.acc_available)
    ret.cruiseState.enabled = bool(self.acc_enabled)

    ret.gearPos = int(raw.gear_pos)
    self.gear_cc = int(raw.gear_cc)  # not a capnp field; carcontroller reads it
    ret.accDistanceLevel = int(self.acc_distance_index_set)

    self.lccButton_pre = self.lccButton
    self.acc_enabled_pre = self.acc_enabled

    ret.stockFcw = False
    ret.stockAeb = False
    return ret

  @staticmethod
  def get_can_parsers(CP):
    from opendbc.car.neta_l.values import CanBus
    pt_msgs = [
      ('EPS_Fr01_0B1', 100), ('EPS_Fr02_0B2', 100),
      ('ACU_Fr02_0C4', 100), ('IDB_Fr01_0E5', 100),
      ('IDB_Fr03_0C5', 100), ('IDB_Fr04_0C7', 100),
      ('IDB_Fr05_129', 50), ('IDB_Fr06_12B', 50),
      ('IDB_Fr07_12D', 100), ('ACU_Fr01_102', 50),
      ('VCU_Fr05_0E3', 50), ('BDCS_Fr01_110', 50),
      ('DDCU_Fr01_1A2', 20), ('BDCS_Fr16_114', 20),
      ('GW_Fr01_15B', 20),
    ]
    cam_msgs = [('ADCS_Fr08_193', 20), ('ADCS_Fr02_08E', 100)]
    can_bus = CanBus(CP, {})
    return {
      Bus.pt: CANParser(DBC[CP.carFingerprint][Bus.pt], pt_msgs, can_bus.pt),
      Bus.cam: CANParser(DBC[CP.carFingerprint][Bus.pt], cam_msgs, can_bus.cam),
    }
