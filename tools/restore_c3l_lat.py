#!/usr/bin/env python3
"""restore_c3l_lat.py -- 把横向控制恢复成 C3L 原版实现。

还原依据：.workbuddy/neta_decrypted/compare/x/明文/carcontroller.py.1shot.das
         Object Name: _compute_steer_angle (offset 3345..1132) 逐条字节码。

原版流程（四段，全部由 YJsteerc 决定是否启用）：
  1) torque_blended_angle  人机共驾混合：扭杆扭矩超死区 -> 按 8/10/16 deg/Nm 叠加
  2) 低通   v_kph < 30 -> alpha=0.5，否则 alpha=1（高速直通，不留相位滞后）
  3) 限幅   delta *= min(1, rate*DT_CTRL)；低速或 |now|>90 用 2.0，其余 4.8
  4) 回正   |filtered|<|last| 且 |now|>5 且 |torque|<0.5 -> rate 提到 5.2
  YJsteerc==1（平滑度优先）走全程；==0（准确度优先）直通 apply_angle。

用法：
  python tools/restore_c3l_lat.py --diff
  python tools/restore_c3l_lat.py --apply
  python tools/restore_c3l_lat.py --revert
"""
import argparse
import glob
import os
import re
import shutil
import sys
import time

TARGET = "opendbc_repo/opendbc/car/neta/carcontroller.py"

# 原版常量（现场被 FIX22 拧过，逐项回原值）
CONSTS = (
  ("STEER_LOWPASS_ALPHA", "0.5"),
  ("STEER_LOWPASS_SPEED_KPH", "30.0"),
  ("STEER_RATE_NORMAL", "4.8"),
)

FN_START = "  def _compute_steer_angle(self, CC, CS, actuators, hud_control):"
FN_END = "  # ---------------------------------------------------------------- L386"

NEW_FN = """  def _compute_steer_angle(self, CC, CS, actuators, hud_control):
    # C3L 原版实现（字节码 offset 3345 还原）。
    # YJsteerc: 0=准确度优先(直通)  1=平滑度优先(低通+限幅+回正)  2=自动(同0)
    v_kph = CS.out.vEgo * CV.MS_TO_KPH
    now_angle = CS.out.steeringAngleDeg
    torsion = CS.out.steeringTorque

    if not CC.latActive:
      self.apply_angle_last = now_angle
      self.last_angle = now_angle
      return False, now_angle

    apply_angle = actuators.steeringAngleDeg + CS.out.steeringAngleOffsetDeg
    blended = self.torque_blended_angle(apply_angle, now_angle, torsion,
                                        v_kph, hud_control.yjcontrollervalue)
    if self.filtered_angle is None:
      self.filtered_angle = blended

    alpha = STEER_LOWPASS_ALPHA if v_kph < STEER_LOWPASS_SPEED_KPH else 1.0
    self.filtered_angle = alpha * blended + (1.0 - alpha) * self.filtered_angle

    delta = self.filtered_angle - self.last_angle
    if v_kph < STEER_RATE_LOW_SPEED_KPH or abs(now_angle) > STEER_RATE_LARGE_ANGLE:
      rate = min(1.0, STEER_RATE_LOW_SPEED * DT_CTRL)
    else:
      rate = min(1.0, STEER_RATE_NORMAL * DT_CTRL)

    is_return = (abs(self.filtered_angle) < abs(self.last_angle)
                 and abs(now_angle) > STEER_RETURN_ANGLE
                 and abs(torsion) < STEER_RETURN_TORQUE)
    if is_return:
      rate = min(1.0, STEER_RATE_RETURN * DT_CTRL)

    cmd = self.last_angle + delta * rate
    if hud_control.yjsteerc == 1 or blended != apply_angle:
      out = cmd
    else:
      out = apply_angle

    self.last_angle = out
    self.apply_angle_last = out
    return True, out
"""


def read_text(path):
  raw = open(path, "r", newline="").read()
  crlf = "\r\n" in raw
  return raw.replace("\r\n", "\n"), crlf


def write_text(path, text, crlf):
  out = text.replace("\n", "\r\n") if crlf else text
  with open(path, "w", newline="") as f:
    f.write(out)


def set_const(text, key, val):
  pat = re.compile(r"^" + re.escape(key) + r"[ \t]*=[^\r\n]*$", re.M)
  hit = pat.search(text)
  if hit is None:
    raise SystemExit("[FAIL] 常量 %s 未找到" % key)
  new = "%s = %s" % (key, val)
  if hit.group(0) == new:
    return text, False
  return text[:hit.start()] + new + text[hit.end():], True


def patch_lat(text):
  changed = []
  for key, val in CONSTS:
    text, hit = set_const(text, key, val)
    if hit:
      changed.append("const %s = %s" % (key, val))

  try:
    i = text.index(FN_START)
  except ValueError:
    raise SystemExit("[FAIL] _compute_steer_angle 定义未找到")
  try:
    j = text.index(FN_END, i)
  except ValueError:
    raise SystemExit("[FAIL] _compute_steer_angle 结束锚点未找到")

  body = text[i:j]
  if body == NEW_FN + "\n":
    changed.append("_compute_steer_angle 已是原版")
  else:
    text = text[:i] + NEW_FN + "\n" + text[j:]
    changed.append("_compute_steer_angle -> C3L 原版四段")
  return text, changed


def backup_path(path):
  return "%s.bak_c3llat_%s" % (path, time.strftime("%Y%m%d_%H%M%S"))


def do_revert(path):
  cands = sorted(glob.glob(path + ".bak_c3llat_*"))
  if not cands:
    raise SystemExit("[FAIL] 找不到 %s.bak_c3llat_* 备份" % path)
  newest = cands[-1]
  shutil.copy2(newest, path)
  print("[OK] 已回滚: %s -> %s" % (newest, path))


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--file", default=TARGET)
  ap.add_argument("--diff", action="store_true")
  ap.add_argument("--apply", action="store_true")
  ap.add_argument("--revert", action="store_true")
  args = ap.parse_args()

  path = args.file
  if not os.path.isfile(path):
    raise SystemExit("[FAIL] 文件不存在: %s" % path)

  if args.revert:
    do_revert(path)
    return 0

  text, crlf = read_text(path)
  new_text, changed = patch_lat(text)

  if args.diff:
    print("目标: %s (CRLF=%s, %d B)" % (path, crlf, len(text)))
    for c in changed:
      print("  [OK] " + c)
    if new_text == text:
      print("无需改动（已是原版）")
      return 0
    import difflib
    for line in list(difflib.unified_diff(text.split("\n"), new_text.split("\n"),
                                          "before", "after", lineterm=""))[:160]:
      print(line)
    return 0

  if not args.apply:
    ap.print_help()
    return 1

  if new_text == text:
    print("[SKIP] 已是原版，无需改动")
    return 0

  bak = backup_path(path)
  shutil.copy2(path, bak)
  write_text(path, new_text, crlf)
  print("[OK] 备份: %s" % bak)
  for c in changed:
    print("  [OK] " + c)
  print("[OK] 写入: %s (%d B -> %d B)" % (path, len(text), len(new_text)))
  return 0


if __name__ == "__main__":
  sys.exit(main())
