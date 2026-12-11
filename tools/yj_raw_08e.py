#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yj_raw_08e.py —— 绕开 openpilot 全栈，用 panda 直接发 0x08E 角度请求。

回答两个问题：
  1) 我们编出来的 0x08E 帧本身对不对（能不能被 EPS 接受）
  2) 车在静止/低速下会不会执行转向角请求

流程：
  stop openpilot -> panda 独占 -> 扫总线找原厂 0x08E 作模板 -> 用 carcontroller
  同一套打包/CRC 逻辑改角度 -> 100Hz 连发 -> 同时回读 EPS 反馈 -> 回正 -> 恢复 openpilot

用法（小主机）：
  sudo systemctl stop openpilot
  /home/sxq/zuixin/.venv/bin/python tools/yj_raw_08e.py --angle 50 --secs 4
  /home/sxq/zuixin/.venv/bin/python tools/yj_raw_08e.py --angle 50 --secs 4 --accel 1.0
  /home/sxq/zuixin/.venv/bin/python tools/yj_raw_08e.py --angle 50 --secs 4 --keep-op   # 不发停止/恢复

参数默认值：angle=50, secs=4, hz=100, bus=auto
"""
import argparse
import os
import subprocess
import sys
import time

sys.path.insert(0, '/home/sxq/zuixin')

DBC_NAME = 'neta_s_canfd'
ADDR_08E = 0x08E
ADDR_0B1 = 0x0B1   # EPS_Fr01_0B1 实际转角/扭杆力矩
ADDR_0B2 = 0x0B2   # EPS_Fr02_0B2 ADAS_Available / ADAS_Active / PA_CtrlAbortFeedback


def sh(cmd, check=False):
  try:
    subprocess.run(cmd, shell=True, check=check, timeout=30)
    return True
  except Exception as e:
    print('CMD FAIL:', cmd, e)
    return False


def load_modules():
  from panda import Panda
  from opendbc.can import CANPacker, CANParser
  from opendbc.car.neta.carcontroller import cal_crc8, get_checksum_data
  return Panda, CANPacker, CANParser, cal_crc8, get_checksum_data


def build_08e(packer, raw_msg, angle, counter, lcc_req, accel, acc_req, cal_crc8, get_checksum_data):
  msg = dict(raw_msg)
  msg.update({
    'ADCS2_ADAS_EPSAngleReqSt': 1 if lcc_req else 0,
    'ADCS2_ADAS_EPSAngleReq': float(angle),
    'ADCS2_ADAS_EPSLateralCtrlType': 3 if lcc_req else 0,
    'ADCS2_LongitudCtrlAccelCtrlReq': 1 if acc_req else 0,
    'ADCS2_longitudCtrlType': 1 if acc_req else 0,
    'ADCS2_LongitudCtrlTargetAccel': float(accel),
    'ADCS2_MsgCounter0': counter & 0x0F,
  })
  data = bytes(packer.make_can_msg('ADCS_Fr02_08E', 0, msg)[1])
  msg['ADCS2_Checksum0'] = cal_crc8(get_checksum_data(data))
  addr, dat, _ = packer.make_can_msg('ADCS_Fr02_08E', 0, msg)
  return addr, bytes(dat)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--angle', type=float, default=50.0)
  ap.add_argument('--secs', type=float, default=4.0)
  ap.add_argument('--hz', type=float, default=100.0)
  ap.add_argument('--accel', type=float, default=0.0)
  ap.add_argument('--bus', type=int, default=-1, help='-1 = 自动探测')
  ap.add_argument('--keep-op', action='store_true')
  args = ap.parse_args()

  Panda, CANPacker, CANParser, cal_crc8, get_checksum_data = load_modules()

  if not args.keep_op:
    print('[1/6] stop openpilot')
    sh('sudo -n systemctl stop openpilot')

  print('[2/6] init panda')
  p = Panda()
  try:
    p.set_safety_mode(Panda.SAFETY_ALDOUTPUT)
  except Exception as e:
    print('  set_safety_mode skip:', e)
  for fn in ('set_can_fd', 'set_canfd'):
    if hasattr(p, fn):
      try:
        getattr(p, fn)(True)
        print('  CAN FD on via', fn)
      except Exception as e:
        print('  %s fail: %s' % (fn, e))
      break
  try:
    p.set_power_saving(False)
  except Exception:
    pass

  print('[3/6] sniff 0x08E on all buses (3s)')
  packer = CANPacker(DBC_NAME)
  last = {}
  seen = {}
  t_end = time.monotonic() + 3.0
  while time.monotonic() < t_end:
    for addr, dat, bus, _ts in p.can_recv():
      if addr == ADDR_08E:
        last[bus] = bytes(dat)
        seen[bus] = seen.get(bus, 0) + 1
  if not last:
    print('  NO 0x08E SEEN. 检查: 点火/ACC 是否上电, panda 是否在这条 CAN 上')
    p.close()
    if not args.keep_op:
      sh('sudo -n systemctl start openpilot')
    return 2
  print('  0x08E 出现总线:', {k: v for k, v in seen.items()})
  tx_bus = args.bus if args.bus >= 0 else max(seen, key=seen.get)
  raw_dat = last[tx_bus]
  print('  TX bus =', tx_bus, ' 模板长度 =', len(raw_dat))

  parser = CANParser(DBC_NAME, [('ADCS_Fr02_08E', 0)], tx_bus)
  parser.update([(time.monotonic_ns(), [(ADDR_08E, raw_dat, tx_bus)])])
  raw_msg = dict(parser.vl['ADCS_Fr02_08E'])
  print('  模板关键位: EPSAngleReqSt=%s EPSAngleReq=%s LatCtrlType=%s AccelCtrlReq=%s cnt=%s' % (
    raw_msg.get('ADCS2_ADAS_EPSAngleReqSt'), raw_msg.get('ADCS2_ADAS_EPSAngleReq'),
    raw_msg.get('ADCS2_ADAS_EPSLateralCtrlType'), raw_msg.get('ADCS2_LongitudCtrlAccelCtrlReq'),
    raw_msg.get('ADCS2_MsgCounter0')))

  eps_parser = CANParser(DBC_NAME, [('EPS_Fr01_0B1', 0), ('EPS_Fr02_0B2', 0)], tx_bus)

  print('[4/6] send angle=%.1f accel=%.2f for %.1fs @%.0fHz on bus %d' % (
    args.angle, args.accel, args.secs, args.hz, tx_bus))
  dt = 1.0 / args.hz
  t_end = time.monotonic() + args.secs
  counter = int(raw_msg.get('ADCS2_MsgCounter0', 0))
  n_send = 0
  next_log = 0.0
  latest = {'angle': None, 'torque': None, 'active': None, 'avail': None, 'abort': None}
  while time.monotonic() < t_end:
    t0 = time.monotonic()
    frames = p.can_recv()
    eps_frames = []
    for addr, dat, bus, _ts in frames:
      if addr in (ADDR_0B1, ADDR_0B2):
        eps_frames.append((addr, bytes(dat), bus))
    if eps_frames:
      eps_parser.update([(time.monotonic_ns(), eps_frames)])
      vl1 = eps_parser.vl['EPS_Fr01_0B1']
      vl2 = eps_parser.vl['EPS_Fr02_0B2']
      latest['angle'] = vl1.get('EPS1_SteeringAngle')
      latest['torque'] = vl1.get('EPS1_TorsionBarTorque')
      latest['active'] = vl2.get('EPS2_ADAS_Active')
      latest['avail'] = vl2.get('EPS2_ADAS_Available')
      latest['abort'] = vl2.get('EPS2_PA_CtrlAbortFeedback')

    counter = (counter + 1) & 0x0F
    addr, dat = build_08e(packer, raw_msg, args.angle, counter, True,
                          args.accel, args.accel != 0.0 or True, cal_crc8, get_checksum_data)
    p.can_send(addr, dat, tx_bus)
    n_send += 1

    now = time.monotonic()
    if now >= next_log:
      next_log = now + 0.5
      print('  t=%4.1fs sent=%5d | 实际转角=%s 扭杆力矩=%s ADAS_Avail=%s ADAS_Active=%s Abort=%s' % (
        args.secs - (t_end - now), n_send,
        '{:.1f}'.format(latest['angle']) if latest['angle'] is not None else 'NA',
        '{:.2f}'.format(latest['torque']) if latest['torque'] is not None else 'NA',
        latest['avail'], latest['active'], latest['abort']))

    sleep = dt - (time.monotonic() - t0)
    if sleep > 0:
      time.sleep(sleep)

  print('[5/6] 回正 0 度 1s')
  t_end = time.monotonic() + 1.0
  while time.monotonic() < t_end:
    counter = (counter + 1) & 0x0F
    addr, dat = build_08e(packer, raw_msg, 0.0, counter, False, 0.0, False, cal_crc8, get_checksum_data)
    p.can_send(addr, dat, tx_bus)
    time.sleep(dt)

  p.close()
  print('[6/6] done, sent', n_send)
  if not args.keep_op:
    sh('sudo -n systemctl start openpilot')
  return 0


if __name__ == '__main__':
  sys.exit(main())
