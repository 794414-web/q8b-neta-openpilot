import json

from opendbc.car.neta_l.values import CarControllerParams
from opendbc.car.neta_l import nezha_cksum
from opendbc.car.neta_l.nezha_cksum import fix_cksum, seed_of

# ---------------------------------------------------------------------------
# 0x08E codec — mirrors neta_port_20261121/neta_spec.py bit-for-bit.
# Checksum model validated 100% on 94,632 recorded vehicle frames (incl. 43,761
# active-control frames); codec roundtrip 100%. Constants are a GF(2) affine fit:
# correct over the observed payload subspace, unsupported outside it.
# ---------------------------------------------------------------------------

CKSUM_MATRIX = [
    [0x00, 0x00, 0x00, 0x2C, 0xC3, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x18, 0xAB, 0xE0, 0x00],
    [0x01, 0x10, 0x00, 0x35, 0x44, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x08, 0x3C, 0x20, 0x00],
    [0x00, 0x10, 0x00, 0x06, 0x4A, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xB3, 0xA0, 0x00],
    [0x00, 0x10, 0x00, 0x20, 0x56, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x18, 0x8C, 0xA0, 0x00],
    [0x00, 0x00, 0x00, 0x00, 0xAD, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x18, 0x39, 0x40, 0x00],
    [0x00, 0x10, 0x00, 0x2D, 0x98, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x08, 0x19, 0x70, 0x00],
    [0x00, 0x10, 0x00, 0x1B, 0x30, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x18, 0x32, 0xF0, 0x00],
    [0x00, 0x00, 0x00, 0x36, 0x61, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x18, 0x85, 0xF0, 0x00],
]
CKSUM_COUNTER = [0, 18, 253, 91, 64, 86, 10, 163, 203, 153, 180, 175, 28, 142, 50, 29]

ACCEL_ENC_SCALE = 0.010688   # m/s^2 per enc LSB (master DBC; own-car calibration unverified)
ACCEL_ENC_OFFSET = 1023
ACCEL_ENC_MAX = 152          # +-19 b13-LSB == +-1.62 m/s^2 (2026-10-20 vehicle calibration)


def _parity8(v):
    v ^= v >> 4
    v ^= v >> 2
    v ^= v >> 1
    return v & 1


def checksum_08e(dat):
    """[DEPRECATED] OP 移植版, 未经本车实车验证; 控车帧请用 nezha_cksum.fix_cksum.

    GF(2) affine checksum over a 16-byte 0x08E payload (byte 7 excluded from features).
    """
    assert len(dat) == 16
    checksum = 0
    for row in range(8):
        parity = 1 if row in (2, 5) else 0
        for model_byte in range(15):
            src = model_byte if model_byte < 7 else model_byte + 1  # skip byte 7
            parity ^= _parity8(dat[src] & CKSUM_MATRIX[row][model_byte])
        checksum |= parity << row
    checksum ^= CKSUM_COUNTER[dat[6] & 0x0F]
    if dat[5] == 0:
        checksum ^= 0x4C
    if dat[1] & 0x08:
        checksum ^= 0x37
    if dat[12] & 0x01:
        checksum ^= 0xAD
    if dat[12] & 0x02:
        checksum ^= 0x75
    if dat[5] & 0x08:
        checksum ^= 0x1F
    if dat[5] & 0x10:
        checksum ^= 0x3E
    return checksum


def accel_to_enc(accel_ms2):
    """Physical accel (m/s^2, clamped to +-1.62) -> 11-bit wire encoding offset."""
    enc = int(round(accel_ms2 / ACCEL_ENC_SCALE))
    return max(-ACCEL_ENC_MAX, min(ACCEL_ENC_MAX, enc))


def create_steering_control(packer, apply_angle_deg, counter, lat_active,
                            long_active=False, accel=0.0, bus=0):
  """0x08E @ 100 Hz: lateral + longitudinal command.

  bus: 目标总线, 默认 0. 红熊固件 (mode 29, 不改动) 白名单只放 0x08E 到 bus0,
       故单发 bus0; 若传 bus=2 会被固件拒绝. 切双发需同步改固件白名单.

  帧型真值来自第三方真实 OP 控车抓包 (2026-01, VIN094547) 与本车标定文档 01/02:
    待机:        b0=0x00 b1=0x00 b12=0x00 b13=0x7F b14=0xE0
    横向-only:   b0=0x01 b1=0x10 b12=0x02 b13=0x7F b14=0xE0
    横向+纵向:   b0=0x01 b1=0x18 b12=0x01 b13=accel b14=滚动
  b13 加速度: 偏置 0x7F, 1 LSB = 0.0855 m/s^2, 实车范围 ±19 LSB = ±1.62 m/s^2
  (抓包活动帧实测 b13 ∈ [108,146], 与标定完全吻合).
  """
  # 限幅到实车响应范围, 超出 ±1.62 m/s^2 域控不响应
  accel_clamped = max(-1.62, min(1.62, float(accel))) if long_active else 0.0
  values = {
    "LAT_REQ": 1 if lat_active else 0,
    "LONG_ENABLE": 1 if (lat_active or long_active) else 0,
    "LONG_ACTIVE": 1 if long_active else 0,
    "STEER_REQ": 0,
    "UNK_B2": 0,
    "STEER_ANGLE_CMD": apply_angle_deg,
    "UNK_B5": 2,
    "UNK_B6_HI": 0,
    "COUNTER": counter & 0xF,
    "CHECKSUM": 0,
    "UNK_B8": 0,
    "UNK_B9": 0,
    "UNK_B10": 0x7F,
    "UNK_B11": 0,
    "UNK_B12": 1 if long_active else (2 if lat_active else 0),
    "ACCEL_CMD": accel_clamped,
    "B14_LOW5": 0,
    "UNK_B15": 0,
  }
  addr, dat, _bus = packer.make_can_msg("ADCS_Fr02_08E", bus, values)
  dat = bytearray(dat)
  dat[7] = checksum_08e(bytes(dat))
  return addr, bytes(dat), bus


def create_193_control(packer, stock_193, long_active, bus=0):
  """0x193 @ 20 Hz: 纵向使能帧, 其余字节 verbatim 照抄原厂.

  本车实测 (标定文档 02, 2026-10-20): 域控 ADCS 待机时 0x193 b3=0x07,
  须由 OP 伪造 b3=0x02 才能激活纵向闭环 (实测 +0.71 m/s^2 加速).
  acc_state (DBC 26|3) 正好是 b3 低 3 位: 置 2 → b3=0x02,
  b3 高 5 位 (takeover_req / UNK) 与 b6/b20 等全部保持 stock 原值
  (改 b20 会触发双闪, 标定文档明确禁止).
  DBC 已全覆盖 0x193 的 64 字节, packer 重编码不丢原厂位.
  bus: 与 0x08E 一致双发 bus0+bus2 (域控侧消费者在 bus2, Host TX 不触发 fwd).
  """
  msg = dict(stock_193)
  if long_active:
    msg["acc_state"] = 2
  addr, dat, _bus = packer.make_can_msg("ADCS_Fr08_193", bus, msg)
  return addr, dat, bus


# ---------------------------------------------------------------------------
# TX frame builders — 逐字节复刻电脑端已验证控车配方 (inject_relay / inject_acc193)
# 唯一权威: E:\opopop\_collab_neta_l_2026-10-23\01_控车结论\脚本\
# 铁律: 只改「已识别位」, 其余字节 verbatim 沿用实车模板; 校验和用 nezha_cksum.
# ---------------------------------------------------------------------------
O_ANG = -720.0
S_ANG = 0.1
_B13_ZERO = 0x7F
_B13_MPS_PER_LSB = 0.0855
_ANGLE_RAW_MAX = 0x3FFF


def get_angle_08e(data):
  """Decode current steering angle (deg) from a real 0x08E frame: b3[5:0]<<8 | b4."""
  raw = ((data[3] & 0x3F) << 8) | data[4]
  return raw * S_ANG + O_ANG


def _encode_angle(target_deg):
  raw = int(round((float(target_deg) - O_ANG) / S_ANG))
  return max(0, min(_ANGLE_RAW_MAX, raw))


def build_08e(template, target_angle_deg, counter, lat_active, long_active=False, accel=0.0):
  """0x08E @ 100Hz TX: 以最新实车 0x08E 为模板构造控车帧, 返回 (0x08E, dat, 0).

  对齐 inject_relay.build() (横向已实证 +6°) 与 inject_acc193.build_08e (纵向):
    b0.bit0   = 横向请求          (lat_active)
    b1.bit4   = 纵向使能          (lat_active or long_active)
    b1.bit3   = 纵向在控          (long_active)
    b12.bit0  = 纵向在控签名      (long_active; nezha_cksum EXTRA_BITS 已覆盖)
    b13       = 0x7F + accel/0.0855, clamp [0x40,0xBF]  (long_active 才写)
    b3[5:0]+b4 = 目标角 (OP desired steeringAngleDeg)
    b6 低 4 位 = counter
    其余字节 (含 b2/b5/b8..b11/b14/b15 及 b12 高 4 位) verbatim 沿用模板 ——
      这些位系数未识别, 改动会使 nezha_cksum 算错, 域控会拒收.
  seed 用 seed_of(template) 现场反解 (b5=00→0x4C, b5∈{01,02}→0x00), 不猜风味.
  """
  assert len(template) == 16, "build_08e needs 16-byte template"
  d = bytearray(template[:16])
  if lat_active:
    d[0] |= 0x01
  if lat_active or long_active:
    d[1] |= 0x10
  if long_active:
    d[1] |= 0x08
    d[12] = (d[12] & 0xF0) | 0x01
    a = max(-1.62, min(1.62, float(accel)))
    b13 = _B13_ZERO + int(round(a / _B13_MPS_PER_LSB))
    d[13] = max(0x40, min(0xBF, b13))
  raw = _encode_angle(target_angle_deg)
  d[3] = (d[3] & 0xC0) | ((raw >> 8) & 0x3F)
  d[4] = raw & 0xFF
  d[6] = (d[6] & 0xF0) | (counter & 0x0F)
  fix_cksum(d, cnt=counter & 0x0F, seed_xor=seed_of(template))
  return 0x08E, bytes(d), 0


def build_193(template):
  """0x193 @ 20Hz TX: 以最新实车 0x193 为模板, 只翻 b3 低位→0x02 激活纵向.

  对齐 inject_acc193.build_193(mode='b3'): b3 低位置 2 (acc_state=2), b3 高 5 位
  (takeover_req/UNK) 与 b6/b20 等全部照抄实车原值 —— 改 b20 会触发双闪, 严禁.
  0x193 无滚动计数器, b7 是版本常量非校验, 故无需重算校验和.
  返回 (0x193, dat, 0).
  """
  d = bytearray(template)
  d[3] = (d[3] & 0xF0) | 0x02
  return 0x193, bytes(d), 0


# ---------------------------------------------------------------------------
# RX E2E checksum models — GF(2) affine fits, 100.000% holdout on two vehicles
# (~4M frames, 22 sources incl. 7 work scenarios). C tables in safety_neta.h
# mirror these exactly. rank-deficient on structurally-constant bytes: models are
# valid on the observed subspace (documented in the delivery report).
# ---------------------------------------------------------------------------
_RX_E2E_RAW = json.loads('{"0x0b1":{"mat":[[172,97,116,123,11,224,0,0],[244,161,156,140,92,32,0,0],[69,1,77,99,115,160,0,0],[38,96,238,189,44,164,0,0],[76,225,221,122,89,76,0,0],[53,128,206,143,121,124,0,0],[107,0,157,30,50,248,0,0],[214,32,58,61,37,240,0,0]],"cnt":[0,130,219,121,120,39,46,6,11,176,245,237,173,198,121,134],"const":0},"0x0c5":{"mat":[[4,110,0,11,11,224,0,0],[68,178,0,12,28,33,0,0],[69,11,0,3,19,163,0,0],[6,120,0,13,12,167,0,0],[68,241,0,10,25,78,0,0],[69,141,0,15,25,124,0,0],[3,27,0,14,18,248,0,0],[6,55,0,13,5,240,0,0]],"cnt":[0,224,79,46,147,37,187,191,38,177,184,97,156,89,236,202],"const":0},"0x0c7":{"mat":[[0,102,11,180,97,0,0,0,20,212,23,56,61,229,240,79,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,172,28,216,162,0,0,0,29,120,25,76,70,46,16,208,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[1,60,18,0,37,0,0,0,14,32,5,164,177,185,209,239,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[2,24,15,176,43,0,0,0,8,144,28,116,94,150,83,145,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[4,54,31,96,86,0,0,0,17,36,24,236,189,44,167,35,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[8,12,21,116,204,0,0,0,22,152,6,228,71,188,190,9,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[16,26,10,236,152,0,0,0,13,52,13,204,143,121,124,19,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,50,21,216,48,0,0,0,26,104,27,156,30,242,248,39,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0]],"cnt":[0,41,183,93,221,157,152,155,57,22,253,207,80,75,177,140],"const":0},"0x0e3":{"mat":[[4,64,0,0,11,0,128,0],[84,0,0,0,28,1,128,0],[69,0,0,0,51,3,128,0],[6,64,0,0,44,7,0,0],[68,64,0,0,25,14,0,0],[18,0,0,0,57,12,0,0],[68,0,0,0,50,8,0,0],[81,0,0,0,37,0,0,0]],"cnt":[0,126,172,57,197,41,129,227,205,166,125,156,75,249,122,140],"const":0},"0x0e5":{"mat":[[32,2,116,0,0,0,0,0],[48,2,156,0,0,0,0,0],[3,3,77,0,0,2,0,0],[34,0,238,0,0,2,0,0],[0,1,221,0,0,2,0,0],[51,1,206,0,0,0,0,0],[35,3,157,0,0,0,0,0],[16,3,58,0,0,0,0,0]],"cnt":[0,13,253,137,31,163,236,32,232,18,1,60,20,110,123,145],"const":0},"0x110":{"mat":[[2,16,16,40,1,32,0,0],[19,16,24,12,0,32,0,0],[2,16,8,32,1,32,0,0],[18,0,8,44,0,32,0,0],[3,16,24,40,1,0,0,0],[1,16,8,12,1,32,0,0],[16,16,24,12,0,32,0,0],[1,0,24,44,1,32,0,0]],"cnt":[0,53,22,158,189,208,73,123,12,231,60,191,77,137,31,12],"const":0},"0x114":{"mat":[[0,6,2,0,0,0,0,0],[64,2,38,0,0,0,0,0],[64,3,8,0,0,0,0,0],[0,0,34,0,0,0,0,0],[64,1,34,0,0,0,0,0],[0,5,32,0,0,0,0,0],[64,3,4,0,0,0,0,0],[64,7,42,0,0,0,0,0]],"cnt":[0,168,89,4,7,172,129,150,109,89,162,101,202,125,124,181],"const":0},"0x15b":{"mat":[[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0]],"cnt":[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],"const":0},"0x193":{"mat":[[0,0,0,0,0,0,16,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,0,0,0,0,0,16,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,0,4,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,0,4,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0]],"cnt":[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],"const":0},"0x0c4":{"mat":[[44,96,52,96,11,224,0,0],[4,160,28,128,28,33,0,0],[53,0,13,96,19,163,0,0],[22,96,46,160,12,167,0,0],[60,224,29,96,25,78,0,0],[5,128,14,128,25,124,0,0],[43,0,29,0,18,248,0,0],[22,32,58,32,5,240,0,0]],"cnt":[166,210,115,237,155,141,164,130,147,172,158,38,82,71,13,0],"const":0}}')
_RX_E2E = {int(k, 16): v for k, v in _RX_E2E_RAW.items()}


def _rx_parity8(v):
    v ^= v >> 4
    v ^= v >> 2
    v ^= v >> 1
    return v & 1


def compute_rx_checksum(addr, dat):
    m = _RX_E2E.get(addr)
    if m is None:
        return None
    c = m["const"]
    for k in range(8):
        p = 0
        row = m["mat"][k]
        for b in range(len(row)):
            if row[b]:
                p ^= _rx_parity8(dat[b] & row[b])
        c |= p << k
    c ^= m["cnt"][dat[6] & 0x0F]
    return c


def fix_rx_checksum(addr, dat):
    """Return the payload with a valid RX checksum for addr (None-model: unchanged)."""
    dat = bytearray(dat)
    c = compute_rx_checksum(addr, bytes(dat))
    if c is not None:
        dat[7] = c
    return bytes(dat)
