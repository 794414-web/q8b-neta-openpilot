#!/usr/bin/env python3
"""恢复 acc_available 的原版双入口判据。

原版（neta_decrypted/compare/x/明文/carstate.py.1shot.cdc.py L183-186）:
    if not raw.gear_shifter_raw == 4 and raw.brake_pressed:
        self.acc_available = True
    else:
        self.acc_available = False

即「非 D 档 + 踩刹车」是原版主路径（P/N 停车设定 ACC）。
小主机被改成「D 档 + 不踩刹车」单一入口，于是：
  P 档静止 -> acc_available=False -> YJForceAccEnabled 也被门控掉
  -> acc_enabled 永远 False -> 0x193 b3 恒 0x01 -> 永远进不了 ADAS 对话。

本补丁改为两条并集，两种入口都放通：
  · D 档不踩刹车（行驶中调速）
  · 非 D 档踩刹车（P/N 停车设定，原版主路径）

用法：
  python tools/fix_acc_available.py --diff
  python tools/fix_acc_available.py --apply
  python tools/fix_acc_available.py --revert
"""
import argparse
import shutil
import sys
from pathlib import Path

TARGET = Path("/home/sxq/zuixin/opendbc_repo/opendbc/car/neta/carstate.py")
BACKUP = Path("/tmp/cs_before_acc_available.py")

OLD1 = """  def _update_acc_state_machine(self, raw):
    if raw.gear_shifter_raw == 4 and not raw.brake_pressed:                # L379
      self.acc_available = True                                           # L380
    else:
      self.acc_available = False                                          # L382
"""

NEW1 = """  def _update_acc_state_machine(self, raw):
    # 原版（carstate.py.1shot.cdc.py L183-186）：acc_available 由「档位 + 刹车」组合决定。
    # 旧实现只留「D 且不踩刹车」，把「非 D 档踩刹车（P/N 停车设定）」这条原版主路径堵死：
    # P 档下 acc_available 恒 False => YJForceAccEnabled 也被门控 => b3 恒 0x01。
    # 现在两条并集：D 不踩刹车（行驶调速） + 非 D 踩刹车（停车设定）。
    self.acc_available = ((raw.gear_shifter_raw == 4 and not raw.brake_pressed) or
                          (raw.gear_shifter_raw != 4 and raw.brake_pressed))   # L379-L382
"""

OLD2 = """    # 现在：挂 D 且未踩刹车 → 允许按键；P/R/N → 禁止。
    if raw.gear_shifter_raw == 4 and not raw.brake_pressed:
      self.acc_off = 0
    elif raw.gear_shifter_raw in (1, 2, 3):
"""

NEW2 = """    # 现在：acc_available 为真即解锁按键；P/R/N 且不可用 → 禁止。
    if self.acc_available:
      self.acc_off = 0
    elif raw.gear_shifter_raw in (1, 2, 3):
"""

OLD3 = """    if raw.gear_shifter_raw == 4 and not raw.brake_pressed:
      self.acc_off = 0
      # 设定值只在尚未设定时初始化一次，之后由按键 / YJForceAccSetSpeed 改
      if self.cruise_speed <= 0.0:
        self.cruise_speed = max(raw.v_ego_raw, MIN_CRUISE_SPEED)
"""

NEW3 = """    if self.acc_available:
      self.acc_off = 0
      # 设定值只在尚未设定时初始化一次，之后由按键 / YJForceAccSetSpeed 改
      if self.cruise_speed <= 0.0:
        self.cruise_speed = max(raw.v_ego_raw, MIN_CRUISE_SPEED)
"""

BLOCKS = [("B1-acc_available", OLD1, NEW1),
          ("B2-acc_off", OLD2, NEW2),
          ("B3-cruise_init", OLD3, NEW3)]


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--diff", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--revert", action="store_true")
    args = ap.parse_args()

    if not TARGET.exists():
        print(f"目标不存在: {TARGET}")
        return 2

    if args.revert:
        if not BACKUP.exists():
            print(f"备份不存在，无法还原: {BACKUP}")
            return 2
        shutil.copy2(BACKUP, TARGET)
        print(f"已还原: {TARGET} <- {BACKUP}")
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
        changed = sum(1 for a, b in zip(src.splitlines(), out.splitlines()) if a != b)
        print(f"变化行数 {changed}")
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
