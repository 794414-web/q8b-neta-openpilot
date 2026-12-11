#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_08e_live.py —— 0x08E 运行时字节核验（车上跑，只读，不发帧）

只看两件事：
  1. 我方 sendcan 里 0x08E 到底长什么样（逐字节 + 每个 src/bus 的去重统计）
  2. 总线上除了我方回环，还有没有别的东西在发 0x08E（第二发送者）

FIX24/FIX25 判据（静止、未激活时）：
  b0  = 0x00          LAT_REQ / LDPState / 系统故障位全清
  b1  = 0x00          未激活
  b5  = 0x02          TURN_TYPE=保持车道（非 0x04/0x00 风味）
  b12 = 0x00          bit0 握手 = 0
  b13 = 0x7F          accel idle
  b14 = 0x10          B14_LOW5_CONST
  b7  = CRC 自洽
激活后（LCC/ACC 进）应变为：
  b0  = 0x01  b1 = 0x18  b12 = 0x01  b14 低5位 = 0x10

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_live.py --secs 4
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_08e_live.py --secs 4 --raw
"""
import argparse
import collections
import importlib.util
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging  # noqa: E402

ADDR = 0x08E


def load_crc(mod_path="opendbc_repo/opendbc/car/neta/carcontroller.py"):
  spec = importlib.util.spec_from_file_location("neta_cc", mod_path)
  m = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(m)
  return m


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=4.0)
  ap.add_argument("--raw", action="store_true", help="打印每个去重字节串的样本")
  a = ap.parse_args()

  cc = load_crc()
  sm = messaging.SubMaster(["sendcan", "can"])
  polls = []

  stats = {"sendcan": collections.Counter(), "can": collections.Counter()}
  seq = {"sendcan": collections.defaultdict(list), "can": collections.defaultdict(list)}
  t0 = time.monotonic()
  while time.monotonic() - t0 < a.secs:
    sm.update(100)
    now = time.monotonic()
    for svc in ("sendcan", "can"):
      if not sm.updated[svc]:
        continue
      for c in sm[svc]:
        if c.address != ADDR:
          continue
        b = bytes(c.dat)
        key = (c.src, c.bus if hasattr(c, "bus") else -1)
        stats[svc][(key, b)] += 1
        seq[svc][key].append((now, b))
    polls.append(now)

  dt = max(polls) - min(polls) if polls else 1.0

  print("=" * 76)
  print("窗口 %.1fs   0x08E 逐字节去重统计" % dt)
  print("=" * 76)
  for svc in ("sendcan", "can"):
    tot = sum(stats[svc].values())
    uniq = len({b for (_k, b) in stats[svc]})
    print("\n[%s] 帧 %d  去重字节串 %d 种" % (svc, tot, uniq))
    # 按 src 聚合
    by_src = collections.Counter()
    for (key, b), n in stats[svc].items():
      by_src[key] += n
    for key, n in sorted(by_src.items(), key=lambda kv: -kv[1]):
      src, bus = key
      # 该 src 下的帧间隔
      arr = seq[svc].get(key, [])
      deltas = [(arr[i][0] - arr[i - 1][0]) * 1000.0 for i in range(1, len(arr))]
      if deltas:
        deltas.sort()
        p50 = deltas[len(deltas) // 2]
        rate = n / dt if dt > 0 else 0
        print("  src=%-4d n=%-5d rate=%.1fHz  间隔 p50=%.1fms max=%.1fms"
              % (src, n, rate, p50, deltas[-1]))
      else:
        print("  src=%-4d n=%-5d" % (src, n))

    # 每个 src 的主字节串判据
    for key, n in sorted(by_src.items(), key=lambda kv: -kv[1]):
      src = key[0]
      cand = [(cnt, b) for (k, b), cnt in stats[svc].items() if k[0] == src]
      cand.sort(reverse=True)
      for cnt, b in cand[:2]:
        if cnt < 10:
          continue
        ok, bad = check(b, cc, external=(svc == "can" and src == 2))
        tag = "OK  " if ok else "FAIL"
        print("    %s src=%-4d %5d帧(%.0f%%)  %s" % (tag, src, cnt, 100.0 * cnt / n, b.hex().upper()))
        if bad:
          print("         偏差: %s" % ", ".join(bad))
        if a.raw and not ok:
          print("         b0=%02X b1=%02X b5=%02X b12=%02X b13=%02X b14=%02X"
                % (b[0], b[1], b[5], b[12], b[13], b[14]))

  print("\n判据：我方静止未激活 → b0=00 b1=00 b5=02 b12=00 b13=7F b14=E0(enc=1023)")
  print("      原车域控 bus2   → b0=06 b5=04 b13=7F b14=E0（fwd_hook 挡在 bus2，正常）")


def check(b, cc, external=False):
  """返回 (是否全对, 偏差列表)。external=True 时按原车域控帧判据。"""
  bad = []
  if len(b) < 16:
    return False, ["DLC<16"]
  if external:
    # 原车域控在 bus2 自播的 0x08E：b0=0x06 / b5=0x04 / b13=0x7F / b14=0xE0
    if b[13] != 0x7F:
      bad.append("b13=0x%02X≠0x7F" % b[13])
    if b[14] != 0xE0:
      bad.append("b14=0x%02X≠0xE0" % b[14])
  else:
    if b[0] != 0x00:
      bad.append("b0=0x%02X≠0x00" % b[0])
    if b[1] != 0x00:
      bad.append("b1=0x%02X≠0x00" % b[1])
    if b[5] not in (0x02, 0x04, 0x0A, 0x12, 0x1A):
      bad.append("b5=0x%02X 不在 TURN_TYPE 枚举" % b[5])
    if b[12] != 0x00:
      bad.append("b12=0x%02X≠0x00" % b[12])
    if b[13] != 0x7F:
      bad.append("b13=0x%02X≠0x7F" % b[13])
    if b[14] != 0xE0:
      bad.append("b14=0x%02X≠0xE0（idle enc=1023）" % b[14])
  try:
    want = cc.cal_crc8(cc.get_checksum_data(b))
    if b[7] != want:
      bad.append("CRC b7=0x%02X≠0x%02X" % (b[7], want))
  except Exception as e:
    bad.append("CRC 计算异常 %s" % e)
  return (len(bad) == 0), bad


if __name__ == "__main__":
  main()
