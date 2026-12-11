#!/usr/bin/env python3
"""
can_audit_sources.py —— 统计指定 CAN ID 在总线上的全部来源 (bus/src/b0 分布)

用途: 判定某条报文是否存在双源冲突（例如 0x193 bus2 域控 20Hz vs 本车 100Hz，
      0x0B2/0x08E 是否也有两个发送者互相覆盖）。

用法:
  .venv/bin/python tools/can_audit_sources.py --secs 20 --ids 0x0B2,0x08E,0x193,0x0B1
  .venv/bin/python tools/can_audit_sources.py --secs 20 --ids 0x0B2 --raw   # 打印原始帧样本
"""
import argparse
import time
import sys
import os
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cereal import messaging  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--secs", type=float, default=20.0)
    ap.add_argument("--ids", default="0x0B2,0x08E,0x193,0x0B1")
    ap.add_argument("--raw", action="store_true")
    a = ap.parse_args()

    ids = [int(x, 0) for x in a.ids.split(",")]
    sm = messaging.SubMaster(["can"])
    sm.update(1000)

    per = {i: defaultdict(Counter) for i in ids}   # id -> (bus,src) -> b0 counter
    rate = {i: Counter() for i in ids}             # id -> (bus,src) -> frame count
    samples = defaultdict(list)

    t_end = time.monotonic() + a.secs
    last_t = {}
    while time.monotonic() < t_end:
        sm.update(100)
        if not sm.seen["can"]:
            continue
        for c in sm["can"]:
            if c.address not in per:
                continue
            d = bytes(c.dat)
            k = int(c.src)
            per[c.address][k][d[0]] += 1
            rate[c.address][k] += 1
            if a.raw and len(samples[c.address]) < 8:
                samples[c.address].append((round(time.monotonic(), 3), int(c.src), d.hex().upper()))

    for i in ids:
        n = sum(rate[i].values())
        print("=" * 78)
        print(f"ID 0x{i:03X}  总帧 {n}  ({n / a.secs:.1f} Hz)")
        for src, cnt in sorted(rate[i].items()):
            print(f"  src={src:3d}  {cnt:6d} 帧  {cnt / n * 100:5.1f}%  "
                  f"{cnt / a.secs:6.1f} Hz  b0分布={dict(sorted(per[i][src].items()))}")
        if a.raw and samples[i]:
            print("  样本:")
            for t, src, h in samples[i]:
                print(f"    src={src:3d} {h}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
