#!/usr/bin/env python3
"""analyze_drive_log.py — 解析 q8b_drive_logger 产出的 jsonl，输出控车验证结论。

用法（车上）:
  cd /home/sxq/zuixin && .venv/bin/python tools/analyze_drive_log.py \
      /home/sxq/q8b_drive_logs/drive_20261129_233626.jsonl

可选:
  --events        打印全部状态翻转事件（默认打印）
  --no-events     只打汇总
  --grep KW       只打印 latDebug 含 KW 的事件行
  --json          额外输出机器可读汇总（单行 JSON）

退出码: 0 = 有转向激活证据；1 = 无转向激活；2 = 文件不可读
"""
import argparse
import json
import math
import sys


# 需要跟踪翻转的布尔/枚举字段
TRACK = [
    'gear', 'cruiseAvail', 'cruiseEn', 'epsAvailable', 'epsActive',
    'latEnabled', 'latActive', 'longActive', 'brake', 'gas',
    'activateCruise', 'buttonEnable', 'synthBtn', 'steerFault',
    'canValid', 'standstill', 'useLaneLines', 'carControl_enabled',
]

NUMERIC = ['vEgo', 'actualSteer', 'steerAngleDeg', 'steerTorque', 'steerTorqueRaw',
           'cruiseSpeed', 'cruiseCluster', 'desiredCurv', 'latCurv0',
           'accStateCan', 'canErrorCounter', 'yawRateCan', 'vTurnSpeed']


def fnum(d, k, default=0.0):
    v = d.get(k, default)
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def load(path):
    """逐行解析，返回 (records, bad_lines)。"""
    recs = []
    bad = 0
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                bad += 1
                continue
            if isinstance(d, dict):
                recs.append(d)
            else:
                bad += 1
    return recs, bad


def fmt_t(sec):
    sec = float(sec)
    m = int(sec // 60)
    s = sec - m * 60
    return '%d:%05.2f' % (m, s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--no-events', action='store_true')
    ap.add_argument('--grep', default=None)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--max-events', type=int, default=400)
    ap.add_argument('--buckets', type=float, default=0.0,
                    help='按 N 秒分桶打印时间轴（0=关闭）')
    ap.add_argument('--dump-active', action='store_true',
                    help='逐段打印 cruiseEn/latActive 为 true 的连续区间')
    ap.add_argument('--dump-step', type=float, default=0.5,
                    help='--dump-active 段内的抽稀间隔（秒）')
    args = ap.parse_args()

    try:
        recs, bad = load(args.path)
    except OSError as e:
        print('读取失败: %s' % e)
        return 2

    if not recs:
        print('文件无有效记录')
        return 2

    # ---------------- 分布统计 ----------------
    unhealthy_cnt = {}
    gear_cnt = {}
    acc_state_cnt = {}
    vmax = -1.0
    vmax_t = 0.0
    vsum = 0.0
    vn = 0
    moving = 0
    first_move_t = None
    last_move_t = None
    can_bad = 0
    can_err_max = 0
    steer_fault_n = 0

    # 激活统计
    eps_active_n = 0
    eps_active_torque_max = 0.0
    eps_active_steer_max = 0.0
    eps_active_curv_max = 0.0
    eps_active_samples = []
    lat_active_n = 0
    long_active_n = 0
    cruise_en_n = 0
    cc_enabled_n = 0
    synth_btn_n = 0
    torque_nonzero_n = 0

    # 事件
    events = []
    prev = {}

    for d in recs:
        t = fnum(d, 't', 0.0)

        for u in (d.get('unhealthy') or []):
            unhealthy_cnt[u] = unhealthy_cnt.get(u, 0) + 1

        g = str(d.get('gear', '?'))
        gear_cnt[g] = gear_cnt.get(g, 0) + 1

        a = d.get('accStateCan')
        if a is not None:
            acc_state_cnt[str(a)] = acc_state_cnt.get(str(a), 0) + 1

        v = fnum(d, 'vEgo')
        vsum += v
        vn += 1
        if v > vmax:
            vmax = v
            vmax_t = t
        if v > 0.5:
            moving += 1
            if first_move_t is None:
                first_move_t = t
            last_move_t = t

        if d.get('canValid') is False:
            can_bad += 1
        e = fnum(d, 'canErrorCounter')
        if e > can_err_max:
            can_err_max = e
        if d.get('steerFault') is True:
            steer_fault_n += 1

        ea = d.get('epsActive') is True
        la = d.get('latActive') is True
        loa = d.get('longActive') is True
        ce = d.get('cruiseEn') is True
        cce = d.get('carControl_enabled') is True
        sb = d.get('synthBtn')
        try:
            sbv = int(sb)
        except (TypeError, ValueError):
            sbv = 0

        if ea:
            eps_active_n += 1
            tv = abs(fnum(d, 'steerTorque'))
            sv = abs(fnum(d, 'steerAngleDeg'))
            cv = abs(fnum(d, 'desiredCurv'))
            eps_active_torque_max = max(eps_active_torque_max, tv)
            eps_active_steer_max = max(eps_active_steer_max, sv)
            eps_active_curv_max = max(eps_active_curv_max, cv)
            if len(eps_active_samples) < 12:
                eps_active_samples.append((t, sround(fnum(d, 'steerTorque')),
                                           sround(fnum(d, 'actualSteer')),
                                           sround(fnum(d, 'desiredCurv')),
                                           sround(v, 2)))
        if la:
            lat_active_n += 1
        if loa:
            long_active_n += 1
        if ce:
            cruise_en_n += 1
        if cce:
            cc_enabled_n += 1
        if sbv:
            synth_btn_n += 1
        if abs(fnum(d, 'steerTorque')) > 0.05:
            torque_nonzero_n += 1

        # 翻转事件
        if prev:
            changed = []
            for k in TRACK:
                a0 = prev.get(k, '<none>')
                a1 = d.get(k, '<none>')
                if a0 != a1:
                    changed.append('%s %s->%s' % (k, a0, a1))
            dv = abs(fnum(d, 'vEgo') - fnum(prev, 'vEgo'))
            if dv >= 10.0:
                changed.append('vEgo jump %.1f->%.1f' % (fnum(prev, 'vEgo'), fnum(d, 'vEgo')))
            if changed:
                events.append((t, ' | '.join(changed), d))
        prev = d

    n = len(recs)
    dur = fnum(recs[-1], 't') - fnum(recs[0], 't')

    # ---------------- 输出 ----------------
    print('=' * 78)
    print('文件      : %s' % args.path)
    print('记录条数  : %d  (坏行 %d)' % (n, bad))
    print('时长      : %s  (t=%.1f .. %.1f)' % (
        fmt_t(dur), fnum(recs[0], 't'), fnum(recs[-1], 't')))
    print('速率      : %.2f Hz' % (n / dur if dur > 0 else 0.0))
    print('=' * 78)
    print('【行驶】')
    print('  最大车速        : %.2f m/s (%.1f km/h) @ t=%s' % (
        vmax, vmax * 3.6, fmt_t(vmax_t)))
    print('  平均车速        : %.3f m/s' % (vsum / vn if vn else 0.0))
    print('  行驶样本        : %d / %d  (%.1f%%)' % (
        moving, n, 100.0 * moving / n if n else 0.0))
    if first_move_t is not None:
        print('  行驶区间        : %s .. %s' % (fmt_t(first_move_t), fmt_t(last_move_t)))
    else:
        print('  行驶区间        : 无（全程 vEgo<=0.5）')
    print('【挡位分布】')
    for k, c in sorted(gear_cnt.items(), key=lambda x: -x[1]):
        print('  %-10s %6d  (%.1f%%)' % (k, c, 100.0 * c / n))
    print('【ACC / LCC 激活】')
    print('  cruiseEn=true       %6d  (%.2f%%)' % (cruise_en_n, 100.0 * cruise_en_n / n))
    print('  carControl_enabled  %6d  (%.2f%%)' % (cc_enabled_n, 100.0 * cc_enabled_n / n))
    print('  latActive=true      %6d  (%.2f%%)' % (lat_active_n, 100.0 * lat_active_n / n))
    print('  longActive=true     %6d  (%.2f%%)' % (long_active_n, 100.0 * long_active_n / n))
    print('  epsActive=true      %6d  (%.2f%%)' % (eps_active_n, 100.0 * eps_active_n / n))
    print('  synthBtn!=0         %6d' % synth_btn_n)
    print('  |steerTorque|>0.05  %6d' % torque_nonzero_n)
    print('【转向幅值（仅 epsActive 期间）】')
    print('  max |steerTorque|   : %.4f Nm' % eps_active_torque_max)
    print('  max |steerAngleDeg| : %.2f deg' % eps_active_steer_max)
    print('  max |desiredCurv|   : %.6f 1/m' % eps_active_curv_max)
    print('【CAN / 故障】')
    print('  canValid=false      %6d' % can_bad)
    print('  canErrorCounter max : %d' % can_err_max)
    print('  steerFault=true     %6d' % steer_fault_n)
    print('【accStateCan 分布】')
    for k, c in sorted(acc_state_cnt.items(), key=lambda x: -x[1])[:10]:
        print('  %-6s %6d  (%.1f%%)' % (k, c, 100.0 * c / n))
    if unhealthy_cnt:
        print('【unhealthy 出现次数（前 10）】')
        for k, c in sorted(unhealthy_cnt.items(), key=lambda x: -x[1])[:10]:
            print('  %-24s %6d' % (k, c))

    if eps_active_samples:
        print('【epsActive 前 12 个样本】 t / torque / actualSteer / desiredCurv / vEgo')
        for row in eps_active_samples:
            print('  %9s  %8.3f  %8.2f  %10.6f  %6.2f' % (
                fmt_t(row[0]), row[1], row[2], row[3], row[4]))

    if args.buckets > 0:
        print('=' * 78)
        bw = float(args.buckets)
        print('【时间轴分桶】 每桶 %g 秒' % bw)
        print('  %-11s %-5s %-6s %-6s %-4s %-4s %-4s %-4s %-4s %-7s %-6s %s' % (
            '区间', 'n', 'vEgo', 'vMax', 'g', 'cEn', 'lat', 'lng', 'eps',
            'torqMax', 'unhl', 'accState'))
        bk = {}
        for d in recs:
            t = fnum(d, 't')
            bi = int(t // bw)
            r = bk.get(bi)
            if r is None:
                r = bk[bi] = {'n': 0, 'vsum': 0.0, 'vmax': 0.0, 'gears': set(),
                              'cEn': 0, 'lat': 0, 'lng': 0, 'eps': 0,
                              'tq': 0.0, 'unh': 0, 'acc': {}}
            v = fnum(d, 'vEgo')
            r['n'] += 1
            r['vsum'] += v
            r['vmax'] = max(r['vmax'], v)
            r['gears'].add(str(d.get('gear', '?')))
            if d.get('cruiseEn') is True:
                r['cEn'] += 1
            if d.get('latActive') is True:
                r['lat'] += 1
            if d.get('longActive') is True:
                r['lng'] += 1
            if d.get('epsActive') is True:
                r['eps'] += 1
            r['tq'] = max(r['tq'], abs(fnum(d, 'steerTorque')))
            if d.get('unhealthy'):
                r['unh'] += 1
            a = d.get('accStateCan')
            if a is not None:
                r['acc'][str(a)] = r['acc'].get(str(a), 0) + 1
        for bi in sorted(bk.keys()):
            r = bk[bi]
            gs = ','.join(sorted(r['gears']))[:1] if len(r['gears']) > 1 else \
                (list(r['gears'])[0][:1] if r['gears'] else '?')
            acc_top = max(r['acc'].items(), key=lambda x: x[1])[0] if r['acc'] else '-'
            print('  %5d-%5d  %-5d %-6.2f %-6.1f %-4s %-4d %-4d %-4d %-4d %-7.2f %-6d %s' % (
                bi * bw, (bi + 1) * bw, r['n'], r['vsum'] / r['n'], r['vmax'], gs,
                r['cEn'], r['lat'], r['lng'], r['eps'], r['tq'], r['unh'], acc_top))

    if args.dump_active:
        print('=' * 78)
        print('【激活区间明细】 cruiseEn 或 latActive 为 true 的连续段')
        segs = []
        cur = []
        last_t = None
        for d in recs:
            on = (d.get('cruiseEn') is True) or (d.get('latActive') is True)
            t = fnum(d, 't')
            if on:
                if cur and last_t is not None and (t - last_t) > 1.0:
                    segs.append(cur)
                    cur = []
                cur.append(d)
                last_t = t
            else:
                if cur:
                    segs.append(cur)
                    cur = []
        if cur:
            segs.append(cur)
        if not segs:
            print('  无激活段')
        for si, seg in enumerate(segs):
            t0 = fnum(seg[0], 't')
            t1 = fnum(seg[-1], 't')
            n_eps = sum(1 for d in seg if d.get('epsActive') is True)
            n_lat = sum(1 for d in seg if d.get('latActive') is True)
            tq = max(abs(fnum(d, 'steerTorque')) for d in seg)
            sa = max(abs(fnum(d, 'steerAngleDeg')) for d in seg)
            print()
            print('  段 %d: %s .. %s  (%.2fs, %d 帧)  top=%.1fkm/h  eps=%.1f%%  lat=%d  '
                  'maxTorq=%.3f  maxSteer=%.2f' % (
                      si + 1, fmt_t(t0), fmt_t(t1), t1 - t0 + 0.1, len(seg),
                      max(fnum(d, 'vEgo') for d in seg) * 3.6,
                      100.0 * n_eps / len(seg), n_lat, tq, sa))
            print('    %9s %-6s %-5s %-4s %-4s %-4s %-4s %-6s %-6s %-8s %-8s %s' % (
                't', 'vEgo', 'gear', 'cAv', 'cEn', 'lat', 'eps', 'spd', 'tq', 'steerA', 'desCurv', 'latDebug'))
            step_last = -1e9
            for d in seg:
                t = fnum(d, 't')
                if (t - step_last) < args.dump_step and d is not seg[-1]:
                    continue
                step_last = t
                print('    %9s %-6.2f %-5s %-4s %-4s %-4s %-4s %-6.1f %-6.3f %-8.2f %-8.6f %s' % (
                    fmt_t(t), fnum(d, 'vEgo'), str(d.get('gear', '?'))[:5],
                    int(bool(d.get('cruiseAvail'))), int(d.get('cruiseEn') is True),
                    int(d.get('latActive') is True), int(d.get('epsActive') is True),
                    fnum(d, 'cruiseSpeed') * 3.6, fnum(d, 'steerTorque'),
                    fnum(d, 'steerAngleDeg'), fnum(d, 'desiredCurv'),
                    str(d.get('latDebug', ''))[:120]))

    if not args.no_events:
        print('=' * 78)
        print('【状态翻转事件】 共 %d 条%s' % (
            len(events), '' if len(events) <= args.max_events else
            '（只显示前 %d）' % args.max_events))
        shown = 0
        for t, desc, d in events:
            if args.grep and args.grep not in str(d.get('latDebug', '')):
                continue
            if shown >= args.max_events:
                break
            print('  %9s  %s' % (fmt_t(t), desc))
            dbg = d.get('latDebug')
            if dbg and ('latActive True' in desc or 'epsActive True' in desc
                        or 'cruiseEn True' in desc):
                print('              latDebug: %s' % str(dbg)[:150])
            shown += 1

    # 结论
    print('=' * 78)
    if eps_active_n > 0 and torque_nonzero_n > 0:
        print('结论: 转向链路已激活——epsActive 出现 %d 帧，|steerTorque| 非零 %d 帧，'
              '峰值力矩 %.3f Nm，峰值转角 %.2f deg。' % (
                  eps_active_n, torque_nonzero_n, eps_active_torque_max,
                  eps_active_steer_max))
        rc = 0
    elif eps_active_n > 0:
        print('结论: epsActive 有 %d 帧但力矩恒为 0——LCC 请求已被接受但 EPS 未出力。' % eps_active_n)
        rc = 1
    else:
        print('结论: 全程无 epsActive，转向未被激活（仅 ACC 或未进入 LCC）。')
        rc = 1

    if args.json:
        out = {
            'path': args.path, 'n': n, 'bad': bad, 'dur': dur,
            'vmax': vmax, 'vmax_t': vmax_t, 'moving': moving,
            'cruise_en': cruise_en_n, 'cc_enabled': cc_enabled_n,
            'lat_active': lat_active_n, 'long_active': long_active_n,
            'eps_active': eps_active_n, 'synth_btn': synth_btn_n,
            'torque_nonzero': torque_nonzero_n,
            'torque_max': eps_active_torque_max,
            'steer_max': eps_active_steer_max,
            'curv_max': eps_active_curv_max,
            'can_bad': can_bad, 'can_err_max': can_err_max,
            'steer_fault': steer_fault_n,
            'events': len(events),
        }
        print('JSON ' + json.dumps(out, ensure_ascii=False))
    return rc


def sround(x, nd=3):
    try:
        return round(float(x), nd)
    except (TypeError, ValueError):
        return 0.0


if __name__ == '__main__':
    sys.exit(main())
