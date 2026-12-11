#!/usr/bin/env python3
"""
dash_record.py -- 把 8894 仪表板的 SSE 流完整落地成 JSONL + CSV

用途：开车验证控车时，一边看页面一边把数据存下来。页面刷新会丢历史，
本脚本抓的是同一份 SSE 数据（服务端 extract_state 的产物），存成文件就能复盘。

特点：
  - 只读 HTTP，不订阅 cereal，不影响 openpilot 任何进程
  - 断线自动重连，重连事件写进日志
  - 双份输出：JSONL（全字段，逐帧）+ CSV（关键列，方便 Excel/时序图）
  - 默认 5Hz 抽样，避免 50Hz 全量把盘写满
  - Ctrl-C 结束打印汇总：各服务 alive 比例、ACC/LCC 出现帧数、最长丢帧间隔

用法（车上）：
  cd /home/sxq/zuixin && .venv/bin/python tools/dash_record.py
  .venv/bin/python tools/dash_record.py --hz 10 --duration 1800
  .venv/bin/python tools/dash_record.py --out /data/media/0 --tag drive1

默认值：
  --url  http://127.0.0.1:8894/stream
  --out  /data/media/0
  --hz   5.0
  --tag  rec_<HHMMSS>

退出码：0 正常；1 连不上 8894
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request

CSV_COLS = [
    "t_local", "monotime", "frame",
    "vEgo", "vEgoRaw", "aEgo", "steeringAngleDeg", "steeringTorque",
    "steeringTorqueEps", "steeringPressed", "gearShifter",
    "cruiseAvailable", "cruiseEnabled", "cruiseSpeed", "latEnabled",
    "lccButton", "epsActive", "gearPos",
    "sdEnabled", "sdActive", "sdState", "alert1", "alert2",
    "ctlCurvature", "ctlDesiredCurvature", "ctlLatState", "ctlLongState",
    "ccCurvature", "ccAccel", "ccLatActive", "ccLongActive", "ccTorque",
    "lpATarget", "lpHasLead", "lpLeadDRel", "lpSource",
    "alive_count", "alive_names",
]


def dget(d, *keys, default=None):
    """嵌套取字典值，任何一层缺失返回 default。"""
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k)
        if cur is None:
            return default
    return cur


def num(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8894/stream")
    ap.add_argument("--out", default="/data/media/0")
    ap.add_argument("--tag", default="")
    ap.add_argument("--hz", type=float, default=5.0, help="抽样频率（默认 5Hz）")
    ap.add_argument("--duration", type=float, default=0.0, help="记录时长秒，0 = 不限")
    ap.add_argument("--no-jsonl", action="store_true")
    args = ap.parse_args()

    tag = args.tag or ("rec_" + time.strftime("%H%M%S"))
    try:
        os.makedirs(args.out, exist_ok=True)
    except Exception as e:
        print("[FAIL] 建目录失败 %s: %s" % (args.out, e))
        return 1
    jsonl_path = os.path.join(args.out, tag + ".jsonl")
    csv_path = os.path.join(args.out, tag + ".csv")

    jsonl_f = None if args.no_jsonl else open(jsonl_path, "w", encoding="utf-8")
    csv_f = open(csv_path, "w", newline="", encoding="utf-8")
    csv_w = csv.writer(csv_f)
    csv_w.writerow(CSV_COLS)

    period = 1.0 / max(0.2, args.hz)
    t_start = time.time()
    next_write = 0.0
    last_frame = None
    max_gap = 0.0
    last_recv = None

    frames = 0
    written = 0
    reconnects = 0
    alive_stats = {}
    acc_on = 0
    lcc_on = 0
    eps_on = 0
    lat_on = 0
    alerts = {}
    max_vego = 0.0
    max_abs_curv = 0.0

    print("记录开始  8894 = %s" % args.url)
    print("  JSONL  -> %s" % ("(关闭)" if args.no_jsonl else jsonl_path))
    print("  CSV    -> %s" % csv_path)
    print("  抽样 %.1f Hz%s" % (args.hz, "，时长 %.0fs" % args.duration if args.duration else "，Ctrl-C 结束"))
    print("-" * 88)

    try:
        while True:
            if args.duration and time.time() - t_start >= args.duration:
                print("\n[INFO] 到达设定时长 %.0fs，停止" % args.duration)
                break

            try:
                resp = urllib.request.urlopen(args.url, timeout=15)
            except (urllib.error.URLError, OSError) as e:
                reconnects += 1
                print("[WARN] 连不上 8894（%s），3 秒后重连（第 %d 次）" % (e, reconnects))
                if reconnects >= 3:
                    print("[FAIL] 连续 3 次连不上，检查 dxs 进程：ps -ef | grep carrot[.]dxs")
                    break
                time.sleep(3)
                continue

            # 连上了，逐行读 SSE
            try:
                for raw in resp:
                    if args.duration and time.time() - t_start >= args.duration:
                        break
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if not payload:
                        continue
                    try:
                        d = json.loads(payload)
                    except Exception:
                        continue

                    frames += 1
                    now = time.time()
                    if last_recv is not None:
                        gap = now - last_recv
                        if gap > max_gap:
                            max_gap = gap
                    last_recv = now

                    # 抽样写盘
                    if now < next_write:
                        continue
                    next_write = now + period
                    written += 1

                    cs = d.get("carState") or {}
                    sd = d.get("selfdriveState") or {}
                    ctl = d.get("controlsState") or {}
                    cc = d.get("carControl") or {}
                    lp = d.get("longitudinalPlan") or {}
                    svc = d.get("services") or {}

                    alive = [k for k, v in svc.items() if isinstance(v, dict) and v.get("alive")]
                    for k in alive:
                        alive_stats[k] = alive_stats.get(k, 0) + 1

                    if cs.get("cruiseEnabled"):
                        acc_on += 1
                    if cs.get("lccButton"):
                        lcc_on += 1
                    if cs.get("epsActive"):
                        eps_on += 1
                    if cs.get("latEnabled"):
                        lat_on += 1
                    max_vego = max(max_vego, num(cs.get("vEgo")))
                    max_abs_curv = max(max_abs_curv, abs(num(cc.get("curvature"))))
                    a1 = str(sd.get("alertText1") or "")
                    if a1:
                        alerts[a1] = alerts.get(a1, 0) + 1

                    row = [
                        round(now - t_start, 3), d.get("monotime"), d.get("frame"),
                        num(cs.get("vEgo")), num(cs.get("vEgoRaw")), num(cs.get("aEgo")),
                        num(cs.get("steeringAngleDeg")), num(cs.get("steeringTorque")),
                        num(cs.get("steeringTorqueEps")), cs.get("steeringPressed"),
                        cs.get("gearShifter"),
                        cs.get("cruiseAvailable"), cs.get("cruiseEnabled"),
                        round(num(cs.get("cruiseSpeed")) * 3.6, 2), cs.get("latEnabled"),
                        cs.get("lccButton"), cs.get("epsActive"), cs.get("gearPos"),
                        sd.get("enabled"), sd.get("active"), sd.get("state"),
                        sd.get("alertText1"), sd.get("alertText2"),
                        round(num(ctl.get("curvature")), 6), round(num(ctl.get("desiredCurvature")), 6),
                        ctl.get("latState"), ctl.get("longControlState"),
                        round(num(cc.get("curvature")), 6), round(num(cc.get("accel")), 4),
                        cc.get("latActive"), cc.get("longActive"), round(num(cc.get("torque")), 4),
                        round(num(lp.get("aTarget")), 4), lp.get("hasLead"),
                        round(num(dget(lp, "leadOne", "dRel", default=0.0)), 2), lp.get("source"),
                        len(alive), "|".join(sorted(alive)),
                    ]
                    csv_w.writerow(row)
                    csv_f.flush()

                    if jsonl_f:
                        jsonl_f.write(payload + "\n")
                        jsonl_f.flush()

                    # 控制台低频回显
                    if written % max(1, int(args.hz * 2)) == 0:
                        print("t=%-6.1f frame=%-7s v=%-5.1f acc=%s lcc=%s eps=%s lat=%s curv=%+.4f alive=%d/10 %s" % (
                            now - t_start, str(d.get("frame")), num(cs.get("vEgo")),
                            "1" if cs.get("cruiseEnabled") else "0",
                            "1" if cs.get("lccButton") else "-",
                            "1" if cs.get("epsActive") else "-",
                            "1" if cs.get("latEnabled") else "-",
                            num(cc.get("curvature")), len(alive),
                            str(sd.get("alertText1") or "")[:24]))

            except KeyboardInterrupt:
                raise
            except Exception as e:
                reconnects += 1
                print("[WARN] 流中断（%s: %s），2 秒后重连" % (type(e).__name__, e))
                time.sleep(2)
                continue

    except KeyboardInterrupt:
        print("\n[INFO] 收到 Ctrl-C，停止记录")

    if jsonl_f:
        jsonl_f.close()
    csv_f.close()

    # ---------------- 汇总 ----------------
    dur = time.time() - t_start
    print("=" * 88)
    print("汇总  时长 %.1fs   收到帧 %d   落盘 %d（%.1f Hz 抽样）   重连 %d 次" % (
        dur, frames, written, written / max(0.1, dur), reconnects))
    print("  最长帧间隔        = %.2fs%s" % (max_gap, "   <-- 超过 1s 说明有过卡顿/断流" if max_gap > 1.0 else ""))
    print("  vEgo 最高         = %.1f m/s (%.1f kph)" % (max_vego, max_vego * 3.6))
    print("  carControl.curv   = %.4f（绝对值最大）" % max_abs_curv)
    print("  cruiseEnabled 帧  = %d  (%.1f%%)" % (acc_on, 100.0 * acc_on / max(1, written)))
    print("  lccButton 帧      = %d  (%.1f%%)%s" % (lcc_on, 100.0 * lcc_on / max(1, written),
                                                   "   <-- 字段缺失，请先打 patch_dxs_lcc_fields.py" if lcc_on == 0 else ""))
    print("  epsActive 帧      = %d  (%.1f%%)" % (eps_on, 100.0 * eps_on / max(1, written)))
    print("  latEnabled 帧     = %d  (%.1f%%)" % (lat_on, 100.0 * lat_on / max(1, written)))
    if alive_stats:
        print("  各服务 alive 比例：")
        for k in sorted(alive_stats):
            print("     %-22s %5.1f%%" % (k, 100.0 * alive_stats[k] / max(1, written)))
    if alerts:
        print("  出现过的告警：")
        for k, v in sorted(alerts.items(), key=lambda x: -x[1]):
            print("     %-40s %d 次" % (k[:40], v))
    print("  文件：")
    if not args.no_jsonl:
        print("     %s" % jsonl_path)
    print("     %s" % csv_path)
    print("=" * 88)
    return 0


if __name__ == "__main__":
    sys.exit(main())
