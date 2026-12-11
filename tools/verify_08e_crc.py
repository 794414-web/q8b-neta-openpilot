#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_08e_crc.py —— 用原车 ADCS 自己发的 0x08E 校验我们的 CRC/种子表

原理：原车域控发在 bus2 上的 0x08E 自带合法 b7（CHECKSUM 63|8，counter = b6 低 4 位）。
      拿它当"标准答案"，用 carcontroller.py 里同一套
          cal_crc8(get_checksum_data(data))   poly=0x2F init=0xFF xorout=0xFF
      逐帧复算 b7，命中率 100% ⇒ 我们发的帧 CRC 与原厂一致，EPS 不会因校验丢帧；
      命中率 < 100% ⇒ CRC 覆盖范围或种子表错了，EPS 会周期性丢帧 → 扭矩脉冲式抽动。

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_crc.py --secs 8
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_crc.py --secs 8 --id 0B1 --seed 12,243,207,94,6,201,30,183,35,143,78,190,188,108,16,38
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")

CRC_POLY = 0x2F
CRC_INIT = 0xFF
ADCS08E_SEED = (158, 161, 150, 33, 238, 151, 203, 19,
                139, 104, 55, 2, 184, 16, 105, 67)


def cal_crc8(dat):
  crc = CRC_INIT
  for b in dat:
    crc ^= b
    for _ in range(8):
      if crc & 0x80:
        crc = ((crc << 1) ^ CRC_POLY) & 0xFF
      else:
        crc = (crc << 1) & 0xFF
  return crc ^ 0xFF


def checksum_data(data, seed_table):
  buf = [0] * 17
  counter = data[6] & 0x0F
  i = 0
  buf[i] = counter
  i += 1
  for idx in range(len(data)):
    if idx != 7:
      buf[i] = data[idx]
      i += 1
  buf[i] = seed_table[counter]
  return buf


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=8.0)
  ap.add_argument("--id", default="08E")
  ap.add_argument("--seed", default="", help="逗号分隔 16 个种子，覆盖默认 0x08E 表")
  ap.add_argument("--only-car", action="store_true", default=True,
                  help="只看车上收到的帧（原厂标准答案）")
  a = ap.parse_args()

  addr = int(a.id, 16)
  seed = ADCS08E_SEED
  if a.seed:
    seed = tuple(int(x) for x in a.seed.split(","))
    assert len(seed) == 16, "种子表必须是 16 个"

  from cereal import messaging
  sm = messaging.SubMaster(["can"])
  sm.update(0)

  ok = 0
  bad = 0
  bad_by_counter = collections.Counter()
  bad_samples = []
  ours_ok = 0
  ours_bad = 0
  cnt_hist = collections.Counter()

  t0 = time.monotonic()
  while time.monotonic() - t0 < a.secs:
    sm.update(50)
    for c in sm["can"]:
      if int(c.address) != addr:
        continue
      src = int(c.src)
      ours = bool(src & 0x80)
      d = bytes(c.dat)
      if len(d) < 8:
        continue
      counter = d[6] & 0x0F
      want = cal_crc8(checksum_data(d, seed))
      hit = (want == d[7])
      if ours:
        ours_ok += hit
        ours_bad += (not hit)
        continue
      cnt_hist[counter] += 1
      if hit:
        ok += 1
      else:
        bad += 1
        bad_by_counter[counter] += 1
        if len(bad_samples) < 5:
          bad_samples.append((src, d, want))

  total = ok + bad
  print("=" * 92)
  print("addr 0x%03X  原车帧 %d（命中 %d / 失败 %d）  我方TX帧 %d（命中 %d / 失败 %d）"
        % (addr, total, ok, bad, ours_ok + ours_bad, ours_ok, ours_bad))
  if total:
    print("原车帧 CRC 命中率 = %.4f%%" % (100.0 * ok / total))
  print("counter 分布:", dict(sorted(cnt_hist.items())))
  if bad_by_counter:
    print("按 counter 的失败数:", dict(sorted(bad_by_counter.items())))
  for src, d, want in bad_samples:
    print("  失败样本 src=%d %s  算出 b7=%02X 实际 b7=%02X" %
          (src, d.hex(), want, d[7]))
  print("=" * 92)
  if total and bad == 0:
    print("结论: CRC/种子表与原厂一致，EPS 不会因 b7 校验丢帧。")
  elif total:
    print("结论: CRC/种子表不匹配！EPS 会周期性丢帧 → 扭矩脉冲式抽动。需要重拟合。")
  else:
    print("结论: 没抓到原车帧（原车 0x08E 在 bus2，确认 harness 是否还通）")
  return 0


if __name__ == "__main__":
  sys.exit(main())
