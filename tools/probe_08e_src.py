#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_08e_src.py —— 判定 0x08E 是否有第二发送者（只收不发）

背景：运行时核验发现 bus2 上存在一条 `0600001C3304...7FE000`（b0=0x06/b5=0x04/b14=0xE0）
的 0x08E，100Hz，与我方 `0000001C3302...7F1000`（b0=0x00/b5=0x02/b14=0x10）不同字节。
两者同时在 bus2 ⇒ 若它来自原车 ADAS ECU，就是"两个发送者抢同一条报文"。

判定方法：停掉 openpilot（我们彻底不发），再用 panda 独占监听。
  停掉后仍能收到 0x08E  → 原车 ECU 在发，bus2 上确实有第二发送者
  停掉后收不到 0x08E    → 之前看到的都是我们自己（回环/网关回灌），无第二发送者

用法（车上，需要 sudo 停服务）：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_08e_src.py --secs 5
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_08e_src.py --secs 5 --keep-op
"""
import argparse
import collections
import subprocess
import sys
import time

ADDR_08E = 0x08E


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=5.0)
  ap.add_argument("--keep-op", action="store_true", help="不停 openpilot（会抢不到 panda）")
  a = ap.parse_args()

  if not a.keep_op:
    print("[1] stop openpilot")
    subprocess.run("sudo -n systemctl stop openpilot", shell=True, timeout=60)

  print("[2] init panda")
  from panda import Panda
  p = Panda()
  try:
    p.set_safety_mode(Panda.SAFETY_ALDOUTPUT)
  except Exception as e:
    print("  set_safety_mode skip:", e)
  for fn in ("set_can_fd", "set_canfd"):
    if hasattr(p, fn):
      try:
        getattr(p, fn)(True)
        print("  CAN FD on via", fn)
      except Exception as e:
        print("  %s fail: %s" % (fn, e))
      break
  try:
    p.set_power_saving(False)
  except Exception:
    pass

  print("[3] listen %.0fs (我方完全静默)" % a.secs)
  cnt = collections.Counter()
  pat = collections.Counter()
  t0 = time.monotonic()
  try:
    while time.monotonic() - t0 < a.secs:
      for fr in p.can_recv():
        addr, dat, bus = fr[0], fr[1], fr[2]
        if addr == ADDR_08E:
          cnt[bus] += 1
          pat[(bus, bytes(dat))] += 1
  finally:
    p.close()

  dt = time.monotonic() - t0
  print("\n================ 结果 ================")
  if not cnt:
    print("0x08E 一帧都没有 —— 我方停发后总线上无人发送，不存在第二发送者。")
  else:
    print("0x08E 仍然存在 → 存在本机之外的发送者。")
    for bus, n in sorted(cnt.items()):
      print("  bus%d  n=%-5d rate=%.1fHz" % (bus, n, n / dt))
    print("  字节串分布（去重）：")
    for (bus, b), n in sorted(pat.items(), key=lambda kv: -kv[1])[:8]:
      print("    bus%d %5d帧  %s   b0=%02X b1=%02X b5=%02X b12=%02X b13=%02X b14=%02X"
            % (bus, n, b.hex().upper(), b[0], b[1], b[5], b[12], b[13], b[14]))

  if not a.keep_op:
    print("\n[4] restart openpilot")
    subprocess.run("sudo -n systemctl restart openpilot", shell=True, timeout=120)
    subprocess.run("sleep 3; systemctl is-active openpilot", shell=True)
  return 0


if __name__ == "__main__":
  sys.exit(main())
