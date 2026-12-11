#!/usr/bin/env python3
"""下发/清除强制 ACC 参数，并立即回读确认。

用法:
  python tools/set_force_acc.py --on  --speed 40
  python tools/set_force_acc.py --off
"""
import argparse


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--on', action='store_true')
  ap.add_argument('--off', action='store_true')
  ap.add_argument('--speed', type=int, default=40)
  args = ap.parse_args()

  from openpilot.common.params import Params
  p = Params()

  def _put(key, value):
    last = None
    for cand in (value, int(value), bool(int(value)), str(value)):
      try:
        p.put(key, cand)
        return cand
      except Exception as e:
        last = e
    raise last

  if args.off:
    _put('YJForceAccEnabled', 0)
    _put('YJForceAccSetSpeed', 0)
    print('CLEARED')
  else:
    _put('YJForceAccSetSpeed', args.speed)
    _put('YJForceAccEnabled', 1)
    print('FORCE_ON speed=%d' % args.speed)

  for k in ('YJForceAccEnabled', 'YJForceAccSetSpeed'):
    try:
      v = p.get(k)
      print('  %s = %r' % (k, v))
    except Exception as e:
      print('  %s ERR %s' % (k, e))


if __name__ == '__main__':
  main()
