#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_dbc_all.py —— 全量构造校验：neta_s_canfd 每个报文都能建 CANParser。

用途：改完 DBC 后，重启 openpilot 之前先跑一遍，确认不会因为某条信号写错
      导致上车启动失败。

用法（车上）：
  cd /home/sxq/zuixin && .venv/bin/python tools/check_dbc_all.py
"""
import sys

sys.path.insert(0, "opendbc_repo")

from opendbc.can.dbc import DBC
from opendbc.can.parser import CANParser

DBC_NAME = "neta_s_canfd"


def main():
  d = DBC(DBC_NAME)
  msgs = list(d.msgs.values())
  print(f"{DBC_NAME}: {len(msgs)} 报文")
  for m in msgs:
    print(f"  0x{m.address:03X} {m.name:<22} {len(m.sigs):>2} 信号  dlc={m.size}")

  cp = CANParser(DBC_NAME, [(m.name, 50) for m in msgs], 0)
  print(f"CANParser 构造 {len(msgs)} 条报文：OK")

  # 关键信号在位检查
  want = {
    0x0B1: ["EPS1_SteeringAngle", "EPS1_TorsionBarTorque", "EPS1_RollCounter"],
    0x08E: ["ADCS2_ADAS_EPSAngleReq", "ADCS2_LongitudCtrlTargetAccel"],
  }
  ok = True
  for addr, sigs in want.items():
    m = d.addr_to_msg.get(addr)
    if m is None:
      print(f"[FAIL] 0x{addr:03X} 缺失")
      ok = False
      continue
    have = set(m.sigs.keys()) if isinstance(m.sigs, dict) else {s.name for s in m.sigs}
    for s in sigs:
      if s not in have:
        print(f"[FAIL] 0x{addr:03X} 缺信号 {s}")
        ok = False
  print("关键信号检查:", "OK" if ok else "FAIL")
  return 0 if ok else 1


if __name__ == "__main__":
  sys.exit(main())
