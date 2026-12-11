#!/usr/bin/env python3
"""openpilot 全链路阻塞诊断器 —— 定位"OP 起来了但不出数据"的断点。

用法（车上）：
  cd /data/openpilot   # 或实际部署目录
  python3 tools/op_chain_probe.py                 # 采样 5 秒，打印结论
  python3 tools/op_chain_probe.py --secs 15       # 采样 15 秒
  python3 tools/op_chain_probe.py --json /tmp/chain.json
  python3 tools/op_chain_probe.py --save          # 同时写 /data/media/0/chain_report.txt
  python3 tools/op_chain_probe.py --watch         # 每 3 秒刷新一次，边开车边看
  python3 tools/op_chain_probe.py --no-msgq       # 只做静态层（进程/文件/日志）

分层：
  L0 环境     运行目录、SoC、模型文件、可执行位、CarParams 是否已写入
  L1 点火     pandaStates.ignitionLine / ignitionCan -> deviceState.started
  L2 进程     camerad / modeld / card / controlsd / selfdrived / plannerd / dxs
  L3 摄像头   visionipc 上 camerad 注册的 stream 列表（modeld 的第一步就卡这里）
  L4 话题     carState / roadCameraState / modelV2 / carControl / ... 实测 Hz + frameId 增量
  L5 日志     swaglog 里 modeld / camerad / card 的关键行
  L6 结论     按优先级给唯一断点 + 证据

退出码：
  0 = 全链路通畅（modelV2 有帧）
  1 = 有断点（结论在 stdout / json 的 verdict）
  2 = 无法采样（msgq 不可用）
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)

# ---------------------------------------------------------------- 话题清单
# 每个话题在链路里的位置（用于结论措辞）
TOPIC_ROLE = {
    'deviceState':       'L1 设备/点火状态',
    'pandaStates':       'L1 panda 状态',
    'carParams':         'L1 车型参数',
    'roadCameraState':   'L3 主摄像头帧',
    'wideRoadCameraState': 'L3 广角摄像头帧',
    'modelV2':           'L4 模型输出',
    'drivingModelData':  'L4 模型输出(驾驶)',
    'cameraOdometry':    'L4 视觉里程计',
    'carState':          'L5 车辆状态(CAN)',
    'carControl':        'L6 控制输出',
    'controlsState':     'L6 控制状态',
    'selfdriveState':    'L6 自驱动状态',
    'longitudinalPlan':  'L6 纵向规划',
    'lateralPlan':       'L6 横向规划',
    'radarState':        'L6 雷达跟踪',
    'carrotMan':         'L6 carrot 参数中枢',
    'sendcan':           'L7 CAN 下发',
}

TOPICS = list(TOPIC_ROLE.keys())

# 关键进程：名字 -> (/proc cmdline 匹配串列表, 说明)
PROCS = {
    'pandad':         (['selfdrive.pandad', './pandad'],        'panda 通信（always_run）'),
    'camerad':        (['./camerad', 'system/camerad'],         '摄像头（driverview=started 或 IsDriverViewEnabled）'),
    'modeld':         (['./modeld.py', 'selfdrive.modeld'],     '模型推理（only_onroad）'),
    'card':           (['selfdrive.car.card'],                  'CAN 收发 + carState 发布（only_onroad）'),
    'selfdrived':     (['selfdrive.selfdrived'],                '事件/状态机（only_onroad）'),
    'controlsd':      (['selfdrive.controls.controlsd'],        '控制器（only_onroad）'),
    'plannerd':       (['selfdrive.controls.plannerd'],         '规划（不看 started）'),
    'locationd':      (['./locationd', 'selfdrive.locationd'],  '定位（only_onroad）'),
    'calibrationd':   (['selfdrive.locationd.calibrationd'],    '标定（only_onroad）'),
    'encoderd':       (['./encoderd'],                          '录像编码（only_onroad）'),
    'ui':             (['./ui', 'selfdrive.ui'],                '界面（always_run）'),
    'manager':        (['manager.py', 'system.manager'],        '进程管理（always_run）'),
    'dxs':            (['selfdrive.carrot.dxs'],                '8894 看板（always_run）'),
    'carrot_man':     (['selfdrive.carrot.carrot_man'],         'carrot 参数中枢（always_run）'),
}

LOG_KEYS = [
    'modeld init',
    'models loaded',
    'vision stream set up',
    'connected main cam',
    'no frame',
    'frames out of sync',
    'OpenCL',
    'CL context',
    'camerad',
    'camera',
    'ERROR',
    'Traceback',
    'Out of memory',
    'Watchdog timeout',
]


# ---------------------------------------------------------------- 工具函数
def _read(path: str, mode: str = 'r'):
    try:
        with open(path, mode) as f:
            return f.read()
    except Exception:
        return None


def _num(x, default=0.0):
    try:
        v = float(x)
        if v != v:  # NaN
            return default
        return v
    except Exception:
        return default


def list_procs():
    """返回 {pid: {'cmd', 'name', 'uptime_s'}}，不依赖 psutil。"""
    out = {}
    boot = None
    up = _read('/proc/uptime')
    if up:
        try:
            boot = float(up.split()[0])
        except Exception:
            boot = None
    try:
        pids = [p for p in os.listdir('/proc') if p.isdigit()]
    except Exception:
        return out
    for pid in pids:
        raw = _read('/proc/%s/cmdline' % pid, 'rb')
        if not raw:
            continue
        cmd = raw.replace(b'\x00', b' ').decode('utf8', 'replace').strip()
        if not cmd:
            continue
        name = ''
        st = _read('/proc/%s/status' % pid)
        if st:
            for ln in st.splitlines():
                if ln.startswith('Name:'):
                    name = ln.split(':', 1)[1].strip()
                    break
        uptime = -1.0
        stat = _read('/proc/%s/stat' % pid)
        if stat and boot is not None:
            try:
                # comm 可能含空格，取最后一个 ')' 之后再数字段
                tail = stat[stat.rindex(')') + 2:].split()
                starttime = float(tail[19]) / os.sysconf('SC_CLK_TCK')  # 第 22 字段
                uptime = max(0.0, boot - starttime)
            except Exception:
                uptime = -1.0
        # 进程状态位（R/S/D/Z）与内核等待点 —— D 表示卡在不可中断 IO
        st_letter = ''
        st_fields = _read('/proc/%s/stat' % pid)
        if st_fields:
            try:
                st_letter = st_fields[st_fields.rindex(')') + 2:].split()[0]
            except Exception:
                st_letter = ''
        wchan = (_read('/proc/%s/wchan' % pid) or '').strip()
        out[int(pid)] = {'cmd': cmd, 'name': name, 'uptime_s': round(uptime, 1),
                         'state': st_letter, 'wchan': wchan}
    return out


def match_procs(procs):
    """把 PROCS 里的名字匹配到实际进程。"""
    res = {}
    for key, (pats, desc) in PROCS.items():
        hits = []
        for pid, info in procs.items():
            blob = info['cmd'] + ' ' + info['name']
            if any(p in blob for p in pats):
                # 排除 manager 的 fork 壳（cmdline 是 launcher）
                hits.append({'pid': pid, 'uptime_s': info['uptime_s'], 'cmd': info['cmd'][:160]})
        hits.sort(key=lambda h: h['pid'])
        for h in hits:
            info = procs.get(h['pid'], {})
            h['state'] = info.get('state', '')
            h['wchan'] = info.get('wchan', '')
        res[key] = {'found': bool(hits), 'desc': desc, 'instances': hits}
    return res


def probe_restarts(logs, tail_n=30000):
    """统计 swaglog 里各进程 "is dead with"/"Watchdog timeout" 的次数（重启循环证据）。"""
    dead = {}
    wd = {}
    src = logs.get('lines', [])[-tail_n:]
    for item in src:
        ln = item['line']
        if ' is dead with ' in ln:
            try:
                # manager 进程名在 msg 里，形如 "modeld is dead with -15"
                seg = ln.split('is dead with')[0]
                name = seg.rsplit('"msg":', 1)[-1].strip(' ",').split()[-1] if '"msg"' in seg else seg.split()[-1]
                dead[name] = dead.get(name, 0) + 1
            except Exception:
                pass
        if 'Watchdog timeout for ' in ln:
            try:
                seg = ln.split('Watchdog timeout for ', 1)[1]
                name = seg.split('(')[0].strip()
                wd[name] = wd.get(name, 0) + 1
            except Exception:
                pass
    return {'dead': dead, 'watchdog': wd}


def pyspy_dump(pid):
    """有 py-spy 就 dump Python 调用栈 —— 能直接看到卡在哪一行。"""
    if not pid:
        return {'ok': False, 'error': 'no pid'}
    for exe in ('py-spy', 'py-spy3'):
        try:
            r = subprocess.run([exe, 'dump', '--pid', str(pid)],
                               capture_output=True, text=True, timeout=8)
            if r.returncode == 0 and r.stdout.strip():
                return {'ok': True, 'dump': r.stdout.strip()[-4000:]}
            if r.returncode == 0:
                return {'ok': False, 'error': '空输出'}
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired:
            return {'ok': False, 'error': 'py-spy 超时（进程可能被 ptrace 占用）'}
        except Exception as e:
            return {'ok': False, 'error': str(e)}
    return {'ok': False, 'error': 'py-spy 未安装'}


def visionipc_streams():
    """查 camerad 在 visionipc 上注册了哪些流。modeld 的第一道门就是它。"""
    try:
        from msgq.visionipc import VisionIpcClient, VisionStreamType
    except Exception as e:
        return {'ok': False, 'error': 'import msgq.visionipc 失败: %s' % e, 'streams': []}
    try:
        streams = VisionIpcClient.available_streams('camerad', block=False)
    except Exception as e:
        return {'ok': False, 'error': 'available_streams 抛异常: %s' % e, 'streams': []}
    names = []
    for s in (streams or []):
        try:
            names.append(str(s))
        except Exception:
            names.append(repr(s))
    # 枚举全部已知 stream 类型做映射，便于人读
    detail = []
    for attr in dir(VisionStreamType):
        if not attr.startswith('VISION_STREAM'):
            continue
        try:
            val = getattr(VisionStreamType, attr)
            detail.append({'name': attr, 'value': int(val), 'present': val in (streams or [])})
        except Exception:
            continue
    return {'ok': True, 'streams': names, 'detail': detail,
            'n': len(names)}


def log_tail(n_files=6, max_lines=4000):
    """从 swaglog 取最近的日志行。"""
    roots = ['/data/log', os.path.join(os.path.expanduser('~'), '.comma', 'log')]
    files = []
    for r in roots:
        files.extend(glob.glob(os.path.join(r, 'swaglog*')))
    if not files:
        return {'ok': False, 'error': '未找到 swaglog 文件', 'lines': []}
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    lines = []
    for p in files[:n_files]:
        txt = _read(p)
        if not txt:
            continue
        for ln in txt.splitlines()[-max_lines:]:
            lines.append({'file': os.path.basename(p), 'line': ln})
    return {'ok': True, 'n_files': len(files), 'lines': lines}


def grep_logs(logs, keys):
    """在日志里按关键字取命中行（每个关键字最多 6 条，取最新的）。"""
    out = {}
    src = logs.get('lines', [])
    for k in keys:
        hits = []
        for item in reversed(src):          # 新的优先
            if k.lower() in item['line'].lower():
                hits.append(item['line'][:400])
                if len(hits) >= 6:
                    break
        if hits:
            out[k] = hits
    return out


# ---------------------------------------------------------------- L0 静态层
def probe_static():
    d = {'ok': True, 'items': [], 'problems': []}

    def add(name, value, status, note=''):
        d['items'].append({'name': name, 'value': value, 'status': status, 'note': note})

    add('cwd', os.getcwd(), 'info')
    add('基于目录', BASE, 'info')

    # 设备类型
    try:
        from openpilot.system.hardware import TICI, PC
        dev = 'TICI' if TICI else ('PC' if PC else 'unknown')
    except Exception as e:
        dev = 'unknown(%s)' % e
    add('deviceType', dev, 'info')

    # modeld 入口与可执行位
    mentry = os.path.join(BASE, 'selfdrive', 'modeld', 'modeld.py')
    if os.path.exists(mentry):
        st = os.stat(mentry)
        execbit = bool(st.st_mode & 0o111)
        if os.name == 'nt':
            add('modeld.py', '%d bytes' % st.st_size, 'info',
                'Windows 无 POSIX 可执行位，此检查仅车上有效')
        else:
            add('modeld.py', '%d bytes' % st.st_size, 'ok' if execbit else 'fail',
                '可执行位=%s（NativeProcess 走 os.execvp，缺可执行位会立即失败）' % execbit)
            if not execbit:
                d['problems'].append('modeld.py 无可执行位，NativeProcess 无法 exec')
        shebang = ''
        head = _read(mentry)
        if head:
            shebang = head.splitlines()[0] if head.splitlines() else ''
        add('modeld shebang', shebang, 'ok' if shebang.startswith('#!') else 'warn')
    else:
        add('modeld.py', 'MISSING', 'fail', mentry)
        d['problems'].append('selfdrive/modeld/modeld.py 不存在')

    # 模型文件（四种 pkl）
    mdir = os.path.join(BASE, 'selfdrive', 'modeld', 'models')
    want = ['driving_vision_tinygrad.pkl', 'driving_policy_tinygrad.pkl',
            'driving_vision_metadata.pkl', 'driving_policy_metadata.pkl']
    missing = []
    for fn in want:
        p = os.path.join(mdir, fn)
        if os.path.exists(p):
            add('model/%s' % fn, '%.1f MB' % (os.path.getsize(p) / 1e6), 'ok')
        else:
            add('model/%s' % fn, 'MISSING', 'fail')
            missing.append(fn)
    if missing:
        d['problems'].append('模型文件缺失: %s' % ', '.join(missing))

    # camerad 二进制
    cam = os.path.join(BASE, 'system', 'camerad', 'camerad')
    if os.path.exists(cam):
        add('camerad 二进制', '%.1f KB' % (os.path.getsize(cam) / 1e3), 'ok')
    else:
        add('camerad 二进制', 'MISSING', 'fail', cam)
        d['problems'].append('system/camerad/camerad 未编译')

    # CarParams（modeld 里 params.get("CarParams", block=True) —— 缺失会永久阻塞）
    try:
        from openpilot.common.params import Params
        cp = Params().get('CarParams')
        if cp is None:
            add('CarParams', 'None', 'fail', 'modeld/card/controlsd 都会卡在 block=True')
            d['problems'].append('CarParams 未写入：modeld 会永久阻塞在 Params.get(block=True)')
        else:
            add('CarParams', '%d bytes' % len(cp), 'ok')
    except Exception as e:
        add('CarParams', '读取失败: %s' % e, 'warn')

    # 关键 param 快照
    try:
        from openpilot.common.params import Params
        p = Params()
        for k in ['IsDriverViewEnabled', 'IsEngaged', 'DisableUpdates', 'DoUninstall',
                  'HasAcceptedTerms', 'CompletedTrainingVersion', 'DoShutdown',
                  'OpenpilotEnabledToggle', 'Carrotman', 'device_go_off_road']:
            try:
                v = p.get(k)
                if isinstance(v, bytes):
                    v = v.decode('utf8', 'replace')
                add('param:' + k, str(v)[:80], 'info')
            except Exception:
                add('param:' + k, '<读取异常>', 'warn')
    except Exception:
        pass

    return d


# ---------------------------------------------------------------- L4 话题采样
def probe_topics(secs=5.0):
    """订阅话题，采样 secs 秒，统计 Hz / frameId 增量 / 时间戳。

    兼容三种 SubMaster 签名：poll='iffresh' / poll='immediate' / 无 poll。
    全部失败时退化成最小 6 话题集合，仍然给出结论。
    """
    try:
        import cereal.messaging as messaging
    except Exception as e:
        return {'ok': False, 'error': 'import cereal.messaging 失败: %s' % e, 'topics': {}}

    sm = None
    active = list(TOPICS)
    errors = []
    for _kw in ({'poll': 'iffresh'}, {'poll': 'immediate'}, {}):
        try:
            sm = messaging.SubMaster(active, **_kw)
            break
        except Exception as e:
            errors.append('%s -> %s' % (_kw or 'no-kw', e))

    if sm is None:
        active = ['deviceState', 'pandaStates', 'carState',
                  'roadCameraState', 'modelV2', 'carControl']
        try:
            sm = messaging.SubMaster(active)
        except Exception as e:
            errors.append('fallback -> %s' % e)
            return {'ok': False, 'error': 'SubMaster 构造失败: %s' % ' | '.join(errors),
                    'topics': {}}

    # 预热一轮，拿到当前 frameId 基线
    sm.update(0)
    fid0 = {}
    for t in active:
        fid0[t] = _frame_id(sm, t)

    cnt = {t: 0 for t in active}
    t0 = time.monotonic()
    while time.monotonic() - t0 < secs:
        sm.update(100)
        for t in active:
            try:
                if sm.updated[t]:
                    cnt[t] += 1
            except Exception:
                pass

    elapsed = max(1e-6, time.monotonic() - t0)
    out = {}
    for t in active:
        fid1 = _frame_id(sm, t)
        hz = cnt[t] / elapsed
        out[t] = {
            'role': TOPIC_ROLE.get(t, ''),
            'hz': round(hz, 2),
            'frames': cnt[t],
            'frame_id_0': fid0[t],
            'frame_id_1': fid1,
            'frame_delta': (fid1 - fid0[t]) if isinstance(fid1, int) and isinstance(fid0[t], int) else None,
            'seen': bool(sm.seen[t]) if hasattr(sm, 'seen') else hz > 0,
        }
    return {'ok': True, 'secs': round(elapsed, 2), 'topics': out, 'sm': sm,
            'sub': active, 'errors': errors}


def _frame_id(sm, topic):
    """尽量取一个"帧序号"用于判断是否在推进。"""
    try:
        msg = sm[topic]
        if topic in ('modelV2', 'drivingModelData', 'cameraOdometry'):
            return int(msg.frameId)
        if topic in ('roadCameraState', 'wideRoadCameraState'):
            return int(msg.frameId)
        if topic == 'carState':
            return int(getattr(msg, 'frameId', 0))
        return int(getattr(msg, 'logMonoTime', 0))
    except Exception:
        return None


def probe_panda(sm):
    """从已采样的 SubMaster 里取 panda / 点火 / started。"""
    out = {'panda': [], 'started': None, 'carParams_brand': None}
    try:
        out['started'] = bool(sm['deviceState'].started)
    except Exception:
        pass
    try:
        for ps in sm['pandaStates']:
            out['panda'].append({
                'pandaType': str(ps.pandaType),
                'ignitionLine': bool(ps.ignitionLine),
                'ignitionCan': bool(ps.ignitionCan),
                'controlsAllowed': bool(ps.controlsAllowed),
                'safetyModel': str(ps.safetyModel),
                'canRxError': int(getattr(ps, 'canRxError', 0)),
                'canTxError': int(getattr(ps, 'canTxError', 0)),
                'faultStatus': str(getattr(ps, 'faultStatus', '')),
                'uptime': int(getattr(ps, 'uptime', 0)),
            })
    except Exception:
        pass
    try:
        cp = sm['carParams']
        out['carParams_brand'] = str(cp.brand)
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- 结论
def decide(static, ignition, procs, streams, topics, loghits, restarts=None):
    """按链路顺序判唯一断点，返回 (verdict_code, title, evidence[], next_cmds[])。"""
    T = topics.get('topics', {}) if topics.get('ok') else {}
    restarts = restarts or {'dead': {}, 'watchdog': {}}

    def hz(t):
        return _num(T.get(t, {}).get('hz', 0.0))

    def fidelta(t):
        v = T.get(t, {}).get('frame_delta')
        return v if isinstance(v, int) else None

    # ---- 0. 采样都没跑起来
    if not topics.get('ok'):
        err = str(topics.get('error', ''))
        if '跳过' in err:
            probs = static.get('problems', [])
            return ('E_STATIC', '仅静态层（未采样话题），静态问题 %d 条' % len(probs),
                    probs[:6] or ['静态层无异常'],
                    ['去掉 --no-msgq 复跑以判定链路', 'ls -l /tmp/msgq* 2>/dev/null'])
        return ('E_MSGQ', 'msgq 不可用，无法采样话题',
                [err],
                ['systemctl status openpilot', 'ls -l /tmp/msgq*'])

    # ---- 1. CarParams 缺失（会卡死 modeld / card）
    for p in static.get('problems', []):
        if 'CarParams' in p:
            return ('E_CARPARAMS', 'CarParams 未写入：modeld 卡在 Params.get(block=True)',
                    [p], ['ls -l /data/params/d/CarParams', 'journalctl -u openpilot -n 100'])

    # ---- 2. started=False：全部 only_onroad 进程不启动
    if ignition.get('started') is False:
        ign_ev = []
        for p in ignition.get('panda', []):
            ign_ev.append('panda=%s ignitionLine=%s ignitionCan=%s controlsAllowed=%s' % (
                p['pandaType'], p['ignitionLine'], p['ignitionCan'], p['controlsAllowed']))
        if not ignition.get('panda'):
            ign_ev.append('pandaStates 为空：pandad 未发布或 panda 未连接')
        st = procs.get('camerad', {})
        return ('E_NOT_STARTED',
                'started=False：openpilot 认为车辆未点火，only_onroad 进程（camerad/modeld/card/controlsd/selfdrived）全部不启动',
                ign_ev + [
                    'camerad 进程: %s' % ('在跑' if st.get('found') else '未启动'),
                    'carState Hz=%.2f（card 是唯一发布者，Hz=0 说明 card 没起）' % hz('carState'),
                    'modelV2 Hz=%.2f' % hz('modelV2'),
                    'panda 固件 ignition_can_hook 只识别 GM/Rivian/Tesla/Mazda 四种帧，'
                    'NETA 不在其中 -> ignitionCan 恒 False，只能靠 harness 点火线',
                ],
                ['grep -n "Startup blocked" /data/log/swaglog* | tail -5',
                 'python3 -c "from openpilot.common.params import Params; Params().put_bool(\'IsDriverViewEnabled\', True)"  '
                 '# 临时救 camerad 验证摄像头',
                 'cat /sys/class/gpio/*/value 2>/dev/null | head'])

    def rst_ev(name):
        d = restarts['dead'].get(name, 0)
        w = restarts['watchdog'].get(name, 0)
        return '重启统计[%s]: is_dead=%d watchdog=%d' % (name, d, w)

    # ---- 3. camerad 没跑
    if not procs.get('camerad', {}).get('found'):
        return ('E_CAMERAD_DOWN', 'camerad 未运行：visionipc 上没有摄像头流',
                ['camerad 进程表: 未找到',
                 'visionipc streams: %s' % (streams.get('streams') or '空'),
                 rst_ev('camerad'),
                 'modeld 第一道门 while True: available_streams(...) 会永久卡住'],
                ['ps aux | grep -i camerad', 'ls -l /data/log/swaglog* | tail -3',
                 'journalctl -u openpilot -n 200 | grep -i cam'])

    # ---- 4. camerad 在跑但 visionipc 没流
    if streams.get('ok') and streams.get('n', 0) == 0:
        return ('E_VIPC_NOSTREAM', 'camerad 进程在，但 visionipc 上没有 stream：摄像头可能打不开',
                ['visionipc streams: 空',
                 'modeld 会卡在 available_streams 轮询（无日志、无超时）'],
                ['ls -l /dev/video* /dev/cam* 2>/dev/null',
                 'dmesg | grep -i -E "camera|cam_|isp" | tail -40',
                 'journalctl -u openpilot -n 200 | grep -i camerad'])

    # ---- 5. modeld 没跑
    if not procs.get('modeld', {}).get('found'):
        return ('E_MODELD_DOWN', 'modeld 未运行：没有任何进程在做模型推理',
                ['modeld 进程表: 未找到',
                 rst_ev('modeld'),
                 'roadCameraState Hz=%.2f' % hz('roadCameraState'),
                 'modelV2 Hz=%.2f' % hz('modelV2')] +
                (['日志[%s]: %s' % (k, loghits[k][0]) for k in
                  ('Traceback', 'ERROR', 'Out of memory', 'OpenCL', 'models loaded') if k in loghits][:3]),
                ['journalctl -u openpilot -n 300 | grep -i -E "modeld|exec"',
                 'grep -h "modeld" /data/log/swaglog* 2>/dev/null | tail -30',
                 'ls -l /data/openpilot/selfdrive/modeld/modeld.py',
                 'free -m'])

    # ---- 6. modeld 在跑但摄像头帧没来
    if hz('roadCameraState') < 1.0 and hz('wideRoadCameraState') < 1.0:
        return ('E_CAM_NOFRAME', 'modeld 在跑，但 roadCameraState 没有帧：摄像头流空转',
                ['roadCameraState Hz=%.2f' % hz('roadCameraState'),
                 'wideRoadCameraState Hz=%.2f' % hz('wideRoadCameraState'),
                 'visionipc streams=%s' % (streams.get('streams') or '空')],
                ['journalctl -u openpilot -n 200 | grep -i camerad',
                 'dmesg | tail -40'])

    # ---- 7. 有摄像头帧但没 modelV2
    if hz('modelV2') < 0.5:
        fd = fidelta('roadCameraState')
        ev = ['roadCameraState Hz=%.2f frameId 增量=%s' % (hz('roadCameraState'), fd),
              'modelV2 Hz=%.2f' % hz('modelV2'),
              rst_ev('modeld'),
              'modeld 进程: %s' % (procs.get('modeld', {}).get('instances') or '无'),
              'visionipc streams=%s' % (streams.get('streams') or '空')]
        for k in ('models loaded', 'vision stream set up', 'connected main cam', 'no frame',
                  'OpenCL', 'CL context', 'Traceback'):
            if k in loghits:
                ev.append('日志[%s]: %s' % (k, loghits[k][0]))
        return ('E_MODEL_NO_OUT', 'modeld 在跑、摄像头有帧，但 modelV2 不出：卡在推理或发布',
                ev,
                ['grep -h -E "modeld|CL context|models loaded" /data/log/swaglog* | tail -30',
                 'top -b -n1 | head -20',
                 'journalctl -u openpilot -n 200 | grep -i -E "modeld|tinydgrad|opencl"'])

    # ---- 8. modelV2 有但控制链没走
    if hz('carControl') < 0.5:
        return ('E_NO_CARCONTROL', 'modelV2 正常，但 carControl 不发布：controlsd/plannerd 侧断',
                ['modelV2 Hz=%.2f' % hz('modelV2'),
                 'carControl Hz=%.2f' % hz('carControl'),
                 'controlsd 进程: %s' % (procs.get('controlsd', {}).get('found')),
                 'carState Hz=%.2f' % hz('carState')],
                ['journalctl -u openpilot -n 200 | grep -i -E "controlsd|plannerd"',
                 'grep -h "controlsd" /data/log/swaglog* | tail -20'])

    # ---- 9. 全链路通
    return ('OK', '全链路通畅：cam -> model -> plan -> control -> can 都有数据',
            ['modelV2 Hz=%.2f' % hz('modelV2'),
             'carControl Hz=%.2f' % hz('carControl'),
             'carState Hz=%.2f' % hz('carState'),
             'sendcan Hz=%.2f' % hz('sendcan')],
            [])


# ---------------------------------------------------------------- 输出
def render(report):
    L = []
    L.append('=' * 78)
    L.append('openpilot 链路诊断   %s' % time.strftime('%Y-%m-%d %H:%M:%S'))
    L.append('=' * 78)

    v = report['verdict']
    L.append('')
    L.append('【结论】%s  %s' % (v['code'], v['title']))
    for e in v['evidence']:
        L.append('    - %s' % e)
    if v['next']:
        L.append('【下一步】')
        for c in v['next']:
            L.append('    $ %s' % c)

    L.append('')
    L.append('-- L0 环境 ----------------------------------------------------')
    for it in report['static']['items']:
        mark = {'ok': 'OK  ', 'fail': 'FAIL', 'warn': 'WARN', 'info': '    '}.get(it['status'], '    ')
        L.append('  [%s] %-28s %s%s' % (mark, it['name'], it['value'],
                                        ('  # ' + it['note']) if it.get('note') else ''))
    for p in report['static']['problems']:
        L.append('  !! %s' % p)

    L.append('')
    L.append('-- L1 点火 / panda --------------------------------------------')
    ig = report['ignition']
    L.append('  started = %s' % ig.get('started'))
    L.append('  carParams.brand = %s' % ig.get('carParams_brand'))
    if not ig.get('panda'):
        L.append('  pandaStates: 空')
    for p in ig.get('panda', []):
        L.append('  panda %-10s ignitionLine=%-5s ignitionCan=%-5s controlsAllowed=%-5s '
                 'safety=%s rxErr=%d txErr=%d'
                 % (p['pandaType'], p['ignitionLine'], p['ignitionCan'],
                    p['controlsAllowed'], p['safetyModel'], p['canRxError'], p['canTxError']))

    L.append('')
    L.append('-- L2 进程 ----------------------------------------------------')
    for k, info in report['procs'].items():
        if info['found']:
            inst = info['instances'][0]
            L.append('  [ OK ] %-12s pid=%-7d up=%-8.0fs state=%s wchan=%s  %s' %
                     (k, inst['pid'], max(0.0, inst['uptime_s']),
                      inst.get('state', '?') or '?', inst.get('wchan', '') or '-', info['desc']))
        else:
            L.append('  [ -- ] %-12s 未运行                    %s' % (k, info['desc']))
    rs = report.get('restarts', {})
    if rs.get('dead') or rs.get('watchdog'):
        L.append('  重启统计（swaglog 近期）: is_dead=%s watchdog=%s'
                 % (rs.get('dead') or '{}', rs.get('watchdog') or '{}'))

    L.append('')
    L.append('-- L3 摄像头 visionipc ----------------------------------------')
    st = report['streams']
    if st.get('ok'):
        L.append('  streams: %s' % (st.get('streams') or '空'))
        for d in st.get('detail', []):
            if d['present']:
                L.append('    + %s (%d)' % (d['name'], d['value']))
    else:
        L.append('  不可用: %s' % st.get('error'))

    L.append('')
    L.append('-- L4 话题频率 ------------------------------------------------')
    tp = report['topics']
    if tp.get('ok'):
        L.append('  %-22s %8s %8s %10s  %s' % ('topic', 'Hz', 'frames', 'frameΔ', 'role'))
        for t, d in tp['topics'].items():
            L.append('  %-22s %8.2f %8d %10s  %s' %
                     (t, d['hz'], d['frames'],
                      ('-' if d['frame_delta'] is None else d['frame_delta']), d['role']))
    else:
        L.append('  不可用: %s' % tp.get('error'))

    L.append('')
    L.append('-- L5 日志命中 ------------------------------------------------')
    if report['loghits']:
        for k, hits in report['loghits'].items():
            L.append('  [%s]' % k)
            for h in hits[:3]:
                L.append('    %s' % h)
    else:
        L.append('  无命中')

    if report.get('pyspy'):
        L.append('')
        L.append('-- L6 Python 调用栈（py-spy）----------------------------------')
        for k, d in report['pyspy'].items():
            if d.get('ok'):
                L.append('  [%s]' % k)
                for ln in d['dump'].splitlines():
                    L.append('    %s' % ln)
            else:
                L.append('  [%s] 不可用: %s' % (k, d.get('error')))

    L.append('')
    L.append('=' * 78)
    return '\n'.join(L)


def report_to_json(report):
    slim = dict(report)
    # 去掉不可序列化的 SubMaster
    return slim


def run_once(secs=5.0, use_msgq=True, with_pyspy=False):
    static = probe_static()
    procs_raw = list_procs()
    procs = match_procs(procs_raw)
    streams = visionipc_streams()
    logs = log_tail()
    loghits = grep_logs(logs, LOG_KEYS)
    restarts = probe_restarts(logs)

    pyspy = {}
    if with_pyspy:
        for key in ('modeld', 'camerad', 'card', 'controlsd'):
            inst = procs.get(key, {}).get('instances') or []
            if inst:
                pyspy[key] = pyspy_dump(inst[0]['pid'])

    topics = {'ok': False, 'error': '跳过（--no-msgq）', 'topics': {}}
    ignition = {'panda': [], 'started': None, 'carParams_brand': None}
    if use_msgq:
        topics = probe_topics(secs)
        if topics.get('ok'):
            smoke = topics.pop('sm', None)
            if smoke is not None:
                ignition = probe_panda(smoke)

    code, title, ev, nxt = decide(static, ignition, procs, streams, topics, loghits, restarts)
    return {
        'ts': time.time(),
        'verdict': {'code': code, 'title': title, 'evidence': ev, 'next': nxt},
        'static': static,
        'ignition': ignition,
        'procs': procs,
        'streams': streams,
        'topics': topics,
        'loghits': loghits,
        'restarts': restarts,
        'pyspy': pyspy,
    }


def main():
    ap = argparse.ArgumentParser(description='openpilot 全链路阻塞诊断器')
    ap.add_argument('--secs', type=float, default=5.0, help='话题采样时长（秒），默认 5')
    ap.add_argument('--json', default=None, help='把结果写成 json 到指定路径')
    ap.add_argument('--save', action='store_true', help='同时写 /data/media/0/chain_report.txt')
    ap.add_argument('--watch', action='store_true', help='每 3 秒刷新')
    ap.add_argument('--no-msgq', action='store_true', help='只做静态层')
    ap.add_argument('--pyspy', action='store_true', help='对 modeld/camerad/card/controlsd 做 py-spy 调用栈 dump')
    args = ap.parse_args()

    if args.watch:
        try:
            while True:
                rep = run_once(max(1.0, args.secs), not args.no_msgq, args.pyspy)
                sys.stdout.write('\033[H\033[J')
                sys.stdout.write(render(rep))
                sys.stdout.flush()
                time.sleep(3)
        except KeyboardInterrupt:
            return 0

    rep = run_once(max(0.5, args.secs), not args.no_msgq, args.pyspy)
    text = render(rep)
    print(text)

    if args.json:
        try:
            with open(args.json, 'w', encoding='utf-8') as f:
                json.dump(report_to_json(rep), f, ensure_ascii=False, indent=2, default=str)
            print('\n[json] %s' % args.json)
        except Exception as e:
            print('\n[json] 写入失败: %s' % e)

    if args.save:
        for p in ('/data/media/0/chain_report.txt', os.path.join(BASE, 'chain_report.txt')):
            try:
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(text)
                print('[save] %s' % p)
                break
            except Exception:
                continue

    return 0 if rep['verdict']['code'] == 'OK' else 1


if __name__ == '__main__':
    sys.exit(main())
