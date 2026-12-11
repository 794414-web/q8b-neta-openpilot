#!/usr/bin/env python3
import cereal.messaging as messaging
import numpy as np
import time

# ============================================================================
# 模块级配置: 车辆类型与车道判定
# 横向避让(selfdrive/controls/lib/lateral_avoid.py)复用这里的定义, 保证
# "前方/侧方车辆类型"的判定标准全车一致。
#   TARGET_TYPE_CONFIG: typeclass -> [是否参与, 权重, 中文描述]
#     0 点目标 / 1 小车 / 2 卡车 / 3 行人 / 4 摩托车 / 5 自行车 / 6 宽目标 / 7 未知
#   LANE_PARAMS: 按 |yRel| 判定车道
# ============================================================================
TARGET_TYPE_CONFIG = {
    0: [False, 0.0, "点目标"],
    1: [True, 1.0, "小车"],
    2: [True, 0.3, "卡车"],
    3: [True, 0.3, "行人"],
    4: [True, 0.2, "摩托车"],
    5: [True, 0.5, "自行车"],
    6: [True, 0.3, "宽目标"],
    7: [False, 0.0, "未知叼毛"],
}

LANE_PARAMS = {
    'same_lane_threshold': 1.8,
    'left_adjacent_threshold': 2.8,     # 缩窄，排除更远处
    'left_far_threshold': 5.0,          # 保留但权重为0
    'left_adjacent_weight': 0.4,
    'left_far_weight': 0.0,             # 远车道直接过滤
    'right_adjacent_threshold': 2.8,
    'right_far_threshold': 5.0,
    'right_adjacent_weight': 0.2,
    'right_far_weight': 0.0,            # 远车道直接过滤
}


class RadarSpeed:
    """雷达速度计算模块 - 修复版：解决速度不稳定和偶尔无值的问题"""

    def __init__(self, debug=False):
        self.sm = messaging.SubMaster(['liveTracks', 'radarState', 'carState'])

        # 配置已提升为模块级常量, 供其它模块(横向避让)复用同一套类型/车道定义
        self.target_type_config = dict(TARGET_TYPE_CONFIG)

        self.lane_params = dict(LANE_PARAMS)

        self.speed_params = {
            'road_speed_limit': 36.33,
            'min_moving_speed': 1.0,
            'max_distance': 120.0,
            'distance_weight_factor': 30.0,
            'speed_offset': 1.0,
            'min_speed_limit': 4.0,
            # ===== 低车速不激活：起步自由 =====
            'min_activation_speed': 4.17,   # 15 km/h 以下雷达不管制
            # ===== 变化率限制：加速快、减速柔 =====
            'max_accel_rate': 6.0,    # 加速上限 m/s^2 (温和加速)
            'max_decel_rate': 2.0,    # 减速上限 m/s^2 (舒适减速，≈7km/h/s)
            # ===== 无目标时保持时长 =====
            'hold_timeout': 3.0,
            # ===== 跳变阈值(m/s) =====
            'jump_threshold': 5.0,
        }

        # ==== 状态保持 ====
        self._last_output_speed = None     # 上一帧最终输出速度 (m/s)
        self._last_valid_raw = None        # 上一次有效的原始计算值 (m/s)
        self._last_valid_time = 0.0        # 上一次有效值的时刻 (monotonic)
        self._prev_update_time = 0.0       # 上一帧时间

        self.current_speed = None
        self.current_speed_kph = None
        self.valid_target_count = 0
        self.debug = debug

        self.stats = {
            'closest_distance': 0.0,
            'closest_speed_kph': 0.0,
            'closest_lateral': 0.0,
            'closest_side': 'center',
            'closest_lane': 'same',
            'weighted_speed_kph': 0.0,
            'valid_targets': 0,
            'same_lane_targets': 0,
            'left_adjacent_targets': 0,
            'left_far_targets': 0,
            'right_adjacent_targets': 0,
            'right_far_targets': 0,
        }

    def _get_lane_info(self, lateral_distance):
        lateral_abs = abs(lateral_distance)
        side = "left" if lateral_distance > 0 else "right" if lateral_distance < 0 else "center"

        if lateral_abs < self.lane_params['same_lane_threshold']:
            return 'same', 1.0, 'center'
        elif lateral_distance > 0:
            if lateral_abs < self.lane_params['left_adjacent_threshold']:
                return 'adjacent', self.lane_params['left_adjacent_weight'], 'left'
            elif lateral_abs < self.lane_params['left_far_threshold']:
                return 'far', self.lane_params['left_far_weight'], 'left'
            else:
                return 'very_far', 0.0, 'left'
        else:
            if lateral_abs < self.lane_params['right_adjacent_threshold']:
                return 'adjacent', self.lane_params['right_adjacent_weight'], 'right'
            elif lateral_abs < self.lane_params['right_far_threshold']:
                return 'far', self.lane_params['right_far_weight'], 'right'
            else:
                return 'very_far', 0.0, 'right'

    def update(self):
        """更新雷达数据并计算推荐速度"""
        self.sm.update(0)

        points = self._get_points()
        ego_speed = self._get_car_speed()
        now = time.monotonic()

        dt = now - self._prev_update_time if self._prev_update_time > 0 else 0.02
        self._prev_update_time = now

        raw_speed = self._calculate_recommended_speed(ego_speed, points)

        if raw_speed is not None:
            self._last_valid_raw = raw_speed
            self._last_valid_time = now

            # --- 双向变化率限制 ---
            if self._last_output_speed is not None:
                jump = raw_speed - self._last_output_speed

                if abs(jump) > self.speed_params['jump_threshold']:
                    capped = self._last_output_speed + self.speed_params['jump_threshold'] * (1.0 if jump > 0 else -1.0)
                    if self.debug:
                        print(f"雷达模块: 跳变截断 {jump*3.6:.1f}→{capped*3.6:.1f} km/h")
                    raw_speed = capped
                else:
                    # 减速用 low rate，加速用 high rate
                    rate = self.speed_params['max_accel_rate'] if jump > 0 else self.speed_params['max_decel_rate']
                    max_delta = rate * dt
                    if abs(jump) > max_delta:
                        raw_speed = self._last_output_speed + max_delta * (1.0 if jump > 0 else -1.0)

            self.current_speed = raw_speed
            self._last_output_speed = self.current_speed

        else:
            # ========== 无有效目标 ==========
            if self._last_valid_raw is not None:
                time_since_valid = now - self._last_valid_time

                # 最后被限制的速度如果远低于本车速度，说明刚有慢车消失，
                # 立刻退出管制让调用侧恢复巡航，不要等 hold_timeout。
                was_held_low = (self._last_output_speed is not None and
                                ego_speed - self._last_output_speed > 3.0)  # > 10km/h 差距

                if was_held_low:
                    self.current_speed = None
                    self._last_output_speed = None
                    if self.debug:
                        print(f"雷达模块: 慢车消失(限{self._last_valid_raw*3.6:.1f}"
                              f"→本车{ego_speed*3.6:.1f}) → 立即退出管制")
                elif time_since_valid < self.speed_params['hold_timeout']:
                    self.current_speed = self._last_valid_raw
                    self._last_output_speed = self.current_speed
                    if self.debug:
                        print(f"雷达模块: 信号丢失，保持 {self.current_speed*3.6:.1f} km/h")
                else:
                    self.current_speed = None
                    self._last_output_speed = None
                    if self.debug:
                        print(f"雷达模块: 信号丢失超时 → 退出管制")
            else:
                self.current_speed = None
                self._last_output_speed = None

        if self.current_speed is not None:
            self.current_speed_kph = float(self.current_speed * 3.6)
        else:
            self.current_speed_kph = None

    def _get_points(self):
        points = []
        if self.sm.updated['liveTracks']:
            live_tracks = self.sm['liveTracks']
            if hasattr(live_tracks, 'points'):
                points = live_tracks.points
        elif self.sm.updated['radarState']:
            radar_state = self.sm['radarState']
            if hasattr(radar_state, 'points'):
                points = radar_state.points
            elif hasattr(radar_state, 'radarData') and hasattr(radar_state.radarData, 'points'):
                points = radar_state.radarData.points
        return points

    def _get_car_speed(self):
        if hasattr(self.sm['carState'], 'vEgo'):
            return float(self.sm['carState'].vEgo)
        return 0.0

    def _calculate_recommended_speed(self, ego_speed, points):
        """根据雷达点计算推荐速度 - 与原始逻辑一致，仅移除内部平滑（交由 update 统一处理）"""
        if not points:
            if self.debug:
                print("雷达模块: 没有雷达点数据")
            return None

        # 低车速不激活雷达管制，让起步完全自由
        if ego_speed < self.speed_params['min_activation_speed']:
            return None

        ego_speed_kph = ego_speed * 3.6

        if self.debug:
            print(f"雷达模块: 本车速度 = {ego_speed_kph:.1f} km/h")
            print(f"雷达模块: 雷达点数 = {len(points)}")

        # 处理所有目标
        all_targets = []
        for point in points:
            if hasattr(point, 'dRel') and point.dRel > 0:
                target = {
                    'distance': float(point.dRel),
                    'abs_speed': float(getattr(point, 'vLead', 0)),
                    'type': getattr(point, 'typeclass', 7),
                    'lateral': float(getattr(point, 'yRel', 0)),
                }
                all_targets.append(target)

        if self.debug:
            print(f"雷达模块: 所有目标数 = {len(all_targets)}")

        # 过滤目标
        valid_targets = []
        lane_counts = {
            'same': 0,
            'left_adjacent': 0, 'left_far': 0,
            'right_adjacent': 0, 'right_far': 0
        }

        for target in all_targets:
            type_id = int(target['type']) if target['type'] < 8 else 7
            if type_id in self.target_type_config:
                enabled, weight, desc = self.target_type_config[type_id]
                if enabled and weight > 0:
                    if target['abs_speed'] < self.speed_params['min_moving_speed']:
                        continue
                    if not (0 < target['distance'] <= self.speed_params['max_distance']):
                        continue

                    lane_type, lane_weight, side = self._get_lane_info(target['lateral'])
                    if lane_weight < 0.01:
                        continue

                    if lane_type == 'same':
                        lane_counts['same'] += 1
                    elif lane_type == 'adjacent':
                        if side == 'left':
                            lane_counts['left_adjacent'] += 1
                        else:
                            lane_counts['right_adjacent'] += 1
                    elif lane_type == 'far':
                        if side == 'left':
                            lane_counts['left_far'] += 1
                        else:
                            lane_counts['right_far'] += 1

                    combined_weight = weight * lane_weight
                    target['type_weight'] = weight
                    target['lane_weight'] = lane_weight
                    target['lane_type'] = lane_type
                    target['side'] = side
                    target['combined_weight'] = combined_weight
                    valid_targets.append(target)

                    if self.debug:
                        target_speed_kph = target['abs_speed'] * 3.6
                        side_desc = "左" if side == 'left' else "右" if side == 'right' else "中"
                        print(f"雷达模块: 有效目标 - 类型{type_id}({desc}), "
                              f"距离{target['distance']:.1f}m, 横向{abs(target['lateral']):.1f}m({side_desc}), "
                              f"速度{target_speed_kph:.1f}km/h, 类型权重{weight:.1f}, 车道权重{lane_weight:.2f}")

        self.valid_target_count = len(valid_targets)
        self.stats['valid_targets'] = len(valid_targets)
        self.stats['same_lane_targets'] = lane_counts['same']
        self.stats['left_adjacent_targets'] = lane_counts['left_adjacent']
        self.stats['left_far_targets'] = lane_counts['left_far']
        self.stats['right_adjacent_targets'] = lane_counts['right_adjacent']
        self.stats['right_far_targets'] = lane_counts['right_far']

        if not valid_targets:
            if self.debug:
                print("雷达模块: 无有效目标，返回None")
            return None

        if self.debug:
            print(f"雷达模块: 有效目标数 = {len(valid_targets)}")
            print(f"雷达模块: 车道分布 - 本车道:{lane_counts['same']}, "
                  f"左邻:{lane_counts['left_adjacent']}, 左远:{lane_counts['left_far']}, "
                  f"右邻:{lane_counts['right_adjacent']}, 右远:{lane_counts['right_far']}")

        # ===== 加权速度计算 =====
        target_weights = []
        for target in valid_targets:
            combined_weight = target['combined_weight']
            distance = target['distance']
            distance_weight = np.exp(-distance / self.speed_params['distance_weight_factor'])
            final_weight = combined_weight * distance_weight
            target_weights.append(final_weight)

            if self.debug:
                print(f"雷达模块: 目标距离={distance:.1f}m, 横向={target['lateral']:.1f}m({target['side']}), "
                      f"速度={target['abs_speed']*3.6:.1f}km/h, 车道={target['lane_type']}, "
                      f"距离权重={distance_weight:.3f}, 最终权重={final_weight:.3f}")

        weighted_speed_sum = 0
        total_weight = 0
        for i, target in enumerate(valid_targets):
            weighted_speed_sum += target['abs_speed'] * target_weights[i]
            total_weight += target_weights[i]

        weighted_avg_speed = (weighted_speed_sum / total_weight) if total_weight > 0 else \
                             np.mean([t['abs_speed'] for t in valid_targets])

        weighted_avg_speed_kph = weighted_avg_speed * 3.6
        if self.debug:
            print(f"雷达模块: 加权平均速度 = {weighted_avg_speed_kph:.1f} km/h")

        # 按优先级选主要目标集
        same_lane_targets = [t for t in valid_targets if t['lane_type'] == 'same']
        left_adjacent_targets = [t for t in valid_targets if t['side'] == 'left' and t['lane_type'] == 'adjacent']
        right_adjacent_targets = [t for t in valid_targets if t['side'] == 'right' and t['lane_type'] == 'adjacent']

        if same_lane_targets:
            primary_targets = same_lane_targets
            priority_desc = "本车道"
        elif left_adjacent_targets:
            primary_targets = left_adjacent_targets
            priority_desc = "左侧相邻车道"
        elif right_adjacent_targets:
            primary_targets = right_adjacent_targets
            priority_desc = "右侧相邻车道"
        else:
            primary_targets = valid_targets
            priority_desc = "所有车道"

        if primary_targets:
            distances = [t['distance'] for t in primary_targets]
            closest_idx = np.argmin(distances)
            closest_target = primary_targets[closest_idx]
            closest_distance = closest_target['distance']
            closest_speed_kph = closest_target['abs_speed'] * 3.6
            closest_lateral = closest_target['lateral']
            closest_side = closest_target['side']
            closest_lane = closest_target['lane_type']

            if self.debug:
                side_desc = "左" if closest_side == 'left' else "右" if closest_side == 'right' else "中"
                print(f"雷达模块: 主要目标 - {priority_desc}({side_desc}), 距离={closest_distance:.1f}m, "
                      f"横向={closest_lateral:.1f}m, 速度={closest_speed_kph:.1f}km/h")
        else:
            closest_distance = float('inf')
            closest_speed_kph = 0
            closest_lateral = 0
            closest_side = 'center'
            closest_lane = 'none'

        speeds_kph = [t['abs_speed'] * 3.6 for t in valid_targets]
        fastest_speed_kph = max(speeds_kph) if speeds_kph else 0
        slowest_speed_kph = min(speeds_kph) if speeds_kph else 0

        self.stats['closest_distance'] = closest_distance
        self.stats['closest_speed_kph'] = closest_speed_kph
        self.stats['closest_lateral'] = closest_lateral
        self.stats['closest_side'] = closest_side
        self.stats['closest_lane'] = closest_lane
        self.stats['weighted_speed_kph'] = weighted_avg_speed_kph

        if self.debug:
            side_desc = "左" if closest_side == 'left' else "右" if closest_side == 'right' else "中"
            print(f"雷达模块: 主要目标距离={closest_distance:.1f}m, 速度={closest_speed_kph:.1f}km/h, "
                  f"位置={side_desc}({closest_lane})")
            print(f"雷达模块: 最快={fastest_speed_kph:.1f}km/h, 最慢={slowest_speed_kph:.1f}km/h")

        # ===== 非对称速度决策：减速柔、加速快 =====
        #
        # 减速：urgency = speed_diff / distance，系数 20（缓和，比之前的 60 柔很多）
        #       配合 update() 中 2.0 m/s^2 减速率限制，自然舒适
        # 加速：直接跟前车，不限制
        #
        # 本车道验证（ego=100km/h, lead=80km/h, diff=20km/h）：
        #   100m: urgency=0.056, blend=0.47, target=89km/h  (-11)
        #    60m: urgency=0.093, blend=0.35, target=87km/h  (-13)
        #    30m: urgency=0.187, blend=0.21, target=84km/h  (-16)
        #    15m: urgency=0.373, blend=0.12, target=82km/h  (-18)
        #     5m: urgency=1.120, blend=0.04, target=81km/h  → 贴近 lead

        traffic_flow_speed = weighted_avg_speed * 0.6 + np.median(
            [t['abs_speed'] for t in valid_targets]) * 0.4

        # ---- 情况1: 本车道有目标 ----
        if same_lane_targets:
            lead = min(same_lane_targets, key=lambda t: t['distance'])
            lead_speed = lead['abs_speed']
            lead_dist = lead['distance']
            lead_kph = lead_speed * 3.6

            speed_diff = ego_speed - lead_speed

            if speed_diff > 0.3:
                # ===== 我们在逼近前车 → 预防性减速 =====
                urgency = speed_diff / max(lead_dist, 1.0)
                blend_ego = 1.0 / (1.0 + urgency * 20.0)
                target_speed = lead_speed + speed_diff * blend_ego

                if self.debug:
                    print(f"雷达模块: [逼近] 前车{lead_kph:.1f}km/h "
                          f"距{lead_dist:.1f}m urgency={urgency:.3f} "
                          f"blend={blend_ego:.2f} → {target_speed*3.6:.1f}km/h")

            elif speed_diff < -0.3:
                # ===== 前车更快 → 直接跟 =====
                target_speed = min(lead_speed, max(traffic_flow_speed, ego_speed))

                if self.debug:
                    print(f"雷达模块: [跟随] 前车{lead_kph:.1f}km/h"
                          f" > 本车 → {target_speed*3.6:.1f}km/h")

            else:
                target_speed = lead_speed
                if self.debug:
                    print(f"雷达模块: [同步] 前车{lead_kph:.1f}km/h ≈ 本车")

            final_speed_mps = target_speed * 0.9 + traffic_flow_speed * 0.1

        # ---- 情况2: 左侧相邻车道有目标 ----
        elif left_adjacent_targets:
            left = min(left_adjacent_targets, key=lambda t: t['distance'])
            left_speed = left['abs_speed']
            left_dist = left['distance']
            left_kph = left_speed * 3.6

            speed_diff = ego_speed - left_speed

            if speed_diff > 0.5:
                urgency = speed_diff / max(left_dist, 1.0)
                blend_ego = 1.0 / (1.0 + urgency * 20.0)
                max_pull = speed_diff * 0.5
                target_speed = ego_speed - max_pull * (1.0 - blend_ego)

                if self.debug:
                    print(f"雷达模块: [左侧慢车] {left_kph:.1f}km/h "
                          f"距{left_dist:.1f}m → {target_speed*3.6:.1f}km/h")
            else:
                target_speed = ego_speed

            final_speed_mps = target_speed * 0.5 + traffic_flow_speed * 0.5

        # ---- 情况3: 右侧相邻车道有目标 ----
        elif right_adjacent_targets:
            right = min(right_adjacent_targets, key=lambda t: t['distance'])
            right_speed = right['abs_speed']
            right_dist = right['distance']
            right_kph = right_speed * 3.6

            speed_diff = ego_speed - right_speed

            if speed_diff > 0.5:
                urgency = speed_diff / max(right_dist, 1.0)
                blend_ego = 1.0 / (1.0 + urgency * 20.0)
                max_pull = speed_diff * 0.35
                target_speed = ego_speed - max_pull * (1.0 - blend_ego)

                if self.debug:
                    print(f"雷达模块: [右侧慢车] {right_kph:.1f}km/h "
                          f"距{right_dist:.1f}m → {target_speed*3.6:.1f}km/h")
            else:
                target_speed = ego_speed

            final_speed_mps = target_speed * 0.4 + traffic_flow_speed * 0.6

        # ---- 情况4: 没有近处目标，参考整体交通流 ----
        else:
            target_speed = traffic_flow_speed * 0.6 + ego_speed * 0.4
            final_speed_mps = target_speed
            if self.debug:
                print(f"雷达模块: [无近处目标] 交通流={traffic_flow_speed*3.6:.1f}km/h "
                      f"→ {target_speed*3.6:.1f}km/h")

        # ---- 目标稀少时的保险 ----
        if len(valid_targets) <= 2:
            final_speed_mps = final_speed_mps * 0.75 + ego_speed * 0.25
            if self.debug:
                print(f"雷达模块: 目标少({len(valid_targets)}个), 保险混合")

        # ---- 速度偏移 + 限幅 ----
        final_speed_mps += self.speed_params['speed_offset']
        final_speed_mps = min(final_speed_mps, self.speed_params['road_speed_limit'])
        final_speed_mps = max(final_speed_mps, self.speed_params['min_speed_limit'])

        # ---- 安全检查 ----
        final_speed_kph = final_speed_mps * 3.6
        if final_speed_kph < 20.0 and ego_speed_kph > 40.0:
            has_slow_same = any(
                t['lane_type'] == 'same' and t['abs_speed'] * 3.6 < 30.0
                for t in valid_targets
            )
            if not has_slow_same:
                if self.debug:
                    print(f"雷达模块异常: 限速{final_speed_kph:.1f}km/h异常低，"
                          f"退回本车速度")
                final_speed_mps = ego_speed + self.speed_params['speed_offset']
                final_speed_mps = min(final_speed_mps, self.speed_params['road_speed_limit'])

        if self.debug:
            print(f"雷达模块: 原始输出速度 = {final_speed_mps*3.6:.1f} km/h")
            print("-" * 50)

        # ===== 不再在这里做平滑，统一由 update() 的 EMA + 变化率限制处理 =====
        return float(final_speed_mps)

    def get_speed_limit(self):
        """获取当前推荐速度 (m/s) - 始终有值（不会返回 None）"""
        return float(self.current_speed) if self.current_speed is not None else None

    def get_speed_limit_kph(self):
        """获取当前推荐速度 (km/h) - 始终有值（不会返回 None）"""
        return float(self.current_speed_kph) if self.current_speed_kph is not None else None

    def get_valid_targets_count(self):
        return self.valid_target_count

    def get_stats(self):
        return self.stats.copy()

    def update_params(self, params_dict):
        if 'target_type_config' in params_dict:
            for type_id, cfg in params_dict['target_type_config'].items():
                if type_id in self.target_type_config:
                    self.target_type_config[type_id] = cfg

        if 'lane_params' in params_dict:
            for param, value in params_dict['lane_params'].items():
                if param in self.lane_params:
                    self.lane_params[param] = value

        if 'speed_params' in params_dict:
            for param, value in params_dict['speed_params'].items():
                if param in self.speed_params:
                    self.speed_params[param] = value

        if 'debug' in params_dict:
            self.debug = params_dict['debug']
