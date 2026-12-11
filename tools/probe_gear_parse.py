#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_gear_parse.py —— 用 opendbc CANParser 解析 bus0/bus2 的 VCU_Fr05_0E3 与 GW_Fr01_15B。

直接回答：当前 D 档下 VCU5_ActGear 解析成什么数字、SET 键按下时 SWSM_A_CruiseSpeed_Add 是几。

用法: .venv/bin/python tools/probe_gear_parse.py --secs 6
"""
import argparse
import sys
import time

sys.path.insert(0, 'opendbc_repo')

from opendbc.car.neta.values import DBC
from opendbc.car import Bus
from opendbc.can.parser import CANParser


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--secs', type=float, default=6.0)
  args = ap.parse_args()

  from cereal import messaging
  smc = messaging.SubMaster(['carParams'])
  t_end = time.monotonic() + 5.0
  fp = None
  while time.monotonic() < t_end:
    smc.update(100)
    if smc.updated['carParams']:
      fp = smc['carParams'].carFingerprint
      break
  if fp is None:
    print('拿不到 carParams，直接取 DBC 第一个 key')
    fp = list(DBC.keys())[0]
  print('carFingerprint =', fp)

  dbc = DBC[fp][Bus.pt]
  print('DBC =', dbc)
  msgs = [(0x0E3, 0), (0x15B, 0), (0x193, 0)]

  parsers = {0: CANParser(dbc, msgs, 0), 2: CANParser(dbc, msgs, 2)}

  sm = messaging.SubMaster(['can'])
  t0 = time.monotonic()
  n = {0: 0, 2: 0}

  while time.monotonic() - t0 < args.secs:
    sm.update(50)
    if not sm.updated['can']:
      continue
    for bus in (0, 2):
      frame = [(m.address, bytes(m.dat), m.src) for m in sm['can'] if (m.src & 0x03) == bus]
      if frame:
        parsers[bus].update([(time.monotonic(), frame)])
        n[bus] += 1

  for bus in (0, 2):
    p = parsers[bus]
    print('=' * 64)
    print('bus%d  update_calls=%d  can_valid=%s' % (bus, n[bus], p.can_valid))
    for name, keys in (
        ('VCU_Fr05_0E3', ['VCU5_ActGear', 'VCU5_ActGearValid']),
        ('GW_Fr01_15B', ['SWSM_A_CruiseSpeed_Add', 'SWSM_A_CruiseSpeed_Minus',
                         'SWSM_A_CruiseDistance_Add', 'SWSM_A_CruiseDistance_Minus']),
        ('ADCS_Fr08_193', ['ADCS8_ACCState', 'ADCS8_NPilot_SysState']),
    ):
      try:
        vl = p.vl[name]
      except Exception as e:
        print('  %-16s 未收到 (%s)' % (name, type(e).__name__))
        continue
      for k in keys:
        print('  %-16s %-30s = %s' % (name, k, vl.get(k)))

  print('=' * 64)
  try:
    from opendbc.car.neta.values import CAR
    cfg = CAR[fp]
    dvmap = None
    try:
      dvmap = cfg.dv['VCU_Fr05_0E3']['VCU5_ActGear']
    except Exception:
      pass
    print('dv 档位表 =', dvmap)
  except Exception as e:
    print('dv 读取失败:', e)


if __name__ == '__main__':
  main()
