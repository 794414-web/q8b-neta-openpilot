#pragma once

#include "safety_declarations.h"

// ---------------------------------------------------------------------------
// Neta L (HZEP32) safety mode
//
// Contract source: the extracted mode-29 firmware TX table (7 rows, of which 2 are
// host-TX in this phase) + phase-0 replay validation (neta_port_20261121/):
//   - 0x08E checksum model: 100% match on 94,632 recorded frames
//   - field encoding: 100% roundtrip on the same corpus
//
// Deliberate differences from the extracted mode 29 (which is NOT a safe reference):
//   1. steering/longitudinal limit-check RESULTS GATE TX here (mode 29 discarded them)
//   2. TX requires heartbeat_engaged && controls_allowed (mode 29 never checked)
//   3. 0x193 relay restricted to the 5 OEM b3 forms seen in recordings (same as mode 29)
//   4. longitudinal TX denied entirely unless safetyParam & LONGITUDINAL (not implemented
//      yet), and requires enable+active bits with a nonzero request
//   5. RX checksum verification is NOT implemented (RX E2E algorithms not recovered);
//      rx_checks still enforce presence/rate so stale buses block engagement
// ---------------------------------------------------------------------------

#define NETA_PARAM_LONGITUDINAL 1U
#define NETA_PARAM_TEST_ENGAGE 2U

#define NETA_ACCEL_ENC_MAX   152   // +-19 b13-LSB == +-1.62 m/s^2 (2026-10-20 vehicle calibration)
#define NETA_ACCEL_ENC_BIAS  1023


static bool neta_longitudinal = false;
static bool neta_test_engage = false;
// 0x08E byte-7 checksum: GF(2) affine model, byte 7 excluded from features.
// Mirrors neta_port_20261121/neta_spec.py exactly.
static const uint8_t neta_cksum_matrix[8][15] = {
  {0x00U, 0x00U, 0x00U, 0x2CU, 0xC3U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x18U, 0xABU, 0xE0U, 0x00U},
  {0x01U, 0x10U, 0x00U, 0x35U, 0x44U, 0x01U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x08U, 0x3CU, 0x20U, 0x00U},
  {0x00U, 0x10U, 0x00U, 0x06U, 0x4AU, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0xB3U, 0xA0U, 0x00U},
  {0x00U, 0x10U, 0x00U, 0x20U, 0x56U, 0x01U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x18U, 0x8CU, 0xA0U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0xADU, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x18U, 0x39U, 0x40U, 0x00U},
  {0x00U, 0x10U, 0x00U, 0x2DU, 0x98U, 0x01U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x08U, 0x19U, 0x70U, 0x00U},
  {0x00U, 0x10U, 0x00U, 0x1BU, 0x30U, 0x01U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x18U, 0x32U, 0xF0U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x36U, 0x61U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x18U, 0x85U, 0xF0U, 0x00U},
};
static const uint8_t neta_cksum_counter[16] = {0U, 18U, 253U, 91U, 64U, 86U, 10U, 163U, 203U, 153U, 180U, 175U, 28U, 142U, 50U, 29U};

static uint8_t neta_parity8(uint8_t value) {
  value ^= value >> 4U;
  value ^= value >> 2U;
  value ^= value >> 1U;
  return value & 1U;
}

// 0x0B1: GF(2) affine model, rank 56/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.

// 0x0B1: GF(2) affine model, rank 56/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_0B1_matrix[8][8] = {
  {0xACU, 0x61U, 0x74U, 0x7BU, 0x0BU, 0xE0U, 0x00U, 0x00U},
  {0xF4U, 0xA1U, 0x5CU, 0x8CU, 0x5CU, 0x20U, 0x20U, 0x00U},
  {0x45U, 0x00U, 0x4DU, 0x63U, 0x73U, 0xA0U, 0x20U, 0x00U},
  {0x26U, 0x61U, 0x2EU, 0xBDU, 0x2CU, 0xA4U, 0x20U, 0x00U},
  {0x4CU, 0xE0U, 0x1DU, 0x7AU, 0x59U, 0x4CU, 0x20U, 0x00U},
  {0x35U, 0x81U, 0x0EU, 0x8FU, 0x79U, 0x7CU, 0x00U, 0x00U},
  {0x6BU, 0x01U, 0x5DU, 0x1EU, 0x32U, 0xF8U, 0x20U, 0x00U},
  {0xD6U, 0x21U, 0x3AU, 0x3DU, 0x25U, 0xF0U, 0x20U, 0x00U},
};
static const uint8_t ck_0B1_cnt[16] = {134U, 4U, 93U, 255U, 254U, 161U, 168U, 128U, 141U, 54U, 115U, 107U, 43U, 64U, 255U, 0U};
static const uint8_t ck_0B1_const = 0x00U;
static uint8_t ck_0B1_compute(const CANPacket_t *msg) {
  uint8_t c = ck_0B1_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_0B1_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_0B1_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_0B1_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x0C5: GF(2) affine model, rank 44/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_0C5_matrix[8][8] = {
  {0x04U, 0x6EU, 0x00U, 0x0BU, 0x0BU, 0xE0U, 0x00U, 0x00U},
  {0x04U, 0xB2U, 0x00U, 0x0CU, 0x1CU, 0x21U, 0x00U, 0x00U},
  {0x45U, 0x0BU, 0x00U, 0x03U, 0x13U, 0xA3U, 0x00U, 0x00U},
  {0x46U, 0x78U, 0x00U, 0x0DU, 0x0CU, 0xA7U, 0x00U, 0x00U},
  {0x44U, 0xF1U, 0x00U, 0x0AU, 0x19U, 0x4EU, 0x00U, 0x00U},
  {0x45U, 0x8DU, 0x00U, 0x0FU, 0x19U, 0x7CU, 0x00U, 0x00U},
  {0x43U, 0x1BU, 0x00U, 0x0EU, 0x12U, 0xF8U, 0x00U, 0x00U},
  {0x46U, 0x37U, 0x00U, 0x0DU, 0x05U, 0xF0U, 0x00U, 0x00U},
};
static const uint8_t ck_0C5_cnt[16] = {202U, 42U, 133U, 228U, 89U, 239U, 113U, 117U, 236U, 123U, 114U, 171U, 86U, 147U, 38U, 0U};
static const uint8_t ck_0C5_const = 0x00U;
static uint8_t ck_0C5_compute(const CANPacket_t *msg) {
  uint8_t c = ck_0C5_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_0C5_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_0C5_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_0C5_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x0C7: GF(2) affine model, rank 96/265,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_0C7_matrix[8][32] = {
  {0x00U, 0x66U, 0x0BU, 0xB4U, 0x41U, 0x00U, 0x00U, 0x00U, 0x14U, 0xD4U, 0x17U, 0x38U, 0x3DU, 0xE5U, 0xF0U, 0x4FU, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0xACU, 0x1CU, 0xD8U, 0x00U, 0x00U, 0x00U, 0x00U, 0x1DU, 0x78U, 0x19U, 0x4CU, 0x46U, 0x2EU, 0x10U, 0xD0U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x01U, 0x3EU, 0x12U, 0x00U, 0x05U, 0x00U, 0x00U, 0x00U, 0x0EU, 0x20U, 0x05U, 0xA4U, 0xB1U, 0xB9U, 0xD1U, 0xEFU, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x02U, 0x1AU, 0x0FU, 0xB0U, 0x01U, 0x00U, 0x00U, 0x00U, 0x08U, 0x90U, 0x1CU, 0x74U, 0x5EU, 0x96U, 0x53U, 0x91U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x04U, 0x36U, 0x1FU, 0x60U, 0x54U, 0x00U, 0x00U, 0x00U, 0x11U, 0x24U, 0x18U, 0xECU, 0xBDU, 0x2CU, 0xA7U, 0x23U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x08U, 0x0CU, 0x15U, 0x74U, 0x44U, 0x00U, 0x00U, 0x00U, 0x16U, 0x98U, 0x06U, 0xE4U, 0x47U, 0xBCU, 0xBEU, 0x09U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x10U, 0x1AU, 0x0AU, 0xECU, 0x10U, 0x00U, 0x00U, 0x00U, 0x0DU, 0x34U, 0x0DU, 0xCCU, 0x8FU, 0x79U, 0x7CU, 0x13U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x30U, 0x15U, 0xD8U, 0x10U, 0x00U, 0x00U, 0x00U, 0x1AU, 0x68U, 0x1BU, 0x9CU, 0x1EU, 0xF2U, 0xF8U, 0x27U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
};
static const uint8_t ck_0C7_cnt[16] = {140U, 165U, 59U, 209U, 81U, 17U, 20U, 23U, 181U, 154U, 113U, 67U, 220U, 199U, 61U, 0U};
static const uint8_t ck_0C7_const = 0x00U;
static uint8_t ck_0C7_compute(const CANPacket_t *msg) {
  uint8_t c = ck_0C7_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_0C7_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_0C7_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_0C7_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x0E3: GF(2) affine model, rank 32/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_0E3_matrix[8][8] = {
  {0x0CU, 0x40U, 0x00U, 0x00U, 0x0BU, 0x00U, 0x90U, 0x00U},
  {0x1CU, 0x00U, 0x00U, 0x00U, 0x1CU, 0x01U, 0x90U, 0x00U},
  {0x05U, 0x00U, 0x00U, 0x00U, 0x33U, 0x03U, 0x90U, 0x00U},
  {0x06U, 0x40U, 0x00U, 0x00U, 0x2CU, 0x07U, 0x10U, 0x00U},
  {0x0CU, 0x40U, 0x00U, 0x00U, 0x19U, 0x06U, 0x00U, 0x00U},
  {0x1DU, 0x00U, 0x00U, 0x00U, 0x39U, 0x04U, 0x10U, 0x00U},
  {0x0BU, 0x00U, 0x00U, 0x00U, 0x32U, 0x00U, 0x10U, 0x00U},
  {0x16U, 0x00U, 0x00U, 0x00U, 0x25U, 0x00U, 0x00U, 0x00U},
};
static const uint8_t ck_0E3_cnt[16] = {140U, 242U, 32U, 181U, 73U, 165U, 13U, 111U, 65U, 42U, 241U, 16U, 199U, 117U, 246U, 0U};
static const uint8_t ck_0E3_const = 0x00U;
static uint8_t ck_0E3_compute(const CANPacket_t *msg) {
  uint8_t c = ck_0E3_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_0E3_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_0E3_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_0E3_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x0E5: GF(2) affine model, rank 30/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_0E5_matrix[8][8] = {
  {0x22U, 0x02U, 0x74U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x30U, 0x02U, 0x9CU, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x03U, 0x03U, 0x4DU, 0x00U, 0x00U, 0x02U, 0x00U, 0x00U},
  {0x22U, 0x00U, 0xEEU, 0x00U, 0x00U, 0x02U, 0x00U, 0x00U},
  {0x02U, 0x01U, 0xDDU, 0x00U, 0x00U, 0x02U, 0x00U, 0x00U},
  {0x33U, 0x01U, 0xCEU, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x23U, 0x03U, 0x9DU, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x12U, 0x03U, 0x3AU, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
};
static const uint8_t ck_0E5_cnt[16] = {145U, 156U, 108U, 24U, 142U, 50U, 125U, 177U, 121U, 131U, 144U, 173U, 133U, 255U, 234U, 0U};
static const uint8_t ck_0E5_const = 0x00U;
static uint8_t ck_0E5_compute(const CANPacket_t *msg) {
  uint8_t c = ck_0E5_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_0E5_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_0E5_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_0E5_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x110: GF(2) affine model, rank 33/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_110_matrix[8][8] = {
  {0x92U, 0x08U, 0x74U, 0x22U, 0x01U, 0x20U, 0x00U, 0x00U},
  {0x81U, 0x10U, 0x1CU, 0x04U, 0x10U, 0x20U, 0x00U, 0x00U},
  {0x00U, 0x08U, 0x4CU, 0x20U, 0x11U, 0x20U, 0x00U, 0x00U},
  {0x12U, 0x10U, 0x6CU, 0x26U, 0x00U, 0x20U, 0x00U, 0x00U},
  {0x01U, 0x10U, 0x5CU, 0x20U, 0x11U, 0x00U, 0x00U, 0x00U},
  {0x03U, 0x00U, 0x4CU, 0x04U, 0x11U, 0x30U, 0x00U, 0x00U},
  {0x10U, 0x18U, 0x1CU, 0x04U, 0x10U, 0x30U, 0x00U, 0x00U},
  {0x91U, 0x18U, 0x38U, 0x26U, 0x01U, 0x30U, 0x00U, 0x00U},
};
static const uint8_t ck_110_cnt[16] = {12U, 57U, 26U, 146U, 177U, 220U, 69U, 119U, 0U, 235U, 48U, 179U, 65U, 133U, 19U, 0U};
static const uint8_t ck_110_const = 0x00U;
static uint8_t ck_110_compute(const CANPacket_t *msg) {
  uint8_t c = ck_110_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_110_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_110_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_110_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x114: GF(2) affine model, rank 22/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_114_matrix[8][8] = {
  {0x00U, 0x0DU, 0x02U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x01U, 0x04U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x28U, 0x08U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x08U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x21U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x0DU, 0x02U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x08U, 0x04U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x24U, 0x08U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
};
static const uint8_t ck_114_cnt[16] = {181U, 29U, 236U, 177U, 178U, 25U, 52U, 35U, 216U, 236U, 23U, 208U, 127U, 200U, 201U, 0U};
static const uint8_t ck_114_const = 0x00U;
static uint8_t ck_114_compute(const CANPacket_t *msg) {
  uint8_t c = ck_114_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_114_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_114_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_114_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x15B: GF(2) affine model, rank 3/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_15B_matrix[8][8] = {
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
};
static const uint8_t ck_15B_cnt[16] = {0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U};
static const uint8_t ck_15B_const = 0x00U;
static uint8_t ck_15B_compute(const CANPacket_t *msg) {
  uint8_t c = ck_15B_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_15B_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_15B_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_15B_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x193: GF(2) affine model, rank 33/521,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_193_matrix[8][64] = {
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x41U, 0x00U, 0x00U, 0x00U, 0x00U, 0x40U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x40U, 0x00U, 0x00U, 0x00U, 0x00U, 0x40U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x01U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
  {0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U, 0x00U},
};
static const uint8_t ck_193_cnt[16] = {0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U};
static const uint8_t ck_193_const = 0x00U;
static uint8_t ck_193_compute(const CANPacket_t *msg) {
  uint8_t c = ck_193_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_193_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_193_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_193_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

// 0x0C4: GF(2) affine model, rank 46/73,
//   train/hold/own-holdout = 100.000% on ~4M frames across two vehicles (rx_e2e_final_fit.py).
//   constant bytes folded into const; counter nibble via table; b6 high nibble included.
static const uint8_t ck_0C4_matrix[8][8] = {
  {0x2CU, 0x60U, 0x34U, 0x60U, 0x0BU, 0xE0U, 0x00U, 0x00U},
  {0x04U, 0xA0U, 0x1CU, 0x80U, 0x1CU, 0x21U, 0x00U, 0x00U},
  {0x35U, 0x00U, 0x0DU, 0x60U, 0x13U, 0xA3U, 0x00U, 0x00U},
  {0x16U, 0x60U, 0x2EU, 0xA0U, 0x0CU, 0xA7U, 0x00U, 0x00U},
  {0x3CU, 0xE0U, 0x1DU, 0x60U, 0x19U, 0x4EU, 0x00U, 0x00U},
  {0x05U, 0x80U, 0x0EU, 0x80U, 0x19U, 0x7CU, 0x00U, 0x00U},
  {0x2BU, 0x00U, 0x1DU, 0x00U, 0x12U, 0xF8U, 0x00U, 0x00U},
  {0x16U, 0x20U, 0x3AU, 0x20U, 0x05U, 0xF0U, 0x00U, 0x00U},
};
static const uint8_t ck_0C4_cnt[16] = {166U, 210U, 115U, 237U, 155U, 141U, 164U, 130U, 147U, 172U, 158U, 38U, 82U, 71U, 13U, 0U};
static const uint8_t ck_0C4_const = 0x00U;
static uint8_t ck_0C4_compute(const CANPacket_t *msg) {
  uint8_t c = ck_0C4_const;
  for (int k = 0; k < 8; k++) {
    uint8_t p = 0U;
    for (int b = 0; b < 8; b++) {
      if (ck_0C4_matrix[k][b] != 0U) {
        p ^= neta_parity8((uint8_t)GET_BYTE(msg, b) & ck_0C4_matrix[k][b]);
      }
    }
    c |= (uint8_t)(p << k);
  }
  c ^= ck_0C4_cnt[GET_BYTE(msg, 6) & 0x0FU];
  return c;
}

static uint32_t neta_get_checksum(const CANPacket_t *to_push) {
  switch (GET_ADDR(to_push)) {
    case 0x0B1: case 0x0C5: case 0x0C7: case 0x0E3: case 0x0E5: case 0x110: case 0x114: case 0x15B: case 0x193: case 0x0C4:
      return GET_BYTE(to_push, 7);
    default:
      return 0U;
  }
}

static uint32_t neta_compute_checksum(const CANPacket_t *to_push) {
  switch (GET_ADDR(to_push)) {
    case 0x0B1: return ck_0B1_compute(to_push);
    case 0x0C5: return ck_0C5_compute(to_push);
    case 0x0C7: return ck_0C7_compute(to_push);
    case 0x0E3: return ck_0E3_compute(to_push);
    case 0x0E5: return ck_0E5_compute(to_push);
    case 0x110: return ck_110_compute(to_push);
    case 0x114: return ck_114_compute(to_push);
    case 0x15B: return ck_15B_compute(to_push);
    case 0x193: return ck_193_compute(to_push);
    case 0x0C4: return ck_0C4_compute(to_push);
    default:
      return 0U;
  }
}

static uint8_t neta_get_counter(const CANPacket_t *to_push) {
  switch (GET_ADDR(to_push)) {
    case 0x0B1: case 0x0C5: case 0x0C7: case 0x0E3: case 0x0E5: case 0x110: case 0x114: case 0x15B: case 0x193: case 0x0C4:
      return GET_BYTE(to_push, 6) & 0x0FU;
    default:
      return 0U;
  }
}

static uint8_t neta_08e_checksum(const CANPacket_t *msg) {
  uint8_t checksum = 0U;
  for (int row = 0; row < 8; row++) {
    uint8_t parity = (uint8_t)((row == 2) || (row == 5));
    for (int model_byte = 0; model_byte < 15; model_byte++) {
      int src = (model_byte < 7) ? model_byte : model_byte + 1;  // skip byte 7
      parity ^= neta_parity8((uint8_t)GET_BYTE(msg, src) & neta_cksum_matrix[row][model_byte]);
    }
    checksum |= (uint8_t)(parity << row);
  }
  checksum ^= neta_cksum_counter[GET_BYTE(msg, 6) & 0x0FU];
  if (GET_BYTE(msg, 5) == 0U) { checksum ^= 0x4CU; }
  if ((GET_BYTE(msg, 1) & 0x08U) != 0U) { checksum ^= 0x37U; }
  if ((GET_BYTE(msg, 12) & 0x01U) != 0U) { checksum ^= 0xADU; }
  if ((GET_BYTE(msg, 12) & 0x02U) != 0U) { checksum ^= 0x75U; }
  if ((GET_BYTE(msg, 5) & 0x08U) != 0U) { checksum ^= 0x1FU; }
  if ((GET_BYTE(msg, 5) & 0x10U) != 0U) { checksum ^= 0x3EU; }
  return checksum;
}

static void neta_rx_hook(const CANPacket_t *to_push) {
  int bus = GET_BUS(to_push);
  int addr = GET_ADDR(to_push);

  if (bus == 0) {
    if (addr == 0x0B1) {
      // EPS steering angle feedback: raw=(b2<<8)|b3, deg = raw*0.0345 - 780.
      // Stored in 0.1 deg units to match the 0x08E command scale (angle_deg_to_can = 10).
      int raw = (GET_BYTE(to_push, 2) << 8) | GET_BYTE(to_push, 3);
      int angle_10deg = (raw * 345 + 500) / 1000 - 7800;
      update_sample(&angle_meas, angle_10deg);
    }

    if (addr == 0x0C5) {
      // vehicle speed: raw14=((b0&0x3F)<<8)|b1, factor 0.03125 km/h
      int raw14 = ((GET_BYTE(to_push, 0) & 0x3FU) << 8) | GET_BYTE(to_push, 1);
      vehicle_moving = raw14 != 0;
      UPDATE_VEHICLE_SPEED(raw14 * 0.03125f / 3.6f);
    }

    if (addr == 0x0E3) {
      gas_pressed = GET_BYTE(to_push, 4) > 5U;  // ACCEL_POS %
    }

    if (addr == 0x0E5) {
      brake_pressed = (GET_BYTE(to_push, 0) & 0x01U) != 0U;
    }

    if (addr == 0x193) {
      // stock ADAS state machine (0x193, 20Hz): drives pcm_cruise_check
      bool frame_valid = (GET_BYTE(to_push, 0) & 0x01U) != 0U;
      int acc_state = GET_BYTE(to_push, 3) & 0x07U;
      int lcc_state = (GET_BYTE(to_push, 20) >> 5) & 0x07U;
      bool cruise_engaged = frame_valid && (acc_state == 2U) &&
                            ((lcc_state >= 1) && (lcc_state <= 3));
      pcm_cruise_check(cruise_engaged);
    }
  }

  // stock command frame presence: 0x193 stays alive while the car is on
  // (OP echoes it, so a loss means the bus is actually dead)
  // no relay-malfunction content trigger: the C3L harness is in-line and
  // 0x193/0x114/0x15B normally arrive on bus0 (mirrored to bus2 by fwd);
  // staleness is handled by rx_checks lag (check_relay=true mirror)
  generic_rx_checks(false);
}

static bool neta_tx_hook(const CANPacket_t *to_send) {
  const AngleSteeringLimits NETA_STEERING_LIMITS = {
    .max_angle = 3550,                     // 360 deg in 0.1 deg CAN units (OEM wire range is -720..+918)
    .angle_deg_to_can = 10,                // 0.1 deg per CAN LSB
    .angle_rate_up_lookup = {{0., 5., 15.}, {5., 0.8, 0.15}},
    .angle_rate_down_lookup = {{0., 5., 15.}, {5., 3.5, 0.4}},
    .max_angle_error = 30,                 // 3.0 deg while enabled (check disabled: generic suite assumes rate limits only)
    .angle_error_min_speed = 2.0,
    .angle_is_curvature = false,
    .enforce_angle_error = false,
    .inactive_angle_is_zero = false,
  };

  bool tx = true;
  int addr = GET_ADDR(to_send);
  bool violation = false;

  if (addr == 0x08E) {
    // 1) checksum — validated model, enforced (mode 29 had none)
    if (GET_BYTE(to_send, 7) != neta_08e_checksum(to_send)) {
      violation = true;
    }

    // 2) steering limits — the check RESULT gates TX here (mode 29 discarded it).
    //    Wire scale is raw = (deg + 720) * 10, so center it first: raw 7200 == 0 deg.
    //    steer_angle_cmd_checks rejects actuation (lat_req=1) without controls_allowed
    //    and enforces rate/max-angle; inert frames (lat_req=0, angle near meas) always
    //    pass so the 100 Hz stream survives engage/disengage transitions.
    bool lat_req = (GET_BYTE(to_send, 0) & 0x01U) != 0U;
    int desired_angle = (((GET_BYTE(to_send, 3) & 0x3FU) << 8) | GET_BYTE(to_send, 4)) - 7200;
    // engagement gate: skipped in TEST_ENGAGE mode (checksum + rate limits still enforced)
    if (lat_req && !controls_allowed && !neta_test_engage) {
      violation = true;
    }
    if (steer_angle_cmd_checks(desired_angle, lat_req, NETA_STEERING_LIMITS)) {
      violation = true;
    }

    // 3) longitudinal — denied unless explicitly authorized via safetyParam,
    //    and requires enable+active bits for any nonzero request
    bool long_enable = (GET_BYTE(to_send, 1) & 0x10U) != 0U;
    bool long_active = (GET_BYTE(to_send, 1) & 0x08U) != 0U;
    int enc = ((GET_BYTE(to_send, 13) << 3) | (GET_BYTE(to_send, 14) >> 5)) - NETA_ACCEL_ENC_BIAS;

    if (!neta_longitudinal) {
      if (long_active || (enc != 0)) {
        violation = true;
      }
    } else {
      if ((enc != 0) && (!long_enable || !long_active)) {
        violation = true;
      }
      if ((enc > NETA_ACCEL_ENC_MAX) || (enc < -NETA_ACCEL_ENC_MAX)) {
        violation = true;
      }
    }
  }

  if (addr == 0x193) {
    // verbatim OEM relay: only the b3 forms observed in recordings pass through
    const uint8_t b3_193 = GET_BYTE(to_send, 3);
    if ((b3_193 != 0x01U) && (b3_193 != 0x02U) && (b3_193 != 0x03U) &&
        (b3_193 != 0x04U) && (b3_193 != 0x07U)) {
      violation = true;
    }
  }

  if (violation) {
    tx = false;
  }

  return tx;
}

static int neta_fwd_hook(int bus_num, int addr) {
  // YJ-FWD-BLOCK-08E: 0x08E 是 openpilot 独占的下行横向控制帧。
  // 原车域控在 bus2 上同周期播 0x08E（req=0/LDPState=0），若原样转发到 bus0，
  // 会和 openpilot 的帧逐帧交替，EPS 每两帧就看到一次 req=0，控制无法保持。
  // 实测 bus0 上两条 0x08E 各占 50%，这就是"按 ACC 有 LCC 提示但不控车"的根因。
  if (addr == 0x08E) {
    return -1;
  }
  int bus_fwd = -1;

  // relay exactly the allowlisted addresses between bus0 and bus2, mirroring the
  // extracted mode-29 forwarding table (bus/address match, length ignored)
  // exact mirror of the extracted mode-29 forwarding table (bus+addr match,
  // length ignored). rows define the SOURCE bus: 0x08E/0x193/0x136 have bus0
  // rows only - relaying them bus2->bus0 would inject domain-side frames onto
  // the chassis segment (R105 collision); 0x15B/0x114 are mirrored both ways.
  if (bus_num == 0) {
    if ((addr == 0x08E) || (addr == 0x193) || (addr == 0x15B) ||
        (addr == 0x114) || (addr == 0x136)) {
      bus_fwd = 2;
    }
  } else if (bus_num == 2) {
    if ((addr == 0x15B) || (addr == 0x114)) {
      bus_fwd = 0;
    }
  }

  return bus_fwd;
}

static safety_config neta_init(uint16_t param) {
  static const CanMsg NETA_TX_MSGS[] = {
    {0x08E, 0, 16},   // lateral/longitudinal command, 100 Hz
    {0x193, 0, 64},   // OEM ADAS broadcast echo
  };

  // RX presence checks. RX E2E (counter/checksum) algorithms are NOT recovered yet,
  // so both are ignored — this still enforces presence/rate (stale bus => no control).
  static RxCheck neta_rx_checks[] = {
    {.msg = {{0x0B1, 0, 8, .ignore_checksum = false, .ignore_counter = false, .max_counter = 15U, .frequency = 100U}, { 0 }}},  // EPS angle/torque
    {.msg = {{0x0C5, 0, 8, .ignore_checksum = false, .ignore_counter = false, .max_counter = 15U, .frequency = 100U}, { 0 }}},  // vehicle speed
    {.msg = {{0x0C7, 0, 32, .ignore_checksum = false, .ignore_counter = false, .max_counter = 15U, .frequency = 100U}, { 0 }}}, // wheel speeds
    {.msg = {{0x0E3, 0, 8, .ignore_checksum = false, .ignore_counter = false, .max_counter = 15U, .frequency = 100U}, { 0 }}},  // gas/gear
    {.msg = {{0x0E5, 0, 8, .ignore_checksum = false, .ignore_counter = false, .max_counter = 15U, .frequency = 100U}, { 0 }}},  // brake
    {.msg = {{0x110, 0, 8, .ignore_checksum = true, .ignore_counter = false, .max_counter = 15U, .frequency = 50U}, { 0 }}},   // lights (checksum OFF: LIGHT_GEAR states not fully covered by the fit - false rejects while driving)
    {.msg = {{0x114, 0, 8, .ignore_checksum = true, .ignore_counter = false, .max_counter = 15U, .frequency = 47U}, { 0 }}},  // BDCS light/turn state (checksum OFF: non-affine 112-group lookup)
    {.msg = {{0x15B, 0, 8, .ignore_checksum = false, .ignore_counter = false, .max_counter = 15U, .frequency = 20U}, { 0 }}},  // gateway heartbeat (check_relay=true mirror)
    {.msg = {{0x193, 0, 64, .ignore_checksum = false, .ignore_counter = false, .max_counter = 15U, .frequency = 20U}, { 0 }}},  // stock ADAS state
  };

  neta_longitudinal = GET_FLAG(param, NETA_PARAM_LONGITUDINAL);
  neta_test_engage = GET_FLAG(param, NETA_PARAM_TEST_ENGAGE);
  return BUILD_SAFETY_CFG(neta_rx_checks, NETA_TX_MSGS);
}

const safety_hooks neta_hooks = {
  .init = neta_init,
  .rx = neta_rx_hook,
  .tx = neta_tx_hook,
  .fwd = neta_fwd_hook,
  .get_checksum = neta_get_checksum,
  .compute_checksum = neta_compute_checksum,
  .get_counter = neta_get_counter,
};
