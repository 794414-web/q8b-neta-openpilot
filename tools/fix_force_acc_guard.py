#!/usr/bin/env python3
"""修正强制 ACC 通道：不置 lccButton、静止不声称激活。

背景（2026-12-01 实车）：
  force==1 分支同时置 acc_enabled=True 与 lccButton=True，
  而 _compute_pilot_sys_state 里 `acc_enabled and lccButton -> SUSPEND(3)`，
  于是 bus0 0x193 发出 ACCState=2 + NPilot_SysState=3，
  同时 longActive=1、aTarget=1.00 m/s²、vEgo=0 —— 声称已激活且请求加速但车不动。
  ADCS 判「请求无效」→ 双闪 + 强制 P + 拉 EPB。

修正：
  1. 不再置 lccButton（NPilot_SysState 保持 STANDBY=1）
  2. 只在 vEgo > MIN_V（默认 3 kph）时置 acc_enabled，静止不声称激活
  3. 参数消费后仍清零，避免多次触发

用法:
  python tools/fix_force_acc_guard.py --diff
  python tools/fix_force_acc_guard.py --apply
  python tools/fix_force_acc_guard.py --revert
"""
import argparse
import os
import shutil
import sys

TARGET = 'opendbc_repo/opendbc/car/neta/carstate.py'
BACKUP = '/tmp/cs_before_force_guard.py'

OLD = """    force = Params().get_int('YJForceAccEnabled')                         # L436
    if force == 1:                          # 强制通道：不受 acc_available 门控
      self.acc_off = 0                                                    # L439
      self.acc_enabled = True                                             # L440
      self.lccButton = True                                               # L441
      self._init_cruise_speed(raw)                                        # L442
      Params().put_bool('YJForceAccEnabled', False)                       # L443"""

NEW = """    force = Params().get_int('YJForceAccEnabled')                         # L436
    if force == 1:                          # 强制通道：不受 acc_available 门控
      # 静止时不声称已激活：ACCState=2 + 无实际响应会被 ADCS 判非法 -> 双闪 + 强制 P
      # 不置 lccButton：否则 NPilot_SysState 落到 SUSPEND(3)，与原厂语义冲突
      self.acc_off = 0                                                    # L439
      if raw.v_ego_raw >= FORCE_ACC_MIN_V:
        self.acc_enabled = True
      self._init_cruise_speed(raw)                                        # L442
      Params().put_bool('YJForceAccEnabled', False)                       # L443"""

CONST_ANCHOR = "MIN_CRUISE_SPEED = 30 * CV.KPH_TO_MS\n"
CONST_NEW = "MIN_CRUISE_SPEED = 30 * CV.KPH_TO_MS\nFORCE_ACC_MIN_V = 3 * CV.KPH_TO_MS\n"


def read(p):
  with open(p, 'r', encoding='utf-8', newline='') as f:
    return f.read()


def write(p, s):
  with open(p, 'w', encoding='utf-8', newline='') as f:
    f.write(s)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--diff', action='store_true')
  ap.add_argument('--apply', action='store_true')
  ap.add_argument('--revert', action='store_true')
  args = ap.parse_args()

  if not os.path.exists(TARGET):
    print('TARGET 不存在: %s (cwd=%s)' % (TARGET, os.getcwd()))
    return 1

  src = read(TARGET)

  if args.revert:
    if not os.path.exists(BACKUP):
      print('备份不存在: %s' % BACKUP)
      return 1
    shutil.copy2(BACKUP, TARGET)
    print('REVERTED from %s' % BACKUP)
    return 0

  n_old = src.count(OLD)
  n_const = src.count(CONST_ANCHOR)
  print('锚点命中: force块=%d  MIN_CRUISE_SPEED=%d' % (n_old, n_const))

  if n_old != 1:
    print('force 块锚点不唯一或缺失，终止')
    return 1
  if n_const != 1:
    print('MIN_CRUISE_SPEED 锚点不唯一或缺失，终止')
    return 1

  out = src.replace(OLD, NEW).replace(CONST_ANCHOR, CONST_NEW)

  if args.diff or not args.apply:
    print('--- 变更摘要 ---')
    print('  新增常量 FORCE_ACC_MIN_V = 3 kph')
    print('  force==1: acc_enabled 仅在 vEgo>=3kph 时置位')
    print('  force==1: 删除 lccButton = True')
    print('  体积 %d -> %d' % (len(src), len(out)))
    return 0

  if not os.path.exists(BACKUP):
    shutil.copy2(TARGET, BACKUP)
    print('备份 -> %s' % BACKUP)
  write(TARGET, out)
  print('APPLIED %d -> %d' % (len(src), len(out)))
  return 0


if __name__ == '__main__':
  sys.exit(main())
