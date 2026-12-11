# ---------------------------------------------------------------------------
# [FIX21] 本模块已从生产链路摘除。carcontroller 现在直接调用 c3l 原函数
# create_control_ADCS_Fr02_08E（走 CANPacker + DBC）。本文件只保留给
# tools/neta_ab_08e.py 做逐字节回归对拍，运行时不 import。
# ---------------------------------------------------------------------------
# 0x08E codec — 与 c3l create_control_ADCS_Fr02_08E 逐信号同构。
# 校验和用 c3l 真算法（ADCS08E_SEED + CRC-8 poly 0x2F），在第三方 94,632 帧
# 实车报文上 94,632 PASS / 0 FAIL。角度/加速度 scale 全部来自 neta_s_canfd.dbc。
# 本文件只保留 build_08e 链路；非 c3l 件已在 FIX19 移除。
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 角度编码 — neta_s_canfd.dbc: ADCS2_ADAS_EPSAngleReq 29|14@0+ (0.1,-720)
# 铁律: 只改「已识别位」, 其余字节 verbatim 沿用实车模板。
# ---------------------------------------------------------------------------
O_ANG = -720.0
S_ANG = 0.1
_ANGLE_RAW_MAX = 0x3FFF


def get_angle_08e(data):
  """Decode current steering angle (deg) from a real 0x08E frame: b3[5:0]<<8 | b4."""
  raw = ((data[3] & 0x3F) << 8) | data[4]
  return raw * S_ANG + O_ANG


def _encode_angle(target_deg):
  raw = int(round((float(target_deg) - O_ANG) / S_ANG))
  return max(0, min(_ANGLE_RAW_MAX, raw))


# [YJ-FIX15-EXACT] 0x08E 校验和 —— c3l 原版算法 (逐字节等价)
# data = [cnt] + frame[0..6] + frame[8..15] + SEED[cnt], 共 17 字节
# CRC-8: poly 0x2F, init 0xFF, xorout 0xFF
# 第三方实车 94,633 帧 + 本车 67,899 帧 TX 帧 100% 命中.
ADCS08E_SEED = (158, 161, 150, 33, 238, 151, 203, 19, 139, 104, 55, 2, 184, 16, 105, 67)


def _crc8_08e(dat):
  crc = 0xFF
  for b in dat:
    crc ^= b
    for _ in range(8):
      if crc & 0x80:
        crc = ((crc << 1) ^ 0x2F) & 0xFF
      else:
        crc = (crc << 1) & 0xFF
  return crc ^ 0xFF


def checksum_08e_exact(d):
  """16 字节 0x08E payload -> 正确 b7。d 需已是最终内容(含 counter)。"""
  cnt = d[6] & 0x0F
  buf = [cnt] + list(d[0:7]) + list(d[8:16]) + [ADCS08E_SEED[cnt]]
  return _crc8_08e(buf)


def build_08e(template, target_angle_deg, counter, lat_active, long_active,
              accel, ihbc, light, dec_to_stop_req, drive_off_req, bus=0):
  """0x08E @ 100Hz TX：以最新实车 0x08E 为模板构造控车帧，返回 (0x08E, dat, bus)。

  逐信号对齐 c3l 原版 create_control_ADCS_Fr02_08E（解密版 ab/msg_builders.py）：

    ADCS2_ADAS_EPSAngleReqSt        bit0        = 1 if lat_active else 0
    ADCS2_ADAS_EPSLateralCtrlType   bit14..11   = 3 if lat_active else 0
    ADCS2_ADAS_EPSAngleReq          bit29..16   = target_angle_deg
    ADCS2_ADAS_IHBCSysState         bit42..40   = ihbc
    ADCS2_ALCDirection              bit45..43   = light
    ADCS2_MsgCounter0               bit51..48   = counter
    ADCS2_longitudCtrlType          bit98..96   = 1 if long_active else 0
    ADCS2_LongitudCtrlDecToStopReq  bit99       = dec_to_stop_req
    ADCS2_LongitudCtrlDriveOff      bit100      = drive_off_req
    ADCS2_LongitudCtrlTargetAccel   bit118..107 = accel (0.01,-10.23)
    ADCS2_LongitudCtrlAccelCtrlReq  bit116      = 1 if long_active else 0

  未列出的位一律沿用模板原值。CRC 用 c3l 真算法 checksum_08e_exact。
  """
  assert len(template) == 16, "build_08e needs 16-byte template"
  d = bytearray(template[:16])

  # --- b0.bit0 横向请求 (EPSAngleReqSt) + b1 bit6..3 横向控制类型 (3 -> 0x18) ---
  if lat_active:
    d[0] |= 0x01
    d[1] = (d[1] & 0x87) | 0x18
  else:
    d[0] &= ~0x01
    d[1] &= 0x87

  # --- b5 IHBCSysState(bit2..0) + ALCDirection(bit5..3)，高 2 位沿用模板 ---
  d[5] = (d[5] & 0xC0) | ((int(light) & 0x07) << 3) | (int(ihbc) & 0x07)

  # --- b12 longitudCtrlType(bit2..0) / DecToStopReq(bit3) / DriveOff(bit4) ---
  # bit7..5 (AEB_JerkLevel 等) 保持模板原值
  d[12] = ((d[12] & 0xE0)
           | (1 if long_active else 0)
           | ((int(dec_to_stop_req) & 0x01) << 3)
           | ((int(drive_off_req) & 0x01) << 4))

  # --- b13 + b14[7:5] TargetAccel / b14.bit4 AccelCtrlReq ---
  # TargetAccel 无条件写（c3l 的 switch_to_stock_lon 恒为假）。11 位信号物理量程
  # -10.23..+10.23，编码前夹到量程；AccelCtrlReq 只由 long_active 决定。
  acc = max(-10.23, min(10.23, float(accel)))
  raw11 = max(0, min(0x7FF, int(round((acc + 10.23) / 0.01))))
  d[13] = (raw11 >> 3) & 0xFF
  d[14] = (d[14] & 0x0F) | ((raw11 & 0x07) << 5) | (0x10 if long_active else 0)

  # --- 角度 b3[5:0] + b4 ---
  raw = _encode_angle(target_angle_deg)
  d[3] = (d[3] & 0xC0) | ((raw >> 8) & 0x3F)
  d[4] = raw & 0xFF

  # --- counter b6 低 4 位 ---
  d[6] = (d[6] & 0xF0) | (counter & 0x0F)

  d[7] = checksum_08e_exact(d)
  return 0x08E, bytes(d), bus
