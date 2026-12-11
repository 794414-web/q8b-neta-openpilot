#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_carstate_torque.py —— 只读核对 carState 里的扭矩/接管判据（YJ-FIX29 现车验收）

背景
----
FIX29 之前 EPS 扭矩按 11 位解，b1[7:5]（滚动计数器）混进高 3 位，扭矩每帧跳
2.56 Nm，`|kf| > STEER_DRIVER_TAKEROVER(3.5)` 随机常亮 → ACC set/resume 被吞。

FIX29 之后 torque 应为 8 位 @0.1627 Nm/count，停车、手离方向盘时：
  steeringTorque  ≈ 0 ± 0.5 Nm
  steerTorqueKf   ≈ 0 ± 0.5 Nm
  steeringPressed = False
  steer_takeover  = False

判据（静止 10s）
----------------
  PASS   |mean steeringTorque| < 0.5 Nm 且 max|Δ 相邻帧| < 1.0 Nm
         且 steeringPressed True 的比例 < 10%
  FAIL   任一不满足 → 回滚 FIX29 或复查 DBC

用法（车上，OP 运行中，只读）
---------------------------
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_carstate_torque.py --secs 10
"""
import argparse
import statistics
import sys
import time

sys.path.insert(0, "opendbc_repo")

from cereal import messaging  # noqa: E402


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=10.0)
  a = ap.parse_args()

  sm = messaging.SubMaster(["carState"])
  tq, kf, pressed, angle = [], [], [], []
  t0 = time.monotonic()
  n = 0
  while time.monotonic() - t0 < a.secs:
    sm.update(100)
    if not sm.updated["carState"]:
      continue
    cs = sm["carState"]
    n += 1
    tq.append(float(cs.steeringTorque))
    kf.append(float(cs.cruiseState.steerTorqueKf))
    pressed.append(bool(cs.steeringPressed))
    angle.append(float(cs.steeringAngleDeg))

  if not tq:
    print("[FAIL] 10s 内没收到 carState，确认 openpilot 在跑")
    return 2

  def stat(name, v, unit=""):
    m = statistics.fmean(v)
    d = [abs(b - x) for x, b in zip(v, v[1:])]
    print(f"  {name:<16} mean={m:+8.3f}{unit}  min={min(v):+8.3f}  "
          f"max={max(v):+8.3f}  mean|Δ|={statistics.fmean(d) if d else 0:6.3f}{unit}  max|Δ|={max(d) if d else 0:7.3f}{unit}")

  print(f"carState 样本 {n} 条 / {a.secs:g}s")
  stat("steeringTorque", tq, " Nm")
  stat("steerTorqueKf", kf, " Nm")
  stat("steeringAngle", angle, " deg")

  pr = sum(pressed) / len(pressed)
  print(f"  steeringPressed   True {sum(pressed)}/{len(pressed)}  = {pr * 100:.1f}%")

  d = [abs(b - x) for x, b in zip(tq, tq[1:])]
  mean_abs = abs(statistics.fmean(tq))
  max_d = max(d) if d else 0.0
  ok = mean_abs < 0.5 and max_d < 1.0 and pr < 0.10
  print("\n判据：|mean torque|<0.5 Nm  且  max|Δ|<1.0 Nm  且  pressed<10%")
  print("结果:", "PASS" if ok else "FAIL")
  if not ok:
    print("  排查：确认 FIX31(dbc loader) + FIX29(7|8 位宽) 都已生效，DBC 已被改回？")
  return 0 if ok else 1


if __name__ == "__main__":
  sys.exit(main())
