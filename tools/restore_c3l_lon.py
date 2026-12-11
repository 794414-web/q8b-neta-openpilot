#!/usr/bin/env python3
"""
把 neta carcontroller.py 的纵向发送路径恢复成 C3L 原版（解密明文）行为。

原版出处（本仓库解密件，只读对照）：
  .workbuddy/neta_decrypted/compare/x/明文/carcontroller.py.1shot.cdc.py
  .workbuddy/neta_decrypted/compare/x/明文/carcontroller.py.1shot.das
  .workbuddy/neta_decrypted/compare/x/明文/values.py.1shot.das

原版四件事，本脚本逐项还原：

  1) 0x08E  make_can_msg 的总线 = CAN.ECAN      （.das: offset 500 LOAD_ATTR ECAN）
  2) 0x193  make_can_msg 的总线 = CAN.ECAN      （.das: offset 242 LOAD_ATTR ECAN）
  3) 0x193  在 _build_state_messages 里无条件 append，不做任何节流
  4) 0x08E  的字段集是原厂 DBC 键名，accel 走 ADCS2_LongitudCtrlTargetAccel，
     CRC 用「先 make_can_msg 取 payload[1] → cal_crc8 → 再打包一次」，
     不用手工改 data[13]/data[14]

用法：
  python tools/restore_c3l_lon.py --diff     # 只打印差异，不改文件
  python tools/restore_c3l_lon.py --apply    # 备份后落地
  python tools/restore_c3l_lon.py --revert   # 回到本次 apply 之前
"""

import argparse
import difflib
import os
import shutil
import sys
import time

TARGET = os.path.join('opendbc_repo', 'opendbc', 'car', 'neta', 'carcontroller.py')

# ---------------------------------------------------------------- 补丁块
# (名字, 原字符串, 新字符串)
PATCHES = []

PATCHES.append((
  'E1 0x08E 字段集恢复原版 + 原版 CRC 两段式打包',
  """    msg.update({
      # b0：只留 LAT_REQ。原车模板 b0=0x06（bit1|bit2 未激活签名），激活帧应为 0x01。
      'ADCS2_NNP_SystemFaultStatus': 0,
      'ADCS_Pilot_SystemFaultStatus': 0,
      'ADCS2_EPS_LDPState': 0,
      'ADCS2_ADAS_EPSAngleReqSt': 1 if lcc_req else 0,
      # LateralCtrlType=3 → b1 bit4|bit3 = LONG_ENABLE|LONG_ACTIVE = 0x18。
      # 原厂 ACC 激活同为 0x18（R203 D6），故 lcc_req or acc_req。
      'ADCS2_ADAS_EPSLateralCtrlType': 3 if (lcc_req or acc_req) else 0,
      'ADCS2_ADAS_EPSAngleReq': steer_angle_des,
      # b5 整字节 = TURN_TYPE
      'ADCS2_ADAS_IHBCSysState': turn_type & 0x07,
      'ADCS2_ALCDirection': (turn_type >> 3) & 0x07,
      'ADCS2_ACC_EpbReq': (turn_type >> 6) & 0x03,
      'ADCS2_longitudCtrlType': handshake,
      'ADCS2_LongitudCtrlAccelCtrlReq': handshake,
      'ADCS2_MsgCounter0': counter,
    })

    min_follow_dist_threshold = 0

    switch_to_stock_lon = (
      lead_distance <= min_follow_dist_threshold
      and lead_distance > 0.2
      and (ego_speed_kph < min_ego_speed_threshold
           or ego_speed_kph < min_follow_dist_threshold)
      and lead_rel_speed < int(min_lead_speed_threshold * 3.6)
      and abs(steering_angle_deg) < min_steer_angle_threshold
    )

    if not switch_to_stock_lon:
      msg.update({
        'ADCS2_LongitudCtrlDecToStopReq': dec_to_stop_req,
        'ADCS2_LongitudCtrlDriveOff': drive_off_req,
      })

    # ----------------------------------------------------------------
    # YJ-FIX25 —— accel 按 counts 直写，绕开 neta_s_canfd.dbc 的 (0.01,-10.23)
    # enc = round(accel / ACCEL_K) + 1023；data[13]=enc>>3；data[14]=((enc&7)<<5)|0x10
    # ----------------------------------------------------------------
    _addr, _payload, _ = packer.make_can_msg('ADCS_Fr02_08E', _bus, msg)
    data = bytearray(_payload)
    if acc_req:
      _accel = 0.0 if switch_to_stock_lon else float(accel_des)
      enc = int(round(_accel / ACCEL_K)) + ACCEL_ENC_ZERO
      if enc < ACCEL_ENC_MIN:
        enc = ACCEL_ENC_MIN
      elif enc > ACCEL_ENC_MAX:
        enc = ACCEL_ENC_MAX
      data[13] = (enc >> 3) & 0xFF
      data[14] = ((enc & 0x07) << 5) | ACCEL_B14_CONST
    else:
      data[13] = ACCEL_IDLE_B13
      data[14] = ACCEL_IDLE_B14
    data[7] = cal_crc8(get_checksum_data(data))
    return (_addr, bytes(data), _bus)

  return packer.make_can_msg('ADCS_Fr02_08E', _bus, msg)   # YJ-FIX25: bypass 直通
""",
  """    # C3L 原版（.das: create_control_ADCS_Fr02_08E offset 36..280）：
    # 只覆盖这 8 个信号，其余 0x08E 位全部继承原厂 raw_msg（含 b10 恒 0x7F、
    # b12 握手位、b5 TURN_TYPE 的原始风味），不做任何手工字节重编码。
    msg.update({
      'ADCS2_ADAS_IHBCSysState': ihbc,
      'ADCS2_LongitudCtrlAccelCtrlReq': 3 if acc_req else 0,
      'ADCS2_longitudCtrlType': 1 if acc_req else 0,
      'ADCS2_ADAS_EPSAngleReqSt': 1 if lcc_req else 0,
      'ADCS2_ADAS_EPSAngleReq': steer_angle_des,
      'ADCS2_ADAS_EPSLateralCtrlType': 3 if lcc_req else 0,
      'ADCS2_ALCDirection': light,
      'ADCS2_MsgCounter0': counter,
    })

    # 原版无条件把阈值清零（字节码 offset 120..122 LOAD_CONST 0; STORE_FAST），
    # 于是 lead_distance <= 0 恒不成立，_hold 恒 False，accel 三元组每帧都写。
    min_follow_dist_threshold = 0

    _hold = (
      lead_distance <= min_follow_dist_threshold
      and lead_distance > 0.2
      and (0 < ego_speed_kph < min_ego_speed_threshold)
      and lead_rel_speed < int(min_lead_speed_threshold / CV.MS_TO_KPH)
      and abs(steering_angle_deg) < min_steer_angle_threshold
    )

    if not _hold:
      msg.update({
        'ADCS2_LongitudCtrlTargetAccel': accel_des,
        'ADCS2_LongitudCtrlDecToStopReq': dec_to_stop_req,
        'ADCS2_LongitudCtrlDriveOff': drive_off_req,
      })

    # 原版 CRC 两段式（字节码 offset 328..520）：
    #   data = packer.make_can_msg(..., ECAN, msg)[1]
    #   msg['ADCS2_Checksum0'] = cal_crc8(get_checksum_data(data))
    #   return packer.make_can_msg(..., ECAN, msg)
    _payload = packer.make_can_msg('ADCS_Fr02_08E', _bus, msg)[1]
    msg.update({'ADCS2_Checksum0': cal_crc8(get_checksum_data(_payload))})
    return packer.make_can_msg('ADCS_Fr02_08E', _bus, msg)
""",
))

PATCHES.append((
  'E2 0x193 总线 CAM -> ECAN（原版 ECAN）',
  """  # [YJ-FIX4-193CAM] 0x193 必须发 cam(bus2): 原车 0x193 在 bus2, 域控在 bus2 读.
  # 原先用 CAN.ECAN(=pt=0) 导致 ACCState/SetSpeed 从未到达域控, accStateCan 恒为 6.
  return packer.make_can_msg('ADCS_Fr08_193', CAN.CAM, msg)
""",
  """  # C3L 原版（.das: offset 242 LOAD_ATTR ECAN）：0x193 发 ECAN = CanBus.pt。
  # 原版两条纵向帧（0x08E / 0x193）都走 pt，没有一条走 cam。
  return packer.make_can_msg('ADCS_Fr08_193', CAN.ECAN, msg)
""",
))

PATCHES.append((
  'E3 0x193 无条件每周期发（去掉 send_193 门控）',
  """    # YJ-FIX27: 0x193 默认不发（c3l 原版是无门控每帧都发，抢了原车 ADAS 的 ID）。
    # OEM master DBC：不发；b20 一个位都不能动（动则双闪）。台架用 Param YJ193Enable=1。
    if self.send_193:
      can_sends.append(create_display_ADCS_Fr08_193(
        self.packer_pt, self.CAN, CS.Fr08_193_raw_msg,
        set_speed_kph=set_speed, acc_enabled=CS.acc_enabled,
        acc_distance_index=distance, pilot_sys_state=sys_state,
        use_nnp=hud_control.yjlccnnpico, lane_change_dir=hud_control.yjlanedirt,
        lane_change_info=hud_control.yjlanestate,
        bypass=self.bypass_raw_msg))
""",
  """    # C3L 原版（.das: _build_state_messages offset 1786..2018）：
    # 无条件 append，每控制周期一帧，Python 侧不做任何节流。
    # 线上实际频率由 panda safety 的 NETA_TX_MSGS 限，Python 自己降频会打乱
    # b20 序列字节（实测 b20 逐帧 0x81/0x8d/0x01/0x0d/0xad 轮转）。
    can_sends.append(create_display_ADCS_Fr08_193(
      self.packer_pt, self.CAN, CS.Fr08_193_raw_msg,
      set_speed_kph=set_speed, acc_enabled=CS.acc_enabled,
      acc_distance_index=distance, pilot_sys_state=sys_state,
      use_nnp=hud_control.yjlccnnpico, lane_change_dir=hud_control.yjlanedirt,
      lane_change_info=hud_control.yjlanestate,
      bypass=self.bypass_raw_msg))
""",
))

PATCHES.append((
  'E4 accel 闸门恢复原版布尔式（不要求 longActive）',
  """    if not CC.longActive or CS.out.cruiseState.idbEPBActive or CS.out.gasPressed:
      return acc_req, dec_to_stop_req, drive_off_req
""",
  """    # C3L 原版（.das: _compute_accel_request offset 20..46）：
    #   if CC.longActive and CS.idbEPBActive or CS.gasPressed: return (False, 0, 0)
    # 运算符优先级是 (longActive and EPB) or gasPressed —— 原版不要求 longActive。
    if (CC.longActive and CS.out.cruiseState.idbEPBActive) or CS.out.gasPressed:
      return acc_req, dec_to_stop_req, drive_off_req
""",
))


def read(path):
  with open(path, 'r', encoding='utf-8', newline='') as f:
    return f.read()


def write(path, s):
  with open(path, 'w', encoding='utf-8', newline='') as f:
    f.write(s)


def to_nl(s, ref):
  """按目标文件的换行风格转换补丁文本。"""
  crlf = '\r\n' in ref
  s = s.replace('\r\n', '\n')
  return s.replace('\n', '\r\n') if crlf else s


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--apply', action='store_true')
  ap.add_argument('--revert', action='store_true')
  ap.add_argument('--diff', action='store_true')
  ap.add_argument('--file', default=TARGET)
  args = ap.parse_args()

  if not os.path.isfile(args.file):
    print('找不到目标文件: %s' % args.file)
    return 2

  if args.revert:
    cands = []
    d = os.path.dirname(os.path.abspath(args.file))
    base = os.path.basename(args.file)
    for n in os.listdir(d):
      if n.startswith(base + '.bak_c3lorig_'):
        cands.append(os.path.join(d, n))
    if not cands:
      print('没有 .bak_c3lorig_* 备份可还原')
      return 2
    latest = max(cands, key=os.path.getmtime)
    shutil.copy2(latest, args.file)
    print('已还原 -> %s (from %s)' % (args.file, latest))
    return 0

  src = read(args.file)
  out = src
  applied = []
  skipped = []

  for name, old, new in PATCHES:
    o = to_nl(old, src)
    n = to_nl(new, src)
    cnt = out.count(o)
    if cnt == 0:
      if out.count(n) > 0:
        skipped.append((name, '已是原版形态'))
      else:
        skipped.append((name, '锚点未命中'))
      continue
    if cnt > 1:
      skipped.append((name, '锚点重复 %d 次' % cnt))
      continue
    out = out.replace(o, n, 1)
    applied.append(name)

  print('=== 应用情况 ===')
  for name in applied:
    print('  [OK]   %s' % name)
  for name, why in skipped:
    print('  [SKIP] %s  -> %s' % (name, why))

  if args.diff or not args.apply:
    if out == src:
      print('\n文件无变化。')
    else:
      diff = difflib.unified_diff(src.splitlines(True), out.splitlines(True),
                                  fromfile=args.file + ' (current)',
                                  tofile=args.file + ' (c3l original)',
                                  n=3)
      sys.stdout.writelines(list(diff)[:400])
    return 0

  bak = args.file + '.bak_c3lorig_' + time.strftime('%Y%m%d_%H%M%S')
  shutil.copy2(args.file, bak)
  write(args.file, out)
  print('\n已写入 %s（%d 字节）' % (args.file, len(out.encode('utf-8'))))
  print('备份: %s' % bak)
  print('还原: python tools/restore_c3l_lon.py --revert')
  return 0


if __name__ == '__main__':
  sys.exit(main())
