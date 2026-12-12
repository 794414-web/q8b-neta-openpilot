#!/usr/bin/env python3
"""Profile the exact baseline and reject/accept bounded P2 experiments offline.

Experimental copies are measurement-only, recorded as tooling (never hidden
business simplification). Production is unchanged until baseline capture ends.
"""
from __future__ import annotations

import cProfile
import json
from pathlib import Path
import pstats
import statistics
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runtime_harness import BASELINE, Source, radar, sha256


def cached_bins(self, ds):
  p = self.detect_params
  n = len(ds)
  if n < p['min_points']:
    return False, n, 0.0, 0
  span = max(ds) - min(ds)
  long_min, bin_size = p['long_min'], p['bin_size']
  bins = sorted({int((d - long_min) // bin_size) for d in ds})
  best = cur = 1
  for i in range(1, len(bins)):
    cur = cur + 1 if bins[i] == bins[i - 1] + 1 else 1
    if cur > best:
      best = cur
  hit = span >= p['min_span']
  if hit and p['use_continuous_bins']:
    hit = best >= p['min_continuous_bins']
  return hit, n, span, best


def single_pass(self, ds):
  p = self.detect_params
  n = len(ds)
  if n < p['min_points']:
    return False, n, 0.0, 0
  long_min, bin_size = p['long_min'], p['bin_size']
  low = high = ds[0]
  bins = set()
  for d in ds:
    low, high = min(low, d), max(high, d)
    bins.add(int((d - long_min) // bin_size))
  bins = sorted(bins)
  best = cur = 1
  for i in range(1, len(bins)):
    cur = cur + 1 if bins[i] == bins[i - 1] + 1 else 1
    if cur > best:
      best = cur
  hit = high - low >= p['min_span']
  if hit and p['use_continuous_bins']:
    hit = best >= p['min_continuous_bins']
  return hit, n, high - low, best


def main():
  root = HERE.parents[1]
  source = Source(root, BASELINE)
  bs, _ = radar(source)
  inputs = json.loads((HERE / 'fixtures/runtime-inputs.json').read_text(encoding='utf-8'))
  cases = [inputs['rows'][i]['distances'] for i in (45, 50, 55)]
  original = type(bs)._is_row
  result = {'baseline': BASELINE, 'source_hashes': source.hashes, 'classification': 'local synthetic profile/experiment',
            'experiment_tool_sha256': sha256(Path(__file__).read_bytes()), 'rounds': 30, 'events_per_size_per_round': 10080, 'variants': {}}
  for name, fn in (('original', original), ('cached_bins', cached_bins), ('single_pass', single_pass)):
    mismatches = []
    for row in inputs['rows']:
      saved = bs.detect_params.copy()
      bs.detect_params.update(row['params'])
      def call(function):
        try:
          return ('value', function(bs, row['distances']))
        except Exception as exc:
          return ('error', type(exc).__name__, str(exc))
      if call(original) != call(fn):
        mismatches.append({'case': row, 'baseline': call(original), 'experiment': call(fn)})
      bs.detect_params = saved
    if mismatches:
      result['variants'][name] = {'behavior_equal': False, 'rejected': True, 'counterexamples': mismatches}
      continue
    timings = [[] for _ in cases]
    for _ in range(30):
      for index, ds in enumerate(cases):
        begin = time.process_time_ns()
        for _ in range(10080):
          fn(bs, ds)
        timings[index].append((time.process_time_ns() - begin) / 1e9)
    result['variants'][name] = {'raw_cpu_seconds': timings, 'median_cpu_seconds': list(map(statistics.median, timings))}
  profile = cProfile.Profile()
  profile.enable()
  for _ in range(10080):
    original(bs, cases[2])
  profile.disable()
  result['baseline_cprofile'] = [{'function': f'{key[0]}:{key[1]}:{key[2]}', 'primitive_calls': value[0], 'calls': value[1],
                                  'self_seconds': value[2], 'cumulative_seconds': value[3]}
                                 for key, value in sorted(pstats.Stats(profile).stats.items(), key=lambda item: item[1][3], reverse=True)]
  out = HERE / 'evidence/p2-experiments.json'
  out.parent.mkdir(parents=True, exist_ok=True)
  out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
  print(json.dumps({name: data.get('median_cpu_seconds', data) for name, data in result['variants'].items()}))


if __name__ == '__main__':
  main()
