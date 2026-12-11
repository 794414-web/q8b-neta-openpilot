#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_193_creep.py —— 复现 Mac 报告里那条「只发 0x193 b3=0x02 就蠕行 0.71 m」的静止实验。

Mac 报告（02_纵向标定_已确认_U盘权威.md）的归因表核心结论：
    0x08E 帧型无关，唯一变量是 0x193 的 b3：
      b3=0x06/0x07（待机） -> 净位移 0.00 m，Δv 0
      b3=0x02（使能）      -> 净位移 +0.71 m，Δv +2.0 km/h
这条实验是在静止 D 档做的，不需要开出去。

本脚本用车上现成的 openpilot 管线做同一件事：
  * 强制 acc_req（Param YJ193Force=1）让 carcontroller 无条件发 0x193 使能环
  * 0x08E 保持 idle（b13 应为 0x7F，不发加速度请求）—— 只留 0x193 一个变量
  * 逐帧记录 vEgo / standstill / 我方 bus2 TX 0x193 的 b3 / 0x08E 的 b13
  * 12 秒后自动把 YJ193Force 复位 0

判据：
    vEgo 离开 0 并持续上升（积分位移 > 0.3 m） -> b3=0x02 确实释放蠕行，0x193 是使能环
    vEgo 恒 0                                  -> 使能环不足，还缺别的条件（或帧被 ADCS 丢弃）
    出现双闪/车身告警                            -> b20 或 b6 被污染

前置：D 档、EPB 松开、两踏板不踩（脚本自己等，等不到就退出，不发任何东西）

用法：
  .venv/bin/python tools/test_193_creep.py --wait 60 --hold 12
  .venv/bin/python tools/test_193_creep.py --precheck
"""
import argparse
import sys
import time

from cereal import messaging
from common.params_pyx import Params

FORCE_KEY = "YJ193Force"
A_08E = 0x08E
A_193 = 0x193


def g(obj, name, default=None):
  try:
    return getattr(obj, name)
  except Exception:
    return default


def read(sm):
  cs = sm["carState"]
  cr = g(cs, "cruiseState", None)
  return {
    "gear": str(g(cs, "gearShifter", "?")),
    "v": float(g(cs, "vEgo", 0.0)),
    "standstill": bool(g(cs, "standstill", False)),
    "brake": bool(g(cs, "brakePressed", False)) or float(g(cs, "brake", 0.0)) > 0.01,
    "gas": bool(g(cs, "gasPressed", False)) or float(g(cs, "gas", 0.0)) > 0.01,
    "epb": bool(g(cr, "idbEPBActive", False)) if cr is not None else True,
    "steer": float(g(cs, "steeringAngleDeg", 0.0) or 0.0),
  }


def stationary(st):
  return (st["gear"] == "drive" and not st["epb"] and not st["brake"]
          and not st["gas"] and st["v"] < 0.15)


def scan(can_msg, acc):
  for m in can_msg:
    a = int(g(m, "address", -1))
    s = int(g(m, "src", -1))
    bus = s & 0x7F
    is_tx = bool(s & 0x80)
    d = bytes(g(m, "dat", b""))
    if a == A_193:
      if is_tx:
        acc["n193_tx"] += 1
        acc["n193_tx_%d" % bus] = acc.get("n193_tx_%d" % bus, 0) + 1
        acc["b3_%d" % bus] = d[3]
        acc["b6"] = d[6]
        acc["b20"] = d[20] if len(d) > 20 else None
      else:
        acc["n193_rx"] += 1
        acc["b3_rx"] = d[3]
    elif a == A_08E:
      if is_tx:
        acc["n08e_tx"] += 1
        acc["b13_%d" % bus] = d[13]
      else:
        acc["n08e_rx"] += 1
        acc["b13_rx"] = d[13]


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--wait", type=float, default=60.0, help="等静止 D 档最久(s)")
  ap.add_argument("--hold", type=float, default=12.0, help="保持使能环多久(s)")
  ap.add_argument("--accel", type=int, default=0,
                  help="同时强制 0x08E 加速度（0.01 m/s²）；0=只用规划器的值")
  ap.add_argument("--vmax", type=float, default=2.0, help="超过这个速度立刻停(防止窜车)")
  ap.add_argument("--precheck", action="store_true")
  ap.add_argument("--out", default="/tmp/test_193_creep.csv")
  args = ap.parse_args()

  p = Params()
  sm = messaging.SubMaster(["carState", "can"], poll="carState")
  sm.update(500)

  print("=" * 78)
  print("前置：D 档 / EPB 松开 / 两踏板不踩 / 静止  （最多等 %.0fs）" % args.wait)
  tw = time.monotonic()
  ok = False
  last = 0.0
  while time.monotonic() - tw < args.wait:
    sm.update(50)
    st = read(sm)
    if stationary(st):
      ok = True
      print("  条件满足（等待 %.1fs）：gear=%s v=%.3f EPB=%s" % (time.monotonic() - tw, st["gear"], st["v"], st["epb"]))
      break
    if time.monotonic() - last > 1.0:
      last = time.monotonic()
      print("  ... gear=%s v=%.2f EPB=%s brake=%s gas=%s" % (st["gear"], st["v"], st["epb"], st["brake"], st["gas"]))
    time.sleep(0.05)

  if not ok:
    print("  等不到静止 D 档，退出（一帧都没有发）")
    return 3
  if args.precheck:
    print("  前置检查通过")
    return 0

  try:
    p.put(FORCE_KEY, 1)
    print("已写 %s=1（强制 acc_req，0x193 使能环无条件发送）" % FORCE_KEY)
  except Exception as e:
    print("!! 写 %s 失败: %s" % (FORCE_KEY, e))
    return 2

  if args.accel:
    try:
      p.put("YJ08EAccelOvr", int(args.accel))
      print("已写 YJ08EAccelOvr=%d（0x08E 强制 %.2f m/s²）" % (args.accel, args.accel / 100.0))
    except Exception as e:
      print("!! 写 YJ08EAccelOvr 失败: %s" % e)
      p.put(FORCE_KEY, 0)
      return 2

  # 等 carcontroller 重新读 Param（它每 25 帧读一次）
  time.sleep(0.6)

  acc = {"n193_tx": 0, "n193_rx": 0, "n08e_tx": 0, "n08e_rx": 0,
         "b3": None, "b6": None, "b20": None, "b13": None}
  rows = []
  dist = 0.0
  v_max = 0.0
  abort = None
  t0 = time.monotonic()
  prev_t = t0
  prev_v = read(sm)["v"]
  first = True

  while time.monotonic() - t0 < args.hold:
    sm.update(20)
    now = time.monotonic()
    st = read(sm)
    dt = now - prev_t
    dist += max(0.0, (prev_v + st["v"]) * 0.5 * dt)
    prev_t, prev_v = now, st["v"]
    v_max = max(v_max, st["v"])
    scan(sm["can"], acc)
    rows.append([round(now - t0, 4), round(st["v"], 4), int(st["standstill"]),
                 -1 if acc.get("b3_0") is None else acc["b3_0"],
                 -1 if acc.get("b3_2") is None else acc["b3_2"],
                 -1 if acc.get("b13_0") is None else acc["b13_0"]])
    if first and (acc.get("b3_0") is not None or acc.get("b3_2") is not None):
      print("  首个我方 0x193: bus0 b3=%s bus2 b3=%s | b6=%s b20=%s | 0x08E bus0 b13=%s bus2 b13=%s"
            % ("-" if acc.get("b3_0") is None else hex(acc["b3_0"]),
               "-" if acc.get("b3_2") is None else hex(acc["b3_2"]),
               "-" if acc["b6"] is None else hex(acc["b6"]),
               "-" if acc["b20"] is None else hex(acc["b20"]),
               "-" if acc.get("b13_0") is None else hex(acc["b13_0"]),
               "-" if acc.get("b13_2") is None else hex(acc["b13_2"])))
      first = False

    if st["brake"] or st["gas"]:
      abort = "踏板被踩"
      break
    if st["gear"] != "drive":
      abort = "档位离开 D (%s)" % st["gear"]
      break
    if st["v"] > args.vmax:
      abort = "vEgo=%.2f 超过 %.1f（防窜车）" % (st["v"], args.vmax)
      break
    time.sleep(0.005)

  try:
    p.put(FORCE_KEY, 0)
    if args.accel:
      p.put("YJ08EAccelOvr", 0)
  except Exception:
    pass

  print("-" * 78)
  print("实测 %.1fs  dist=%.3f m  v_max=%.3f m/s (%.1f km/h)  abort=%s"
        % (time.monotonic() - t0, dist, v_max, v_max * 3.6, abort))
  print("我方 TX 0x193: bus0 %d 帧 b3=%s | bus2 %d 帧 b3=%s | b6=%s b20=%s  (原厂 RX b3=%s)"
        % (acc.get("n193_tx_0", 0), "-" if acc.get("b3_0") is None else hex(acc["b3_0"]),
           acc.get("n193_tx_2", 0), "-" if acc.get("b3_2") is None else hex(acc["b3_2"]),
           "-" if acc["b6"] is None else hex(acc["b6"]),
           "-" if acc["b20"] is None else hex(acc["b20"]),
           "-" if acc.get("b3_rx") is None else hex(acc["b3_rx"])))
  print("我方 TX 0x08E: %d 帧 b13 bus0=%s bus2=%s   (0x7f = idle)"
        % (acc["n08e_tx"],
           "-" if acc.get("b13_0") is None else hex(acc["b13_0"]),
           "-" if acc.get("b13_2") is None else hex(acc["b13_2"])))
  print("已复位 %s=0%s" % (FORCE_KEY, " / YJ08EAccelOvr=0" if args.accel else ""))

  print("=" * 78)
  b3_ok = 0x02 in (acc.get("b3_0"), acc.get("b3_2"))
  if not b3_ok:
    print("结论: 使能环没发出去（bus0=%s bus2=%s），本次不成立"
          % (acc.get("b3_0"), acc.get("b3_2")))
    rc = 4
  elif dist > 0.30 or v_max > 0.25:
    print("结论: b3=0x02 在位且车动了（dist=%.2f m, v_max=%.2f m/s）。纵向被执行。" % (dist, v_max))
    rc = 0
  else:
    print("结论: b3=0x02 在位但车不动（dist=%.2f m）。使能环不足，缺另一个闸门。" % dist)
    rc = 1
  print("=" * 78)

  try:
    with open(args.out, "w") as f:
      f.write("t_s,vEgo,standstill,b3_193_bus0,b3_193_bus2,b13_08e_bus0\n")
      for r in rows:
        f.write("%.4f,%.4f,%d,%d,%d,%d\n" % tuple(r))
    print("逐帧: %s (%d 行)" % (args.out, len(rows)))
  except Exception as e:
    print("写 CSV 失败: %s" % e)

  return rc


if __name__ == "__main__":
  sys.exit(main())
