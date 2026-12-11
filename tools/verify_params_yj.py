#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_params_yj.py —— YJ / Params 键注册状态与运行期兜底的全量核验。

用法（车上）：
    cd /home/sxq/zuixin
    .venv/bin/python tools/verify_params_yj.py          # 全量
    .venv/bin/python tools/verify_params_yj.py --raw    # 同时打印裸读是否抛

判据：
    1. params_keys.h 里出现过的键 -> 视为已注册（params.cc 的 keys map 同一份）。
    2. 只认 Params 对象的调用：Params() / self.params / self.p / params / p。
    3. 键未注册时：调用点 ±16 行内出现 try+except -> 记为 GUARDED（不崩）。
    4. 未注册且无 try -> BLOCKER。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FILES = [
  'opendbc/car/neta/carstate.py',
  'opendbc/car/neta/carcontroller.py',
  'opendbc/car/neta/interface.py',
  'opendbc/car/neta/radar_interface.py',
  'opendbc/car/neta/values.py',
  'selfdrive/controls/controlsd.py',
  'selfdrive/controls/lib/lane_planner_2.py',
  'selfdrive/carrot/cfif.py',
]

CALL_RE = re.compile(
  r'(?:Params\(\)|self\.params|self\.p|params|\bp)\.'
  r'(?:get|put|get_int|put_int|get_bool|put_bool|get_float|put_float'
  r'|get_str|put_str|check_key|remove)\(\s*[\'"]([A-Za-z_]\w*)[\'"]'
)


def load_registered():
  p = os.path.join(ROOT, 'common/params_keys.h')
  s = open(p, encoding='utf-8', errors='ignore').read()
  reg = set(re.findall(r'emplace\(\s*"([A-Za-z_]\w*)"', s))
  reg |= set(re.findall(r'\{\s*"([A-Za-z_]\w*)"\s*,\s*\{', s))
  return reg


def scan():
  rows = []
  for rel in FILES:
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
      continue
    lines = open(p, encoding='utf-8', errors='ignore').read().splitlines()
    for i, line in enumerate(lines, 1):
      for m in CALL_RE.finditer(line):
        key = m.group(1)
        lo = max(0, i - 16)
        ctx = '\n'.join(lines[lo:i + 16])
        guarded = ('try' in ctx and ('except' in ctx or 'finally' in ctx)) or 'getattr(' in line
        rows.append((key, rel, i, guarded, line.strip()[:100]))
  return rows


def main():
  raw = '--raw' in sys.argv
  reg = load_registered()
  rows = scan()

  seen = {}
  for key, rel, ln, guarded, text in rows:
    if key not in seen:
      seen[key] = (rel, ln, guarded, text)

  blockers, guarded, ok = [], [], []
  for key in sorted(seen):
    rel, ln, g, text = seen[key]
    if key in reg:
      ok.append((key, rel, ln))
    elif g:
      guarded.append((key, rel, ln, text))
    else:
      blockers.append((key, rel, ln, text))

  print('=' * 78)
  print('params_keys.h 注册键总数 : %d' % len(reg))
  print('受检文件 Params 键总数   : %d' % len(seen))
  print('  已注册                 : %d' % len(ok))
  print('  未注册但有 try 兜底     : %d' % len(guarded))
  print('  未注册且无兜底(BLOCKER) : %d' % len(blockers))
  print('=' * 78)

  if blockers:
    print('\n[BLOCKER] 未注册且裸调用，运行到即抛 UnknownKeyName：')
    for key, rel, ln, text in blockers:
      print('  %-26s %s:%d' % (key, rel, ln))
      print('      %s' % text)
  else:
    print('\n[BLOCKER] NONE')

  if guarded:
    print('\n[GUARDED] 未注册但调用点有 try/except，缺失时静默回退：')
    for key, rel, ln, text in guarded:
      print('  %-26s %s:%d' % (key, rel, ln))

  print('\n[REGISTERED] YJ 前缀键：')
  for key, rel, ln in ok:
    if key.startswith('YJ'):
      print('  %-26s %s:%d' % (key, rel, ln))

  print('\n' + '=' * 78)
  print('sitecustomize 检查')
  try:
    import sitecustomize  # noqa: F401
    print('  [FAIL] sitecustomize 仍可 import: %s' % getattr(sitecustomize, '__file__', '?'))
  except ImportError:
    print('  [OK]   sitecustomize 不可 import（已失效）')
  except Exception as e:
    print('  [WARN] import sitecustomize 抛 %s: %s' % (type(e).__name__, e))

  for cand in ('neta_patch/sitecustomize.py', 'neta_patch/sitecustomize.pyc'):
    fp = os.path.join(ROOT, cand)
    if os.path.exists(fp):
      print('  [WARN] 残留文件存在: %s' % fp)

  print('\n' + '=' * 78)
  print('CarState 实例属性兜底（sitecustomize 原补 up/down/off）')
  try:
    from cereal import car
    from opendbc.car.neta.carstate import CarState
    CP = car.CarParams.new_message()
    CP.carFingerprint = 'NETA_L_ARS513'
    cs = CarState(CP)
    for k in ('acc_speed_add_up', 'acc_speed_add_down', 'acc_speed_add_off',
              'acc_off', 'readtimedist', 'lane_change_info', 'ihbc'):
      has = hasattr(cs, k)
      print('  %-22s %s' % (k, 'OK' if has else '[WARN] MISSING'))
    print('  _read_debug_params() ->', end=' ')
    try:
      cs._read_debug_params()
      print('OK  lookdbc=%r lookdbctxt=%r' % (cs.lookdbc, cs.lookdbctxt))
    except Exception as e:
      print('[FAIL] 抛 %s: %s' % (type(e).__name__, e))
  except Exception as e:
    print('  [WARN] 无法构造 CarState 验证: %s: %s' % (type(e).__name__, e))

  if raw:
    print('\n' + '=' * 78)
    print('裸读实测（check_key）')
    try:
      from common.params import Params
      p = Params()
    except Exception as e:
      print('  [WARN] Params() 初始化失败: %s' % e)
      return 1
    for key in sorted(set(list(seen) + [k for k in reg if k.startswith('YJ')])):
      try:
        p.check_key(key)
        print('  %-26s registered' % key)
      except Exception:
        print('  %-26s UnknownKeyName' % key)

  return 1 if blockers else 0


if __name__ == '__main__':
  sys.exit(main())
