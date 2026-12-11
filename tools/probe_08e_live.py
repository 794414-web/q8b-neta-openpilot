#!/usr/bin/env python3
"""probe_08e_live.py —— 从 pandad 的 `can` 流里看我们真正发出去的 0x08E 与车上 0x193 反馈。

零干扰：只订阅 cereal `can` 消息，不碰 panda，不改 Param。

判定依据来自 R203 §2.2 #4：
  完整控车帧（b0=01, b1=0x18, b12.bit0=1）⇒ 车上 0x193 的 b20 变 0x41；
  只有握手位（b0=00, b1=00, b12.bit0=1） ⇒ b20 停在 0x21/0x61/0xA1。
所以「b20 是不是 0x41」就是域控认不认这帧的直接证据。

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_08e_live.py --secs 8
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_08e_live.py --secs 8 --raw
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")

ADDR_08E = 0x08E
ADDR_193 = 0x193

ACCEL_K = 0.0106875
ACCEL_ENC_ZERO = 1023


def decode_08e(dat):
  b = dat
  b0 = b[0]
  b1 = b[1]
  b5 = b[5]
  b6 = b[6]
  b7 = b[7]
  b12 = b[12] if len(b) > 12 else 0
  b13 = b[13] if len(b) > 13 else 0
  b14 = b[14] if len(b) > 14 else 0
  enc = ((b13 << 3) | (b14 >> 5)) - ACCEL_ENC_ZERO
  accel = enc * ACCEL_K
  return {
    "lat_req": b0 & 0x01,
    "long_active": (b1 >> 3) & 0x01,
    "long_enable": (b1 >> 4) & 0x01,
    "turn_type": b5,
    "cnt": b6 & 0x0F,
    "crc": b7,
    "dectostop": (b12 >> 3) & 0x01,
    "driveoff": (b12 >> 4) & 0x01,
    "handshake": b12 & 0x01,
    "b12": b12,
    "enc": enc,
    "accel": accel,
  }


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=8.0)
  ap.add_argument("--raw", action="store_true", help="每 0.5s 打一条原始 hex")
  ap.add_argument("--top", type=int, default=8, help="打印前 N 种不同载荷")
  a = ap.parse_args()

  from cereal import messaging
  sm = messaging.SubMaster(["can", "carState", "carControl"])
  sm.update(0)

  tx_cnt = collections.Counter()      # payload -> n  (我方 08E)
  rx_cnt = collections.Counter()      # payload -> n  (车上 08E)
  tx_bus = collections.Counter()
  rx_bus = collections.Counter()
  b193 = collections.Counter()        # (bus, b20) -> n
  b193_b6 = collections.Counter()
  last_raw_t = 0.0
  vego_min = 99.0
  vego_max = -1.0

  t0 = time.monotonic()
  while time.monotonic() - t0 < a.secs:
    sm.update(50)
    for c in sm["can"]:
      addr = int(c.address)
      src = int(c.src)
      bus = src & 0x7F
      ours = bool(src & 0x80)
      dat = bytes(c.dat)
      if addr == ADDR_08E:
        if ours:
          tx_cnt[dat[:16]] += 1
          tx_bus[bus] += 1
        else:
          rx_cnt[dat[:16]] += 1
          rx_bus[bus] += 1
      elif addr == ADDR_193:
        if len(dat) > 20:
          b193[(bus, dat[20])] += 1
          b193_b6[(bus, dat[6])] += 1

    if sm.updated["can"] and a.raw:
      now = time.monotonic()
      if now - last_raw_t >= 0.5:
        last_raw_t = now
        for payload, _n in list(tx_cnt.most_common(1)):
          d = decode_08e(payload)
          print("RAW t=%5.2f TX %s | lat=%d la=%d le=%d enc=%+d a=%+.2f dts=%d dfo=%d hs=%d cnt=%d"
                % (now - t0, payload.hex(), d["lat_req"], d["long_active"], d["long_enable"],
                   d["enc"], d["accel"], d["dectostop"], d["driveoff"], d["handshake"], d["cnt"]))

    if sm.updated["carState"]:
      v = sm["carState"].vEgo
      vego_min = min(vego_min, v)
      vego_max = max(vego_max, v)

  print("\n===== 我方 TX 0x08E =====")
  print("总帧:", sum(tx_cnt.values()), " bus 分布:", dict(tx_bus))
  for payload, n in tx_cnt.most_common(a.top):
    d = decode_08e(payload)
    print("  n=%-5d %s" % (n, payload.hex()))
    print("        b0=0x%02X lat_req=%d | b1=0x%02X long_active=%d long_enable=%d | b5=0x%02X | b12=0x%02X hs=%d dfo=%d dts=%d | enc=%+d accel=%+.3f | cnt=%d crc=0x%02X"
          % (payload[0], d["lat_req"], payload[1], d["long_active"], d["long_enable"],
             payload[5], d["b12"], d["handshake"], d["driveoff"], d["dectostop"],
             d["enc"], d["accel"], d["cnt"], d["crc"]))

  print("\n===== 车上 RX 0x08E（域控/原车） =====")
  print("总帧:", sum(rx_cnt.values()), " bus 分布:", dict(rx_bus))
  for payload, n in rx_cnt.most_common(3):
    print("  n=%-5d %s" % (n, payload.hex()))

  print("\n===== 车上 0x193 b20（域控 ACK） =====")
  tot = sum(b193.values())
  for (bus, v), n in b193.most_common(10):
    print("  bus%d b20=0x%02X  n=%-6d %5.1f%%" % (bus, v, n, 100.0 * n / max(tot, 1)))
  print("  b6 分布:", [(bus, hex(v), n) for (bus, v), n in b193_b6.most_common(5)])

  print("\nvEgo 范围: %.2f .. %.2f m/s" % (vego_min, vego_max))


if __name__ == "__main__":
  main()
