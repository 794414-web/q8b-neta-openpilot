#!/usr/bin/env python3
"""让 YJForceAccEnabled 成为真正的强制开关，不再被 acc_available 门控。

原版设计里 YJForceAccEnabled 是「无按键场景」的兜底通道，但第一步就要求
acc_available 为真。P 档静止时不踩刹车 -> acc_available=False -> 强制失效，
于是永远无法在不按按键的前提下把 acc_enabled 打上去。

本补丁：
  · force==1 去掉 acc_available 门控（强制开 ACC + LCC）
  · YJForceAccSetSpeed>0 去掉 acc_available 门控（强制设定速度）
  · force==2 / force==3 保留原门控（它们本来就是「可用时才动作」的语义）

用法：
  python tools/fix_force_acc.py --diff|--apply|--revert
"""
import argparse
import shutil
import sys
from pathlib import Path

TARGET = Path("/home/sxq/zuixin/opendbc_repo/opendbc/car/neta/carstate.py")
BACKUP = Path("/tmp/cs_before_force_acc.py")

OLD1 = """    force = Params().get_int('YJForceAccEnabled')                         # L436
    if force == 1 and self.acc_available:                                 # L437
"""
NEW1 = """    force = Params().get_int('YJForceAccEnabled')                         # L436
    if force == 1:                          # 强制通道：不受 acc_available 门控
"""

OLD2 = """    set_speed = Params().get_int('YJForceAccSetSpeed')                    # L456
    if set_speed > 0 and self.acc_available:                              # L457
"""
NEW2 = """    set_speed = Params().get_int('YJForceAccSetSpeed')                    # L456
    if set_speed > 0:                       # 强制通道：不受 acc_available 门控
"""

BLOCKS = [("B1-force1", OLD1, NEW1), ("B2-setspeed", OLD2, NEW2)]


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--diff", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--revert", action="store_true")
    args = ap.parse_args()

    if args.revert:
        if not BACKUP.exists():
            print(f"备份不存在: {BACKUP}")
            return 2
        shutil.copy2(BACKUP, TARGET)
        print(f"已还原: {TARGET}")
        return 0

    src = TARGET.read_text(encoding="utf-8")
    out = src
    hits = []
    for name, old, new in BLOCKS:
        n = out.count(old)
        hits.append((name, n))
        if n == 1:
            out = out.replace(old, new)
    for name, n in hits:
        print(f"  {name}: {'命中 1 处' if n == 1 else f'命中 {n} 处（跳过）'}")

    if args.diff:
        print(f"原大小 {len(src)} B -> 新大小 {len(out)} B")
        return 0

    if any(n != 1 for _, n in hits):
        print("有块未命中唯一位置，拒绝写入")
        return 3

    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if not BACKUP.exists():
        shutil.copy2(TARGET, BACKUP)
        print(f"已备份: {BACKUP}")
    TARGET.write_text(out, encoding="utf-8")
    print(f"已应用: {TARGET} ({len(src)} -> {len(out)} B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
