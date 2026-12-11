#!/usr/bin/env python3
"""
analyze_carrot_recording.py —— 分析 carrot(8894) 网页记录功能产出的 recording_*.jsonl

用法:
  .venv/bin/python tools/analyze_carrot_recording.py selfdrive/carrot/recording_*.jsonl
  .venv/bin/python tools/analyze_carrot_recording.py --summary-only <files>

判定重点(行车控车验证):
  1. 是否真的跑过车      -> vEgo_max > 1.0 m/s 且 行驶帧数 > 30
  2. 按键/使能是否到位    -> selfdriveState.enabled/active 占比
  3. 是否真的下发扭矩    -> carControl.torque / torqueOutputCan 非零帧数
  4. EPS 是否响应        -> carState.steeringTorqueEps 绝对最大值
  5. 角度环是否在工作    -> controlsState.latState.active + output 非零
  6. CAN 是否健康        -> canError 出现帧数(若字段存在)
"""
import json
import sys
import glob
import os
import math
from collections import Counter


def pct(x, n):
    return 0.0 if n == 0 else 100.0 * x / n


def q(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round(p * (len(s) - 1)))))
    return s[i]


def analyze(path, verbose=True):
    n = 0
    t0 = None
    t1 = None
    frames = []

    vego = []
    gears = Counter()
    sd_state = Counter()
    lat_state = Counter()
    long_state = Counter()

    sd_enabled = 0
    sd_active = 0
    sd_engageable = 0
    cc_enabled = 0
    cc_lat_active = 0
    cc_long_active = 0

    torque = []
    torque_out = []
    steer_eps = []
    steer_tq = []
    lat_out = []
    lat_des_angle = []
    curv_des = []
    can_err = 0
    can_err_max = 0

    svc_bad = Counter()

    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            n += 1
            t = d.get("recv_time")
            if t is not None:
                if t0 is None:
                    t0 = t
                t1 = t
            if d.get("frame") is not None:
                frames.append(d["frame"])

            svc = d.get("services") or {}
            for name, st in svc.items():
                if not st.get("alive", True) or not st.get("valid", True):
                    svc_bad[name] += 1

            cs = d.get("carState") or {}
            v = cs.get("vEgo")
            if isinstance(v, (int, float)):
                vego.append(float(v))
            g = cs.get("gearShifter")
            if g is not None:
                gears[str(g)] += 1
            e = cs.get("steeringTorqueEps")
            if isinstance(e, (int, float)):
                steer_eps.append(float(e))
            st = cs.get("steeringTorque")
            if isinstance(st, (int, float)):
                steer_tq.append(float(st))
            ce = cs.get("canErrorCounter")
            if isinstance(ce, (int, float)):
                if ce > 0:
                    can_err += 1
                can_err_max = max(can_err_max, int(ce))

            ss = d.get("selfdriveState") or {}
            if ss.get("state") is not None:
                sd_state[str(ss["state"])] += 1
            sd_enabled += 1 if ss.get("enabled") else 0
            sd_active += 1 if ss.get("active") else 0
            sd_engageable += 1 if ss.get("engageable") else 0

            ctl = d.get("carControl") or {}
            cc_enabled += 1 if ctl.get("enabled") else 0
            cc_lat_active += 1 if ctl.get("latActive") else 0
            cc_long_active += 1 if ctl.get("longActive") else 0
            tq = ctl.get("torque")
            if isinstance(tq, (int, float)):
                torque.append(float(tq))
            to = ctl.get("torqueOutputCan")
            if isinstance(to, (int, float)):
                torque_out.append(float(to))
            if ctl.get("longControlState") is not None:
                long_state[str(ctl["longControlState"])] += 1

            cst = d.get("controlsState") or {}
            ls = cst.get("latState") or {}
            if ls.get("type") is not None:
                lat_state[str(ls["type"])] += 1
            o = ls.get("output")
            if isinstance(o, (int, float)):
                lat_out.append(float(o))
            a = ls.get("steeringAngleDesiredDeg")
            if isinstance(a, (int, float)):
                lat_des_angle.append(float(a))
            dc = cst.get("desiredCurvature")
            if isinstance(dc, (int, float)):
                curv_des.append(float(dc))

    nz = lambda xs: sum(1 for x in xs if abs(x) > 1e-9)
    moving = sum(1 for v in vego if v > 1.0)
    dur = (t1 - t0) if (t0 is not None and t1 is not None) else 0.0
    hz = (n / dur) if dur > 0 else 0.0

    res = {
        "file": os.path.basename(path),
        "size_mb": round(os.path.getsize(path) / 1048576.0, 2),
        "rows": n,
        "dur_s": round(dur, 1),
        "hz": round(hz, 2),
        "frame_gaps": (max(frames) - min(frames) + 1 - len(frames)) if frames else 0,
        "vEgo_max": round(max(vego), 2) if vego else 0.0,
        "vEgo_p95": round(q(vego, 0.95), 2),
        "moving_frames": moving,
        "gears": dict(gears),
        "sd_state": dict(sd_state),
        "sd_enabled": sd_enabled,
        "sd_active": sd_active,
        "sd_engageable": sd_engageable,
        "cc_enabled": cc_enabled,
        "cc_latActive": cc_lat_active,
        "cc_longActive": cc_long_active,
        "lat_type": dict(lat_state),
        "long_state": dict(long_state),
        "torque_nonzero": nz(torque),
        "torque_max": round(max((abs(x) for x in torque), default=0.0), 3),
        "torque_out_nonzero": nz(torque_out),
        "torque_out_max": round(max((abs(x) for x in torque_out), default=0.0), 3),
        "lat_out_nonzero": nz(lat_out),
        "lat_out_max": round(max((abs(x) for x in lat_out), default=0.0), 3),
        "steerEps_absmax": round(max((abs(x) for x in steer_eps), default=0.0), 2),
        "steerEps_nonzero": nz(steer_eps),
        "steerTorque_absmax": round(max((abs(x) for x in steer_tq), default=0.0), 2),
        "can_error_frames": can_err,
        "can_error_max": can_err_max,
        "svc_dead_frames": dict(svc_bad.most_common(6)),
    }

    if verbose:
        print("=" * 74)
        print(f"文件: {res['file']}  {res['size_mb']} MB  {res['rows']} 行  "
              f"{res['dur_s']}s  {res['hz']} Hz  缺帧={res['frame_gaps']}")
        print(f"车速: max={res['vEgo_max']} m/s ({res['vEgo_max']*3.6:.1f} km/h)  "
              f"p95={res['vEgo_p95']}  行驶帧(>1m/s)={res['moving_frames']}")
        print(f"挡位: {res['gears']}")
        print(f"selfdriveState: state={res['sd_state']}")
        print(f"  enabled={res['sd_enabled']} ({pct(res['sd_enabled'],n):.1f}%)  "
              f"active={res['sd_active']} ({pct(res['sd_active'],n):.1f}%)  "
              f"engageable={res['sd_engageable']}")
        print(f"carControl: enabled={res['cc_enabled']} ({pct(res['cc_enabled'],n):.1f}%)  "
              f"latActive={res['cc_latActive']} ({pct(res['cc_latActive'],n):.1f}%)  "
              f"longActive={res['cc_longActive']}")
        print(f"latState: {res['lat_type']}   longControlState: {res['long_state']}")
        print(f"扭矩: torque非零={res['torque_nonzero']} max|{res['torque_max']}|  "
              f"torqueOutputCan非零={res['torque_out_nonzero']} max|{res['torque_out_max']}|")
        print(f"角度环: latState.output非零={res['lat_out_nonzero']} max|{res['lat_out_max']}|")
        print(f"EPS反馈: steeringTorqueEps |max|={res['steerEps_absmax']} 非零帧={res['steerEps_nonzero']}  "
              f"| 手打 steeringTorque |max|={res['steerTorque_absmax']}")
        print(f"CAN: 错误帧={res['can_error_frames']} 峰值计数={res['can_error_max']}")
        if res["svc_dead_frames"]:
            print(f"服务异常帧: {res['svc_dead_frames']}")

    # 结论
    if verbose:
        print("-" * 74)
        if res["vEgo_max"] < 0.5:
            print("结论: 全程静止（未跑车），无法用于控车验证。")
        else:
            ok_tq = res["torque_nonzero"] > 0 and res["torque_out_max"] > 0.01
            ok_eps = res["steerEps_absmax"] > 0.5 or res["steerEps_nonzero"] > 5
            ok_lat = res["cc_latActive"] > 0
            print("结论: 有行驶数据。")
            print(f"  latActive 下发: {'是' if ok_lat else '否'}   "
                  f"扭矩下发: {'是' if ok_tq else '否'}   "
                  f"EPS 有响应: {'是' if ok_eps else '否'}")
            if ok_lat and not ok_tq:
                print("  -> 激活了但扭矩为 0：查 carcontroller 判据 / EPS2 ADAS_Available / 0x193 NPilot_SysState。")
            elif ok_lat and ok_tq and not ok_eps:
                print("  -> 扭矩已下发但 EPS 无反馈：查 0x0B1 透传与 bus 转发、EPS 是否接受 ADAS 请求。")
            elif ok_lat and ok_tq and ok_eps:
                print("  -> 全链路通，可进入控车质量评估（横向跟踪误差/振荡）。")
    return res


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    verbose = "--summary-only" not in sys.argv
    if not args:
        args = sorted(glob.glob("selfdrive/carrot/recording_*.jsonl"), key=os.path.getmtime)
    files = []
    for a in args:
        files.extend(sorted(glob.glob(a), key=os.path.getmtime))
    if not files:
        print("没有匹配的 recording_*.jsonl")
        return 2
    rows = [analyze(f, verbose) for f in files]
    if not verbose:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    print("=" * 74)
    any_move = any(r["vEgo_max"] >= 0.5 for r in rows)
    any_tq = any(r["torque_out_max"] > 0.01 for r in rows)
    print(f"汇总: {len(rows)} 个文件, 有行驶数据={'是' if any_move else '否'}, "
          f"有扭矩下发={'是' if any_tq else '否'}")
    return 0 if (any_move and any_tq) else 1


if __name__ == "__main__":
    sys.exit(main())
