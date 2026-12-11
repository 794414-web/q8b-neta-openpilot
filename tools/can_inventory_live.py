#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""can_inventory_live.py —— OP 运行时的总线地址清单（读 cereal can 流，零干扰）

为什么要这个：`probe_bus_inventory.py` 直接开 panda，OP 运行时必 `LIBUSB_ERROR_BUSY`，
只能停掉 OP 再跑；而停掉 OP 之后 harness 的"常闭直通"继电器闭合，拓扑与行车时不一致，
于是两条总线看到的是同一份流量、只是采样点不同 ⇒ 会误判成"bus0 上有第二发送者"。
2026-12-01 实测就是这么误判过一次，所以必须只在 OP 运行时用本工具读。

本工具在 OP 运行时读 pandad 已经发布在 `can` 消息里的原始帧：
    src & 0x80 == 0x80  → 我方 panda TX
    src & 0x80 == 0x00  → 车上收到的
按 (bus, 是否我方) 分组列出每个地址的速率与 b0 分布，用来判断：
  · bus0 到底有没有原车帧（EPS 收到的是不是我方独一份）
  · 同一个 ID 在同一 bus 上是否有两个来源

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/can_inventory_live.py --secs 6
  cd /home/sxq/zuixin && .venv/bin/python tools/can_inventory_live.py --secs 6 --bus 0
  cd /home/sxq/zuixin && .venv/bin/python tools/can_inventory_live.py --secs 6 --id 08E
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  ap.add_argument("--bus", type=int, default=-1)
  ap.add_argument("--id", default="", help="只看某个十六进制地址，如 08E")
  ap.add_argument("--top", type=int, default=200)
  a = ap.parse_args()

  only_id = int(a.id, 16) if a.id else None

  from cereal import messaging
  sm = messaging.SubMaster(["can"])
  sm.update(0)

  cnt = collections.Counter()                     # (bus, ours, addr) -> n
  b0s = collections.defaultdict(collections.Counter)   # (bus, ours, addr) -> b0 counter
  samp = {}

  t0 = time.monotonic()
  while time.monotonic() - t0 < a.secs:
    sm.update(50)
    for c in sm["can"]:
      addr = int(c.address)
      if only_id is not None and addr != only_id:
        continue
      src = int(c.src)
      bus = src & 0x7F
      if a.bus >= 0 and bus != a.bus:
        continue
      ours = bool(src & 0x80)
      k = (bus, ours, addr)
      cnt[k] += 1
      d = bytes(c.dat)
      if d:
        b0s[k][d[0]] += 1
        samp.setdefault(k, d)

  if not cnt:
    print("!! 没有数据：确认 openpilot 在跑（pandad 发布 can 消息）")
    return 1

  for bus in sorted(set(k[0] for k in cnt)):
    print("")
    print("=" * 104)
    n_car = len([k for k in cnt if k[0] == bus and not k[1]])
    n_our = len([k for k in cnt if k[0] == bus and k[1]])
    tot_car = sum(v for k, v in cnt.items() if k[0] == bus and not k[1])
    tot_our = sum(v for k, v in cnt.items() if k[0] == bus and k[1])
    print("bus%d  车上来源地址 %d 个 / %d 帧   我方TX 地址 %d 个 / %d 帧"
          % (bus, n_car, tot_car, n_our, tot_our))
    print("-" * 104)
    print("%-8s %-10s %-7s %-9s %s" % ("addr", "sender", "frames", "rate", "b0 分布"))
    print("-" * 104)
    for k in sorted([k for k in cnt if k[0] == bus], key=lambda x: (not x[1], -cnt[x]))[:a.top]:
      bus_, ours_, addr_ = k
      dist = " ".join("%02X:%d" % (b, n) for b, n in b0s[k].most_common(6))
      print("0x%03X    %-10s %-7d %6.1fHz  %s"
            % (addr_, "OP(panda)" if ours_ else "车上", cnt[k], cnt[k] / a.secs, dist))

  print("")
  print("=" * 104)
  print("同 bus 同地址多来源检查：")
  bad = False
  for addr in sorted(set(k[2] for k in cnt)):
    for bus in sorted(set(k[0] for k in cnt if k[2] == addr)):
      o = sum(v for k, v in cnt.items() if k[0] == bus and k[2] == addr and k[1])
      c = sum(v for k, v in cnt.items() if k[0] == bus and k[2] == addr and not k[1])
      if o and c:
        bad = True
        print("  !! bus%d 0x%03X 我方 %d 帧 / 车上 %d 帧  ← 同 ID 双来源" % (bus, addr, o, c))
  if not bad:
    print("  无。每条总线上每个 ID 只有一个来源。")
  return 0


if __name__ == "__main__":
  sys.exit(main())
