#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yj_test_inject.py —— 在 neta carcontroller 里开一个"原地注入"调试口。

用途：跳过 openpilot 全部规划/启用逻辑，直接把指定转向角与加速度塞进 0x08E，
      用来判定「当前发出的帧到底对不对、车到底执不执行」。

开关（文件方式，不碰 Params 白名单，不用重编译）：
  /data/data/yj_test_steer.txt   内容为角度(deg)，如 50 或 -50；删除或 0 即关闭
  /data/data/yj_test_accel.txt   内容为加速度(m/s^2)，如 1.0；删除或 0 即关闭

生效期间：
  - 0x08E 的 ADAS_EPSAngleReqSt=1、ADAS_EPSAngleReq=设定值、EPSLateralCtrlType=3
  - 0x193 的 NPilot_SysState 强制为 ACTIVE（否则 EPS 认为功能待机，不执行角度）
  - ADAS_LongitudCtrlAccelCtrlReq=1、LongitudCtrlTargetAccel=设定值

用法（小主机上）：
  python3 tools/yj_test_inject.py            # 打补丁
  sudo systemctl restart openpilot
  echo 50  > /data/data/yj_test_steer.txt    # 方向盘目标 50 度
  echo 0   > /data/data/yj_test_steer.txt    # 撤销
  python3 tools/yj_test_inject.py --revert   # 还原代码

本脚本幂等：重复执行只打印 SKIP。
"""
import argparse
import os
import py_compile
import shutil
import sys
import time

TARGET = '/home/sxq/zuixin/opendbc_repo/opendbc/car/neta/carcontroller.py'
BACKUP_DIR = '/home/sxq/q8b_drive_logs'

# ---------------------------------------------------------------- 补丁块
A_OLD = "LCC_BUTTON_SETTLE_FRAMES = 10\n"
A_NEW = """LCC_BUTTON_SETTLE_FRAMES = 10


def _yj_read_test_file(path):
  \"\"\"YJ 调试注入: 读一个纯数字文件, 不存在/非法返回 0.0\"\"\"
  try:
    with open(path, 'r') as f:
      return float(f.read().strip())
  except Exception:
    return 0.0
"""

B_OLD = "    self.bypass_raw_msg = False\n"
B_NEW = """    self.bypass_raw_msg = False
    self._yj_test_cnt = 0
    self._yj_test_steer = 0.0
    self._yj_test_accel = 0.0
"""

C_OLD = """  def _build_steer_accel_messages(self, CC, CS, actuators, hud_control, can_sends):
    accel = np.clip(actuators.accel, self.CCP.ACCEL_MIN, self.CCP.ACCEL_MAX)
    acc_req, dec_to_stop_req, drive_off_req = self._compute_accel_request(CC, CS, accel)
"""
C_NEW = """  def _build_steer_accel_messages(self, CC, CS, actuators, hud_control, can_sends):
    accel = np.clip(actuators.accel, self.CCP.ACCEL_MIN, self.CCP.ACCEL_MAX)
    acc_req, dec_to_stop_req, drive_off_req = self._compute_accel_request(CC, CS, accel)

    # ==== YJ 原地注入(调试): 直接覆盖下发值, 绕开规划/启用链 ====
    self._yj_test_cnt += 1
    if self._yj_test_cnt % 50 == 1:
      self._yj_test_steer = _yj_read_test_file('/data/data/yj_test_steer.txt')
      self._yj_test_accel = _yj_read_test_file('/data/data/yj_test_accel.txt')
    if self._yj_test_accel != 0.0:
      accel = float(np.clip(self._yj_test_accel, self.CCP.ACCEL_MIN, self.CCP.ACCEL_MAX))
      acc_req = True
"""

D_OLD = "    lcc_req, steer_angle_des = self._compute_steer_angle(CC, CS, actuators, hud_control)\n"
D_NEW = """    lcc_req, steer_angle_des = self._compute_steer_angle(CC, CS, actuators, hud_control)
    if self._yj_test_steer != 0.0:
      lcc_req = True
      steer_angle_des = float(np.clip(self._yj_test_steer, -360.0, 360.0))
"""

E_OLD = "      'ADCS2_LongitudCtrlAccelCtrlReq': 3 if acc_req else 0,\n"
E_NEW = "      'ADCS2_LongitudCtrlAccelCtrlReq': 1 if acc_req else 0,\n"

F_OLD = """    sys_state = self._compute_pilot_sys_state(CC, CS,
                                              CS.out.cruiseState.epsAvailable,
                                              CS.out.cruiseState.epsActive)
"""
F_NEW = """    sys_state = self._compute_pilot_sys_state(CC, CS,
                                              CS.out.cruiseState.epsAvailable,
                                              CS.out.cruiseState.epsActive)
    if self._yj_test_steer != 0.0:
      sys_state = NPILOT_SYS_ACTIVE
"""

PATCHES = [
  ('A:注入文件读取函数', A_OLD, A_NEW, 'def _yj_read_test_file'),
  ('B:初始化注入状态', B_OLD, B_NEW, 'self._yj_test_cnt'),
  ('C:纵向注入钩子', C_OLD, C_NEW, '_yj_test_accel != 0.0'),
  ('D:横向角度注入', D_OLD, D_NEW, '_yj_test_steer != 0.0'),
  ('E:AccelCtrlReq 1bit 合规', E_OLD, E_NEW, "'ADCS2_LongitudCtrlAccelCtrlReq': 1"),
  ('F:sys_state 强制 ACTIVE', F_OLD, F_NEW, 'sys_state = NPILOT_SYS_ACTIVE'),
]


def apply_patches(path):
  src = open(path, 'r').read()
  ok, skip, miss = [], [], []
  for name, old, new, marker in PATCHES:
    if marker in src:
      skip.append(name)
      continue
    if old not in src:
      miss.append(name)
      continue
    src = src.replace(old, new, 1)
    ok.append(name)
  return src, ok, skip, miss


def revert_patches(path):
  src = open(path, 'r').read()
  done = []
  for name, old, new, marker in PATCHES:
    if old in src or marker not in src:
      continue
    src = src.replace(new, old, 1)
    done.append(name)
  return src, done


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--revert', action='store_true')
  ap.add_argument('--file', default=TARGET)
  args = ap.parse_args()

  path = args.file
  if not os.path.exists(path):
    print('MISS target file:', path)
    return 1

  os.makedirs(BACKUP_DIR, exist_ok=True)
  ts = time.strftime('%Y%m%d_%H%M%S')
  bak = os.path.join(BACKUP_DIR, f'carcontroller.py.bak_yjinject_{ts}')
  shutil.copy2(path, bak)
  print('BACKUP =', bak)

  if args.revert:
    src, done = revert_patches(path)
    open(path, 'w').write(src)
    print('REVERTED:', done if done else 'nothing')
  else:
    src, ok, skip, miss = apply_patches(path)
    open(path, 'w').write(src)
    print('OK   :', ok)
    print('SKIP :', skip)
    print('MISS :', miss)

  try:
    py_compile.compile(path, doraise=True)
    print('COMPILE_OK')
  except Exception as e:
    shutil.copy2(bak, path)
    print('COMPILE_FAIL, restored backup:', e)
    return 2

  print('RESTORE_CMD: cp -p %s %s' % (bak, path))
  return 0


if __name__ == '__main__':
  sys.exit(main())
