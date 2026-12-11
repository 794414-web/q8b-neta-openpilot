#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""flash_panda.py —— 把刚编好的 panda_h7.bin.signed 刷进 panda。

前提：openpilot.service 必须已停（pandad 占着 USB，否则 LIBUSB_ERROR_BUSY）。

流程：
  1. 打印当前固件版本 / safety 模式
  2. panda.flash()（自动用 panda/board/obj/panda_h7.bin.signed）
  3. 重新连上并打印新版本

用法：
  .venv/bin/python tools/flash_panda.py --dry
  .venv/bin/python tools/flash_panda.py
"""
import os
import sys
import time

sys.path.insert(0, "opendbc_repo")
sys.path.insert(0, "panda")

from panda import Panda  # noqa: E402

FIRMWARE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "panda", "board", "obj", "panda_h7.bin.signed")
FIRMWARE = os.path.normpath(FIRMWARE)


def info(p, tag):
  try:
    print("%-8s version=%r" % (tag, p.get_version()))
  except Exception as e:
    print("%-8s version ERR %s" % (tag, e))
  try:
    print("%-8s hw_type=%s" % (tag, p.get_type()))
  except Exception as e:
    print("%-8s hw_type ERR %s" % (tag, e))


def main() -> int:
  if not os.path.exists(FIRMWARE):
    print("!! 找不到固件:", FIRMWARE)
    return 1
  print("固件:", FIRMWARE)
  print("大小:", os.path.getsize(FIRMWARE))
  print("mtime:", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(FIRMWARE))))
  print("md5  :", end=" ")
  import hashlib
  print(hashlib.md5(open(FIRMWARE, "rb").read()).hexdigest())

  if "--dry" in sys.argv:
    print("[dry] 不刷写")
    return 0

  try:
    p = Panda()
  except Exception as e:
    print("!! Panda() 打开失败（pandad 还在跑？）:", e)
    return 2
  info(p, "before")

  print("开始刷写 ...")
  t0 = time.monotonic()
  try:
    p.flash()
  except Exception as e:
    print("!! flash() 异常:", e)
    print("   若 panda 已进 bootstub，重跑本脚本或 Panda.recover()")
    return 3
  print("刷写完成，用时 %.1fs" % (time.monotonic() - t0))

  time.sleep(2.0)
  for attempt in range(10):
    try:
      p2 = Panda()
      info(p2, "after")
      return 0
    except Exception as e:
      print("  reconnect %d: %s" % (attempt, e))
      time.sleep(2.0)
  print("!! 刷写后 20s 内连不上")
  return 4


if __name__ == "__main__":
  sys.exit(main())
