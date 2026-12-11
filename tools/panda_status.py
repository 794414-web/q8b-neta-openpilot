#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""panda_status.py —— 查 panda 在线状态、固件版本、当前 safety 模式。"""
import sys

sys.path.insert(0, "opendbc_repo")
sys.path.insert(0, "panda")

from panda import Panda  # noqa: E402


def main() -> int:
  try:
    p = Panda()
  except Exception as e:
    print("Panda() 打开失败:", e)
    return 1

  try:
    print("serial     :", p.get_serial()[0])
  except Exception as e:
    print("serial     : ERR", e)

  try:
    h = p.get_health()
    print("health     :", h)
  except Exception as e:
    print("health     : ERR", e)

  try:
    print("safety_mode:", p.get_safety_mode())
  except Exception as e:
    print("safety_mode: ERR", e)

  try:
    print("hw_type    :", p.get_type())
  except Exception as e:
    print("hw_type    : ERR", e)

  try:
    print("version    :", p.get_version())
  except Exception as e:
    print("version    : ERR", e)

  return 0


if __name__ == "__main__":
  sys.exit(main())
