import time
from collections import deque

import numpy as np

from opendbc.car import Bus, structs
from opendbc.car.interfaces import CarControllerBase
from opendbc.car.neta_l.values import CarControllerParams
from openpilot.common.params import Params

# ---- state-machine constants (from the decrypted module) ----
DT_CTRL = 0.01
NPILOT_SYS_OFF = 0
NPILOT_SYS_STANDBY = 1
NPILOT_SYS_ACTIVE = 2
NPILOT_SYS_SUSPEND = 3
NPILOT_SYS_SUSPEND_NNP = 4
NPILOT_INFO_ON = 1
NPILOT_INFO_OFF = 2
NPILOT_INFO_IDLE = 31
LIGHT_OFF = 0
LIGHT_LEFT = 1
LIGHT_RIGHT = 2
LIGHT_SHUTDOWN = 3
LIGHT_SHUTDOWN_HOLD = 50
IHBC_HIGH = 2
IHBC_LOW = 3
GEAR_REQ_STOCK = 5
GEAR_REQ_PARK = 0
GEAR_REQ_R = 2

LC_IDLE = 0
LC_ENGAGE = 1
LC_TRIGGER = 2
LC_WAIT = 3
LC_EXECUTE = 4
LC_FINISH = 5
LC_HOLD_SEC = 0.3
LC_TURN_SW_HOLD_SEC = 2.0
EPS_TORQUE_AMP_NM = 1.2
EPS_TORQUE_HZ = 0.5
LC_TURN_PRESTAGE_SEC = 0.1
LC_ENGAGE_TIMEOUT_SEC = 2.0
LC_T_TOTAL_SEC = 5.0
LC_CANCEL_HOLD_SEC = 0.1
LC_FINISH_TIMEOUT_SEC = 3.0
LC_EXECUTE_TIMEOUT_SEC = 12.0
LC_STANDBY_RETRY_SEC = 5.0
LC_REJECT_COOLDOWN_SEC = 3.0
STOCK_LC_AUTO_ENGAGE = True

ACC_RESUME_TIME_WINDOW = 0.4
STOP_HOLD_ZONE_V = 1.0
DRIVE_OFF_MIN_ACCEL = 0.3
STANDSTILL_STABLE_FRAMES = 2
LCC_BUTTON_SETTLE_FRAMES = 10
GEAR_ACTIVATE_SEQUENCE_FRAMES = 60

STEER_TORQUE_DEADZONE = 0.6
STEER_TORQUE_DEADZONE_HIGH_SPEED_KPH = 100.0
STEER_TORQUE_DEADZONE_HIGH_SPEED = 2.5
STEER_TORQUE_DEADZONE_LARGE_ANGLE = 3.0
STEER_TORQUE_LIMIT = 10.0
STEER_CONTROLLER_GAIN = 0.1
STEER_STRENGTH_SAME_DIR = 8.0
STEER_STRENGTH_OPP_LARGE_ANGLE = 10.0
STEER_STRENGTH_OPP = 16.0
STEER_ANGLE_REDUCE_START = 45.0
STEER_ANGLE_REDUCE_RANGE = 90.0
STEER_ANGLE_REDUCE_MAX = 0.8
STEER_ANGLE_NO_CORRECTION = 90.0
STEER_ANGLE_OPP_STRONG = 35.0
STEER_LOWPASS_ALPHA = 0.5
STEER_LOWPASS_SPEED_KPH = 30.0
STEER_RATE_LOW_SPEED_KPH = 5.0
STEER_RATE_LARGE_ANGLE = 90.0
STEER_RATE_LOW_SPEED = 2.0
STEER_RATE_NORMAL = 4.8
STEER_RATE_RETURN = 5.2
STEER_RETURN_ANGLE = 5.0
STEER_RETURN_TORQUE = 0.5

MS_TO_KPH = 3.6
KPH_TO_MS = 1.0 / 3.6


class CarController(CarControllerBase):
  def __init__(self, dbc_names, CP):
    super().__init__(dbc_names, CP)
    self.params = Params()
    self.frame = 0
    self.fr02_counter = 0

    self.apply_angle_last = 0.0
    self.last_angle = 0.0
    self.filtered_angle = None
    self.standstill_frames = 0

    self.lccButton = False
    self.lccButton_pre = None
    self.lcc_settle_frames = 0
    self.acc_enabled_pre = False
    self.acc_available_pre = False
    self.acc_hold_time = 0
    self.a_left_time = 0
    self.light_active = 0
    self._blinker_log_last = None
    self._blink_frames = 0
    self._eps_t0 = time.monotonic()
    self._eps_log_t = 0.0
    self._turn_log_last = None
    self._bdcs_inj_last = None
    self._bdcs_log_t = 0.0
    self._lc_wait_log_sec = 0

    self.lc_state = LC_IDLE
    self.lc_dir = 0
    self.lc_t0 = 0.0
    self.lc_turn_until = 0.0
    self.lc_turn_t0 = 0.0
    self.lc_cancel_until = 0.0
    self.lc_finish_cancel_sent = False
    self.lc_permit = False
    self.lc_rejected = False
    self.lc_state_written = None
    self.lc_engage_for_lc = False
    self.lc_retry_after = 0.0
    self.lc_reject_until = 0.0
    self.lcc_hold_time = 0
    self.force_flash_count = 0
    self.ihbcstate = 0

  # ------------------------------------------------------------------
  def _queue_param(self, key, value, is_bool=False):
    try:
      if is_bool:
        self.params.put_bool(key, bool(value))
      else:
        self.params.put(key, str(value))
    except Exception:
      pass

  def _set_lc_permit(self, v):
    self.lc_permit = bool(v)
    self._queue_param('StockLcPermit', v, is_bool=True)

  def _reject_stock_lanechange(self):
    self.lc_rejected = True
    self.lc_reject_until = time.monotonic() + LC_REJECT_COOLDOWN_SEC
    self.lc_state = LC_IDLE
    self.lc_engage_for_lc = False
    self._queue_param('StockLcDeny', True, is_bool=True)

  def _manual_judge_enabled(self):
    try:
      return bool(self.params.get_bool('StockLcJudgeManual'))
    except Exception:
      return False

  # ------------------------------------------------------------------
  def torque_blended_angle(self, apply_angle, now_angle, torsion_bar_torque,
                           v_kph, controller_value):
    deadzone = STEER_TORQUE_DEADZONE
    gain = controller_value * STEER_CONTROLLER_GAIN

    if v_kph > STEER_TORQUE_DEADZONE_HIGH_SPEED_KPH:
      deadzone = STEER_TORQUE_DEADZONE_HIGH_SPEED

    a = abs(now_angle)
    if a > STEER_ANGLE_REDUCE_START:
      deadzone = max(deadzone, STEER_TORQUE_DEADZONE_LARGE_ANGLE)
      gain *= (1.0 - min((a - STEER_ANGLE_REDUCE_START) / STEER_ANGLE_REDUCE_RANGE,
                         STEER_ANGLE_REDUCE_MAX))
      if a > STEER_ANGLE_NO_CORRECTION:
        return apply_angle

    if abs(torsion_bar_torque) < deadzone:
      return apply_angle

    if apply_angle * torsion_bar_torque >= 0:
      strength = STEER_STRENGTH_SAME_DIR * gain
    elif a > STEER_ANGLE_OPP_STRONG:
      strength = STEER_STRENGTH_OPP_LARGE_ANGLE * gain
    else:
      strength = STEER_STRENGTH_OPP * gain

    tq = torsion_bar_torque - deadzone if torsion_bar_torque > 0 else torsion_bar_torque + deadzone
    return apply_angle + float(np.clip(tq, -STEER_TORQUE_LIMIT, STEER_TORQUE_LIMIT)) * strength

  def _compute_steer_angle(self, CC, CS, actuators, hud_control):
    v_kph = CS.out.vEgo * MS_TO_KPH
    now_angle = CS.out.steeringAngleDeg
    torque = CS.out.steeringTorque

    if not CC.latActive:
      self.apply_angle_last = now_angle
      self.last_angle = now_angle
      return False, now_angle

    target = actuators.steeringAngleDeg + getattr(CS.out, 'steeringAngleOffsetDeg', 0.0)
    blended = self.torque_blended_angle(
      target, now_angle, torque, v_kph, getattr(hud_control, 'yjcontrollervalue', 0.0))

    if self.filtered_angle is None:
      self.filtered_angle = blended

    alpha = STEER_LOWPASS_ALPHA if v_kph < STEER_LOWPASS_SPEED_KPH else 1.0
    self.filtered_angle = alpha * blended + (1 - alpha) * self.filtered_angle

    delta = self.filtered_angle - self.last_angle

    if v_kph < STEER_RATE_LOW_SPEED_KPH or abs(now_angle) > STEER_RATE_LARGE_ANGLE:
      rate = min(1.0, STEER_RATE_LOW_SPEED * DT_CTRL)
    else:
      rate = min(1.0, STEER_RATE_NORMAL * DT_CTRL)

    is_return = (abs(self.filtered_angle) < abs(self.last_angle)
                 and abs(now_angle) > STEER_RETURN_ANGLE
                 and abs(torque) < STEER_RETURN_TORQUE)
    if is_return:
      rate = min(1.0, STEER_RATE_RETURN * DT_CTRL)

    new_angle = self.last_angle + delta * rate
    out_angle = new_angle if (getattr(hud_control, 'yjsteerc', 0) == 1 or blended != target) else target

    self.last_angle = out_angle
    self.apply_angle_last = out_angle
    return True, out_angle

  def _compute_accel_request(self, CC, CS, accel_cmd):
    self.standstill_frames = (self.standstill_frames + 1) if CS.out.standstill else 0

    if not CC.longActive or CS.out.idbEPBActive or CS.out.gasPressed:
      return False, 0, 0

    acc_req = True
    lcs = CC.actuators.longControlState
    is_starting = (lcs == structs.CarControl.Actuators.LongControlState.starting) or (accel_cmd > DRIVE_OFF_MIN_ACCEL)

    accel_des = 0
    dec_to_stop = 0
    if is_starting:
      dec_to_stop = 1 if self.standstill_frames >= STANDSTILL_STABLE_FRAMES else 0
    elif CS.out.vEgo <= STOP_HOLD_ZONE_V:
      if accel_cmd < 0 or lcs == structs.CarControl.Actuators.LongControlState.stopping:
        accel_des = 1

    return acc_req, accel_des, dec_to_stop

  def _compute_blinker_state(self, CC, CS):
    if CC.leftBlinker and not CS.out.leftBlinker:
      out = LIGHT_LEFT
      self.light_active = LIGHT_SHUTDOWN_HOLD
    elif CC.rightBlinker and not CS.out.rightBlinker:
      out = LIGHT_RIGHT
      self.light_active = LIGHT_SHUTDOWN_HOLD
    else:
      out = LIGHT_OFF

    if self.light_active > 0 and out == LIGHT_OFF:
      self.light_active = max(0, self.light_active - 1)
      out = LIGHT_SHUTDOWN

    if out != self._blinker_log_last:
      self._blinker_log_last = out
    return out

  def _compute_highbeam_pulse(self, CS, hud_control):
    return getattr(hud_control, 'ihbc', 0)

  def _compute_pilot_sys_state(self, CC, CS, eps_available, eps_active):
    if CC.latActive:
      state = NPILOT_SYS_ACTIVE if eps_active else NPILOT_SYS_STANDBY
    elif eps_available:
      state = NPILOT_SYS_STANDBY
    else:
      state = NPILOT_SYS_OFF

    if not CS.acc_enabled and self.lccButton:
      state = NPILOT_SYS_SUSPEND
    return state

  def _compute_distance_button(self, CS):
    if CS.readtimedist in (2, 3, 4, 5):
      if CS.acc_enabled:
        self.a_left_time = 5
    if self.a_left_time > 0:
      self.a_left_time -= 1
      return 1
    return 0

  def _compute_acc_buttons(self, CS, hud_control):
    auto = self.can_auto_enable_acc(
      CS.out.vEgo * MS_TO_KPH, self.acc_enabled, self.acc_available,
      CS.out.brakePressed, CS.out.gasPressed, CS.out.leadDistance,
      getattr(hud_control, 'yjautoAccResume', 0),
      getattr(hud_control, 'yjautoAccResumev', 0),
      getattr(hud_control, 'yjcrashswitch', 0))

    if auto:
      self.acc_hold_time = 5
    if self.acc_hold_time > 0 and self.acc_off == 0:
      self.acc_hold_time -= 1
      return 2
    return 0

  def can_auto_enable_acc(self, v_kph, acc_enabled, acc_available, brake, gas,
                          lead_dist, yj_resume, yj_resume_v, yj_crash):
    if acc_enabled or not acc_available:
      return False
    if brake or gas:
      return False
    if yj_crash:
      return False
    return True

  def _compute_turn_light(self):
    if time.monotonic() >= self.lc_turn_until:
      out = 0
    elif (time.monotonic() - self.lc_turn_t0) < LC_TURN_PRESTAGE_SEC:
      out = 3 if self.lc_dir == 1 else 1
    else:
      out = 4 if self.lc_dir == 1 else 2

    if out != self._turn_log_last:
      self._turn_log_last = out
    return out

  def _compute_eps_torque(self):
    t = time.monotonic() - self._eps_t0
    omega = 2.0 * np.pi * EPS_TORQUE_HZ
    return float(EPS_TORQUE_AMP_NM * (0.7 * np.sin(omega * t)
                                      + 0.3 * np.sin(2.3 * omega * t + 1.0)))

  def _compute_gear_request(self, CS):
    if time.monotonic() < self.lc_cancel_until:
      return GEAR_REQ_R

    self.lcc_hold_time = max(0, self.lcc_hold_time - 1)

    if self.lcc_hold_time > 40:
      gear_req = GEAR_REQ_STOCK
    elif 0 < self.lcc_hold_time <= 20:
      gear_req = GEAR_REQ_STOCK
    else:
      gear_req = GEAR_REQ_PARK

    gear_cc = getattr(CS, "gear_cc", 0)
    if gear_cc != 0 and self.lcc_hold_time == 0:
      return int(gear_cc)
    return gear_req

  def stock_lc_engage(self):
    self.lcc_hold_time = GEAR_ACTIVATE_SEQUENCE_FRAMES
    print('[StockLC] CMD engage gear x2')

  def stock_lc_turnlight(self, direction):
    self.lc_dir = 1 if direction == 1 else 2
    self.lc_turn_until = time.monotonic() + LC_TURN_SW_HOLD_SEC
    self.lc_turn_t0 = time.monotonic()
    print('[StockLC] CMD turnlight dir=%d' % self.lc_dir)

  def stock_lc_cancel(self):
    self.lc_cancel_until = time.monotonic() + LC_CANCEL_HOLD_SEC
    print('[StockLC] CMD cancel (up shift)')

  def _handle_debug_cmd(self):
    try:
      cmd = self.params.get_int('StockLcCmd')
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
    except Exception:
      pass

  def _update_stock_lanechange(self, CC, CS, hud_control):
    try:
      if not self.params.get_bool('StockLcJudge'):
        return 0
    except Exception:
      return 0

    now = time.monotonic()

    if CC.leftBlinker:
      turn_dir = 1
    elif CC.rightBlinker:
      turn_dir = 2
    else:
      turn_dir = 0

    if turn_dir in (1, 2):
      lane_state_ok = int(getattr(hud_control, 'yjlanestate', 0)) == 0
    else:
      lane_state_ok = False

    driver_blinker = bool(CS.out.leftBlinker or CS.out.rightBlinker)

    try:
      min_speed_kph = int(self.params.get_int('StockLcJudgeMinSpeed'))
    except Exception:
      min_speed_kph = 0

    if min_speed_kph > 0:
      below_min = (CS.out.vEgo * MS_TO_KPH) < min_speed_kph
    else:
      below_min = False

    judge_ok = below_min or (driver_blinker and (not self._manual_judge_enabled()))

    if judge_ok and self.lc_state not in (LC_EXECUTE, LC_FINISH):
      if (self.lc_state in (LC_TRIGGER, LC_WAIT)
              or (self.lc_state == LC_ENGAGE and self.lc_engage_for_lc)):
        self.lc_state = LC_IDLE
        self.lc_t0 = now
        self.lc_engage_for_lc = False
      if self.lc_rejected:
        self.lc_rejected = False
        self._queue_param('StockLcDeny', False, is_bool=True)
      if lane_state_ok:
        self._set_lc_permit(True)
        return 0

    standby_ready = bool(STOCK_LC_AUTO_ENGAGE and CS.acc_enabled
                         and CS.npilot_sys_state == 1)

    if (not lane_state_ok and self.lc_state in (LC_ENGAGE, LC_TRIGGER, LC_WAIT)
            and self.lc_engage_for_lc):
      self._reject_stock_lanechange()
      return 0

    if turn_dir in (1, 2):
      self.lc_dir = turn_dir

    if self.lc_state == LC_IDLE:
      if standby_ready and now >= self.lc_retry_after:
        self.lc_engage_for_lc = False
        self.lcc_hold_time = GEAR_ACTIVATE_SEQUENCE_FRAMES
        self.lc_state = LC_ENGAGE
        self.lc_t0 = now
        print('[StockLC] engage gear x2 (acc on, npl=1, standby)')
        return 0

      if not lane_state_ok:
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
        print('[StockLC] trigger turnlight=%d (npl=2, for LC)'
              % (4 if self.lc_dir == 1 else 2))
        return 0

      if CS.npilot_sys_state == 3:
        return 0

      if STOCK_LC_AUTO_ENGAGE and CS.npilot_sys_state in (0, 1):
        self.lc_engage_for_lc = True
        self.lcc_hold_time = GEAR_ACTIVATE_SEQUENCE_FRAMES
        self.lc_state = LC_ENGAGE
        self.lc_t0 = now
        print('[StockLC] engage gear x2 (npl=%d, for LC)' % CS.npilot_sys_state)
        return 0
      return 0

    if self.lc_state == LC_ENGAGE:
      if CS.npilot_sys_state == 2:
        if self.lc_engage_for_lc:
          self.lc_state = LC_TRIGGER
          self.lc_turn_until = now + LC_HOLD_SEC
          self.lc_turn_t0 = now
          self.lc_t0 = now
          print('[StockLC] trigger turnlight=%d' % (4 if self.lc_dir == 1 else 2))
        else:
          self.lc_state = LC_IDLE
          self.lc_t0 = now
          print('[StockLC] standby engage done (npl=2)')
      else:
        if not self.lc_engage_for_lc and not standby_ready:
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

    if self.lc_state == LC_TRIGGER:
      if now >= self.lc_turn_until:
        self.lc_state = LC_WAIT
        self.lc_t0 = now
      return 0

    if self.lc_state == LC_WAIT:
      lci = int(CS.lane_change_info)
      elapsed = int(now - self.lc_t0)
      if elapsed != self._lc_wait_log_sec:
        self._lc_wait_log_sec = elapsed
        print('[StockLC] wait LCI=%d (t=%ds)' % (lci, elapsed))

      if lci in (2, 6):
        self._set_lc_permit(True)
        self.lc_state = LC_EXECUTE
        self.lc_t0 = now
        print('[StockLC] permitted by stock (LCI=%d)' % lci)
      elif lci in (1, 3, 4, 7):
        print('[StockLC] rejected by stock (LCI=%d)' % lci)
        self._reject_stock_lanechange()
      elif now - self.lc_t0 > LC_T_TOTAL_SEC:
        print('[StockLC] wait timeout, last LCI=%d' % lci)
        self._reject_stock_lanechange()
      return 0

    if self.lc_state == LC_EXECUTE:
      lci = int(CS.lane_change_info)
      if lci in (3, 4):
        print('[StockLC] lane change end (LCI=%d)' % lci)
        self.lc_state = LC_FINISH
        self.lc_t0 = now
        self.lc_finish_cancel_sent = False
      elif now - self.lc_t0 > LC_EXECUTE_TIMEOUT_SEC:
        print('[StockLC] execute timeout, force finish')
        self.lc_state = LC_FINISH
        self.lc_t0 = now
        self.lc_finish_cancel_sent = False
      return 0

    if self.lc_state == LC_FINISH:
      self.lc_state = LC_IDLE
      self.lc_t0 = now
      self._set_lc_permit(False)
      return 0

    return 0

  # ------------------------------------------------------------------
  def _build_steer_accel_messages(self, CC, CS, actuators, hud_control, can_sends):
    accel = float(np.clip(actuators.accel,
                          CarControllerParams.ACCEL_MIN, CarControllerParams.ACCEL_MAX))

    acc_req, accel_des, dec_to_stop = self._compute_accel_request(CC, CS, accel)
    lat_active, steer_des = self._compute_steer_angle(CC, CS, actuators, hud_control)
    light = self._compute_blinker_state(CC, CS)
    ihbc = self._compute_highbeam_pulse(CS, hud_control)

    self.fr02_counter = (self.fr02_counter + 1) & 0x0F

    # 0x08E: single bus0 transmit. Template comes from CS.latest_08e.
    from opendbc.car.neta_l import neta_lcan
    tpl = getattr(CS, 'latest_08e', None)
    if tpl is not None and len(tpl) == 16:
      addr, dat, bus = neta_lcan.build_08e(
        tpl, steer_des, self.fr02_counter,
        lat_active=lat_active, long_active=CC.longActive, accel=accel)
      can_sends.append((addr, dat, bus))

  def _build_state_messages(self, CC, CS, hud_control, can_sends):
    self._handle_debug_cmd()
    self._update_stock_lanechange(CC, CS, hud_control)
    self._compute_turn_light()

    if self.lc_state != self.lc_state_written:
      self._queue_param('StockLcState', self.lc_state)
      self.lc_state_written = self.lc_state

    self._compute_gear_request(CS)

  def _build_hmi_event_messages(self, CS, can_sends):
    if self.lccButton_pre is None:
      self.lccButton_pre = self.lccButton
      return
    if self.lcc_settle_frames < LCC_BUTTON_SETTLE_FRAMES:
      self.lcc_settle_frames += 1
      return
    self.lccButton_pre = self.lccButton

  def update(self, CC, CS, now_nanos):
    can_sends = []
    self._build_steer_accel_messages(CC, CS, CC.actuators, CC.hudControl, can_sends)
    self._build_state_messages(CC, CS, CC.hudControl, can_sends)
    self._build_hmi_event_messages(CS, can_sends)

    self.frame += 1
    new_actuators = CC.actuators.copy() if hasattr(CC.actuators, 'copy') else CC.actuators
    try:
      new_actuators.steeringAngleDeg = self.apply_angle_last
    except Exception:
      pass
    return new_actuators, can_sends
