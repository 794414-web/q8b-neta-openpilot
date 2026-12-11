#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_193_fields.py —— 只读 cereal can 流，统计 0x193 的 len / b3 / b20 逐字节分布。

判据（C3L 原版发送方式）：
  bus0 我方 TX 0x193
    len == 64
    频率 ≈ 控制周期频率（原版无条件每帧发，100 Hz）
    b3 & 0x07 ∈ {1, 2}          （ADCS8_ACCState: 1=未激活 2=激活）
    b20 出现 ≥ 3 种取值          （原厂序列字节，逐帧变化；恒定即跳号或自造）
  bus2 车上 RX 0x193 保持原厂 20 Hz、b3 & 0x07 ∈ {6, 7}

用法：
  .venv/bin/python tools/probe_193_fields.py --secs 8
  .venv/bin/python tools/probe_193_fields.py --secs 8 --addr 08E --bytes 0,1,7
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=8.0)
  ap.add_argument("--addr", default="193", help="十六进制地址，默认 193")
  ap.add_argument("--bytes", default="3,20", help="要统计分布的字节下标，逗号分隔")
  a = ap.parse_args()

  addr = int(a.addr, 16)
  want = [int(x) for x in a.bytes.split(",") if x.strip() != ""]

  from cereal import messaging
  sm = messaging.SubMaster(["can"])
  t0 = time.monotonic()

  # key = (bus, is_tx)
  cnt = collections.Counter()
  lens = collections.defaultdict(collections.Counter)
  dist = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
  first_t = {}
  last_t = {}

  while time.monotonic() - t0 < a.secs:
    sm.update(200)
    if not sm.updated["can"]:
      continue
    for m in sm["can"]:
      if m.address != addr:
        continue
      is_tx = bool(m.src & 0x80)
      key = (m.src & 0x03, is_tx)
      cnt[key] += 1
      lens[key][len(m.dat)] += 1
      for b in want:
        if b < len(m.dat):
          dist[key][b][m.dat[b]] += 1
      now = time.monotonic()
      first_t.setdefault(key, now)
      last_t[key] = now

  print("=" * 78)
  print("addr 0x%03X  窗口 %.1f s" % (addr, a.secs))
  print("=" * 78)
  for key in sorted(cnt, key=lambda k: (k[0], not k[1])):
    bus, is_tx = key
    n = cnt[key]
    span = max(last_t[key] - first_t[key], 1e-6)
    rate = (n - 1) / span if n > 1 else 0.0
    print("-" * 78)
    print("bus%d  %s  frames=%d  rate=%.1f Hz" % (bus, "OP TX" if is_tx else "车上 RX", n, rate))
    print("  len 分布: " + ", ".join("%d x%d" % (k, v) for k, v in sorted(lens[key].items())))
    for b in want:
      d = dist[key][b]
      if not d:
        continue
      top = d.most_common(8)
      tot = sum(d.values())
      line = ", ".join("0x%02X x%d(%.0f%%)" % (k, v, 100.0 * v / tot) for k, v in top)
      print("  b%-2d 取值数=%-3d %s" % (b, len(d), line))
  print("=" * 78)

  for key in cnt:
    bus, is_tx = key
    if not is_tx:
      continue
    ok_len = set(lens[key]) == {64}
    b3 = dist[key].get(3, {})
    acc_states = sorted({v & 0x07 for v in b3})
    ok_b3 = set(acc_states) <= {1, 2} and len(acc_states) > 0
    b20 = dist[key].get(20, {})
    ok_b20 = len(b20) >= 3
    verdict = []
    verdict.append("len=64 %s" % ("OK" if ok_len else "FAIL"))
    verdict.append("b3&7=%s %s" % (acc_states, "OK" if ok_b3 else "FAIL"))
    verdict.append("b20 种类=%d %s" % (len(b20), "OK" if ok_b20 else "FAIL(序列未跟随)"))
    print("bus%d TX 判据: %s" % (bus, " | ".join(verdict)))


if __name__ == "__main__":
  main()
