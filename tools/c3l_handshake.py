#!/usr/bin/env python3
"""c3l_handshake.py -- 只发 0x08E，观测原厂 C3L/FLC_FD3 的 0x193 回执。

背景（E:/NETAXT 纵向配方定案报告_20261024 第四节）：
  帧率守恒法证明别人 OP 成功控车时【完全不发 0x193】。
  0x193 是原厂 CGW/FLC_FD3 的状态广播，抢 ID 只会 TEC 涨 + 状态机非法 -> 强制 P。
  正确判据不是"车动没动"，而是原厂 0x193 的 b20 有没有被域控改成"OP 在控"。

本脚本做三件事：
  1. 打印我方 0x08E TX 的关键字节（b0/b1/b5/b12/b13/b14）与帧率 —— 证明 11 位编码正确
  2. 打印原厂 0x193 RX 的 b3/b6/b20 全集 —— 看域控有没有回执
  3. 积分位移、记峰值车速 —— 车动没动

用法：
  .venv/bin/python tools/c3l_handshake.py --wait 300 --accel 100 --out /tmp/c3l.csv
  .venv/bin/python tools/c3l_handshake.py --dry          # 只看不发
"""
import argparse
import collections
import csv
import math
import sys
import time

from cereal import messaging

ADDR_08E = 0x08E
ADDR_193 = 0x193


def enc_of(b13, b14):
  """11 位加速度编码 -> 有符号 counts（0 = 中性）"""
  return (((b13 << 3) | (b14 >> 5)) - 1023)


def accel_of(b13, b14):
  """counts -> m/s^2（本车 K = 0.0106875 m/s^2 per count）"""
  return enc_of(b13, b14) * 0.0106875


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--wait", type=float, default=300.0, help="等 D 档/松 EPB 最久(s)")
  ap.add_argument("--hold", type=float, default=20.0, help="条件满足后观测时长(s)")
  ap.add_argument("--accel", type=int, default=0,
                  help="起测前把 YJ08EAccelOvr 设成这个值（centi-m/s^2，100=1.0）；0=不改")
  ap.add_argument("--dry", action="store_true", help="不改 Param，只观测")
  ap.add_argument("--out", default="", help="CSV 输出路径")
  args = ap.parse_args()

  if args.accel and not args.dry:
    try:
      from openpilot.common.params import Params
      Params().put("YJ08EAccelOvr", int(args.accel))
      print("[c3l] YJ08EAccelOvr = %d (= %.2f m/s^2)" % (args.accel, args.accel / 100.0), flush=True)
    except Exception as e:
      print("[c3l] set YJ08EAccelOvr failed: %r" % (e,), flush=True)

  sm = messaging.SubMaster(["can", "carState"], poll="carState")

  t0 = time.monotonic()
  ready = False
  b20_hist = []          # [(t, b20, b3, b6)]
  b20_first = None
  dist = 0.0
  v_peak = 0.0
  rows = []

  print("[c3l] 等 D 档 + EPB 松开 + 脚离踏板（最久 %.0fs）..." % args.wait, flush=True)
  try:
    while True:
      sm.update(100)
      cs = sm["carState"]
      now = time.monotonic() - t0

      # ---- 统计本周期 CAN ----
      e8 = collections.Counter()      # (bus, tx, b0, b1, b5, b12, b13, b14)
      e193 = collections.Counter()    # (bus, tx, b3, b6, b20)
      if sm.updated.get("can"):
        for m in sm["can"]:
          a = int(m.address)
          s = int(m.src)
          bus = s & 0x7F
          tx = bool(s & 0x80)
          d = bytes(m.dat)
          if a == ADDR_08E and len(d) > 14:
            e8[(bus, tx, d[0], d[1], d[5], d[12], d[13], d[14])] += 1
          elif a == ADDR_193 and len(d) > 20:
            e193[(bus, tx, d[3], d[6], d[20])] += 1
            k = (bus, tx, d[20], d[3], d[6])
            if not b20_hist or b20_hist[-1][1:] != (d[20], d[3], d[6]):
              b20_hist.append((now, d[20], d[3], d[6]))
              if b20_first is None:
                b20_first = d[20]

      gate = (cs.gearShifter == "drive" and not cs.cruiseState.idbEPBActive
              and not cs.brakePressed and not cs.gasPressed)

      if not ready:
        if gate:
          ready = True
          print("[c3l] 条件满足 @%.1fs  gear=drive EPB=off  brake=0 gas=0" % now, flush=True)
          print("[c3l] === 观测 %.0fs ===" % args.hold, flush=True)
          t_ready = now
        else:
          if int(now) % 5 == 0:
            why = []
            if cs.gearShifter != "drive":
              why.append("gear=%s" % cs.gearShifter)
            if cs.cruiseState.idbEPBActive:
              why.append("EPB=on")
            if cs.brakePressed:
              why.append("brake")
            if cs.gasPressed:
              why.append("gas")
            sys.stdout.write("\r[c3l 等 %4.0fs] %s        " % (now, ",".join(why)))
            sys.stdout.flush()
          if now > args.wait:
            print("\n[c3l] 超时未就绪，退出", flush=True)
            break
          continue

      # ---- 司机夺权：踩刹车或油门立即撤请求 ----
      if cs.brakePressed or cs.gasPressed:
        print("\n[c3l] 检测到%s -> 中止，YJ08EAccelOvr 复位 0"
              % ("刹车" if cs.brakePressed else "油门"), flush=True)
        try:
          from openpilot.common.params import Params
          Params().put("YJ08EAccelOvr", 0)
        except Exception as e:
          print("[c3l] reset failed: %r" % (e,), flush=True)
        break

      # ---- 位移积分 ----
      dist += abs(cs.vEgo) * 0.1
      v_peak = max(v_peak, abs(cs.vEgo))

      # ---- 我方 0x08E on bus0 ----
      my = [k for k in e8 if k[0] == 0 and k[1]]
      my_txt = "-"
      if my:
        k = max(my, key=lambda x: e8[x])
        my_txt = ("b0=0x%02x b1=0x%02x b5=0x%02x b12=0x%02x b13=0x%02x b14=0x%02x"
                  " enc=%+d a=%+.3f" % (k[2], k[3], k[4], k[5], k[6], k[7],
                                        enc_of(k[6], k[7]), accel_of(k[6], k[7])))

      # ---- 原厂 0x193 on bus2 RX ----
      st = [k for k in e193 if k[0] == 2 and not k[1]]
      st_txt = "-"
      if st:
        k = max(st, key=lambda x: e193[x])
        st_txt = "b3=0x%02x b6=0x%02x b20=0x%02x" % (k[2], k[3], k[4])

      line = ("t=%5.1f v=%5.2f dist=%6.2f | MY08E %s | OEM193 %s"
              % (now, cs.vEgo, dist, my_txt, st_txt))
      print(line, flush=True)
      rows.append((now, cs.vEgo, dist, my_txt, st_txt))

      if now - t_ready > args.hold:
        break
  except KeyboardInterrupt:
    print("\n[c3l] 中断", flush=True)

  print("\n[c3l] ===== 结果 =====", flush=True)
  print("位移 = %.3f m   峰值车速 = %.3f m/s (%.2f km/h)" % (dist, v_peak, v_peak * 3.6), flush=True)
  if b20_hist:
    uniq = sorted({h[1] for h in b20_hist})
    print("原厂 0x193 b20 出现值: %s" % ", ".join("0x%02x" % u for u in uniq), flush=True)
    print("b20 变化时间线（前 12 条）:", flush=True)
    for h in b20_hist[:12]:
      print("   t=%6.1f  b20=0x%02x  b3=0x%02x  b6=0x%02x" % h, flush=True)
    if len(uniq) > 1:
      print("判定: b20 发生过变化 -> 域控有回执", flush=True)
    else:
      print("判定: b20 恒定 0x%02x -> 域控没认我方请求（该固件版本回执值可能与本判据不同）" % b20_first, flush=True)

  if args.out and rows:
    with open(args.out, "w", newline="") as f:
      w = csv.writer(f)
      w.writerow(["t", "vEgo", "dist", "my_08e", "oem_193"])
      w.writerows(rows)
    print("[c3l] CSV -> %s (%d 行)" % (args.out, len(rows)), flush=True)


if __name__ == "__main__":
  main()
