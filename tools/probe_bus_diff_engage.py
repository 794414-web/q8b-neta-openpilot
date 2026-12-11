#!/usr/bin/env python3
"""probe_bus_diff_engage.py —— 差分实验：acc_req 从 1 切到 0，看 bus0 上哪些帧变了。

目的：判断 ESP/VCU 到底有没有在听我方 0x08E 的纵向请求。
  · 若某帧内容随 acc_req 变化 → 该帧就是回复，里面有"为什么不让走"的状态位。
  · 若全总线无任何变化 → 纵向通道根本没被认领，缺的是使能/握手，不是剂量。

依赖 patch_testgate_lon.py（/tmp/yj_lon_off 存在 ⇒ acc_req 强制 False）。

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_bus_diff_engage.py --secs 6
"""
import argparse
import collections
import os
import sys
import time

sys.path.insert(0, "opendbc_repo")

GATE = "/tmp/yj_lon_off"


def snap(sm, secs):
  frames = collections.defaultdict(collections.Counter)   # addr -> Counter(payload)
  t0 = time.monotonic()
  while time.monotonic() - t0 < secs:
    sm.update(50)
    for c in sm["can"]:
      src = int(c.src)
      if src & 0x80:            # 只看车上发的
        continue
      if (src & 0x7F) != 0:     # 只看 bus0
        continue
      frames[int(c.address)][bytes(c.dat)] += 1
  return frames


def topline(counter):
  if not counter:
    return b""
  return counter.most_common(1)[0][0]


def bdiff(a, b):
  out = []
  n = max(len(a), len(b))
  for i in range(n):
    x = (a[i] if i < len(a) else 0) ^ (b[i] if i < len(b) else 0)
    if x:
      bits = ["bit%d" % k for k in range(8) if x & (1 << k)]
      out.append("b%d(%s)" % (i, ",".join(bits)))
  return out


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  a = ap.parse_args()

  if not os.path.exists(GATE):
    print("phase A: acc_req=1 (gate off)")
  from cereal import messaging
  sm = messaging.SubMaster(["can"])
  sm.update(0)

  on = snap(sm, a.secs)

  open(GATE, "w").close()
  print("wrote", GATE, "-> acc_req should drop to 0")
  time.sleep(1.0)
  off = snap(sm, a.secs)

  try:
    os.remove(GATE)
  except OSError:
    pass
  print("removed", GATE)

  print("\n%-8s %-8s %s" % ("addr", "状态", "差异"))
  changed = 0
  counter_only = 0
  for addr in sorted(set(on) | set(off)):
    pa = topline(on.get(addr, collections.Counter()))
    pb = topline(off.get(addr, collections.Counter()))
    if pa == pb:
      continue
    d = bdiff(pb, pa)
    # 只由 b6(计数器) / b7(CRC) 引起的差异算噪声
    real = [x for x in d if not (x.startswith("b6(") or x.startswith("b7("))]
    if not real:
      counter_only += 1
      continue
    changed += 1
    print("0x%03X   %s" % (addr, "\n         ".join(real)))
    print("        on : %s" % pa.hex())
    print("        off: %s" % pb.hex())

  print("\n实质变化地址数: %d / %d（另有 %d 个仅 counter/CRC 变化）"
        % (changed, len(set(on) | set(off)), counter_only))


if __name__ == "__main__":
  main()
