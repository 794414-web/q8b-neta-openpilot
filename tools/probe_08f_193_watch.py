#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_08f_193_watch.py —— 找第二条纵向通道 0x08F，并盯着 panda 的错误计数。

背景：U 盘标定报告的交叉复核里提到，遥控实录中 0x08E 全是待机帧，车却走了
13.13 m —— 说明存在第二条纵向通道 `0x08F b13`（0x40 前进 / 0x80 后退）。
本脚本只读，不发送任何东西。

同时打印 panda 的 canTxErrorCount / canRxErrorCount，用来判断我方注入
0x193 之后总线有没有开始报错（TEC 涨 = 抢 ID 冲突）。

用法：
  .venv/bin/python tools/probe_08f_193_watch.py --secs 8
"""
import argparse
import sys
import time
from collections import Counter, defaultdict

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402

A_08E = 0x08E
A_08F = 0x08F
A_193 = 0x193


def g(obj, name, default="-"):
  try:
    return getattr(obj, name)
  except Exception:
    return default


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=8.0)
  args = ap.parse_args()

  sm = messaging.SubMaster(["can", "carState", "pandaStates"])
  sm.update(0)

  counts = Counter()          # (addr, bus, is_tx) -> n
  f08f = defaultdict(Counter)  # (bus, is_tx) -> b13 分布
  f08f_raw = {}
  f08e_b13 = defaultdict(Counter)
  tec = []

  t0 = time.monotonic()
  while time.monotonic() - t0 < args.secs:
    sm.update(20)
    for fr in sm["can"]:
      a = int(fr.address)
      bus = int(fr.src) & 0x07
      is_tx = bool(int(fr.src) & 0x80)
      d = bytes(fr.dat)
      counts[(a, bus, is_tx)] += 1
      if a == A_08F:
        f08f[(bus, is_tx)][d[13]] += 1
        f08f_raw.setdefault((bus, is_tx), d)
      elif a == A_08E:
        f08e_b13[(bus, is_tx)][d[13]] += 1
    for ps in sm["pandaStates"]:
      try:
        tec.append(list(ps.canTxErrorCount))
        rec = list(ps.canRxErrorCount)
      except Exception:
        pass

  dt = time.monotonic() - t0
  print("=" * 78)
  cs = sm["carState"]
  print("车辆 gear=%s vEgo=%.2f EPB=%s   采样 %.1fs"
        % (cs.gearShifter, cs.vEgo, cs.cruiseState.idbEPBActive, dt))
  print("=" * 78)

  print("0x08F 存在性")
  if not f08f:
    print("  !! 两条总线上都没有 0x08F —— 第二条纵向通道在本车配置下不广播")
  for key in sorted(f08f.keys()):
    bus, is_tx = key
    n = sum(f08f[key].values())
    print("  bus%d %s: %d 帧 (%.1f Hz)  b13 分布 %s"
          % (bus, "TX" if is_tx else "RX", n, n / dt,
             {hex(k): v for k, v in dict(f08f[key]).items()}))
    print("    首帧 %s" % f08f_raw[key].hex())
    print("    b13 解码: 0x40=前进 0x80=后退 0x00=空档   实际=%s"
          % {hex(k): {0x40: "前进", 0x80: "后退"}.get(k, "未知") for k in f08f[key]})

  print("-" * 78)
  print("0x08E b13 分布（参照）")
  for key in sorted(f08e_b13.keys()):
    bus, is_tx = key
    dd = dict(f08e_b13[key])
    enc = {hex(k): ((k << 3 | 0) - 1023) for k in dd}
    print("  bus%d %s: %s   -> enc %s"
          % (bus, "TX" if is_tx else "RX", {hex(k): v for k, v in dd.items()},
             {k: v for k, v in enc.items()}))

  print("-" * 78)
  print("总线负载 top12 (addr, bus, TX/RX) -> 帧数 / Hz")
  for (a, bus, is_tx), n in counts.most_common(12):
    print("  0x%03X bus%d %-2s  %6d  %.1f Hz" % (a, bus, "TX" if is_tx else "RX", n, n / dt))

  print("-" * 78)
  if tec:
    print("panda canTxErrorCount 样本(最后 5): %s" % tec[-5:])
  else:
    print("panda canTxErrorCount: 取不到（pandaStates 为空或字段名不同）")
  print("=" * 78)
  return 0


if __name__ == "__main__":
  sys.exit(main())
