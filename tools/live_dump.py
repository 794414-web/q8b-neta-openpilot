#!/usr/bin/env python3
"""openpilot 链路实时取证：把 cam -> model -> plan -> control -> CAN 五段
的真实内容打印出来，用于判断"到底哪一段没数据"。

用法（车上）：
    .venv/bin/python tools/live_dump.py --secs 5
    .venv/bin/python tools/live_dump.py --secs 5 --every 5      # 每 5 帧打一组
    .venv/bin/python tools/live_dump.py --secs 5 --json          # 输出 JSON

判据：
  * modelV2.frameId 不增          -> modeld 没出结果（推理堵塞 / 模型没加载）
  * laneLines 全空且 prob 全 0    -> 模型在跑但没识别出车道线（镜头/标定）
  * carControl.actuators 全 0 且 latActive=True -> 控制层出了 0 指令
  * sendcan 里没有 0x08E          -> CANPacker 没打包 / 没下发
  * selfdriveState.state=disabled -> 状态机没 enable，下游全部无效
"""
import argparse
import json
import time

SERVICES = [
  'deviceState', 'pandaStates', 'carState', 'carParams',
  'roadCameraState', 'wideRoadCameraState',
  'modelV2', 'drivingModelData', 'cameraOdometry',
  'longitudinalPlan', 'lateralPlan',
  'carControl', 'controlsState', 'selfdriveState',
  'sendcan', 'can',
]

ADDR_08E = 0x08E
ADDR_0B2 = 0x0B2
ADDR_0B1 = 0x0B1
ADDR_193 = 0x193


def mk_sm(messaging):
  for kw in ({'poll': 'iffresh'}, {'poll': 'immediate'}, {}):
    try:
      return messaging.SubMaster(SERVICES, **kw)
    except Exception:
      continue
  return messaging.SubMaster(['deviceState', 'pandaStates', 'carState',
                              'roadCameraState', 'modelV2', 'carControl'])


def pts_brief(pts, n=3):
  out = []
  for p in list(pts)[:n]:
    try:
      out.append([round(float(p.x), 2), round(float(p.y), 2), round(float(p.z), 2)])
    except Exception:
      try:
        out.append([round(float(x), 2) for x in list(p)[:3]])
      except Exception:
        pass
  return out


def decode_08e(dat):
  d = list(dat)
  if len(d) < 8:
    return {}
  return {
    'req': d[0] & 1,
    'ldp': (d[0] >> 1) & 7,
    'nnp_fault': (d[0] >> 4) & 7,
    'pilot_fault': d[1] & 7,
    'latType': (d[1] >> 3) & 0xF,
    'angle': round((((d[3] & 0x3F) << 8) | d[4]) * 0.1 - 720.0, 2) if len(d) > 4 else None,
    'counter': d[6] & 0x0F,
    'checksum': d[7],
  }


def decode_0b2(dat):
  d = list(dat)
  if len(d) < 2:
    return {}
  return {'av': d[0] & 1, 'act': (d[0] >> 1) & 1, 'mot_raw': d[1]}


def find_frame(frames, addr):
  for f in frames:
    try:
      if int(f.address) == addr:
        return f
    except Exception:
      pass
  return None


def snapshot(sm, messaging):
  rec = {}

  ds = sm['deviceState']
  rec['deviceState'] = {'started': bool(ds.started), 'deviceType': str(ds.deviceType)}

  try:
    ps = sm['pandaStates'][0] if len(sm['pandaStates']) else None
    if ps is not None:
      rec['panda'] = {
        'type': str(ps.pandaType), 'ignitionLine': bool(ps.ignitionLine),
        'ignitionCan': bool(ps.ignitionCan), 'controlsAllowed': bool(ps.controlsAllowed),
        'safetyModel': str(ps.safetyModel), 'safetyParam': int(ps.safetyParam),
        'faults': [str(x) for x in ps.faults],
      }
  except Exception as e:
    rec['panda'] = {'error': str(e)}

  try:
    rc = sm['roadCameraState']
    rec['roadCameraState'] = {'frameId': int(rc.frameId), 't': int(rc.timestampSof)}
  except Exception as e:
    rec['roadCameraState'] = {'error': str(e)}

  try:
    mv = sm['modelV2']
    probs = [round(float(x), 3) for x in mv.laneLineProbs]
    lanes = []
    for i, ln in enumerate(mv.laneLines):
      xs = list(ln.x)
      ys = list(ln.y)
      n = min(len(xs), len(ys))
      lanes.append({
        'i': i,
        'prob': probs[i] if i < len(probs) else None,
        'n_pts': n,
        'pts': [[round(float(xs[j]), 2), round(float(ys[j]), 2)] for j in range(min(n, 3))],
        'x_last': round(float(xs[n - 1]), 2) if n else None,
      })
    edges = []
    for i, e in enumerate(mv.roadEdges):
      exs, eys = list(e.x), list(e.y)
      n = min(len(exs), len(eys))
      edges.append({'i': i, 'n_pts': n,
                    'pts': [[round(float(exs[j]), 2), round(float(eys[j]), 2)]
                            for j in range(min(n, 2))]})
    rec['modelV2'] = {
      'frameId': int(mv.frameId),
      'exec_ms': round(float(mv.modelExecutionTime) * 1000.0, 2),
      'drop_pct': round(float(mv.frameDropPerc), 3),
      'n_laneLines': len(mv.laneLines),
      'laneLineProbs': probs,
      'lanes': lanes,
      'n_roadEdges': len(mv.roadEdges),
      'roadEdges': edges,
      'velocity': [round(float(v), 2) for v in list(mv.velocity)[:3]],
      'action': [round(float(a), 4) for a in list(mv.action)[:2]],
    }
  except Exception as e:
    rec['modelV2'] = {'error': str(e)}

  try:
    lp = sm['lateralPlan']
    rec['lateralPlan'] = {
      'laneWidth': round(float(lp.laneWidth), 3),
      'useLaneLines': bool(lp.useLaneLines),
      'mpcSolutionValid': bool(lp.mpcSolutionValid),
      'laneChangeState': str(lp.laneChangeState),
      'desire': str(lp.desire),
      'curvatures': [round(float(x), 6) for x in list(lp.curvatures)[:4]],
      'psis': [round(float(x), 5) for x in list(lp.psis)[:4]],
      'dPath_first3': [round(float(x), 3) for x in list(lp.dPathPoints)[:3]],
      'n_dPath': len(lp.dPathPoints),
      'solver_ms': round(float(lp.solverExecutionTime) * 1000.0, 2),
      'latDebugText': str(lp.latDebugText),
    }
  except Exception as e:
    rec['lateralPlan'] = {'error': str(e)}

  try:
    gp = sm['longitudinalPlan']
    rec['longitudinalPlan'] = {
      'shouldStop': bool(gp.shouldStop),
      'speeds': [round(float(x), 2) for x in list(gp.speeds)[:4]],
      'accels': [round(float(x), 3) for x in list(gp.accels)[:4]],
    }
  except Exception as e:
    rec['longitudinalPlan'] = {'error': str(e)}

  try:
    cc = sm['carControl']
    a = cc.actuators
    rec['carControl'] = {
      'enabled': bool(cc.enabled),
      'latActive': bool(cc.latActive), 'longActive': bool(cc.longActive),
      'currentCurvature': round(float(cc.currentCurvature), 6),
      'actuators': {
        'torque': round(float(a.torque), 4),
        'steeringAngleDeg': round(float(a.steeringAngleDeg), 3),
        'curvature': round(float(a.curvature), 6),
        'accel': round(float(a.accel), 4),
        'gas': round(float(a.gas), 4), 'brake': round(float(a.brake), 4),
        'torqueOutputCan': round(float(a.torqueOutputCan), 4),
        'longControlState': str(a.longControlState),
      },
      'leftBlinker': bool(cc.leftBlinker), 'rightBlinker': bool(cc.rightBlinker),
    }
  except Exception as e:
    rec['carControl'] = {'error': str(e)}

  try:
    ss = sm['selfdriveState']
    rec['selfdriveState'] = {
      'enabled': bool(ss.enabled), 'active': bool(ss.active),
      'state': str(ss.state), 'alertText1': str(ss.alertText1),
      'alertType': str(ss.alertType),
    }
  except Exception as e:
    rec['selfdriveState'] = {'error': str(e)}

  try:
    cs = sm['carState']
    rec['carState'] = {
      'vEgo': round(float(cs.vEgo), 2), 'vEgoRaw': round(float(cs.vEgoRaw), 2),
      'canValid': bool(cs.canValid), 'canTimeout': bool(cs.canTimeout),
      'gearShifter': str(cs.gearShifter),
      'steeringAngleDeg': round(float(cs.steeringAngleDeg), 1),
      'steeringPressed': bool(cs.steeringPressed),
      'gasPressed': bool(cs.gasPressed), 'brakePressed': bool(cs.brakePressed),
    }
  except Exception as e:
    rec['carState'] = {'error': str(e)}

  # 下发帧
  try:
    sc = sm['sendcan']
    f08e = find_frame(sc, ADDR_08E)
    f0b1 = find_frame(sc, ADDR_0B1)
    rec['sendcan'] = {
      'n': len(sc),
      'addrs': sorted(set(int(f.address) for f in sc)),
      '08E_hex': bytes(f08e.dat).hex().upper() if f08e is not None else None,
      '08E': decode_08e(f08e.dat) if f08e is not None else None,
      '0B1_hex': bytes(f0b1.dat).hex().upper() if f0b1 is not None else None,
    }
  except Exception as e:
    rec['sendcan'] = {'error': str(e)}

  # 车上原始帧
  try:
    cn = sm['can']
    f0b2 = find_frame(cn, ADDR_0B2)
    f193 = [f for f in cn if int(f.address) == ADDR_193]
    rec['can'] = {
      'n': len(cn),
      '0B2_hex': bytes(f0b2.dat).hex().upper() if f0b2 is not None else None,
      '0B2': decode_0b2(f0b2.dat) if f0b2 is not None else None,
      '193_srcs': [int(f.src) for f in f193],
      '193_n': len(f193),
    }
  except Exception as e:
    rec['can'] = {'error': str(e)}

  return rec


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument('--secs', type=float, default=5.0)
  ap.add_argument('--every', type=int, default=0, help='每 N 帧打一组（0=只在结束时打一组 + 统计）')
  ap.add_argument('--json', action='store_true')
  ap.add_argument('--out', default='')
  args = ap.parse_args()

  import cereal.messaging as messaging

  sm = mk_sm(messaging)
  sm.update(0)

  samples = []
  stat = {'modelV2': 0, 'carControl': 0, 'sendcan': 0, 'roadCameraState': 0,
          'longitudinalPlan': 0, 'lateralPlan': 0, 'can': 0}
  fid_first = {}
  fid_last = {}
  t0 = time.monotonic()
  i = 0
  while time.monotonic() - t0 < args.secs:
    sm.update(100)
    i += 1
    for t in ('modelV2', 'carControl', 'sendcan', 'roadCameraState',
              'longitudinalPlan', 'lateralPlan', 'can'):
      try:
        if sm.updated[t]:
          stat[t] += 1
      except Exception:
        pass
    try:
      f = int(sm['modelV2'].frameId)
      fid_first.setdefault('modelV2', f)
      fid_last['modelV2'] = f
    except Exception:
      pass
    if args.every and i % args.every == 0:
      samples.append(snapshot(sm, messaging))

  final = snapshot(sm, messaging)
  elapsed = max(1e-6, time.monotonic() - t0)

  result = {
    'elapsed_s': round(elapsed, 2),
    'updates': i,
    'hz': {k: round(v / elapsed, 2) for k, v in stat.items()},
    'modelV2_frameId': {'first': fid_first.get('modelV2'), 'last': fid_last.get('modelV2'),
                        'delta': (fid_last.get('modelV2', 0) - fid_first.get('modelV2', 0))
                                 if fid_first.get('modelV2') is not None else None},
    'final': final,
    'samples': samples,
  }

  text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
  if args.out:
    with open(args.out, 'w', encoding='utf-8') as fh:
      fh.write(text)
  print(text)
  return 0


if __name__ == '__main__':
  raise SystemExit(main())
