#!/usr/bin/env python3
"""Recompute independent t5 statistics from retained raw files; read-only to S/P/F.

No project imports, native library loading or service execution. This static
summarizer writes only the two t5 outputs and an additional t5 validation file.
"""
from __future__ import annotations
import argparse
import ast
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import tokenize

BASE = '339dc5db481594ba7e08dede8b62255c0f727ffc'
OWN = 'tools/optimization/independent_tests'


def digest(path):
  h = hashlib.sha256()
  with Path(path).open('rb') as stream:
    for block in iter(lambda: stream.read(1024 * 1024), b''):
      h.update(block)
  return h.hexdigest()


def read(path):
  return json.loads(Path(path).read_text(encoding='utf-8'))


def dump(path, value):
  Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def git(root, *args):
  p = subprocess.run(['git', '-C', str(root), *args], capture_output=True, check=True)
  return p.stdout


def percentile(values, q):
  xs = sorted(values)
  return xs[max(0, math.ceil(q * len(xs)) - 1)]


def stats(values):
  return {'median': statistics.median(values), 'min': min(values), 'max': max(values),
          'p95': percentile(values, .95), 'p99': percentile(values, .99),
          'cv': statistics.pstdev(values) / statistics.mean(values) if statistics.mean(values) else None}


def ci(values):
  rng = random.Random(339)
  bs = [statistics.median(rng.choices(values, k=len(values))) for _ in range(10000)]
  return [percentile(bs, .025), percentile(bs, .975)]


def micro_summary(evidence):
  micro = read(evidence / 'linux/micro.json')
  rows, raw_checks = {}, []
  for run in micro['runs']:
    p = evidence / 'linux' / run['raw_latency_artifact']['path']
    raw = json.loads(gzip.decompress(p.read_bytes()))
    check = {'path': p.name, 'sha256': digest(p), 'source_sha256': run['source_hashes'], 'metrics': {}}
    assert check['sha256'] == run['raw_latency_artifact']['sha256']
    for name, values in raw.items():
      metric = run['workloads'][name]
      computed = stats(values)
      assert len(values) == 10080
      for k in ('accepted', 'processed'):
        assert metric[k] == len(values)
      assert metric['failed'] == metric['dropped'] == 0
      for k in ('median', 'p95', 'p99', 'min', 'max'):
        assert metric['latency_ns'][k] == computed[k], (name, k)
      check['metrics'][name] = {'count': len(values), 'p95': computed['p95'], 'p99': computed['p99']}
    raw_checks.append(check)
  for name in micro['runs'][0]['workloads']:
    baseline = [r['workloads'][name] for r in micro['runs'] if r['side'] == 'baseline']
    candidate = [r['workloads'][name] for r in micro['runs'] if r['side'] == 'candidate']
    ratios, corrected = [], []
    for index in range(30):
      pair = {r['side']: r for r in micro['runs'][2 * index:2 * index + 2]}
      a, b = pair['baseline'], pair['candidate']
      assert a['behavior_sha256'] == b['behavior_sha256']
      av, bv = a['workloads'][name]['cpu_seconds'], b['workloads'][name]['cpu_seconds']
      ratios.append(bv / av)
      ac, bc = av - a['workloads']['timer_empty']['cpu_seconds'], bv - b['workloads']['timer_empty']['cpu_seconds']
      if ac > 0 and bc >= 0:
        corrected.append(bc / ac)
    rows[name] = {'baseline_cpu_seconds': stats([r['cpu_seconds'] for r in baseline]),
                  'candidate_cpu_seconds': stats([r['cpu_seconds'] for r in candidate]),
                  'cpu_ratio_B_over_A': stats(ratios), 'cpu_ratio_paired_bootstrap95': ci(ratios),
                  'cpu_ratio_timer_subtracted': stats(corrected) if corrected else 'unknown/nonpositive corrected sample',
                  'baseline_p95_ns': stats([r['latency_ns']['p95'] for r in baseline]),
                  'candidate_p95_ns': stats([r['latency_ns']['p95'] for r in candidate]),
                  'baseline_p99_ns': stats([r['latency_ns']['p99'] for r in baseline]),
                  'candidate_p99_ns': stats([r['latency_ns']['p99'] for r in candidate]),
                  'baseline_throughput': stats([r['throughput_events_per_second'] for r in baseline]),
                  'candidate_throughput': stats([r['throughput_events_per_second'] for r in candidate]),
                  'local_10x_cpu': ci(ratios)[1] <= .1}
  resources = {}
  def mem(run, metric):
    samples = run['resource_samples']
    if metric == 'rss_median_bytes':
      return statistics.median(s['rss_bytes'] for s in samples)
    if metric == 'rss_peak_sampled_bytes':
      return max(s['rss_bytes'] for s in samples)
    if metric == 'pss_median_bytes':
      return statistics.median(s['pss_bytes'] for s in samples if isinstance(s['pss_bytes'], int))
    if metric == 'hwm_bytes':
      return run['final_process']['hwm_bytes']
    if metric == 'threads_max':
      return max(s['threads'] for s in samples)
    return run['residual_threads']
  for name in ('rss_median_bytes', 'rss_peak_sampled_bytes', 'pss_median_bytes', 'hwm_bytes', 'threads_max', 'threads_after'):
    a = [mem(r, name) for r in micro['runs'] if r['side'] == 'baseline']
    b = [mem(r, name) for r in micro['runs'] if r['side'] == 'candidate']
    ratios = [bv / av for av, bv in zip(a, b)]
    resources[name] = {'baseline': stats(a), 'candidate': stats(b), 'paired_ratio': stats(ratios),
                       'paired_bootstrap95': ci(ratios)}
  return {'classification': micro['classification'], 'pairs': 30, 'workers': 60,
          'input_sha256': micro['input_sha256'], 'events_per_workload_side': 302400,
          'source_hashes': micro['source_hashes'], 'tool_hashes': micro['tool_hashes'],
          'raw_checks': raw_checks, 'workloads': rows, 'resources': resources,
          'environment': micro['runs'][0]['environment'],
          'sampling': {'rss_period_seconds': .1, 'pss_period_seconds': 1.,
                       'max_gap_seconds': max(r['collector']['max_gap_s'] for r in micro['runs']),
                       'sample_count': [r['collector']['sample_count'] for r in micro['runs']],
                       'peak_scope': 'single worker VmHWM; interpreter/fixtures/harness/latency arrays included; not process-tree/cgroup peak'},
          'limitations': ['unpaced local function micro; W5 and full 7x1200s protocol not executed',
                         'WSL no frequency/governor/temperature control; fresh process with hot code/cache',
                         'one instrumentation sampling thread, no worker children',
                         'time.process_time CPU includes instrumentation thread; timer-empty separately retained']}


def count_ast(raw):
  if b'future_fstrings' in raw[:200]:
    raw = raw.replace(b'coding: future_fstrings', b'coding: utf-8', 1).replace(b'coding=future_fstrings', b'coding=utf-8', 1)
  tree = ast.parse(raw)
  docs = {id(n.body[0]) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
          and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str)}
  return sum(isinstance(n, ast.stmt) and id(n) not in docs for n in ast.walk(tree))


def static(root):
  frozen = read(root / 'docs/optimization/evidence/baseline/source-metrics.json')
  frozen_by = {r['path']: r for r in frozen}
  tree = []
  for item in git(root, 'ls-tree', '-rz', BASE).split(b'\0'):
    if item:
      meta, name = item.split(b'\t', 1)
      mode, kind, oid = meta.decode().split()
      tree.append({'path': name.decode(), 'mode': mode, 'kind': kind, 'oid': oid})
  proc = subprocess.Popen(['git', '-C', str(root), 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
  base_counts, base_sizes, base_raw = {}, {}, {}
  parse_errors = []
  for row in tree:
    if row['kind'] != 'blob':
      continue
    proc.stdin.write((row['oid'] + '\n').encode())
    proc.stdin.flush()
    header = proc.stdout.readline().split()
    raw = proc.stdout.read(int(header[2]))
    assert proc.stdout.read(1) == b'\n'
    name = row['path']
    base_sizes[name] = len(raw)
    if row['mode'] != '120000' and name.endswith('.py'):
      try:
        base_counts[name] = count_ast(raw)
        assert base_counts[name] == frozen_by[name]['ast_statements_excluding_docstrings']
      except (SyntaxError, ValueError, LookupError) as exc:
        if 'parse_error' not in frozen_by.get(name, {}):
          raise
        parse_errors.append({'path': name, 'error': str(exc)})
  proc.stdin.close()
  assert proc.wait() == 0
  totals = {'all_python': sum(base_counts.values()),
            'business_python': sum(v for p, v in base_counts.items() if frozen_by[p]['category'] == 'authored_business_candidate'),
            'target_python': sum(v for p, v in base_counts.items() if frozen_by[p]['target'])}
  candidate = totals.copy()
  changed = git(root, 'diff', '--name-only', BASE).decode().splitlines()
  additions = [p for p in git(root, 'ls-files', '--others', '--exclude-standard').decode().splitlines()
               if p not in base_sizes]
  details = []
  doc_tool_ast = 0
  for name in sorted(set(changed + additions)):
    p = root / name
    if not name.endswith('.py') or not p.is_file() or p.is_symlink():
      continue
    value = count_ast(p.read_bytes())
    old = base_counts.get(name, 0)
    category = frozen_by.get(name, {}).get('category')
    if category is None:
      category = 'measurement_tool' if name.startswith(('tools/optimization/', 'docs/optimization/')) else 'tests_examples' if any(x in {'tests', 'test', 'fixtures', 'examples'} for x in p.parts) else 'authored_business_candidate'
    details.append({'path': name, 'sha256': digest(p), 'baseline_ast': old, 'candidate_ast': value, 'category': category})
    if name.startswith('docs/optimization/'):
      doc_tool_ast += value
      continue
    candidate['all_python'] += value - old
    if category == 'authored_business_candidate':
      candidate['business_python'] += value - old
    if frozen_by.get(name, {}).get('target'):
      candidate['target_python'] += value - old
  manifest = read(root / 'release_support/files.json')
  assets = [item for item in manifest['files'] if item.get('asset')]
  assert len(assets) == 122
  # Preserve t1's regular-file-only denominator. Link target text is separately
  # recorded once (386 B), never traversed or inserted into the frozen payload.
  regular_sizes = {row['path']: base_sizes[row['path']] for row in tree if row['mode'] != '120000'}
  link_sizes = {row['path']: base_sizes[row['path']] for row in tree if row['mode'] == '120000'}
  size_map = dict(regular_sizes)
  for row in assets:
    size_map[row['path']] = row['size']
  payload_base = sum(size_map.values())
  payload_candidate_fixed = payload_base
  for name in changed:
    p = root / name
    payload_candidate_fixed += p.stat().st_size - size_map[name]
  new_sizes = {}
  for name in additions:
    p = root / name
    if p.is_file() and not p.is_symlink() and name not in size_map:
      new_sizes[name] = p.stat().st_size
  model_bytes = sum(r['size'] for r in assets if Path(r['path']).suffix.lower() in {'.pkl', '.onnx'})
  assert payload_base == 745828214 and model_bytes == 333265287
  return {'baseline_proxy': totals, 'candidate_proxy_frozen_scope_plus_nondoc_additions': candidate,
          'candidate_all_python_including_doc_measurement_additions': candidate['all_python'] + doc_tool_ast,
          'doc_measurement_addition_ast': doc_tool_ast, 'changed_added_python': details,
          'baseline_parse_errors': parse_errors, 'baseline_python_recomputed': len(base_counts),
          'global_effective_multilanguage_logic': 'unknown; parsers/semantic ownership incomplete',
          'business_proxy_20x': candidate['business_python'] <= totals['business_python'] / 20,
          'payload': {'baseline_git_blobs': len(base_sizes), 'baseline_source_bytes': sum(regular_sizes.values()),
                      'symlink_target_text_bytes_separately_excluded': sum(link_sizes.values()),
                      'assets_count': len(assets), 'assets_bytes': sum(r['size'] for r in assets),
                      'baseline_fixed_payload_bytes': payload_base,
                      'candidate_same_original_paths_bytes': payload_candidate_fixed,
                      'candidate_with_all_visible_additions_bytes': payload_candidate_fixed + sum(new_sizes.values()),
                      'candidate_additions': new_sizes, 'model_bytes': model_bytes,
                      'target_10pct_bytes': payload_base / 10,
                      'model_only_lower_bound_ratio': model_bytes / payload_base,
                      'max_possible_ratio_reduction_from_model_lower_bound': payload_base / model_bytes,
                      'logic_disk_10x_status': 'not achieved; preserved models exceed threshold',
                      'actual_install_allocated_bytes': 'unknown', 'cold_download_total_received_bytes': 'unknown',
                      'package_declared_baseline_full_tar_bytes': 385703083,
                      'package_declared_baseline_runtime_tar_bytes': 325586159,
                      'package_candidate_bytes': 'unknown; no new release built or downloaded'}}


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
  parser.add_argument('--evidence', type=Path, required=True)
  parser.add_argument('--micro-evidence', type=Path, required=True)
  args = parser.parse_args()
  root, evidence, micro_evidence = args.root.resolve(), args.evidence.resolve(), args.micro_evidence.resolve()
  snapshot = read(evidence / 'snapshot.json')
  prior = evidence / 'initial-summary-scope-error.json'
  if (root / 'docs/optimization/independent-metrics.json').exists() and not prior.exists():
    shutil.copyfile(root / 'docs/optimization/independent-metrics.json', prior)
    shutil.copyfile(evidence / 'summary-checks.json', evidence / 'initial-summary-checks-scope-error.json')
  micro = micro_summary(micro_evidence)
  bindings = []
  for side, entries in micro['source_hashes'].items():
    for name, expected in entries.items():
      actual = hashlib.sha256(git(root, 'show', f'{BASE}:{name}')).hexdigest() if side == 'baseline' else digest(root / name)
      bindings.append({'side': side, 'path': name, 'sha256': actual, 'match': actual == expected})
      assert actual == expected
  # Recheck all frozen artifacts and all source snapshots at report time. Linux
  # symlink entries intentionally use immutable link text, not Windows stubs.
  raw_bindings = []
  for row in snapshot['source_files']:
    if row['type'] == 'file':
      actual = digest(root / row['path'])
      # Our test files may be corrected after a harness-only failure. The
      # executed version is bound by snapshot; a mismatch is explicit, not hidden.
      raw_bindings.append({'path': row['path'], 'sha256': actual, 'snapshot_sha256': row['sha256'], 'match': actual == row['sha256']})
  assert all(x['match'] for x in snapshot['requirements_recheck'])
  assert all(x['match'] for x in snapshot['assets'])
  assert all(x['match'] for x in snapshot['preserved_untracked'])
  # Compare original logs again after the independent execution.
  original_unchanged = []
  for row in snapshot['original_evidence_before']:
    original_unchanged.append({'path': row['path'], 'sha256': digest(root / row['path']),
                               'match': digest(root / row['path']) == row['sha256']})
  assert all(x['match'] for x in original_unchanged)
  native_summary = {}
  for side in ('baseline', 'candidate'):
    native = read(evidence / f'native-{side}.json')
    native_summary[side] = {'evidence_path': str((evidence / f'native-{side}.json').relative_to(root)),
                            'sha256': digest(evidence / f'native-{side}.json'),
                            'built_library': native.get('built_library'),
                            'commands': [{'argv': x['argv'], 'cwd': x['cwd'], 'exit_code': x['exit_code']} for x in native.get('commands', [])],
                            'force_rebuild': native.get('force_rebuild_probe'), 'source_manifest_sha256': native.get('source_manifest_sha256'),
                            'runner_sha256': native.get('runner_sha256')}
  commands = [read(p) | {'name': p.name.removesuffix('-command.json')} for p in sorted((evidence / 'linux').glob('*-command.json'))]
  checks = []
  for item in commands:
    checks.append({'name': item['name'], 'exit_code': item['exit_code'],
                   'evidence': str((evidence / 'linux' / f'{item["name"]}-command.json').relative_to(root)),
                   'sha256': digest(evidence / 'linux' / f'{item["name"]}-command.json')})
  artifacts = []
  artifact_paths = set(evidence.rglob('*')) | set(micro_evidence.rglob('*'))
  boundary_dir = root / 'tools/optimization/independent_tests/evidence/run-20261212-t5c-boundaries'
  artifact_paths |= set(boundary_dir.rglob('*'))
  artifact_paths |= set((root / OWN).glob('*.py'))
  for p in sorted(artifact_paths):
    if p.is_file() and p.name != 'summary-checks.json':
      artifacts.append({'path': p.relative_to(root).as_posix(), 'bytes': p.stat().st_size, 'sha256': digest(p)})
  result = {'schema': 'q8b-independent-verification-t5-v1', 'created_utc': datetime.now(timezone.utc).isoformat(),
            'task': 't5', 'attempt_id': '3d635cbf-8003-446d-b332-21be0e92e4a8',
            'baseline_commit': BASE, 'candidate_head': snapshot['head'], 'candidate_source_set_sha256': snapshot['source_set_sha256'],
            'candidate_identity_note': 'uncommitted candidate; source set and raw per-file SHA bind exact tested bytes; not a new commit',
            'source_bindings': bindings, 'snapshot_bindings_at_summary': raw_bindings,
            'original_evidence_unchanged': original_unchanged,
            'requirements_frozen_set_sha256': snapshot['requirements_frozen_set_sha256'],
            'assets_rechecked': len(snapshot['assets']), 'preserved_untracked_rechecked': len(snapshot['preserved_untracked']),
            'checks': checks, 'native': native_summary, 'micro': micro,
            'verification_scope': {'status': 'completed_evidence', 'candidate_original_collector': 'failed',
              'meaning': 'Evidence collection/report completion only; unresolved finding must go to formal t7 review. Independent collector is a supplement, not acceptance of original collector.'},
            'findings': [{'id': 'V-T3-001', 'severity': 'high', 'file': 'tools/optimization/benchmark.py', 'line': 70,
              'problem': 'Valid empty Groups field after setgroups([]) raises IndexError in resource sampling thread and final proc_sample; original isolated baseline worker exits 1.',
              'required_fix': 'Original owner must tolerate legal empty optional /proc status values, fail visibly when mandatory metrics are missing, add empty-groups regression and rerun original collector in the same isolated conditions.',
              'resolved': False}],
            'original_collector_failure': {'status': 'failed', 'file': 'tools/optimization/benchmark.py', 'line': 70,
              'counterexample': 'Linux no-device chroot; uid65534; setgroups([]); /proc/self/status Groups: has no tokens; split()[0] raises IndexError in sampler and final sample',
              'exit_code': 1, 'evidence': str((evidence / 'linux/00-baseline-failure.json').relative_to(root)),
              'evidence_sha256': digest(evidence / 'linux/00-baseline-failure.json'),
              'original_tool_sha256': digest(root / 'tools/optimization/benchmark.py'),
              'independent_collector_is_supplement_only': True},
            'additional_boundaries': read(boundary_dir / 'boundaries.json'),
            'static': static(root),
            'schedule': read(evidence / 'linux/schedule.json'), 'isolation': read(evidence / 'linux/isolation.json'),
            'global_targets': {'effective_logic_20x': 'unknown; Python proxy not achieved',
                               'memory_10x': 'unknown; W5 missing, local memory not achieved',
                               'cpu_10x': 'unknown; W5 missing, local CPU not achieved',
                               'logical_payload_disk_10x': 'not achieved; retained-model lower bound',
                               'installed_disk_10x': 'unknown', 'cold_download_10x': 'unknown'},
            'aarch64_fresh_install': {'status': 'unknown', 'pip_install_exit': None, 'pip_check_exit': None,
                                     'download_bytes': None, 'reason': 'no independent Linux aarch64 environment; no install executed'},
            'schema_scope_correction': {'retained_first_summary': str(prior.relative_to(root)),
              'reason': 'Initial t5 static summarizer included 386 B link text in regular-file payload and restricted model grouping to modeld directory. Corrected to frozen regular-file denominator and .pkl/.onnx suffix set; no baseline document or raw experiment altered.',
              'affected_only_static_t5_summary': True},
            'artifacts': artifacts}
  dump(root / 'docs/optimization/independent-metrics.json', result)
  summary = {'all_micro_sources_match': all(x['match'] for x in bindings),
             'snapshot_current_drift': [x for x in raw_bindings if not x['match']],
             'original_evidence_unchanged': all(x['match'] for x in original_unchanged),
             'raw_micro_files_checked': len(micro['raw_checks']),
             'commands': checks, 'micro_cpu_ratios': {k: v['cpu_ratio_B_over_A']['median'] for k, v in micro['workloads'].items()},
             'static': result['static']}
  dump(evidence / 'summary-checks.json', summary)
  print(json.dumps({'source_set': snapshot['source_set_sha256'], 'raw_files': len(micro['raw_checks']),
                    'ratios': summary['micro_cpu_ratios'], 'snapshot_drift': len(summary['snapshot_current_drift']),
                    'proxy': result['static']['candidate_proxy_frozen_scope_plus_nondoc_additions'],
                    'payload': result['static']['payload']['baseline_fixed_payload_bytes']}, ensure_ascii=False))


if __name__ == '__main__':
  main()
