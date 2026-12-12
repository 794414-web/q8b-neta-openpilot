#!/usr/bin/env python3
"""Read-only t5 terminal checks. Writes only an own terminal evidence manifest."""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[3]
OWN = ROOT / 'tools/optimization/independent_tests'


def sha(path):
  h = hashlib.sha256()
  with Path(path).open('rb') as stream:
    for block in iter(lambda: stream.read(1024 * 1024), b''):
      h.update(block)
  return h.hexdigest()


def read(path):
  return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
  out = OWN / 'evidence/terminal-validation.json'
  if out.exists():
    raise RuntimeError('terminal result already exists; never overwrite')
  metrics = read(ROOT / 'docs/optimization/independent-metrics.json')
  report = ROOT / 'docs/optimization/verification.md'
  notes = []
  def check(name, valid, detail=None):
    notes.append({'name': name, 'passed': bool(valid), 'detail': detail})
    if not valid:
      raise AssertionError(json.dumps(notes[-1]))
  check('all micro sources bound', all(r['match'] for r in metrics['source_bindings']))
  check('snapshot original source bytes bound', all(r['match'] and sha(ROOT / r['path']) == r['sha256'] for r in metrics['snapshot_bindings_at_summary']))
  check('original S/P/F and frozen evidence unchanged', all(r['match'] and sha(ROOT / r['path']) == r['sha256'] for r in metrics['original_evidence_unchanged']))
  check('all retained artifacts bound', all(sha(ROOT / r['path']) == r['sha256'] for r in metrics['artifacts']), len(metrics['artifacts']))
  frozen = read(ROOT / 'docs/optimization/requirements-identity.json')
  check('25 frozen requirements exact', len(frozen['frozen_artifacts']) == 25 and all(sha(ROOT / r['path']) == r['sha256'] for r in frozen['frozen_artifacts']))
  paths = subprocess.run(['git', '-C', str(ROOT), 'diff', '--name-only', metrics['baseline_commit']], capture_output=True, text=True, check=True).stdout.splitlines()
  expected = ['opendbc_repo/opendbc/safety/tests/libsafety/SConscript', 'release_support/verify.py', 'run_q8b.sh',
              'selfdrive/carrot/blindspot_radar_lib.py', 'selfdrive/modeld/modeld.py', 'setup_python.sh']
  check('production/control frozen outside 6 exact candidate files', sorted(paths) == sorted(expected), paths)
  snapshot = read(OWN / 'evidence/run-20261212-t5a/snapshot.json')
  check('122 assets and 30 original untracked preserved', len(snapshot['assets']) == 122 and len(snapshot['preserved_untracked']) == 30 and all(r['match'] for r in snapshot['assets'] + snapshot['preserved_untracked']))
  for row in snapshot['assets']:
    check('asset:' + row['path'], sha(ROOT / row['path']) == row['sha256'])
  for row in frozen['frozen_artifacts']:
    check('requirement:' + row['path'], sha(ROOT / row['path']) == row['sha256'])
  native = {}
  for label in ('baseline', 'candidate'):
    raw = read(OWN / f'evidence/run-20261212-t5a/native-{label}.json')
    native[label] = raw
    check(label + ' new library absent before compilation', raw['library_absent_before_build'])
    check(label + ' library matches expected new source binary', raw['built_library']['sha256'] == 'a90295777f14611dd6572f8d20309e3cc6f92cd39dc9d0d42173ce82dec36b41' and raw['built_library']['size'] == 149576)
    full = next(c for c in raw['commands'] if c['argv'] == ['python', '-m', 'unittest', '-v', 'opendbc.safety.tests.test_neta'])
    check(label + ' original complete suite failure preserved', full['exit_code'] == 1 and 'ModuleNotFoundError' in full['stderr'] and 'openpilot' in full['stderr'])
    loaded = next(c for c in raw['commands'] if len(c['argv']) > 2 and c['argv'][:2] == ['python', '-c'])
    check(label + ' actual loaded library SHA', loaded['exit_code'] == 0 and json.loads(loaded['stdout'])['sha256'] == raw['built_library']['sha256'])
  candidate = native['candidate']
  check('candidate double -B compile/link', candidate['force_rebuild_probe']['compile_and_link_seen'] and candidate['force_rebuild_probe']['after']['mtime_ns'] > candidate['force_rebuild_probe']['before']['mtime_ns'])
  characterization = next(c for c in candidate['commands'] if 'discover' in c['argv'])
  check('13 actual characterization tests', characterization['exit_code'] == 0 and 'Ran 13 tests' in characterization['stderr'])
  replay = next(c for c in candidate['commands'] if any('replay_original_assertions.py' in a for a in c['argv']))
  check('seven original methods remain failing', replay['exit_code'] == 1 and 'Ran 7 tests' in replay['stderr'] and 'failures=6' in replay['stderr'])
  for item in metrics['checks']:
    command = read(ROOT / item['evidence'])
    required = 1 if item['name'] in ('candidate-environment', 'candidate-source-only') else 0
    check('command:' + item['name'], command['exit_code'] == required)
    if item['name'].startswith('candidate-'):
      data = json.loads(command['stdout'])
      check('6 actual old-manifest mismatches:' + item['name'], len([e for e in data['errors'] if 'SHA-256 or size mismatch' in e]) == 6 and not data['passed'])
  failure = metrics['original_collector_failure']
  raw = read(ROOT / failure['evidence'])
  check('V-T3-001 unresolved original worker exit1', failure['status'] == 'failed' and failure['exit_code'] == raw['exit_code'] == 1 and 'IndexError' in raw['stderr'] and metrics['findings'][0]['resolved'] is False)
  check('independent collector explicitly supplementary', failure['independent_collector_is_supplement_only'] and metrics['verification_scope']['candidate_original_collector'] == 'failed')
  check('30 pairs/60 raw files complete', metrics['micro']['pairs'] == 30 and metrics['micro']['workers'] == len(metrics['micro']['raw_checks']) == 60)
  check('no local CPU falsely 10x', not any(row['local_10x_cpu'] for row in metrics['micro']['workloads'].values()))
  check('72000 fake clock schedule equal', metrics['schedule']['equal'] and sum(r['counts']['ticks'] for r in metrics['schedule']['baseline']['load']) == 72000)
  check('additional timeout probes equal', metrics['additional_boundaries']['equal'])
  p = metrics['static']['payload']
  check('frozen denominator and model lower bound', p['baseline_source_bytes'] == 146600153 and p['assets_bytes'] == 599228061 and p['baseline_fixed_payload_bytes'] == 745828214 and p['model_bytes'] == 333265287 and p['target_10pct_bytes'] == 74582821.4)
  check('W5/fresh install unknown', metrics['global_targets']['memory_10x'].startswith('unknown') and metrics['global_targets']['cpu_10x'].startswith('unknown') and metrics['aarch64_fresh_install']['status'] == 'unknown')
  for file in sorted(OWN.glob('*.py')):
    ast.parse(file.read_bytes(), filename=str(file))
  check('own verification scripts parse', True)
  text = report.read_text(encoding='utf-8')
  links = re.findall(r'\]\(<([^>]+)>\)', text)
  broken = []
  for path in links:
    if not path.startswith(('http:', 'https:')):
      target = path.split('#', 1)[0]
      if not (report.parent / target).exists():
        broken.append(path)
  check('report local links resolve', not broken, broken)
  check('report includes residuals and failure', all(word in text for word in ('V-T3-001', 'IndexError', '6 fail / 1 pass', '72000', 'unknown', '不能替代原工具通过')))
  diff = subprocess.run(['git', '-C', str(ROOT), 'diff', '--check'], capture_output=True, text=True)
  check('git diff --check', diff.returncode == 0, {'exit_code': diff.returncode, 'stdout': diff.stdout, 'stderr': diff.stderr})
  files = []
  selected = [report, ROOT / 'docs/optimization/independent-metrics.json'] + list(OWN.rglob('*'))
  for p in sorted(set(selected)):
    if p.is_file() and p != out and '__pycache__' not in p.parts:
      files.append({'path': p.relative_to(ROOT).as_posix(), 'bytes': p.stat().st_size, 'sha256': sha(p)})
  result = {'task': 't5', 'attempt_id': '3d635cbf-8003-446d-b332-21be0e92e4a8',
            'at_utc': datetime.now(timezone.utc).isoformat(), 'checks': notes, 'passed': all(r['passed'] for r in notes),
            'command_contract': 'git -C q8b_publish_20261211/repo diff --check',
            'actual_command': ['git', '-C', str(ROOT), 'diff', '--check'],
            'diff_exit_code': diff.returncode, 'files': files,
            'completion_scope': 'independent evidence collection completed; V-T3-001 unresolved for formal t7 review; no target/safety/release signoff'}
  out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
  print(json.dumps({'checks': len(notes), 'passed': result['passed'], 'diff_exit': diff.returncode,
                    'files': len(files), 'report_sha256': sha(report), 'metrics_sha256': sha(ROOT / 'docs/optimization/independent-metrics.json'), 'terminal_sha256': sha(out)}))


if __name__ == '__main__':
  main()
