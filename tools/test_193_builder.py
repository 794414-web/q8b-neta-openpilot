#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_193_builder.py —— 离线单测 YJ-FIX43 的 0x193 使能帧构造。

拿一帧本车真实 0x193：
  · 用同一套 DBC 解析出 vl 信号字典（等同车上的 CS.Fr08_193_raw_msg）
  · 调 create_lon_enable_193() 构造使能帧
  · 断言：只有 b3 变了（b6 未覆盖时也不变），b20 不变，长度不变

不需要 D 档、不往总线发任何帧。

用法：
  .venv/bin/python tools/test_193_builder.py
"""
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402
from opendbc.car import Bus  # noqa: E402
from opendbc.car.neta.values import DBC  # noqa: E402
from opendbc.can.parser import CANParser  # noqa: E402
from opendbc.can.packer import CANPacker  # noqa: E402
from opendbc.car.neta.carcontroller import create_lon_enable_193  # noqa: E402

A_193 = 0x193
MSG = "ADCS_Fr08_193"


class FakeCAN:
  """create_lon_enable_193 只用到 CAN.CAM。"""
  CAM = 2


def main() -> int:
  sm = messaging.SubMaster(["can"])
  sm.update(0)
  raw = None
  src = 0
  t0 = time.monotonic()
  while time.monotonic() - t0 < 6.0 and raw is None:
    sm.update(20)
    for fr in sm["can"]:
      if int(fr.address) == A_193 and len(fr.dat) >= 24 and not (int(fr.src) & 0x80):
        raw = bytes(fr.dat)
        src = int(fr.src) & 0x07
        break
  if raw is None:
    print("!! 6 秒内没抓到原厂 0x193")
    return 1
  print("原厂 0x193 : %s" % raw.hex())
  print("            b3=0x%02X b6=0x%02X b7=0x%02X b20=0x%02X"
        % (raw[3], raw[6], raw[7], raw[20]))

  fp = DBC[list(DBC.keys())[0]][Bus.pt]
  parser = CANParser(fp, [(MSG, 20)], 2)
  parser.update([(time.monotonic(), [(A_193, raw, src)])])
  vl = dict(parser.vl[MSG])
  packer = CANPacker(fp)

  ok = True

  # ---- 用例 1：默认（b3=0x02，b6 不动）----
  addr, out, bus = create_lon_enable_193(packer, FakeCAN, dict(vl))
  print()
  print("用例1 默认    addr=0x%03X bus=%s len=%d" % (addr, bus, len(out)))
  print("            %s" % out.hex())
  d = [i for i in range(len(raw)) if raw[i] != out[i]]
  print("            差异字节位置: %s" % d)
  if d != [3]:
    print("            !! 期望只差 b3")
    ok = False
  if out[3] != 0x02:
    print("            !! b3 应为 0x02，实际 0x%02X" % out[3])
    ok = False
  if out[20] != raw[20]:
    print("            !! b20 被改了")
    ok = False
  if len(out) != len(raw):
    print("            !! 长度变了")
    ok = False

  # ---- 用例 2：b6 覆盖 0x41 ----
  addr, out2, bus = create_lon_enable_193(packer, FakeCAN, dict(vl), b6=0x41)
  print()
  print("用例2 b6=0x41 addr=0x%03X bus=%s len=%d" % (addr, bus, len(out2)))
  print("            %s" % out2.hex())
  d2 = [i for i in range(len(raw)) if raw[i] != out2[i]]
  print("            差异字节位置: %s" % d2)
  want = sorted([3, 6])
  if d2 != want:
    print("            !! 期望只差 b3 与 b6")
    ok = False
  if out2[6] != 0x41:
    print("            !! b6 应为 0x41，实际 0x%02X" % out2[6])
    ok = False

  # ---- 用例 3：b3 自定义 ----
  addr, out3, bus = create_lon_enable_193(packer, FakeCAN, dict(vl), b3=0x07)
  print()
  print("用例3 b3=0x07 %s" % out3.hex())
  if out3[3] != 0x07:
    print("            !! b3 应为 0x07")
    ok = False

  print()
  print("结果:", "PASS" if ok else "FAIL")
  return 0 if ok else 3


if __name__ == "__main__":
  sys.exit(main())
