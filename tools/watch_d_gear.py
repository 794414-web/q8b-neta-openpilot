#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""watch_d_gear.py —— 自动等待 D 档并记录原版状态机关键量。

不需要任何按键操作：脚本一直等到 VCU5_ActGear == 4（实档 D），
然后连续记录 DWELL 秒，把每一帧的
    gear_raw / gear_pos / brake / acc_available / acc_off / cruise_speed
    0x193 ADCS8_ACCState / ADCS8_NPilot_SysState
    CC.enabled / latActive / longActive
写进 CSV，并打印分布统计。

用法：
  .venv/bin/python tools/watch_d_gear.py            # 等 D，记录 40 s，最长等 600 s
  .venv/bin/python tools/watch_d_gear.py 40 900
  WAIT=0 .venv/bin/python tools/watch_d_gear.py     # 不等，直接记当前 40 s

输出：
  /tmp/d_gear_watch.csv   逐帧明细
"""
import os
import sys
import time

from cereal import messaging, car

DWELL = int(sys.argv[1]) if len(sys.argv) > 1 else 40
WAIT = int(os.environ.get('WAIT', sys.argv[2] if len(sys.argv) > 2 else 600))
OUT = '/tmp/d_gear_watch.csv'

GEAR_NAME = {1: 'P', 2: 'R', 3: 'N', 4: 'D', 5: 'S'}

sm = messaging.SubMaster(['carState', 'carControl'])

# ---- 等 D ------------------------------------------------------------
t_wait = time.monotonic()
seen_d = WAIT <= 0
last_gear = None
print(f'WAITING for gear_raw==4 (D)  timeout={WAIT}s ...', flush=True)
while not seen_d and time.monotonic() - t_wait < WAIT:
  sm.update(200)
  if not sm.updated['carState']:
    continue
  g = str(sm['carState'].gearShifter)
  if g != last_gear:
    last_gear = g
    nm = str(sm['carState'].gearShifter)
    print(f'  gear -> {nm}', flush=True)
  # carState.gearShifter 是 car.CarState.GearShifter 枚举，Drive 对应 4
  if g == 'drive':
    seen_d = True
    print('DETECTED D, recording ...', flush=True)

if not seen_d:
  print('TIMEOUT: 未检测到 D 档，未采集。')
  raise SystemExit(2)

# ---- 记录 ------------------------------------------------------------
rows = []
t0 = time.monotonic()
while time.monotonic() - t0 < DWELL:
  sm.update(100)
  if not sm.updated['carState']:
    continue
  cs = sm['carState']
  cc = sm['carControl']
  rows.append((
    round(time.monotonic() - t0, 3),
    str(cs.gearShifter),
    int(cs.cruiseState.gearPos),
    int(bool(cs.brakePressed)),
    int(bool(cs.cruiseState.available)),
    int(bool(cs.cruiseState.enabled)),
    round(float(cs.cruiseState.speed) * 3.6, 1),
    int(cs.aDCS8ACCState),
    int(cs.aDCS8NPilotSysState),
    int(bool(cc.enabled)),
    int(bool(cc.latActive)),
    int(bool(cc.longActive)),
    round(float(cs.vEgo) * 3.6, 1),
  ))

with open(OUT, 'w', encoding='utf-8') as f:
  f.write('t,gear,gear_pos,brake,avail,acc_en,set_kph,acc193,npilot,cEn,lat,lon,vego\n')
  for r in rows:
    f.write(','.join(str(x) for x in r) + '\n')

print(f'\n=== recorded {len(rows)} frames -> {OUT} ===')
print(f"{'t':<8}{'gear':<6}{'gpos':<6}{'brk':<5}{'avail':<7}{'accEn':<7}"
      f"{'set':<7}{'acc193':<8}{'npi':<5}{'cEn':<5}{'lat':<5}{'lon':<5}{'vego'}")
for r in rows[:5] + (['...'] if len(rows) > 10 else []) + rows[-5:]:
  if r == '...':
    print('...')
    continue
  print(f"{r[0]:<8}{r[1]:<6}{r[2]:<6}{r[3]:<5}{r[4]:<7}{r[5]:<7}"
        f"{r[6]:<7}{r[7]:<8}{r[8]:<5}{r[9]:<5}{r[10]:<5}{r[11]:<5}{r[12]}")

from collections import Counter
print()
print('--- 分布 ---')
print('gear_pos   :', dict(Counter(r[2] for r in rows)))
print('brake      :', dict(Counter(r[3] for r in rows)))
print('(avail,en) :', dict(Counter((r[4], r[5]) for r in rows)))
print('set_kph    :', dict(Counter(r[6] for r in rows)))
print('acc193     :', dict(Counter(r[7] for r in rows)))
print('npilot     :', dict(Counter(r[8] for r in rows)))
print('(cEn,lat,lon):', dict(Counter((r[9], r[10], r[11]) for r in rows)))
print()
print('判据:')
print('  gear_pos 分布里出现 5 -> 原版自动进 ACC 路径可用')
print('  gear_pos 恒 0/其它    -> 该路径不触发，ACC 只能靠 SET 键（需 acc_off==0）')
print('  npilot 出现 3 (SUSPEND) -> 声称激活但无请求，会跳 P')
