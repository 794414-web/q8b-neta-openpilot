#!/usr/bin/env python3
"""Fake-clock W1/W2 schedule replay plus non-network queue lifecycle witnesses."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import queue
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runtime_harness import AMAP, BASELINE, FakeClock, Source, amap, radar, sha256


class EndReplay(BaseException):
  pass


def lifecycle(source):
  obj, ns = amap(source)
  events = [(b'[]', (f'192.0.2.{index}', 4210)) for index in range(1, 65)]
  created = []
  class FakeSocket:
    def __enter__(self):
      return self
    def __exit__(self, *args):
      pass
    def settimeout(self, value):
      assert value == 10
    def recvfrom(self, size):
      assert size == 4096
      if not events:
        raise EndReplay()
      return events.pop(0)
  class FakeThread:
    def __init__(self, **kwargs):
      created.append(kwargs)
    def start(self):
      pass
  ns['socket'] = SimpleNamespace(socket=lambda *a: FakeSocket(), AF_INET=2, SOCK_DGRAM=2, timeout=TimeoutError)
  ns['threading'] = SimpleNamespace(Thread=FakeThread)
  obj._bind_udp = lambda *a: None
  try:
    obj._udp_recv_thread()
  except EndReplay:
    pass
  for ip, q in obj.client_queues.items():
    while not q.empty():
      obj._process_single_packet(*q.get_nowait())
  # _clean_clients_thread only marks IPs represented in clients. Malformed
  # packets never registered there, so their workers are never made inactive.
  ns['time'] = SimpleNamespace(time=lambda: 10000.0, sleep=lambda *_: (_ for _ in ()).throw(EndReplay()))
  try:
    obj._clean_clients_thread()
  except EndReplay:
    pass
  result = {'classification': 'actual receive/parse/cleanup bodies, fake socket/thread scheduler',
            'received': 64, 'fake_worker_starts': len(created), 'queues_after_bad_packets_and_cleanup': len(obj.client_queues),
            'active_flags_after_cleanup': sum(obj.client_active.values()),
            'queue_maxsizes': sorted({q.maxsize for q in obj.client_queues.values()}),
            'accepted_sensor_clients': len(obj.clients),
            'risk': 'invalid first packet leaves active worker/queue with no clients entry; growth with new IPs is unbounded',
            'new_overflow_or_replay_policy': False}
  # A slow consumer example preserves all command FIFO entries; no artificial
  # maxsize/drop test substitutes a new protocol. Count is bounded by this test.
  q = queue.Queue()
  for i in range(100000):
    q.put(i)
  result['slow_consumer'] = {'offered': 100000, 'queued': q.qsize(), 'maxsize': q.maxsize,
                             'fifo_checksum': sum(q.get_nowait() for _ in range(100000))}
  return result


def replay(source, inputs, raw_path):
  summaries = []
  with gzip.open(raw_path, 'wt', encoding='utf-8') as raw:
    for count in inputs['schedule']['client_counts']:
      clock = FakeClock(100.0)
      obj, ns = amap(source, clock)
      ns['print'] = lambda *a, **kw: None
      bs, _ = radar(source, clock)
      points = [[SimpleNamespace(**point) for point in frame] for frame in inputs['points']]
      digest = hashlib.sha256()
      counts = {'ticks': 0, 'command_packets': 0, 'heartbeat_packets': 0, 'published': 0, 'radar_updates': 0, 'dropped': 0}
      for event in inputs['events']:
        clock.now = 100.0 + event['t_ms'] / 1000.0
        ip = f"192.0.2.{10 + (event['t_ms'] // 50) % count}"
        entry = {'clients': count, 't_ms': event['t_ms'], 'source': ip}
        if event['cmd'] is not None:
          obj._update_command(inputs['commands'][event['cmd']], ip)
          counts['command_packets'] += 1
        if event['heartbeat']:
          obj._update_command({'resp': 'heartbeat', 'index': event['t_ms']}, ip)
          counts['heartbeat_packets'] += 1
        entry['command_state'] = [obj.shared_data.cmd_index, obj.shared_data.remote_cmd, obj.shared_data.remote_arg]
        if event['publish']:
          # Serialize once per fake publication, exactly as the real service
          # already caches per frame. Fanout is a fake sink, not UDP traffic.
          entry['app_json'] = obj.make_navi_message()
          counts['published'] += 1
        if event['radar']:
          frame = points[(event['t_ms'] // 200) % len(points)]
          entry['radar'] = [bs._detect_side(frame, side) for side in ('left', 'right')]
          counts['radar_updates'] += 1
        counts['ticks'] += 1
        line = json.dumps(entry, ensure_ascii=False, separators=(',', ':')) + '\n'
        digest.update(line.encode())
        raw.write(line)
      summaries.append({'clients': count, 'counts': counts, 'trace_sha256': digest.hexdigest()})
  return summaries


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument('--baseline', action='store_true')
  args = parser.parse_args()
  root = HERE.parents[1]
  source = Source(root, BASELINE if args.baseline else None)
  inputs_path = HERE / 'fixtures/runtime-inputs.json'
  inputs = json.loads(inputs_path.read_text(encoding='utf-8'))
  label = 'baseline' if args.baseline else 'candidate'
  out = HERE / f'evidence/load-{label}.json'
  if args.baseline and out.exists():
    raise SystemExit('baseline witness exists; never overwrite')
  raw_path = HERE / f'evidence/load-{label}-trace.jsonl.gz'
  out.parent.mkdir(parents=True, exist_ok=True)
  result = {'baseline_ref': BASELINE, 'classification': 'synthetic fake-clock actual-function replay; no network/production params',
            'input_sha256': sha256(inputs_path.read_bytes()), 'load': replay(source, inputs, raw_path),
            'lifecycle': lifecycle(source), 'source_hashes': source.hashes,
            'raw_trace': {'path': raw_path.relative_to(root).as_posix(), 'sha256': sha256(raw_path.read_bytes())}}
  if not args.baseline:
    old = json.loads((HERE / 'evidence/load-baseline.json').read_text(encoding='utf-8'))
    result['baseline_equal'] = result['load'] == old['load'] and result['lifecycle'] == old['lifecycle']
    if not result['baseline_equal']:
      raise AssertionError('fixed schedule/lifecycle behavior changed')
  out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
  print(json.dumps({'output': str(out), 'traces': sum(c['counts']['ticks'] for c in result['load']),
                    'baseline_equal': result.get('baseline_equal'), 'lifecycle': result['lifecycle']}, ensure_ascii=False))


if __name__ == '__main__':
  main()
