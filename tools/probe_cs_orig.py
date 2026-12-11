#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_cs_orig.py —— 只读快照：carState 里的 ACC/LCC 状态 + carControl 实际请求。

判据（只看总线侧状态机字段，不看车动不动）：
  gearShifter       实档
  cruiseState.available   == acc_available（原版：D 档且未踩刹车）
  cruiseState.enabled     == acc_enabled
  cruiseState.lccButton   == lccButton
  cruiseState.gearPos     == CS1_GearPositionReqSt
  aDCS8ACCState / aDCS8NPilotSysState  ADCS 回读态
  CC.latActive / CC.longActive         openpilot 侧是否真在控

用法：
  .venv/bin/python tools/probe_cs_orig.py            # 100 帧（约 10 s）
  .venv/bin/python tools/probe_cs_orig.py 300        # 300 帧
"""
import sys
import time
from collections import Counter

from cereal import messaging

N = int(sys.argv[1]) if len(sys.argv) > 1 else 100

sm = messaging.SubMaster(['carState', 'carControl'])

rows = []
t0 = time.monotonic()
while len(rows) < N and time.monotonic() - t0 < N * 0.2 + 10:
  sm.update(100)
  if not sm.updated['carState']:
    continue
  cs = sm['carState']
  cc = sm['carControl']
  rows.append({
    'gear': str(cs.gearShifter),
    'avail': bool(cs.cruiseState.available),
    'en': bool(cs.cruiseState.enabled),
    'lccb': bool(cs.cruiseState.lccButton),
    'gpos': int(cs.cruiseState.gearPos),
    'spd': round(float(cs.cruiseState.speed) * 3.6, 1),
    'dist': int(cs.cruiseState.accDistanceLevel),
    'acc193': int(cs.aDCS8ACCState),
    'npi': int(cs.aDCS8NPilotSysState),
    'lci': int(cs.aDCS8Lanechangeinfor),
    'vego': round(float(cs.vEgo) * 3.6, 1),
    'brk': bool(cs.brakePressed),
    'gas': round(float(cs.gas), 2),
    'cEn': bool(cc.enabled),
    'lat': bool(cc.latActive),
    'lon': bool(cc.longActive),
    'accel': round(float(cc.actuators.accel), 2),
  })

if not rows:
  print('NO_SAMPLES  (carState 未订阅到，openpilot 是否在跑？)')
  raise SystemExit(1)

print(f'=== samples={len(rows)} ===')
print(f"{'gear':<10}{'avail':<7}{'en':<4}{'lccb':<6}{'gpos':<6}{'spd':<7}"
      f"{'dist':<6}{'acc193':<8}{'npi':<5}{'vego':<7}{'brk':<6}"
      f"{'cEn':<5}{'lat':<5}{'lon':<5}{'accel':<7}")
for r in rows[-25:]:
  print(f"{r['gear']:<10}{str(r['avail']):<7}{str(r['en']):<4}{str(r['lccb']):<6}"
        f"{r['gpos']:<6}{r['spd']:<7}{r['dist']:<6}{r['acc193']:<8}{r['npi']:<5}"
        f"{r['vego']:<7}{str(r['brk']):<6}{str(r['cEn']):<5}{str(r['lat']):<5}"
        f"{str(r['lon']):<5}{r['accel']:<7}")

print()
print('--- 分布统计 ---')
print('gear      :', dict(Counter(r['gear'] for r in rows)))
print('avail/en  :', dict(Counter((r['avail'], r['en']) for r in rows)))
print('lccButton :', dict(Counter(r['lccb'] for r in rows)))
print('gearPos   :', dict(Counter(r['gpos'] for r in rows)))
print('brake     :', dict(Counter(r['brk'] for r in rows)))
print('acc193    :', dict(Counter(r['acc193'] for r in rows)))
print('npilot    :', dict(Counter(r['npi'] for r in rows)))
print('CC lat/lon:', dict(Counter((r['lat'], r['lon']) for r in rows)))
print('CC enabled:', dict(Counter(r['cEn'] for r in rows)))
