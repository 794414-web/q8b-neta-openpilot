#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 neta/carstate.py 里加「单击=ACC / 双击=LCC」区分，默认关闭、零行为变更。

开关：Params 键 YJDblClickLC (bool)
  False / 键未注册  -> 原行为：单次下按同时置 acc_enabled=True 和 lccButton=True
  True              -> 单击只置 acc_enabled；0.6s 内第二次下按才置 lccButton=True

实现依据（carstate.py 原生结构）：
  L394 本来就有 gear_pos==5 的上升沿判定（prev_gear_pos != 5），双击计数挂在这里，
       不需要新增边沿检测，也不会被「按住不放」重复触发。
  L401 的执行块每帧都会进，lccButton 改成读计数后，按住第二下不会在后续帧又刷成 True。

幂等：文件里出现 [DCLICK] 标记即跳过。改动前自动备份，支持 --restore。
锚点用正则匹配行首内容，不依赖注释前的空格数（车上文件空格数与本地不同）。
用法：
  python3 tools/apply_dclick_lcc.py --check
  python3 tools/apply_dclick_lcc.py
  python3 tools/apply_dclick_lcc.py --restore
"""

import argparse
import os
import re
import shutil
import sys
import time

REL = os.path.join('opendbc', 'car', 'neta', 'carstate.py')
MARK = '[DCLICK]'

EXTRA_INIT = (
  '    # [DCLICK] 单击=ACC / 双击=LCC 区分开关；键未注册时按 False 处理（保持原行为）\n'
  '    self._dclick_lc = self._read_dclick_param()\n'
  '    self._gear5_last_t = -1.0\n'
  '    self._gear5_cnt = 0\n'
)

EXTRA_METHOD = (
  '  # ---------------------------------------------------------------- [DCLICK]\n'
  '  DCLICK_WINDOW = 0.6\n'
  '\n'
  '  def _read_dclick_param(self):\n'
  '    """YJDblClickLC 未进 params_keys.h 白名单时 get_bool 会抛 UnknownKeyName，\n'
  '    这里吞掉按 False 处理：开关不生效时行为与改动前完全一致。"""\n'
  '    try:\n'
  "      return bool(Params().get_bool('YJDblClickLC'))\n"
  '    except Exception:\n'
  '      return False\n'
  '\n'
)

EXTRA_RISING = (
  '      # [DCLICK] 上升沿计数：DCLICK_WINDOW 内第二次视为双击\n'
  '      if now - self._gear5_last_t <= self.DCLICK_WINDOW:\n'
  '        self._gear5_cnt += 1\n'
  '      else:\n'
  '        self._gear5_cnt = 1\n'
  '      self._gear5_last_t = now\n'
  '      if self.debug1:\n'
  "        print('[DCLICK] click cnt:', self._gear5_cnt)\n"
)

NEW_LCC_LINE = ('        # [DCLICK] 开关关: 原行为(True)；开关开: 单击只开 ACC，双击才开 LCC\n'
                '        self.lccButton = (self._gear5_cnt >= 2) if self._dclick_lc else True\n')

EXTRA_COUNTER = '    self._dclick_lc = self._read_dclick_param()  # [DCLICK] 每 100 帧刷新开关\n'


def build_patches(text):
  """返回 [(name, pattern, builder)]，builder(match) -> 替换文本。"""
  return [
    ('init',
     re.compile(r'^(?P<l>    self\.lccOn = False[^\n]*\n)', re.M),
     lambda m: m.group('l') + EXTRA_INIT),

    ('method',
     re.compile(r'^(?P<l>  # -+ L376\n  def _update_acc_state_machine\(self, raw\):\n)', re.M),
     lambda m: EXTRA_METHOD + m.group('l')),

    ('rising',
     re.compile(r'^(?P<l>    if raw\.gear_pos == 5 and self\.prev_gear_pos != 5:[^\n]*\n'
                r'      self\.gear_pos_d_time = now[^\n]*\n)', re.M),
     lambda m: m.group('l') + EXTRA_RISING),

    ('enable',
     re.compile(r'^(?P<l>        self\.acc_enabled = True[^\n]*\n)'
                r'        self\.lccButton = True[^\n]*\n', re.M),
     lambda m: m.group('l') + NEW_LCC_LINE),

    ('counter',
     re.compile(r'^(?P<l>      return[^\n]*\n'
                r'    self\._param_read_counter = 0[^\n]*\n)', re.M),
     lambda m: m.group('l') + EXTRA_COUNTER),
  ]


def patch(path, check):
  with open(path, 'r', encoding='utf-8') as f:
    text = f.read()

  if MARK in text:
    print('[SKIP] 已有 %s 标记：%s' % (MARK, path))
    return 0

  patches = build_patches(text)
  ok = True
  for name, pat, _ in patches:
    n = len(pat.findall(text))
    print('  [%-7s] 锚点命中 %d 次' % (name, n))
    if n != 1:
      ok = False
  if not ok:
    return 2

  if check:
    print('[TODO] 5 个锚点齐全，可以应用')
    return 1

  bak = '%s.bak_dclick_%s' % (path, time.strftime('%Y%m%d_%H%M%S'))
  shutil.copy2(path, bak)
  print('[OK] 备份 -> %s' % bak)

  new = text
  for name, pat, builder in patches:
    new = pat.sub(builder, new, count=1)

  try:
    compile(new, path, 'exec')
  except SyntaxError as e:
    print('[FAIL] 语法错误 %s:%s %s，已回滚' % (path, e.lineno, e.msg))
    shutil.copy2(bak, path)
    return 2

  with open(path, 'w', encoding='utf-8', newline='') as f:
    f.write(new)
  print('[OK] 已写入 %s' % path)
  return 0


def restore(path):
  d = os.path.dirname(path)
  base = os.path.basename(path)
  cands = sorted(f for f in os.listdir(d) if f.startswith(base + '.bak_dclick_'))
  if not cands:
    print('[FAIL] 没有备份 %s.bak_dclick_*' % path)
    return 2
  src = os.path.join(d, cands[-1])
  shutil.copy2(src, path)
  print('[OK] 已还原 %s <- %s' % (path, src))
  return 0


def main():
  ap = argparse.ArgumentParser(description='neta carstate: 单击=ACC / 双击=LCC')
  root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
  ap.add_argument('--root', default=root)
  ap.add_argument('--check', action='store_true')
  ap.add_argument('--restore', action='store_true')
  a = ap.parse_args()

  path = os.path.join(a.root, REL)
  if not os.path.isfile(path):
    print('[FAIL] 找不到 %s' % path)
    return 2
  print('target = %s' % path)

  if a.restore:
    return restore(path)
  return patch(path, a.check)


if __name__ == '__main__':
  sys.exit(main())
