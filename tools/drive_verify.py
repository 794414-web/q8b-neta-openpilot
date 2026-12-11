#!/usr/bin/env python3
"""
drive_verify.py -- NETA 实车控车验证实时监控（只读，不发任何 CAN）

用途：开车验证 openpilot 控车时，一屏看全 6 个关键面：
  1. carState      vEgo / 档位 / 方向盘角
  2. cruiseState   acc_available / acc_enabled / cruise_speed / lccButton / gearPos
  3. selfdriveState enabled / active / state / alert
  4. pandaStates   safetyModel / faults / controlsAllowed / txBufferOverflow
  5. carControl    curvature / accel（OP 实发的控制量）
  6. 0x0B1         透传帧计数与字节一致性（bus130 原车 vs bus0 直通）

用法（车上）：
  cd /home/sxq/zuixin && .venv/bin/python tools/drive_verify.py
  .venv/bin/python tools/drive_verify.py --csv /data/media/0/drive_$(date +%H%M).csv
  .venv/bin/python tools/drive_verify.py --hz 2        # 打印频率
  .venv/bin/python tools/drive_verify.py --quiet       # 只打印状态变化和告警

判据速查（每阶段该看到什么，脚本里用 [OK]/[!!] 标注）：
  S0 静止挂 D 松刹车      acc_available=True
  S1 下按一次挂档         acc_enabled=True  cruise_speed=max(vEgo,30kph)  lccButton=True(YJDblClickLC=False 时)
  S2 上拨/取消            acc_enabled=False lccButton=False
  S3 按 LCC 键 / 自动拉起  cruiseState.epsActive=True  carControl.curvature 非 0
  S4 手搭方向盘测试揉盘    steeringAngleDeg 跟随 curvature，无 fault
  S5 踩刹车退出           active=False  controlsAllowed 保持 True（不锁死）

退出码：0 正常结束；2 panda 出现 fault；3 检测到 txBufferOverflow 增长
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from collections import deque

import cereal.messaging as messaging

SUB_LIST = [
    "carState",
    "controlsState",
    "selfdriveState",
    "pandaStates",
    "carControl",
    "longitudinalPlan",
]


def g(obj, name, default="NA"):
    """安全取字段，字段不存在返回 default 而不是抛异常。"""
    try:
        return getattr(obj, name)
    except Exception:
        return default


def fmt_bool(v):
    if v is True:
        return "1"
    if v is False:
        return "0"
    return str(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="", help="记录 CSV 路径，例：/data/media/0/drive.csv")
    ap.add_argument("--hz", type=float, default=2.0, help="打印频率 Hz（默认 2）")
    ap.add_argument("--quiet", action="store_true", help="只打印变化与告警")
    ap.add_argument("--no-can", action="store_true", help="不订阅 can（不看 0x0B1）")
    args = ap.parse_args()

    subs = list(SUB_LIST)
    if not args.no_can:
        subs.append("can")

    sm = messaging.SubMaster(subs)
    period = 1.0 / max(0.2, args.hz)
    t0 = time.time()
    next_print = 0.0

    # 汇总统计
    st = {
        "frames": 0,
        "fault_events": 0,
        "txovf_start": None,
        "txovf_end": None,
        "allowed_true": 0,
        "allowed_false": 0,
        "acc_enabled_frames": 0,
        "lcc_button_frames": 0,
        "eps_active_frames": 0,
        "curv_max": 0.0,
        "vego_max": 0.0,
        "b1_bus0": 0,
        "b1_bus130": 0,
        "b1_match": 0,
        "b1_ratio": 0.0,
        "b1_warned": False,
    }
    # 滑窗保存最近 0x0B1 字节：bus0 是 panda 直通，bus130 是原车物理帧
    b1_ring = {0: deque(maxlen=80), 130: deque(maxlen=80)}
    prev = {}             # 上一帧关键字段，用于 quiet 模式变化检测
    csv_f = None
    csv_w = None
    if args.csv:
        newfile = not os.path.exists(args.csv)
        csv_f = open(args.csv, "a", newline="")
        csv_w = csv.writer(csv_f)
        if newfile:
            csv_w.writerow([
                "t", "vEgo", "gear", "steerDeg", "accAvail", "accEn", "cruiseSpd",
                "lccBtn", "gearPos", "epsActive", "sdEnabled", "sdActive", "sdState",
                "ccCurv", "ccAccel", "safety", "faults", "allowed", "txOvf", "rxOvf",
                "b1_bus0", "b1_bus130",
            ])

    hdr = ("%-7s %-6s %-5s %-7s | %-3s %-3s %-7s %-3s %-3s %-4s | %-3s %-3s %-9s %-11s "
           "| %-6s %-9s %-4s %-4s %-6s %-6s | %-6s %-4s %-5s")
    print(hdr % ("t", "vEgo", "gear", "steer", "aAv", "aEn", "spd", "lcc", "gP", "epsA",
                 "OPen", "OPac", "state", "alert",
                 "curv", "accel", "sft", "flt", "ok", "txOvf",
                 "B1b0", "B1b130", "B1%"))
    print("-" * 165)

    try:
        while True:
            sm.update(100)
            now = time.time()
            if not sm.updated["carState"] and not sm.updated["pandaStates"]:
                continue
            st["frames"] += 1

            cs = sm["carState"]
            sds = sm["selfdriveState"]
            cc = sm["carControl"]
            ps_list = sm["pandaStates"]
            ps = ps_list[0] if len(ps_list) else None

            # --- 0x0B1 透传统计 ---
            if not args.no_can and sm.updated.get("can"):
                for c in sm["can"]:
                    if c.address != 0x0B1:
                        continue
                    h = bytes(c.dat).hex()
                    if c.src == 0:
                        st["b1_bus0"] += 1
                        b1_ring[0].append(h)
                    elif c.src == 130:
                        st["b1_bus130"] += 1
                        b1_ring[130].append(h)
                # 滑窗重叠率：bus0 最近字节有多少能在 bus130 最近字节里找到
                s0 = set(b1_ring[0])
                s130 = set(b1_ring[130])
                if s0 and s130:
                    st["b1_match"] = len(s0 & s130)
                    st["b1_ratio"] = st["b1_match"] / max(1, min(len(s0), len(s130)))

            cruise = g(cs, "cruiseState", None)
            acc_avail = fmt_bool(g(cruise, "available")) if cruise is not None else "NA"
            acc_en = fmt_bool(g(cruise, "enabled")) if cruise is not None else "NA"
            cspd_kph = (g(cruise, "speed", 0.0) or 0.0) * 3.6 if cruise is not None else 0.0
            lcc_btn = fmt_bool(g(cruise, "lccButton")) if cruise is not None else "NA"
            eps_act = fmt_bool(g(cruise, "epsActive")) if cruise is not None else "NA"
            gear_pos = g(cruise, "gearPos", "NA") if cruise is not None else "NA"
            alert = str(g(sds, "alertText", "") or "")
            curvature = float(g(cc, "curvature", 0.0) or 0.0)

            # --- 统计 ---
            if cruise is not None:
                if g(cruise, "enabled") is True:
                    st["acc_enabled_frames"] += 1
                if g(cruise, "lccButton") is True:
                    st["lcc_button_frames"] += 1
                if g(cruise, "epsActive") is True:
                    st["eps_active_frames"] += 1
            st["curv_max"] = max(st["curv_max"], abs(curvature))
            st["vego_max"] = max(st["vego_max"], float(g(cs, "vEgo", 0.0) or 0.0))

            faults = []
            allowed = "NA"
            safety = "NA"
            txovf = rxovf = 0
            if ps is not None:
                safety = str(g(ps, "safetyModel"))
                faults = list(g(ps, "faults", []) or [])
                allowed = fmt_bool(g(ps, "controlsAllowed"))
                txovf = int(g(ps, "txBufferOverflow", 0) or 0)
                rxovf = int(g(ps, "rxBufferOverflow", 0) or 0)
                if allowed == "1":
                    st["allowed_true"] += 1
                elif allowed == "0":
                    st["allowed_false"] += 1
                if st["txovf_start"] is None:
                    st["txovf_start"] = txovf
                st["txovf_end"] = txovf
                if faults:
                    st["fault_events"] += 1

            # --- quiet 模式：只有变化才打印 ---
            key = (fmt_bool(g(sds, "enabled")), fmt_bool(g(sds, "active")), acc_en, acc_avail,
                   lcc_btn, eps_act, str(gear_pos), allowed, str(faults), alert)
            changed = key != prev.get("key")
            prev["key"] = key
            if args.quiet and not changed and not faults:
                if args.csv:
                    pass
            elif (not args.quiet) and now >= next_print:
                next_print = now + period
                print("t=%-5.1f %-6.1f %-5s %-7.1f | %-3s %-3s %-7.1f %-3s %-3s %-4s "
                      "| %-3s %-3s %-9s %-11s | %-6.4f %-9.2f %-4s %-4s %-6s %-6d "
                      "| %-6d %-4d %-5.0f%%" % (
                          now - t0, float(g(cs, "vEgo", 0.0) or 0.0),
                          str(g(cs, "gearShifter", "?")), float(g(cs, "steeringAngleDeg", 0.0) or 0.0),
                          acc_avail, acc_en, cspd_kph, lcc_btn, str(gear_pos), eps_act,
                          fmt_bool(g(sds, "enabled")), fmt_bool(g(sds, "active")),
                          str(g(sds, "state")), alert[:11],
                          curvature, float(g(cc, "accel", 0.0) or 0.0),
                          safety[:4], len(faults), allowed, txovf,
                          st["b1_bus0"], st["b1_bus130"], st["b1_ratio"] * 100.0))
            elif args.quiet and changed:
                print("t=%-5.1f [变化] OP en=%s act=%s | acc en=%s avail=%s spd=%.1f lcc=%s eps=%s gP=%s "
                      "| allowed=%s faults=%s | curv=%.4f" % (
                          now - t0, fmt_bool(g(sds, "enabled")), fmt_bool(g(sds, "active")),
                          acc_en, acc_avail, cspd_kph, lcc_btn, eps_act, str(gear_pos),
                          allowed, str(faults), curvature))

            # --- 实时告警（始终打印） ---
            if faults:
                print("  [!!] panda FAULTS = %s  (safety=%s allowed=%s)  <-- 立刻靠边停车" % (faults, safety, allowed))
            if txovf and txovf > 0:
                print("  [!!] txBufferOverflow = %d  <-- OP 发帧超过 panda 处理能力" % txovf)
            if not args.no_can and st["b1_bus0"] > 60 and st["b1_ratio"] < 0.5 and not st["b1_warned"]:
                print("  [!!] 0x0B1 透传异常：bus0 字节与 bus130 重叠率仅 %.0f%%  <-- carcontroller 可能在改字节"
                      % (st["b1_ratio"] * 100.0))
                st["b1_warned"] = True

            if args.csv:
                csv_w.writerow([
                    round(now - t0, 2), round(float(g(cs, "vEgo", 0.0) or 0.0), 3),
                    str(g(cs, "gearShifter", "?")), round(float(g(cs, "steeringAngleDeg", 0.0) or 0.0), 2),
                    acc_avail, acc_en, round(cspd_kph, 2), lcc_btn, str(gear_pos), eps_act,
                    fmt_bool(g(sds, "enabled")), fmt_bool(g(sds, "active")), str(g(sds, "state")),
                    round(curvature, 5), round(float(g(cc, "accel", 0.0) or 0.0), 3),
                    safety, "|".join(str(f) for f in faults), allowed, txovf, rxovf,
                    st["b1_bus0"], st["b1_bus130"],
                ])
                csv_f.flush()

    except KeyboardInterrupt:
        pass

    print("\n" + "=" * 165)
    print("汇总  (总时长 %.1fs，采样 %d 帧)" % (time.time() - t0, st["frames"]))
    print("  vEgo 最高              = %.1f m/s (%.1f kph)" % (st["vego_max"], st["vego_max"] * 3.6))
    print("  curvature 绝对值最大   = %.5f" % st["curv_max"])
    print("  acc_enabled 帧数       = %d" % st["acc_enabled_frames"])
    print("  lccButton 帧数         = %d" % st["lcc_button_frames"])
    print("  epsActive 帧数         = %d" % st["eps_active_frames"])
    print("  controlsAllowed T/F    = %d / %d" % (st["allowed_true"], st["allowed_false"]))
    print("  fault 事件次数         = %d" % st["fault_events"])
    print("  txBufferOverflow       = %s -> %s" % (st["txovf_start"], st["txovf_end"]))
    if not args.no_can:
        print("  0x0B1 bus0/bus130      = %d / %d" % (st["b1_bus0"], st["b1_bus130"]))
        print("  0x0B1 字节重叠率       = %.0f%%  (%d 个字节命中)" % (st["b1_ratio"] * 100.0, st["b1_match"]))
    if csv_f:
        csv_f.close()
        print("  CSV 已写               = %s" % args.csv)

    rc = 0
    if st["fault_events"] > 0:
        rc = 2
    if st["txovf_start"] is not None and st["txovf_end"] > st["txovf_start"]:
        rc = 3
    print("退出码 = %d" % rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
