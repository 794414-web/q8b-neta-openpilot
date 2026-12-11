#!/usr/bin/env python3
"""实车验证 0x08E 横向链路：fwd 隔离是否干净 + EPS 是否真的接受并出力。

## 四条判据

### A. fwd 隔离（不需要开车，静止就能测）
    ratio = can[0x08E].src==128 帧率 / sendcan[0x08E] 帧率

      panda 在 bus0 上的 TX 回环（src=128）只应该等于 openpilot 自己的发送量。
      若原车域控的 0x08E 被 fwd_hook 从 bus2 桥进 bus0，回环里会多出一份，
      ratio 变成 ~2.0。刷 patch_safety_fwd.py 前后对比：
        mode 0（不屏蔽）: 2.0 ~ 2.2
        mode 1（屏蔽 2->0）: 1.0    <- 目标

### B. EPS 接受（需要 latActive）
    latActive=True 的帧里，0x0B2 的 ADAS_Active 位为 1 的比例

      0x0B2 由 EPS 自己发在 bus0（src=0），它的 Active 位是 EPS 的反馈：
      "我承认现在有 ADAS 在控我"。一直为 0 说明请求没被接受。
      DBC 写的是 Motorola（bit0 = byte0 bit7），仓库里 dxs.py 用的是
      Little-endian（bit0 = byte0 bit0），两者都算并分别给出，用实车数据裁决。

### C. EPS 出力
    latActive=True 时 0x0B2 的 EPS2_MotCntrl 非零帧率

      EPS 真在给力矩才有非零值。park 下实测 -7.76Nm 属零位偏置，
      所以同时给出 |mot| > 0.2 的占比（排除零位噪声）。

### D. 请求保持
    latActive=True 时 sendcan 0x08E 的 req 位（b0.bit0）为 1 的比例

      期望 > 0.95。若在 0.5 附近，说明 openpilot 自己在两帧之间掉请求。

## 用法

    .venv/bin/python tools/verify_08e_onroad.py                # 跑 30 秒
    .venv/bin/python tools/verify_08e_onroad.py --secs 60
    .venv/bin/python tools/verify_08e_onroad.py --json /tmp/v08e.json

退出码：0 全通过 / 1 有判据失败 / 2 拿不到数据（车没起、服务没跑）
"""
import argparse
import json
import sys
import time


A_08E = 0x08E
A_0B2 = 0x0B2


def dec_08e_b0(d):
  """0x08E b0：bit0 = ADAS_EPSAngleReqSt（Intel，实测与 packer 一致）。"""
  return d[0] & 1


def dec_0b2(d):
  """0x0B2 两种位序都给，让实车数据裁决。"""
  # DBC 声明：EPS2_ADAS_Available 0|1@0+  EPS2_ADAS_Active 1|1@0+  （Motorola）
  av_be = (d[0] >> 7) & 1
  act_be = (d[0] >> 6) & 1
  # dxs.py 旧读法：ADAS_Available = b0.bit0，ADAS_Active = b0.bit1（Little-endian）
  av_le = d[0] & 1
  act_le = (d[0] >> 1) & 1
  # MotCntrl：bit10 起 11 位，scale 0.01 offset -8（dxs 实测口径）
  mot_raw = ((d[1] >> 2) | (d[2] << 6)) & 0x7FF
  return {
    'av_be': av_be, 'act_be': act_be,
    'av_le': av_le, 'act_le': act_le,
    'mot': round(mot_raw * 0.01 - 8.0, 3),
  }


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--secs', type=float, default=30.0)
  ap.add_argument('--json', default=None)
  args = ap.parse_args()

  try:
    import cereal.messaging as messaging
  except Exception as e:
    print('import cereal.messaging 失败: %r' % (e,))
    return 2

  SRV = ['can', 'sendcan', 'carControl', 'deviceState']
  sm = None
  for kw in ({'ignore_avg_freq': SRV, 'ignore_alive': SRV}, {}):
    try:
      sm = messaging.SubMaster(SRV, **kw)
      break
    except Exception:
      continue
  if sm is None:
    print('SubMaster 构造失败')
    return 2

  # 累加器
  tx_08e = 0                  # sendcan 里 0x08E 总帧
  tx_08e_req1 = 0             # 其中 req=1
  echo_08e = 0                # can 里 src=128 的 0x08E
  ext_08e = 0                 # can 里 src!=128 的 0x08E（原车域控，属正常，不参与 A 判据）
  b02_n = 0
  b02_act_be = 0
  b02_act_le = 0
  b02_mot_nonzero = 0
  b02_mot_sig = 0             # |mot| > 0.2
  lat_n = 0                   # 采样到 carControl 的帧数
  lat_true = 0
  lat_true_tx_n = 0           # latActive=True 期间的 sendcan 0x08E 帧
  lat_true_tx_req1 = 0
  lat_true_b02_n = 0
  lat_true_b02_act_be = 0
  lat_true_b02_act_le = 0
  lat_true_b02_sig = 0
  started = None

  t0 = time.monotonic()
  while time.monotonic() - t0 < args.secs:
    try:
      sm.update(100)
    except ZeroDivisionError:
      time.sleep(0.004)
      continue

    lat = None
    try:
      if sm.updated['carControl'] or sm.valid['carControl']:
        lat = bool(sm['carControl'].latActive)
        if sm.updated['carControl']:
          lat_n += 1
          if lat:
            lat_true += 1
    except Exception:
      lat = None

    try:
      ds = sm['deviceState']
      started = bool(ds.started)
    except Exception:
      pass

    try:
      for f in sm['sendcan']:
        if int(f.address) != A_08E:
          continue
        req = dec_08e_b0(bytes(f.dat))
        tx_08e += 1
        if req:
          tx_08e_req1 += 1
        if lat:
          lat_true_tx_n += 1
          if req:
            lat_true_tx_req1 += 1
    except Exception:
      pass

    try:
      for f in sm['can']:
        a = int(f.address)
        src = int(f.src)
        d = bytes(f.dat)
        if a == A_08E:
          if src == 128:
            echo_08e += 1
          else:
            ext_08e += 1
        elif a == A_0B2 and src == 0:      # 只认 bus0 上 EPS 自己发的
          r = dec_0b2(d)
          b02_n += 1
          b02_act_be += r['act_be']
          b02_act_le += r['act_le']
          if abs(r['mot']) > 1e-9:
            b02_mot_nonzero += 1
          if abs(r['mot']) > 0.2:
            b02_mot_sig += 1
          if lat:
            lat_true_b02_n += 1
            lat_true_b02_act_be += r['act_be']
            lat_true_b02_act_le += r['act_le']
            if abs(r['mot']) > 0.2:
              lat_true_b02_sig += 1
    except Exception:
      pass

  el = max(1e-6, time.monotonic() - t0)

  def pct(a, b):
    return round(100.0 * a / b, 1) if b else None

  # A 判据：回环帧率 vs 发送帧率
  # 两者都是 100Hz 采样窗口里的计数，直接比总量即可
  ratio = round(echo_08e / tx_08e, 2) if tx_08e else None
  if ratio is None:
    judged_a = 'NO_DATA'
  elif ratio <= 1.25:
    judged_a = 'PASS'
  elif ratio >= 1.6:
    judged_a = 'FAIL_BRIDGED'
  else:
    judged_a = 'SUSPECT'

  judged_b_be = pct(lat_true_b02_act_be, lat_true_b02_n)
  judged_b_le = pct(lat_true_b02_act_le, lat_true_b02_n)
  judged_c = pct(lat_true_b02_sig, lat_true_b02_n)
  judged_d = pct(lat_true_tx_req1, lat_true_tx_n)

  out = {
    'secs': round(el, 1),
    'started': started,
    'A_fwd_isolation': {
      'sendcan_08e': tx_08e,
      'can_08e_echo_src128': echo_08e,
      'can_08e_external': ext_08e,
      'ratio_echo_over_tx': ratio,
      'verdict': judged_a,
      'note': 'ratio ~1.0 = 只桥了我们的；~2.0 = 原车 0x08E 也被桥进 bus0',
    },
    'B_eps_accept': {
      'b02_frames_bus0': b02_n,
      'act_be_pct_all': pct(b02_act_be, b02_n),
      'act_le_pct_all': pct(b02_act_le, b02_n),
      'act_be_pct_latActive': judged_b_be,
      'act_le_pct_latActive': judged_b_le,
      'verdict_be': ('PASS' if (judged_b_be or 0) >= 80 else
                     ('FAIL' if judged_b_be is not None else 'NO_LATACTIVE')),
      'verdict_le': ('PASS' if (judged_b_le or 0) >= 80 else
                     ('FAIL' if judged_b_le is not None else 'NO_LATACTIVE')),
      'note': 'DBC 写 Motorola(be)，dxs.py 读 Little-endian(le)；哪个在 latActive 时冲到 100% 哪个对',
    },
    'C_eps_torque': {
      'mot_nonzero_pct_all': pct(b02_mot_nonzero, b02_n),
      'mot_gt_0p2_pct_latActive': judged_c,
      'verdict': ('PASS' if (judged_c or 0) >= 50 else
                  ('FAIL' if judged_c is not None else 'NO_LATACTIVE')),
    },
    'D_req_hold': {
      'tx_req1_pct_all': pct(tx_08e_req1, tx_08e),
      'tx_req1_pct_latActive': judged_d,
      'verdict': ('PASS' if (judged_d or 0) >= 95 else
                  ('FAIL' if judged_d is not None else 'NO_LATACTIVE')),
    },
    'latActive': {'samples': lat_n, 'true_samples': lat_true,
                  'true_pct': pct(lat_true, lat_n)},
  }

  # ---- 人读 ----
  L = []
  L.append('0x08E 横向链路验证  (%.1fs, started=%s)' % (el, started))
  L.append('')
  L.append('A. fwd 隔离  ------------------------------------------------')
  L.append('   sendcan 0x08E            : %d' % tx_08e)
  L.append('   can 0x08E src=128(回环)  : %d' % echo_08e)
  L.append('   can 0x08E 其它 src(原车) : %d' % ext_08e)
  L.append('   ratio 回环/发送          : %s' % ratio)
  L.append('   判定                     : %s' % judged_a)
  if judged_a == 'FAIL_BRIDGED':
    L.append('   >> 原车 0x08E 仍在被 fwd_hook 桥进 bus0，固件没生效或档位不对')
  elif judged_a == 'PASS':
    L.append('   >> bus0 上只有 openpilot 的 0x08E')
  L.append('')
  L.append('B. EPS 接受 ------------------------------------------------')
  L.append('   0x0B2 (bus0, EPS 自发)   : %d 帧' % b02_n)
  L.append('   ADAS_Active 全程   be/le : %s%% / %s%%'
           % (pct(b02_act_be, b02_n), pct(b02_act_le, b02_n)))
  L.append('   ADAS_Active latActive 期 : %s%% (be) / %s%% (le)'
           % (judged_b_be, judged_b_le))
  L.append('   判定                     : be=%s le=%s'
           % (out['B_eps_accept']['verdict_be'], out['B_eps_accept']['verdict_le']))
  L.append('')
  L.append('C. EPS 出力 ------------------------------------------------')
  L.append('   MotCntrl 非零 全程       : %s%%' % pct(b02_mot_nonzero, b02_n))
  L.append('   |MotCntrl|>0.2 latActive : %s%%' % judged_c)
  L.append('   判定                     : %s' % out['C_eps_torque']['verdict'])
  L.append('')
  L.append('D. 请求保持 ------------------------------------------------')
  L.append('   sendcan 0x08E req=1 全程 : %s%%' % pct(tx_08e_req1, tx_08e))
  L.append('   sendcan 0x08E req=1 latActive : %s%%' % judged_d)
  L.append('   判定                     : %s' % out['D_req_hold']['verdict'])
  L.append('')
  L.append('latActive 采样: %d 次，其中 True %d 次 (%s%%)'
           % (lat_n, lat_true, pct(lat_true, lat_n)))

  # 总判
  if lat_true == 0:
    L.append('')
    L.append('结论: 没采到 latActive=True 的样本 —— 车没开或没进 LCC。')
    L.append('      A 判据仍然有效（静止可测），B/C/D 需要在车上跑。')
    rc = 0 if judged_a == 'PASS' else 1
  else:
    fails = []
    if judged_a != 'PASS':
      fails.append('A(fwd 未隔离)')
    if judged_b_be is not None and judged_b_be < 80 and judged_b_le is not None and judged_b_le < 80:
      fails.append('B(EPS 不接受 ADAS)')
    if judged_c is not None and judged_c < 50:
      fails.append('C(EPS 不出力)')
    if judged_d is not None and judged_d < 95:
      fails.append('D(请求保持不住)')
    L.append('')
    if fails:
      L.append('结论: FAIL —— ' + '、'.join(fails))
    else:
      L.append('结论: PASS —— fwd 干净 / EPS 接受 / 出力 / 请求保持 全部通过')
    rc = 0 if not fails else 1

  text = '\n'.join(L)
  print(text)
  if args.json:
    with open(args.json, 'w', encoding='utf-8') as f:
      json.dump(out, f, ensure_ascii=False, indent=2)
    print('\nJSON -> %s' % args.json)
  return rc


if __name__ == '__main__':
  sys.exit(main())
