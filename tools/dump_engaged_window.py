#!/usr/bin/env python3
"""
dump_engaged_window.py —— 从 carrot(8894) recording_*.jsonl 里切出 selfdriveState.enabled 的窗口，逐帧/抽样打印链路关键量。

用法:
  .venv/bin/python tools/dump_engaged_window.py selfdrive/carrot/recording_20261130_001504.jsonl
  .venv/bin/python tools/dump_engaged_window.py --every 5 --max 60 <file>
"""
import json
import sys
from collections import Counter


def g(d, *path, default=None):
    cur = d
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            return default
        cur = cur[p]
    return cur


def main():
    argv = sys.argv[1:]
    every = 1
    maxrows = 999
    files = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--every":
            every = int(argv[i + 1]); i += 2
        elif a == "--max":
            maxrows = int(argv[i + 1]); i += 2
        else:
            files.append(a); i += 1
    if not files:
        print("需要 recording_*.jsonl 路径")
        return 2

    for path in files:
        rows = []
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
        if not rows:
            print(f"{path}: 空")
            continue

        eng = [r for r in rows if g(r, "selfdriveState", "enabled")]
        print("=" * 120)
        print(f"文件 {path}  总帧 {len(rows)}  激活帧 {len(eng)}")
        if not eng:
            print("无激活窗口。")
            continue

        # 激活窗口边界
        idx = [k for k, r in enumerate(rows) if g(r, "selfdriveState", "enabled")]
        print(f"激活帧区间: 第一帧 idx={idx[0]} (t={rows[idx[0]].get('recv_time')})  "
              f"末帧 idx={idx[-1]}  跨 {idx[-1]-idx[0]+1} 帧")

        # 激活窗口内的分布统计
        lat_active = sum(1 for r in eng if g(r, "controlsState", "latState", "active"))
        eps_active = sum(1 for r in eng if g(r, "carState", "epsActive"))
        lat_enabled = sum(1 for r in eng if g(r, "carState", "latEnabled"))
        tq_nz = sum(1 for r in eng if abs(g(r, "carControl", "torque", default=0.0) or 0.0) > 1e-9)
        out_nz = sum(1 for r in eng if abs(g(r, "controlsState", "latState", "output", default=0.0) or 0.0) > 1e-9)
        des_nz = sum(1 for r in eng if abs(g(r, "controlsState", "desiredCurvature", default=0.0) or 0.0) > 1e-6)
        sad = Counter()
        for r in eng:
            a1 = g(r, "carState", "steeringAngleDeg")
            a2 = g(r, "controlsState", "latState", "steeringAngleDesiredDeg")
            if a1 is None or a2 is None:
                sad["missing"] += 1
            elif abs(a1 - a2) < 0.01:
                sad["same"] += 1
            else:
                sad["diff"] += 1
        print(f"激活帧内: latState.active={lat_active}  epsActive={eps_active}  "
              f"latEnabled={lat_enabled}  torque非零={tq_nz}  latState.output非零={out_nz}  "
              f"desiredCurvature非零={des_nz}")
        print(f"激活帧内 转向角 vs 目标角: {dict(sad)}")

        # 逐帧/抽样
        hdr = ("idx frame t        v(km/h) gear sd_en latAct tq    tqCAN latOut  cur    desCur  angCur angDes  epsA latEn "
               "topts")
        print(hdr)
        shown = 0
        for k in idx:
            if (k - idx[0]) % every:
                continue
            if shown >= maxrows:
                break
            r = rows[k]
            cs = r.get("carState") or {}
            ctl = r.get("carControl") or {}
            cst = r.get("controlsState") or {}
            ls = cst.get("latState") or {}
            v = (cs.get("vEgo") or 0.0) * 3.6
            print(f"{k:5d} {r.get('frame'):5} {r.get('recv_time'):12.3f} {v:6.1f} "
                  f"{str(cs.get('gearShifter'))[:6]:6} "
                  f"{1 if g(r,'selfdriveState','enabled') else 0}     "
                  f"{1 if ctl.get('latActive') else 0}      "
                  f"{float(ctl.get('torque') or 0.0):5.3f} "
                  f"{float(ctl.get('torqueOutputCan') or 0.0):5.3f} "
                  f"{float(ls.get('output') or 0.0):7.4f} "
                  f"{float(cst.get('curvature') or 0.0):7.5f} "
                  f"{float(cst.get('desiredCurvature') or 0.0):7.5f} "
                  f"{float(cs.get('steeringAngleDeg') or 0.0):6.1f} "
                  f"{float(ls.get('steeringAngleDesiredDeg') or 0.0):6.1f} "
                  f"{1 if cs.get('epsActive') else 0}    "
                  f"{1 if cs.get('latEnabled') else 0}    "
                  f"{(g(r,'lateralPlan','latDebugText') or '')[:70]}")
            shown += 1

        # 关键判据文本取样
        print("-" * 120)
        dbg = Counter()
        for r in eng:
            t = g(r, "lateralPlan", "latDebugText") or ""
            dbg[t[:110]] += 1
        for t, c in dbg.most_common(5):
            print(f"[{c:4d}x] {t}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
