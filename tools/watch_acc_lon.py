#!/usr/bin/env python3
"""watch_acc_lon.py —— 等 D 档 + 松刹车 + EPB 释放，自动录 08E 纵向请求。

用法（车机上，op 运行中）：
  cd /home/sxq/zuixin && .venv/bin/python tools/watch_acc_lon.py
  # 可选：顺手把智驾启动请求拉起来
  cd /home/sxq/zuixin && .venv/bin/python tools/watch_acc_lon.py --force

输出：/tmp/acc_lon_watch.csv，列：
  t, gear, v_ego, brake, gas, epb, acc_avail, acc_en, lonActive,
  accel_cmd, longState, ctrlType, accelReq, targetAccel, decToStop, driveOff, counter

判据（原版 _compute_accel_request，das offset 128..288）：
  acc_req = longActive and not idbEPBActive and not gasPressed
  acc_req=True  -> 08E longitudCtrlType=1, LongitudCtrlAccelCtrlReq=3
  acc_req=False -> 两者都是 0
"""
import argparse
import csv
import sys
import time

sys.path.insert(0, '/home/sxq/zuixin')

from cereal import messaging

OUT = '/tmp/acc_lon_watch.csv'


def mot(data, start, length):
  val = 0
  pos = start
  for _ in range(length):
    bi, oi = pos // 8, pos % 8
    if bi >= len(data):
      return None
    val = (val << 1) | ((data[bi] >> oi) & 1)
    pos = pos + 15 if oi == 0 else pos - 1
  return val


def dec08e(d):
  target_raw = mot(d, 111, 11)
  return {
    'ctrlType': mot(d, 98, 3),
    'accelReq': mot(d, 116, 1),
    'targetAccel': None if target_raw is None else round(target_raw * 0.0106875 - 10.9333125, 3),
    'decToStop': mot(d, 99, 1),
    'driveOff': mot(d, 100, 1),
    'counter': mot(d, 51, 4),
  }


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--force', action='store_true',
                  help='等条件满足时写 YJForceAccEnabled=1（8889 智驾启动请求的同一个键）')
  ap.add_argument('--dur', type=float, default=60.0, help='触发后录制秒数，默认 60')
  ap.add_argument('--wait', type=float, default=1800.0, help='等 D 档的最长秒数，默认 1800')
  args = ap.parse_args()

  p = None
  if args.force:
    from openpilot.common.params import Params
    p = Params()

  sm = messaging.SubMaster(['carState', 'carControl', 'sendcan'])
  print('[watch] 等 D 档 + 松刹车 + EPB 释放 ...', flush=True)

  t_wait = time.time()
  armed = False
  while time.time() - t_wait < args.wait:
    sm.update(100)
    cs = sm['carState']
    if str(cs.gearShifter) == 'drive' and not cs.brakePressed and not cs.cruiseState.idbEPBActive:
      armed = True
      break

  if not armed:
    print('[watch] 超时未等到条件（gear=drive / brk=False / epb=False）', flush=True)
    return 1

  print(f'[watch] 条件满足，开始录 {args.dur:.0f}s', flush=True)
  if p is not None:
    p.put_int('YJForceAccEnabled', 1)
    print('[watch] 已写 YJForceAccEnabled=1', flush=True)

  f = open(OUT, 'w', newline='')
  w = csv.writer(f)
  w.writerow(['t', 'gear', 'v_ego', 'brake', 'gas', 'epb', 'acc_avail', 'acc_en',
              'lonActive', 'accel_cmd', 'longState', 'ctrlType', 'accelReq',
              'targetAccel', 'decToStop', 'driveOff', 'counter'])

  t0 = time.time()
  last_sig = None
  n_rows = 0
  stats = {}
  while time.time() - t0 < args.dur:
    sm.update(50)
    sig = None
    if sm.updated['sendcan']:
      for fr in sm['sendcan']:
        if fr.address == 0x08E:
          sig = dec08e(bytes(fr.dat))
    if sig is None and last_sig is not None:
      sig = last_sig
    if sig is not None:
      last_sig = sig
    if not sm.updated['carControl']:
      continue
    cs = sm['carState']
    cc = sm['carControl']
    a = cc.actuators
    s = sig or {}
    row = [round(time.time() - t0, 2), str(cs.gearShifter), round(cs.vEgo, 2),
           int(cs.brakePressed), int(cs.gasPressed), int(cs.cruiseState.idbEPBActive),
           int(cs.cruiseState.available), int(cs.cruiseState.enabled),
           int(cc.longActive), round(a.accel, 2), a.longControlState,
           s.get('ctrlType'), s.get('accelReq'), s.get('targetAccel'),
           s.get('decToStop'), s.get('driveOff'), s.get('counter')]
    w.writerow(row)
    n_rows += 1
    key = (row[11], row[12])
    stats[key] = stats.get(key, 0) + 1

  f.close()
  print(f'[watch] 写入 {OUT}  行数={n_rows}', flush=True)
  print('[watch] (longitudCtrlType, LongitudCtrlAccelCtrlReq) 分布：', flush=True)
  for k in sorted(stats, key=lambda x: (x[0] is None, x[0])):
    print(f'   ctrlType={k[0]} accelReq={k[1]}  x{stats[k]}', flush=True)
  return 0


if __name__ == '__main__':
  sys.exit(main())
