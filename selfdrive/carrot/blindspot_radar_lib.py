#!/usr/bin/env python3
"""
雷达点目标盲区识别模块

数据获取方式参考 selfdrive/controls/lib/radar_speed_lib.py，
数据源同样是 liveTracks.points (Car.RadarData.RadarPoint, 由 card 进程发布)。

核心思路
--------
在车身左右两侧各划一个横向窗口，把窗口内的点按运动状态分成两类分别判定：
  - 静止点(|vLead| < stationary_speed)：成排 -> 护栏/隔离带
  - 运动点                          ：成排 -> 连续车辆/障碍物

"成排"判据（同时满足）：
  1. 点数 >= min_points
  2. 纵向跨度(dRel 极差) >= min_span
  3. 纵向分箱后连续占用的 bin 数 >= min_continuous_bins

任一类成排，即判定该侧盲区有连续障碍物。

坐标约定（与 opendbc 各品牌 radar_interface 一致）
--------------------------------------------------
  dRel  : 纵向距离(m)，车头前方为正
  yRel  : 横向距离(m)，左侧为正，右侧为负
  vRel  : 相对速度(m/s)
  vLead : 目标绝对速度(m/s)

输出（不改动任何现有文件）
--------------------------
通过 UDP 回环发给 amap_navi（其监听 4211 端口），报文伪装成现有雷达设备：
  {"resp":"blindspot","device":"lidar","detect_side":3,
   "lidar_lblind":bool,"lidar_rblind":bool,...}
amap_navi 会将其并入 carrotMan/amapNavi 的 bit0(1)，
最终由 desire_helper 的 is_car_blind 参与变道阻挡。

关于 typeclass
--------------
当前 RadarPoint 没有 typeclass 字段，本模块用 getattr(pt, 'typeclass', None)
安全读取：字段不存在时不参与过滤，逻辑与现在完全一致。
后期在 RadarPoint 里加入该字段后，只需配置 type_whitelist 即可按目标类型过滤，
无需改动本文件的其它逻辑。

SR 侧前车（srdata/，UDP 8892）
------------------------------
数据获取方式与 srdata/sr_source.py、srdata/sr_data_logger.py 完全一致：
  UDP 0.0.0.0:8892，一行一个 JSON，resp="sr_data"（version=1），
  字段 dynamic_objects[{id,type,x,y,z,length,width,height,heading,...}]
判定方式（与雷达点不同，这里不再要求"成排"）：
  1. 只有车辆类目标参与（默认 type 4/5/6/7/9，见 SR_VEHICLE_TYPES）
  2. 目标的矩形 (长/宽) 与左右横向窗口做重叠判定，命中即该侧侧前车盲区
  3. x 由 SR 传感器原点换算到车头：dRel = x - sr_front_offset(3.7m)
  4. 超过 sr_timeout 没有新帧 -> SR 通道作废，行为回落到纯雷达点判定
  5. UI「融合」页的两个距离（SRLidarLatDist / SRLidarLongDist）每秒同步一次，
     设为 0 = 关闭 SR 侧前车判定（窗口退化为空）
SR 数据源不可用时，本模块行为与改动前完全一致（只是多绑一个 UDP 端口）。
"""

import argparse
import json
import os
import socket
import threading
import time

import cereal.messaging as messaging

try:
    from openpilot.common.params import Params
except ImportError:      # 纯本地自测时没有编译好的 params_pyx
    Params = None

BROADCAST_PORT = 4210   # openpilot 广播端口（放在报文 port 字段里）
LISTEN_PORT = 4211      # openpilot 接收端口（上报目标）

SR_PORT = 8892          # SR(ICS SOME/IP) 数据帧端口，见 srdata/sr_data_logger.py
SR_FRONT_OFFSET = 3.7   # SR 传感器原点 -> 车头距离(m)，见 srdata/sr_control/config.py
# SR 动态目标 type：1=行人 2=两轮(自行车/摩托) 4=三轮/微卡 5=轿车 6=大车 7=公交 9=SUV
# 侧前车只关心能挡变道的四轮目标，行人/两轮默认不算
SR_VEHICLE_TYPES = (4, 5, 6, 7, 9)

# UI「融合」页的两个距离设置（settings.cc），单位刻意用整数：
#   SRLidarLatDist : 横向窗口外边界，单位 0.1m（默认 40 = 4.0m）
#   SRLidarLongDist: 纵向窗口最远距离，单位 1m（默认 25m）
UI_SR_LAT_PARAM = 'SRLidarLatDist'
UI_SR_LONG_PARAM = 'SRLidarLongDist'
UI_SR_LAT_DEFAULT = 40
UI_SR_LONG_DEFAULT = 25

# UI「融合」页的两个独立开关：1=开启(默认) 0=关闭
#   BlindspotRadarEnable : 毫米波点目标成排判定
#   BlindspotSREnable    : 车机 SR 侧前车判定
UI_RADAR_EN_PARAM = 'BlindspotRadarEnable'
UI_SR_EN_PARAM = 'BlindspotSREnable'

# 灵敏预设：放宽阈值，让较远处的稀疏点也能触发（--sensitive）
SENSITIVE_PRESET = {
    'min_points': 3,            # 3 -> 2，稀疏点也能成立
    'min_span': 1.0,            # 2.0 -> 1.0，纵向跨度要求减半
    'bin_size': 2.0,            # 2.0 -> 1.0，密集点更容易连成相邻箱
    'min_continuous_bins': 2,
    'lat_min': 0.9,             # 默认 1.0 -> 0.9，进一步贴近车身
    'lat_max': 4.0,            # 比默认 8.0 再放宽一档
    'long_max': 30.0,           # 60 -> 80，向远处延伸
}


def _param_file_path(key):
  """参数文件路径（与 common/params.py、cfif.py 一致）"""
  return os.path.join(os.path.expanduser("~"), ".comma", "params", "d", key)


def _read_param_file(key):
  """未在 params_keys.h 注册的键：直读参数文件（cfif.py 的 8889 页面写的就是这里）"""
  try:
    with open(_param_file_path(key), "rb") as f:
      return f.read(64).strip() or None
  except Exception:
    return None


class SrSideFrontSource:
    """SR(ICS SOME/IP) 数据源：UDP 收 sr_data 帧，只保留最新一帧。

    获取方式与 srdata/sr_source.py 的 SrUdpReceiver 一致：bind 0.0.0.0:8892，
    收 JSON 文本，只认 resp == "sr_data"，每帧取 dynamic_objects。
    收包线程 daemon 运行，异常绝不退出、也绝不影响雷达主流程。
    """

    def __init__(self, port=SR_PORT, debug=False):
        self.port = port
        self.debug = debug
        self.frames = 0
        self.bad = 0
        self._lock = threading.Lock()
        self._frame = None            # (recv_t(monotonic), objs)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name='sr-udp', daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def latest(self):
        """返回 (recv_t, objs) 或 None；objs 元素为 dict(id/type/x/y/l/w/h)"""
        with self._lock:
            return self._frame

    def _run(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2 * 1024 * 1024)
        except OSError:
            pass
        try:
            sock.bind(('0.0.0.0', self.port))
        except OSError as e:
            print(f"sr side-front: 绑定 UDP {self.port} 失败({e})，SR 通道禁用")
            return
        sock.settimeout(0.3)
        print(f"sr side-front <- udp 0.0.0.0:{self.port} (resp=sr_data)")

        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                time.sleep(0.1)
                continue

            recv_t = time.monotonic()
            try:
                pkt = json.loads(data.decode('utf-8', errors='replace'))
            except ValueError:
                self.bad += 1
                continue
            if not isinstance(pkt, dict) or pkt.get('resp') != 'sr_data':
                continue

            objs = []
            for ob in pkt.get('dynamic_objects') or ():
                if not isinstance(ob, dict):
                    continue
                try:
                    x = float(ob.get('x') or 0.0)
                    y = float(ob.get('y') or 0.0)
                except (TypeError, ValueError):
                    continue
                if x == 0.0 and y == 0.0:      # 空槽/占位项
                    continue
                try:
                    objs.append({
                        'id': ob.get('id'),
                        'type': int(ob.get('type') or 0),
                        'x': x, 'y': y,
                        'l': float(ob.get('length') or 0.0),
                        'w': float(ob.get('width') or 0.0),
                        'h': float(ob.get('heading') or 0.0),
                    })
                except (TypeError, ValueError):
                    continue

            with self._lock:
                self._frame = (recv_t, objs)
            first = self.frames == 0
            self.frames += 1
            if first:
                print(f"sr side-front: 首帧来自 {addr[0]}:{addr[1]}，动态目标 {len(objs)} 个")

        sock.close()


class RadarBlindspot:
    """基于雷达点目标阵列的盲区识别"""

    def __init__(self, debug=False):
        # 只订阅 liveTracks。
        # msgq 每个服务的订阅者上限是 NUM_READERS=15(见 msgq/msgq.h)，一旦超出会
        # "踢掉所有订阅者"，导致全系统 freq_ok 失败并反复刷出 commIssue。
        # carState 的订阅者本就接近上限，绝不能再加一个；本模块需要的绝对速度
        # vLead 已包含在 radar point 内，用不到 carState。
        self.sm = messaging.SubMaster(['liveTracks'])
        self.debug = debug

        # 识别参数
        self.detect_params = {
            # 横向窗口(m)：左侧取 [lat_min, lat_max]，右侧取 [-lat_max, -lat_min]
            # lat_min=1.0：车身半宽约 0.9m，贴近车身的护栏也能纳入
            # lat_max=8.0：约覆盖到第二相邻车道(车道宽3.5m时，本车道中心+2条车道≈7m)
            'lat_min': 1.0,
            'lat_max': 4.0,
            # 纵向窗口(m)：车头前为正
            'long_min': -10.0,
            'long_max': 30.0,

            # “一排”判定
            'min_points': 3,              # 最少点数
            'min_span': 2.0,              # 最小纵向跨度(m)
            'bin_size': 2.0,              # 纵向分箱大小(m)
            'min_continuous_bins': 2,     # 最少连续箱数
            'use_continuous_bins': True,  # 是否启用连续箱判定

            # 速度过滤(m/s)：只保留相对速度 >= 该值的目标，-999 表示不过滤
            # 注意：静止目标 vRel ≈ -v_ego，若要连护栏/隔离带一起算，保持 -999
            'min_vrel': -999.0,

            # 目标类型白名单：None = 不过滤(当前默认)
            # 后期在 RadarPoint 中加入 typeclass 后生效，取值参考 radar_speed_lib:
            #   0=点目标 1=小车 2=卡车 3=行人 4=摩托车 5=自行车 6=宽目标 7=未知
            'type_whitelist': None,

            # 静止目标(护栏)判定阈值(m/s)：|vLead| < 该值视为静止点
            # 静止点成排 -> 护栏；运动点成排 -> 连续车辆，两者都算盲区
            'stationary_speed': 1.0,

            # 释放延时(s)：命中后保持这么久，避免点云抖动造成状态闪断
            'hold_time': 1.5,

            # ---- SR 侧前车（sr_data, 见文件头）----
            'sr_enable': True,
            'sr_timeout': 0.6,                  # 超过这么久无新帧 -> SR 通道作废(s)
            'sr_front_offset': SR_FRONT_OFFSET,  # SR 传感器原点 -> 车头(m)
            'sr_long_min': 0.0,                 # 目标矩形前保险杠后沿阈值(m)
            'sr_long_max': 25.0,                # 侧前车关注最远距离(m)，UI 可调
            'sr_lat_min': 1.0,                  # SR 侧前车横向窗口内边界(m)
            'sr_lat_max': 4.0,                  # SR 侧前车横向窗口外边界(m)，UI 可调
            'sr_types': set(SR_VEHICLE_TYPES),   # 参与判定的 SR 动态目标 type

            # ---- UI「融合」页的两个独立开关 ----
            'radar_enable': True,               # 毫米波点目标成排判定
            'sr_side_enable': True,             # 车机 SR 侧前车判定
        }

        # SR 数据源（由 main() 创建并 start；None = 未启用/绑定失败）
        self.sr = None
        # UI「融合」页参数（由 main() 注入 Params；None = 不读 UI 设置）
        self.params = None
        self._ui_sync_t = 0.0

        self.left_blind = False
        self.right_blind = False
        self.left_kind = None    # 左侧命中的类型: 'guardrail' | 'vehicle' | 'both' | 'sr'
        self.right_kind = None
        self._left_hold = 0.0
        self._right_hold = 0.0

        self.stats = {
            'points_total': 0,
            'type_dist': {},
            'left_points': 0, 'left_span': 0.0, 'left_bins': 0,
            'right_points': 0, 'right_span': 0.0, 'right_bins': 0,
            # SR 侧前车
            'sr_alive': False, 'sr_objs': 0,
            'left_sr': 0, 'right_sr': 0,
            'left_sr_gap': None, 'right_sr_gap': None,
        }

    # ------------------------------------------------------------------
    # 数据获取
    # ------------------------------------------------------------------
    def _get_points(self):
        """获取雷达点云（与 radar_speed_lib 一致）"""
        if self.sm.alive['liveTracks']:
            return self.sm['liveTracks'].points
        return []

    # ------------------------------------------------------------------
    # 单侧检测
    # ------------------------------------------------------------------
    def _is_row(self, ds):
        """判断一组纵向距离是否构成"一排"：返回 (是否成排, 点数, 跨度, 最长连续箱)"""
        p = self.detect_params
        n = len(ds)
        if n < p['min_points']:
            return False, n, 0.0, 0

        span = max(ds) - min(ds)
        # 距离/箱宽单位均为 m。参数由雷达更新线程持有；这里只作本次
        # 调用的局部读取，不跨帧缓存，也不改变空输入/零箱宽的原异常。
        # 保留 min/max 的原顺序，空输入仍在分箱前抛出同一异常。
        long_min, bin_size = p['long_min'], p['bin_size']
        bins = sorted({int((d - long_min) // bin_size) for d in ds})

        # 最长连续箱；整数比较避免每箱再调用一次通用 max。
        best = cur = 1
        for i in range(1, len(bins)):
            cur = cur + 1 if bins[i] == bins[i - 1] + 1 else 1
            if cur > best:
                best = cur

        hit = span >= p['min_span']
        if hit and p['use_continuous_bins']:
            hit = best >= p['min_continuous_bins']
        return hit, n, span, best

    def _detect_side(self, points, side):
        """单侧检测

        把窗口内的点分成两类分别判定"成排"：
          - 静止点(vLead 接近 0)：成排视为护栏/隔离带
          - 运动点              ：成排视为连续车辆/障碍物

        返回 (是否盲区, 类型, 点数, 纵向跨度, 最长连续箱数)
        类型: 'guardrail' | 'vehicle' | 'both' | None
        """
        p = self.detect_params
        if not p['radar_enable']:           # UI 关闭「毫米波盲区判断」
            return False, None, 0, 0.0, 0
        if side == 'left':
            lat_lo, lat_hi = p['lat_min'], p['lat_max']
        else:
            lat_lo, lat_hi = -p['lat_max'], -p['lat_min']

        static_ds, moving_ds = [], []
        for pt in points:
            d = float(getattr(pt, 'dRel', 0.0))
            y = float(getattr(pt, 'yRel', 0.0))
            if not (lat_lo <= y <= lat_hi):
                continue
            if not (p['long_min'] <= d <= p['long_max']):
                continue
            if float(getattr(pt, 'vRel', 0.0)) < p['min_vrel']:
                continue
            # typeclass 过滤：字段不存在(getattr 返回 None)或未配白名单时不过滤
            tc = getattr(pt, 'typeclass', None)
            if tc is not None and p['type_whitelist'] is not None and int(tc) not in p['type_whitelist']:
                continue

            # vLead 为绝对速度, 由各品牌 radar_interface 提供(= vRel + v_ego)
            # 个别品牌未填时为 0, 会被归入静止目标(护栏类), 属可接受退化
            v_lead = float(getattr(pt, 'vLead', 0.0))
            if abs(v_lead) < p['stationary_speed']:
                static_ds.append(d)   # 静止 -> 护栏候选
            else:
                moving_ds.append(d)   # 运动 -> 车辆候选

        hit_g, n_g, span_g, bins_g = self._is_row(static_ds)
        hit_v, n_v, span_v, bins_v = self._is_row(moving_ds)

        if hit_g and hit_v:
            kind = 'both'
        elif hit_g:
            kind = 'guardrail'
        elif hit_v:
            kind = 'vehicle'
        else:
            kind = None

        return kind is not None, kind, n_g + n_v, max(span_g, span_v), max(bins_g, bins_v)

    # ------------------------------------------------------------------
    # SR 侧前车
    # ------------------------------------------------------------------
    def _sr_frame(self, now):
        """取最新 SR 帧；不可用/超时返回 None"""
        p = self.detect_params
        if self.sr is None or not p['sr_enable']:
            self.stats['sr_alive'] = False
            self.stats['sr_objs'] = 0
            return None
        frame = self.sr.latest()
        if frame is None:
            self.stats['sr_alive'] = False
            self.stats['sr_objs'] = 0
            return None
        recv_t, objs = frame
        if (now - recv_t) > p['sr_timeout']:
            self.stats['sr_alive'] = False
            self.stats['sr_objs'] = 0
            return None
        self.stats['sr_alive'] = True
        self.stats['sr_objs'] = len(objs)
        return objs

    def _detect_sr_side(self, objs, side):
        """SR 侧前车检测：目标矩形与横向窗口做重叠判定

        返回 (是否命中, 窗口内目标数, 最近纵向间隙 m)
        与 _detect_side 的区别：SR 给的是带长宽的实体目标，单个目标即有意义，
        因此不再要求"成排"，只要车辆类目标的包围盒压到侧边窗口就算侧前车。
        """
        p = self.detect_params
        if objs is None:
            return False, 0, None
        # UI 关闭「车机SR盲区判断」，或距离设为 0 = 关闭（窗口退化为空）
        if not p['sr_side_enable']:
            return False, 0, None
        if p['sr_lat_max'] <= 0.0 or p['sr_long_max'] <= 0.0:
            return False, 0, None
        if side == 'left':
            lat_lo, lat_hi = p['sr_lat_min'], p['sr_lat_max']
        else:
            lat_lo, lat_hi = -p['sr_lat_max'], -p['sr_lat_min']

        n = 0
        nearest = None
        for ob in objs:
            if ob['type'] not in p['sr_types']:
                continue
            # 缺尺寸时按轿车估，避免行人那种 0.5m 框被当成车
            half_l = 0.5 * (ob['l'] if ob['l'] > 0.5 else 4.0)
            half_w = 0.5 * (ob['w'] if ob['w'] > 0.1 else 1.8)

            y_lo, y_hi = ob['y'] - half_w, ob['y'] + half_w
            if y_hi < lat_lo or y_lo > lat_hi:      # 横向不重叠
                continue

            # SR 的 x 是"传感器 -> 目标中心"，换算成"车头保险杠 -> 目标"
            center = ob['x'] - p['sr_front_offset']
            rear, front = center - half_l, center + half_l
            if front <= p['sr_long_min'] or rear >= p['sr_long_max']:
                continue

            n += 1
            gap = max(rear, 0.0)
            nearest = gap if nearest is None else min(nearest, gap)
        return n > 0, n, nearest

    # ------------------------------------------------------------------
    # UI 设置同步（settings.cc「融合」页）
    # ------------------------------------------------------------------
    @staticmethod
    def _param_int(params, key):
        """读整数参数；未设置/非法返回 None（Params.get 可能返回 bytes/str/None）"""
        try:
            raw = params.get(key)
        except Exception:
            # 未在 params_keys.h 注册的键会抛 UnknownKeyName：回退直读参数文件
            raw = _read_param_file(key)
        if raw is None or raw == b'' or raw == '':
            return None
        try:
            text = raw.decode() if isinstance(raw, bytes) else str(raw)
            return int(text.strip())
        except (ValueError, AttributeError):
            return None

    def _sync_ui_params(self, force=False):
        """把「车机SR-虚拟激光雷达」的两个距离设置同步进来（1s 一次，改了立即生效）

        只影响 SR 侧前车通道，不改动雷达点判定用的 lat_min/lat_max/long_max。
        """
        if self.params is None:
            return
        now = time.monotonic()
        if not force and (now - self._ui_sync_t) < 1.0:
            return
        self._ui_sync_t = now
        p = self.detect_params

        # 两个独立开关（缺省视为开启，并写回 1 让 UI 显示正确）
        for key, name in ((UI_RADAR_EN_PARAM, 'radar_enable'), (UI_SR_EN_PARAM, 'sr_side_enable')):
            v = self._param_int(self.params, key)
            if v is None:
                self._param_put_int(key, 1)
                v = 1
            p[name] = (v != 0)

        lat = self._param_int(self.params, UI_SR_LAT_PARAM)
        if lat is None:                     # 首次运行：写回默认值，让 UI 显示真实生效值
            self._param_put_int(UI_SR_LAT_PARAM, UI_SR_LAT_DEFAULT)
            lat = UI_SR_LAT_DEFAULT
        if 0 <= lat <= 80:                  # 0.1m 单位，0 = 关闭 SR 侧前车判定
            p['sr_lat_max'] = lat / 10.0
            p['sr_lat_min'] = min(1.0, p['sr_lat_max'] * 0.5)

        long_d = self._param_int(self.params, UI_SR_LONG_PARAM)
        if long_d is None:
            self._param_put_int(UI_SR_LONG_PARAM, UI_SR_LONG_DEFAULT)
            long_d = UI_SR_LONG_DEFAULT
        if 0 <= long_d <= 50:               # m 单位，0 = 关闭 SR 侧前车判定
            p['sr_long_max'] = float(long_d)

    def _param_put_int(self, key, value):
        try:
            self.params.put_int(key, int(value))
            return
        except Exception:
            pass
        # 未注册键兜底：直接写参数文件
        try:
            with open(_param_file_path(key), "w") as f:
                f.write(str(int(value)))
        except Exception:
            pass

    def _type_distribution(self, points):
        """统计 typeclass 分布；字段未加入时恒为空字典"""
        dist = {}
        for pt in points:
            tc = getattr(pt, 'typeclass', None)
            if tc is not None:
                dist[int(tc)] = dist.get(int(tc), 0) + 1
        return dict(sorted(dist.items()))

    # ------------------------------------------------------------------
    # 主更新
    # ------------------------------------------------------------------
    def update(self, dt=0.1):
        self._sync_ui_params()
        self.sm.update(0)
        points = self._get_points()
        self.stats['points_total'] = len(points)
        self.stats['type_dist'] = self._type_distribution(points)

        l_hit, l_kind, l_n, l_span, l_bins = self._detect_side(points, 'left')
        r_hit, r_kind, r_n, r_span, r_bins = self._detect_side(points, 'right')

        # SR 侧前车：与雷达点成排取"或"，任一来源命中即该侧盲区
        objs = self._sr_frame(time.monotonic())
        l_sr_hit, l_sr_n, l_sr_gap = self._detect_sr_side(objs, 'left')
        r_sr_hit, r_sr_n, r_sr_gap = self._detect_sr_side(objs, 'right')
        if l_sr_hit:
            l_hit = True
            l_kind = l_kind if l_kind is not None else 'sr'
        if r_sr_hit:
            r_hit = True
            r_kind = r_kind if r_kind is not None else 'sr'

        self.stats.update({
            'left_points': l_n, 'left_span': l_span, 'left_bins': l_bins,
            'right_points': r_n, 'right_span': r_span, 'right_bins': r_bins,
            'left_sr': l_sr_n, 'right_sr': r_sr_n,
            'left_sr_gap': l_sr_gap, 'right_sr_gap': r_sr_gap,
        })

        self.left_blind, self.left_kind = self._latch(l_hit, l_kind, '_left_hold', dt, self.left_kind)
        self.right_blind, self.right_kind = self._latch(r_hit, r_kind, '_right_hold', dt, self.right_kind)

    def _latch(self, hit, kind, attr, dt, last_kind):
        """命中即保持 hold_time 秒；保持期内沿用最后一次命中的类型"""
        if hit:
            setattr(self, attr, self.detect_params['hold_time'])
            return True, kind
        remain = max(0.0, getattr(self, attr) - dt)
        setattr(self, attr, remain)
        if remain > 0.0:
            return True, last_kind
        return False, None

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------
    def get_blindspot(self):
        """返回 (左盲区, 右盲区)"""
        return self.left_blind, self.right_blind

    def get_stats(self):
        return dict(self.stats)

    def dump_points(self):
        """打印点云按横向分桶的分布, 用于诊断横向多远还有没有点

        输出示例:
          [dump] total=12
            left : 1-2m: 3pt(dRel 3~8) | 2-3m: 1pt(dRel 12~12)
            right: 无点
        """
        points = self._get_points()
        print(f"[dump] total={len(points)}")
        for side, sign in (('left', 1), ('right', -1)):
            buckets = {}
            for pt in points:
                y = float(getattr(pt, 'yRel', 0.0))
                if y * sign <= 0:
                    continue
                ay = abs(y)
                buckets.setdefault(int(ay), []).append(float(getattr(pt, 'dRel', 0.0)))

            if not buckets:
                print(f"  {side:5s}: 无点")
                continue
            parts = []
            for b in sorted(buckets):
                ds = buckets[b]
                parts.append(f"{b}-{b + 1}m: {len(ds)}pt(dRel {min(ds):.0f}~{max(ds):.0f})")
            print(f"  {side:5s}: " + " | ".join(parts))

        # SR 侧前车原始目标（x 已换算成车头系）
        if self.sr is None:
            print("  [sr] 未启用")
            return
        frame = self.sr.latest()
        if frame is None:
            print("  [sr] 无数据")
            return
        recv_t, objs = frame
        st = self.stats
        p = self.detect_params
        print(f"  [sr] age={time.monotonic() - recv_t:.2f}s objs={len(objs)} "
              f"L={st['left_sr']} R={st['right_sr']} "
              f"win=|y|{p['sr_lat_min']:.1f}~{p['sr_lat_max']:.1f}m x<{p['sr_long_max']:.0f}m")
        for ob in objs:
            print(f"    id={ob['id']} type={ob['type']} "
                  f"dRel={ob['x'] - self.detect_params['sr_front_offset']:.1f} "
                  f"yRel={ob['y']:.1f} L={ob['l']:.1f} W={ob['w']:.1f}")


def build_packet(bs):
    """构造 amap_navi 可识别的雷达盲区报文"""
    return {
        "resp": "blindspot",       # 必须：盲区字段解析入口
        "device": "lidar",         # 必须：伪装成现有雷达设备
        "detect_side": 3,          # bit0=左, bit1=右，本模块两侧都检测
        "lidar_id": 0,             # 0=单侧一体
        "dist_time": int(time.time() * 1000),
        "port": BROADCAST_PORT,
        "lidar_lblind": bool(bs.left_blind),
        "lidar_rblind": bool(bs.right_blind),
    }


def main():
    # 被 process_config 拉起时（sys.argv 是 manager 的参数，没有 --ip 等），
    # 直接走无参入口；手动命令行运行仍走下面的 argparse。
    import sys as _sys
    if not any(a.startswith('--') or a in ('-h',) for a in _sys.argv[1:]):
        return run_as_process()

    ap = argparse.ArgumentParser(description="雷达点目标盲区识别 -> UDP 上报给 amap_navi")
    ap.add_argument('--ip', default='127.0.0.1', help='amap_navi 所在 IP')
    ap.add_argument('--port', type=int, default=LISTEN_PORT, help='amap_navi 接收端口, 默认 4211')
    ap.add_argument('--hz', type=float, default=5.0, help='上报频率, 必须 >1Hz (默认5Hz)')
    ap.add_argument('--debug', action='store_true')
    ap.add_argument('--min-points', type=int, help='最少点数')
    ap.add_argument('--min-span', type=float, help='最小纵向跨度(m)')
    ap.add_argument('--lat-min', type=float, help='横向窗口内边界(m)')
    ap.add_argument('--lat-max', type=float, help='横向窗口外边界(m)')
    ap.add_argument('--long-min', type=float, help='纵向窗口起点(m)')
    ap.add_argument('--long-max', type=float, help='纵向窗口终点(m)')
    ap.add_argument('--types', help='目标类型白名单, 逗号分隔(如 "0,1,2"), 不填=不过滤')
    ap.add_argument('--stationary-speed', type=float, help='静止目标(护栏)判定阈值(m/s), 默认1.0')
    ap.add_argument('--sensitive', action='store_true', help='灵敏预设: 放宽点数/跨度/分箱阈值, 使其在更远处即可触发')
    ap.add_argument('--dump-points', action='store_true', help='每秒打印一次点云/SR 目标分布, 用于诊断')
    # ---- SR 侧前车（srdata 的 sr_data 帧）----
    ap.add_argument('--no-sr', action='store_true', help='禁用 SR 侧前车通道，只保留雷达点判定')
    ap.add_argument('--sr-port', type=int, default=SR_PORT, help=f'SR 数据 UDP 端口, 默认 {SR_PORT}')
    ap.add_argument('--sr-timeout', type=float, help='SR 帧超时(s), 默认 0.6')
    ap.add_argument('--sr-front-offset', type=float, help=f'SR 传感器原点->车头(m), 默认 {SR_FRONT_OFFSET}')
    ap.add_argument('--sr-long-min', type=float, help='侧前车纵向起点(m), 默认 0.0')
    ap.add_argument('--sr-long-max', type=float, help='侧前车纵向终点(m), 默认 25.0')
    ap.add_argument('--sr-types', help='参与侧前车判定的 SR 目标 type, 逗号分隔(默认 "4,5,6,7,9")')
    ap.add_argument('--no-ui-params', action='store_true',
                    help='忽略 settings.cc 融合页的两个距离设置，只用默认值/命令行参数')
    args = ap.parse_args()

    if args.hz <= 1.0:
        print("警告: 上报频率必须大于 1Hz, 否则客户端会被 openpilot 清理")

    bs = RadarBlindspot(debug=args.debug)
    if args.sensitive:
        bs.detect_params.update(SENSITIVE_PRESET)
        print(f"已启用灵敏预设: {SENSITIVE_PRESET}")
    if args.min_points is not None:
        bs.detect_params['min_points'] = args.min_points
    if args.min_span is not None:
        bs.detect_params['min_span'] = args.min_span
    if args.lat_min is not None:
        bs.detect_params['lat_min'] = args.lat_min
    if args.lat_max is not None:
        bs.detect_params['lat_max'] = args.lat_max
    if args.long_min is not None:
        bs.detect_params['long_min'] = args.long_min
    if args.long_max is not None:
        bs.detect_params['long_max'] = args.long_max
    if args.types:
        bs.detect_params['type_whitelist'] = {int(t) for t in args.types.split(',') if t.strip() != ''}
    if args.stationary_speed is not None:
        bs.detect_params['stationary_speed'] = args.stationary_speed

    # UI「融合」页的两个距离设置（车机SR-虚拟激光雷达 横向/纵向距离）
    if args.no_ui_params:
        print("UI 设置: 已忽略（只用代码默认值/命令行参数）")
    elif Params is None:
        print("UI 设置: 无法导入 Params，跳过")
    else:
        bs.params = Params()
        bs._sync_ui_params(force=True)
        dp = bs.detect_params
        print(f"UI 设置: 毫米波={'开' if dp['radar_enable'] else '关'} "
              f"SR={'开' if dp['sr_side_enable'] else '关'} | "
              f"横向 {dp['sr_lat_min']:.1f}~{dp['sr_lat_max']:.1f}m "
              f"纵向 {dp['sr_long_min']:.1f}~{dp['sr_long_max']:.1f}m "
              f"({UI_RADAR_EN_PARAM}/{UI_SR_EN_PARAM}/{UI_SR_LAT_PARAM}/{UI_SR_LONG_PARAM})")

    # SR 侧前车数据源
    if args.no_sr:
        bs.detect_params['sr_enable'] = False
        print("SR 侧前车: 已禁用")
    else:
        if args.sr_timeout is not None:
            bs.detect_params['sr_timeout'] = args.sr_timeout
        if args.sr_front_offset is not None:
            bs.detect_params['sr_front_offset'] = args.sr_front_offset
        if args.sr_long_min is not None:
            bs.detect_params['sr_long_min'] = args.sr_long_min
        if args.sr_long_max is not None:
            bs.detect_params['sr_long_max'] = args.sr_long_max
        if args.sr_types:
            bs.detect_params['sr_types'] = {int(t) for t in args.sr_types.split(',') if t.strip() != ''}
        bs.sr = SrSideFrontSource(port=args.sr_port, debug=args.debug)
        bs.sr.start()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dt = 1.0 / args.hz
    print(f"radar blindspot -> udp {args.ip}:{args.port} @ {args.hz}Hz "
          f"(points from liveTracks, sr side-front from udp {args.sr_port})")

    dump_interval = max(1, int(1.0 / dt))
    frame = 0
    try:
        while True:
            bs.update(dt)
            sock.sendto(json.dumps(build_packet(bs)).encode('utf-8'), (args.ip, args.port))

            if args.dump_points and frame % dump_interval == 0:
                bs.dump_points()

            if args.debug:
                st = bs.stats
                types = f" types={st['type_dist']}" if st['type_dist'] else ""
                dp = bs.detect_params
                sr = (f" sr:{'ok' if st['sr_alive'] else 'off'} "
                      f"L{st['left_sr']}/R{st['right_sr']} objs={st['sr_objs']}"
                      f" sw[雷达{'开' if dp['radar_enable'] else '关'}/SR{'开' if dp['sr_side_enable'] else '关'}]")
                print(f"total={st['points_total']:3d}{types}{sr} | "
                      f"L={str(bs.left_blind):5s}[{bs.left_kind}]({st['left_points']}pts,{st['left_span']:4.1f}m,{st['left_bins']}bin) | "
                      f"R={str(bs.right_blind):5s}[{bs.right_kind}]({st['right_points']}pts,{st['right_span']:4.1f}m,{st['right_bins']}bin)")
            frame += 1
            time.sleep(dt)
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        if bs.sr is not None:
            bs.sr.stop()



def run_as_process():
    """process_config 拉起时的入口（不用 argparse）。

    manager 启动本模块时 sys.argv 是 manager 自己的参数，
    走 main() 的 argparse 会直接报错退出，所以这里单独给一个
    不读命令行的入口，参数全部走 UI（Params）。
    """
    bs = RadarBlindspot(debug=False)
    try:
        bs.params = Params()
        bs._sync_ui_params(force=True)
    except Exception as e:
        print(f'blindspot: Params 不可用，用默认值: {e}')

    # SR 侧前车数据源
    try:
        bs.sr = SrSideFrontSource(port=SR_PORT, debug=False)
        bs.sr.start()
    except Exception as e:
        print(f'blindspot: SR 源启动失败，只保留雷达点判定: {e}')
        bs.sr = None

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    hz = 5.0
    dt = 1.0 / hz
    print(f'blindspot -> udp 127.0.0.1:{LISTEN_PORT} @ {hz}Hz')
    try:
        while True:
            bs.update(dt)
            sock.sendto(json.dumps(build_packet(bs)).encode('utf-8'),
                        ('127.0.0.1', LISTEN_PORT))
            time.sleep(dt)
    except KeyboardInterrupt:
        pass
    finally:
        if bs.sr is not None:
            bs.sr.stop()

if __name__ == "__main__":
    main()
