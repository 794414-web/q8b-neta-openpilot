#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lon_takeover_test.py —— 纵向接合验收台（D 档实车用）。

做三件事：
  1. 前置检查：D 档 / EPB 已松 / 脚不在刹车。任一条不满足就拒绝开跑。
  2. 可选自动接合：写 YJForceAccEnabled=1 + YJForceAccSetSpeed=<kph>，
     等价于替按一次巡航键（carstate._handle_force_acc_params 的实现）。
  3. 逐帧记录时间线并落 CSV，同时跑看门狗：踩刹车 / 超速 / 超时 → 立刻
     写 YJForceAccEnabled=3（等价于退出）并停止。

判据（脚本最后会自动给结论）：
  · TX 0x193 出现 b3=0x02 且递送到 bus2 —— 使能环成立
  · 0x08E enc 随 longControlState 上升而变化 —— 加速指令真的在发
  · vEgo 从 0 抬起 —— 纵向真正打通

用法：
  .venv/bin/python tools/lon_takeover_test.py --precheck
  .venv/bin/python tools/lon_takeover_test.py --secs 30 --engage --speed 20
  .venv/bin/python tools/lon_takeover_test.py --secs 30            # 只记录不接合
"""
import argparse
import csv
import sys
import time
from collections import Counter

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402
from common.params import Params  # noqa: E402

A_08E = 0x08E
A_193 = 0x193
A_08F = 0x08F

ACCEL_K = 0.0106875
ACCEL_ENC_ZERO = 1023


def g(obj, name, default=None):
  try:
    return getattr(obj, name)
  except Exception:
    return default


def precheck(cs) -> list:
  bad = []
  if str(g(cs, "gearShifter", "?")) != "drive":
    bad.append("档位 = %s（必须 D 档）" % g(cs, "gearShifter", "?"))
  cr = g(cs, "cruiseState", None)
  if cr is not None and bool(g(cr, "idbEPBActive", False)):
    bad.append("电子手刹 EPB 仍拉起（必须松开）")
  if bool(g(cs, "brakePressed", False)):
    bad.append("刹车被踩（脚必须离开刹车）")
  return bad


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=30.0)
  ap.add_argument("--engage", action="store_true", help="自动接合（写 YJForceAccEnabled=1）")
  ap.add_argument("--speed", type=int, default=20, help="接合后的设定车速 km/h")
  ap.add_argument("--vmax", type=float, default=8.0, help="看门狗：vEgo 超过多少 m/s 就退")
  ap.add_argument("--precheck", action="store_true", help="只做前置检查")
  ap.add_argument("--force", action="store_true", help="前置检查不过也跑（只记录，不接合）")
  ap.add_argument("--out", default="/tmp/lon_takeover.csv")
  args = ap.parse_args()

  p = Params()
  sm = messaging.SubMaster(["carState", "carControl", "controlsState", "can", "pandaStates"])
  sm.update(0)
  time.sleep(1.0)
  sm.update(0)

  cs = sm["carState"]
  bad = precheck(cs)

  print("=" * 78)
  print("前置检查")
  print("  gear=%s  vEgo=%.2f  EPB=%s  brake=%s  gas=%.2f"
        % (g(cs, "gearShifter"), float(g(cs, "vEgo", 0.0)),
           g(g(cs, "cruiseState", None), "idbEPBActive"), g(cs, "brakePressed"),
           float(g(cs, "gas", 0.0))))
  if bad:
    for b in bad:
      print("  !! %s" % b)
    print("  结论: 前置条件不满足")
    if not args.force:
      print("=" * 78)
      return 2
  else:
    print("  结论: PASS")
  print("=" * 78)

  if args.precheck:
    return 0 if not bad else 2

  do_engage = args.engage and not bad
  if do_engage:
    p.put("YJForceAccSetSpeed", int(args.speed))
    p.put("YJForceAccEnabled", 1)
    print("已请求接合: 设定 %d km/h" % args.speed)

  rows = []
  b3_tx = Counter()
  b3_tx_bus = Counter()
  b3_rx = Counter()
  enc_seen = Counter()
  t0 = time.monotonic()
  first_motion = None
  vmax_seen = 0.0
  dist = 0.0
  last_v = 0.0
  last_t = t0
  abort_reason = ""

  def disengage():
    try:
      p.put("YJForceAccEnabled", 3)
    except Exception:
      pass

  while True:
    now = time.monotonic()
    if now - t0 >= args.secs:
      abort_reason = "到达时长上限"
      break
    sm.update(50)

    cs = sm["carState"]
    ctl = sm["carControl"]
    csn = sm["controlsState"]
    v = float(g(cs, "vEgo", 0.0))
    lcs = g(csn, "longControlState", None)
    lcs_raw = int(lcs.raw) if lcs is not None else -1

    enc = None
    for fr in sm["can"]:
      a = int(fr.address)
      if a == A_193:
        d = bytes(fr.dat)
        bus = int(fr.src) & 0x07
        is_tx = bool(int(fr.src) & 0x80)
        if is_tx:
          b3_tx[d[3]] += 1
          if d[3] == 0x02:
            b3_tx_bus[bus] += 1
        else:
          b3_rx[d[3]] += 1
      elif a == A_08E and bool(int(fr.src) & 0x80):
        d = bytes(fr.dat)
        if d[0] & 0x01:   # 我方非 idle 帧
          enc = ((d[13] << 3) | (d[14] >> 5)) - ACCEL_ENC_ZERO
          enc_seen[enc] += 1

    dt = now - last_t
    if dt > 0:
      dist += (last_v + v) * 0.5 * dt
    last_v, last_t = v, now

    if v > 0.05 and first_motion is None:
      first_motion = round(now - t0, 3)
    vmax_seen = max(vmax_seen, v)

    rows.append({
      "t": round(now - t0, 3),
      "vEgo": round(v, 3),
      "longState": lcs_raw,
      "enabled": bool(g(ctl, "enabled", False)),
      "latActive": bool(g(ctl, "latActive", False)),
      "accelCmd": round(float(g(g(ctl, "actuators", None), "accel", 0.0)), 3),
      "enc08e": "" if enc is None else enc,
      "brake": bool(g(cs, "brakePressed", False)),
      "gas": round(float(g(cs, "gas", 0.0)), 2),
      "gear": str(g(cs, "gearShifter", "?")),
    })

    if bool(g(cs, "brakePressed", False)):
      abort_reason = "刹车被踩"
      disengage()
      break
    if v > args.vmax:
      abort_reason = "vEgo %.2f 超过看门狗上限 %.2f" % (v, args.vmax)
      disengage()
      break

  if do_engage:
    disengage()

  with open(args.out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else
                       ["t", "vEgo", "longState", "enabled", "latActive", "accelCmd", "enc08e", "brake", "gas", "gear"])
    w.writeheader()
    w.writerows(rows)

  dur = max(rows[-1]["t"], 1e-3) if rows else 1.0
  print("-" * 78)
  print("时长 %.1fs   结束原因: %s" % (dur, abort_reason or "正常"))
  print("最大 vEgo %.2f m/s   积分位移 %.2f m   首次起步时刻 %s"
        % (vmax_seen, dist, first_motion if first_motion is not None else "未起步"))
  print("TX 0x193 b3 分布: %s   其中 b3=0x02 按总线: %s"
        % ({hex(k): v for k, v in dict(b3_tx).items()},
           {"bus%d" % k: v for k, v in dict(b3_tx_bus).items()}))
  print("RX 0x193 b3 分布: %s" % {hex(k): v for k, v in dict(b3_rx).items()})
  print("我方 0x08E 非 idle enc 分布: %s"
        % {("%+d" % k): v for k, v in sorted(dict(enc_seen).items())[:12]})
  print("CSV: %s" % args.out)
  print("-" * 78)

  ok_enable = any(k == 0x02 for k in b3_tx)
  ok_deliver = any(v > 0 for v in b3_tx_bus.values())
  print("结论")
  print("  使能环 b3=0x02 已发出 : %s" % ("YES" if ok_enable else "NO"))
  print("  使能环落在总线上      : %s" % ("YES" if ok_deliver else "NO"))
  print("  纵向接合 (longState>=1): %s" % ("YES" if any(r["longState"] >= 1 for r in rows) else "NO"))
  print("  车辆实际起步          : %s" % ("YES" if first_motion is not None else "NO"))
  if not any(r["longState"] >= 1 for r in rows):
    print("  -> 没有接合，先解决接合问题（档位/EPB/巡航键），不是纵向指令的问题")
  elif first_motion is None:
    print("  -> 已接合但车没动：检查 0x08E enc 是否随 accelCmd 变化；"
          "若 enc 正常仍不动，走第二条通道 0x08F b13(0x40)")
  print("=" * 78)
  return 0


if __name__ == "__main__":
  sys.exit(main())
