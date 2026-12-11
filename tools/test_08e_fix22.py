#!/usr/bin/env python3
"""YJ-FIX22 离线单测：直接调用 create_control_ADCS_Fr02_08E，检查 0x08E 帧内容。

判据：
  1) lcc_req=True 与 lcc_req=False 两帧的差异 bit 集合，必须包含 LDPState 的位置
  2) 注入的 Angle 能被 (b3 & 0x3F) << 8 | b4 正确读回
  3) AccCtrlReq / longitudCtrlType 随 acc_req 变化
  4) 0x08E 的 CRC（b7）在两帧都非 0（原车模板 b7 也是非 0）

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/test_08e_fix22.py
"""
import sys

sys.path.insert(0, "opendbc_repo")

from opendbc.can.packer import CANPacker
from opendbc.car.neta.carcontroller import create_control_ADCS_Fr02_08E

DBC = "neta_s_canfd"


class CAN:
  """最小替身：create_control_ADCS_Fr02_08E 只用 CAN.ECAN 作为总线号。"""
  ECAN = 1


def build(packer, raw, lcc_req, angle, acc_req, accel):
  out = create_control_ADCS_Fr02_08E(
    packer, CAN, dict(raw),
    lcc_req=lcc_req,
    steer_angle_des=angle,
    acc_req=acc_req,
    accel_des=accel,
    dec_to_stop_req=0,
    drive_off_req=0,
    light=0,
    ihbc=0,
    lead_distance=0.0,
    min_follow_dist_threshold=0.0,
    ego_speed_kph=30.0,
    min_ego_speed_threshold=0,
    lead_rel_speed=0.0,
    min_lead_speed_threshold=0.0,
    steering_angle_deg=0.0,
    min_steer_angle_threshold=0,
    counter=5,
    bypass=False,
  )
  return bytes(out[1])


def bitdiff(a, b):
  out = []
  for i in range(len(a)):
    x = a[i] ^ b[i]
    for bit in range(8):
      if x >> bit & 1:
        out.append((i, bit))
  return out


def angle_readback(d):
  raw = ((d[3] & 0x3F) << 8) | d[4]
  return raw * 0.1 - 720.0


def main():
  packer = CANPacker(DBC)
  raw = {}

  on = build(packer, raw, True, 3.35, True, -1.5)
  off = build(packer, raw, False, 0.0, False, 0.0)

  print("ON  ", on.hex().upper())
  print("OFF ", off.hex().upper())
  print()

  diffs = bitdiff(on, off)
  print("差异 bit（byte, bit_in_byte）:", diffs)
  print()

  ok = True

  # 判据 1：LDPState 的落点必须在差异集里。
  # 生产 packer 对 ADCS2_EPS_LDPState(3|3) 的落点，由 tools/verify_08e_bits.py 实测为 byte0 bit2。
  if (0, 2) in diffs:
    print("PASS 判据1: byte0.bit2 随 lcc_req 变化（LDPState 已写入）")
  else:
    print("FAIL 判据1: byte0.bit2 未变化，LDPState 仍未被写")
    ok = False

  # 判据 2：ReqSt
  if (on[0] & 1) == 1 and (off[0] & 1) == 0:
    print("PASS 判据2: AngleReqSt 随 lcc_req 置位/清零")
  else:
    print(f"FAIL 判据2: on.b0={on[0]:02X} off.b0={off[0]:02X}")
    ok = False

  # 判据 3：角度回读
  a = angle_readback(on)
  if abs(a - 3.35) < 0.35:
    print(f"PASS 判据3: 角度回读 {a:.2f} deg（注入 3.35）")
  else:
    print(f"FAIL 判据3: 角度回读 {a:.2f} deg（注入 3.35）")
    ok = False

  # 判据 4：CRC 位非零
  if on[7] != 0 and off[7] != 0:
    print(f"PASS 判据4: CRC b7 on={on[7]:02X} off={off[7]:02X}")
  else:
    print(f"FAIL 判据4: CRC b7 on={on[7]:02X} off={off[7]:02X}")
    ok = False

  # 判据 5：AccCtrlReq / longitudCtrlType 随 acc_req 变化（差异集含 byte14 bit4 或 byte12/13）
  acc_bits = [x for x in diffs if x[0] in (12, 13, 14)]
  if acc_bits:
    print(f"PASS 判据5: 纵向字段随 acc_req 变化，涉及 {acc_bits}")
  else:
    print("FAIL 判据5: 纵向字段没有随 acc_req 变化")
    ok = False

  print()
  print("结论:", "ALL PASS" if ok else "存在 FAIL")
  return 0 if ok else 1


if __name__ == "__main__":
  raise SystemExit(main())
