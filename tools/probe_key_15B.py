#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_key_15B.py —— 实时解析 GW_Fr01_15B(0x15B) 按键位 + VCU_Fr05_0E3(0x0E3) 档位。

DBC (neta_s_canfd.dbc):
  BO_ 347 GW_Fr01_15B: 8
    bit0      SWSM_A_CruiseDistance_Add
    bit1      SWSM_A_CruiseDistance_Minus
    bit3..4   SWSM_A_CruiseSpeed_Add    (SET  = 2)
    bit5..6   SWSM_A_CruiseSpeed_Minus  (RES  = 2)
  BO_ 227 VCU_Fr05_0E3: 8
    bit2..4   VCU5_ActGear  1=Park 2=Reverse 3=Neutral 4=Drive 5=S 7=Invalid
    bit3      VCU5_ActGearValid

用法:
  .venv/bin/python tools/probe_key_15B.py --secs 20
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")

ADDR_SW = 0x15B
ADDR_VCU = 0x0E3

GEAR = {0: 'Default', 1: 'Park', 2: 'Reverse', 3: 'Neutral', 4: 'Drive', 5: 'S', 6: '?6', 7: 'Invalid'}


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--secs', type=float, default=20.0)
  args = ap.parse_args()

  from cereal import messaging
  sm = messaging.SubMaster(['can'])
  t0 = time.monotonic()

  last_sw = None
  last_gear = None
  ev = 0

  print('t      bus  spd_add spd_minus dist_add dist_minus   raw_b0   gear        gearRaw valid')
  print('-' * 100)
  while time.monotonic() - t0 < args.secs:
    sm.update(200)
    if not sm.updated['can']:
      continue
    for m in sm['can']:
      bus = m.src & 0x03
      if bus != 2:
        continue
      d = bytes(m.dat)
      if m.address == ADDR_SW and len(d) >= 1:
        b0 = d[0]
        spd_add = (b0 >> 3) & 0x03
        spd_minus = (b0 >> 5) & 0x03
        dist_add = b0 & 0x01
        dist_minus = (b0 >> 1) & 0x01
        key = (spd_add, spd_minus, dist_add, dist_minus)
        if key != last_sw:
          ev += 1
          print('%5.2f   %d   %7d %9d %8d %10d   0x%02X   %-11s' % (
            time.monotonic() - t0, bus, spd_add, spd_minus, dist_add, dist_minus, b0, '-'))
          last_sw = key
      elif m.address == ADDR_VCU and len(d) >= 1:
        b0 = d[0]
        g = (b0 >> 2) & 0x07
        gv = (b0 >> 3) & 0x01  # 注意：bit3 与 gear bit3 重叠，DBC 定义如此，仅参考
        if g != last_gear:
          ev += 1
          print('%5.2f   %d   %7s %9s %8s %10s   0x%02X   %-11s %d      %d' % (
            time.monotonic() - t0, bus, '-', '-', '-', '-', b0, GEAR.get(g, '?'), g, gv))
          last_gear = g

  print('-' * 100)
  print('事件数 %d（按键/档位发生变化才打印）' % ev)


if __name__ == '__main__':
  main()
