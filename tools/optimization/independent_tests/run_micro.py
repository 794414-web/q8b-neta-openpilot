#!/usr/bin/env python3
"""Independent t5 /proc collector and 30-pair orchestration in a fresh chroot.

The original benchmark's empty-Groups IndexError is retained separately. Its
actual-function workload worker is reused unchanged, but our test namespace
binds proc_sample to THIS independent collector in both A and B. No production
or shared measurement source is edited. The sampler reads only resource fields.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time

BASE = '339dc5db481594ba7e08dede8b62255c0f727ffc'
OWN = Path('tools/optimization/independent_tests')


def sha(path):
  return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, obj):
  path = Path(path)
  path.parent.mkdir(parents=True, exist_ok=True)
  path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def call(argv, cwd=None):
  start = time.time_ns()
  p = subprocess.run(list(map(str, argv)), cwd=cwd, capture_output=True, text=True, errors='replace')
  return {'argv': list(map(str, argv)), 'cwd': str(cwd), 'exit_code': p.returncode,
          'started_ns': start, 'duration_seconds': (time.time_ns() - start) / 1e9,
          'stdout': p.stdout, 'stderr': p.stderr}


def require(argv):
  result = call(argv)
  if result['exit_code']:
    raise RuntimeError(json.dumps(result))
  return result['stdout']


def independent_proc_sample(include_pss=True):
  fields = {}
  for line in Path('/proc/self/status').read_text().splitlines():
    key, sep, value = line.partition(':')
    if sep and key in ('VmRSS', 'VmHWM', 'Threads'):
      fields[key] = int(value.split()[0])
  if set(fields) != {'VmRSS', 'VmHWM', 'Threads'}:
    raise RuntimeError(f'required process fields missing: {fields}')
  pss = 'unknown'
  if include_pss:
    for line in Path('/proc/self/smaps_rollup').read_text().splitlines():
      key, sep, value = line.partition(':')
      if sep and key == 'Pss':
        pss = int(value.split()[0]) * 1024
  return {'rss_bytes': fields['VmRSS'] * 1024, 'pss_bytes': pss,
          'hwm_bytes': fields['VmHWM'] * 1024, 'threads': fields['Threads']}


def worker(request):
  sys.path.insert(0, str(Path('/work/source/tools/optimization')))
  import benchmark
  benchmark.proc_sample = independent_proc_sample
  benchmark.worker(request)


def inside():
  source, out = Path('/work/source'), Path('/work/output')
  out.mkdir()
  req = json.loads(Path('/work/inputs.json').read_text())
  sys.path.insert(0, str(source / 'tools/optimization'))
  import benchmark
  runs = []
  for index in range(30):
    for label in (('baseline', 'candidate') if index % 2 == 0 else ('candidate', 'baseline')):
      request = out / f'{index:02}-{label}-request.json'
      dump(request, {'sources': req['sources'][label], 'inputs': req['inputs'], 'events': 10080})
      r = call(['python3', '-B', source / OWN / 'run_micro.py', '--worker', request], source)
      if r['exit_code']:
        dump(out / f'{index:02}-{label}-failure.json', r)
        raise RuntimeError(f'independent worker failed {label}/{index}')
      measurement = json.loads(r.pop('stdout'))
      raw = measurement.pop('raw_latencies_ns')
      raw_path = out / f'{index:02}-{label}-latencies.json.gz'
      with gzip.open(raw_path, 'wt', encoding='utf-8') as stream:
        json.dump(raw, stream, separators=(',', ':'))
      measurement.update(side=label, round=index, command=r,
                         raw_latency_artifact={'path': raw_path.name, 'sha256': sha(raw_path)})
      runs.append(measurement)
    print(f'independent collector pair {index + 1}/30', flush=True)
  dump(out / 'micro.json', {'classification': 'local synthetic micro; not W5; not 7x1200s paced runs',
       'baseline_commit': BASE, 'input_sha256': req['input_sha256'], 'events': 10080, 'pairs': 30,
       'tool_hashes': {p.name: sha(p) for p in (source / 'tools/optimization/benchmark.py', source / 'tools/optimization/runtime_harness.py', source / OWN / 'run_micro.py')},
       'source_hashes': {side: {name: hashlib.sha256(raw.encode()).hexdigest() for name, raw in files.items()} for side, files in req['sources'].items()},
       'runs': runs, 'comparison': benchmark.compare(runs),
       'isolation': {'uid': os.getuid(), 'uname': list(os.uname()), 'net_dev': Path('/proc/net/dev').read_text(),
                     'devices': sorted(p.name for p in Path('/dev').iterdir()),
                     'mounts': Path('/proc/mounts').read_text(), 'source_and_assets_in_request_only': True},
       'sampler_note': 'independent only-selected-field /proc parser; original collector failed empty Groups under setgroups([])'})


def namespace(root):
  root = Path(root).resolve()
  require(['mount', '--make-rprivate', '/'])
  (root / 'usr').mkdir()
  require(['mount', '--bind', '/usr', root / 'usr'])
  require(['mount', '-o', 'remount,bind,ro', root / 'usr'])
  for name in ('bin', 'sbin', 'lib', 'lib64'):
    (root / name).symlink_to('usr/' + name)
  (root / 'proc').mkdir()
  require(['mount', '-t', 'proc', 'proc', root / 'proc'])
  (root / 'dev').mkdir()
  for name, minor in (('null', 3), ('zero', 5), ('random', 8), ('urandom', 9)):
    os.mknod(root / 'dev' / name, stat.S_IFCHR | 0o666, os.makedev(1, minor))
    (root / 'dev' / name).chmod(0o666)
  (root / 'etc').mkdir()
  shutil.copyfile('/etc/ld.so.cache', root / 'etc/ld.so.cache')
  for name in ('tmp', 'home'):
    (root / name).mkdir(mode=0o777)
    (root / name).chmod(0o777)
  for p in (root / 'work', *(root / 'work').rglob('*')):
    if not p.is_symlink():
      os.chown(p, 65534, 65534)
  os.chroot(root)
  os.chdir('/work/source')
  os.setgroups([])
  os.setgid(65534)
  os.setuid(65534)
  env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/t5', 'LC_ALL': 'C.UTF-8',
         'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1', 'TMPDIR': '/tmp'}
  os.execve('/usr/bin/python3', ['python3', str(Path('/work/source') / OWN / 'run_micro.py'), '--inside'], env)


def main():
  p = argparse.ArgumentParser(description=__doc__)
  p.add_argument('--source', type=Path)
  p.add_argument('--out', type=Path)
  p.add_argument('--namespace', type=Path)
  p.add_argument('--worker', type=Path)
  p.add_argument('--inside', action='store_true')
  args = p.parse_args()
  if args.namespace:
    return namespace(args.namespace)
  if args.worker:
    return worker(args.worker)
  if args.inside:
    return inside()
  original, out = args.source.resolve(), args.out.resolve()
  out.mkdir(parents=True, exist_ok=False)
  scratch = Path(tempfile.mkdtemp(prefix='q8b-t5-micro-', dir='/var/tmp'))
  source = scratch / 'root/work/source'
  (source / OWN).mkdir(parents=True)
  for name in ('benchmark.py', 'runtime_harness.py'):
    shutil.copyfile(original / 'tools/optimization' / name, source / 'tools/optimization' / name)
  shutil.copyfile(__file__, source / OWN / 'run_micro.py')
  sys.path.insert(0, str(original / 'tools/optimization'))
  from runtime_harness import Source
  import benchmark
  fixture = original / 'tools/optimization/fixtures/runtime-inputs.json'
  sources = {}
  for label, ref in (('baseline', BASE), ('candidate', None)):
    s = Source(original, ref)
    sources[label] = {path: s.read(path).decode() for path in benchmark.PATHS}
  dump(scratch / 'root/work/inputs.json', {'sources': sources, 'inputs': json.loads(fixture.read_text()), 'input_sha256': sha(fixture)})
  dump(out / 'identity.json', {'scratch': str(scratch), 'created_utc': datetime.now(timezone.utc).isoformat(),
       'source_hashes': {side: {name: hashlib.sha256(raw.encode()).hexdigest() for name, raw in files.items()} for side, files in sources.items()},
       'tool_hashes': {name: sha(original / name) for name in (str(OWN / 'run_micro.py'), 'tools/optimization/benchmark.py', 'tools/optimization/runtime_harness.py')},
       'input_sha256': sha(fixture)})
  result = call(['unshare', '--mount', '--net', '--pid', '--fork', 'python3', source / OWN / 'run_micro.py', '--namespace', scratch / 'root'])
  dump(out / 'namespace-command.json', result)
  child = scratch / 'root/work/output'
  if child.exists():
    shutil.copytree(child, out / 'linux')
  print(json.dumps({'output': str(out), 'exit_code': result['exit_code'], 'scratch': str(scratch)}))
  return result['exit_code']


if __name__ == '__main__':
  raise SystemExit(main())
