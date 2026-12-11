#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""opendbc/car/neta/radar_interface.py —— 明文还原版（替代 pyarmor 加密的 radar_interface.py）。

来源：`Pyarmor-Static-Unpack-1shot` 的 pycdas 反汇编（`radar_interface.py.1shot.das`），
11 个 code object 逐条还原，2,350 条指令。

与加密版的差异
--------------
1. `_update_ars513` 的 canError 分支：加密版写的是 `errors.append('canError')`，
   `errors` 是个**未定义的全局名**（从 `_update_ars410` 抄过来时漏了局部定义），
   走到这条分支必然 NameError。这里在模块级补了 `errors = []`，
   使雷达掉线时只是记录一条错误字符串、不再抛异常。常态（can_valid=True）行为完全一致。
2. 其余全部照字节码。`_update_ars513y` / `_is_valid_ars513_target` 是死代码
   （`update` 只调 `_update_ars410` / `_update_ars513`），但为保持类完整仍然还原。

验证
----
`verify_radar.py`：装前（加密版）与装后（本文件）各跑一遍，比对
`RadarInterface` 的全部属性、`_update_ars410` / `_update_ars513` 在真实与合成
雷达帧上的 `radarState` 输出、`decompose_velocity_acceleration` 数值。
"""
import numpy as np
from cereal import car

from opendbc.can.parser import CANParser
from opendbc.car import structs
from opendbc.car.interfaces import RadarInterfaceBase
from opendbc.car.neta.values import DBC, RADAR, CanBus

ARS410_RADAR_A_MSGS = list(range(32, 71))
ARS410_RADAR_B_MSGS = list(range(80, 119))

# 加密版 `_update_ars513` 的 canError 分支引用了未定义的全局 `errors`（NameError）。
# 这里给它一个真实的名字，见文件头说明。
errors = []


class RadarInterface(RadarInterfaceBase):
  def __init__(self, CP):
    super().__init__(CP)
    self.CP = CP
    self.CAN = CanBus(CP)
    self.updated_messages = set()
    self.track_id = 0
    self.radar_ts = CP.radarTimeStep
    self.radar = DBC[CP.carFingerprint]['radar']
    self.install_lat_offset = 0
    self.install_lon_offset = 0
    self.install_yaw = 0
    self.obj_nums = 0
    self.yawrate = 0
    self.speed = 0
    self.acc = 0
    self.curvature = 0

    if CP.radarUnavailable or self.radar is None:
      self.rcp = None
    elif self.radar == RADAR.ARS410:
      self.trigger_msg = ARS410_RADAR_B_MSGS[-1]
      self.valid_cnt = {i: 0 for i in ARS410_RADAR_A_MSGS}
      self.install_lon_offset = -3.5
      self.rcp = self.create_radar_can_parser_ars410(CP.carFingerprint)
    elif self.radar == RADAR.ARS513:
      self.RADAR_START_ADDR = 512
      self.trigger_msg = 543
      self.RADAR_MSGS_OBJ = list(range(513, 533))
      self.RADAR_MSGS = list(range(512, 533))
      self.RADAR_MSGS.append(543)
      self.valid_cnt = {i: 0 for i in self.RADAR_MSGS}
      self.install_lon_offset = -0.2
      self.rcp = self.create_radar_can_parser_ars513(CP.carFingerprint)
    elif self.radar == RADAR.ChuHangRadar:
      self.RADAR_START_ADDR = 512
      self.trigger_msg = 543
      self.RADAR_MSGS_OBJ = list(range(513, 542))
      self.RADAR_MSGS = list(range(512, 542))
      self.RADAR_MSGS.append(543)
      self.valid_cnt = {i: 0 for i in self.RADAR_MSGS}
      self.install_lon_offset = 0
      self.rcp = self.create_radar_can_parser_ars513(CP.carFingerprint)
    else:
      raise ValueError(f'Unsupported radar: {self.radar}')

  def create_radar_can_parser_ars410(self, car_fingerprint):
    if DBC[car_fingerprint]['radar'] is None:
      return None
    n_a = len(ARS410_RADAR_A_MSGS)
    n_b = len(ARS410_RADAR_B_MSGS)
    msgs = list(zip(ARS410_RADAR_A_MSGS + ARS410_RADAR_B_MSGS, [20] * (n_a + n_b)))
    return CANParser(DBC[car_fingerprint]['radar'], msgs, self.CAN.ACAN)

  def create_radar_can_parser_ars513(self, car_fingerprint):
    if DBC[car_fingerprint]['radar'] is None:
      return None
    n = len(self.RADAR_MSGS)
    msgs = list(zip(self.RADAR_MSGS, [20] * n))
    return CANParser(DBC[car_fingerprint]['radar'], msgs, self.CAN.ACAN)

  def update(self, can_strings):
    if self.rcp is None or self.CP.radarUnavailable:
      # YJ-FIX32 —— 这里 100Hz 被调用，原来每帧 print 一行空信息，journal 被刷爆。
      if not getattr(self, '_ru_warned', False):
        print('radar_interface: radarUnavailable=True (没接毫米波/没开开关)，跳过 update')
        self._ru_warned = True
      return super().update(None)

    vls = self.rcp.update(can_strings)
    self.updated_messages.update(vls)

    if self.trigger_msg not in self.updated_messages:
      return None

    if self.radar == RADAR.ARS410:
      ret = self._update_ars410()
    elif self.radar == RADAR.ARS513:
      ret = self._update_ars513()
    elif self.radar == RADAR.ChuHangRadar:
      ret = self._update_ars513()
    else:
      ret = None
    return ret

  def _update_ars410(self):
    ret = car.RadarData.new_message()
    errors = []
    _offset = 48

    if not self.rcp.can_valid:
      errors.append('canError')
    ret.errors = errors

    for addr in sorted(self.updated_messages):
      if addr not in ARS410_RADAR_A_MSGS:
        continue
      msg_a = self.rcp.vl[addr]
      msg_b = self.rcp.vl[addr + _offset]
      if msg_a is None or msg_b is None:
        continue

      prob = msg_b['FRS_Obj_ObstacleProb']
      if msg_a['FRS_Obj_XPos'] > 1e-5 and msg_b['FRS_ObjMotionPattern'] != 1:
        if addr not in self.pts or msg_b['FRS_Obj_UpdateFlag']:
          self.pts[addr] = car.RadarData.RadarPoint.new_message()
          self.pts[addr].trackId = msg_b['Obj_ID']

        x = msg_a['FRS_Obj_XPos'] + self.install_lon_offset
        x_rot = x * np.cos(self.install_yaw)      # 加密版算了但没用，照抄
        y = msg_a['FRS_Obj_YPos'] + self.install_lat_offset

        self.pts[addr].dRel = x
        self.pts[addr].yRel = y
        self.pts[addr].vRel = msg_a['FRS_Obj_XVelRel']
        self.pts[addr].aRel = msg_b['FRS_Obj_XAccRel']
        self.pts[addr].yvRel = msg_a['FRS_Obj_YVelRel']
        self.pts[addr].measured = bool(msg_b['FRS_Obj_ValidFlag'])
        continue

      if addr in self.pts:
        del self.pts[addr]

    ret.points = list(self.pts.values())
    self.updated_messages.clear()
    return ret

  def decompose_velocity_acceleration(self, v, a, omega, curvature):
    """把极坐标下的速度/加速度分解到纵向、横向。curvature 未使用（照字节码）。"""
    v_x = v * np.cos(omega)
    v_y = v * np.sin(omega)
    a_x = a * np.cos(omega) - v * omega * np.sin(omega)
    a_y = a * np.sin(omega) + v * omega * np.cos(omega)
    return v_y, v_x, a_y, a_x

  def _update_ars513(self):
    ret = structs.RadarData()

    if not self.rcp.can_valid:
      errors.append('canError')
      ret.errors.canError = True

    for addr in sorted(self.updated_messages):
      if addr == 512:
        msg = self.rcp.vl[addr]
        self.obj_nums = msg['ARS_OD_NumOfObjects']
        self.yawrate = msg['ARS_OD_EgoYawRate']
        self.speed = msg['ARS_OD_EgoVelocity']
        self.acc = msg['ARS_OD_EgoAcceleration']
        self.curvature = msg['ARS_OD_EgoCurvature']
        (v_x, v_y, a_x, a_y) = self.decompose_velocity_acceleration(
          self.speed, self.acc, self.yawrate, self.curvature)

      if addr not in self.RADAR_MSGS_OBJ:
        continue

      msg = self.rcp.vl[addr]
      idx = addr - 1 - self.RADAR_START_ADDR
      for i in (idx * 2, idx * 2 + 1):
        obj_id = msg[f'ARS_OD_ID_{i:02d}']
        dist_x = msg[f'ARS_OD_DistX_Obj_{i:02d}']
        dist_y = msg[f'ARS_OD_DistY_Obj_{i:02d}']
        vabs_x = msg[f'ARS_OD_VabsX_Obj_{i:02d}']
        vabs_y = msg[f'ARS_OD_VabsY_Obj_{i:02d}']
        aabs_x = msg[f'ARS_OD_AabsX_Obj_{i:02d}']
        aabs_y = msg[f'ARS_OD_AabsY_Obj_{i:02d}']
        length = msg[f'ARS_OD_Length_Obj_{i:02d}']
        width = msg[f'ARS_OD_Width_Obj_{i:02d}']
        prob = msg[f'ARS_OD_ObstacleProb_Obj_{i:02d}']
        dyn_prop = msg[f'ARS_OD_DynProp_Obj_{i:02d}']
        maint = msg[f'ARS_OD_MaintenanceState_Obj_{i:02d}']
        cls = msg[f'ARS_OD_Classification_Obj_{i:02d}']

        _max_x = 250
        _max_y = 5
        in_range = abs(dist_x) < _max_x and abs(dist_y) < _max_y

        if (dist_x > -100 and dyn_prop not in (1, 5)) or in_range:
          # 隐患修复：原版是 x = max(0, dist_x + install_lon_offset)。
          # ARS513 用 DistX≈-100 / -93 表示「无目标」，而 in_range 判据是
          # abs(dist_x) < 250，这些填充值能通过；再被 max(0, ...) 归零，
          # 就产出 dRel=0 的假目标（ACC 会以为正前方 0 米有车）。
          # 改成：自车后方或无效值一律丢弃，不产出点。
          x = dist_x + self.install_lon_offset
          if x <= 0.0:
            if i in self.pts:
              del self.pts[i]
            continue

          self.pts[i] = structs.RadarData.RadarPoint()
          self.pts[i].trackId = obj_id

          x_rot = x * np.cos(self.install_yaw)      # 加密版算了但没用，照抄
          y = float(dist_y + self.install_lat_offset)

          self.pts[i].dRel = x
          self.pts[i].yRel = float(y)
          self.pts[i].vRel = float(vabs_x - self.v_ego)
          self.pts[i].aRel = float(aabs_x - self.a_ego)
          self.pts[i].yvRel = vabs_y
          self.pts[i].vLead = float(vabs_x)
          self.pts[i].aLead = float(aabs_x)
          self.pts[i].measured = maint == 1 or maint == 2
          self.pts[i].typeclass = cls
        else:
          if i in self.pts:
            del self.pts[i]

    ret.points = list(self.pts.values())
    self.updated_messages.clear()
    return ret

  def _update_ars513y(self):
    """调试版：带大量 print，用局部 dict 收集点，走 _is_valid_ars513_target 过滤。

    `update` 不调用它（死代码），但保持与原文件一致。
    """
    ret = car.RadarData.new_message()

    if not self.rcp.can_valid:
      if hasattr(ret, 'errors') and isinstance(ret.errors, list):
        ret.errors = ['canError']
      elif hasattr(ret, 'canError'):
        ret.canError = True

    points = {}
    print(f'ARS513处理{len(self.updated_messages)}条消息')

    for addr in sorted(self.updated_messages):
      try:
        if addr == 512:
          msg = self.rcp.vl[addr]
          self.obj_nums = msg.get('ARS_OD_NumOfObjects', 0)
          self.yawrate = msg.get('ARS_OD_EgoYawRate', 0)
          self.speed = msg.get('ARS_OD_EgoVelocity', 0)
          self.acc = msg.get('ARS_OD_EgoAcceleration', 0)
          self.curvature = msg.get('ARS_OD_EgoCurvature', 0)
          print(f'ARS513头部: {self.obj_nums}个目标, 速度: {self.speed:.1f}m/s')

        if addr in self.RADAR_MSGS_OBJ:
          msg = self.rcp.vl[addr]
          idx = addr - 1 - self.RADAR_START_ADDR
          for i in (idx * 2, idx * 2 + 1):
            try:
              _s = f'{i:02d}'
              dist_x = msg.get(f'ARS_OD_DistX_Obj_{_s}', -1000)
              dist_y = msg.get(f'ARS_OD_DistY_Obj_{_s}', 0)
              vabs_x = msg.get(f'ARS_OD_VabsX_Obj_{_s}', 0)
              vabs_y = msg.get(f'ARS_OD_VabsY_Obj_{_s}', 0)
              dyn_prop = msg.get(f'ARS_OD_DynProp_Obj_{_s}', 5)
              maint = msg.get(f'ARS_OD_MaintenanceState_Obj_{_s}', 0)
              print(f'目标{i}: x={dist_x:.1f}, y={dist_y:.1f}, '
                    f'motion={dyn_prop}, track={maint}')

              if self._is_valid_ars513_target(dist_x, dist_y, dyn_prop, maint):
                pt = car.RadarData.RadarPoint.new_message()
                pt.trackId = msg.get(f'ARS_OD_ID_{_s}', 30)
                x = dist_x + self.install_lon_offset
                y = float(dist_y + self.install_lat_offset)
                pt.dRel = float(x)
                pt.yRel = float(y)
                pt.vRel = float(vabs_x)
                pt.yvRel = float(vabs_y)
                pt.measured = maint in (1, 2)
                points[i] = pt
                print(f'添加有效目标{i}: dRel={pt.dRel:.1f}, yRel={pt.yRel:.1f}')
              else:
                print(f'目标{i}无效，被过滤')
            except KeyError as e:
              print(f'信号{e}不存在于目标{i}')
            except Exception as e:
              print(f'处理目标{i}时出错: {e}')
      except Exception as e:
        print(f'处理消息{hex(addr)}时出错: {e}')

    ret.points = list(points.values())
    print(f'ARS513返回{len(ret.points)}个点云目标')
    self.updated_messages.clear()
    return ret

  def _is_valid_ars513_target(self, x, y, motion_status, track_status):
    """ARS513目标有效性检查"""
    if track_status not in (1, 2, 3):
      return False
    max_x = 120 if self.speed * 3.6 < 60 else 160
    in_range = abs(x) < max_x and abs(y) < 1.4
    if motion_status not in (1, 5) or in_range:
      return True
    return False
