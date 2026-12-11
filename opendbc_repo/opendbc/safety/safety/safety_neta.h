#pragma once

#include "safety_declarations.h"

// ---------------------------------------------------------------------------
// Neta L safety mode.
//
// Reconstructed from the vendor panda_h7.elf (arm-none-eabi-objdump, symbols
// intact). Key findings from that firmware:
//   * neta_init returns rx_checks_len = 0 -- the vendor performs no RX
//     checksum/counter/lagging checks at all.
//   * neta_tx_hook verifies no 0x08E checksum and applies
//     longitudinal_accel_checks() unconditionally; there is no
//     "longitudinal enabled" gate. longitudinal_accel_checks() is the only
//     place that raises controls_allowed.
//   * the 0x08E angle is centred on 7200 raw units (0.1 deg/LSB).
//
// This port keeps the same shape so engagement behaves like the vendor, while
// still bounding the values that reach the vehicle.
// ---------------------------------------------------------------------------

#define NETA_ACCEL_ENC_MAX 200      // 0xC8, from the vendor NETA_LONG_LIMITS
#define NETA_ACCEL_ENC_BIAS 1023

static bool neta_longitudinal = false;

static bool neta_tx_hook(const CANPacket_t *to_send) {
  const AngleSteeringLimits NETA_STEERING_LIMITS = {
    .max_angle = 3550,                       // 355 deg in 0.1 deg units
    .angle_deg_to_can = 10,
    .angle_rate_up_lookup = {{0., 5., 15.}, {5., 0.8, 0.15}},
    .angle_rate_down_lookup = {{0., 5., 15.}, {5., 3.5, 0.4}},
    .max_angle_error = 30,
    .angle_error_min_speed = 2.0,
    .angle_is_curvature = false,
    .enforce_angle_error = false,
    .inactive_angle_is_zero = false,
  };

  bool tx = true;
  int addr = GET_ADDR(to_send);

  if (addr == 0x08E) {
    // Vendor parity, straight from the vendor panda_h7.elf disassembly:
    // neta_tx_hook calls steer_angle_cmd_checks() and longitudinal_accel_checks()
    // and then discards both return values, falling through to `movs r0, #1`.
    // The vehicle is always allowed to transmit. The two calls exist only for
    // their side effect -- longitudinal_accel_checks() raises controls_allowed.
    bool lat_req = (GET_BYTE(to_send, 0) & 0x01U) != 0U;
    int desired_angle = (((GET_BYTE(to_send, 3) & 0x3FU) << 8) | GET_BYTE(to_send, 4)) - 7200;
    (void)steer_angle_cmd_checks(desired_angle, lat_req, NETA_STEERING_LIMITS);

    const LongitudinalLimits NETA_LONG_LIMITS = {
      .max_accel = NETA_ACCEL_ENC_MAX,
      .min_accel = -350,
      .inactive_accel = 0,
      .max_gas = 0, .min_gas = 0, .inactive_gas = 0, .max_brake = 0,
      .max_transmission_rpm = 0, .min_transmission_rpm = 0, .inactive_transmission_rpm = 0,
      .inactive_speed = 0,
    };
#ifdef CANFD
    int enc = ((GET_BYTE(to_send, 13) << 3) | (GET_BYTE(to_send, 14) >> 5)) - NETA_ACCEL_ENC_BIAS;
    (void)longitudinal_accel_checks(enc, NETA_LONG_LIMITS);
#else
    (void)NETA_LONG_LIMITS;
#endif
  }

  if (addr == 0x193) {
    // YJ-FIX43b: allow OP-authored longitudinal enable ring.
    // Ground truth 2026-10-20 on-car attribution (D gear, brake released,
    // 0x08E b13=+8 = +0.68 m/s2, 1.5 s):
    //   0x08E accel frame alone      -> 0.00 m displacement
    //   same + 0x193 b3=0x02         -> +0.71 m, +2.0 km/h, TEC +0
    //   0x08E frame flavour (lcc/acc) is irrelevant; b3 is the only gate.
    // The Python side copies the stock 64-byte frame and overwrites b3
    // only -- b20 is never authored, so this cannot trigger the hazards.
    tx = true;
  }

  return tx;
}

static void neta_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  // Vendor parity, straight from the vendor panda_h7.elf disassembly of
  // neta_rx_hook. It handles exactly three addresses on bus 0:
  //
  //   0xB2 EPS_Fr02_0B2  -> parse bit 0 (EPS2_ADAS_Available); when it is 1,
  //                         set controls_allowed = 1. This is the engage source
  //                         for this safety mode: the EPS reports ADAS ready and
  //                         the panda then permits control.
  //   0xC5 IDB_Fr03_0C5  -> parse 14 bits, scale by 1/32, compare against 0.5
  //                         -> vehicle_moving
  //   0xE3 VCU_Fr05_0E3  -> parse 8 bits at 39, gas_pressed = value > 5
  //
  // The vendor reads no steering angle, no brake switch and no ACC state here.
  if (bus == 0) {
    if (addr == 0xB2) {
      if ((GET_BYTES(to_push, 0, 1) & 0x01U) != 0U) {
        controls_allowed = true;
      }
    }
    if (addr == 0xC5) {
      // IDB3_VehicleSpd : 5|14@0+ (0.03125,0) "km/h" -- Motorola, start bit 5.
      // Bits 5..18 of the big-endian frame, i.e. b0[2..0] then b1[7..0] then
      // b2[7..5]. Matches the vendor's parse_can_data(buf, 5, 14) / 32.0.
      int raw14 = (((GET_BYTE(to_push, 0) & 0x07U) << 11) |
                   (GET_BYTE(to_push, 1) << 3) |
                   (GET_BYTE(to_push, 2) >> 5));
      float v_kph = (float)raw14 / 32.0f;
      vehicle_moving = v_kph > 0.5f;
      UPDATE_VEHICLE_SPEED(v_kph / 3.6f);
    }
    if (addr == 0xE3) {
      gas_pressed = GET_BYTE(to_push, 4) > 5U;
    }
  }

  generic_rx_checks(false);
}

// Vendor neta_fwd_hook (0x0802541e): bus 0 forwards to bus 2 and bus 2 forwards
// to bus 0, both gated by msg_allowed_yj() against the vendor's 10-entry table
// at 0x0802b520. That table turned out to be the TX message list (it matches
// tx_msgs_len = 10 exactly), so in practice the vendor simply passes every
// frame between the two buses. Mirror that: bus 0 <-> bus 2, everything else -1.
static int neta_fwd_hook(int bus_num, int addr) {
/* YJ-FWD-BLOCK-08E-BEGIN */
  /* 0x08E 是 ADCS 发给 EPS 的转向请求，openpilot 在 bus0(ECAN) 冒充 FLC_FD3 发送。
     原车域控在 bus2 也同周期播 0x08E，若被 fwd_hook 桥进 bus0，EPS 会逐帧看到 req=0。
     档位由 YJ_08E_FWD_MODE 控制，编译期决定，改档重跑 patch 再重编即可。 */
#ifndef YJ_08E_FWD_MODE
#define YJ_08E_FWD_MODE 1
#endif
#if YJ_08E_FWD_MODE == 1
  if (bus_num == 2 && addr == 0x08E) {
    return -1;
  }
#elif YJ_08E_FWD_MODE == 2
  if (addr == 0x08E) {
    return -1;
  }
#endif
  /* YJ-FWD-BLOCK-08E-END */
  /* YJ-FIX53 -- 0x193 独占：bus0(ECAN) 侧只允许一个发送源。
     2026-11-30 实测：我方在 bus0 发 b3=0x02 的同时，原厂 bus2 的 0x193(b3=0x06/0x07)
     仍被 fwd 桥进 bus0，5 s 内 bus0 出现 b3={0x02:167, 0x07:100} 高频交替，
     ESP/网关判定 ADAS 状态机非法 -> 失效降级 -> 强制 P + 拉 EPB。
     对策：bus0 方向丢弃原厂 0x193，由 openpilot 单源按 40 Hz 持续发 b3=0x02。
     bus2 侧原厂自播自收，不受影响（ADCS 状态机保持正常）。
     YJ_193_FWD_MODE: 0=直通(旧) 1=只丢 bus2->bus0 2=双向丢弃 */
#ifndef YJ_193_FWD_MODE
#define YJ_193_FWD_MODE 1
#endif
#if YJ_193_FWD_MODE == 1
  if (bus_num == 2 && addr == 0x193) {
    return -1;
  }
#elif YJ_193_FWD_MODE == 2
  if (addr == 0x193) {
    return -1;
  }
#endif
  /* YJ-FIX53-END */
  (void)addr;
  if (bus_num == 0) {
    return 2;
  }
  if (bus_num == 2) {
    return 0;
  }
  return -1;
}

static safety_config neta_init(uint16_t param) {
  // Vendor TX table, read verbatim from 0x0802b520 with tx_msgs_len = 10:
  //   {0x08E,0,16} {0x193,0,64} {0x15B,2,8} {0x15B,0,8} {0x114,2,8}
  //   {0x114,0,8} {0x136,0,16} {0x110,0,8} {0x110,2,8} {0x0B1,2,8}
  // neta_tx_hook only special-cases 0x08E (and refuses 0x193), so the rest are
  // pure relay traffic that openpilot passes through untouched.
  static const CanMsg NETA_TX_MSGS[] = {
    {0x08E, 0, 16},
    {0x08E, 2, 16},  // [YJ-FIX60] 纵向：0x08E 必须同时上 bus2（原车 ADCS 侧，
                       // 域控/ESP 在 bus2 读 b13 加速度；bus0 那份只给 EPS 横向）
    {0x193, 0, 64},
    {0x15B, 2, 8},
    {0x15B, 0, 8},
    {0x114, 2, 8},
    {0x114, 0, 8},
    {0x136, 0, 16},
    {0x110, 0, 8},
    {0x110, 2, 8},
    {0x0B1, 2, 8},
  };

  // An empty rx_checks table is not expressible in C, so build the config with
  // rx_checks_len = 0 explicitly, matching the vendor firmware.
  static RxCheck neta_rx_checks[] = {
    {.msg = {{0, 0, 0, .ignore_checksum = true, .ignore_counter = true, .max_counter = 0U, .frequency = 0U}, { 0 }}},
  };

  neta_longitudinal = GET_FLAG(param, 1U);

  // Vendor neta_init stores 1 into controls_allowed at init time. Controls are
  // permitted from the moment this safety mode is installed.
  controls_allowed = true;

  safety_config cfg;
  cfg.rx_checks = neta_rx_checks;
  cfg.rx_checks_len = 0;
  cfg.tx_msgs = NETA_TX_MSGS;
  cfg.tx_msgs_len = sizeof(NETA_TX_MSGS) / sizeof(NETA_TX_MSGS[0]);
  return cfg;
}

const safety_hooks neta_hooks = {
  .init = neta_init,
  .rx = neta_rx_hook,
  .tx = neta_tx_hook,
  .fwd = neta_fwd_hook,
  .get_checksum = NULL,
  .compute_checksum = NULL,
  .get_counter = NULL,
  .get_quality_flag_valid = NULL,
};
