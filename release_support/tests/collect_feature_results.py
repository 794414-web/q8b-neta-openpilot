#!/usr/bin/env python3
"""Record t4 offline checks and unchanged assets; never install or start OP.

Run from any cwd with CPython 3.12. Results are candidate evidence, not a release
manifest. The optional real-tree verifier intentionally retains all hash/link/
host failures until integration supplies a separately reviewed identity.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
BASELINE = '339dc5db481594ba7e08dede8b62255c0f727ffc'
OWNED = ['selfdrive/modeld/modeld.py', 'selfdrive/modeld/tests/test_model_selection.py',
         'release_support/verify.py', 'release_support/tests/test_verify.py',
         'release_support/tests/test_entrypoints.py', 'release_support/tests/test_privacy_contract.py',
         'release_support/tests/collect_feature_results.py', 'setup_python.sh', 'run_q8b.sh',
         'docs/optimization/feature-results.md']
IMMUTABLE = ['release_support/files.json', 'release_support/assets.json', 'release_support/source-identity.json',
             'release_support/validation.json', 'release_support/requirements-device.txt', 'system/manager/process_config.py']


def digest(path):
  value = hashlib.sha256()
  with path.open('rb') as stream:
    for block in iter(lambda: stream.read(1024 * 1024), b''):
      value.update(block)
  return value.hexdigest()


def run(argv):
  result = subprocess.run(argv, cwd=ROOT, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
                          capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
  return {'argv': argv, 'exit_code': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--out', type=Path, default=ROOT / 'docs/optimization/feature-results.json')
  args = parser.parse_args()
  before = {p: digest(ROOT / p) for p in OWNED}
  commands = [run([sys.executable, '-m', 'unittest', 'discover', '-s', 'selfdrive/modeld/tests', '-p', 'test_model_selection.py']),
              run([sys.executable, '-m', 'unittest', 'discover', '-s', 'release_support/tests', '-p', 'test_*.py']),
              run(['bash', '-n', 'setup_python.sh']), run(['bash', '-n', 'run_q8b.sh']), run(['git', 'diff', '--check'])]
  preflights = [run([sys.executable, '-I', '-B', 'release_support/verify.py', '--source-only']),
                run([sys.executable, '-I', '-B', 'release_support/verify.py', '--environment'])]
  unchanged = []
  for relative in IMMUTABLE:
    base = subprocess.run(['git', 'show', BASELINE + ':' + relative], cwd=ROOT, capture_output=True, check=True).stdout
    current = digest(ROOT / relative)
    unchanged.append({'path': relative, 'sha256': current, 'matches_baseline': current == hashlib.sha256(base).hexdigest()})
  assets = []
  manifest = json.loads((ROOT / 'release_support/files.json').read_text(encoding='utf-8'))
  for item in manifest['files']:
    if not item.get('asset'):
      continue
    path = ROOT / item['path']
    regular = path.is_file() and not path.is_symlink()
    current = digest(path) if regular else None
    assets.append({'path': item['path'], 'sha256': current,
                   'matches_baseline': regular and path.stat().st_size == item['size'] and current == item['sha256']})
  after = {p: digest(ROOT / p) for p in OWNED}
  result = {
    'captured_at_utc': datetime.now(timezone.utc).isoformat(), 'baseline': BASELINE,
    'platform': platform.platform(), 'machine': platform.machine(), 'python': sys.version,
    'commands': commands, 'real_tree_preflights': preflights,
    'preflight_limit': 'Expected existing Windows links and old-manifest candidate hash failures remain failures; no manifest rewrite.',
    'owned_source_hashes': after, 'owned_source_stable_during_checks': before == after,
    'frozen_files': unchanged, 'assets': assets,
    'fresh_install': {'status': 'unknown', 'reason': 'No independent Linux aarch64/CPython3.12 host without production mounts was provided.',
                      'attempted': False, 'venv_reused': False, 'pip_install': None, 'pip_check': None,
                      'download_payload_bytes': None, 'wire_bytes': None},
    'not_executed': ['real pickle deserialization', 'GPU/native import or inference', 'existing test_modeld.py',
                     'manager/pandad', 'CFIF server or real sockets/cameras', 'production Params/services/firmware', 'pip/apt/uv installation'],
    'passed_offline_scope': all(c['exit_code'] == 0 for c in commands) and before == after
                          and all(f['matches_baseline'] for f in unchanged + assets),
  }
  args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
  print(json.dumps({'output': str(args.out), 'passed_offline_scope': result['passed_offline_scope'],
                    'asset_matches': sum(x['matches_baseline'] for x in assets), 'assets_total': len(assets),
                    'preflight_exit_codes': [x['exit_code'] for x in preflights], 'fresh_install': 'unknown'}))
  return 0 if result['passed_offline_scope'] else 1


if __name__ == '__main__':
  raise SystemExit(main())
