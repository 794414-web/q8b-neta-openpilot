#!/usr/bin/env python3
"""Independent t5 runner. Only writes our new evidence area and disposable clones.

The host stage is a read-only source/asset snapshot. Native tests use the reviewed
S1 namespace runner on a new private clone with no copied S1 output. Functional
and micro tests run in another mount/net/PID namespace and chroot as nobody.
No manager, project service constructor, real pickle, hardware or CAN is run.
"""
from __future__ import annotations
import argparse
import ast
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback

BASE = '339dc5db481594ba7e08dede8b62255c0f727ffc'
OWN = Path('tools/optimization/independent_tests')
NATIVE = Path('opendbc_repo/opendbc/safety/tests/optimization')
ADDITIONS = ('docs/optimization', 'tools/optimization', 'selfdrive/carrot/tests',
             'selfdrive/modeld/tests/test_model_selection.py', 'release_support/tests',
             str(NATIVE), 'opendbc_repo/opendbc/safety/tests/libsafety/scons.py')


def sha(path):
  h = hashlib.sha256()
  with Path(path).open('rb') as stream:
    for block in iter(lambda: stream.read(1024 * 1024), b''):
      h.update(block)
  return h.hexdigest()


def dump(path, obj):
  path = Path(path)
  path.parent.mkdir(parents=True, exist_ok=True)
  path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def command(argv, cwd=None, env=None, timeout=1200):
  start = time.time_ns()
  try:
    p = subprocess.run([str(s) for s in argv], cwd=cwd, env=env, capture_output=True,
                       text=True, errors='replace', timeout=timeout)
    return {'argv': list(map(str, argv)), 'cwd': str(cwd), 'exit_code': p.returncode,
            'started_ns': start, 'duration_seconds': (time.time_ns() - start) / 1e9,
            'stdout': p.stdout, 'stderr': p.stderr}
  except subprocess.TimeoutExpired as exc:
    return {'argv': list(map(str, argv)), 'cwd': str(cwd), 'exit_code': 124,
            'started_ns': start, 'duration_seconds': (time.time_ns() - start) / 1e9,
            'stdout': (exc.stdout or b'').decode(errors='replace') if isinstance(exc.stdout, bytes) else exc.stdout or '',
            'stderr': (exc.stderr or b'').decode(errors='replace') if isinstance(exc.stderr, bytes) else exc.stderr or '',
            'timeout': True}


def checked(argv, cwd=None):
  result = command(argv, cwd)
  if result['exit_code']:
    raise RuntimeError(json.dumps(result))
  return result['stdout']


def git(root, *args):
  return checked(['git', '-C', root, *args])


def file_rows(root, names):
  rows = []
  for name in sorted(set(names)):
    p = root / name
    if p.is_symlink():
      raw = os.readlink(p).encode()
      rows.append({'path': name, 'type': 'symlink', 'target': raw.decode(),
                   'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
    elif p.is_file():
      rows.append({'path': name, 'type': 'file', 'bytes': p.stat().st_size, 'sha256': sha(p)})
    else:
      rows.append({'path': name, 'type': 'missing'})
  return rows


def copy_additions(original, dest):
  names = []
  for prefix in ADDITIONS:
    p = original / prefix
    files = sorted(p.rglob('*')) if p.is_dir() else [p]
    for file in files:
      if not file.is_file() or file.is_symlink() or '__pycache__' in file.parts:
        continue
      rel = file.relative_to(original)
      # Never copy a prior collector's output into a directory it may write.
      if 'evidence' in rel.parts or file.suffix == '.pyc':
        continue
      target = dest / rel
      target.parent.mkdir(parents=True, exist_ok=True)
      shutil.copyfile(file, target)
      names.append(rel.as_posix())
  # Frozen t1 evidence is input, not a collector destination in this runner.
  source = original / 'docs/optimization/evidence/baseline'
  shutil.copytree(source, dest / 'docs/optimization/evidence/baseline')
  return names


def prepare(original, deps, out):
  if out.exists():
    raise RuntimeError(f'new evidence directory required: {out}')
  out.mkdir(parents=True)
  scratch = Path(tempfile.mkdtemp(prefix='q8b-t5-independent-', dir='/var/tmp'))
  source = scratch / 'root/work/source'
  source.parent.mkdir(parents=True)
  clone = command(['git', 'clone', '--no-local', '--no-checkout', str(original), str(source)])
  dump(out / 'clone-command.json', clone)
  if clone['exit_code']:
    raise RuntimeError('clone failed')
  checked(['git', '-C', source, '-c', 'core.symlinks=true', 'checkout', '--detach', BASE])
  changed = git(original, 'diff', '--name-only', BASE).splitlines()
  for name in changed:
    p = original / name
    target = source / name
    if not p.is_file() or p.is_symlink():
      raise RuntimeError(f'unexpected deletion/link in candidate: {name}')
    shutil.copyfile(p, target)
  added = copy_additions(original, source)
  assets = json.loads((original / 'docs/optimization/evidence/baseline/assets.json').read_text())
  asset_results = []
  for item in assets:
    p = original / item['path']
    actual = {'path': item['path'], 'bytes': p.stat().st_size, 'sha256': sha(p)}
    actual['match'] = actual['bytes'] == item['size'] and actual['sha256'] == item['sha256']
    asset_results.append(actual)
    if not actual['match']:
      raise RuntimeError(f'asset identity drift: {actual}')
    target = source / item['path']
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(p, target)
    target.chmod(item['mode'])
  preserved = json.loads((original / 'docs/optimization/evidence/baseline/untracked-preserved.json').read_text())
  preserved_results = []
  for item in preserved:
    p = original / item['path']
    preserved_results.append({'path': item['path'], 'match': p.is_file() and p.stat().st_size == item['bytes'] and sha(p) == item['sha256']})
  frozen = json.loads((original / 'docs/optimization/requirements-identity.json').read_text())
  frozen_results = [{'path': row['path'], 'sha256': sha(original / row['path']),
                     'match': sha(original / row['path']) == row['sha256']} for row in frozen['frozen_artifacts']]
  evidence_names = []
  for prefix in ('docs/optimization', str(NATIVE / 'evidence'), 'tools/optimization/evidence'):
    evidence_names += [p.relative_to(original).as_posix() for p in (original / prefix).rglob('*')
                       if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts]
  tracked_names = git(original, 'ls-tree', '-r', '--name-only', BASE).splitlines()
  rows = file_rows(source, tracked_names + added)
  snapshot = {'baseline_commit': BASE, 'head': git(original, 'rev-parse', 'HEAD').strip(),
              'branch': git(original, 'branch', '--show-current').strip(),
              'original': str(original), 'scratch': str(scratch), 'isolated_source': str(source),
              'captured_at_utc': datetime.now(timezone.utc).isoformat(), 'changed_tracked_paths': changed,
              'tracked_diff': git(original, 'diff', '--binary', BASE), 'source_files': rows,
              'source_set_sha256': hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
              'requirements_frozen_set_sha256': frozen['frozen_set_sha256'], 'requirements_recheck': frozen_results,
              'assets': asset_results, 'preserved_untracked': preserved_results,
              'original_evidence_before': file_rows(original, evidence_names),
              'linux_snapshot_mode': 'fresh local clone; Linux symlinks/executable bits restored from Git; raw changed bytes copied',
              'native_deps_origin': str(deps)}
  dump(out / 'snapshot.json', snapshot)
  shutil.copytree(deps, scratch / 'deps')
  dump(out / 'private-deps.json', file_rows(scratch / 'deps', [p.relative_to(scratch / 'deps').as_posix()
                  for p in (scratch / 'deps').rglob('*') if p.is_file() and not p.is_symlink()]))
  return scratch, source, snapshot


def native(source, scratch, out):
  # The copied native runner writes only below this NEW clone; no prior evidence
  # directory was copied. Every run gets new source/object/library paths.
  runner = source / NATIVE / 'run_native_diagnosis.py'
  result = {}
  for label in ('baseline', 'candidate'):
    p = command(['python3', runner, '--source', source, '--label', label, '--deps', scratch / 'deps'])
    dump(out / f'native-{label}-command.json', p)
    raw = source / NATIVE / 'evidence' / label / 'native.json'
    if raw.exists():
      shutil.copyfile(raw, out / f'native-{label}.json')
      result[label] = json.loads(raw.read_text())
    print(f'independent native {label} exit={p["exit_code"]}', flush=True)
  return result


def namespace(root):
  root = Path(root).resolve()
  checked(['mount', '--make-rprivate', '/'])
  (root / 'usr').mkdir()
  checked(['mount', '--bind', '/usr', root / 'usr'])
  checked(['mount', '-o', 'remount,bind,ro', root / 'usr'])
  for name in ('bin', 'sbin', 'lib', 'lib64'):
    (root / name).symlink_to('usr/' + name)
  (root / 'proc').mkdir()
  checked(['mount', '-t', 'proc', 'proc', root / 'proc'])
  (root / 'dev').mkdir()
  for name, minor in (('null', 3), ('zero', 5), ('random', 8), ('urandom', 9)):
    os.mknod(root / 'dev' / name, stat.S_IFCHR | 0o666, os.makedev(1, minor))
    (root / 'dev' / name).chmod(0o666)
  (root / 'etc').mkdir()
  shutil.copy2('/etc/ld.so.cache', root / 'etc/ld.so.cache')
  for name in ('tmp', 'home', 'private', 'dev/shm'):
    (root / name).mkdir(mode=0o777)
    (root / name).chmod(0o777)
  for name in ('params', 'logs', 'cache'):
    (root / 'private' / name).mkdir(mode=0o777)
    (root / 'private' / name).chmod(0o777)
  for p in (root / 'work', *(root / 'work').rglob('*')):
    if not p.is_symlink():
      os.chown(p, 65534, 65534)
  os.chroot(root)
  os.chdir('/work/source')
  os.setgroups([])
  os.setgid(65534)
  os.setuid(65534)
  env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/t5', 'LC_ALL': 'C.UTF-8',
         'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1', 'TMPDIR': '/tmp',
         'LOG_ROOT': '/private/logs', 'PARAMS_ROOT': '/private/params', 'CFIF_PARAM_DIR': '/private/params',
         'XDG_CACHE_HOME': '/private/cache', 'COMMA_CACHE': '/private/cache', 'OPENPILOT_PREFIX': 't5-only',
         'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'safe.directory', 'GIT_CONFIG_VALUE_0': '/work/source'}
  os.execve('/usr/bin/python3', ['python3', str(Path('/work/source') / OWN / 'run_isolated.py'), '--inside'], env)


def inside():
  source, out = Path('/work/source'), Path('/work/output')
  out.mkdir(exist_ok=True)
  commands = []
  def record(name, argv, cwd=source):
    result = command(argv, cwd)
    dump(out / f'{name}-command.json', result)
    commands.append({'name': name, **result})
    print(f'{name} exit={result["exit_code"]}', flush=True)
    return result
  env = {'uname': list(os.uname()), 'python': sys.version, 'uid': os.getuid(),
         'network': Path('/proc/net/dev').read_text(), 'mounts': Path('/proc/mounts').read_text(),
         'devices': sorted(p.name for p in Path('/dev').iterdir()),
         'absent_paths': {p: not Path(p).exists() for p in ('/sys', '/data', '/mnt', '/root')},
         'private_env': {k: os.environ.get(k) for k in ('HOME', 'PARAMS_ROOT', 'CFIF_PARAM_DIR', 'LOG_ROOT', 'OPENPILOT_PREFIX', 'XDG_CACHE_HOME')}}
  dump(out / 'isolation.json', env)
  record('model-tests', ['python3', '-B', '-m', 'unittest', 'discover', '-s', 'selfdrive/modeld/tests', '-p', 'test_model_selection.py', '-v'])
  record('feature-tests', ['python3', '-B', '-m', 'unittest', 'discover', '-s', 'release_support/tests', '-p', 'test_*.py', '-v'])
  record('runtime-tests', ['python3', '-B', '-m', 'unittest', 'discover', '-s', 'selfdrive/carrot/tests', '-p', 'test_*.py', '-v'])
  record('independent-tests', ['python3', '-B', '-m', 'unittest', 'discover', '-s', str(OWN), '-p', 'test_*.py', '-v'])
  record('setup-syntax', ['bash', '-n', 'setup_python.sh'])
  record('launcher-syntax', ['bash', '-n', 'run_q8b.sh'])
  record('candidate-source-only', ['python3', '-I', '-B', 'release_support/verify.py', '--source-only'])
  record('candidate-environment', ['python3', '-I', '-B', 'release_support/verify.py', '--environment'])
  # Import only test tools whose top levels define functions. Their default
  # command-line collectors are NOT run (some hard-code shared output paths).
  sys.path.insert(0, str(source / 'tools/optimization'))
  import benchmark
  import characterize_load
  from runtime_harness import Source, sha256
  fixture = source / 'tools/optimization/fixtures/runtime-inputs.json'
  inputs = json.loads(fixture.read_text())
  loads = {}
  for label, ref in (('baseline', BASE), ('candidate', None)):
    s = Source(source, ref)
    raw_path = out / f'{label}-schedule.jsonl.gz'
    loads[label] = {'load': characterize_load.replay(s, inputs, raw_path),
                    'lifecycle': characterize_load.lifecycle(s), 'source_hashes': s.hashes,
                    'raw': {'path': raw_path.name, 'sha256': sha(raw_path)}}
  loads['equal'] = loads['baseline']['load'] == loads['candidate']['load'] and loads['baseline']['lifecycle'] == loads['candidate']['lifecycle']
  loads['input_sha256'] = sha(fixture)
  dump(out / 'schedule.json', loads)
  if not loads['equal']:
    raise AssertionError('schedule or lifecycle changed')
  # Independent orchestrator uses the frozen, reviewed measurement worker;
  # workers are fresh Python processes inside THIS namespace. Raw arrays and
  # resource samples are kept under our exclusive /work/output directory.
  sources = {}
  for label, ref in (('baseline', BASE), ('candidate', None)):
    s = Source(source, ref)
    sources[label] = {name: s.read(name).decode() for name in benchmark.PATHS}
  runs = []
  for index in range(30):
    for label in (('baseline', 'candidate') if index % 2 == 0 else ('candidate', 'baseline')):
      request = out / f'{index:02}-{label}-request.json'
      dump(request, {'sources': sources[label], 'inputs': inputs, 'events': 10080})
      r = command(['python3', '-B', 'tools/optimization/benchmark.py', '--worker', request], source)
      # Full stdout is JSON containing every raw latency; kept as gzip below.
      if r['exit_code']:
        dump(out / f'{index:02}-{label}-failure.json', r)
        raise RuntimeError(f'micro worker failed {label}/{index}')
      measurement = json.loads(r.pop('stdout'))
      raw = measurement.pop('raw_latencies_ns')
      raw_path = out / f'{index:02}-{label}-latencies.json.gz'
      with gzip.open(raw_path, 'wt', encoding='utf-8') as stream:
        json.dump(raw, stream, separators=(',', ':'))
      measurement.update(side=label, round=index, command=r,
                         raw_latency_artifact={'path': raw_path.name, 'sha256': sha(raw_path)})
      runs.append(measurement)
      dump(out / 'micro-progress.json', {'completed_workers': len(runs), 'round': index})
    print(f'independent micro pair {index + 1}/30', flush=True)
  dump(out / 'micro.json', {'classification': 'local synthetic micro; not W5; not 7x1200s paced runs',
       'baseline_commit': BASE, 'input_sha256': sha(fixture), 'events': 10080, 'pairs': 30,
       'tool_hashes': {p.name: sha(p) for p in (source / 'tools/optimization/benchmark.py', source / 'tools/optimization/runtime_harness.py')},
       'source_hashes': {label: {name: hashlib.sha256(raw.encode()).hexdigest() for name, raw in texts.items()} for label, texts in sources.items()},
       'runs': runs, 'comparison': benchmark.compare(runs), 'code_metrics': benchmark.static_metrics(source, BASE)})
  dump(out / 'commands.json', commands)
  return 0


def main():
  p = argparse.ArgumentParser(description=__doc__)
  p.add_argument('--source', type=Path)
  p.add_argument('--deps', type=Path)
  p.add_argument('--out', type=Path)
  p.add_argument('--namespace', type=Path)
  p.add_argument('--inside', action='store_true')
  args = p.parse_args()
  if args.namespace:
    return namespace(args.namespace)
  if args.inside:
    return inside()
  original, deps, out = args.source.resolve(), args.deps.resolve(), args.out.resolve()
  scratch, source, snapshot = prepare(original, deps, out)
  native(source, scratch, out)
  ns = command(['unshare', '--mount', '--net', '--pid', '--fork', 'python3',
                source / OWN / 'run_isolated.py', '--namespace', scratch / 'root'])
  dump(out / 'namespace-command.json', ns)
  child_out = scratch / 'root/work/output'
  if child_out.exists():
    shutil.copytree(child_out, out / 'linux')
  snapshot['original_evidence_after'] = file_rows(original, [r['path'] for r in snapshot['original_evidence_before']])
  snapshot['original_evidence_unchanged'] = snapshot['original_evidence_before'] == snapshot['original_evidence_after']
  dump(out / 'snapshot.json', snapshot)
  print(json.dumps({'output': str(out), 'scratch': str(scratch), 'namespace_exit': ns['exit_code'],
                    'original_evidence_unchanged': snapshot['original_evidence_unchanged']}), flush=True)
  return ns['exit_code']


if __name__ == '__main__':
  try:
    raise SystemExit(main())
  except Exception:
    traceback.print_exc()
    raise
