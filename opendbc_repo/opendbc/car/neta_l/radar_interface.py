import numpy as np

from opendbc.car import Bus, structs
from opendbc.car.neta_l.values import DBC, RADAR
from opendbc.can import CANParser

ARS410_RADAR_A_MSGS = [32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55]
ARS410_RADAR_B_MSGS = [80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103]

RADAR_MSGS = [0x201, 0x202, 0x203, 0x204, 0x205, 0x206, 0x207, 0x208, 0x209, 0x20A,
              0x20B, 0x20C, 0x20D, 0x20E, 0x20F, 0x210, 0x211, 0x212, 0x213, 0x214,
              0x215, 0x216, 0x217, 0x218, 0x219, 0x21A, 0x21B, 0x21C, 0x21D, 0x21E]


class RadarInterfaceBase:
  pass


class RadarInterface(RadarInterfaceBase):
  def __init__(self, CP):
    self.CP = CP
    self.radar = RADAR.ARS513
    self.trigger_msg = 0x200
    self.updated_messages = set()
    self.rcp = None
    self.points = []
    self.pts = {}
    self.obj_nums = 0
    self.yawrate = 0.0
    self.speed = 0.0
    self.acc = 0.0
    self.curvature = 0.0
    self.v_ego = 0.0
    self.a_ego = 0.0
    self.install_lon_offset = 0.0
    self.install_lat_offset = 0.0
    self.install_yaw = 0.0
    self.RADAR_MSGS_OBJ = set(RADAR_MSGS)
    self.RADAR_START_ADDR = 0x200

    try:
      self.rcp = self.create_radar_can_parser_ars513(CP.carFingerprint)
    except Exception:
      self.rcp = None

  def create_radar_can_parser_ars513(self, car_fingerprint):
    if DBC[car_fingerprint][Bus.radar] is None:
      return None
    msgs = list(zip(RADAR_MSGS, [20] * len(RADAR_MSGS)))
    msgs.insert(0, ('ARS_OD_Header', 20))
    return CANParser(DBC[car_fingerprint][Bus.radar], msgs, 1)

  def create_radar_can_parser_ars410(self, car_fingerprint):
    if DBC[car_fingerprint][Bus.radar] is None:
      return None
    msgs = list(zip(ARS410_RADAR_A_MSGS, [20] * len(ARS410_RADAR_A_MSGS)))
    return CANParser(DBC[car_fingerprint][Bus.radar], msgs, 1)

  def decompose_velocity_acceleration(self, v, a, omega, curvature):
    theta = omega
    c = np.cos(theta)
    s = np.sin(theta)
    return (v * s, v * c, v * c * omega + a * s, -v * s * omega + a * c)

  def _is_valid_ars513_target(self, x, y, motion_status, track_status):
    if track_status not in (1, 2, 3):
      return False
    limit = 120 if (self.speed * 3.6) < 60 else 160
    in_box = (abs(x) < limit) and (abs(y) < 1.4)
    if motion_status not in (1, 5) or in_box:
      return True
    return False

  def update(self, can_strings):
    if self.rcp is None:
      return None
    self.rcp.update(can_strings)
    self.updated_messages = self.rcp.updated_messages if hasattr(self.rcp, 'updated_messages') else set()
    if self.updated_messages and self.trigger_msg in self.updated_messages:
      return self._update_ars513()
    return None

  def _update_ars410(self):
    return None

  def _update_ars513(self):
    """Translated from 2088-byte bytecode."""
    rd = structs.RadarData()

    if not self.rcp.can_valid:
        rd.errors.append('canError')

    for msg_addr in sorted(self.updated_messages):
        vl = self.rcp.vl[msg_addr]

        # ---- header frame: ego motion + object count ----
        if msg_addr == self.RADAR_START_ADDR:
            self.obj_nums = vl['ARS_OD_NumOfObjects']
            self.yawrate = vl['ARS_OD_EgoYawRate']
            self.speed = vl['ARS_OD_EgoVelocity']
            self.acc = vl['ARS_OD_EgoAcceleration']
            self.curvature = vl['ARS_OD_EgoCurvature']
            # bytecode 398-526: the 4-tuple from decompose is unpacked into
            # _v20.._v23 and then NEVER read again — it is dead code.
            # self.v_ego / self.a_ego are set elsewhere (RadarInterface.__init__
            # from CarParams), so we must not overwrite them here.
            _ = self.decompose_velocity_acceleration(
                self.speed, self.acc, self.yawrate, self.curvature)
            continue

        # ---- object frames ----
        if msg_addr not in self.RADAR_MSGS_OBJ:
            continue

        base = msg_addr - 1 - self.RADAR_START_ADDR
        for obj_idx in (base * 2, base * 2 + 1):
            sfx = '%02d' % obj_idx
            try:
                track = vl['ARS_OD_ID_' + sfx]
                x = vl['ARS_OD_DistX_Obj_' + sfx]
                y = vl['ARS_OD_DistY_Obj_' + sfx]
                vx = vl['ARS_OD_VabsX_Obj_' + sfx]
                vy = vl['ARS_OD_VabsY_Obj_' + sfx]
                ax = vl['ARS_OD_AabsX_Obj_' + sfx]
                dyn = vl['ARS_OD_DynProp_Obj_' + sfx]
                maint = vl['ARS_OD_MaintenanceState_Obj_' + sfx]
                cls = vl['ARS_OD_Classification_Obj_' + sfx]
            except KeyError:
                if obj_idx in self.pts:
                    del self.pts[obj_idx]
                continue

            in_box = (abs(x) < 250) and (abs(y) < 5)
            accept = (x > -100 and dyn not in (1, 5)) or in_box

            if not accept:
                if obj_idx in self.pts:
                    del self.pts[obj_idx]
                continue

            self.pts[obj_idx] = structs.RadarData.RadarPoint.new_message()
            pt = self.pts[obj_idx]

            pt.trackId = track

            d_rel = max(0, x + self.install_lon_offset)
            cos_yaw = np.cos(self.install_yaw)
            y_rel = float(y + self.install_lat_offset)

            pt.dRel = float(d_rel * cos_yaw)
            pt.yRel = float(y_rel)
            pt.vRel = float(vx - self.v_ego)
            pt.aRel = float(ax - self.a_ego)
            pt.yvRel = float(vy)
            pt.vLead = float(vx)
            pt.aLead = float(ax)
            pt.measured = (maint == 1 or maint == 2)
            pt.typeclass = cls

    rd.points = list(self.pts.values())
    self.updated_messages.clear()
    return rd


  def _update_ars513y(self):
    """Translated from 2254-byte bytecode — debug variant.

    Identical point logic to _update_ars513, with Chinese diagnostic prints
    around it (co_consts: 'ARS513头部', '个目标, 速度', '添加有效目标',
    '无效，被过滤', '处理目标时出错', 'ARS513返回', '个点云目标').
    """
    rd = structs.RadarData()

    if not self.rcp.can_valid:
        rd.errors.append('canError')

    print('ARS513头部: %d 个目标, 速度: %.1f m/s' % (self.obj_nums, self.v_ego))

    for msg_addr in sorted(self.updated_messages):
        vl = self.rcp.vl[msg_addr]

        if msg_addr == self.RADAR_START_ADDR:
            self.obj_nums = vl['ARS_OD_NumOfObjects']
            self.yawrate = vl['ARS_OD_EgoYawRate']
            self.speed = vl['ARS_OD_EgoVelocity']
            self.acc = vl['ARS_OD_EgoAcceleration']
            self.curvature = vl['ARS_OD_EgoCurvature']
            # bytecode 398-526: the 4-tuple from decompose is unpacked into
            # _v20.._v23 and then NEVER read again — it is dead code.
            # self.v_ego / self.a_ego are set elsewhere (RadarInterface.__init__
            # from CarParams), so we must not overwrite them here.
            _ = self.decompose_velocity_acceleration(
                self.speed, self.acc, self.yawrate, self.curvature)
            continue

        if msg_addr not in self.RADAR_MSGS_OBJ:
            continue

        base = msg_addr - 1 - self.RADAR_START_ADDR
        for obj_idx in (base * 2, base * 2 + 1):
            sfx = '%02d' % obj_idx
            try:
                track = vl['ARS_OD_ID_' + sfx]
                x = vl['ARS_OD_DistX_Obj_' + sfx]
                y = vl['ARS_OD_DistY_Obj_' + sfx]
                vx = vl['ARS_OD_VabsX_Obj_' + sfx]
                vy = vl['ARS_OD_VabsY_Obj_' + sfx]
                ax = vl['ARS_OD_AabsX_Obj_' + sfx]
                dyn = vl['ARS_OD_DynProp_Obj_' + sfx]
                maint = vl['ARS_OD_MaintenanceState_Obj_' + sfx]
                cls = vl['ARS_OD_Classification_Obj_' + sfx]
            except KeyError:
                if obj_idx in self.pts:
                    del self.pts[obj_idx]
                continue

            in_box = (abs(x) < 250) and (abs(y) < 5)
            accept = (x > -100 and dyn not in (1, 5)) or in_box

            if not accept:
                print('目标%d: x=%.2f, y=%.2f, motion=%s, track=%s 无效，被过滤'
                      % (obj_idx, x, y, dyn, maint))
                if obj_idx in self.pts:
                    del self.pts[obj_idx]
                continue

            self.pts[obj_idx] = structs.RadarData.RadarPoint.new_message()
            pt = self.pts[obj_idx]
            pt.trackId = track
            d_rel = max(0, x + self.install_lon_offset)
            cos_yaw = np.cos(self.install_yaw)
            y_rel = float(y + self.install_lat_offset)
            pt.dRel = float(d_rel * cos_yaw)
            pt.yRel = float(y_rel)
            pt.vRel = float(vx - self.v_ego)
            pt.aRel = float(ax - self.a_ego)
            pt.yvRel = float(vy)
            pt.vLead = float(vx)
            pt.aLead = float(ax)
            pt.measured = (maint == 1 or maint == 2)
            pt.typeclass = cls
            print('添加有效目标: dRel=%.2f, yRel=%.2f' % (pt.dRel, pt.yRel))

    rd.points = list(self.pts.values())
    self.updated_messages.clear()
    print('ARS513返回 %d 个点云目标' % len(rd.points))
    return rd
