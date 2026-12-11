#!/usr/bin/env python3
"""
8894 记录（dxs.py）字段覆盖率审计
================================
扫描 recording_*.jsonl，对 extract_state() 产出的每个叶子字段统计：
  frames  出现帧数
  uniq    不同值个数
  nz      非零/非空/为真的帧数
  sample  前 6 个不同值
判定：
  DEAD    有效帧内恒为单一值（0/False/""），视为未接线或本次无数据
  SPARSE  有变化但非零帧 <5%
  OK      正常有数据
用法：
  python tools/field_coverage.py [--only-engaged] recording_xxx.jsonl
"""
import argparse
import json
import sys


def leaves(d, prefix=''):
  if isinstance(d, dict):
    for k, v in d.items():
      yield from leaves(v, f'{prefix}.{k}' if prefix else k)
  elif isinstance(d, list):
    if d and all(isinstance(x, (int, float)) for x in d):
      yield prefix, tuple(round(float(x), 4) for x in d)
    else:
      yield prefix, f'<list len={len(d)}>'
  else:
    yield prefix, d


def is_nz(v):
  if isinstance(v, bool):
    return v
  if isinstance(v, (int, float)):
    return abs(float(v)) > 1e-9
  if isinstance(v, str):
    return len(v) > 0
  if isinstance(v, tuple):
    return any(abs(float(x)) > 1e-9 for x in v)
  return v is not None


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('files', nargs='+')
  ap.add_argument('--only-engaged', action='store_true', help='只统计 selfdriveState.enabled=True 的帧')
  ap.add_argument('--skip-services', action='store_true', default=True)
  args = ap.parse_args()

  frames = 0
  stats = {}
  lat_types = {}
  for path in args.files:
    with open(path, 'r', encoding='utf-8') as f:
      for line in f:
        line = line.strip()
        if not line:
          continue
        try:
          d = json.loads(line)
        except Exception:
          continue
        if args.only_engaged and not (d.get('selfdriveState') or {}).get('enabled'):
          continue
        frames += 1
        lst = (d.get('controlsState') or {}).get('latState') or {}
        lat_types[lst.get('type')] = lat_types.get(lst.get('type'), 0) + 1
        for pathk, v in leaves(d):
          if pathk.startswith('services.'):
            continue
          st = stats.setdefault(pathk, {'n': 0, 'nz': 0, 'vals': {}})
          st['n'] += 1
          if is_nz(v):
            st['nz'] += 1
          try:
            key = repr(v) if not isinstance(v, tuple) else repr(v[:4])
          except Exception:
            key = '?'
          if len(st['vals']) < 6:
            st['vals'].setdefault(key, 1)

  print(f'frames={frames}  files={len(args.files)}  only_engaged={args.only_engaged}')
  print(f'latState 分支分布: {lat_types}')
  print()
  hdr = f"{'field':52} {'frames':>7} {'uniq':>5} {'nz%':>7}  {'verdict':8} sample"
  print(hdr)
  print('-' * len(hdr))
  rows = []
  for k, st in sorted(stats.items()):
    uniq = len(st['vals'])
    nzp = 100.0 * st['nz'] / st['n'] if st['n'] else 0.0
    if uniq <= 1:
      verdict = 'DEAD'
    elif nzp < 5.0:
      verdict = 'SPARSE'
    else:
      verdict = 'OK'
    rows.append((verdict, k, st, uniq, nzp))
  order = {'DEAD': 0, 'SPARSE': 1, 'OK': 2}
  for verdict, k, st, uniq, nzp in sorted(rows, key=lambda r: (order[r[0]], r[1])):
    sample = ','.join(list(st['vals'].keys())[:4])
    if len(sample) > 46:
      sample = sample[:46] + '…'
    print(f'{k:52} {st["n"]:7d} {uniq:5d} {nzp:6.1f}%  {verdict:8} {sample}')
  return 0


if __name__ == '__main__':
  sys.exit(main())
