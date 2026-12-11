#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lat_lon_recorder.py —— 横向/纵向全链路 100Hz 落盘记录器（车上跑，只读）

跑车前起，跑完 Ctrl-C。所有"抽动 / 出车道 / 无纵向"的判据都能事后从这一份
jsonl 里算出来，不用再靠猜。

记录内容（每帧一行 JSON）：
  carState      vEgo / steeringAngleDeg / steeringRateDeg / steeringTorque /
                steeringPressed / gearShifter
  carControl    latActive / longActive / enabled / actuators.steeringAngleDeg /
                accel / longControlState
  controlsState curvature / desiredCurvature / latActive
  selfdriveState state / alertText1
  liveParameters angleOffsetDeg / steerRatio / stiffnessFactor
  modelV2       laneLineProbs / laneLines[1].y
  onroadEvents  名称快照（只在变化时写）
  0x08E         我方 TX（sendcan, src=0）原始 hex + 解码 angleCmd / accelCmd / enc
  0x0B1         bus0 车上来源（EPS 实际转角）hex + 解码 angle / torque
  0x0B2         bus0 车上来源（EPS ADAS 回执）hex + 8 个裸字节
  0x15B         bus0 车上来源（按键）hex + 前 3 字节
  0x08E-car     bus2 原车 ADCS 的 0x08E hex（只存最后一份，用于冲突/相位对比）

CAN 取帧口径（重要）：
  · src & 0x80 == 0x80 → panda 自己发出去或 jungle 转发上来的，**一律不要**
  · src & 0x80 == 0x00 → 车上真实来源；只在 bus0 取（bus0 是底盘主干，EPS 在这里）
  · 0x08E 只取 sendcan（我方命令），绝不取 bus2 原车那份

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/lat_lon_recorder.py
  # 默认写 /home/sxq/zuixin/drive_logs/run_<时间戳>.jsonl
  # 跑完 Ctrl-C，再用 .venv/bin/python tools/analyze_run_log.py --latest

参数：
  --out PATH     输出文件
  --secs N       自动退出（0 = 一直跑）
  --hz N         快照频率（默认 100）
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402

ANGLE_K = 0.0345
ANGLE_B = -780.0
TORQUE_K = 0.1627
TORQUE_B = -20.5002
ACCEL_K = 0.0106875
ACCEL_ENC0 = 1023

A_08E = 0x08E
A_0B1 = 0x0B1
A_0B2 = 0x0B2
A_15B = 0x15B


def g(obj, name, default=None):
  """capnp 结构读字段，字段不存在就返回默认值（跨版本安全）"""
  try:
    return getattr(obj, name)
  except Exception:
    return default


def enum_int(v, default=0):
  """capnp 枚举 → int。新版有 .raw，旧版是 int 本身"""
  raw = getattr(v, "raw", None)
  if raw is not None:
    return int(raw)
  try:
    return int(v)
  except Exception:
    return default


def d_angle(d):
  if len(d) < 4:
    return None
  return ((d[2] << 8) | d[3]) * ANGLE_K + ANGLE_B


def d_torque(d):
  if len(d) < 2:
    return None
  return d[0] * TORQUE_K + TORQUE_B


def d_cmd_angle(d):
  if len(d) < 5:
    return None
  return (((d[3] & 0x3F) << 8) | d[4]) * 0.1 - 720.0


def d_cmd_accel(d):
  if len(d) < 15:
    return None, None
  enc = ((d[13] << 3) | (d[14] >> 5))
  return (enc - ACCEL_ENC0) * ACCEL_K, enc


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--out", default="")
  ap.add_argument("--secs", type=float, default=0.0)
  ap.add_argument("--hz", type=float, default=100.0)
  a = ap.parse_args()

  out = a.out or os.path.join("drive_logs", "run_%s.jsonl" % time.strftime("%Y%m%d_%H%M%S"))
  os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

  svcs = ["carState", "carControl", "controlsState", "selfdriveState",
          "liveParameters", "modelV2", "onroadEvents", "sendcan", "can"]
  sm = messaging.SubMaster(svcs)
  sm.update(0)

  f = open(out, "w", encoding="utf-8")
  print("写入", os.path.abspath(out))
  print("Ctrl-C 结束。跑车时保持这个终端。")

  last = {A_08E: None, A_0B1: None, A_0B2: None, A_15B: None}
  car_08e = None
  ev_prev = ""
  n = 0
  period = 1.0 / max(a.hz, 1.0)
  t0 = time.monotonic()
  next_t = t0

  try:
    while True:
      sm.update(5)

      # 0x08E：只取我方 sendcan（src 必须落在 bus0）
      for c in sm["sendcan"]:
        if int(c.address) == A_08E and (int(g(c, "src", 0)) & 0x7F) == 0:
          last[A_08E] = bytes(c.dat)

      # 其余：只取 bus0 上的车上真实来源，丢掉 0x80（panda TX / jungle 转发）
      for c in sm["can"]:
        addr = int(c.address)
        src = int(g(c, "src", 0))
        if src & 0x80:
          continue
        bus = src & 0x7F
        if bus != 0:
          if addr == A_08E:
            car_08e = bytes(c.dat)          # bus2 原车 ADCS，仅留档对比
          continue
        if addr in last and addr != A_08E:
          last[addr] = bytes(c.dat)

      now = time.monotonic()
      if now < next_t:
        continue
      next_t += period

      n += 1
      cs = sm["carState"]
      cc = sm["carControl"]
      ctrl = sm["controlsState"]
      ss = sm["selfdriveState"]
      lp = sm["liveParameters"]
      md = sm["modelV2"]

      b8e = last[A_08E]
      b01 = last[A_0B1]
      b02 = last[A_0B2]
      b15 = last[A_15B]

      ang_cmd = d_cmd_angle(b8e) if b8e else None
      acc_cmd, acc_enc = d_cmd_accel(b8e) if b8e else (None, None)

      evs = sorted(str(e.name) for e in sm["onroadEvents"] if str(e.name))
      ev_s = ",".join(evs)
      ev_write = None if ev_s == ev_prev else ev_s
      ev_prev = ev_s

      lane_probs = list(md.laneLineProbs) if len(md.laneLineProbs) else []
      lane_off = list(md.laneLines[1].y) if len(md.laneLines) > 1 else []

      row = {
        "t": round(now - t0, 4),
        "v": round(cs.vEgo, 3),
        "sa": round(cs.steeringAngleDeg, 2),
        "srt": round(g(cs, "steeringRateDeg", 0.0) or 0.0, 2),
        "st": round(cs.steeringTorque, 3),
        "sp": bool(cs.steeringPressed),
        "gear": enum_int(g(cs, "gearShifter", 0)),
        "lat": bool(cc.latActive),
        "lon": bool(cc.longActive),
        "en": bool(cc.enabled),
        "acs": round(cc.actuators.steeringAngleDeg, 2),
        "acc": round(cc.actuators.accel, 3),
        "lcs": enum_int(g(cc.actuators, "longControlState", 0)),
        "clat": bool(g(ctrl, "latActive", False)),
        "curv": round(float(g(ctrl, "curvature", 0.0) or 0.0), 6),
        "dcurv": round(float(g(ctrl, "desiredCurvature", 0.0) or 0.0), 6),
        "cav": bool(cs.cruiseState.available),
        "cen": bool(cs.cruiseState.enabled),
        "csp": round(cs.cruiseState.speed, 2),
        "gps": int(g(cs.cruiseState, "gearPos", 0) or 0),
        "epb": bool(g(cs.cruiseState, "idbEPBActive", False)),
        "gas": bool(cs.gasPressed),
        "brk": bool(cs.brakePressed),
        "stt": enum_int(g(ss, "state", 0)),
        "a1": ss.alertText1,
        "a2": ss.alertText2,
        "ao": round(float(g(lp, "angleOffsetDeg", 0.0) or 0.0), 3),
        "sr": round(float(g(lp, "steerRatio", 0.0) or 0.0), 3),
        "sk": round(float(g(lp, "stiffnessFactor", 0.0) or 0.0), 4),
        "lp": [round(x, 3) for x in lane_probs],
        "lo": [round(float(x), 3) for x in lane_off[:5]],
        "cmd": None if ang_cmd is None else round(ang_cmd, 2),
        "acm": None if acc_cmd is None else round(acc_cmd, 3),
        "aen": acc_enc,
        "b1a": None if not b01 else round(d_angle(b01), 2),
        "b1t": None if not b01 else round(d_torque(b01), 3),
        "b2": None if not b02 else list(b02[:8]),
        "key": None if not b15 else list(b15[:3]),
        "e8e": b8e.hex() if b8e else None,
        "e8ecar": car_08e.hex() if car_08e else None,
        "e0b1": b01.hex() if b01 else None,
        "e0b2": b02.hex() if b02 else None,
      }
      if ev_write is not None:
        row["ev"] = ev_write

      f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
      if n % 100 == 0:
        f.flush()
        print("t=%6.1fs  sa=%7.2f cmd=%s lat=%d lon=%d en=%d v=%5.2f ev=%s" % (
          row["t"], row["sa"], row["cmd"], row["lat"], row["lon"], row["en"],
          row["v"], ev_s[:40]), end="\r")

      if a.secs > 0 and now - t0 >= a.secs:
        break
  except KeyboardInterrupt:
    pass
  finally:
    f.close()
    print("\n结束：%d 帧 -> %s" % (n, os.path.abspath(out)))


if __name__ == "__main__":
  main()
