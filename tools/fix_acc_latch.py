#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_acc_latch.py —— 拆掉 carstate.py 里 YJ-FIX38「挂 D 自动置位 acc_enabled」。

为什么必须拆：
  FIX38 在「实档 D 且未踩刹车」时无条件把 acc_enabled / lccButton 锁成 True。
  于是挂 D 的第一帧起：
    · 0x193 的 ADCS8_ACCState = 2   （声称 ACC 已激活）
    · 0x193 的 ADCS8_NPilot_SysState = 3 （acc_enabled and lccButton -> SUSPEND）
  而此时没有任何真实 SET 按键、没有有效纵向请求、CC.longActive=False。
  ADCS 判「声称已激活但无有效纵向请求」-> 当帧降级 -> 强制 P + 拉 EPB。
  这就是「有个状态一直等于 3」「挂 D 就强制电子 P」的根。

C3L 原版（carstate.py.1shot.cdc.py L183-204）：
  acc_enabled / lccButton 只在
    (a) 真实 SET 按键  _adjust_cruise_speed(is_set_button=True)
    (b) D + gear_pos==5 + brake + gear_pos_d_time > gear_d_start_time
    (c) YJForceAccEnabled 参数
  三条路径之一置位，**不存在「挂 D 就自动开」**。
  挂 D 只做一件事：acc_off = 0（解锁按键）。本次改动严格只保留这一条。

用法：
  python tools/fix_acc_latch.py --diff
  python tools/fix_acc_latch.py --apply
  python tools/fix_acc_latch.py --revert
"""
import argparse
import os
import sys

TARGET = os.environ.get(
    'CS_PATH',
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 'opendbc_repo/opendbc/car/neta/carstate.py'))
BAK = TARGET + '.bak_acclatch'

START = "    # YJ-FIX38 ---"
END = "          print('acc enable(latch), cruise_speed: ', self.cruise_speed)    # L412"

NEW = """    # C3L 原版：acc_enabled / lccButton 只由真实按键、参数强制、或原版那条
    # (D + gear_pos==5 + brake) 路径置位，绝不因「挂 D」自动置位。
    # 挂 D 只解锁按键（acc_off=0），不声称 ACC 已激活。
    # 旧 FIX38 在这里无条件 acc_enabled=True + lccButton=True，导致 0x193 挂 D
    # 第一帧就带上 ADCS8_ACCState=2 / ADCS8_NPilot_SysState=3，而 CC.longActive
    # 仍为 False、无有效纵向请求 -> ADCS 判状态机非法 -> 强制 P + 拉 EPB。
    if raw.gear_shifter_raw == 4 and not raw.brake_pressed:
      self.acc_off = 0
      # 设定值只在尚未设定时初始化一次，之后由按键 / YJForceAccSetSpeed 改
      if self.cruise_speed <= 0.0:
        self.cruise_speed = max(raw.v_ego_raw, MIN_CRUISE_SPEED)
"""


def load():
  with open(TARGET, 'rb') as f:
    raw = f.read()
  crlf = b'\r\n' in raw
  return raw.decode('utf-8').replace('\r\n', '\n'), crlf


def save(text, crlf):
  if crlf:
    text = text.replace('\n', '\r\n')
  with open(TARGET, 'wb') as f:
    f.write(text.encode('utf-8'))


def locate(text):
  i = text.find(START)
  if i < 0:
    return None, None, 'START 锚点未命中'
  j = text.find(END, i)
  if j < 0:
    return None, None, 'END 锚点未命中'
  return i, j + len(END), None


def run_diff(text):
  i, j, err = locate(text)
  print('target: %s' % TARGET)
  print('size  : %d B' % len(text.encode('utf-8')))
  print('-' * 78)
  if err:
    print('MISS %s' % err)
    return 1
  print('HIT  FIX38 块: char[%d:%d]  %d chars' % (i, j, j - i))
  print('-' * 78)
  print('替换后片段预览：')
  for line in NEW.rstrip('\n').split('\n'):
    print('  | ' + line)
  print('-' * 78)
  return 0


def run_apply(text):
  if run_diff(text) != 0:
    print('锚点未命中 —— 未做任何写入')
    return 1
  i, j, _ = locate(text)
  new = text[:i] + NEW + text[j:]
  with open(BAK, 'wb') as f:
    f.write(text.encode('utf-8'))
  _, crlf = load()
  save(new, crlf)
  print('APPLIED  %d -> %d B (LF)   backup=%s' % (len(text.encode('utf-8')),
                                                  len(new.encode('utf-8')), BAK))
  return 0


def run_revert():
  if not os.path.exists(BAK):
    print('没有备份: %s' % BAK)
    return 1
  with open(BAK, 'rb') as f:
    raw = f.read()
  with open(TARGET, 'wb') as f:
    f.write(raw)
  print('REVERTED from %s (%d B)' % (BAK, len(raw)))
  return 0


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--diff', action='store_true')
  ap.add_argument('--apply', action='store_true')
  ap.add_argument('--revert', action='store_true')
  a = ap.parse_args()
  if a.revert:
    return run_revert()
  text, _ = load()
  if a.apply:
    return run_apply(text)
  return run_diff(text)


if __name__ == '__main__':
  sys.exit(main())
