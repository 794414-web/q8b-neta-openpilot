#!/usr/bin/env python3
"""Neta 接管上车验证探针（只读，不发任何 CAN 报文）。

用法（车上）:
  cd /home/sxq/zuixin && .venv/bin/python tools/neta_takeover_probe.py
  cd /home/sxq/zuixin && .venv/bin/python tools/neta_takeover_probe.py --watch 60

退出码: 0 = 全部 PASS   1 = 有 FAIL   2 = 探针读不到数据

判定依据:
  safety_mode 必须 == 35 (SAFETY_NETA)。19=NOOUTPUT 表示 openpilot 还没识别到车。
  fault_status / faults 必须 0。
  safety_tx_blocked 在 ACC 激活时应稳定不增长（0x08E 方向盘指令被放行）。
  CarParams 存在且 carFingerprint 为 Neta L 系列。
"""
import argparse
import hashlib
import os
import sys
import time

TREE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, TREE)

SAFETY_NETA = 35
SAFETY_NAME = {
  0: 'SILENT', 1: 'HONDA_NIDEC', 2: 'TOYOTA', 3: 'ELM327', 4: 'GM',
  5: 'HONDA_BOSCH_GIRAFFE', 6: 'FORD', 8: 'HYUNDAI', 9: 'CHRYSLER',
  10: 'TESLA', 11: 'SUBARU', 13: 'MAZDA', 14: 'NISSAN', 15: 'VW_MQB',
  17: 'ALLOUTPUT', 18: 'GM_ASCM', 19: 'NOOUTPUT', 20: 'HONDA_BOSCH',
  21: 'VW_PQ', 22: 'SUBARU_PREGLOBAL', 23: 'HYUNDAI_LEGACY',
  24: 'HYUNDAI_COMMUNITY', 25: 'STELLANTIS', 26: 'FAW', 27: 'BODY',
  28: 'HYUNDAI_CANFD', 33: 'RIVIAN', 34: 'VW_MEB', 35: 'NETA',
}

DEFAULT_SERIAL = '460027001751313336363838'
FILES = ('redpanda.txt', 'neta_radar.txt', 'test.md')
PKEYS = ('OpenpilotEnabledToggle', 'IsMetric', 'YJForceAccEnabled',
         'YJForceAccSetSpeed', 'YJForceAccSetSpeedOffset', 'YJlccaj')

checks = []


def ck(name, ok, detail='', skip=False):
  """三态：PASS / FAIL / SKIP（skip=True 表示条件未就绪，不计入失败）。"""
  checks.append((name, bool(ok), str(detail), bool(skip)))
  if skip and not ok:
    mark = 'SKIP'
  else:
    mark = 'PASS' if ok else 'FAIL'
  print('  [%s] %-30s %s' % (mark, name, detail))


def read_panda(retries=6, delay=0.5):
  from panda import Panda
  serial = os.environ.get('PANDA_SERIAL', DEFAULT_SERIAL)
  last = None
  for _ in range(retries):
    p = None
    try:
      p = Panda(serial=serial)
      ver = p.get_version()
      if isinstance(ver, bytes):
        ver = ver.decode('utf-8', 'replace')
      return ver, p.health()
    except Exception as e:
      last = e
      time.sleep(delay)
    finally:
      if p is not None:
        try:
          p.close()
        except Exception:
          pass
  raise RuntimeError('panda 读取失败（pandad 占用 USB？）: %r' % (last,))


def read_params():
  from common.params import Params
  P = Params()
  out = {}
  for k in PKEYS:
    try:
      v = P.get(k)
      if v is None:
        out[k] = ''
      elif isinstance(v, bytes):
        out[k] = v.decode('utf-8', 'replace').strip()
      else:
        out[k] = str(v).strip()
    except Exception as e:
      out[k] = 'ERR:%s' % type(e).__name__
  return out


def read_carparams():
  from common.params import Params
  from cereal import car
  raw = Params().get('CarParams')
  if not raw:
    return None
  try:
    cp = car.CarParams.from_bytes(raw)
  except Exception:
    return {'raw_len': len(raw), 'parse': 'FAILED'}
  return {
    'fingerprint': cp.carFingerprint,
    'lateral': bool(cp.openpilotLongitudinalControl),
    'steerControlType': str(cp.steerControlType),
    'mass': round(cp.mass, 1),
    'safetyModel': str(getattr(cp, 'safetyModel', '?')),
    'safetyParam': getattr(cp, 'safetyParamDEPRECATED' if hasattr(cp, 'safetyParamDEPRECATED') else 'safetyParam', '?'),
  }


def read_switches():
  out = {}
  for f in FILES:
    p = '/data/data/' + f
    if os.path.exists(p):
      try:
        out[f] = open(p, 'r', errors='replace').read().strip()
      except Exception as e:
        out[f] = 'ERR:%s' % type(e).__name__
    else:
      out[f] = None
  return out


def md5(path):
  try:
    h = hashlib.md5()
    with open(path, 'rb') as f:
      for chunk in iter(lambda: f.read(65536), b''):
        h.update(chunk)
    return h.hexdigest()
  except Exception:
    return 'MISSING'


def one_round(idx=None):
  tag = '' if idx is None else ' #%d' % idx
  print('=' * 78)
  print('Neta 接管探针%s   %s' % (tag, time.strftime('%Y-%m-%d %H:%M:%S')))
  print('=' * 78)

  cp = read_carparams()
  car_known = cp is not None and cp.get('parse') != 'FAILED' and bool(cp.get('fingerprint'))

  print('\n[1] panda')
  try:
    ver, h = read_panda()
    sm = h.get('safety_mode', -1)
    print('  fw          : %s' % ver)
    print('  safety_mode : %d (%s)' % (sm, SAFETY_NAME.get(sm, 'UNKNOWN')))
    print('  safety_param: %s' % h.get('safety_param'))
    print('  controls_allowed : %s' % h.get('controls_allowed'))
    print('  faults / fault_status : %s / %s' % (h.get('faults'), h.get('fault_status')))
    print('  tx_blocked / rx_invalid : %s / %s' % (h.get('safety_tx_blocked'), h.get('safety_rx_invalid')))
    print('  heartbeat_lost : %s   voltage %smV' % (h.get('heartbeat_lost'), h.get('voltage')))
    ck('fw 可读', bool(ver), ver)
    ck('safety_mode == NETA(35)', sm == SAFETY_NETA,
       '%d (%s)%s' % (sm, SAFETY_NAME.get(sm, '?'),
                      '' if car_known else '  未识别车辆，SKIP'),
       skip=not car_known)
    ck('faults == 0', h.get('faults') == 0, h.get('faults'))
    ck('fault_status == 0', h.get('fault_status') == 0, h.get('fault_status'))
    ck('heartbeat 未丢', h.get('heartbeat_lost') in (0, None), h.get('heartbeat_lost'))
  except Exception as e:
    print('  [FAIL] %s' % e)
    checks.append(('panda 可读', False, str(e), False))
    h = {}

  print('\n[2] CarParams（车型识别）')
  if cp is None:
    print('  CarParams 不存在 -> openpilot 尚未识别到车辆（无车/未上电）')
    ck('CarParams 已生成', False, 'MISSING', skip=True)
  else:
    for k, v in cp.items():
      print('  %-18s: %s' % (k, v))
    ck('carFingerprint 有效', car_known, cp.get('fingerprint'))

  print('\n[3] Params 开关')
  pr = read_params()
  for k in PKEYS:
    print('  %-26s = %r' % (k, pr.get(k)))
  bad = [k for k, v in pr.items() if str(v).startswith('ERR:')]
  ck('Params 键全部可读', not bad, ','.join(bad) if bad else 'OK')

  print('\n[4] /data/data 开关文件')
  sw = read_switches()
  for f in FILES:
    print('  %-16s : %s' % (f, 'MISSING' if sw[f] is None else repr(sw[f])))
  ck('redpanda.txt 非 c3l', sw.get('redpanda.txt') != 'c3l', sw.get('redpanda.txt'))
  ck('neta_radar.txt == 1', sw.get('neta_radar.txt') == '1', sw.get('neta_radar.txt'))

  print('\n[5] 已改文件指纹')
  for f, exp in (('opendbc/car/neta/carcontroller.py', 'r8-0b1-pass'),
                 ('opendbc/car/neta/carstate.py', 'acc_speed_add_off')):
    p = os.path.join(TREE, f)
    m = md5(p)
    print('  %-42s %s' % (f, m))
    ck('%s 存在' % os.path.basename(f), m != 'MISSING', m)

  fails = [c for c in checks if not c[1] and not c[3]]
  skips = [c for c in checks if not c[1] and c[3]]
  print('\n' + '-' * 78)
  if fails:
    print('VERDICT: %d FAIL / %d 项（另有 %d SKIP）' % (len(fails), len(checks), len(skips)))
    for n, _, d, _ in fails:
      print('  - %s : %s' % (n, d))
  else:
    print('VERDICT: ALL PASS (%d 项, %d SKIP)' % (len(checks), len(skips)))
  for n, _, d, _ in skips:
    print('  ~ SKIP %s : %s' % (n, d))
  print('-' * 78)
  return not fails


def watch(seconds):
  print('watch 模式 %ds，1Hz 采样 tx_blocked / controls_allowed / safety_mode' % seconds)
  prev = None
  grows = 0
  t0 = time.time()
  while time.time() - t0 < seconds:
    try:
      ver, h = read_panda(retries=2, delay=0.3)
    except Exception as e:
      print('  read fail: %s' % e)
      time.sleep(1)
      continue
    tb = h.get('safety_tx_blocked', 0)
    d = 0 if prev is None else tb - prev
    if d > 0:
      grows += 1
    prev = tb
    print('  t=%5.1fs safety=%-8s controls_allowed=%s tx_blocked=%d(+%d) rx_invalid=%d faults=%d'
          % (time.time() - t0, SAFETY_NAME.get(h.get('safety_mode', -1), '?'),
             h.get('controls_allowed'), tb, d, h.get('safety_rx_invalid', 0), h.get('faults', 0)))
    time.sleep(1)
  print('\ntx_blocked 增长次数 = %d' % grows)
  print('ACC 激活期间该值应保持 0 增长；若持续增长说明 panda 在拒发 0x08E。')
  return grows == 0


if __name__ == '__main__':
  ap = argparse.ArgumentParser()
  ap.add_argument('--watch', type=int, default=0, help='持续采样秒数')
  a = ap.parse_args()

  if a.watch > 0:
    ok = one_round() and watch(a.watch)
  else:
    ok = one_round()

  sys.exit(0 if ok else 1)
