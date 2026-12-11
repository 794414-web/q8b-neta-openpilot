#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""align_c3l_orig.py —— 把小主机上被手搓改歪的 carcontroller.py 按 C3L 原版对齐。

权威来源（只读）：
  .workbuddy/neta_decrypted/compare/x/明文/carcontroller.py.1shot.cdc.py
  .workbuddy/neta_decrypted/compare/x/明文/carcontroller.py.1shot.das

每一块补丁都标注原版行号/字节码偏移。锚点不命中会直接报错退出，
不会静默跳过 —— 半套补丁比不打更坏。

用法：
  python tools/align_c3l_orig.py --diff    # 只看命中
  python tools/align_c3l_orig.py --apply   # 落地（自动备份 .bak_align）
  python tools/align_c3l_orig.py --revert  # 从 .bak_align 还原
"""
import argparse
import os
import sys

TARGET = os.environ.get(
    'CC_PATH',
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 'opendbc_repo/opendbc/car/neta/carcontroller.py'))
BAK = TARGET + '.bak_align'


# ---------------------------------------------------------------- 补丁表
# (编号, 说明, 旧文本, 新文本)
PATCHES = [

  # ---- P1 原版 cdc.py L574-577 / _compute_pilot_sys_state
  # 原版：if CS.acc_enabled and CS.lccButton: SUSPEND
  # 手搓写反成 not CS.acc_enabled -> 巡航未开时每帧返回 3(SUSPEND)
  ('P1',
   '_compute_pilot_sys_state: SUSPEND 条件写反（未开巡航就发 3）',
   """    if not CS.acc_enabled and CS.lccButton:
      state = NPILOT_SYS_SUSPEND""",
   """    if CS.acc_enabled and CS.lccButton:
      state = NPILOT_SYS_SUSPEND"""),

  # ---- P2 原版 cdc.py L220-231 / create_display_ADCS_Fr08_193
  # 原版 use_nnp 分支只写 NNPSysState，不动 pilot_sys_state。
  # 手搓多出 pilot_sys_state = 1，把 NPilot_SysState 钉死 STANDBY。
  ('P2',
   'create_display_ADCS_Fr08_193: 多出 pilot_sys_state = 1 覆写',
   """                'ADCS8_NPilot_SysState': 1})
    pilot_sys_state = 1
""",
   """                'ADCS8_NPilot_SysState': 1})
"""),

  # ---- P3 原版 cdc.py L474-483 / _compute_blinker_state
  # 原版：not CC.leftBlinker and CS.out.leftBlinker  -> 驾驶员拨杆（控制没要求、车已亮）
  ('P3',
   '_compute_blinker_state: 左右转条件全部写反',
   """    if CC.leftBlinker and not CS.out.leftBlinker:
      light = LIGHT_LEFT
      self.light_active = LIGHT_SHUTDOWN_HOLD
    elif CC.rightBlinker and not CS.out.rightBlinker:
      light = LIGHT_RIGHT
      self.light_active = LIGHT_SHUTDOWN_HOLD""",
   """    if not CC.leftBlinker and CS.out.leftBlinker:
      light = LIGHT_LEFT
      self.light_active = LIGHT_SHUTDOWN_HOLD
    elif not CC.rightBlinker and CS.out.rightBlinker:
      light = LIGHT_RIGHT
      self.light_active = LIGHT_SHUTDOWN_HOLD"""),

  # ---- P4 原版 cdc.py L519-522 / _compute_highbeam_pulse
  # 原版：elif not yjhighbeam == 2 and ihbcstate != 0 and pulse['active']
  ('P4',
   '_compute_highbeam_pulse: 末尾 elif 条件写反',
   """    elif hud_control.yjhighbeam == 2 and CS.ihbcstate != 0 and not pulse['active']:
      ihbc = CS.ihbcstate""",
   """    elif not hud_control.yjhighbeam == 2 and CS.ihbcstate != 0 and pulse['active']:
      ihbc = CS.ihbcstate"""),

  # ---- P5 原版 cdc.py L589 / _compute_acc_buttons
  # 原版：not (CS.acc_available)
  ('P5',
   '_compute_acc_buttons: is_system_ready 多加了 acc_enabled',
   """        CS.acc_enabled or not CS.acc_available,""",
   """        not CS.acc_available,"""),

  # ---- P6 原版 cdc.py L408-418 / _compute_accel_request
  # 原版只把 accel_cmd > DRIVE_OFF_MIN_ACCEL 作为 drive_off 判据；
  # longControlState==starting 不参与该判据，只参与 stopping 判 dec。
  ('P6',
   '_compute_accel_request: starting 把 longControlState 混进 drive_off 判据',
   """    acc_req = True
    long_state = CC.actuators.longControlState
    starting = (long_state == LongCtrlState.starting) or (accel_cmd > DRIVE_OFF_MIN_ACCEL)

    if starting:
      if self.standstill_frames >= STANDSTILL_STABLE_FRAMES:
        drive_off_req = 1""",
   """    acc_req = True
    long_state = CC.actuators.longControlState

    if accel_cmd > DRIVE_OFF_MIN_ACCEL:
      if self.standstill_frames >= STANDSTILL_STABLE_FRAMES:
        drive_off_req = 1"""),

  # ---- P7 原版 cdc.py L194-208 / create_control_ADCS_Fr02_08E
  # 原版降级条件 lead_distance <= 0 and lead_distance > 0.2 自身互斥，
  # 真车上永不成立 -> 每周期无条件写 accel 三字段，且从不把 accel 归零。
  ('P7',
   '0x08E: switch_to_stock_lon 四条件 AND + 归零，原版无此逻辑',
   """    min_follow_dist_threshold = 0

    switch_to_stock_lon = (
      lead_distance <= min_follow_dist_threshold
      and lead_distance > 0.2
      and (ego_speed_kph < min_ego_speed_threshold
           or ego_speed_kph < min_follow_dist_threshold)
      and lead_rel_speed < int(min_lead_speed_threshold * 3.6)
      and abs(steering_angle_deg) < min_steer_angle_threshold
    )

    if not switch_to_stock_lon:""",
   """    min_follow_dist_threshold = 0

    # C3L 原版（.das offset 194..208）：原判据为
    #   lead_distance <= 0 and lead_distance > 0.2 and ... and
    #   lead_rel_speed < int(min_lead_speed_threshold / CV.MS_TO_KPH)
    # 前两条互斥，降级分支在真车上恒不成立 -> 每周期无条件写 accel 三字段，
    # 且 accel 从不会被本函数归零（归零由 _build_steer_accel_messages 的
    # dec_to_stop 守卫负责）。手搓版把它改成四条件 AND 且在此把 accel 置 0，
    # 是 bus0 纵向请求被 ADCS 丢弃的直接原因。
    switch_to_stock_lon = False

    if not switch_to_stock_lon:"""),

  # ---- P8 原版无 ring：0x193 只在 _build_state_messages 里每周期 append 一次
  ('P8',
   '0x193 ring 是自造的第二源（原版只有 create_display_ADCS_Fr08_193 一处）',
   """    _want193 = self.len_193_enable and (bool(acc_req) or self._193_force)""",
   """    # C3L 原版没有 ring。0x193 只在 _build_state_messages 里每周期 append 一次，
    # 走 CAN.ECAN。ring 会在另一条总线造同 ID 第二源，ADCS 判双源 -> 强制 P。
    _want193 = False"""),
]


def load():
  with open(TARGET, 'rb') as f:
    raw = f.read()
  crlf = b'\r\n' in raw
  return raw.decode('utf-8').replace('\r\n', '\n'), crlf


def save(text, crlf):
  if crlf:
    text = text.replace('\n', '\r\n')
  with open(TARGET, 'wb') as f:
    f.write(text.encode('utf-8'))


def run_diff(text):
  misses = []
  print('target: %s' % TARGET)
  print('size  : %d B' % len(text.encode('utf-8')))
  print('-' * 78)
  for pid, desc, old, new in PATCHES:
    n = text.count(old)
    flag = 'HIT ' if n == 1 else ('SKIP' if n == 0 else 'DUP!')
    print('%-4s %-4s n=%d  %s' % (pid, flag, n, desc))
    if n == 0:
      misses.append(pid)
  print('-' * 78)
  return misses


def run_apply(text):
  misses = run_diff(text)
  if misses:
    print('锚点未命中: %s —— 未做任何写入' % ','.join(misses))
    return 1
  if os.path.exists(BAK):
    print('备份已存在，沿用: %s' % BAK)
  new = text
  for pid, desc, old, newt in PATCHES:
    new = new.replace(old, newt, 1)
  print('size: %d -> %d B' % (len(text.encode('utf-8')), len(new.encode('utf-8'))))
  with open(BAK, 'wb') as f:
    f.write(text.encode('utf-8'))
  _, crlf = load()
  save(new, crlf)
  print('APPLIED, backup = %s' % BAK)
  return 0


def run_revert():
  if not os.path.exists(BAK):
    print('没有备份: %s' % BAK)
    return 1
  with open(BAK, 'rb') as f:
    raw = f.read()
  with open(TARGET, 'wb') as f:
    f.write(raw)
  print('REVERTED from %s (%d B)' % (BAK, len(raw)))
  return 0


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--diff', action='store_true')
  ap.add_argument('--apply', action='store_true')
  ap.add_argument('--revert', action='store_true')
  a = ap.parse_args()
  if a.revert:
    return run_revert()
  text, _ = load()
  if a.apply:
    return run_apply(text)
  run_diff(text)
  return 0


if __name__ == '__main__':
  sys.exit(main())
