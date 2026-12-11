from opendbc.car import get_safety_config, structs
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.neta_l.carcontroller import CarController
from opendbc.car.neta_l.carstate import CarState
from opendbc.car.neta_l.values import CAR

STD_CARGO_KG = 136.0


class CarInterface(CarInterfaceBase):
  CarState = CarState
  CarController = CarController

  @staticmethod
  def _get_params(ret, candidate, fingerprint, car_fw, experimental_long, is_release, docs):
    ret.brand = 'neta'
    ret.radarUnavailable = True

    # ---- 安全模型: 商家版固件里 neta_hooks 注册在 mode 28 ----
    # 依据: 反汇编车上真实 panda_h7.elf 的 safety_hook_registry 表。
    # 注意 capnp 里 neta@35 只是标签，panda 按整数 mode 查表。
    ret.safetyConfigs = [get_safety_config(structs.CarParams.SafetyModel.neta)]

    ret.enableBsm = False
    ret.transmissionType = structs.CarParams.TransmissionType.manual
    ret.networkLocation = structs.CarParams.NetworkLocation.fwdCamera

    # ---- 横向 ----
    ret.steerActuatorDelay = 0.1
    ret.steerLimitTimer = 0.4
    ret.steerRatio = 15.6
    ret.steerControlType = structs.CarParams.SteerControlType.angle

    # ---- 纵向 ----
    ret.alphaLongitudinalAvailable = True
    ret.openpilotLongitudinalControl = True
    ret.minEnableSpeed = 1.0
    ret.pcmCruise = False
    ret.startingState = True
    ret.startAccel = 0.03
    ret.stopAccel = -0.55
    ret.vEgoStarting = 0.5
    ret.vEgoStopping = 0.2
    ret.stoppingDecelRate = 0.8
    ret.autoResumeSng = True
    # kpV/kiV are List(Float32) in car.capnp (LongitudinalPIDTuning), not scalars
    ret.longitudinalTuning.kpBP = [0.]
    ret.longitudinalTuning.kpV = [1.0]
    ret.longitudinalTuning.kiBP = [0.]
    ret.longitudinalTuning.kiV = [0.2]
    ret.longitudinalTuning.kf = 0.0

    if candidate in (CAR.NETA_L_ARS513, CAR.NETA_L_CH):
      ret.mass = 2070.0
      ret.wheelbase = 2.81
      ret.centerToFront = 15.84

    return ret
