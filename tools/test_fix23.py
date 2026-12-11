#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YJ-FIX23 离线单测：LDPState 归零 + 模型失效保护

不依赖 panda、不依赖 capnp 运行时，只用 SimpleNamespace 造替身。
"""
import sys
import types
from types import SimpleNamespace

sys.path.insert(0, "/home/sxq/zuixin/opendbc_repo")
sys.path.insert(0, "/home/sxq/zuixin")

from opendbc.can.packer import CANPacker
from opendbc.car.neta import carcontroller as ccmod
from opendbc.car.neta.carcontroller import (
  create_control_ADCS_Fr02_08E, CarController, DT_CTRL,
  STEER_MODEL_LOST_ERR_DEG, STEER_MODEL_LOST_HOLD_S,
)

PASS = []
FAIL = []


def chk(name, cond, extra=""):
  (PASS if cond else FAIL).append(name)
  print(("PASS " if cond else "FAIL ") + name + ("  " + extra if extra else ""))


def bits(d, start, length):
  v = 0
  p = start
  for _ in range(length):
    v = (v << 1) | ((d[p // 8] >> (p % 8)) & 1)
    p -= 1
  return v


# ---------------------------------------------------------------- 1. LDPState
packer = CANPacker("neta_s_canfd")
raw = {}

for lcc in (True, False):
  m = dict(raw)
  m.update({
    "ADCS2_ADAS_EPSAngleReqSt": 1 if lcc else 0,
    "ADCS2_ADAS_EPSAngleReq": 3.35,
    "ADCS2_ADAS_EPSLateralCtrlType": 3 if lcc else 0,
    "ADCS2_EPS_LDPState": 0,
    "ADCS2_MsgCounter0": 5,
  })
  d = packer.make_can_msg("ADCS_Fr02_08E", 1, m)[1]
  ldp = bits(d, 3, 3)
  req = bits(d, 0, 1)
  lct = bits(d, 14, 4)
  chk("判据1 lcc=%s LDPState==0" % lcc, ldp == 0, "实得 %d 帧 %s" % (ldp, d[:5].hex().upper()))
  chk("判据2 lcc=%s ReqSt==%d" % (lcc, 1 if lcc else 0), req == (1 if lcc else 0), "实得 %d" % req)
  chk("判据3 lcc=%s LateralCtrlType==%d" % (lcc, 3 if lcc else 0), lct == (3 if lcc else 0), "实得 %d" % lct)

# 直接调真实构造器，确认 LDPState 恒 0（不跟随模板里的 3）
m2 = {"ADCS2_EPS_LDPState": 3}
addr, dat, bus = create_control_ADCS_Fr02_08E(
  packer, SimpleNamespace(ECAN=1), m2,
  lcc_req=True, steer_angle_des=3.35, acc_req=False, accel_des=0.0,
  dec_to_stop_req=0, drive_off_req=0, light=0, ihbc=0,
  lead_distance=0.0, min_follow_dist_threshold=0.0,
  ego_speed_kph=30.0, min_ego_speed_threshold=0.0,
  lead_rel_speed=0.0, min_lead_speed_threshold=0.0,
  steering_angle_deg=0.0, min_steer_angle_threshold=0.0,
  counter=1, bypass=False,
)
ldp2 = bits(dat, 3, 3)
chk("判据4 传模板 LDPState=3 也被压成 0", ldp2 == 0, "实得 %d 帧 %s" % (ldp2, dat[:5].hex().upper()))

# ---------------------------------------------------------------- 2. 模型失效保护
class Fake:
  pass


def make_obj():
  f = Fake()
  f.last_angle = 0.0
  f.filtered_angle = None
  f.apply_angle_last = 0.0
  f._lost_err_t = 0.0
  f._compute_steer_angle = types.MethodType(CarController._compute_steer_angle, f)
  f.torque_blended_angle = types.MethodType(CarController.torque_blended_angle, f)
  return f


def step(obj, apply_angle, now_angle, v_kph=30.0, torque=0.0, lat=True, ctrl=10):
  CC = SimpleNamespace(latActive=lat)
  CS = SimpleNamespace(out=SimpleNamespace(
    vEgo=v_kph / 3.6, steeringAngleDeg=now_angle, steeringTorque=torque,
    steeringAngleOffsetDeg=0.0))
  act = SimpleNamespace(steeringAngleDeg=apply_angle)
  hud = SimpleNamespace(yjcontrollervalue=ctrl, yjsteerc=1)
  return obj._compute_steer_angle(CC, CS, act, hud)


# 2a 正常：偏差 5 度，不应触发释放
o = make_obj()
lcc_req, out = step(o, 5.0, 0.0)
chk("判据5 偏差 5deg 保持 lcc_req", lcc_req is True, "out=%.2f" % out)
chk("判据6 偏差 5deg 不累计计时", o._lost_err_t == 0.0, "t=%.3f" % o._lost_err_t)

# 2b 大偏差持续：应释放
o = make_obj()
n = int(STEER_MODEL_LOST_HOLD_S / DT_CTRL) + 3
released_at = None
for i in range(n):
  lcc_req, out = step(o, 60.0, 0.0)
  if not lcc_req and released_at is None:
    released_at = i + 1
chk("判据7 大偏差持续后释放 lcc_req", lcc_req is False, "第 %s 帧释放" % released_at)
chk("判据8 释放时输出钉在实际角", abs(out - 0.0) < 1e-9, "out=%.3f" % out)
chk("判据9 释放帧数接近阈值", released_at is not None and
    abs(released_at * DT_CTRL - STEER_MODEL_LOST_HOLD_S) <= DT_CTRL * 2,
    "%.3fs vs %.3fs" % (released_at * DT_CTRL, STEER_MODEL_LOST_HOLD_S))

# 2c 单帧尖峰不释放（抗抖动）
o = make_obj()
step(o, 60.0, 0.0)
lcc_req, out = step(o, 1.0, 0.0)
chk("判据10 单帧尖峰后复位计时", o._lost_err_t == 0.0 and lcc_req is True,
    "t=%.3f" % o._lost_err_t)

# 2d latActive=False 直接释放且清零
o = make_obj()
o._lost_err_t = 5.0
lcc_req, out = step(o, 60.0, 0.0, lat=False)
chk("判据11 latActive=False 时 lcc_req=False", lcc_req is False)
chk("判据12 latActive=False 清零计时", o._lost_err_t == 0.0, "t=%.3f" % o._lost_err_t)

# ---------------------------------------------------------------- 3. 常量存在
src = open("/home/sxq/zuixin/opendbc_repo/opendbc/car/neta/carcontroller.py",
           encoding="utf-8").read()
chk("判据13 补丁标记存在", "YJ-FIX23" in src)
chk("判据14 无常量残留 3 if lcc_req",
    "'ADCS2_EPS_LDPState': 3 if lcc_req else 0" not in src)

print()
print("PASS %d / FAIL %d" % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
