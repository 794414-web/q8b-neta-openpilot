#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""measure_193_timing.py —— 测原厂 0x193 的周期与相位，为"填空隙发"定参数。

结论用途：
  · 原厂 0x193 在 bus2 上的真实周期（决定我方 20Hz 会不会撞）
  · 相邻帧间隔分布（P50/P90/P99/max）—— 我方要发的"空隙"有多宽
  · 我方 TX 0x193 是否真的出现在总线上（FIX43 发送链路是否通）

不改任何东西，只读。P 档也可以跑。

用法：
  .venv/bin/python tools/measure_193_timing.py --secs 6
"""
import argparse
import statistics
import sys
import time
from collections import Counter, defaultdict

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402

A_193 = 0x193
A_08E = 0x08E


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  args = ap.parse_args()

  sm = messaging.SubMaster(["can", "carState"])
  sm.update(0)

  # (bus, src, is_tx) -> 时间戳列表
  stamps = defaultdict(list)
  b3_by_src = defaultdict(Counter)
  b6_by_src = defaultdict(Counter)
  b20_by_src = defaultdict(Counter)
  first = {}
  last = {}
  ours_ts = []          # 我方写的 b3=0x02 帧的时间戳
  ours_by_bus = Counter()
  n193 = 0
  n08e = 0

  t0 = time.monotonic()
  while time.monotonic() - t0 < args.secs:
    sm.update(20)
    for fr in sm["can"]:
      a = int(fr.address)
      if a != A_193:
        if a == A_08E:
          n08e += 1
        continue
      bus = int(fr.src) & 0x07
      is_tx = bool(int(fr.src) & 0x80)
      d = bytes(fr.dat)
      key = (bus, is_tx)
      stamps[key].append(time.monotonic())
      b3_by_src[key][d[3]] += 1
      b6_by_src[key][d[6]] += 1
      b20_by_src[key][d[20]] += 1
      first.setdefault(key, d)
      last[key] = d
      n193 += 1
      if d[3] == 0x02:
        ours_ts.append(time.monotonic())
        ours_by_bus[bus] += 1

  dt_all = time.monotonic() - t0
  print("=" * 78)
  cs = sm["carState"]
  print("车辆 gear=%s vEgo=%.2f EPB=%s   采样 %.1fs   0x193 帧 %d   0x08E 帧 %d"
        % (cs.gearShifter, cs.vEgo, cs.cruiseState.idbEPBActive, dt_all, n193, n08e))
  print("=" * 78)

  if not stamps:
    print("!! 没抓到任何 0x193")
    return 1

  for key in sorted(stamps.keys(), key=lambda k: (k[0], k[1])):
    bus, is_tx = key
    ts = stamps[key]
    label = "bus%d %s" % (bus, "TX(我方)" if is_tx else "RX(原厂)")
    print("[%s] 帧数 %d  平均 %.1f Hz" % (label, len(ts), len(ts) / dt_all if dt_all > 0 else 0))
    if len(ts) >= 3:
      gaps = [(ts[i + 1] - ts[i]) * 1000.0 for i in range(len(ts) - 1)]
      gaps.sort()
      p = lambda q: gaps[min(len(gaps) - 1, int(q * len(gaps)))]
      print("    间隔 ms: min %.1f  P50 %.1f  P90 %.1f  P99 %.1f  max %.1f"
            % (gaps[0], p(0.50), p(0.90), p(0.99), gaps[-1]))
      big = sum(1 for g in gaps if g > 30.0)
      print("    >30ms 的空隙占比 %.1f%% (%d/%d)" % (100.0 * big / len(gaps), big, len(gaps)))
    print("    b3 分布: %s" % {hex(k): v for k, v in dict(b3_by_src[key]).items()})
    print("    b6 分布: %s" % {hex(k): v for k, v in dict(b6_by_src[key]).items()})
    print("    b20 分布: %s" % {hex(k): v for k, v in dict(b20_by_src[key]).items()})
    print("    首帧 %s" % first[key].hex())
    print("    末帧 %s" % last[key].hex())
    print()

  # 跨源比较 b20：我方发出的帧 b20 必须与原厂一致，否则双闪
  rx_keys = [k for k in stamps if not k[1]]
  tx_keys = [k for k in stamps if k[1]]
  if tx_keys and rx_keys:
    rx20 = set(b20_by_src[rx_keys[0]].keys())
    tx20 = set(b20_by_src[tx_keys[0]].keys())
    print("b20 对比: 原厂集合 %s / 我方集合 %s -> %s"
          % ({hex(x) for x in rx20}, {hex(x) for x in tx20},
             "一致" if tx20 <= rx20 else "!! 我方出现了原厂没有的 b20，会双闪"))
  if not tx_keys:
    print("我方 TX 0x193 帧数 = 0 —— FIX43 还没触发（需要 acc_req，或加 YJ193Force）")

  # ---- 我方 b3=0x02 帧的真实间隔（诊断 2x 频率） --------------------------
  print("-" * 78)
  if ours_ts:
    gaps = [(ours_ts[i + 1] - ours_ts[i]) * 1000.0 for i in range(len(ours_ts) - 1)]
    gaps_sorted = sorted(gaps)
    p = lambda q: gaps_sorted[min(len(gaps_sorted) - 1, int(q * len(gaps_sorted)))]
    print("我方 b3=0x02 帧: %d 帧 / %.1fs = %.2f Hz   分布: %s"
          % (len(ours_ts), dt_all, len(ours_ts) / dt_all if dt_all else 0,
             {"bus%d" % k: v for k, v in dict(ours_by_bus).items()}))
    print("  间隔 ms: min %.1f  P10 %.1f  P50 %.1f  P90 %.1f  max %.1f"
          % (gaps_sorted[0], p(0.10), p(0.50), p(0.90), gaps_sorted[-1]))
    print("  前 12 帧相对时刻(ms): %s"
          % ["%.0f" % ((t - ours_ts[0]) * 1000.0) for t in ours_ts[:12]])
  else:
    print("我方 b3=0x02 帧: 0")
  print("=" * 78)
  return 0


if __name__ == "__main__":
  sys.exit(main())
