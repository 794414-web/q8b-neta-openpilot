#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_08e_fix24.py — YJ-FIX24 + YJ-FIX25 离线单测（不发送任何 CAN 帧）

验证点（对齐 OEM master DBC BO_ 142 + R203 第三方成功帧 0118001c0d020abe...）
  b0  : 只剩 LAT_REQ，bit1..bit6 全清
  b1  : lcc_req or acc_req 时 0x18（LONG_ENABLE|LONG_ACTIVE）
  b5  : TURN_TYPE = 0x02 / 0x0A / 0x12 / 0x1A（按 light 0/1/2/3）
  b10 : 恒 0x7F
  b12 : bit0 = OP 握手
  b13/b14 : accel 按 counts 直写，enc = ((b13<<3)|(b14>>5)) - 1023，K=0.0106875
            b14 低 5 位恒 0x10；非纵向激活时 b13=0x7F, b14=0xE0（enc=1023）
  b7  : CRC 自洽（语料 94,632/94,634 帧互证）

用法：cd /home/sxq/zuixin && .venv/bin/python tools/test_08e_fix24.py
"""
import sys

sys.path.insert(0, "opendbc_repo")

from opendbc.can.packer import CANPacker
from opendbc.car.neta.carcontroller import (
  create_control_ADCS_Fr02_08E, cal_crc8, get_checksum_data, ACCEL_K,
)

PACKER = CANPacker("neta_s_canfd")

# 原车模板：实测最常见组合 b0=0x06（LDPState=3）、b5=0x04、b14=0xE0
RAW = {
  "ADCS2_ADAS_EPSAngleReqSt": 0,
  "ADCS2_EPS_LDPState": 3,
  "ADCS2_NNP_SystemFaultStatus": 0,
  "ADCS_Pilot_SystemFaultStatus": 0,
  "ADCS2_ADAS_EPSLateralCtrlType": 0,
  "ADCS2_ADAS_EPSAngleReq": 0.0,
  "ADCS2_ADAS_IHBCSysState": 4,
  "ADCS2_ALCDirection": 0,
  "ADCS2_ACC_EpbReq": 0,
  "ADCS2_MsgCounter0": 0,
  "ADCS2_EPS_ELKState": 0,
  "ADCS2_Checksum0": 0,
  "ADCS2_AEBVehicleHoldReq": 0,
  "ADCS2_AEBFullBrake": 0,
  "ADCS2_AEBPartialBrake": 0,
  "ADCS2_AEB_DBSLevel": 0,
  "ADCS2_AEBPrefillReq": 0,
  "ADCS2_AEB_JerkReq": 0,
  "ADCS2_AEBTargetDeceleration": 0.0,
  "ADCS2_longitudCtrlType": 0,
  "ADCS2_LongitudCtrlDecToStopReq": 0,
  "ADCS2_LongitudCtrlDriveOff": 0,
  "ADCS2_AEB_JerkLevel": 0,
  "ADCS2_LongitudCtrlAccelCtrlReq": 0,
  "ADCS2_LongitudCtrlTargetAccel": 0.0,
}


class FakeCAN:
  ECAN = 0
  ACAN = 1
  CAM = 2


def build(lcc_req, acc_req, light, angle=3.35, accel=0.0, counter=5, bus=None,
          bypass=False, steer_deg=0.0):
  return create_control_ADCS_Fr02_08E(
    PACKER, FakeCAN, dict(RAW),
    lcc_req=lcc_req,
    steer_angle_des=angle,
    acc_req=acc_req,
    accel_des=accel,
    dec_to_stop_req=0,
    drive_off_req=0,
    light=light,
    ihbc=4,                       # 原车 IHBC=4，FIX24 后应被 TURN_TYPE 覆盖
    lead_distance=100.0,
    min_follow_dist_threshold=0.0,
    ego_speed_kph=30.0,
    min_ego_speed_threshold=0.0,
    lead_rel_speed=0.0,
    min_lead_speed_threshold=0.0,
    steering_angle_deg=steer_deg,
    min_steer_angle_threshold=999.0,
    counter=counter,
    bypass=bypass,
    bus=bus,
  )


def payload_of(msg):
  return bytes(msg[1])


def ang_of(b):
  return (((b[3] & 0x3F) << 8) | b[4]) * 0.1 - 720


def enc_of(b):
  """OEM 位布局：MSB 在 b13.bit7，低 3 位在 b14.bit7..5。"""
  return (b[13] << 3) | (b[14] >> 5)


def accel_of(b):
  return (enc_of(b) - 1023) * ACCEL_K


fails = []
total = 0


def ck(name, cond, got, want):
  global total
  total += 1
  if cond:
    print("PASS %-28s got=%s" % (name, got))
  else:
    print("FAIL %-28s got=%s want=%s" % (name, got, want))
    fails.append(name)


# --- 1. LCC 激活，直行 -------------------------------------------------------
m = build(lcc_req=True, acc_req=True, light=0)
b = payload_of(m)
print("LCC直行帧:", b.hex().upper())
ck("b0 只留 LAT_REQ", b[0] == 0x01, "0x%02X" % b[0], "0x01")
ck("b1 = 0x18", b[1] == 0x18, "0x%02X" % b[1], "0x18")
ck("b5 = 0x02 (保持车道)", b[5] == 0x02, "0x%02X" % b[5], "0x02")
ck("b10 = 0x7F", b[10] == 0x7F, "0x%02X" % b[10], "0x7F")
ck("b12 bit0 = 握手", b[12] & 0x01 == 1, "0x%02X" % b[12], "bit0=1")
ck("b14 低5位 = 0x10", b[14] & 0x1F == 0x10, "0x%02X" % b[14], "低5位=0x10")
ck("角度回读 3.35", abs(ang_of(b) - 3.35) < 0.06, "%.2f" % ang_of(b), "3.35")
ck("CRC 自洽", b[7] == cal_crc8(get_checksum_data(b)), "0x%02X" % b[7],
   "0x%02X" % cal_crc8(get_checksum_data(b)))

# --- 2. 变道方向 → TURN_TYPE ------------------------------------------------
for light, want in ((0, 0x02), (1, 0x0A), (2, 0x12), (3, 0x1A)):
  m = build(lcc_req=True, acc_req=True, light=light)
  b = payload_of(m)
  ck("light=%d → b5" % light, b[5] == want, "0x%02X" % b[5], "0x%02X" % want)

# --- 3. 只开 ACC（无 LCC）---------------------------------------------------
m = build(lcc_req=False, acc_req=True, light=0, angle=0.0)
b = payload_of(m)
print("仅ACC帧:", b.hex().upper())
ck("仅ACC b0=0x00", b[0] == 0x00, "0x%02X" % b[0], "0x00")
ck("仅ACC b1=0x18(纵使能)", b[1] == 0x18, "0x%02X" % b[1], "0x18")
ck("仅ACC b5=0x02", b[5] == 0x02, "0x%02X" % b[5], "0x02")
ck("仅ACC b12 bit0=1", b[12] & 0x01 == 1, "0x%02X" % b[12], "bit0=1")

# --- 4. 全关（未纵向激活 → OEM idle 形态）-----------------------------------
m = build(lcc_req=False, acc_req=False, light=0, angle=0.0)
b = payload_of(m)
print("全关帧:", b.hex().upper())
ck("全关 b0=0x00", b[0] == 0x00, "0x%02X" % b[0], "0x00")
ck("全关 b1=0x00", b[1] == 0x00, "0x%02X" % b[1], "0x00")
ck("全关 b12 bit0=0", b[12] & 0x01 == 0, "0x%02X" % b[12], "bit0=0")
ck("全关 b13=0x7F (idle)", b[13] == 0x7F, "0x%02X" % b[13], "0x7F")
ck("全关 b14=0xE0 (idle)", b[14] == 0xE0, "0x%02X" % b[14], "0xE0")

# --- 5. 纵向 accel（按 counts，K=0.0106875）--------------------------------
for a in (-1.5, -0.8, 0.0, 0.9, 1.6):
  m = build(lcc_req=True, acc_req=True, light=0, accel=a)
  b = payload_of(m)
  ck("accel %+.1f" % a, abs(accel_of(b) - a) < 0.03,
     "%.3f (enc=%d)" % (accel_of(b), enc_of(b)), "%+.2f" % a)

# --- 5b. 越界限幅 ±152 counts ----------------------------------------------
m = build(lcc_req=True, acc_req=True, light=0, accel=9.9)
ck("accel 9.9 限幅", enc_of(payload_of(m)) == 1175, enc_of(payload_of(m)), 1175)
m = build(lcc_req=True, acc_req=True, light=0, accel=-9.9)
ck("accel -9.9 限幅", enc_of(payload_of(m)) == 871, enc_of(payload_of(m)), 871)

# --- 6. bus 覆盖 -------------------------------------------------------------
m0 = build(lcc_req=True, acc_req=True, light=0, bus=None)
m2 = build(lcc_req=True, acc_req=True, light=0, bus=2)
ck("bus=None → 0", m0[2] == 0, m0[2], 0)
ck("bus=2   → 2", m2[2] == 2, m2[2], 2)
ck("双发 payload 一致", payload_of(m0) == payload_of(m2), "same", "same")

# --- 7. counter 写入 ---------------------------------------------------------
m = build(lcc_req=True, acc_req=True, light=0, counter=13)
b = payload_of(m)
ck("counter=13 → b6 低4位", (b[6] & 0x0F) == 13, b[6] & 0x0F, 13)

# --- 8. bypass=True 不得抛异常（FIX25 修的 _bus NameError）-------------------
try:
  m = build(lcc_req=True, acc_req=True, light=0, bypass=True)
  ok = len(payload_of(m)) == 16
  ck("bypass=True 不崩", ok, len(payload_of(m)), 16)
except NameError as e:
  ck("bypass=True 不崩", False, "NameError %s" % e, "16B payload")

print()
if fails:
  print("结果: %d/%d 失败 -> %s" % (len(fails), total, fails))
  sys.exit(1)
print("结果: ALL PASS (%d/%d)" % (total, total))
