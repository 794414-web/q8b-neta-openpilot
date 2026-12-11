#!/usr/bin/env python3
"""probe_193_live.py —— 对比「我方发出的 0x193」与「车上 bus2 的原厂 0x193」。

位映射已由 tools/verify_193_bitmap.py 实测确认：
  ADCS8_ACCState                  b3.bit0(1)/bit1(2)     1=待机 2=激活
  ADCS8_longitudCtrlSetSpeed      b4 (8 位)
  ADCS8_longitudCtrlSetDistance   b5.bit5|bit6
  ADCS8_longitudCtrlTargetValidity b6.bit0
  ADCS8_NPilot_SysState           b20.bit5|bit6
  ADCS8_NNPSysState               b21.bit5|bit6
  ADCS8_ADAS_DriveOffPossilbe     b26.bit3              ← 起步闸门嫌疑点
  ADCS8_DriveOffinhibitionObjType b27.bit4|bit5

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_193_live.py --secs 4
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")

ADDR = 0x193


def field(dat, byte, bits=8):
  if byte >= len(dat):
    return 0
  return (dat[byte] >> 0) & ((1 << bits) - 1)


def show(tag, dat, n):
  print("%s n=%d len=%d" % (tag, n, len(dat)))
  print("  hex: %s" % dat.hex())
  print("  b3=%02x ACCState=%d | b4=%02x SetSpeed=%d | b5=%02x | b6=%02x validity=%d"
        % (dat[3], dat[3] & 0x03, dat[4], dat[4], dat[5], dat[6], dat[6] & 0x01))
  print("  b20=%02x NPilot=%d | b21=%02x NNP=%d | b26=%02x DriveOffPossible=%d | b27=%02x Inhibit=%d"
        % (dat[20], (dat[20] >> 5) & 0x03, dat[21], (dat[21] >> 5) & 0x03,
           dat[26], (dat[26] >> 3) & 0x01, dat[27], (dat[27] >> 4) & 0x03))


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=4.0)
  a = ap.parse_args()

  from cereal import messaging
  sm = messaging.SubMaster(["can"])
  sm.update(0)

  ours = collections.Counter()     # bus0 ours
  theirs = collections.Counter()   # bus2 car
  t0 = time.monotonic()
  while time.monotonic() - t0 < a.secs:
    sm.update(50)
    for c in sm["can"]:
      if int(c.address) != ADDR:
        continue
      src = int(c.src)
      bus = src & 0x7F
      is_ours = bool(src & 0x80)
      dat = bytes(c.dat)
      if is_ours:
        ours[(bus, dat)] += 1
      else:
        theirs[(bus, dat)] += 1

  print("===== 我方 TX 0x193 =====")
  if not ours:
    print("  (无)")
  for (bus, dat), n in ours.most_common(2):
    show("bus%d ours" % bus, dat, n)

  print("\n===== 车上 RX 0x193 =====")
  if not theirs:
    print("  (无)")
  for (bus, dat), n in theirs.most_common(2):
    show("bus%d car" % bus, dat, n)


if __name__ == "__main__":
  main()
