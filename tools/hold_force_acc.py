#!/usr/bin/env python3
"""持续下发强制 ACC 参数，并逐样本记录 accEn / latActive / longActive 的联动。

一次性下发会被 carstate 消费掉（put_bool(False)），一旦踩刹车 acc_enabled 就被
原厂安全逻辑清 0 且不会再置回。本脚本每 --period 秒补发一次，保证 acc_enabled
能在松开刹车的第一个状态机周期内被重新置位。

用法:
  python tools/hold_force_acc.py --secs 20 --speed 40 --period 0.25
  python tools/hold_force_acc.py --secs 20 --stop        # 只观测不强制
"""
import argparse
import time

from cereal import messaging
from openpilot.common.params import Params


def put_int(p, k, v):
  for cand in (v, str(v)):
    try:
      p.put(k, cand)
      return
    except Exception:
      continue


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--secs', type=float, default=20.0)
  ap.add_argument('--speed', type=int, default=40)
  ap.add_argument('--period', type=float, default=0.25)
  ap.add_argument('--stop', action='store_true')
  args = ap.parse_args()

  p = Params()
  sm = messaging.SubMaster(['carState', 'carControl'])
  t0 = time.monotonic()
  last_push = 0.0
  rows = 0
  seen_long = 0
  seen_lat = 0

  print('t     gear   brk accEn lat longEn  ang     tq   enabled  aTarget  act')
  print('-' * 84)

  while time.monotonic() - t0 < args.secs:
    now = time.monotonic()
    if not args.stop and now - last_push >= args.period:
      put_int(p, 'YJForceAccSetSpeed', args.speed)
      put_int(p, 'YJForceAccEnabled', 1)
      last_push = now

    sm.update(50)
    if not sm.updated['carState']:
      continue
    cs = sm['carState']
    cc = sm['carControl']
    rows += 1
    lat = bool(cc.latActive)
    lng = bool(cc.longActive)
    seen_lat += int(lat)
    seen_long += int(lng)

    if rows % 20 == 0 or lng or lat:
      print('%5.2f  %-6s %d   %d     %d   %d     %6.1f %6.2f   %d        %6.2f   %s' % (
        now - t0, str(cs.gearShifter).split('.')[-1][:6], int(cs.brakePressed),
        int(cs.cruiseState.enabled), int(lat), int(lng),
        cs.steeringAngleDeg, cs.steeringTorque,
        int(cc.enabled), cc.actuators.accel,
        ('LAT' if lat else '') + ('LONG' if lng else '')))

  print('-' * 84)
  print('rows=%d  longActive 命中 %d (%.1f%%)  latActive 命中 %d (%.1f%%)' % (
    rows, seen_long, 100.0 * seen_long / max(rows, 1), seen_lat, 100.0 * seen_lat / max(rows, 1)))

  if not args.stop:
    put_int(p, 'YJForceAccEnabled', 0)
    put_int(p, 'YJForceAccSetSpeed', 0)
    print('参数已清零')


if __name__ == '__main__':
  main()
