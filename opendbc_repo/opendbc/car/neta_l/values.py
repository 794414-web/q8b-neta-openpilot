from dataclasses import dataclass, field
from enum import IntFlag

from opendbc.car import AngleSteeringLimits, Bus, CanBusBase, CarSpecs, DbcDict, PlatformConfig, Platforms
from opendbc.car.structs import CarParams
from opendbc.car.docs_definitions import CarDocs, CarHarness, CarParts

HUD_MULTIPLIER = 0.718


class CruiseButtons:
  RESUME = 5
  ACCEL = 4
  DECEL = 3
  CANCEL = 2
  SET = 1


class RADAR:
  ARS410 = 'ars410_radar'
  ARS513 = 'ars513_radar'
  ChuHangRadar = 'ars513ch_radar'


class CarControllerParams:
  STEER_STEP = 1
  ACC_CONTROL_STEP = 1
  STEER_MAX = 300
  STEER_DRIVER_MULTIPLIER = 3
  STEER_DRIVER_FACTOR = 1
  STEER_TIME_MAX = 360
  STEER_TIME_ALERT = 350
  STEER_TIME_STUCK_TORQUE = 1.9
  ACC_limit_scale = 1.0
  ACCEL_MAX = 3.0
  ACCEL_MIN = -3.5
  MAX_STEER_ANGLE = 360
  ANGLE_LIMITS: AngleSteeringLimits = AngleSteeringLimits(
    STEER_ANGLE_MAX=450,
    ANGLE_RATE_LIMIT_UP=([0.0, 5.0, 25.0], [2.5, 1.5, 0.2]),
    ANGLE_RATE_LIMIT_DOWN=([0.0, 5.0, 25.0], [5.0, 2.0, 0.3]),
  )


class BydFlags(IntFlag):
  GEN1 = 1


@dataclass
class NetaPlatformConfig(PlatformConfig):
  dbc_dict: DbcDict = field(default_factory=lambda: {
    Bus.pt: 'neta_s_canfd',
    Bus.radar: 'ars513_radar',
  })


@dataclass(frozen=True)
class NetaCarSpecs(CarSpecs):
  centerToFrontRatio: float = 0.45
  steerRatio: float = 15.6


class CanBus(CanBusBase):
  """Neta L bus layout (from the decrypted CanBus properties):
       ECAN = pt = 0 + offset
       ACAN = alt = 1 + offset
       CAM  = cam = 2 + offset
  """

  def __init__(self, CP, fingerprint=None) -> None:
    super().__init__(CP, fingerprint)
    self._e = 0 + self.offset
    self._a = 1 + self.offset
    self._cam = 2 + self.offset

  @property
  def pt(self):
    return self._e

  @property
  def alt(self):
    return self._a

  @property
  def cam(self):
    return self._cam

  @property
  def ECAN(self):
    return self._e

  @property
  def ACAN(self):
    return self._a

  @property
  def CAM(self):
    return self._cam


class CAR(Platforms):
  NETA_L_ARS513 = NetaPlatformConfig(
    [CarDocs("Neta L ARS513", "community port; experimental")],
    NetaCarSpecs(mass=2100.0, wheelbase=2.81),
  )
  NETA_L_CH = NetaPlatformConfig(
    [CarDocs("Neta L CH", "community port; experimental")],
    NetaCarSpecs(mass=2100.0, wheelbase=2.81),
  )
  NETA_L_VISION = NetaPlatformConfig(
    [CarDocs("Neta L VISION", "community port; experimental")],
    NetaCarSpecs(mass=2100.0, wheelbase=2.81),
  )


NETA_CARS = {CAR.NETA_L_ARS513, CAR.NETA_L_CH, CAR.NETA_L_VISION}
CANFD_CAR = {CAR.NETA_L_ARS513, CAR.NETA_L_CH, CAR.NETA_L_VISION}

DBC = CAR.create_dbc_map()
