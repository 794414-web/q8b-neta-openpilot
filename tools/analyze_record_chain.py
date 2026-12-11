#!/usr/bin/env python3
"""离线分析 dxs(8894) 录制文件 —— 判断记录里到底有哪些帧、哪一层断掉。

用法：
  python3 tools/analyze_record_chain.py <recording_xxx.jsonl>
  python3 tools/analyze_record_chain.py <recording_xxx.jsonl> --json /tmp/rec.json
  python3 tools/analyze_record_chain.py <recording_xxx.jsonl> --dump modelV2

它会回答：
  1. 这份记录是哪个版本的 dxs 写的（有没有 modelV2 / bus / params 小节）
  2. 每个小节有多少帧是非空的
  3. modelV2.frameId 有没有推进（推进=模型在跑；全 0=modeld 没产）
  4. carState.vEgo / canValid / selfdriveState.enabled / latActive / longActive 的分布
  5. 结论：断点在哪一层

退出码：0=记录含推进中的 modelV2；1=模型层缺失；2=文件读不了
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, OrderedDict

EXPECT_KEYS = [
    ('deviceState', 'L1 设备/点火'),
    ('carState', 'L5 车辆状态'),
    ('selfdriveState', 'L6 自驱动状态'),
    ('controlsState', 'L6 控制状态'),
    ('carControl', 'L6 控制输出'),
    ('longitudinalPlan', 'L6 纵向规划'),
    ('lateralPlan', 'L6 横向规划'),
    ('radarState', 'L6 雷达'),
    ('liveTracks', 'L6 目标跟踪'),
    ('modelV2', 'L4 模型输出'),
    ('lateralState', 'L6 横向控制器'),
    ('carrotState', 'L6 carrot 状态'),
    ('cruiseExtra', 'L6 巡航扩展'),
    ('hudCarrot', 'L6 HUD/YJ'),
    ('bus', 'L7 CAN 原始帧'),
    ('params', 'L6 YJ 参数快照'),
    ('gps', 'L1 GPS'),
]


def num(x, d=0.0):
    try:
        v = float(x)
        return d if v != v else v
    except Exception:
        return d


def load_frames(path):
    frames = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                frames.append(json.loads(ln))
            except ValueError:
                continue
    return frames


def is_empty(v):
    if v is None:
        return True
    if isinstance(v, dict):
        if not v:
            return True
        if set(v.keys()) == {'_cached'}:
            return True
    if isinstance(v, list) and not v:
        return True
    return False


def analyze(frames):
    n = len(frames)
    out = {'frames': n, 'keys': OrderedDict(), 'span_s': 0.0, 'hz': 0.0,
           'modelV2': {}, 'carState': {}, 'selfdriveState': {}, 'bus': {},
           'verdict': {}}

    if n == 0:
        out['verdict'] = {'code': 'E_EMPTY', 'text': '文件里没有可解析的帧'}
        return out

    t0 = frames[0].get('recv_time') or 0
    t1 = frames[-1].get('recv_time') or 0
    out['span_s'] = round(max(0.0, t1 - t0), 2)
    out['hz'] = round(n / out['span_s'], 2) if out['span_s'] > 0 else 0.0

    # ---- 每个 key 的非空帧数
    for key, role in EXPECT_KEYS:
        present = 0
        nonempty = 0
        for fr in frames:
            if key in fr:
                present += 1
                if not is_empty(fr[key]):
                    nonempty += 1
        out['keys'][key] = {'role': role, 'present': present,
                            'nonempty': nonempty,
                            'rate': round(nonempty / n, 3) if n else 0.0}

    # 额外：记录里出现但不在期望表里的 key
    extra = Counter()
    for fr in frames:
        for k in fr.keys():
            if k not in dict(EXPECT_KEYS) and k != 'recv_time':
                extra[k] += 1
    out['extra_keys'] = dict(extra)

    # ---- modelV2
    fids = []
    execs = []
    probs = []
    lane_nonempty = 0
    for fr in frames:
        mv = fr.get('modelV2')
        if isinstance(mv, dict) and mv:
            fids.append(int(num(mv.get('frameId'), -1)))
            execs.append(num(mv.get('modelExecutionTime'), 0))
            ll = mv.get('laneLines') or []
            if ll and any((x.get('pts') or []) for x in ll if isinstance(x, dict)):
                lane_nonempty += 1
            for p in (mv.get('laneLineProbs') or []):
                probs.append(num(p, 0))
    uniq = sorted(set(fids))
    out['modelV2'] = {
        'frames': len(fids),
        'frame_id_unique': len(uniq),
        'frame_id_first': uniq[0] if uniq else None,
        'frame_id_last': uniq[-1] if uniq else None,
        'frame_id_advanced': (uniq[-1] > uniq[0]) if len(uniq) >= 2 else False,
        'exec_time_ms_avg': round(1000.0 * sum(execs) / len(execs), 2) if execs else 0.0,
        'exec_time_ms_max': round(1000.0 * max(execs), 2) if execs else 0.0,
        'lane_nonempty_frames': lane_nonempty,
        'lane_prob_max': round(max(probs), 3) if probs else 0.0,
    }

    # ---- carState
    vegos = []
    canvalid = 0
    steer_eps = []
    for fr in frames:
        cs = fr.get('carState')
        if isinstance(cs, dict) and cs:
            vegos.append(num(cs.get('vEgo'), 0))
            if cs.get('canValid'):
                canvalid += 1
            steer_eps.append(num(cs.get('steeringTorqueEps'), 0))
    out['carState'] = {
        'frames': len(vegos),
        'canValid_frames': canvalid,
        'vEgo_max_kmh': round(max(vegos) * 3.6, 1) if vegos else 0.0,
        'vEgo_moving_frames': sum(1 for v in vegos if abs(v) > 0.3),
        'steer_eps_nonzero': sum(1 for v in steer_eps if abs(v) > 1e-6),
    }

    # ---- selfdriveState
    cnt = Counter()
    for fr in frames:
        ss = fr.get('selfdriveState')
        if isinstance(ss, dict) and ss:
            for k in ('enabled', 'active', 'latActive', 'longActive', 'softDisabling'):
                if ss.get(k):
                    cnt[k] += 1
            st = ss.get('state')
            if st:
                cnt['state:' + str(st)] += 1
    out['selfdriveState'] = dict(cnt)

    # ---- bus（CAN 原始帧）
    buscnt = Counter()
    for fr in frames:
        b = fr.get('bus')
        if isinstance(b, dict):
            for k in b.keys():
                buscnt[k] += 1
    out['bus'] = dict(buscnt)

    # ---- 结论
    k = out['keys']
    mv = out['modelV2']
    if k['modelV2']['present'] == 0:
        v = ('E_LOGGER_OLD',
             '这份记录里根本没有 modelV2 键：dxs 是旧版本（YJ extras 补丁未生效），'
             '记录器本身不采模型帧 —— 不代表 modeld 没跑')
    elif mv['frames'] == 0:
        v = ('E_MV_EMPTY', 'modelV2 键存在但全是空 dict：extract_state 里 modelV2 段抛异常')
    elif not mv['frame_id_advanced']:
        v = ('E_MV_STUCK',
             'modelV2 有 %d 帧但 frameId 恒为 %s：modeld 没有在推理（卡在摄像头/模型加载）'
             % (mv['frames'], mv['frame_id_first']))
    elif out['carState']['frames'] == 0:
        v = ('E_NOCARSTATE', 'modelV2 在推进，但 carState 为空：card 没在发布')
    elif out['selfdriveState'].get('latActive', 0) == 0 and out['selfdriveState'].get('enabled', 0) == 0:
        v = ('E_NOT_ENABLED', 'modelV2 与 carState 都有，但 enabled/latActive 从未为真：未激活')
    else:
        v = ('OK', 'modelV2 在推进（frameId %s -> %s），链路有模型输出'
             % (mv['frame_id_first'], mv['frame_id_last']))
    out['verdict'] = {'code': v[0], 'text': v[1]}
    return out


def render(a, path):
    L = []
    L.append('=' * 78)
    L.append('8894 记录链路分析   %s' % os.path.basename(path))
    L.append('=' * 78)
    L.append('  帧数 %d   时长 %.1fs   记录频率 %.2f Hz' % (a['frames'], a['span_s'], a['hz']))
    L.append('')
    L.append('【结论】%s  %s' % (a['verdict']['code'], a['verdict']['text']))
    L.append('')
    L.append('-- 各小节覆盖 -------------------------------------------------')
    L.append('  %-16s %-16s %8s %8s %8s' % ('key', 'role', 'present', 'nonempty', 'rate'))
    for key, d in a['keys'].items():
        L.append('  %-16s %-16s %8d %8d %7.1f%%' %
                 (key, d['role'], d['present'], d['nonempty'], d['rate'] * 100))
    if a.get('extra_keys'):
        L.append('  其它键: %s' % ', '.join('%s(%d)' % (k, v) for k, v in a['extra_keys'].items()))
    L.append('')
    L.append('-- modelV2 ----------------------------------------------------')
    mv = a['modelV2']
    L.append('  有效帧=%d  frameId 唯一值=%d  首=%s 末=%s  推进=%s'
             % (mv['frames'], mv['frame_id_unique'], mv['frame_id_first'],
                mv['frame_id_last'], mv['frame_id_advanced']))
    L.append('  推理耗时 平均=%.2fms 最大=%.2fms   车道线非空帧=%d  最大概率=%.3f'
             % (mv['exec_time_ms_avg'], mv['exec_time_ms_max'],
                mv['lane_nonempty_frames'], mv['lane_prob_max']))
    L.append('')
    L.append('-- carState ---------------------------------------------------')
    cs = a['carState']
    L.append('  有效帧=%d  canValid=%d  vEgo 最大=%.1f km/h  行驶帧=%d  EPS 力矩非零帧=%d'
             % (cs['frames'], cs['canValid_frames'], cs['vEgo_max_kmh'],
                cs['vEgo_moving_frames'], cs['steer_eps_nonzero']))
    L.append('')
    L.append('-- selfdriveState ---------------------------------------------')
    L.append('  %s' % (a['selfdriveState'] or '{}'))
    L.append('')
    L.append('-- bus（CAN 原始帧分桶）---------------------------------------')
    L.append('  %s' % (a['bus'] or '{}'))
    L.append('=' * 78)
    return '\n'.join(L)


def main():
    ap = argparse.ArgumentParser(description='离线分析 8894 录制文件的链路覆盖')
    ap.add_argument('path', help='recording_*.jsonl 路径')
    ap.add_argument('--json', default=None, help='输出 json')
    ap.add_argument('--dump', default=None, help='打印指定 key 的前 3 条原始内容')
    args = ap.parse_args()

    if not os.path.exists(args.path):
        print('文件不存在: %s' % args.path, file=sys.stderr)
        return 2

    frames = load_frames(args.path)
    a = analyze(frames)
    print(render(a, args.path))

    if args.dump:
        shown = 0
        for fr in frames:
            if args.dump in fr and not is_empty(fr[args.dump]):
                print('\n[%s] %s' % (args.dump, json.dumps(fr[args.dump], ensure_ascii=False)[:1200]))
                shown += 1
                if shown >= 3:
                    break
        if shown == 0:
            print('\n[%s] 没有非空帧' % args.dump)

    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(a, f, ensure_ascii=False, indent=2)
        print('\n[json] %s' % args.json)

    return 0 if a['verdict']['code'] == 'OK' else (1 if a['verdict']['code'] != 'E_EMPTY' else 2)


if __name__ == '__main__':
    sys.exit(main())
