#!/usr/bin/env python3
"""高频统计 carState 档位/刹车/ACC 状态分布，定位 acc_enabled 被清 0 的时刻。

用法: python tools/probe_gear_state.py --secs 5
"""
import argparse
import time
from collections import Counter

from cereal import messaging


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--secs', type=float, default=5.0)
  args = ap.parse_args()

  sm = messaging.SubMaster(['carState'])
  gear = Counter()
  brake = Counter()
  accen = Counter()
  pairs = Counter()
  samples = 0
  t0 = time.monotonic()

  while time.monotonic() - t0 < args.secs:
    sm.update(100)
    if not sm.updated['carState']:
      continue
    cs = sm['carState']
    samples += 1
    g = str(cs.gearShifter).split('.')[-1]
    gear[g] += 1
    brake[bool(cs.brakePressed)] += 1
    accen[bool(cs.cruiseState.enabled)] += 1
    pairs[(g, bool(cs.brakePressed), bool(cs.cruiseState.enabled))] += 1
    if samples <= 12:
      print('  %5.2f  vEgo=%5.2f  gear=%-8s brake=%d  accEn=%d  lccBtn=%d  spd=%5.1fkph' % (
        time.monotonic() - t0, cs.vEgo, g, int(cs.brakePressed),
        int(cs.cruiseState.enabled), int(cs.cruiseState.lccButton),
        cs.cruiseState.speed * 3.6))

  print('-' * 78)
  print('samples = %d' % samples)
  print('gear 分布   : %s' % dict(gear))
  print('brake分布   : %s' % dict(brake))
  print('accEn 分布  : %s' % dict(accen))
  print('(gear,brake,accEn) 组合:')
  for k, v in pairs.most_common(10):
    print('   %-30s x%d  (%.1f%%)' % (str(k), v, 100.0 * v / max(samples, 1)))


if __name__ == '__main__':
  main()
