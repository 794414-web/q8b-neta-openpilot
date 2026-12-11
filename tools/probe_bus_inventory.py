#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_bus_inventory.py —— 停 OP 后总线全地址清单（只收不发）

目的：确认"我方静默时谁还在发 0x08E"，并顺带看清这个发送者的完整 TX 集合。
  若 0x08E 与 0x193/0x136/0x110 等 ADCS 系列同时存在 → 原车 ADAS ECU 活着，
      bus0+bus2 上存在第二发送者，我方 0x08E 是"叠发"，EPS 会收到两份冲突请求。
  若只有 0x08E 单条在发 → 更像车上还挂着另一套只发控车帧的程序。

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_bus_inventory.py --secs 4
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_bus_inventory.py --secs 4 --only 08E,193,136
"""
import argparse
import collections
import subprocess
import sys
import time

WATCH = {
  0x08E: "ADCS_Fr02_08E 行车横纵控",
  0x193: "ADCS_Fr08_193 仪表显示",
  0x136: "ADCS_Fr12_136 报警语音",
  0x110: "BDCS_Fr01_110",
  0x114: "BDCS_Fr16_114",
  0x0B1: "EPS_Fr01_0B1 实际转角",
  0x0B2: "EPS_Fr02_0B2 ADAS_Avail/Active",
  0x0E5: "IDB_Fr01_0E5 踏板",
  0x12D: "制动灯请求",
}


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=4.0)
  ap.add_argument("--keep-op", action="store_true")
  ap.add_argument("--only", default="", help="只看这些地址，逗号分隔十六进制，如 08E,193")
  ap.add_argument("--top", type=int, default=40)
  a = ap.parse_args()

  only = set()
  if a.only:
    for t in a.only.split(","):
      only.add(int(t.strip(), 16))

  if not a.keep_op:
    print("[1] stop openpilot")
    subprocess.run("sudo -n systemctl stop openpilot", shell=True, timeout=90)

  print("[2] init panda")
  from panda import Panda
  p = Panda()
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

  print("[3] listen %.0fs (我方静默)" % a.secs)
  cnt = collections.Counter()
  sample = {}
  t0 = time.monotonic()
  try:
    while time.monotonic() - t0 < a.secs:
      for fr in p.can_recv():
        addr, dat, bus = fr[0], fr[1], fr[2]
        if only and addr not in only:
          continue
        cnt[(bus, addr)] += 1
        sample.setdefault((bus, addr), bytes(dat))
  finally:
    p.close()

  dt = time.monotonic() - t0
  print("\n================ 清单 (%d 个 bus/addr，按帧数降序) ================" % len(cnt))
  print("%-5s %-7s %-8s %-9s %s" % ("bus", "addr", "帧数", "速率", "样本 / 备注"))
  for (bus, addr), n in sorted(cnt.items(), key=lambda kv: -kv[1])[:a.top]:
    d = sample[(bus, addr)]
    note = WATCH.get(addr, "")
    extra = ""
    if addr == 0x08E and len(d) >= 16:
      extra = "  b0=%02X b1=%02X b5=%02X b12=%02X b13=%02X b14=%02X" % (
        d[0], d[1], d[5], d[12], d[13], d[14])
    print("%-5d 0x%03X  %-8d %6.1fHz  %s%s%s"
          % (bus, addr, n, n / dt, d[:16].hex().upper(), extra, ("  " + note) if note else ""))

  print("\n关键判断：")
  adas = [k for k in cnt if k[1] in (0x08E, 0x193, 0x136)]
  if 0x08E in [k[1] for k in cnt]:
    buses = sorted({k[0] for k in cnt if k[1] == 0x08E})
    print("  我方静默时 0x08E 仍在 bus%s 发送 → 车上还有第二个 0x08E 发送者。" % buses)
    if 0x193 in [k[1] for k in cnt]:
      print("  同时 0x193 也在 → 原车 ADAS ECU（ADCS）活着，我方 0x08E 属于叠发。")
    else:
      print("  但 0x193 不在 → 不是完整的原车 ADAS，更像另一套只发控车帧的程序。")
  else:
    print("  我方静默时无 0x08E → 单一发送者，不存在叠发。")
  if adas:
    print("  涉及 ADCS 系列的地址数：%d" % len(adas))

  if not a.keep_op:
    print("\n[4] restart openpilot")
    subprocess.run("sudo -n systemctl restart openpilot", shell=True, timeout=150)
    subprocess.run("sleep 3; systemctl is-active openpilot", shell=True)
  return 0


if __name__ == "__main__":
  sys.exit(main())
