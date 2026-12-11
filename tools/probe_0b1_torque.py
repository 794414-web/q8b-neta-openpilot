#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_0b1_torque.py —— 判定 EPS_Fr01_0B1 的转向扭矩到底是 8 位还是 11 位。

问题
----
移植版 DBC 写的是：
    SG_ EPS1_TorsionBarTorque : 7|11@0+ (0.01,-10.24)
OEM 主 DBC 写的是：
    SG_ STEERING_TORQUE       : 7|8@0+  (1,-126)      "cnt"
    SG_ ROLL_CNT              : 15|3@0+ (1,0)          <- b1 的 bit7..bit5

两者差 3 个位。如果 OEM 对，那 b1[7:5] 是**滚动计数器**，移植版把它并进扭矩
高 3 位，扭矩会每帧跳 2.56 Nm，驾驶员脱手判定（STEER_DRIVER_TAKEROVER=3.5）
就成了随机数。

判据（不需要开车，车上 OP 运行时只读 msgq 即可）
------------------------------------------------
  1) b1[7:5] 是否按 0..7 循环   -> 是计数器 ⇒ OEM 对，11 位是错的
  2) 两种解法的逐帧抖动 (mean |Δ|)
       8 位  : v = b0 - 126
      11 位  : v = (b0 | (b1>>5)<<8) * 0.01 - 10.24
     真实物理量（方向盘静止或缓慢转动）抖动应该很小；
     错的那个会带 2.56 Nm 的量化台阶，mean|Δ| 明显更大。

用法（车上）
-----------
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_0b1_torque.py --secs 6
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_0b1_torque.py --secs 6 --addr 0B2
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging  # noqa: E402


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  ap.add_argument("--addr", default="0B1", help="十六进制地址，默认 0B1")
  a = ap.parse_args()
  addr = int(a.addr, 16)

  sm = messaging.SubMaster(["can"])
  frames = []          # (t, bus, src, bytes)
  t0 = time.monotonic()
  while time.monotonic() - t0 < a.secs:
    sm.update(100)
    if not sm.updated["can"]:
      continue
    now = time.monotonic()
    for c in sm["can"]:
      if c.address != addr:
        continue
      frames.append((now, getattr(c, "bus", -1), c.src, bytes(c.dat)))

  if not frames:
    print(f"[FAIL] {a.secs}s 内没抓到 0x{addr:03X}，确认 OP 在跑且该帧在总线上")
    return 2

  print(f"0x{addr:03X}  抓到 {len(frames)} 帧 / {a.secs}s "
        f"= {len(frames) / a.secs:.1f}Hz")

  by_key = collections.defaultdict(list)
  for t, bus, src, dat in frames:
    by_key[(bus, src)].append((t, dat))
  for key, seq in sorted(by_key.items()):
    print(f"  bus={key[0]} src={key[1]}  {len(seq)} 帧")
  bus, src = max(by_key.items(), key=lambda kv: len(kv[1]))[0]
  seq = by_key[(bus, src)]
  print(f"\n取样本量最大的 bus={bus} src={src}（{len(seq)} 帧）做分析\n")

  # ---- 1) b1[7:5] 是否循环 ----
  hi = [d[1] >> 5 for _, d in seq]
  b1all = [d[1] for _, d in seq]
  cnt = collections.Counter(hi)
  deltas = [(b - a) & 0x7 for a, b in zip(hi, hi[1:])]
  dstat = collections.Counter(deltas)
  print("b1[7:5] 取值分布 :", dict(sorted(cnt.items())))
  print("b1[7:5] 相邻差值 :", dict(sorted(dstat.items())), " (0=不滚动 1=+1循环 7=-1循环)")
  print("b1 原始字节分布  :", {f'0x{k:02X}': v for k, v in sorted(collections.Counter(b1all).items())[:12]})
  rolling = dstat.get(1, 0) / max(len(deltas), 1)
  print(f"按 +1 循环的比例 : {rolling * 100:.1f}%")

  # ---- 2) 两种解的抖动 ----
  def v8(d):
    return float(d[0]) - 126.0

  def v11(d):
    return ((d[0] | ((d[1] >> 5) << 8)) * 0.01) - 10.24

  for name, fn in (("8bit   ", v8), ("11bit  ", v11)):
    vals = [fn(d) for _, d in seq]
    jumps = [abs(b - a) for a, b in zip(vals, vals[1:])]
    mean = sum(jumps) / max(len(jumps), 1)
    mx = max(jumps) if jumps else 0
    print(f"{name} 范围 [{min(vals):+.2f}, {max(vals):+.2f}]  "
          f"mean|Δ|={mean:.3f}  max|Δ|={mx:.2f}")

  # ---- 3) 结论 ----
  print("\n---- 判定 ----")
  if rolling > 0.7:
    print("  b1[7:5] 按 +1 循环 ⇒ OEM 的 ROLL_CNT 成立，11 位扭矩是错的")
    print("  修法：DBC 改回 7|8，按实际物理量选 scale（OEM 给的是 counts 1,-126）")
  elif rolling < 0.1 and dstat.get(0, 0) / max(len(deltas), 1) > 0.8:
    print("  b1[7:5] 恒定不变 ⇒ 不是计数器，11 位扭矩可能成立（需再看量级是否合理）")
  else:
    print("  b1[7:5] 变化无规律 ⇒ 既不像计数器也不像扭矩高位，需人工看原始字节")

  # ---- 4) 原始字节样本 ----
  print("\n前 16 帧原始字节：")
  for t, d in seq[:16]:
    print(f"  t={t - seq[0][0]:6.3f}  b0=0x{d[0]:02X} b1=0x{d[1]:02X} "
          f"b2=0x{d[2]:02X} b3=0x{d[3]:02X} | 8bit={v8(d):+7.1f}  11bit={v11(d):+7.2f}")
  return 0


if __name__ == "__main__":
  sys.exit(main())
