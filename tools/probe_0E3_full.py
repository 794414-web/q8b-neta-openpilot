#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_0E3_full.py —— 打印 0x0E3 全字节分布（区分 bus0 车上 / bus2 panda TX）。

用法: .venv/bin/python tools/probe_0E3_full.py --secs 5
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, 'opendbc_repo')


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--secs', type=float, default=5.0)
  ap.add_argument('--addr', default='0E3')
  a = ap.parse_args()
  addr = int(a.addr, 16)

  from cereal import messaging
  sm = messaging.SubMaster(['can'])
  t0 = time.monotonic()
  per_bus = {0: collections.defaultdict(collections.Counter),
             1: collections.defaultdict(collections.Counter),
             2: collections.defaultdict(collections.Counter)}
  lens = {0: collections.Counter(), 1: collections.Counter(), 2: collections.Counter()}
  n = {0: 0, 1: 0, 2: 0}

  while time.monotonic() - t0 < a.secs:
    sm.update(200)
    if not sm.updated['can']:
      continue
    for m in sm['can']:
      if m.address != addr:
        continue
      bus = m.src & 0x03
      d = bytes(m.dat)
      n[bus] = n.get(bus, 0) + 1
      lens.setdefault(bus, collections.Counter())[len(d)] += 1
      for i, b in enumerate(d):
        per_bus.setdefault(bus, collections.defaultdict(collections.Counter))[i][b] += 1

  for bus in sorted(n.keys()):
    if n[bus] == 0:
      continue
    print('=' * 70)
    print('bus%d  frames=%d  len=%s' % (bus, n[bus], dict(lens[bus])))
    last = max(per_bus[bus].keys()) if per_bus[bus] else -1
    for i in range(last + 1):
      c = per_bus[bus][i]
      if not c:
        print('  b%-2d  -' % i)
        continue
      tot = sum(c.values())
      vals = ', '.join('0x%02X:%d' % (v, k) for v, k in c.most_common(6))
      print('  b%-2d  %s' % (i, vals))


if __name__ == '__main__':
  main()
