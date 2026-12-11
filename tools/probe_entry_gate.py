#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_entry_gate.py —— 判「openpilot 到底有没有被允许进入」

为什么需要这个：
  `selfdrive/car/car_specific.py:202`
      if not CS.cruiseState.available:
        events.add(EventName.wrongCarMode)
  `selfdrive/selfdrived/events.py:717`
      EventName.wrongCarMode -> ET.NO_ENTRY
  ⇒ `cruiseState.available` 一旦为 False，openpilot **连进入都不允许**，
    横向 `latActive`、纵向 `longActive` 全部恒 False。
    这种状态下改横向/纵向环参数毫无意义 —— 方向盘不动、速度不保持是必然结果。

而 `cruiseState.available` 的唯一来源是：
  `opendbc/car/neta/carstate.py:719`   cs.cruiseState.available = self.acc_available
  `opendbc/car/neta/carstate.py:366`   acc_available = (gear_shifter_raw == 4) and (not brake_pressed)
  `gear_shifter_raw` 来自 0x0E3 `VCU5_ActGear`，DBC 定义 `2|3@0+`，值表 4="Drive"

所以只要出现「挂 D 但 avail=False」，嫌疑就锁死在这三处之一：
  a) 0x0E3 的 VCU5_ActGear 位解析错（big/little endian、起始位偏移）
  b) brake_pressed 取自哪个信号、是否常驻为 True
  c) acc_available 被别处覆盖

本探针把这三处同时摊开，一屏定论。

用法（车上）：
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_entry_gate.py --secs 15
  # 挂 D 档、脚离刹车，看输出里 D 那一行 avail 是否 True

输出列：
  t       相对秒
  v       车速 m/s
  gear    carState.gearShifter 枚举（0=unknown 1=park 2=drive 3=neutral 4=reverse）
  gRaw    0x0E3 b0 按 DBC `2|3@0+` 解出的 VCU5_ActGear
  gLE     同一字节按 little-endian(2,3) 解的对照值
  valid   VCU5_ActGearValid（b0 bit3）
  brk     carState.brakePressed
  avail   cruiseState.available   ← 关键，False 就是 NO_ENTRY
  en      cruiseState.enabled
  sds     selfdriveState.state（0=disabled 1=preEnabled 2=enabled 3=softDisabling 4=overriding）
  sa      steeringAngleDeg
  ev      onroadEvents 名字（只打非空）
"""
import argparse
import sys
import time

sys.path.insert(0, "opendbc_repo")
from cereal import messaging  # noqa: E402

A_0E3 = 0x0E3

GEAR_SHIFTER = {0: "unknown", 1: "park", 2: "drive", 3: "neutral", 4: "reverse",
                5: "sport", 6: "low", 7: "brake"}
SDS_STATE = {0: "disabled", 1: "preEnabled", 2: "enabled", 3: "softDisabling",
             4: "overriding", 5: "preEnableStandalone"}
GEAR_ACT = {0: "Default", 1: "Park", 2: "Reverse", 3: "Neutral", 4: "Drive",
            5: "S", 6: "?", 7: "Invalid"}


def g(obj, name, default=None):
  try:
    return getattr(obj, name)
  except Exception:
    return default


def enum_int(v, default=0):
  raw = getattr(v, "raw", None)
  if raw is not None:
    return int(raw)
  try:
    return int(v)
  except Exception:
    return default


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=15.0)
  ap.add_argument("--bus", type=int, default=0)
  a = ap.parse_args()

  sm = messaging.SubMaster(["carState", "selfdriveState", "onroadEvents", "carParams", "can"])
  sm.update(0)

  cp = sm["carParams"]
  print("=" * 108)
  print("carParams: fingerprint=%s  brand=%s  openpilotLongitudinalControl=%s  steerControlType=%s" % (
    g(cp, "carFingerprint", "?"), g(cp, "brand", "?"),
    bool(g(cp, "openpilotLongitudinalControl", False)),
    enum_int(g(cp, "steerControlType", 0))))
  print("           minEnableSpeed=%.2f  minSteerSpeed=%.2f  mass=%.1f" % (
    float(g(cp, "minEnableSpeed", 0.0)), float(g(cp, "minSteerSpeed", 0.0)),
    float(g(cp, "mass", 0.0))))
  print("=" * 108)
  print("%6s %6s %-8s %5s %5s %5s %5s %5s %5s %5s %8s  %s" % (
    "t", "v", "gear", "gRaw", "gLE", "valid", "brk", "avail", "en", "sds", "sa", "ev"))
  print("-" * 108)

  t0 = time.monotonic()
  next_print = 0.0
  e0e3 = b"\x00" * 8
  seen = {}
  n_avail_false_drive = 0
  n_drive = 0
  n_wrongcarmode = 0
  n_frames = 0

  while time.monotonic() - t0 < a.secs:
    sm.update(100)
    if not sm.updated["can"]:
      continue
    for c in sm["can"]:
      if int(g(c, "address", -1)) != A_0E3:
        continue
      if int(g(c, "bus", -1)) != a.bus:
        continue
      src = int(g(c, "src", 0))
      if src & 0x80:
        continue
      e0e3 = bytes(c.dat)

    cs = sm["carState"]
    if not cs:
      continue
    n_frames += 1
    b0 = e0e3[0] if len(e0e3) >= 1 else 0
    g_raw = b0 & 0x07
    g_le = (b0 >> 2) & 0x07
    g_valid = (b0 >> 3) & 0x01
    gear = enum_int(g(cs, "gearShifter", 0))
    avail = bool(g(g(cs, "cruiseState"), "available", False))
    en = bool(g(g(cs, "cruiseState"), "enabled", False))
    brk = bool(g(cs, "brakePressed", False))
    v = float(g(cs, "vEgo", 0.0))
    sa = float(g(cs, "steeringAngleDeg", 0.0))
    sds = enum_int(g(sm["selfdriveState"], "state", 0))

    evs = []
    for e in sm["onroadEvents"]:
      nm = g(e, "name", "")
      if nm:
        evs.append(str(nm))
        seen[nm] = seen.get(nm, 0) + 1
    if "wrongCarMode" in evs:
      n_wrongcarmode += 1
    if gear == 2:
      n_drive += 1
      if not avail:
        n_avail_false_drive += 1

    now = time.monotonic() - t0
    if now >= next_print:
      next_print = now + 0.5
      print("%6.1f %6.2f %-8s %5d %5d %5d %5d %5d %5d %5s %8.2f  %s" % (
        now, v, GEAR_SHIFTER.get(gear, str(gear)), g_raw, g_le, g_valid,
        int(brk), int(avail), int(en), SDS_STATE.get(sds, str(sds)), sa,
        ",".join(evs)[:60]))

  print("-" * 108)
  print("0x0E3 最后一份原始帧: %s   (b0=0x%02X)" % (e0e3.hex().upper(), e0e3[0] if e0e3 else 0))
  print("")
  print("=" * 108)
  print("判决")
  print("=" * 108)
  print("帧数 %d   挂 D 的帧 %d   其中 cruiseState.available=False 的帧 %d" % (
    n_frames, n_drive, n_avail_false_drive))
  print("wrongCarMode 出现帧 %d" % n_wrongcarmode)
  print("")
  if n_drive == 0:
    print("! 全程没出现 gearShifter==drive(2)。要么没挂 D，要么 gear 解析失败 ⇒ 先看 gRaw 列能不能到 4。")
    print("  若 gRaw 恒定 0/1 但车实际在 D：VCU5_ActGear 位定义 `2|3@0+` 可疑（试 gLE 列）。")
  elif n_avail_false_drive > 0:
    p = 100.0 * n_avail_false_drive / n_drive
    print("X 挂 D 时仍有 %.1f%% 的帧 available=False ⇒ EventName.wrongCarMode ⇒ ET.NO_ENTRY" % p)
    print("  ⇒ openpilot 被拒绝进入，横向纵向都不会动。按下面顺序查：")
    print("  1) brk 列是否恒 1（刹车信号常驻）—— 若是，查刹车信号的位定义")
    print("  2) gRaw 列在 D 档是否为 4 —— 若不是，VCU5_ActGear 的 `2|3@0+` 位解析错（对照 gLE 列）")
    print("  3) acc_available 是否被别处覆盖：grep -n 'acc_available' opendbc_repo/opendbc/car/neta/carstate.py")
  else:
    print("OK 挂 D 时 available 一直为 True ⇒ 入口门是开的，问题在横向/纵向控制环本身。")
    print("   接下来看 analyze_run_log.py 的 A/B/C/E 节。")
  if seen:
    print("")
    print("本轮出现过的 onroadEvents（按帧数）:")
    for k, v in sorted(seen.items(), key=lambda kv: -kv[1])[:14]:
      print("  %-28s %d" % (k, v))
  return 0


if __name__ == "__main__":
  sys.exit(main())
