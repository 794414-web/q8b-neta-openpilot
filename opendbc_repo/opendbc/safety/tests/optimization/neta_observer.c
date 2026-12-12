/* Offline characterization fixture; NEVER link this into firmware.
 * The production NETA header is included unchanged. Only its two helper call
 * names are rebound to observers, which call the real helpers and return their
 * exact bool results. No checks/limits/state updates are removed or replaced.
 * tests also exercise the independently rebuilt, UNINSTRUMENTED libsafety.so.
 */
#include <stdbool.h>
#include "fake_stm.h"
#include "can.h"
#include "faults.h"
#include "safety_declarations.h"

static bool observed_angle(int angle, bool enabled, AngleSteeringLimits limits);
static bool observed_accel(int accel, LongitudinalLimits limits);
#define steer_angle_cmd_checks observed_angle
#define longitudinal_accel_checks observed_accel
#include "../../safety/safety_neta.h"
#undef steer_angle_cmd_checks
#undef longitudinal_accel_checks

#include "safety.h"
#include "drivers/can_common.h"
#include "../libsafety/safety_helpers.h"

static unsigned int angle_calls;
static unsigned int accel_calls;
static bool angle_violation;
static bool accel_violation;

static bool observed_angle(int angle, bool enabled, AngleSteeringLimits limits) {
  angle_calls++;
  angle_violation = steer_angle_cmd_checks(angle, enabled, limits);
  return angle_violation;
}

static bool observed_accel(int accel, LongitudinalLimits limits) {
  accel_calls++;
  accel_violation = longitudinal_accel_checks(accel, limits);
  return accel_violation;
}

void characterization_reset_observers(void) {
  angle_calls = 0U;
  accel_calls = 0U;
  angle_violation = false;
  accel_violation = false;
}
unsigned int characterization_angle_calls(void) { return angle_calls; }
unsigned int characterization_accel_calls(void) { return accel_calls; }
bool characterization_angle_violation(void) { return angle_violation; }
bool characterization_accel_violation(void) { return accel_violation; }
int characterization_rx_checks_len(void) { return current_safety_config.rx_checks_len; }
int characterization_tx_msgs_len(void) { return current_safety_config.tx_msgs_len; }
bool characterization_canfd(void) {
#ifdef CANFD
  return true;
#else
  return false;
#endif
}
