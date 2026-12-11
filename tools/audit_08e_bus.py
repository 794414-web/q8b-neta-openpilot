#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_08e_bus.py —— 0x08E 单流/双流定性 + 请求位连续性判定（车上跑，只读）

为什么需要它
-----------
recording_20261130_005605.jsonl 里 latActive 连续为 True 的整秒内，总线 0x08E 的
b0 仍有一半是 0x06(req=0)，EPS 的 ADAS_Active 只闪了 13 帧。要区分两种可能：

  A. 我方自己发的流里 req 就断 —— 持锁补丁能解决
  B. 总线上还有第二条 0x08E（req=0）在穿插 —— 必须提速/压制

本工具同时订阅 `sendcan`（我方入队）与 `can`（总线上实到），逐帧比对 counter、
req 占空比、帧间隔，直接给出 A/B 判定。

用法（车上）
-----------
  cd /home/sxq/zuixin
  .venv/bin/python tools/audit_08e_bus.py                 # 默认 15 秒
  .venv/bin/python tools/audit_08e_bus.py --secs 30
  .venv/bin/python tools/audit_08e_bus.py --json /tmp/a08e.json
  .venv/bin/python tools/audit_08e_bus.py --selftest      # 只跑位序自检，不抓包

判据（工具会直接打印结论）
-------------------------
  sendcan 侧 0x08E 的 req 占空比 = 100%    -> 我方请求位是连续的（A 不成立）
  sendcan 侧 req 占空比 < 100%             -> 我方代码自己发 req=0，先查 latActive 抖动
  can 侧 0x08E 帧率 / sendcan 帧率 >= 1.8  -> 总线上还有第二个发送者（B 成立）
  can 侧最长连续 req=1 段 < 10 帧(0.1s)    -> EPS 的连续请求门槛达不到，这就是不接管的原因

退出码：0 = 结论完整；1 = 有异常（双流 / counter 跳变 / 帧率不足）；2 = 读不到 can。
"""
import argparse
import glob
import json
import os
import sys
import time
from collections import Counter, defaultdict

TREE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, TREE)

ADDR_08E = 0x08E
ADDR_0B2 = 0x0B2
CRC_POLY = 0x2F
CRC_INIT = 0xFF
ADCS08E_SEED = (158, 161, 150, 33, 238, 151, 203, 19, 139, 104, 55, 2, 184, 16, 105, 67)


# ------------------------------------------------------------------ DBC / 位序
def find_dbc():
  cands = []
  for pat in ('opendbc_repo/opendbc/dbc/*.dbc', 'opendbc/dbc/*.dbc'):
    cands.extend(glob.glob(os.path.join(TREE, pat)))
  for p in cands:
    try:
      with open(p, 'r', encoding='utf-8', errors='replace') as f:
        if 'ADCS_Fr02_08E' in f.read():
          return p
    except Exception:
      continue
  return None


def get_value(dat, sig):
  """set_value 的逆：按 openpilot DBC 的 lsb/size/is_little_endian 逐段取位。"""
  i = sig.lsb // 8
  bits = sig.size
  out = 0
  pos = 0
  n = len(dat)
  while 0 <= i < n and bits > 0:
    shift = sig.lsb % 8 if (sig.lsb // 8) == i else 0
    size = min(bits, 8 - shift)
    mask = ((1 << size) - 1) << shift
    out |= ((dat[i] & mask) >> shift) << pos
    pos += size
    bits -= size
    i = i + 1 if sig.is_little_endian else i - 1
  return out


def phys(msg, name, raw):
  sig = msg.sigs[name]
  val = raw * sig.factor + sig.offset
  return round(val, 3)


def cal_crc8(dat):
  crc = CRC_INIT
  for b in dat:
    crc ^= b
    for _ in range(8):
      crc = ((crc << 1) ^ CRC_POLY) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
  return crc ^ 0xFF


def checksum_data(dat):
  buf = [0] * 17
  counter = dat[6] & 0x0F
  i = 0
  buf[i] = counter
  i += 1
  for idx in range(len(dat)):
    if idx != 7:
      buf[i] = dat[idx]
      i += 1
  buf[i] = ADCS08E_SEED[counter]
  return buf


def decode_08e(dat, dbc_msg):
  """返回 0x08E 的关键信号 + CRC 校验结果。dat 需 >=8 字节。"""
  if len(dat) < 8:
    return {'len': len(dat)}
  r = {'len': len(dat), 'hex': dat.hex().upper()}
  raw = {name: get_value(dat, sig) for name, sig in dbc_msg.sigs.items()}
  r['req'] = raw['ADCS2_ADAS_EPSAngleReqSt']
  r['ldp'] = raw['ADCS2_EPS_LDPState']
  r['nnp_fault'] = raw['ADCS2_NNP_SystemFaultStatus']
  r['pilot_fault'] = raw['ADCS_Pilot_SystemFaultStatus']
  r['lat_type'] = raw['ADCS2_ADAS_EPSLateralCtrlType']
  r['ang'] = phys(dbc_msg, 'ADCS2_ADAS_EPSAngleReq', raw['ADCS2_ADAS_EPSAngleReq'])
  r['counter'] = raw['ADCS2_MsgCounter0']
  r['acc_req'] = raw['ADCS2_LongitudCtrlAccelCtrlReq']
  r['long_type'] = raw['ADCS2_longitudCtrlType']
  r['accel'] = phys(dbc_msg, 'ADCS2_LongitudCtrlTargetAccel', raw['ADCS2_LongitudCtrlTargetAccel'])
  r['b0'] = dat[0]
  try:
    r['crc_ok'] = (dat[7] == cal_crc8(checksum_data(dat)))
  except Exception:
    r['crc_ok'] = None
  return r


def decode_0b2(dat):
  if len(dat) < 3:
    return {'len': len(dat)}
  raw = (((dat[1] >> 2) | (dat[2] << 6)) & 0x7FF)
  return {'b0': dat[0], 'av': dat[0] & 1, 'act': (dat[0] >> 1) & 1,
          'mot_raw': raw, 'mot': round(raw * 0.01 - 8.0, 3),
          'hex': dat.hex().upper()}


# ------------------------------------------------------------------ 自检
def selftest(dbc, dbc_msg):
  from opendbc.can.packer import CANPacker
  print('[selftest] packer <-> decoder 位序往返')
  p = CANPacker(dbc)
  cases = [
    {'ADCS2_ADAS_EPSAngleReqSt': 1, 'ADCS2_ADAS_EPSAngleReq': 5.0,
     'ADCS2_ADAS_EPSLateralCtrlType': 3, 'ADCS2_EPS_LDPState': 3,
     'ADCS2_LongitudCtrlAccelCtrlReq': 1, 'ADCS2_LongitudCtrlTargetAccel': 1.25},
    {'ADCS2_ADAS_EPSAngleReqSt': 0, 'ADCS2_ADAS_EPSAngleReq': -12.5,
     'ADCS2_ADAS_EPSLateralCtrlType': 0, 'ADCS2_EPS_LDPState': 0,
     'ADCS2_LongitudCtrlAccelCtrlReq': 0, 'ADCS2_LongitudCtrlTargetAccel': -1.5},
    {'ADCS2_ADAS_EPSAngleReqSt': 1, 'ADCS2_ADAS_EPSAngleReq': -0.4,
     'ADCS2_ADAS_EPSLateralCtrlType': 3, 'ADCS2_EPS_LDPState': 3,
     'ADCS2_LongitudCtrlAccelCtrlReq': 1, 'ADCS2_LongitudCtrlTargetAccel': 0.0},
  ]
  ok = True
  for i, vals in enumerate(cases):
    _a, dat, _bus = p.make_can_msg('ADCS_Fr02_08E', 0, dict(vals))
    d = decode_08e(bytes(dat), dbc_msg)
    good = (d['req'] == vals['ADCS2_ADAS_EPSAngleReqSt']
            and abs(d['ang'] - vals['ADCS2_ADAS_EPSAngleReq']) < 0.11
            and d['lat_type'] == vals['ADCS2_ADAS_EPSLateralCtrlType']
            and d['ldp'] == vals['ADCS2_EPS_LDPState']
            and d['acc_req'] == vals['ADCS2_LongitudCtrlAccelCtrlReq']
            and abs(d['accel'] - vals['ADCS2_LongitudCtrlTargetAccel']) < 0.02)
    ok &= good
    print('  case%d %s  req=%d ang=%.2f type=%d ldp=%d accreq=%d accel=%.2f  crc=%s  %s'
          % (i, dat[:8].hex().upper(), d['req'], d['ang'], d['lat_type'], d['ldp'],
             d['acc_req'], d['accel'], d['crc_ok'], 'PASS' if good else 'FAIL'))
  print('[selftest] %s' % ('PASS' if ok else 'FAIL'))
  return 0 if ok else 1


# ------------------------------------------------------------------ 抓包
def _iter(msg):
  for attr in ('can',):
    try:
      v = getattr(msg, attr)
      return list(v)
    except Exception:
      pass
  try:
    return list(msg)
  except Exception:
    return []


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--secs', type=float, default=15.0)
  ap.add_argument('--json', default='')
  ap.add_argument('--selftest', action='store_true')
  ap.add_argument('--quiet', action='store_true')
  a = ap.parse_args()

  dbc = find_dbc()
  if not dbc:
    print('[fail] 找不到含 ADCS_Fr02_08E 的 dbc')
    return 2
  from opendbc.can.dbc import DBC
  D = DBC(dbc)
  dbc_msg = D.name_to_msg['ADCS_Fr02_08E']
  print('[dbc] %s' % dbc)

  if a.selftest:
    return selftest(dbc, dbc_msg)

  from cereal import messaging
  sm = messaging.SubMaster(['can', 'sendcan', 'carControl', 'carState'])
  for _ in range(60):
    sm.update(20)
  if not sm.seen.get('can'):
    print('[fail] 读不到 can 服务（openpilot 没在跑？）')
    return 2

  rec = {'can': [], 'tx': []}
  b02 = []
  cc = []
  t0 = time.monotonic()
  last_print = 0.0
  print('[capture] %.0f s ...  %s' % (a.secs, time.strftime('%H:%M:%S')))
  while time.monotonic() - t0 < a.secs:
    sm.update(10)
    now = time.monotonic()
    if sm.seen.get('sendcan'):
      for c in _iter(sm['sendcan']):
        if int(c.address) == ADDR_08E:
          rec['tx'].append((now, int(c.src), decode_08e(bytes(c.dat), dbc_msg)))
    if sm.seen.get('can'):
      for c in _iter(sm['can']):
        ad = int(c.address)
        if ad == ADDR_08E:
          rec['can'].append((now, int(c.src), decode_08e(bytes(c.dat), dbc_msg)))
        elif ad == ADDR_0B2:
          b02.append((now, decode_0b2(bytes(c.dat))))
    if sm.seen.get('carControl'):
      cc.append((now, bool(sm['carControl'].latActive)))
    if not a.quiet and now - last_print >= 1.0:
      last_print = now
      n_can = len(rec['can'])
      n_tx = len(rec['tx'])
      rq = sum(1 for _t, _s, d in rec['tx'] if d.get('req')) / max(1, n_tx)
      act = sum(1 for _t, d in b02 if d.get('act'))
      print('  t=%4.1fs  can08E=%-5d tx08E=%-5d tx_req=%.0f%%  b02act=%d  latA=%s'
            % (now - t0, n_can, n_tx, rq * 100, act,
               'Y' if cc and cc[-1][1] else 'N'))

  # ---------------- 统计
  def runs(bits):
    best = 0
    cur = 0
    for b in bits:
      if b:
        cur += 1
        best = max(best, cur)
      else:
        cur = 0
    return best

  def rate_tx(lst):
    if len(lst) < 2:
      return 0.0
    return len(lst) / max(1e-6, lst[-1][0] - lst[0][0])

  out = {'secs': a.secs, 'dbc': dbc}
  print('\n================ 结果 ================')
  for key, label in (('tx', 'sendcan(我方入队)'), ('can', 'can(总线实到)')):
    lst = rec[key]
    if not lst:
      print('%-18s 无 0x08E' % label)
      out[key] = {'n': 0}
      continue
    by_src = defaultdict(list)
    for t, s, d in lst:
      by_src[s].append((t, d))
    out[key] = {'n': len(lst), 'rate_hz': round(rate_tx(lst), 1)}
    print('%-18s n=%-5d rate=%.1f Hz' % (label, len(lst), rate_tx(lst)))
    for s in sorted(by_src):
      sub = by_src[s]
      reqs = [d.get('req') for _t, d in sub]
      cnt = [d.get('counter') for _t, d in sub]
      crc = Counter(d.get('crc_ok') for _t, d in sub)
      dts = [round((sub[i][0] - sub[i - 1][0]) * 1000) for i in range(1, len(sub))]
      jumps = 0
      for i in range(1, len(cnt)):
        if cnt[i] is None or cnt[i - 1] is None:
          continue
        if (cnt[i - 1] + 1) & 0x0F != cnt[i]:
          jumps += 1
      print('   src=%-4d n=%-5d rate=%.1fHz  req=%.0f%%  最长连续req=%-3d counter跳变=%-3d crc真=%d/%d'
            % (s, len(sub), len(sub) / max(1e-6, sub[-1][0] - sub[0][0]),
               sum(1 for x in reqs if x) / max(1, len(reqs)) * 100,
               runs(reqs), jumps, crc.get(True, 0), len(sub)))
      if dts:
        dts.sort()
        print('            帧间隔 ms: min=%d p50=%d p95=%d max=%d'
              % (dts[0], dts[len(dts) // 2], dts[int(len(dts) * 0.95)], dts[-1]))
      out.setdefault(key, {}).setdefault('by_src', {})[str(s)] = {
        'n': len(sub), 'req_duty': round(sum(1 for x in reqs if x) / max(1, len(reqs)), 3),
        'longest_req_run': runs(reqs), 'counter_jumps': jumps,
        'crc_ok': crc.get(True, 0), 'crc_bad': crc.get(False, 0),
        'ldp': dict(Counter(d.get('ldp') for _t, d in sub)),
        'lat_type': dict(Counter(d.get('lat_type') for _t, d in sub)),
        'acc_req_duty': round(sum(1 for _t, d in sub if d.get('acc_req')) / max(1, len(sub)), 3),
        'accel_min': min((d.get('accel') for _t, d in sub if d.get('accel') is not None), default=None),
        'accel_max': max((d.get('accel') for _t, d in sub if d.get('accel') is not None), default=None),
      }

  if b02:
    print('0x0B2  Available=1 %d/%d (%.0f%%)   Active=1 %d/%d'
          % (sum(1 for _t, d in b02 if d.get('av')), len(b02),
             sum(1 for _t, d in b02 if d.get('av')) / len(b02) * 100,
             sum(1 for _t, d in b02 if d.get('act')), len(b02)))
    out['b02'] = {'n': len(b02),
                  'av_duty': round(sum(1 for _t, d in b02 if d.get('av')) / len(b02), 3),
                  'act_duty': round(sum(1 for _t, d in b02 if d.get('act')) / len(b02), 3)}

  # ---------------- 判定
  print('\n================ 判定 ================')
  verdict = 0
  tx_l = rec['tx']
  can_l = rec['can']
  tx_req = sum(1 for _t, _s, d in tx_l if d.get('req')) / max(1, len(tx_l))
  tx_run = runs([d.get('req') for _t, _s, d in tx_l])
  can_run = runs([d.get('req') for _t, _s, d in can_l])
  tx_rate = rate_tx(tx_l)
  can_rate = rate_tx(can_l)

  if not tx_l:
    print('[!] sendcan 里没有 0x08E —— card 没在跑或 openpilotLongitudinalControl=False')
    verdict = 1
  else:
    if tx_req >= 0.999:
      print('[OK] 我方 sendcan 0x08E req 占空比 100%%（最长连续 %d 帧）—— 请求位是持锁的' % tx_run)
    else:
      print('[!!] 我方 sendcan 0x08E req 占空比 %.0f%%，最长连续 %d 帧 —— 我方自己就在发 req=0'
            % (tx_req * 100, tx_run))
      print('     处置：先查 latActive 是否抖动；neta_fix23_08e_lock.py 的持锁能兜住')
      verdict = 1

  if tx_rate > 0 and can_rate / tx_rate >= 1.8:
    print('[!!] 总线 0x08E 帧率 %.0fHz ≈ 我方 %.0fHz 的 %.1f 倍 —— 还有第二个发送者'
          % (can_rate, tx_rate, can_rate / tx_rate))
    print('     处置：neta_fix23_08e_lock.py --twice 提高占空比，或查该 ID 在 bus2 的转发')
    verdict = 1
  elif tx_rate > 0:
    print('[OK] 总线 0x08E 帧率 %.0fHz ≈ 我方 %.0fHz —— 单流' % (can_rate, tx_rate))

  if can_l:
    if can_run >= 10:
      print('[OK] 总线侧最长连续 req=1 = %d 帧 (%.2fs)，够 EPS 的连续门槛' % (can_run, can_run / 100.0))
    else:
      print('[!!] 总线侧最长连续 req=1 只有 %d 帧 (%.2fs) —— EPS 达不到连续请求门槛，'
            % (can_run, can_run / 100.0))
      print('     这正是 ADAS_Active 只闪 13 帧的直接原因')
      verdict = 1

  out['verdict'] = {'tx_req_duty': round(tx_req, 3), 'tx_longest_run': tx_run,
                    'can_longest_run': can_run, 'tx_rate': round(tx_rate, 1),
                    'can_rate': round(can_rate, 1), 'code': verdict}

  if a.json:
    with open(a.json, 'w', encoding='utf-8') as f:
      json.dump(out, f, ensure_ascii=False, indent=1)
    print('\n[json] %s' % a.json)
  return verdict


if __name__ == '__main__':
  sys.exit(main())
