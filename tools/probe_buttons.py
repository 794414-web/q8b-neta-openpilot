#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_buttons.py —— 定位「SET / RES / CANCEL 按键到底在哪一帧的哪一位」

为什么需要这个：
  实测 run_20261130_040531.jsonl 里 55508 帧的 0x15B 前三字节**恒为 0**
  （recorder 字段 `key=[0,0,0]`），而 carstate 取按键的唯一路径是：
      cruise_speed_add   = gw['SWSM_A_CruiseSpeed_Add']     # 0x15B b0 bit3..2
      cruise_speed_minus = gw['SWSM_A_CruiseSpeed_Minus']   # 0x15B b0 bit5..4
  后果：巡航设定值无法 +/-，也无法用按键 CANCEL，只能靠 brake 清 acc_enabled，
  而 acc_enabled 又被"D 档 + gear_pos==5"每帧置 True ⇒ 一踩就退、一松就进。

  0x15B 全 0 有三种可能：
    a) 按键信号不在 0x15B，而在别的帧（0x1B0 / 0x2F1 / 0x3Dx …）
    b) 在 0x15B 但位定义不同（起始位 / 字节序）
    c) GW 根本没转发按键（线束只接了底盘主干，车身按键帧在另一条 CAN）

本探针不改任何逻辑，只做一件事：**把你按下的那一下，在总线上抓出来**。

用法（车上，D 档或 P 档都行，先别开 OP 也没关系）：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_buttons.py --secs 30

跑起来之后按顺序按（每下间隔 1.5 秒以上，按完等 1 秒）：
  1. 按一次「+ / RES+」           （巡航加速）
  2. 按一次「- / SET-」           （巡航减速）
  3. 按一次「CANCEL / 取消」
  4. 再按一次「+」

结束时输出 4 段：
  A  0x15B 每个不同形态的原始帧 + b0 的 8 个位
  B  只变化过 <= 6 次的 (ID, 字节) —— 按键帧必然是这种低频、窄变化
  C  全部 ID 的变化次数排行（升序取前 25）
  D  判决：0x15B 是否真的从没变过；若变过，指出是哪个字节哪一位
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402

A_15B = 0x15B

# 车身按键最可能的几个 ID（本车实测存在 0x15B；其余为同平台常见广播帧）
SUSPECT = {0x15B, 0x1B0, 0x2F1, 0x3D1, 0x3D2, 0x0C1, 0x2B0}


def bits(v: int) -> str:
  return "".join("1" if (v >> (7 - i)) & 1 else "0" for i in range(8))


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=30.0)
  ap.add_argument("--warmup", type=float, default=2.0, help="前 N 秒只建基线，不计变化")
  args = ap.parse_args()

  sm = messaging.SubMaster(["can"])
  sm.update(0)

  last = {}                                              # (bus,addr) -> bytes
  changes = collections.Counter()                         # (addr,bus,byte) -> 次数
  seq = collections.defaultdict(list)                     # (addr,bus,byte) -> [(t,old,new)]
  forms = collections.OrderedDict()                       # 0x15B -> raw hex 首次出现顺序
  forms_cnt = collections.Counter()

  t0 = time.monotonic()
  frames = 0
  while time.monotonic() - t0 < args.secs:
    sm.update(100)
    now = time.monotonic() - t0
    for c in sm["can"]:
      frames += 1
      addr = int(c.address)
      bus = int(getattr(c, "src", 0))
      dat = bytes(c.dat)
      k = (bus, addr)
      prev = last.get(k)
      last[k] = dat

      if addr == A_15B:
        hx = dat.hex().upper()
        forms_cnt[hx] += 1
        if hx not in forms:
          forms[hx] = now

      if prev is None or now < args.warmup or len(prev) != len(dat):
        continue
      for i in range(len(dat)):
        if dat[i] != prev[i]:
          ck = (addr, bus, i)
          changes[ck] += 1
          if len(seq[ck]) < 400:
            seq[ck].append((now, prev[i], dat[i]))

  print("=" * 96)
  print("A  0x15B 原始帧形态（按首次出现顺序，最多 12 种）")
  print("=" * 96)
  if not forms:
    print("  总线上**完全没有** 0x15B。⇒ 该车不走这条帧，按键一定在别处。")
  else:
    print("  %-8s %-34s %-8s %s" % ("t", "raw hex (16B)", "次数", "b0 bits"))
    for hx, t in list(forms.items())[:12]:
      b = bytes.fromhex(hx)
      print("  %7.2f  %-34s %-8d %s  b0=0x%02X" % (
        t, hx, forms_cnt[hx], bits(b[0]) if b else "", b[0] if b else 0))
    if len(forms) == 1:
      print("  ⚠ 全程只有一种形态 ⇒ 0x15B 没有携带任何按键信息（或按键没走到这条总线）。")

  print()
  print("=" * 96)
  print("B  低频窄变化的 (ID, 字节) —— 按键帧的特征（变化次数 <= 6）")
  print("=" * 96)
  cand = [(k, v) for k, v in changes.items() if v <= 6]
  if not cand:
    print("  无。说明本窗口内所有变化过的字节都在抖动（噪声/计数/车速），")
    print("  没有出现'按一下变一次'的事件型信号。")
  else:
    print("  %-8s %-6s %-6s %-6s  %s" % ("ID", "src", "字节", "次数", "值序列"))
    for (addr, bus, bi), n in sorted(cand, key=lambda x: x[1]):
      v = " -> ".join("%02X" % nv for _, _, nv in seq[(addr, bus, bi)][:10])
      mark = "  ★疑似按键" if addr in SUSPECT else ""
      print("  0x%03X   %-6d b%-5d %-6d  %s%s" % (addr, bus, bi, n, v, mark))

  print()
  print("=" * 96)
  print("C  全部 ID 变化次数排行（升序前 25）")
  print("=" * 96)
  per_id = collections.Counter()
  for (addr, bus, bi), n in changes.items():
    per_id[(addr, bus)] += n
  print("  %-8s %-6s %-8s %s" % ("ID", "src", "变化次数", ""))
  for (addr, bus), n in per_id.most_common()[-25:][::-1]:
    print("  0x%03X   %-6d %-8d %s" % (addr, bus, n, "★" if addr in SUSPECT else ""))

  print()
  print("=" * 96)
  print("D  判决")
  print("=" * 96)
  print("  帧数 %d   窗口 %.1fs   基线后开始统计 t>%.1fs" % (frames, args.secs, args.warmup))
  b0chg = changes.get((A_15B, 0, 0), 0) + sum(v for (a, b, i), v in changes.items()
                                              if a == A_15B and i == 0)
  if A_15B not in [a for (a, _b) in last]:
    print("  ✗ 总线上没有 0x15B ⇒ 按键在别条总线/别的帧，或者 GW 未转发。")
  elif b0chg == 0:
    print("  ✗ 0x15B 的 b0 全程未变化 ⇒ 按键不是 SWSM 位（或该帧在 P 档被整车网关屏蔽）。")
    print("    接下来查 B 段里的 ★ 行；若无 ★，把按下的时间点告诉我，我按时序对齐查全总线。")
  else:
    print("  ✓ 0x15B b0 变化了 %d 次，看 B 段的值序列确定哪一个 2bit 段对应 + / -。" % b0chg)
  print("  当前 b0 解码（DBC Motorola 口径）：")
  if A_15B in [a for (a, _b) in last]:
    for (bus, addr), dat in last.items():
      if addr != A_15B:
        continue
      b = dat[0]
      print("    src=%d  0x15B b0=0x%02X bits=%s" % (bus, b, bits(b)))
      print("      Speed_Add   (3|2@0+) = %d" % ((b >> 3) & 0x03))
      print("      Speed_Minus (5|2@0+) = %d" % ((b >> 1) & 0x03))
      print("      Dist_Add    (0|1@0+) = %d" % ((b >> 7) & 0x01))
      print("      Dist_Minus  (1|1@0+) = %d" % ((b >> 6) & 0x01))
      print("      Speech      (7|2@0+) = %d" % ((b >> 2) & 0x03))
  return 0


if __name__ == "__main__":
  sys.exit(main())
