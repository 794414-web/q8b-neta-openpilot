#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_08e_senders.py —— 0x08E 发送者裁决（OP 保持运行，只读不干扰）

为什么读 cereal 的 `can` 流而不是直接开 panda：
  pandad 独占 panda 的 USB 句柄，OP 运行时直接 `Panda()` 会
  `LIBUSB_ERROR_BUSY`。而 pandad 把每帧原样发布在 `can` 消息里，
  `src` 字段 = 总线号，TX 帧再或上 0x80：
      src & 0x80 == 0x80  → 我方 panda 发出去的（openpilot）
      src & 0x80 == 0x00  → 从车上收到的（原车 ECU）
  所以只订阅 `can` 就能在 OP 运行时把两个发送者分开，且零干扰。

判据：
  [双发送者] 同一条总线上既有 src&0x80 组，也有 src&0x80==0 的组
  [单发送者] 只剩其中一组

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_senders.py --secs 6
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_senders.py --addr 08E,0B2 --secs 6
  # 拔保险丝时连续盯，每 2 秒刷一行
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_senders.py --watch --win 2
"""
import argparse
import collections
import statistics
import sys
import time

sys.path.insert(0, "opendbc_repo")

ADDR_NAME = {
  0x08E: "ADCS_Fr02_08E 横纵控车命令",
  0x0B2: "EPS_Fr02_0B2  ADAS_Avail/Active 回执",
  0x0B1: "EPS_Fr01_0B1  实际方向盘角/扭杆",
  0x193: "ADCS_Fr08_193 仪表显示",
  0x136: "ADCS_Fr12_136 报警语音",
}


def dec_08e(d):
  """按 OEM master DBC BO_ 142（netaL_hzep32_master.dbc）解码关键字段"""
  b = list(d) + [0] * (16 - len(d))
  ang_raw = ((b[3] & 0x3F) << 8) | b[4]
  acc_raw = (b[13] << 3) | (b[14] >> 5)
  return {
    "LAT_REQ": b[0] & 0x01,
    "LONG_ACTIVE": (b[1] >> 3) & 0x01,
    "LONG_ENABLE": (b[1] >> 4) & 0x01,
    "ANGLE": ang_raw * 0.1 - 720.0,
    "TURN_TYPE": b[5],
    "HANDSHAKE": b[12] & 0x01,
    "ACCEL": acc_raw * 0.0106875 - 10.9333125,
    "ENC": acc_raw,
  }


def hexs(d):
  return "".join("%02X" % x for x in d)


def open_submaster():
  from cereal import messaging
  sm = messaging.SubMaster(["can"])
  sm.update(0)
  return sm


def collect(sm, addrs, secs):
  """返回 cnt[(bus, addr, ours, sig)]，以及 samples / stamps"""
  cnt = collections.Counter()
  samples = collections.defaultdict(list)
  stamps = collections.defaultdict(list)
  t0 = time.monotonic()
  while time.monotonic() - t0 < secs:
    sm.update(50)
    for c in sm["can"]:
      addr = int(c.address)
      if addr not in addrs:
        continue
      src = int(c.src)
      bus = src & 0x7F
      ours = bool(src & 0x80)
      data = bytes(c.dat)
      b = list(data) + [0] * (16 - len(data))
      sig = "%02X_%02X_%02X" % (b[0], b[1], b[5])
      k = (bus, addr, ours, sig)
      cnt[k] += 1
      stamps[k].append(time.monotonic())
      if len(samples[k]) < 3:
        samples[k].append((src, data))
  return cnt, samples, stamps


def watch(sm, addrs, win):
  print("watch mode: 每 %.0fs 刷一行。Ctrl-C 结束。" % win)
  print("%-9s %-5s %-9s %-10s %s" %
        ("time", "bus", "0x08E-OP", "0x08E-car", "verdict"))
  try:
    while True:
      cnt, _, _ = collect(sm, addrs, win)
      ts = time.strftime("%H:%M:%S")
      buses = sorted(set(k[0] for k in cnt if k[1] == 0x08E))
      if not buses:
        print("%-9s %-5s %-9s %-10s %s" % (ts, "-", "-", "-", "0x08E 完全消失"))
        sys.stdout.flush()
        continue
      for bus in buses:
        n_op = sum(v for k, v in cnt.items()
                   if k[0] == bus and k[1] == 0x08E and k[2])
        n_car = sum(v for k, v in cnt.items()
                    if k[0] == bus and k[1] == 0x08E and not k[2])
        if n_op and n_car:
          verdict = "双发送者 <<< 冲突"
        elif n_op:
          verdict = "单发送者(我方)"
        elif n_car:
          verdict = "单发送者(原车)"
        else:
          verdict = "-"
        print("%-9s %-5d %-9d %-10d %s" % (ts, bus, n_op, n_car, verdict))
      sys.stdout.flush()
  except KeyboardInterrupt:
    print("stopped")


def snapshot(sm, addrs, secs):
  cnt, samples, stamps = collect(sm, addrs, secs)
  if not cnt:
    print("!! %.1fs 内没有收到任何目标地址（检查 OP 是否在跑 / 地址是否写错）" % secs)
    print("   bus0 上所有地址可用： tools/probe_bus_inventory.py")
    return 1

  print("")
  print("=" * 112)
  print("%-5s %-7s %-10s %-16s %-8s %-9s %s" %
        ("bus", "addr", "sender", "sig(b0_b1_b5)", "frames", "rate", "count"))
  print("-" * 112)
  for k in sorted(cnt, key=lambda x: (x[0], x[1], not x[2], -cnt[x])):
    bus, addr, ours, sig = k
    who = "OP(panda)" if ours else "原车ECU"
    print("%-5d 0x%03X   %-10s %-16s %-8d %7.1fHz %6d" %
          (bus, addr, who, sig, cnt[k], cnt[k] / secs, cnt[k]))

  print("")
  has_conflict = False
  for addr in sorted(addrs):
    for bus in sorted(set(k[0] for k in cnt if k[1] == addr)):
      groups = [k for k in cnt if k[1] == addr and k[0] == bus]
      ours_g = [k for k in groups if k[2]]
      car_g = [k for k in groups if not k[2]]
      if ours_g and car_g:
        has_conflict = True

      print("-" * 112)
      print("总线 bus%d / 0x%03X   %s" % (bus, addr, ADDR_NAME.get(addr, "")))
      for k in sorted(groups, key=lambda x: -cnt[x]):
        ts = stamps[k]
        gaps = [(ts[i + 1] - ts[i]) * 1000.0 for i in range(len(ts) - 1)]
        jit = ("gap p50=%.1fms max=%.1fms" %
               (statistics.median(gaps), max(gaps))) if len(gaps) > 2 else "样本不足"
        print("  [%s] sig=%s  n=%-6d %6.1fHz  %s" %
              ("OP(panda)" if k[2] else "原车ECU", k[3], cnt[k], cnt[k] / secs, jit))
        if addr == 0x08E:
          d = dec_08e(samples[k][0][1])
          print("          解码: LAT_REQ=%d LONG_ACTIVE=%d LONG_ENABLE=%d "
                "ANGLE=%.2f° TURN_TYPE=0x%02X HANDSHAKE=%d ACCEL=%+.3f (enc=%d)" %
                (d["LAT_REQ"], d["LONG_ACTIVE"], d["LONG_ENABLE"], d["ANGLE"],
                 d["TURN_TYPE"], d["HANDSHAKE"], d["ACCEL"], d["ENC"]))
        for src_, data_ in samples[k][:3]:
          print("          src=%-3d %s" % (src_, hexs(data_)))

      if ours_g and car_g:
        n_o = sum(cnt[k] for k in ours_g)
        n_c = sum(cnt[k] for k in car_g)
        tot = n_o + n_c
        print("  >>> 判定: 双发送者。我方 %d 帧(%.1f%%) / 原车 %d 帧(%.1f%%) "
              "—— EPS 收到的 0x08E 里有 %.1f%% 被原车这一份覆盖"
              % (n_o, 100.0 * n_o / tot, n_c, 100.0 * n_c / tot, 100.0 * n_c / tot))
      elif car_g:
        print("  >>> 判定: 只有原车在发 0x08E（我方当前未发送）")
      elif ours_g:
        print("  >>> 判定: 单发送者，只有我方在发 0x08E")

  print("=" * 112)
  # 2026-12-01 修正：本 harness 上 bus0 才是底盘主干（EPS 在 bus0），
  # bus2 是聚合/嗅探口（jungle 把 bus0 收到的帧全量转发上来，原车 ADCS 也在这里说话）。
  # 所以"冲突"只在 bus0 上才影响 EPS；bus2 上多来源是拓扑常态，不影响控车。
  conflict_bus0 = any(k[0] == 0 and k[1] == 0x08E and k[2] for k in cnt) and \
                  any(k[0] == 0 and k[1] == 0x08E and not k[2] for k in cnt)
  if conflict_bus0:
    print("结论: bus0（EPS 所在底盘主干）上 0x08E 有同 ID 双发送者 → EPS 收到交错冲突命令。")
    print("      这才是需要处理的情况。先用 tools/can_inventory_live.py --bus 0 确认对方 TX 集合。")
  elif has_conflict:
    print("结论: bus0 单发送者（我方独占 EPS）。bus2 上的多来源是聚合口的正常现象，不影响控车。")
  else:
    print("结论: 0x08E 单发送者，总线层面无冲突。")
  return 0


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  ap.add_argument("--addr", default="08E", help="逗号分隔十六进制地址")
  ap.add_argument("--watch", action="store_true")
  ap.add_argument("--win", type=float, default=2.0, help="watch 模式每次统计窗口")
  a = ap.parse_args()

  addrs = set(int(t.strip(), 16) for t in a.addr.split(",") if t.strip())
  sm = open_submaster()
  if a.watch:
    watch(sm, addrs, a.win)
    return 0
  print("[1] listen %.1fs  (读 cereal can 流，OP 保持运行)" % a.secs)
  return snapshot(sm, addrs, a.secs)


if __name__ == "__main__":
  sys.exit(main())
