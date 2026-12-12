#!/usr/bin/env python3
"""Additional real-method timeout/bitmap probes, using only fake socket leaves."""
from __future__ import annotations
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

OWN = Path('tools/optimization/independent_tests')


class EndReplay(BaseException):
  pass


def inside():
  root = Path('/work/source')
  sys.path.insert(0, str(root / 'tools/optimization'))
  from runtime_harness import BASELINE, FakeClock, Source, amap
  results = {}
  for label, ref in (('baseline', BASELINE), ('candidate', None)):
    source = Source(root, ref)
    control, cleanup = [], []
    for age in (1.999, 2.0, 2.001):
      obj, _ = amap(source, FakeClock(0.0))
      obj._update_control({'ctrl': 'blinker', 'state': 'left'}, '192.0.2.10', {}, 0.0)
      silent_before_call = [obj.shared_data.blinker_ctrl, obj.blinker_ctrl_alive]
      obj._update_control({}, '192.0.2.10', {}, age)
      after = [obj.shared_data.blinker_ctrl, obj.blinker_ctrl_alive]
      assert after == ([1, True] if age <= 2.0 else [0, False])
      control.append({'age': age, 'silent_before_next_packet_call': silent_before_call, 'after_packet_call': after})
    for age in (.999, 1.0, 1.001):
      clock = FakeClock(age)
      clock.sleep = lambda *_: (_ for _ in ()).throw(EndReplay())
      obj, _ = amap(source, clock)
      obj.clients = {'192.0.2.10': {'last_seen': 0.0}}
      obj.client_active = {'192.0.2.10': True}
      try:
        obj._clean_clients_thread()
      except EndReplay:
        pass
      assert bool(obj.clients) == (age < 1.0)
      assert obj.client_active['192.0.2.10'] == (age < 1.0)
      cleanup.append({'age': age, 'clients': len(obj.clients), 'active': obj.client_active['192.0.2.10']})
    clock = FakeClock(0.0)
    obj, ns = amap(source, clock)
    lane_cls = source.methods('selfdrive/carrot/amap_navi.py', 'AmapNaviServ', {'_lane_recv_thread'}, ns)
    obj.lane_port = 4213
    obj._bind_udp = lambda *a: None
    obj.make_broadcast_message = lambda *a: '{}'
    sequence = [(0.0, b'{"resp":"lane","left_lane":1,"right_lane":2}'),
                (2.999, b'{'), (5.998, b'{'), (8.998, TimeoutError())]
    states, sends = [], []
    class FakeSocket:
      def __enter__(self):
        return self
      def __exit__(self, *args):
        pass
      def settimeout(self, timeout):
        assert timeout == 3
      def recvfrom(self, size):
        assert size == 4096
        states.append({'t': clock.now, 'lane_online': obj.lane_online,
                       'left_lane': obj.shared_data.left_lane, 'right_lane': obj.shared_data.right_lane})
        if not sequence:
          raise EndReplay()
        clock.now, payload = sequence.pop(0)
        if isinstance(payload, Exception):
          raise payload
        return payload, ('192.0.2.10', 4213)
      def sendto(self, payload, addr):
        sends.append([payload.decode(), list(addr)])
    ns['socket'] = SimpleNamespace(socket=lambda *a: FakeSocket(), AF_INET=2, SOCK_DGRAM=2, timeout=TimeoutError)
    try:
      lane_cls._lane_recv_thread(obj)
    except EndReplay:
      pass
    assert states[-2]['t'] == 5.998 and states[-2]['lane_online']
    assert states[-1] == {'t': 8.998, 'lane_online': False, 'left_lane': 0, 'right_lane': 0}
    side_ns = {}
    source.selected('selfdrive/controls/lib/desire_helper.py', {'amap_side_flags'}, side_ns)
    fn = side_ns['amap_side_flags']
    digest = hashlib.sha256()
    count = 0
    for left, right, valid in itertools.product(range(64), range(64), (False, True)):
      actual = fn(SimpleNamespace(leftBlind=left, rightBlind=right, lineValid=valid))
      expected = (bool(left & 7), bool(right & 7), valid and bool(left & 8), valid and bool(right & 8))
      assert actual == expected
      digest.update(json.dumps([left, right, valid, actual]).encode())
      count += 1
    assert fn(None) == (False, False, False, False)
    results[label] = {'control_2s_boundary': control, 'client_1s_boundary': cleanup,
                      'lane_socket_timeout_and_invalid_data': states, 'lane_fake_sends': sends,
                      'lane_note': 'fake socket event timing; actual handler sets 3s recv timeout, not a valid-frame age check',
                      'side_bitmap_cases': count, 'side_trace_sha256': digest.hexdigest(),
                      'source_hashes': source.hashes}
  assert results['baseline'] == results['candidate']
  result = {'classification': 'synthetic exact real-method probes; no actual socket/vehicle',
            'equal': True, 'results': results, 'uid': os.getuid(),
            'tool_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
  Path('/work/boundaries.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
  print(json.dumps({'equal': True, 'side_cases_per_side': 8192, 'uid': os.getuid()}))


def main():
  p = argparse.ArgumentParser(description=__doc__)
  p.add_argument('--scratch-root', type=Path)
  p.add_argument('--out', type=Path)
  p.add_argument('--namespace', type=Path)
  p.add_argument('--inside', action='store_true')
  args = p.parse_args()
  if args.inside:
    return inside()
  if args.namespace:
    root = args.namespace.resolve()
    for argv in (['mount', '--make-rprivate', '/'], ['mount', '--bind', '/usr', str(root / 'usr')],
                 ['mount', '-o', 'remount,bind,ro', str(root / 'usr')],
                 ['mount', '-t', 'proc', 'proc', str(root / 'proc')]):
      subprocess.run(argv, check=True)
    os.chroot(root)
    os.chdir('/work/source')
    os.setgroups([])
    os.setgid(65534)
    os.setuid(65534)
    env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/t5', 'LC_ALL': 'C.UTF-8',
           'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1', 'TMPDIR': '/tmp',
           'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'safe.directory', 'GIT_CONFIG_VALUE_0': '/work/source'}
    os.execve('/usr/bin/python3', ['python3', str(Path('/work/source') / OWN / 'probe_timeouts.py'), '--inside'], env)
  root, out = args.scratch_root.resolve(), args.out.resolve()
  out.mkdir(parents=True, exist_ok=False)
  target = root / 'work/source' / OWN / 'probe_timeouts.py'
  shutil.copyfile(__file__, target)
  os.chown(target, 65534, 65534)
  argv = ['unshare', '--mount', '--net', '--pid', '--fork', 'python3', str(target), '--namespace', str(root)]
  proc = subprocess.run(argv, capture_output=True, text=True)
  (out / 'command.json').write_text(json.dumps({'argv': argv, 'exit_code': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr}, ensure_ascii=False, indent=2) + '\n')
  if (root / 'work/boundaries.json').exists():
    shutil.copyfile(root / 'work/boundaries.json', out / 'boundaries.json')
  print(json.dumps({'exit_code': proc.returncode, 'output': str(out)}))
  return proc.returncode


if __name__ == '__main__':
  raise SystemExit(main())
