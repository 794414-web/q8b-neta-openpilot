#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""neta_enable_diag.py —— 哪吒 L / A 仓 enable 门禁逐项体检。

用途：openpilot 显示 "disabled"、方向盘不接管、纵向不动时，判断到底卡在哪一环。
本脚本不依赖 openpilot 进程，直接读 panda 原始 CAN 帧并手工解码，
因此结论与被测代码无关。

解码依据（全部来自车上 DBC + safety_neta.h 厂商固件反汇编）：
  0x102 ACU_Fr01_102   b0 & 0x03            ACU1_Driver_Buckle (1|2@0+)
  0x0B2 EPS_Fr02_0B2   b0 bit0 / bit1       EPS2_ADAS_Available / EPS2_ADAS_Active
  0x0C5 IDB_Fr03_0C5   b0[2:0],b1,b2[7:5]   IDB3_VehicleSpd (5|14@0+) /32 km/h
  0x0E3 VCU_Fr05_0E3   b4 > 5               gas_pressed
  0x15B GW_Fr01_15B    b0                   SWSM_A_CruiseSpeed_* 按键位
  0x193 ADCS_Fr08_193  b20                  ADCS8_ACCState
  0x0B1 EPS_Fr01_0B1   Motorola 23|16      EPS1_TorsionBarTorque = raw*0.0345-780

用法：
  sudo systemctl stop openpilot
  python3 tools/neta_enable_diag.py                 # 连续体检
  python3 tools/neta_enable_diag.py --secs 30       # 只跑 30 秒
  python3 tools/neta_enable_diag.py --buckle-watch  # 专门盯安全带，提示系/不系
  sudo systemctl start openpilot
"""
import argparse
import sys
import time

PCB = "/home/sxq/pcb/opendbc_repo"
OP = "/home/sxq/zuixin"
for _p in (OP, OP + "/panda/python"):
  if _p not in sys.path:
    sys.path.insert(0, _p)
if PCB not in sys.path:
  sys.path.insert(0, PCB)

from panda import Panda  # noqa: E402


def decode_torque(b):
  """EPS1_TorsionBarTorque : 23|16@0+ (0.0345,-780)，Motorola start=23 len=16。

  start bit 23 = 第 2 字节的 bit7 (MSB)。16 位跨 b2,b3（大端）。
  实测该式与 openpilot 解析一致：raw*0.0345-780。
  """
  raw = (b[2] << 8) | b[3]
  return raw * 0.0345 - 780.0


def decode_speed(b):
  """IDB3_VehicleSpd : 5|14@0+ (0.03125,0) 'km/h'，与 safety_neta.h 逐位一致。"""
  raw14 = (((b[0] & 0x07) << 11) | (b[1] << 3) | (b[2] >> 5))
  return raw14 / 32.0


def decode_08e_angle(b):
  """ADCS2_ADAS_EPSAngleReq : 29|14@0+ (0.1,-720)。"""
  raw = (((b[3] & 0x3F) << 8) | b[4])
  return (raw - 7200) * 0.1


def verdict(ok, text):
  return f"[{'OK ' if ok else '>> '}] {text}"


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=0.0, help="运行秒数，0=一直跑直到 Ctrl-C")
  ap.add_argument("--rate", type=float, default=2.0, help="打印频率 Hz（默认 2）")
  ap.add_argument("--buckle-watch", action="store_true", help="只盯安全带原始值")
  args = ap.parse_args()

  p = Panda()
  p.set_safety_mode(0)                      # SILENT：只监听，不发送、不干预
  for b in (0, 1, 2):
    p.set_can_enable(b, True)
  time.sleep(0.3)
  while p.can_recv():
    pass

  print("=" * 92)
  print("neta enable 门禁体检  —— 采样中，请在车里按提示操作")
  print("=" * 92)

  frames = {}
  t0 = time.monotonic()
  last_print = 0.0
  buckle_hist = {}
  prev_buckle = None

  try:
    while True:
      now = time.monotonic()
      if args.secs > 0 and now - t0 >= args.secs:
        break
      batch = p.can_recv()
      for addr, dat, src in batch:
        if src >= 128:
          continue                        # 排除 TX 回环，只看车上真实帧
        bus = src & 0x07
        frames[(addr, bus)] = (bytes(dat), now)

      if now - last_print < 1.0 / args.rate:
        time.sleep(0.01)
        continue
      last_print = now

      def get(addr, bus=None):
        if bus is None:
          for b in (0, 1, 2):
            v = frames.get((addr, b))
            if v is not None and now - v[1] < 1.0:
              return v[0], b
          return None, None
        v = frames.get((addr, bus))
        if v is None or now - v[1] > 1.0:
          return None, None
        return v[0], bus

      acu, _a = get(0x102)
      eps2, _b = get(0x0B2)
      idb3, _c = get(0x0C5)
      vcu, _d = get(0x0E3)
      gw, _e = get(0x15B)
      adcs, _f = get(0x193)
      eps1, _g = get(0x0B1)

      buckle = None if acu is None else (acu[0] & 0x03)
      av = None if eps2 is None else (eps2[0] & 0x01)
      act = None if eps2 is None else ((eps2[0] >> 1) & 0x01)
      spd = None if idb3 is None else decode_speed(idb3)
      gas = None if vcu is None else (vcu[4] > 5)
      btn = None if gw is None else gw[0]
      accst = None if adcs is None or len(adcs) < 21 else adcs[20]
      trq = None if eps1 is None else decode_torque(eps1)

      if buckle is not None:
        buckle_hist[buckle] = buckle_hist.get(buckle, 0) + 1

      if args.buckle_watch:
        if buckle != prev_buckle:
          print(f"[buckle] {prev_buckle} -> {buckle}   (b0=0x{acu[0]:02X})")
          prev_buckle = buckle
        continue

      print("-" * 92)
      print(f"t={now - t0:6.1f}s")
      if acu is None:
        print("  0x102 buckle raw = 收不到")
      else:
        print(f"  0x102 buckle raw = {buckle}   (b0=0x{acu[0]:02X}, b0&3)")
      if eps2 is None:
        print("  0x0B2 EPS = 收不到")
      else:
        trq_s = "-" if trq is None else f"{trq:.2f}"
        spd_s = "-" if spd is None else f"{spd:.1f}"
        btn_s = "-" if btn is None else f"0x{btn:02X}"
        print(f"  0x0B2 EPS Av={av} Act={act}"
              f" | 0x0B1 扭矩={trq_s}"
              f" | 0x0C5 车速={spd_s} km/h"
              f" | 0x0E3 油门={gas}"
              f" | 0x15B 按键={btn_s}")
      if adcs is not None and len(adcs) >= 21:
        print(f"  0x193 ACCState(b20)={accst}")

      print("  --- enable 门禁判定（按 A 仓 carstate.py 的实际写法）---")
      print(verdict(acu is not None, "ACU_Fr01_102 在总线上（安全带信号可用）"))
      # 关键：A 仓 carstate.py L356 写的是  ACU1_Driver_Buckle == 1  ->  未系
      if buckle is not None:
        op_thinks_unlatched = (buckle == 1)
        print(verdict(not op_thinks_unlatched,
                      f"openpilot 认为安全带{'未系 (seatbeltUnlatched=True)' if op_thinks_unlatched else '已系'}"
                      f"  raw={buckle}"))
        print("      ^ A 仓写法：ACU1_Driver_Buckle == 1 判为未系。"
              "若你明明系着它还报未系，就是这个比较写反了。")
      print(verdict(av == 1, f"EPS ADAS Available={av}（panda 的 controls_allowed 唯一来源）"))
      print(verdict(spd is not None and spd > 0.5, f"车速 {spd}（横向 enable 需要车在动）"))
      print(verdict(gas is False, "油门未踩"))
      if btn is None:
        print(verdict(False, "0x15B 收不到，按键无法判定"))
      else:
        print(verdict(btn == 0, f"0x15B b0=0x{btn:02X}（非零=正在按键）"))

      if len(buckle_hist) > 1:
        print(f"  安全带 raw 历史值分布: {dict(sorted(buckle_hist.items()))}")
      print("  提示：A 仓 _handle_acc_speed_setting 在 raw.brake_pressed=True 时"
            "会把 SET 键值清零，所以【踩着刹车按键 = 无效】。")

  except KeyboardInterrupt:
    print("\n[中断]")
  finally:
    p.set_safety_mode(0)
    p.close()

  print("=" * 92)
  if buckle_hist:
    print(f"安全带 raw 值分布（b0 & 0x03）: {dict(sorted(buckle_hist.items()))}")
    print("判读：请分别在不系 / 系上安全带各停留 5 秒，对比此分布。"
          "若两种状态给出同一个值，说明该信号在本车不可用；"
          "若给出 0 与 1 两个值，则以实车为准修正 carstate.py L356 的比较。")
  print("=" * 92)


if __name__ == "__main__":
  main()
