#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_193_pack.py —— 验证「用 CANPacker 重打包 0x193 是否能 1:1 还原原厂 64 字节」。

方法：
  1. 从 can 流抓一帧本车真实 0x193（bus2 原厂）。
  2. 喂给 CANParser 解析出 vl 信号字典。
  3. 用 CANPacker 按同一套 DBC 重新打包。
  4. 逐字节 diff —— 差异位置就是「DBC 未覆盖位」。

若差异只在 b3/b6/b20/b38 这类已知动态位 ⇒ 可以用 packer 路径构造使能帧。
若差异出现在别处 ⇒ 必须改成「原始字节照抄」路径。

用法：
  .venv/bin/python tools/verify_193_pack.py
"""
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402
from opendbc.car import Bus  # noqa: E402
from opendbc.car.neta.values import DBC  # noqa: E402
from opendbc.can.parser import CANParser  # noqa: E402
from opendbc.can.packer import CANPacker  # noqa: E402

A_193 = 0x193
MSG = "ADCS_Fr08_193"


def main() -> int:
  # ---- 1. 抓一帧原厂 0x193（bus2、非 TX） ----
  sm = messaging.SubMaster(["can"])
  sm.update(0)
  raw = None
  raw_src = 0
  t0 = time.monotonic()
  while time.monotonic() - t0 < 6.0 and raw is None:
    sm.update(20)
    for fr in sm["can"]:
      if int(fr.address) == A_193 and len(fr.dat) >= 24 and not (int(fr.src) & 0x80):
        raw = bytes(fr.dat)
        raw_src = int(fr.src)
        break
  if raw is None:
    print("!! 6 秒内没抓到原厂 0x193")
    return 1
  print("原厂 0x193（%d 字节，src=%d）:" % (len(raw), raw_src))
  print("  " + raw.hex())

  # ---- 2. 用同一套 DBC 解析（cam parser 实际也用 Bus.pt 的 DBC）----
  fp = DBC[list(DBC.keys())[0]][Bus.pt]
  print("DBC:", fp)

  parser = CANParser(fp, [(MSG, 20)], 2)
  parser.update([(time.monotonic(), [(A_193, raw, raw_src & 0x07)])])
  vl = dict(parser.vl[MSG])
  print("解析到 %d 个信号" % len(vl))
  rf = dict(parser.raw_frames)
  print("raw_frames 里 0x193: %s" % (rf.get(A_193, b"").hex() or "(无)"))
  print("raw_frames 与抓包一致: %s" % (rf.get(A_193) == raw))

  # ---- 3. 用 packer 重打包 ----
  pk = CANPacker(fp)
  addr, payload, pbus = pk.make_can_msg(MSG, Bus.cam, vl)
  print("重打包 addr=0x%03X len=%d bus=%s" % (addr, len(payload), pbus))
  print("  " + payload.hex())

  # ---- 4. 逐字节 diff ----
  n = max(len(raw), len(payload))
  diffs = []
  for i in range(n):
    a = raw[i] if i < len(raw) else None
    b = payload[i] if i < len(payload) else None
    if a != b:
      diffs.append((i, a, b))
  print()
  if not diffs:
    print("★ 逐字节完全一致 —— packer 路径可用")
  else:
    print("差异 %d 处：" % len(diffs))
    for i, a, b in diffs:
      print("  b%-3d raw=0x%02X  pack=0x%02X  (xor=0x%02X)" % (i, a, b, a ^ b))
    print()
    print("-> 若差异仅在 b3/b6/b7/b20 及 >b24 的 padding，packer 路径可接受；否则要用 raw 照抄路径")

  # ---- 5. 使能帧预览（只改 b3） ----
  print()
  print("使能帧预览：")
  for b3 in (0x02, 0x03, 0x01):
    d = bytearray(raw)
    d[3] = b3
    print("  b3=0x%02X b6=0x%02X : %s" % (b3, d[6], bytes(d).hex()))
  d = bytearray(raw)
  d[3] = 0x02
  d[6] = 0x41
  print("  b3=0x02 b6=0x41 (Mac) : %s" % bytes(d).hex())
  return 0


if __name__ == "__main__":
  sys.exit(main())
