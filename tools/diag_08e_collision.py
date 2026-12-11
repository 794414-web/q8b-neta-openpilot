#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diag_08e_collision.py —— 控车帧 TX 通断 + 叠发定量（车上跑，只读）

panda 的 bus 编码（panda/python/__init__.py unpack_can_buffer）：
  bus  = (header[0]>>1)&0x7
  +128 表示 returned（本机发出后被回读，即"发出去了"）
  +192 表示 rejected（本机发出被 safety_tx_hook 拒掉 / 丢仲裁 / 无 ACK）

为什么看这个
------------
safety_neta.h 的白名单 NETA_TX_MSGS 决定"哪些帧能发、从哪条总线上发"：
  {0x08E, 0, 16}   → 0x08E 只允许 bus0
  {0x193, 0, 64}   → 0x193 只允许 bus0（而 0x193 是原车域控的 ID，见 OEM master DBC：
                     "我们不发0x193…发=抢原厂ID必TEC涨"）
  不在白名单的组合一律 rejected，车上一帧都不会出去。所以"代码里改了" ≠ "车上发了"。

判定表
------
  我方 addr 在 busN 的 returned > 0        → 真的发出去了
  我方 addr 在 busN 的 rejected 占比 > 5%   → 没发出去（白名单/仲裁/无 ACK）
  0x08E 外部帧只在 bus2                    → 正常：原车域控在 bus2 播，
                                             neta_fwd_hook(YJ_08E_FWD_MODE=1) 刻意挡住
                                             不让它桥进 bus0，EPS 只看我方 bus0 帧
  0x08E 外部帧出现在 bus0                  → 真问题：fwd 没挡住 / 有人直连 bus0 发 0x08E

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/diag_08e_collision.py --secs 6
  cd /home/sxq/zuixin && .venv/bin/python tools/diag_08e_collision.py --addr 08E,193,0B1 --secs 6
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402


def decode(src):
  bus = src & 0x7
  returned = bool(src & 0x80)
  rejected = (src & 0xC0) == 0xC0
  return bus, returned, rejected


def sig_08e(b):
  if len(b) < 15:
    return "短帧"
  if b[14] & 0x1F == 0x10 and b[5] in (0x02, 0x0A, 0x12, 0x1A):
    return "我方(b5=02/0A/12/1A, b14低5=10)"
  if b[14] == 0xE0 and b[5] in (0x00, 0x04):
    return "OEM签名(b5∈00/04, b14=E0)"
  return "未知(b5=%02X b14=%02X)" % (b[5], b[14])


def sig_193(b):
  if len(b) < 21:
    return "短帧"
  lcc = (b[20] >> 7) & 0x01
  return "b20=%02X" % b[20]


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  ap.add_argument("--addr", default="08E", help="逗号分隔十六进制，默认 08E")
  a = ap.parse_args()

  addrs = [int(t.strip(), 16) for t in a.addr.split(",") if t.strip()]
  sm = messaging.SubMaster(["can", "sendcan"])
  ext = collections.Counter()   # (addr, bus, sig)
  ret = collections.Counter()   # (addr, bus, rejected)
  t0 = time.monotonic()
  while time.monotonic() - t0 < a.secs:
    sm.update(100)
    if not sm.updated["can"]:
      continue
    for c in sm["can"]:
      if c.address not in addrs:
        continue
      b = bytes(c.dat)
      bus, returned, rejected = decode(c.src)
      if returned or rejected:
        ret[(c.address, bus, rejected)] += 1
      else:
        sig = sig_08e(b) if c.address == 0x08E else (sig_193(b) if c.address == 0x193 else b[:16].hex().upper())
        ext[(c.address, bus, sig)] += 1

  dt = time.monotonic() - t0
  print("=" * 78)
  print("TX 通断诊断   窗口 %.1fs   地址 %s" % (dt, ",".join("0x%03X" % x for x in addrs)))
  print("=" * 78)

  print("\n[A] 外部收到的帧（不是本机发的）")
  if not ext:
    print("    （无）")
  for (addr, bus, sig), n in sorted(ext.items(), key=lambda kv: -kv[1]):
    print("    0x%03X bus%d %-36s n=%-5d %.1fHz" % (addr, bus, sig, n, n / dt))

  print("\n[B] 本机发出后的回读")
  if not ret:
    print("    （无）—— 我方根本没发这个地址")
  for (addr, bus, rejected), n in sorted(ret.items()):
    tag = "REJECTED(没发出去)" if rejected else "OK(发出去了)"
    print("    0x%03X bus%d %-20s n=%-5d %.1fHz" % (addr, bus, tag, n, n / dt))

  print("\n================ 结论 ================")
  for addr in addrs:
    ok = sum(n for (ad, bus, rj), n in ret.items() if ad == addr and not rj)
    rj = sum(n for (ad, bus, rj), n in ret.items() if ad == addr and rj)
    ext_buses = sorted({bus for (ad, bus, sig), n in ext.items() if ad == addr})
    print("\n0x%03X：发出 %d 帧，被拒 %d 帧%s" % (addr, ok, rj,
          ("，外部源在 bus%s" % ext_buses) if ext_buses else "，无外部源"))
    if rj and ok == 0:
      print("  [!!] 全部被拒 —— 该地址/总线组合不在 NETA_TX_MSGS 白名单，车上零发射。")
    elif rj:
      print("  [!] 部分被拒 %.0f%% —— 丢仲裁或该总线无 ACK。" % (100.0 * rj / (ok + rj)))
    if addr == 0x08E:
      if 0 in ext_buses:
        print("  [!!] bus0 出现外部 0x08E —— fwd_hook 没挡住，EPS 会同时看到两份冲突请求。")
      elif 2 in ext_buses:
        print("  [OK] 外部 0x08E 只在 bus2（原车域控），符合 YJ_08E_FWD_MODE=1 设计。")
      if ok > 0:
        print("  [OK] 我方 bus0 0x08E 以 %.1fHz 正常发出。" % (ok / dt))
    if addr == 0x193:
      print("  [注意] OEM master DBC 定案：不发 0x193（抢原厂 ID 会涨 TEC）。")
  return 0


if __name__ == "__main__":
  sys.exit(main())
