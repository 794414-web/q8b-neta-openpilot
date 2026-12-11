#!/usr/bin/env python3
"""8894 dashboard 服务状态核验：SSE 实收 + 总线独立探针 + 进程表"""
import sys, json, time, urllib.request

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8894

print('=' * 66)
print('[1] /stream SSE 实收（dashboard 自己看到的状态）')
print('=' * 66)
try:
    r = urllib.request.urlopen('http://127.0.0.1:%d/stream' % PORT, timeout=6)
    raw = r.readline().decode('utf-8', 'replace').strip()
    if raw.startswith('data: '):
        raw = raw[6:]
    d = json.loads(raw)
    print('  frame = %s' % d.get('frame'))
    svcs = d.get('services', {})
    ok = 0
    for k, v in svcs.items():
        a = v.get('alive'); va = v.get('valid'); fq = v.get('freqOk'); rf = v.get('recvFrame')
        if a:
            ok += 1
        print('  %-22s alive=%-5s valid=%-5s freqOk=%-5s recvFrame=%s' % (k, a, va, fq, rf))
    print('\n  -> alive 计数: %d / %d' % (ok, len(svcs)))
except Exception as e:
    print('  读取失败: %s %s' % (type(e).__name__, e))

print()
print('=' * 66)
print('[2] 总线独立探针（不经过 dashboard，直接 SubMaster）')
print('=' * 66)
try:
    sys.path.insert(0, '/home/sxq/zuixin')
    from cereal import messaging
    svcs = ['carState', 'controlsState', 'selfdriveState', 'longitudinalPlan',
            'lateralPlan', 'carControl', 'gpsLocationExternal', 'radarState',
            'liveTracks', 'deviceState']
    sm = messaging.SubMaster(svcs)
    t0 = time.monotonic()
    while time.monotonic() - t0 < 3.0:
        sm.update(100)
    ok = 0
    for s in svcs:
        alive = sm.alive.get(s)
        if alive:
            ok += 1
        print('  %-22s alive=%s' % (s, alive))
    print('\n  -> alive 计数: %d / %d' % (ok, len(svcs)))
except Exception as e:
    print('  探针失败: %s %s' % (type(e).__name__, e))

print()
print('=' * 66)
print('[3] 相关进程')
print('=' * 66)
import subprocess
out = subprocess.run(['ps', '-eo', 'pid,args'], capture_output=True, text=True).stdout
keys = ('selfdrive.card', 'controlsd', 'plannerd', 'selfdrive.carrot', 'manager.manager')
for line in out.splitlines():
    if any(k in line for k in keys):
        print('  ' + line.strip()[:110])

print()
print('=' * 66)
print('[4] 车辆控制状态')
print('=' * 66)
try:
    from openpilot.common.params import Params
    from cereal import car
    p = Params()
    for k in ('IsOffroad', 'OpenpilotEnabledToggle', 'Passive', 'CarParams'):
        try:
            v = p.get(k, '')
            if isinstance(v, bytes):
                v = v.decode('utf-8', 'replace')
            print('  %-24s = %s' % (k, str(v)[:80] if k != 'CarParams' else ('%d bytes' % len(v))))
        except Exception as e:
            print('  %-24s ERR %s' % (k, type(e).__name__))
except Exception as e:
    print('  Params 不可用: %s' % e)
