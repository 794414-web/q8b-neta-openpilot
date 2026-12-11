#!/usr/bin/env python3
"""8889 端口服务

功能:
  1. 参数读写 JSON API（与旧版 cfif.py 完全兼容）:
       GET /?<参数名>=<值>      写入参数
       GET /?getconfig=true     读取全部参数定义与当前值
  2. 主页面 GET / : settings.cc 设置的网页版本
  3. 网页使用的接口（POST + CSRF Token）:
       POST /api/set      {"key": "...", "value": "..."}
       POST /api/action   {"action": "reboot" | "poweroff"}
       GET  /api/values   全部参数当前值

安全要点:
  - 只允许写入 CONFIG_DEFS 白名单中的参数，且参数名必须匹配 ^[A-Za-z0-9_]{1,64}$
  - 取值按类型严格校验（枚举 / 整数范围 / 布尔），拒绝控制字符，长度受限
  - 写入路径做目录包含校验 + O_NOFOLLOW，防止路径穿越与符号链接攻击
  - 页面所有动态内容经 HTML 转义；CSP 使用 nonce，禁止内联事件与外部资源
  - 写操作 POST 需要同源 Cookie 中的 CSRF Token，防止跨站请求伪造
"""

import html
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------- 基础配置

PORT = 8889
# 小主机参数目录是 ~/.comma/params/d（商家设备上是 /data/params/d）。
# 两个都探测：优先环境变量，其次 ~/.comma/params/d，最后 /data/params/d。
def _detect_param_dir():
    env = os.environ.get("CFIF_PARAM_DIR")
    if env:
        return env
    home_dir = os.path.expanduser("~/.comma/params/d")
    if os.path.isdir(home_dir):
        return home_dir
    return "/data/params/d"

PARAM_DIR = _detect_param_dir()

MAX_BODY = 32 * 1024
MAX_VALUE_LEN = 64
MAX_READ_LEN = 256

KEY_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
INT_RE = re.compile(r"^-?(?:0|[1-9][0-9]{0,8})$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
LABEL_RE = re.compile(r"(-?\d{1,4})\s*[:：]\s*([^,，;；、|]{1,24})")

CATEGORY_ORDER = ["基础", "开始", "巡航", "导航", "速度", "调节", "显示", "轨迹", "融合", "其它", "设备"]

# 不在页面上渲染为普通设置项（用按钮代替）
HIDDEN_ON_PAGE = {"device_go_off_road"}

# 设备信息（只读）
INFO_KEYS = [
    ("HardwareSerial", "设备序列号"),
    ("Version", "版本"),
    ("LanguageSetting", "界面语言"),
]

# 以下配置定义由 settings.cc 自动生成，请勿手工修改
CONFIG_DEFS = {
    "CruiseButtonMode": {"cato": "巡航", "name": "按钮：定速巡航模式", "desc": "0:普通,1:用户1,2:用户2", "type": "int", "min": 0, "max": 2, "step": 1},
    "CancelButtonMode": {"cato": "巡航", "name": "按钮：取消模式", "desc": "0:长按,1:长按+车道保持", "type": "int", "min": 0, "max": 1, "step": 1},
    "LfaButtonMode": {"cato": "巡航", "name": "按钮：LFA模式", "desc": "0:普通,1:减速&停车&前车准备", "type": "int", "min": 0, "max": 1, "step": 1},
    "CruiseSpeedUnitBasic": {"cato": "巡航", "name": "按钮：定速单位(基础)", "desc": "1:公里/小时, 2:英里/小时", "type": "int", "min": 1, "max": 20, "step": 1},
    "CruiseSpeedUnit": {"cato": "巡航", "name": "按钮：定速单位(高级)", "desc": "1:公里/小时, 2:英里/小时", "type": "int", "min": 1, "max": 20, "step": 1},
    "CruiseEcoControl": {"cato": "巡航", "name": "定速：节能控制(4km/h)", "desc": "临时提高设定速度以提高燃油效率", "type": "int", "min": 0, "max": 10, "step": 1},
    "AutoSpeedUptoRoadSpeedLimit": {"cato": "巡航", "name": "定速：自动提速至道路限速(0%)", "desc": "巡航设定速度自动提升到道路限制的百分比x%，设定速度=道路限速*x%", "type": "int", "min": 0, "max": 200, "step": 10},
    "TFollowGap1": {"cato": "巡航", "name": "跟车时间GAP1", "desc": "", "scale": 0.01, "unit": "s", "type": "int", "min": 70, "max": 300, "step": 5},
    "TFollowGap2": {"cato": "巡航", "name": "跟车时间GAP2", "desc": "", "scale": 0.01, "unit": "s", "type": "int", "min": 70, "max": 300, "step": 5},
    "TFollowGap3": {"cato": "巡航", "name": "跟车时间GAP3", "desc": "", "scale": 0.01, "unit": "s", "type": "int", "min": 70, "max": 300, "step": 5},
    "TFollowGap4": {"cato": "巡航", "name": "跟车时间GAP4", "desc": "", "scale": 0.01, "unit": "s", "type": "int", "min": 70, "max": 300, "step": 5},
    "DynamicTFollow": {"cato": "巡航", "name": "动态跟车GAP控制", "desc": "", "type": "int", "min": 0, "max": 100, "step": 5},
    "DynamicTFollowLC": {"cato": "巡航", "name": "动态跟车GAP控制(变道)", "desc": "", "type": "int", "min": 0, "max": 100, "step": 5},
    "MyDrivingMode": {"cato": "巡航", "name": "驾驶模式选择", "desc": "1:经济,2:安全,3:普通,4:激进", "type": "int", "min": 1, "max": 4, "step": 1},
    "MyDrivingModeAuto": {"cato": "巡航", "name": "驾驶模式自动", "desc": "0:关闭,1:开启(仅普通模式)", "type": "int", "min": 0, "max": 1, "step": 1},
    "TrafficLightDetectMode": {"cato": "巡航", "name": "红绿灯检测模式", "desc": "0:无,1:仅停止,2:停走模式", "type": "int", "min": 0, "max": 2, "step": 1},
    "UseLaneLineSpeed": {"cato": "调节", "name": "车道线模式速度", "desc": "车道线模式，使用 lat_mpc 控制", "type": "int", "min": 0, "max": 200, "step": 5},
    "UseLaneLineCurveSpeed": {"cato": "调节", "name": "车道线模式弯道速度", "desc": "车道线模式，仅在高速时生效", "type": "int", "min": 0, "max": 200, "step": 5},
    "AdjustLaneOffset": {"cato": "调节", "name": "车道偏移调整", "desc": "", "unit": "cm", "type": "int", "min": 0, "max": 500, "step": 5},
    "AdjustCurveOffset": {"cato": "调节", "name": "弯道偏移调整", "desc": "", "unit": "cm", "type": "int", "min": -500, "max": 500, "step": 5},
    "LaneChangeNeedTorque": {"cato": "调节", "name": "轻推方向变道", "desc": "-1:禁用变道, 0:无需轻推方向, 1:需要轻推方向变道", "type": "int", "min": -1, "max": 1, "step": 1},
    "AutoLaneChangeMinSpeed": {"cato": "调节", "name": "打灯变道最低速度", "desc": "低于这个速度打灯不自动变道,设置为-1使用代码默认的30kph", "type": "int", "min": -1, "max": 100, "step": 5},
    "LaneChangeDelay": {"cato": "调节", "name": "变道延迟", "desc": "单位 x0.1秒", "type": "int", "min": 0, "max": 100, "step": 5},
    "LaneChangeBsd": {"cato": "调节", "name": "变道盲区BSD设置", "desc": "-1:忽略BSD, 0:检测BSD(轻推方向盘可变道), 1:轻推方向盘不变道", "type": "int", "min": -1, "max": 1, "step": 1},
    "CustomSteerOffset": {"cato": "调节", "name": "横向: 自定义方向盘偏移", "desc": "CustomSteerOffset自定义方向盘偏移,1表示开，0表示关", "type": "int", "min": 0, "max": 1, "step": 1},
    "SteerAngleOffset": {"cato": "调节", "name": "横向: 方向盘偏移角度", "desc": "SteerAngleOffset自定义方向盘偏移量,单位为0.1度", "scale": 0.1, "type": "int", "min": -100, "max": 100, "step": 1},
    "CustomSR": {"cato": "调节", "name": "横向: 方向盘车轮转向比", "desc": "CustomSR自定义转向比,设置为0表示使用自学习的值. 胜达建议设置165x0.1", "scale": 0.1, "type": "int", "min": 0, "max": 300, "step": 1},
    "CustomSRSpeed": {"cato": "调节", "name": "横向: 方向盘车轮转向比速度", "desc": "低于这个速度(km/h)后方向盘车轮转向比不再变化", "type": "int", "min": 0, "max": 140, "step": 5},
    "CustomSR2": {"cato": "调节", "name": "横向: 方向盘车轮转向比2", "desc": "CustomSR2自定义转向比2,设置为0表示使用自学习的值. 胜达建议设置155x0.1", "scale": 0.1, "type": "int", "min": 0, "max": 300, "step": 1},
    "CustomSRSpeed2": {"cato": "调节", "name": "横向: 方向盘车轮转向比速度2", "desc": "高于这个速度(km/h)后方向盘车轮转向比不再变化", "type": "int", "min": 0, "max": 140, "step": 5},
    "SteerRatioRate": {"cato": "调节", "name": "横向: 转向比应用速率", "desc": "SteerRatioRate转向比应用速率，实时学习得到的SteerRatio会乘上这个系数作为最终的转向比", "scale": 0.01, "type": "int", "min": 30, "max": 170, "step": 1},
    "PathOffset": {"cato": "调节", "name": "横向: 路径偏移", "desc": "(-)左偏, (+)右偏. 无车道线(laneless)模式下需把「横向曲率源」设为2或3才会作用到方向盘", "type": "int", "min": -150, "max": 150, "step": 1},
    "SteerActuatorDelay": {"cato": "调节", "name": "横向: 转向执行器延迟", "desc": "SteerActuatorDelay, x0.01, 0:使用自学习的延迟, 其它值指定延迟", "type": "int", "min": 0, "max": 100, "step": 1},
    "LateralTorqueCustom": {"cato": "调节", "name": "横向: 自定义扭矩模式", "desc": "LateralTorqueCustom,0 使用自学习的扭矩因子和摩擦,1 使用自定义, 2 使用默认值", "type": "int", "min": 0, "max": 2, "step": 1},
    "LateralTorqueAccelFactor": {"cato": "调节", "name": "横向: 扭矩加速度因子", "desc": "LateralTorqueAccelFactor", "type": "int", "min": 1000, "max": 6000, "step": 10},
    "LateralTorqueFriction": {"cato": "调节", "name": "横向: 扭矩摩擦补偿", "desc": "LateralTorqueFriction", "type": "int", "min": 0, "max": 1000, "step": 10},
    "CustomSteerMax": {"cato": "调节", "name": "横向: 自定义最大转向力", "desc": "CustomSteerMax", "type": "int", "min": 0, "max": 30000, "step": 5},
    "CustomSteerDeltaUp": {"cato": "调节", "name": "横向: 转向增量上升", "desc": "CustomSteerDeltaUp", "type": "int", "min": 0, "max": 50, "step": 1},
    "CustomSteerDeltaDown": {"cato": "调节", "name": "横向: 转向增量下降", "desc": "CustomSteerDeltaDown", "type": "int", "min": 0, "max": 50, "step": 1},
    "LongTuningKpV": {"cato": "调节", "name": "纵向: P增益", "desc": "LongTuningKpV", "type": "int", "min": 0, "max": 150, "step": 5},
    "LongTuningKiV": {"cato": "调节", "name": "纵向: I增益", "desc": "LongTuningKiV", "type": "int", "min": 0, "max": 2000, "step": 5},
    "LongTuningKf": {"cato": "调节", "name": "纵向: FF增益", "desc": "LongTuningKf", "type": "int", "min": 0, "max": 200, "step": 5},
    "LongActuatorDelay": {"cato": "调节", "name": "纵向: 执行器延迟", "desc": "LongActuatorDelay", "type": "int", "min": 0, "max": 200, "step": 5},
    "RadarReactionFactor": {"cato": "调节", "name": "纵向: 雷达反应因子", "desc": "RadarReactionFactor", "type": "int", "min": 0, "max": 200, "step": 10},
    "VEgoStopping": {"cato": "调节", "name": "纵向: 车辆停止速度", "desc": "停止因子VEgoStopping，单位0.1m/s，低于此速度时判定为停车状态", "type": "int", "min": 1, "max": 100, "step": 5},
    "StoppingAccel": {"cato": "调节", "name": "纵向: 停车时的减速度", "desc": "StoppingAccel,单位0.01m/s^2,0表示使用各车型的默认值", "scale": 0.01, "type": "int", "min": -200, "max": 0, "step": 1},
    "StoppingDecelRate": {"cato": "调节", "name": "纵向: 停车时的减速率", "desc": "StoppingDecelRate,单位0.01m/s^2,0表示使用各车型的默认值", "scale": 0.01, "type": "int", "min": 0, "max": 200, "step": 1},
    "ComfortBrake": {"cato": "调节", "name": "纵向: 舒适制动减速度", "desc": "ComfortBrake,单位0.01m/s^2", "scale": 0.01, "type": "int", "min": 0, "max": 400, "step": 5},
    "StopDistanceCarrot": {"cato": "调节", "name": "纵向: 停车距离", "desc": "停车后距离前车的距离，单位为厘米", "unit": "cm", "type": "int", "min": 300, "max": 1000, "step": 10},
    "RedLightDistOffset": {"cato": "调节", "name": "纵向: 红灯停车偏移", "desc": "用于调整红灯停止线的距离偏移，如果红灯停车会超出停止线，调为负值，如果离停止线太远，调为正值", "unit": "dm", "type": "int", "min": -150, "max": 150, "step": 1},
    "DecelLimitVEgoMax": {"cato": "调节", "name": "减速: 限制减速度的最大车速", "desc": "DecelLimitVEgoMax,单位0.1m/s,0表示关闭减速度限制功能", "scale": 0.1, "type": "int", "min": 0, "max": 500, "step": 1},
    "DecelLimitAEgoMax": {"cato": "调节", "name": "减速: 限制减速度的最大值", "desc": "DecelLimitVEgoMax,单位0.01m/s^2,参数为负值", "scale": 0.01, "type": "int", "min": -350, "max": 0, "step": 1},
    "DecelLimitVEgoMin": {"cato": "调节", "name": "减速: 限制减速度的最小车速", "desc": "DecelLimitVEgoMin,单位0.1m/s", "scale": 0.1, "type": "int", "min": 0, "max": 500, "step": 1},
    "DecelLimitAEgoMin": {"cato": "调节", "name": "减速: 限制减速度的最小值", "desc": "DecelLimitAEgoMin,单位0.01m/s^2,参数为负值", "scale": 0.01, "type": "int", "min": -350, "max": 0, "step": 1},
    "SmoothStopMode": {"cato": "调节", "name": "纵向: 平滑停车模式", "desc": "平滑停车模式，0-不开启，1-模式1，2-模式2", "type": "int", "min": 0, "max": 5, "step": 1},
    "StartAccel": {"cato": "调节", "name": "纵向:起步加速度", "desc": "StartAccel,单位0.01m/s^2,0表示使用各车型的默认值", "scale": 0.01, "type": "int", "min": 0, "max": 200, "step": 5},
    "JLeadFactor3": {"cato": "调节", "name": "纵向: 加加速度前车因子", "desc": "x0.01", "type": "int", "min": 0, "max": 100, "step": 5},
    "GasSmoothTime": {"cato": "调节", "name": "纵向: 释放油门踏板后平滑加速度的时间", "desc": "在用户释放油门踏板后，对最大的加速度限制进行平滑", "scale": 0.1, "unit": "s", "type": "int", "min": 0, "max": 100, "step": 5},
    "CruiseMaxVals0": {"cato": "调节", "name": "加速:0km/h", "desc": "指定速度下所需加速度(x0.01m/s^2)", "type": "int", "min": 1, "max": 250, "step": 5},
    "CruiseMaxVals1": {"cato": "调节", "name": "加速:10km/h", "desc": "指定速度下所需加速度(x0.01m/s^2)", "type": "int", "min": 1, "max": 250, "step": 5},
    "CruiseMaxVals2": {"cato": "调节", "name": "加速:40km/h", "desc": "指定速度下所需加速度(x0.01m/s^2)", "type": "int", "min": 1, "max": 250, "step": 5},
    "CruiseMaxVals3": {"cato": "调节", "name": "加速:60km/h", "desc": "指定速度下所需加速度(x0.01m/s^2)", "type": "int", "min": 1, "max": 250, "step": 5},
    "CruiseMaxVals4": {"cato": "调节", "name": "加速:80km/h", "desc": "指定速度下所需加速度(x0.01m/s^2)", "type": "int", "min": 1, "max": 250, "step": 5},
    "CruiseMaxVals5": {"cato": "调节", "name": "加速:110km/h", "desc": "指定速度下所需加速度(x0.01m/s^2)", "type": "int", "min": 1, "max": 250, "step": 5},
    "CruiseMaxVals6": {"cato": "调节", "name": "加速:140km/h", "desc": "指定速度下所需加速度(x0.01m/s^2)", "type": "int", "min": 1, "max": 250, "step": 5},
    "MaxAngleFrames": {"cato": "调节", "name": "最大转角帧数", "desc": "89:默认, 仪表盘转向错误 85~87", "type": "int", "min": 80, "max": 100, "step": 1},
    "ShowDebugLog": {"cato": "显示", "name": "调试日志", "desc": "值的每个位代表一种日志,1-导航信息,2-变道请求,4-变道状态机,8-变道状态信息,如果要多个调试信息则相加", "type": "int", "min": 0, "max": 255, "step": 1},
    "ShowDebugUI": {"cato": "显示", "name": "调试信息", "desc": "", "type": "int", "min": 0, "max": 2, "step": 1},
    "ShowTpms": {"cato": "显示", "name": "胎压信息", "desc": "", "type": "int", "min": 0, "max": 3, "step": 1},
    "ShowDateTime": {"cato": "显示", "name": "时间信息", "desc": "0:无,1:时间/日期,2:仅时间,3:仅日期", "type": "int", "min": 0, "max": 3, "step": 1},
    "ShowPathEnd": {"cato": "显示", "name": "轨迹终点", "desc": "0:无,1:显示", "type": "int", "min": 0, "max": 1, "step": 1},
    "ShowDeviceState": {"cato": "显示", "name": "设备状态", "desc": "0:无,1:显示", "type": "int", "min": 0, "max": 1, "step": 1},
    "ShowLaneInfo": {"cato": "显示", "name": "车道信息", "desc": "-1:无,0:轨迹,1:轨迹+车道线,2:轨迹+车道线+路沿", "type": "int", "min": -1, "max": 2, "step": 1},
    "ShowRadarInfo": {"cato": "显示", "name": "雷达信息", "desc": "0:无,1:显示,2:相对位置,3:静止车辆", "type": "int", "min": 0, "max": 3, "step": 1},
    "ShowRouteInfo": {"cato": "显示", "name": "路线信息", "desc": "0:无,1:显示", "type": "int", "min": 0, "max": 1, "step": 1},
    "ShowPlotMode": {"cato": "显示", "name": "调试图表", "desc": "", "type": "int", "min": 0, "max": 10, "step": 1},
    "ShowCustomBrightness": {"cato": "显示", "name": "亮度比例", "desc": "", "type": "int", "min": 0, "max": 100, "step": 10},
    "ShowPathColorCruiseOff": {"cato": "轨迹", "name": "轨迹颜色：未开启巡航", "desc": "(+10:描边)0:红,1:橙,2:黄,3:绿,4:蓝,5:靛青,6:紫,7:棕,8:白,9:黑", "type": "int", "min": 0, "max": 19, "step": 1},
    "ShowPathMode": {"cato": "轨迹", "name": "轨迹模式：无车道线", "desc": "0:普通(推荐),1,2:矩形,3,4:^^,5,6:推荐,7,8:^^,9,10,11,12:平滑^^", "type": "int", "min": 0, "max": 15, "step": 1},
    "ShowPathColor": {"cato": "轨迹", "name": "轨迹颜色：无车道线", "desc": "(+10:描边)0:红,1:橙,2:黄,3:绿,4:蓝,5:靛青,6:紫,7:棕,8:白,9:黑", "type": "int", "min": 0, "max": 19, "step": 1},
    "ShowPathModeLane": {"cato": "轨迹", "name": "轨迹模式：有车道线", "desc": "0:普通(推荐),1,2:矩形,3,4:^^,5,6:推荐,7,8:^^,9,10,11,12:平滑^^", "type": "int", "min": 0, "max": 15, "step": 1},
    "ShowPathColorLane": {"cato": "轨迹", "name": "轨迹颜色：有车道线", "desc": "(+10:描边)0:红,1:橙,2:黄,3:绿,4:蓝,5:靛青,6:紫,7:棕,8:白,9:黑", "type": "int", "min": 0, "max": 19, "step": 1},
    "ShowPathWidth": {"cato": "轨迹", "name": "轨迹宽度比例(100%)", "desc": "", "type": "int", "min": 10, "max": 200, "step": 10},
    "CruiseOnDist": {"cato": "开始", "name": "大部分设置都可以点一下查看解释", "desc": "大部分设置都可以点一下查看解释", "type": "int", "min": 0, "max": 0, "step": 1},
    "YJlccaj": {"cato": "开始", "name": "设置方向盘按键(需重启生效)", "desc": "0：左键LCC开关,右键车距调节，1：右键LCC开关,左键车距调节，2：左键LCC开关,右键无功能，3：右键LCC开关,左键无功能，4：关闭所有按键功能", "type": "int", "min": 0, "max": 4, "step": 1},
    "YJlcc_break": {"cato": "开始", "name": "设置刹车取消LCC(需重启生效)", "desc": "0为刹车不取消LCC，1为刹车取消LCC", "type": "int", "min": 0, "max": 1, "step": 1},
    "YJsteerc": {"cato": "开始", "name": "设置转向特性", "desc": "0：准确度优先, 1：平滑度优先, 2：自动切换(暂时不能自动)", "type": "int", "min": 0, "max": 2, "step": 1},
    "YJcontrollervalue": {"cato": "开始", "name": "设置人机共驾控制系数", "desc": "5-30，越大人的权重越明显，不宜过小过大", "type": "int", "min": 5, "max": 30, "step": 1},
    "YJhighbeam": {"cato": "开始", "name": "设置一键爆闪", "desc": "0：不开启, 1：开启爆闪关闭自动远近光,2:开启爆闪和自动远近光", "type": "int", "min": 0, "max": 2, "step": 1},
    "YJhighbeamv": {"cato": "开始", "name": "设置爆闪次数", "desc": "设置多少闪几次", "type": "int", "min": 2, "max": 10, "step": 1},
    "YJlccnnpico": {"cato": "开始", "name": "设置LCC/NNP图标", "desc": "0：车道控制图标为LCC, 1：车道控制图标为NNP, 2：自动切换(暂时不能自动)", "type": "int", "min": 0, "max": 2, "step": 1},
    "YJminLongD": {"cato": "开始", "name": "┎设置原车混合纵向切换前车距离", "desc": "5-18：这四个选项共同决定切换原车纵向控制的条件,小于条件且同时满足才会切换", "type": "int", "min": 0, "max": 18, "step": 1},
    "YJminleadV": {"cato": "开始", "name": "┃设置原车混合纵向切换前车车速", "desc": "0-140：这四个选项共同决定切换原车纵向控制的条件,小于条件且同时满足才会切换", "type": "int", "min": 0, "max": 140, "step": 1},
    "YJminLongV": {"cato": "开始", "name": "┃设置原车混合纵向切换本车车速", "desc": "0-140：这四个选项共同决定切换原车纵向控制的条件,小于条件且同时满足才会切换", "type": "int", "min": 0, "max": 140, "step": 1},
    "YJminLongAg": {"cato": "开始", "name": "┗设置原车混合纵向切换方向角度", "desc": "0-360：这四个选项共同决定切换原车纵向控制的条件,小于条件且同时满足才会切换", "type": "int", "min": 0, "max": 360, "step": 1},
    "YJautoAccResume": {"cato": "开始", "name": "┎设置点下油门恢复ACC", "desc": "0：关闭, 1：打开,X(自动ACC恢复启动车速)速度以上轻点油门0.4秒自动恢复acc", "type": "int", "min": 0, "max": 1, "step": 1},
    "YJautoAccResumev": {"cato": "开始", "name": "┃设置点下油门恢复ACC最低车速", "desc": "5-120：上面选项X的值", "type": "int", "min": 5, "max": 120, "step": 1},
    "YJcrashswitch": {"cato": "开始", "name": "┗设置智能防碰撞恢复ACC", "desc": "0：关闭, 1：打开,在与前车距离小于碰撞风险距离会自动恢复acc防止碰撞", "type": "int", "min": 0, "max": 1, "step": 1},
    "YJlcc_auto_resume": {"cato": "开始", "name": "设置自动LCC恢复", "desc": "0：关闭, 1：打开", "type": "int", "min": 0, "max": 1, "step": 1},
    "YJlatoffset": {"cato": "开始", "name": "设置避让模式测试功能", "desc": "测试功能", "type": "int", "min": 0, "max": 10, "step": 1},
    "YJDynamicraderv": {"cato": "开始", "name": "┎设置AI智能调节车速", "desc": "基于道路车辆情况，AI全自动动态调节车速,0为关闭,1为开启", "type": "int", "min": 0, "max": 1, "step": 1},
    "YJDyvpoff": {"cato": "开始", "name": "┃设置AI智能设定车速百分比", "desc": "0-100：超过设定车速百分比的AI车速无效", "type": "int", "min": 0, "max": 100, "step": 1},
    "YJDyvoff": {"cato": "开始", "name": "┗设置AI智能设定车速上限", "desc": "50-130：超过这个车速AI车速无效", "type": "int", "min": 50, "max": 130, "step": 1},
    "AutoCurveSpeedLowerLimit": {"cato": "速度", "name": "弯道: 转弯最低降速限制", "desc": "用于限制视觉转弯降速和地图转弯降速的最小速度", "type": "int", "min": 0, "max": 200, "step": 1},
    "AutoCurveSpeedFactor": {"cato": "速度", "name": "弯道: 降速弯道曲率系数(100%)", "desc": "模型预测横摆角速度*此系数，系数越大降速越多", "type": "int", "min": 50, "max": 300, "step": 1},
    "AutoCurveSpeedAggressiveness": {"cato": "速度", "name": "弯道: 降速横向加速度系数(100%)", "desc": "目标横向加速度*此系数，系数越小降速越多", "type": "int", "min": 50, "max": 300, "step": 1},
    "AutoCurveSpeedFactorH": {"cato": "速度", "name": "高速: 降速弯道曲率系数(100%)", "desc": "模型预测横摆角速度*此系数，系数越大降速越多", "type": "int", "min": 50, "max": 300, "step": 1},
    "AutoCurveSpeedAggressivenessH": {"cato": "速度", "name": "高速: 降速横向加速度系数(100%)", "desc": "目标横向加速度*此系数，系数越小降速越多", "type": "int", "min": 50, "max": 300, "step": 1},
    "AutoRoadSpeedLimitOffset": {"cato": "速度", "name": "道路限速偏移", "desc": "-1:不启用(如果不想道路限速生效,设置为-1), 其他值:限速=道路限速+此偏移值", "type": "int", "min": -1, "max": 100, "step": 1},
    "AutoRoadSpeedAdjust": {"cato": "速度", "name": "自动调整道路限速", "desc": "当道路限速发生变化时，按此比例平滑调整到新限速,<0时，则用限速*测速点安全系数或限速+偏移", "type": "int", "min": -1, "max": 100, "step": 5},
    "AutoNaviSpeedCtrlEnd": {"cato": "速度", "name": "测速点减速结束点(6秒)", "desc": "设置减速完成点, 数值越大减速越提前完成", "type": "int", "min": 3, "max": 20, "step": 1},
    "AutoNaviSpeedCtrlMode": {"cato": "速度", "name": "导航限速控制模式", "desc": "0:关闭, 1:测速摄像头, 2:+减速带, 3:+移动测速", "type": "int", "min": 0, "max": 3, "step": 1},
    "AutoNaviSpeedDecelRate": {"cato": "速度", "name": "测速点减速率m/s²", "desc": "数值越小, 越早开始减速", "scale": 0.01, "type": "int", "min": 10, "max": 200, "step": 10},
    "AutoNaviSpeedSafetyFactor": {"cato": "速度", "name": "测速点安全系数(105%)", "desc": "(1)测速摄像头限速值的比例系数，限速=摄像头限速值*比例,(2)在特定条件下也作用于道路限速的计算，在Auto speed up中使用", "type": "int", "min": 80, "max": 120, "step": 1},
    "AutoNaviSpeedBumpTime": {"cato": "速度", "name": "减速带时间距离(1秒)", "desc": "", "type": "int", "min": 1, "max": 50, "step": 1},
    "AutoNaviSpeedBumpSpeed": {"cato": "速度", "name": "减速带通过速度(35Km/h)", "desc": "", "type": "int", "min": 10, "max": 100, "step": 5},
    "AutoNaviCountDownMode": {"cato": "速度", "name": "导航倒计时模式", "desc": "0:关闭, 1:转向+摄像头, 2:转向+摄像头+减速带", "type": "int", "min": 0, "max": 2, "step": 1},
    "TurnSpeedControlMode": {"cato": "速度", "name": "转弯速度控制模式", "desc": "0:关闭, 1:视觉, 2:视觉+路线, 3:路线", "type": "int", "min": 0, "max": 3, "step": 1},
    "MapTurnSpeedFactor": {"cato": "速度", "name": "地图转弯速度系数(100%)", "desc": "在使用地图转弯速度时，实际转弯速度=地图速度*x%，在转弯速度控制模式为2或3时生效", "type": "int", "min": 50, "max": 300, "step": 5},
    "AutoTurnControl": {"cato": "速度", "name": "ATC: 自动转弯控制", "desc": "0:无, 1:变道, 2:变道+减速, 3:减速", "type": "int", "min": 0, "max": 3, "step": 1},
    "AutoTurnControlSpeedTurn": {"cato": "速度", "name": "ATC: 转弯速度", "desc": "0:无, 转弯速度", "type": "int", "min": 0, "max": 100, "step": 1},
    "AutoTurnControlTurnEnd": {"cato": "速度", "name": "ATC: 转弯结束时间", "desc": "距离=速度*时间", "type": "int", "min": 0, "max": 30, "step": 1},
    "AutoTurnMapChange": {"cato": "速度", "name": "ATC 自动地图切换", "desc": "", "type": "int", "min": 0, "max": 1, "step": 1},
    "RoadType": {"cato": "导航", "name": "手动设置道路类型", "desc": "-2:从导航获取(>=85快速路,>=100高速,公路类型由导航决定),-1:自动(<85km/h公路,>=85快速路,>=100高速)，0:高速(无应急车道) 1:高速(有应急车道), >=2:其它道路", "type": "int", "min": -10, "max": 100, "step": 1},
    "SameSpiCamFilter": {"cato": "导航", "name": "过滤相同测速数据", "desc": "0:关闭, 1:打开", "type": "int", "min": 0, "max": 1, "step": 1},
    "StockBlinkerCtrl": {"cato": "导航", "name": "外接控制原车转向拔杆", "desc": "0:关闭, 1:打开", "type": "int", "min": 0, "max": 1, "step": 1},
    "ExtBlinkerCtrlTest": {"cato": "导航", "name": "外接控制器自检", "desc": "0:关闭, 1:打开", "type": "int", "min": 0, "max": 1, "step": 1},
    "BlinkerMode": {"cato": "导航", "name": "手动打灯控制模式", "desc": "0:自动,低于变道速度时执行转弯意图, 1:仅变道", "type": "int", "min": 0, "max": 1, "step": 1},
    "LaneStabTime": {"cato": "导航", "name": "车道数稳定时间(50x0.1s)", "desc": "当检测车道数稳定时间超过设定值后，则认为已经稳定，单位为0.1秒", "type": "int", "min": 5, "max": 100, "step": 1},
    "BsdDelayTime": {"cato": "导航", "name": "后盲区有车延时(10x0.1s)", "desc": "当后盲区有车信号消失后，经过延时的秒数后允许变道", "type": "int", "min": 0, "max": 100, "step": 1},
    "SideBsdDelayTime": {"cato": "导航", "name": "侧前方有车延时(10x0.1s)", "desc": "当侧前方有车信号消失后，经过延时的秒数后允许变道", "type": "int", "min": 0, "max": 100, "step": 1},
    "SideRelDistTime": {"cato": "导航", "name": "侧前方有车变道相对距离(10x0.1s)", "desc": "当与侧前方车辆相对距离小于本车速度x时间时不允许变道，单位0.1秒", "type": "int", "min": 0, "max": 50, "step": 1},
    "SidevRelDistTime": {"cato": "导航", "name": "侧前方有车变道等效距离(5x0.1s)", "desc": "侧前方车辆速度x3+相对距离小于本车速度x(时间+3)时，不允许变道，单位0.1秒", "type": "int", "min": 0, "max": 50, "step": 1},
    "SideRadarMinDist": {"cato": "导航", "name": "侧面最小雷达距离(0m)", "desc": "在左右两侧的车道上，忽略小于此雷达探测距离的车辆，单位为0.1m", "type": "int", "min": -50, "max": 100, "step": 1},
    "AutoForkDistOffsetH": {"cato": "导航", "name": "H 提前靠边行驶距离(2000m)", "desc": "在距离匝道口多少米时开始变道到最侧面车道，设置为0则不提前变道", "type": "int", "min": 0, "max": 5000, "step": 5},
    "AutoEnTurnNewLaneTimeH": {"cato": "导航", "name": "H 出现新车道判定时间(30*0.1s)", "desc": "车辆已在最侧边车道，若新车道出现的时间超过设置值后允许再次变道，单位0.1s，推荐值5秒，0 关闭", "type": "int", "min": 0, "max": 300, "step": 1},
    "AutoDoForkDecalDistH": {"cato": "导航", "name": "H 进匝道减速距离偏移(80m)", "desc": "在距离匝道口多少米时开始减速，软件根据速度计算的距离加上此偏移为实际距离", "type": "int", "min": 0, "max": 500, "step": 5},
    "AutoDoForkBlinkerDistH": {"cato": "导航", "name": "H 进匝道打灯距离偏移(30m)", "desc": "在距离匝道口多少米时开始打转身灯准备变道，但不是一定会立即变道，还需要等匝道出现的条件成立，软件根据速度计算的距离加上此偏移为实际距离", "type": "int", "min": 0, "max": 200, "step": 2},
    "AutoDoForkNavDistH": {"cato": "导航", "name": "H 进匝道转向距离(50m)", "desc": "在距离导航匝道口小于多少米时开始变道进入匝道，此距离为绝对距离，0-不生效", "type": "int", "min": 0, "max": 200, "step": 1},
    "AutoForkDecalRateH": {"cato": "导航", "name": "H 进匝道前降速比率(80%)", "desc": "在进匝道口把车速降至道路限速的比率,0表示关闭此功能", "type": "int", "min": 0, "max": 100, "step": 5},
    "AutoForkSpeedMinH": {"cato": "导航", "name": "H 进匝道最低速度", "desc": "在进匝道口前允许把车速降至的最低速度，低于此速度时则不再继续降低", "type": "int", "min": 0, "max": 100, "step": 5},
    "AutoKeepForkSpeedH": {"cato": "导航", "name": "H 进匝道保持速度时间(5s)", "desc": "进了匝道口后保持当前速度行驶的时间，0-关闭", "type": "int", "min": 0, "max": 60, "step": 1},
    "AutoForkDistOffset": {"cato": "导航", "name": "L 提前靠边行驶距离(30m)", "desc": "在距离公路分叉口多少米时开始变道到最侧面车道，设置为0则不提前变道", "type": "int", "min": 0, "max": 2000, "step": 5},
    "AutoEnTurnNewLaneTime": {"cato": "导航", "name": "L 出现新车道判定时间(30*0.1s)", "desc": "车辆已在最侧边车道，若新车道出现的时间超过设置值后允许再次变道，单位0.1s，推荐值5秒，0 关闭", "type": "int", "min": 0, "max": 300, "step": 1},
    "AutoDoForkDecalDist": {"cato": "导航", "name": "L 进匝道减速距离偏移(20m)", "desc": "在距离公路分叉口多少米时开始减速，软件根据速度计算的距离加上此偏移为实际距离", "type": "int", "min": 0, "max": 500, "step": 5},
    "AutoDoForkBlinkerDist": {"cato": "导航", "name": "L 进匝道打灯距离偏移(15m)", "desc": "在距离公路分叉口多少米时提前打转向灯准备变道，但不是一定会立即变道，还需要等分叉口出现的条件成立，软件根据速度计算的距离加上此偏移为实际距离", "type": "int", "min": 0, "max": 200, "step": 1},
    "AutoDoForkNavDist": {"cato": "导航", "name": "L 进匝道转向距离(20m)", "desc": "在距离导航匝道口小于多少米时开始变道进入匝道，此距离为绝对距离，0-不生效", "type": "int", "min": 0, "max": 200, "step": 1},
    "AutoForkDecalRate": {"cato": "导航", "name": "L 进匝道前降速比率(80%)", "desc": "在进公路分叉口时把车速降至道路限速的比率,0表示关闭此功能", "type": "int", "min": 0, "max": 100, "step": 5},
    "AutoForkSpeedMin": {"cato": "导航", "name": "L 进匝道最低速度", "desc": "在进公路分叉口时前允许把车速降至的最低速度，低于此速度时则不再继续降低", "type": "int", "min": 0, "max": 100, "step": 5},
    "AutoKeepForkSpeed": {"cato": "导航", "name": "L 进匝道保持速度时间(5s)", "desc": "进了分叉口后保持当前速度行驶的时间，0-关闭", "type": "int", "min": 0, "max": 60, "step": 1},
    "AutoTurnDistOffset": {"cato": "导航", "name": "ATC 自动转弯距离偏移(0m)", "desc": "提前自动转弯的距离，一般为0，仅针对转弯类型(非变道)", "type": "int", "min": -100, "max": 200, "step": 1},
    "AutoTurnInNotRoadEdge": {"cato": "导航", "name": "ATC 非侧边车道允许变道", "desc": "0-不允许在非侧边车道自动变道，1-允许", "type": "int", "min": 0, "max": 1, "step": 1},
    "ContinuousLaneChange": {"cato": "导航", "name": "ATC 允许连续变道", "desc": "0-关闭，1-允许连续变多条车道进行靠边", "type": "int", "min": 0, "max": 1, "step": 1},
    "ContinuousLaneChangeCnt": {"cato": "导航", "name": "ATC 允许连续变道次数(x+1)", "desc": "允许连续变道的次数,x+1次", "type": "int", "min": 0, "max": 4, "step": 1},
    "ContinuousLaneChangeInterval": {"cato": "导航", "name": "ATC 连续变道间隔(2秒)", "desc": "变道后允许再次变道的时间间隔(秒)", "type": "int", "min": 0, "max": 30, "step": 1},
    "AutoTurnLeft": {"cato": "导航", "name": "ATC 允许自动左变道", "desc": "0-需要驾驶员打左转向灯变道, 1-允许自动左变道", "type": "int", "min": 0, "max": 1, "step": 1},
    "AutoUpRoadLimit": {"cato": "导航", "name": "提高60以下的公路限速", "desc": "0-关闭，1-当普通公路限速低于60km/h时，会把道路限速加上提速偏移值", "type": "int", "min": 0, "max": 1, "step": 1},
    "AutoUpRoadLimit40KMH": {"cato": "导航", "name": "40以下公路提速(15km/h)", "desc": "允许提高限速时，会把道路限速加上此提速偏移值", "type": "int", "min": 0, "max": 50, "step": 1},
    "AutoUpHighwayRoadLimit": {"cato": "导航", "name": "提高60以下的高速限速", "desc": "0-关闭，1-当高速公路限速低于60km/h时，会把道路限速加上提速偏移值", "type": "int", "min": 0, "max": 1, "step": 1},
    "AutoUpHighwayRoadLimit40KMH": {"cato": "导航", "name": "40以下高速提速(20km/h)", "desc": "允许提高限速时，会把道路限速加上此提速偏移值", "type": "int", "min": 0, "max": 50, "step": 1},
    "BlindspotRadarEnable": {"cato": "融合", "name": "毫米波点目标成排判定", "desc": "1:开启(默认) 0:关闭. 关闭后不再用毫米波点目标判定邻道成排车辆, 只保留车机SR侧前车判定", "type": "int", "min": 0, "max": 1, "step": 1},
    "BlindspotSREnable": {"cato": "融合", "name": "车机SR 侧前车判定", "desc": "1:开启(默认) 0:关闭. 关闭后不再使用车机SR(8892)目标做侧前车判定, 只保留毫米波点判定", "type": "int", "min": 0, "max": 1, "step": 1},
    "SRLidarLatDist": {"cato": "融合", "name": "车机SR-虚拟激光雷达 横向距离", "desc": "SR侧前车的横向窗口外边界: 范围 2.0~8.0m; 内边界固定 1.0m。只影响SR侧前车判定, 不影响雷达点判定", "type": "int", "min": 20, "max": 80, "step": 2, "scale": 0.1, "unit": "m"},
    "SRLidarLongDist": {"cato": "融合", "name": "车机SR-虚拟激光雷达 纵向距离", "desc": "SR侧前车的最远纵向距离: 范围 5~50m; 超过该距离的邻道车不再阻挡变道。只影响SR侧前车", "type": "int", "min": 5, "max": 50, "step": 1, "scale": 1, "unit": "m"},
    "StockLcJudge": {"cato": "融合", "name": "调用原车变道判断", "desc": "0:关闭, 1:开启. 开启后变道前先模拟挡杆询问原车LCC是否放行, 原车同意才执行变道; 关闭则不干预变道(保持原有行为)", "type": "int", "min": 0, "max": 1, "step": 1},
    "StockLcJudgeManual": {"cato": "融合", "name": "手动打灯原车判断介入", "desc": "0:手动打灯变道不询问原车, 直接执行(原有行为); 1:手动打灯变道也先询问原车, 原车同意才执行", "type": "int", "min": 0, "max": 1, "step": 1},
    "StockLcJudgeMinSpeed": {"cato": "融合", "name": "低于车速不询问", "desc": "0:关闭此限制(任何车速都询问原车); 5-120:车速低于该值时不询问原车, 直接执行变道", "unit": "km/h", "type": "int", "min": 0, "max": 120, "step": 5},
    "LateralAvoidMode": {"cato": "融合", "name": "总开关", "desc": "0:关闭, 1:开启. 开启后各场景再按自身开关工作; 关闭则完全不介入横向路径", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidPanel": {"cato": "融合", "name": "中文调试面板", "desc": "1:屏幕左侧中部显示中文调试区, 每个场景一行(卡在哪一步一目了然); 0:不显示. 总开关关闭时也不显示", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidPanelY": {"cato": "融合", "name": "调试面板纵向位置%", "desc": "面板顶部的纵向位置, 占屏幕高度百分比. 越小越靠上(建议10~40)", "type": "int", "min": 5, "max": 80, "step": 1},
    "LateralAvoidS01": {"cato": "融合", "name": "S01 静止车绕行", "desc": "0:关闭, 1:开启. 本车道前方静止/极慢车(<=11km/h, 12~60m)时绕行, 30~130km/h", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS01Offset": {"cato": "融合", "name": "├─ S01 偏移量", "desc": "目标偏移, 实际会被车道余量限制", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS01Dir": {"cato": "融合", "name": "└─ S01 方向", "desc": "-1:左, 0:自动(躲开障碍/选更宽一侧), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidS02": {"cato": "融合", "name": "S02 高速慢车绕行", "desc": "0:关闭, 1:开启. 前车在动但明显更慢(慢4m/s以上, 25~80m)时绕行", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS02Offset": {"cato": "融合", "name": "├─ S02 偏移量", "desc": "目标偏移, 实际会被车道余量限制", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS02Dir": {"cato": "融合", "name": "└─ S02 方向", "desc": "-1:左, 0:自动(躲开前车/选更宽一侧), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidS03": {"cato": "融合", "name": "S03 跟车错位", "desc": "0:关闭, 1:开启. 高于30km/h跟随前车(15~50m)时做小幅错位", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS03Offset": {"cato": "融合", "name": "├─ S03 偏移量", "desc": "错位幅度, 建议20~50cm", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS03Dir": {"cato": "融合", "name": "├─ S03 方向", "desc": "-1:左, 0:自动(躲开前车/选更宽一侧), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidS03Auto": {"cato": "融合", "name": "└─ S03 自动方向策略", "desc": "1:躲开前车优先, 0:选更宽一侧优先(仅 Dir=0 时有效)", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS04": {"cato": "融合", "name": "S04 并行大车防守", "desc": "0:关闭, 1:开启. 与邻道车辆并排(<=14m)时向另一侧留余量", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS04Offset": {"cato": "融合", "name": "├─ S04 偏移量", "desc": "防守偏移量, 建议20~40cm", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS04Dir": {"cato": "融合", "name": "└─ S04 方向", "desc": "-1:左, 0:自动(远离并排车), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidS05": {"cato": "融合", "name": "S05 前车压线防守", "desc": "0:关闭, 1:开启. 前车骑线/压线(|横向偏移|>0.5m)时向相反侧留余量", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS05Offset": {"cato": "融合", "name": "├─ S05 偏移量", "desc": "防守偏移量, 建议20~35cm", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS05Dir": {"cato": "融合", "name": "└─ S05 方向", "desc": "-1:左, 0:自动(脱离前车所在侧), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidS07": {"cato": "融合", "name": "S07 邻道切入避让", "desc": "0:关闭, 1:开启. 邻道车切入本车道(<=25m)时向另一侧反偏", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS07Offset": {"cato": "融合", "name": "├─ S07 偏移量", "desc": "反偏幅度; 反偏侧不安全时会放弃本轮全部偏移", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS07Dir": {"cato": "融合", "name": "└─ S07 方向", "desc": "-1:左, 0:自动(远离切入车来源侧), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidS09": {"cato": "融合", "name": "S09 弯道内绕行", "desc": "0:关闭, 1:开启. 与S01同判据, 但只在过弯(曲率>=50km/h)时介入", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS09Offset": {"cato": "融合", "name": "├─ S09 偏移量", "desc": "目标偏移, 实际会被车道余量限制. 默认与 S01 一致(弯道内不再变小)", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS09Dir": {"cato": "融合", "name": "└─ S09 方向", "desc": "-1:左, 0:自动(躲开障碍/选更宽一侧), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidS10": {"cato": "融合", "name": "S10 窄目标加余量", "desc": "0:关闭, 1:开启. 前车是行人/摩托/自行车时多留余量, 需类型识别=1", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS10Offset": {"cato": "融合", "name": "├─ S10 偏移量", "desc": "目标偏移, 实际受车道余量+类型余量限制", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS10Dir": {"cato": "融合", "name": "└─ S10 方向", "desc": "-1:左, 0:自动(远离目标), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidS12": {"cato": "融合", "name": "S12 窄道通过", "desc": "0:关闭, 1:开启. 车道宽2.6~3.0m时沿更宽一侧留余量(偏置型)", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidS12Offset": {"cato": "融合", "name": "├─ S12 偏移量", "desc": "沿边偏置量, 建议20~35cm", "unit": "cm", "type": "int", "min": 0, "max": 150, "step": 5},
    "LateralAvoidS12Dir": {"cato": "融合", "name": "└─ S12 方向", "desc": "-1:左, 0:自动(选更宽一侧), 1:右", "type": "int", "min": -1, "max": 1, "step": 1},
    "LateralAvoidDebugMode": {"cato": "融合", "name": "注入测试", "desc": "1:固定偏移注入, 仅用于验证注入链路, 车辆移动后自动失效, 正常驾驶请置0", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidDebug": {"cato": "融合", "name": "注入测试偏移(cm)", "desc": "(-)左偏, (+)右偏, 仅注入测试=1时有效", "type": "int", "min": -150, "max": 150, "step": 5},
    "LateralAvoidMaxRate": {"cato": "融合", "name": "变化率上限", "desc": "横向偏移每秒最大变化量, 越小越柔和, 越大越果断", "unit": "cm/s", "type": "int", "min": 5, "max": 200, "step": 5},
    "LateralAvoidTypeFilter": {"cato": "融合", "name": "车辆类型识别", "desc": "1:使用雷达类型(参照 radar_speed_lib): 行人/自行车多留余量, S03/S04 跳过明确的小车", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidBigOnly": {"cato": "融合", "name": "S03/S04 只避大车", "desc": "1:雷达明确判定为小车/行人/摩托时不避让(大车/未知照常), 需类型识别=1", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidSwap": {"cato": "融合", "name": "S01/S02 换边", "desc": "1:障碍居中且首选侧不安全时换到另一侧, 0:直接放弃不绕", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidCross": {"cato": "融合", "name": "S01/S02 允许压线", "desc": "1:偏移可借用邻道(最多超出车道余量0.4m, 受道路边界限制), 0:严格留在本车道", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidFlip": {"cato": "融合", "name": "方向翻转", "desc": "若实车发现避让方向左右相反, 打开此项即可(整方案统一翻转)", "type": "int", "min": 0, "max": 1, "step": 1},
    "LateralAvoidUseLatPlan": {"cato": "融合", "name": "横向曲率源", "desc": "0:一律用e2e曲率(避让/路径偏移只在UI显示, 方向盘不动); 1:仅避让时改用MPC曲率(默认); 2:避让或路径偏移非0时改用MPC(让路径偏移在laneless下也生效); 3:无条件改用MPC(仅用于对比手感)", "type": "int", "min": 0, "max": 3, "step": 1},
}

# 基础开关 / 驾驶性格 / 其它遗留项
EXTRA_DEFS = {
    "OpenpilotEnabledToggle": {"cato": "基础", "name": "启用 openpilot", "desc": "使用 openpilot 的自适应巡航和车道保持辅助。驾驶时需全程保持注意力，车辆断电后生效。", "type": "bool"},
    "ExperimentalMode": {"cato": "基础", "name": "实验模式", "desc": "启用车端实验功能（如端到端纵向控制）。", "type": "bool"},
    "DisengageOnAccelerator": {"cato": "基础", "name": "踩油门解除", "desc": "开启后踩下油门踏板会解除 openpilot。", "type": "bool"},
    "IsLdwEnabled": {"cato": "基础", "name": "车道偏离预警", "desc": "未打转向灯且车速高于 50km/h 偏离车道时提醒。", "type": "bool"},
    "AlwaysOnDM": {"cato": "基础", "name": "常开驾驶员监控", "desc": "未启用 openpilot 时也进行驾驶员监控。", "type": "bool"},
    "RecordFront": {"cato": "基础", "name": "记录并上传驾驶员摄像头", "desc": "上传驾驶员摄像头数据，用于改进监控算法。", "type": "bool"},
    "RecordAudio": {"cato": "基础", "name": "记录并上传麦克风音频", "desc": "行车记录视频中将包含车内声音。", "type": "bool"},
    "IsMetric": {"cato": "基础", "name": "使用公制单位", "desc": "速度以 km/h 显示，否则显示 mph。", "type": "bool"},
    "LongitudinalPersonality": {"cato": "基础", "name": "驾驶性格", "desc": "0:激进, 1:标准, 2:舒适, 3:更舒适", "type": "enum", "values": ["0", "1", "2", "3"]},
    "YJForceAccEnabled": {"cato": "其它", "name": "智驾启动请求", "desc": "1 为触发，单次请求。", "type": "enum", "values": ["0", "1", "2", "3"]},
    "YJForceAccSetSpeed": {"cato": "其它", "name": "智驾请求设定车速", "desc": "1 为触发，单次请求。", "type": "int", "min": 0, "max": 130, "step": 1},
    "YJForceAccSetSpeedOffset": {"cato": "其它", "name": "智驾请求加减车速", "desc": "-50~50 为触发，单次请求。", "type": "int", "min": -50, "max": 50, "step": 1},
    "YJDefaultCruiseKph": {"cato": "巡航", "name": "定速：op 目标车速", "desc": "本车 Neta 纵向目标速度。写入 0x193 SetSpeed(b4) 与本地定速兜底环；优先级：/tmp/yj_lon_set_kph(SSH 临时覆盖,空则忽略) > 本项 > 60 兜底。改完 1 秒内生效，不用重启。范围 20~130。", "type": "int", "min": 20, "max": 130, "step": 1, "scale": 1, "unit": " km/h"},
    "YJForceTurnSignal": {"cato": "其它", "name": "智驾请求转向灯变道", "desc": "1 左, 2 右, 3 停止，单次请求。", "type": "int", "min": 0, "max": 3, "step": 1},
    "YJForceFanEnabled": {"cato": "其它", "name": "风扇控制请求", "desc": "0 自动控制, 1 参数控制。", "type": "enum", "values": ["0", "1"]},
    "YJForceFanSpeed": {"cato": "其它", "name": "风扇设定转速", "desc": "0~100 的整数。", "type": "int", "min": 30, "max": 100, "step": 1},
    "YJForceFlashCount": {"cato": "其它", "name": "远光灯爆闪次数", "desc": "0=关闭", "type": "int", "min": 0, "max": 100, "step": 1},
    "YJForceFlashFreq": {"cato": "其它", "name": "远光灯爆闪间隔", "desc": "单位 ms。", "type": "int", "min": 0, "max": 3000, "step": 1},
    "NewLaneWidthDiff": {"cato": "导航", "name": "ATC 新车道出现标准(0.8m)", "desc": "当侧面的车道在1秒内的宽度增加这个宽度时，则认为有新车道出现，推荐设置0.8m，1代表0.1m", "type": "int", "min": 2, "max": 10, "step": 1},
    # ---- 盲区/雷达时间窗：amap_navi 实际读取，原来只写在 nav_params.json 里，网页改不到 ----
    "DisableBlindSpot": {"cato": "融合", "name": "关闭全部盲区", "desc": "0:正常使用盲区(雷达/摄像头/车身/实线); 1:全部关闭, 变道不再被盲区拦截. 排查误挡时临时用", "type": "bool"},
    "DynamicBlindRange": {"cato": "融合", "name": "动态盲区模式", "desc": "0:用 App 报的原始盲区位; 1:改用本车雷达侧向目标动态判定(配合 DynamicBlindDistance)", "type": "int", "min": 0, "max": 1, "step": 1},
    "DynamicBlindDistance": {"cato": "融合", "name": "动态盲区距离", "desc": "动态盲区模式下, 侧向目标小于该距离才算盲区; 0 表示不按距离过滤", "unit": "m", "type": "int", "min": 0, "max": 100, "step": 1},
    "DynamicExperimentalSpeed": {"cato": "融合", "name": "动态实验速度偏移", "desc": "动态盲区实验项, 单位 km/h, 可为负", "unit": "km/h", "type": "int", "min": -50, "max": 50, "step": 1},
    "DynamicExperimentalLatA": {"cato": "融合", "name": "动态实验横向加速度", "desc": "动态盲区实验项, 单位 0.1m/s^2, 可为负", "type": "int", "min": -50, "max": 50, "step": 1},
    "LaneLineDelayTime": {"cato": "融合", "name": "实线消抖延时(10x0.1s)", "desc": "App 报的实线要持续这么久才认定, 断流后也要这么久才清除. 越大越稳但反应越慢", "type": "int", "min": 0, "max": 50, "step": 1},
    "LidarBsdDelayTime": {"cato": "融合", "name": "雷达盲区消抖延时(10x0.1s)", "desc": "雷达目标消失后维持盲区的时间, 单位 0.1s", "type": "int", "min": 0, "max": 50, "step": 1},
    "LidarFrontVDistTime": {"cato": "融合", "name": "前雷达纵向速度时间窗(-50x0.1s)", "desc": "前侧雷达纵向速度判定时间窗, 单位 0.1s, 可为负(默认 -5.0s)", "type": "int", "min": -200, "max": 100, "step": 5},
    "LidarFrontVRelDistTime": {"cato": "融合", "name": "前雷达相对速度时间窗(40x0.1s)", "desc": "前侧雷达相对速度判定时间窗, 单位 0.1s", "type": "int", "min": -100, "max": 100, "step": 5},
    "LidarBehindVDistTime": {"cato": "融合", "name": "后雷达纵向速度时间窗(-100x0.1s)", "desc": "后侧雷达纵向速度判定时间窗, 单位 0.1s, 可为负(默认 -10.0s)", "type": "int", "min": -200, "max": 100, "step": 5},
    "LidarBehindVRelDistTime": {"cato": "融合", "name": "后雷达相对速度时间窗(40x0.1s)", "desc": "后侧雷达相对速度判定时间窗, 单位 0.1s", "type": "int", "min": -100, "max": 100, "step": 5},
    "AtcResumeDelay": {"cato": "导航", "name": "ATC 恢复延时", "desc": "自动变道被中断后, 隔这么久才允许再次触发", "unit": "s", "type": "int", "min": 0, "max": 30, "step": 1},
    "AtcResumeCnt": {"cato": "导航", "name": "ATC 恢复次数", "desc": "连续自动变道允许的最大恢复次数", "type": "int", "min": 0, "max": 20, "step": 1},
    "modelid": {"cato": "其它", "name": "模型选择", "desc": "-1:默认模型, 0:TR16, 1:DTR, 2:Firehose, 3:GWM, 4:PP, 5:DS, 6:DSv2, 7:WMI, 8:CD210。暂时无效。", "type": "enum", "values": ["-1", "0", "1", "2", "3", "4", "5", "6", "7", "8"]},
    "device_go_off_road": {"cato": "设备", "name": "设备状态", "desc": "0=在线, 1=离线, 2=重启, 3=关机。", "type": "enum", "values": ["0", "1", "2", "3"]},
}

CONFIG_DEFS.update(EXTRA_DEFS)
# ---- 7000 端口 apilot.json 合并（横向核心参数）----
APILOT_DEFS = {
    "LateralTorqueKd": {"cato": "7000-转向调节", "name": "_LateralTorqueKd*0.01", "desc": "", "type": "int", "min": 0, "max": 10000, "step": 10},
    "CarrotLatControl": {"cato": "7000-转向调节", "name": "*胡萝卜转向控制", "desc": "0:Default, 1:胡萝卜控制", "type": "int", "min": 0, "max": 90, "step": 1},
    "LatMpcPathCost": {"cato": "7000-转向调节", "name": "*LATMPC.PathCost", "desc": "路径跟随权重，高则优先路径。", "type": "int", "min": 0, "max": 500, "step": 10},
    "LatMpcAccelCost": {"cato": "7000-转向调节", "name": "*LATMPC.AccelCost", "desc": "横向加速度限制，低则增加敏捷性减少稳定性", "type": "int", "min": 0, "max": 500, "step": 10},
    "LatMpcJerkCost": {"cato": "7000-转向调节", "name": "*LATMPC.JerkCost", "desc": "降低则允许快速转向，减少平顺感", "type": "int", "min": 0, "max": 200, "step": 1},
    "LatMpcSteeringRateCost": {"cato": "7000-转向调节", "name": "*LATMPC.SteerRateCost", "desc": "转向变化率限制，降低则转向更积极", "type": "int", "min": 0, "max": 1000, "step": 100},
    "ModelActuatorDelay": {"cato": "7000-转向调节", "name": "*ModelActuatorDelay", "desc": "模型延迟值，调节弯道进入时机", "scale": 0.01, "type": "int", "min": 1, "max": 300, "step": 1},
    "CruiseButtonTest1": {"cato": "7000-按钮设置", "name": "巡航按钮连发发送", "desc": "速度按钮信号 发送限制时间,非纵向控制时使用", "type": "int", "min": 1, "max": 20, "step": 1},
    "CruiseButtonTest2": {"cato": "7000-按钮设置", "name": "巡航按钮连发休息", "desc": "速度按钮信号 发送 休息时间, 非纵向控制时使用", "type": "int", "min": 1, "max": 200, "step": 1},
    "CruiseButtonTest3": {"cato": "7000-按钮设置", "name": "巡航按钮连发连续发送", "desc": "速度按钮信号 连续次数, 非纵向控制时使用", "type": "int", "min": 1, "max": 20, "step": 1},
    "AutoCruiseControl": {"cato": "7000-启动", "name": "自动巡航控制(HKG only)", "desc": "1:SOFTHOLD, Auto Cruise, 2:SoftHold错误时", "type": "int", "min": 0, "max": 3, "step": 1},
    "AutoGasTokSpeed": {"cato": "7000-启动", "name": "自动巡航: 油门轻踩 速度", "desc": "该速度以上才工作", "type": "int", "min": 0, "max": 200, "step": 5},
    "AutoEngage": {"cato": "7000-启动", "name": "自动接入", "desc": "1:SteerEnable, 2:Steer,Cruise Enable", "type": "int", "min": 0, "max": 2, "step": 1},
    "MapboxStyle": {"cato": "7000-启动", "name": "地图盒子 样式", "desc": "", "type": "int", "min": 0, "max": 2, "step": 1},
    "DisableMinSteerSpeed": {"cato": "7000-启动", "name": "低速转向限制解除", "desc": "低速转向不工作时, SMDPS装载车辆", "type": "int", "min": 0, "max": 1, "step": 1},
    "SpeedFromPCM": {"cato": "7000-启动", "name": "PCM车辆速度控制(原厂SCC)", "desc": "1:按钮连发不使用(车辆速度), 0: 弯道/摄像头 减速 + OPLong, 2: 弯道/摄像头 减速, 3:Honda/Toyota", "type": "int", "min": 0, "max": 3, "step": 1},
    "MaxTimeOffroadMin": {"cato": "7000-启动", "name": "自动电源OFF(分钟)", "desc": "", "type": "int", "min": 0, "max": 3000, "step": 10},
    "DisableDM": {"cato": "7000-启动", "name": "DisableDM", "desc": "", "type": "int", "min": 0, "max": 1, "step": 1},
    "AutoGasSyncSpeed": {"cato": "7000-巡航", "name": "自动巡航速度 更新", "desc": "比巡航速度快时速度会更新", "type": "int", "min": 0, "max": 1, "step": 1},
    "ShowPathModeCruiseOff": {"cato": "7000-显示路径", "name": "路径类型,巡航OFF", "desc": "0:一般,1,2:方形,3,4:^^,5,6:方形,7,8:^^,9,10,11:smooth^^,12:smooth2^^,13:3线,14:2线,15:1线", "type": "int", "min": 0, "max": 15, "step": 1},
    "AdjustLaneTime": {"cato": "7000-转向通用", "name": "车道模式: 时间延迟补偿", "desc": "补偿车道控制器的延迟时间，引导快速转向", "scale": 0.01, "type": "int", "min": 0, "max": 50, "step": 1},
    "HapticFeedbackWhenSpeedCamera": {"cato": "7000-启动", "name": "方向盘触觉功能使用", "desc": "0:不使用,1:振动,2:仪表盘,3:HUD显示", "type": "int", "min": 0, "max": 3, "step": 1},
    "HyundaiCameraSCC": {"cato": "7000-启动", "name": "HYUNDAI: CAMERA SCC", "desc": "SCC线路改装时设置为1", "type": "int", "min": 0, "max": 1, "step": 1},
    "CanfdHDA2": {"cato": "7000-启动", "name": "CANFD HDA2支持", "desc": "HDA2 强制识别，部分CANFD车辆出错时需要开启。", "type": "int", "min": 0, "max": 1, "step": 1},
    "CanfdDebug": {"cato": "7000-启动", "name": "CANFD Debug", "desc": "", "type": "int", "min": -1, "max": 3, "step": 1},
    "EnableRadarTracks": {"cato": "7000-启动", "name": "雷达轨迹使用", "desc": "仅部分车辆支持，2: SCC mix (有问题)", "type": "int", "min": 0, "max": 2, "step": 1},
    "HotspotOnBoot": {"cato": "7000-启动", "name": "启动时开启热点", "desc": "COMMA装载USIM时自动开启热点的功能", "type": "int", "min": 0, "max": 1, "step": 1},
    "SoundVolumeAdjust": {"cato": "7000-启动", "name": "声音音量调节(100%)", "desc": "", "type": "int", "min": 5, "max": 200, "step": 5},
    "SoundVolumeAdjustEngage": {"cato": "7000-启动", "name": "声音音量调节,Engage(10%)", "desc": "", "type": "int", "min": 5, "max": 200, "step": 5},
    # 设备上有值、但任何 UI 都没定义的隐藏参数（latcontrol_torque.py 读取）
    "LateralTorqueKpV": {"cato": "7000-转向调节", "name": "_LateralTorqueKpV*0.01", "desc": "扭矩横向 P 增益", "type": "int", "min": 0, "max": 1000, "step": 5},
    "LateralTorqueKiV": {"cato": "7000-转向调节", "name": "_LateralTorqueKiV*0.01", "desc": "扭矩横向 I 增益", "type": "int", "min": 0, "max": 1000, "step": 1},
    "LateralTorqueKf": {"cato": "7000-转向调节", "name": "_LateralTorqueKf*0.01", "desc": "扭矩横向前馈增益", "type": "int", "min": 0, "max": 1000, "step": 5},
    # MPC 剩余两项（apilot.json 未覆盖）
    "LatMpcMotionCost": {"cato": "7000-转向调节", "name": "_LatMpcMotionCost*0.01", "desc": "MPC 航向角代价", "type": "int", "min": 0, "max": 500, "step": 1},
    "LatMpcInputOffset": {"cato": "7000-转向调节", "name": "_LatMpcInputOffset*0.01", "desc": "车道线融合时间偏移", "type": "int", "min": -100, "max": 100, "step": 1},
    # 纵向 / 变道 / 其它设备独有设置
    "CommaLongAcc": {"cato": "7000-加速设置", "name": "Comma纵向加速度", "desc": "", "type": "int", "min": -100, "max": 100, "step": 5},
    "CustomSteerDeltaUpLC": {"cato": "7000-转向调节", "name": "变道转向增量上升", "desc": "", "type": "int", "min": 0, "max": 50, "step": 1},
    "CustomSteerDeltaDownLC": {"cato": "7000-转向调节", "name": "变道转向增量下降", "desc": "", "type": "int", "min": 0, "max": 50, "step": 1},
    "PaddleMode": {"cato": "7000-按钮设置", "name": "拨片模式", "desc": "", "type": "int", "min": 0, "max": 5, "step": 1},
    "SoftHoldMode": {"cato": "7000-巡航", "name": "软驻车模式", "desc": "", "type": "int", "min": 0, "max": 5, "step": 1},
    "RadarLatFactor": {"cato": "7000-车辆间距", "name": "雷达横向因子", "desc": "", "type": "int", "min": 0, "max": 300, "step": 5},
    "CruiseSpeed1": {"cato": "7000-按钮设置", "name": "巡航速度1", "desc": "", "type": "int", "min": 0, "max": 200, "step": 5},
    "CruiseSpeed2": {"cato": "7000-按钮设置", "name": "巡航速度2", "desc": "", "type": "int", "min": 0, "max": 200, "step": 5},
    "CruiseSpeed3": {"cato": "7000-按钮设置", "name": "巡航速度3", "desc": "", "type": "int", "min": 0, "max": 200, "step": 5},
    "CruiseSpeed4": {"cato": "7000-按钮设置", "name": "巡航速度4", "desc": "", "type": "int", "min": 0, "max": 200, "step": 5},
    "CruiseSpeed5": {"cato": "7000-按钮设置", "name": "巡航速度5", "desc": "", "type": "int", "min": 0, "max": 200, "step": 5},
    "AutoDoForkCheckDist": {"cato": "7000-导航", "name": "L 匝道检查距离", "desc": "", "type": "int", "min": 0, "max": 500, "step": 5},
    "AutoDoForkCheckDistH": {"cato": "7000-导航", "name": "H 匝道检查距离", "desc": "", "type": "int", "min": 0, "max": 500, "step": 5},
    "LongitudinalPersonalityMax": {"cato": "7000-巡航", "name": "驾驶性格档位数", "desc": "", "type": "int", "min": 1, "max": 5, "step": 1},
}
CONFIG_DEFS.update(APILOT_DEFS)


_param_lock = threading.Lock()


# ---------------------------------------------------------------- 参数读写

def _param_path(key):
    """校验参数名并返回受限于 PARAM_DIR 的路径。"""
    if not KEY_RE.match(key):
        raise ValueError("非法参数名")
    base = os.path.realpath(PARAM_DIR)
    path = os.path.join(base, key)
    if os.path.dirname(path) != base:
        raise ValueError("非法参数路径")
    return path


def read_param(key, limit=MAX_READ_LEN):
    """读取参数原始文本（用于展示，已去除控制字符）。"""
    try:
        path = _param_path(key)
        with open(path, "rb") as f:
            raw = f.read(limit + 1)
    except (OSError, ValueError):
        return ""
    text = raw[:limit].decode("utf-8", "replace")
    return CTRL_RE.sub(" ", text).strip()


def write_param(key, value):
    """写入参数，仅接受白名单键与已净化的值。"""
    if key not in CONFIG_DEFS:
        raise ValueError("未知参数")
    if not isinstance(value, str) or len(value) > MAX_VALUE_LEN or CTRL_RE.search(value):
        raise ValueError("非法参数值")
    path = _param_path(key)
    data = value.encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    with _param_lock:
        os.makedirs(os.path.realpath(PARAM_DIR), exist_ok=True)
        fd = os.open(path, flags, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)


def normalize_value(key, value):
    """按定义校验并归一化取值，返回 (值, 错误信息)。"""
    defn = CONFIG_DEFS.get(key)
    if defn is None:
        return None, "未知配置项"
    if not isinstance(value, str):
        value = str(value)
    if len(value) > MAX_VALUE_LEN or CTRL_RE.search(value):
        return None, "取值非法"
    v = value.strip()
    kind = defn["type"]

    if kind == "bool":
        low = v.lower()
        if low in ("1", "true", "on", "yes"):
            return "1", None
        if low in ("0", "false", "off", "no"):
            return "0", None
        return None, "只允许 0 或 1"
    if kind == "enum":
        if v in defn["values"]:
            return v, None
        return None, "允许的取值: " + ", ".join(defn["values"])
    if kind == "int":
        if not INT_RE.match(v):
            return None, "必须是整数"
        num = int(v)
        if not (defn["min"] <= num <= defn["max"]):
            return None, "取值范围 %d ~ %d" % (defn["min"], defn["max"])
        return str(num), None
    return None, "未知的配置类型"


def enum_labels(defn):
    """从说明文字里解析 “值: 含义”，用于下拉框显示。"""
    labels = {}
    for match in LABEL_RE.finditer(defn.get("desc") or ""):
        labels.setdefault(match.group(1), match.group(2).strip())
    return labels


def option_values(defn):
    """返回下拉框可选项；不可行时返回 None（改用数字步进器）。"""
    if defn["type"] == "enum":
        return list(defn["values"])
    if defn["type"] == "int":
        lo, hi, step = defn["min"], defn["max"], defn["step"]
        if step < 1 or hi <= lo:
            return None
        count = (hi - lo) // step + 1
        if count > 12 or (hi - lo) % step != 0:
            return None
        return [str(lo + i * step) for i in range(count)]
    return None


# ---------------------------------------------------------------- 页面样式/脚本

CSS = """
:root{--bg:#0e1115;--fg:#e9eef5;--mut:#8a95a5;--line:#222932;--card:#151a20;--acc:#3f7dff;--ok:#2fbf8f;--bad:#ff5d5d}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",system-ui,sans-serif}
header{position:sticky;top:0;z-index:20;background:rgba(14,17,21,.97);border-bottom:1px solid var(--line);padding:12px 16px 0}
.bar{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:12px}
.brand{font-size:21px;font-weight:600}
.stat{font-size:14px;color:var(--mut)}
.stat.ok{color:var(--ok)}.stat.bad{color:var(--bad)}
.srow{display:flex;gap:10px;margin-bottom:10px}
input[type=search]{flex:1;min-width:0;background:var(--card);border:1px solid var(--line);color:var(--fg);border-radius:12px;padding:15px 18px;font-size:18px;outline:none}
input[type=search]:focus{border-color:var(--acc)}
button{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 20px;cursor:pointer;font-size:17px}
#tabs{display:flex;gap:8px;overflow-x:auto;padding-bottom:12px;scrollbar-width:none}
#tabs::-webkit-scrollbar{display:none}
.tab{flex:0 0 auto;padding:10px 16px;font-size:16px;border-radius:999px;background:transparent;border:1px solid var(--line);color:var(--mut)}
.tab.on{background:var(--acc);border-color:var(--acc);color:#fff}
main{padding:14px 16px 110px;max-width:960px;margin:0 auto}
.cnt{font-size:14px;color:var(--mut);margin:8px 6px 0}
h2{font-size:15px;color:var(--mut);font-weight:500;margin:22px 6px 10px;letter-spacing:1px}
.warnh{color:#ff5d5d}
.warn{color:#ff6b6b;background:#2a1416;border:1px solid #5b2a2f;border-radius:14px;padding:18px 20px;font-size:19px;font-weight:700;letter-spacing:1px;margin:0 0 12px;line-height:1.5}
section[data-cat="其它"] .row{border-left:4px solid #a53b45}
.row{display:flex;gap:16px;align-items:center;justify-content:space-between;flex-wrap:wrap;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:10px;min-height:84px}
.row[hidden]{display:none}
.row.saving{opacity:.55}
.txt{min-width:0;flex:1 1 230px}
.nm{font-size:18px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;word-break:break-word}
.raw{font-size:14px;color:#e0e879;font-weight:600}
.ds{font-size:15px;color:var(--mut);margin-top:5px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.row.open .ds{-webkit-line-clamp:unset;overflow:visible}
.ctl{flex:0 0 auto;display:flex;align-items:center;gap:10px}
.sw input{display:none}
.sw i{display:block;width:62px;height:36px;border-radius:999px;background:#2a323d;position:relative;transition:.15s;cursor:pointer}
.sw i:after{content:"";position:absolute;top:4px;left:4px;width:28px;height:28px;border-radius:50%;background:#8a95a5;transition:.15s}
.sw input:checked+i{background:rgba(63,125,255,.35)}
.sw input:checked+i:after{transform:translateX(26px);background:var(--acc)}
select{background:#1d242c;color:var(--fg);border:1px solid var(--line);border-radius:12px;padding:13px 14px;font-size:17px;max-width:260px}
.num{display:flex;align-items:center;gap:8px}
.num input[type=number]{width:100px;text-align:center;background:#1d242c;border:1px solid var(--line);border-radius:12px;padding:13px 6px;color:var(--fg);font-size:18px;outline:none}
.st{width:54px;height:54px;padding:0;border-radius:12px;font-size:24px;line-height:1;background:#1d242c}
.rng{flex:1 1 100%;width:100%;margin-top:12px;height:32px;accent-color:var(--acc)}
.pill{font-size:15px;color:var(--mut);background:#1d242c;border-radius:999px;padding:7px 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 20px;margin-bottom:12px}
.kv{display:flex;justify-content:space-between;gap:16px;padding:12px 0;font-size:17px;border-bottom:1px dashed #232a33}
.kv:last-child{border-bottom:0}
.kv span{color:var(--mut)}
.kv b{font-weight:600;text-align:right;word-break:break-all}
.acts{display:flex;gap:14px;flex-wrap:wrap}
.acts button{flex:1;min-width:160px;padding:18px 20px;font-size:18px}
.danger{border-color:#54262a;color:#ff8f8f;background:#2a1a1c}
details summary{cursor:pointer;color:var(--mut);font-size:17px;padding:4px 0}
pre{white-space:pre-wrap;word-break:break-word;font-size:14px;color:#aab6c6;background:#0f141a;border:1px solid var(--line);border-radius:12px;padding:14px;overflow:auto}
#toast{position:fixed;left:50%;bottom:32px;transform:translate(-50%,20px);background:#1e2732;color:#fff;border:1px solid var(--line);padding:16px 24px;border-radius:999px;font-size:17px;opacity:0;pointer-events:none;transition:.2s;max-width:88vw;text-align:center;z-index:50}
#toast.on{opacity:1;transform:translate(-50%,0)}
#toast.bad{background:#3a1d20;border-color:#5b2a2f}
@media (max-width:520px){.num input[type=number]{width:86px}.row{padding:14px 16px}select{max-width:190px}.brand{font-size:19px}}
"""

JS = """
(function(){
  var tokenMeta = document.querySelector('meta[name="csrf"]');
  var TOKEN = tokenMeta ? tokenMeta.getAttribute('content') : '';
  var rows = {};
  var list = document.querySelectorAll('.row[data-key]');
  for (var i = 0; i < list.length; i++) rows[list[i].getAttribute('data-key')] = list[i];
  var statEl = document.getElementById('stat');
  var qEl = document.getElementById('q');
  var cntEl = document.getElementById('cnt');
  var activeCat = '';
  var toastEl = document.getElementById('toast');
  var toastTimer = 0;

  function toast(msg, bad){
    toastEl.textContent = String(msg);
    toastEl.className = bad ? 'on bad' : 'on';
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function(){ toastEl.className = ''; }, 2200);
  }

  function setRaw(row, value){
    var el = row.querySelector('.raw');
    if (el) el.textContent = value ? value : '未设置';
  }

  function request(url, options){
    return fetch(url, options).then(function(res){
      return res.json().catch(function(){ return null; }).then(function(body){
        if (!res.ok || !body || body.status !== 'success') {
          throw new Error((body && body.message) ? body.message : ('HTTP ' + res.status));
        }
        return body;
      });
    });
  }

  function save(key, value){
    var row = rows[key];
    if (!row) return;
    row.classList.add('saving');
    request('/api/set', {
      method: 'POST',
      credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': TOKEN},
      body: JSON.stringify({key: key, value: String(value)})
    }).then(function(body){
      row.classList.remove('saving');
      if (body.data) setRaw(row, body.data.value);
      toast('已保存');
    }).catch(function(err){
      row.classList.remove('saving');
      toast('保存失败: ' + err.message, true);
      refresh();
    });
  }

  function applyValues(map){
    Object.keys(map).forEach(function(key){
      var row = rows[key];
      if (!row || row.contains(document.activeElement)) return;
      var value = map[key] == null ? '' : String(map[key]);
      var inputs = row.querySelectorAll('[data-key]');
      for (var i = 0; i < inputs.length; i++) {
        var el = inputs[i];
        if (el.type === 'checkbox') {
          el.checked = (value === '1');
        } else if (el.tagName === 'SELECT') {
          var found = false;
          for (var j = 0; j < el.options.length; j++) {
            if (el.options[j].value === value) found = true;
          }
          el.value = found ? value : '';
        } else if (value !== '') {
          el.value = value;
        }
      }
      setRaw(row, value);
    });
  }

  function refresh(){
    return fetch('/api/values', {credentials: 'same-origin'}).then(function(res){
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    }).then(function(body){
      if (body && body.status === 'success') {
        applyValues(body.data);
        statEl.textContent = '在线';
        statEl.className = 'stat ok';
      }
    }).catch(function(){
      statEl.textContent = '离线';
      statEl.className = 'stat bad';
    });
  }

  function applyFilter(){
    var term = (qEl.value || '').trim().toLowerCase();
    var shown = 0;
    var nodes = document.querySelectorAll('.row');
    for (var i = 0; i < nodes.length; i++) {
      var row = nodes[i];
      var okCat = !activeCat || row.getAttribute('data-cat') === activeCat;
      var okTerm = !term || (row.getAttribute('data-search') || '').indexOf(term) !== -1;
      var visible = okCat && okTerm;
      row.hidden = !visible;
      if (visible && row.getAttribute('data-key')) shown++;
    }
    var secs = document.querySelectorAll('section.sec');
    for (var k = 0; k < secs.length; k++) {
      var sec = secs[k];
      var cat = sec.getAttribute('data-cat');
      var catOk = !activeCat || cat === activeCat;
      var termOk = !term || (sec.getAttribute('data-search') || '').indexOf(term) !== -1;
      var hasRow = sec.querySelector('.row') !== null;
      if (hasRow) {
        var anyRow = false;
        var rowNodes = sec.querySelectorAll('.row');
        for (var m = 0; m < rowNodes.length; m++) if (!rowNodes[m].hidden) anyRow = true;
        sec.hidden = !(catOk && anyRow);
      } else {
        sec.hidden = !(catOk && termOk);
      }
    }
    if (cntEl) cntEl.textContent = String(shown);
  }

  document.addEventListener('change', function(e){
    var el = e.target;
    var key = el && el.getAttribute ? el.getAttribute('data-key') : '';
    if (!key) return;
    if (el.type === 'checkbox') {
      save(key, el.checked ? '1' : '0');
    } else if (el.value !== '') {
      save(key, el.value);
    }
  });

  document.addEventListener('input', function(e){
    var el = e.target;
    var key = el && el.getAttribute ? el.getAttribute('data-key') : '';
    if (!key || !rows[key]) return;
    if (el.type === 'range') {
      var num = rows[key].querySelector('input[type=number]');
      if (num) num.value = el.value;
    } else if (el.type === 'number') {
      var rng = rows[key].querySelector('input[type=range]');
      if (rng) rng.value = el.value;
    }
  });

  document.addEventListener('click', function(e){
    var target = e.target;
    var row = target.closest ? target.closest('.row') : null;
    if (row && target.closest('.txt') && !target.closest('button')) {
      row.classList.toggle('open');
      return;
    }
    var btn = target.closest ? target.closest('button') : null;
    if (!btn) return;
    if (btn.classList.contains('st') && row) {
      var input = row.querySelector('input[type=number]');
      if (!input) return;
      var step = Number(btn.getAttribute('data-step') || 1);
      var lo = Number(input.min), hi = Number(input.max);
      var cur = input.value === '' ? lo : Number(input.value);
      var next = Math.min(hi, Math.max(lo, cur + step));
      input.value = String(next);
      var rngSync = row.querySelector('input[type=range]');
      if (rngSync) rngSync.value = String(next);
      save(row.getAttribute('data-key'), String(next));
      return;
    }
    var action = btn.getAttribute('data-action');
    if (action === 'reboot' || action === 'poweroff') {
      var label = action === 'reboot' ? '重启' : '关机';
      if (!confirm('确定要' + label + '设备吗？')) return;
      request('/api/action', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': TOKEN},
        body: JSON.stringify({action: action})
      }).then(function(){ toast(label + '指令已发送'); })
        .catch(function(err){ toast(label + '失败: ' + err.message, true); });
      return;
    }
    if (btn.classList.contains('tab')) {
      activeCat = btn.getAttribute('data-cat') || '';
      var tabs = document.querySelectorAll('.tab');
      for (var i = 0; i < tabs.length; i++) tabs[i].className = tabs[i] === btn ? 'tab on' : 'tab';
      applyFilter();
      window.scrollTo(0, 0);
      return;
    }
    if (btn.id === 'btnRefresh') {
      refresh().then(function(){ toast('已刷新'); });
    }
  });

  qEl.addEventListener('input', applyFilter);
  applyFilter();
  setInterval(function(){ if (!document.hidden) refresh(); }, 10000);
})();
"""


# ---------------------------------------------------------------- 页面渲染

def esc(text):
    return html.escape(str(text), quote=True)


def render_control(key, defn, raw):
    safe_key = esc(key)
    safe_name = esc(defn["name"])
    if defn["type"] == "bool":
        checked = " checked" if raw == "1" else ""
        return (
            f'<label class="sw"><input type="checkbox" data-key="{safe_key}"{checked} '
            f'aria-label="{safe_name}"><i></i></label>'
        )

    options = option_values(defn)

    if options:
        labels = enum_labels(defn)
        parts = []
        if raw not in options:
            parts.append('<option value="" selected disabled>未设置</option>')
        for value in options:
            label = labels.get(value)
            text = (label + " (" + value + ")") if label and label != value else value
            selected = " selected" if value == raw else ""
            parts.append(f'<option value="{esc(value)}"{selected}>{esc(text)}</option>')
        return f'<select data-key="{safe_key}" aria-label="{safe_name}">{"".join(parts)}</select>'

    if defn["type"] == "int":
        lo, hi, step = defn["min"], defn["max"], max(1, defn["step"])
        if hi <= lo:
            return f'<span class="pill">{esc(raw or "未设置")}</span>'
        current = raw if re.fullmatch(r"-?\d{1,9}", raw or "") else ""
        out = (
            f'<div class="num">'
            f'<button type="button" class="st" data-step="-{step}" aria-label="减小">－</button>'
            f'<input type="number" data-key="{safe_key}" inputmode="numeric" min="{lo}" max="{hi}" '
            f'step="{step}" value="{esc(current)}" placeholder="未设置" aria-label="{safe_name}">'
            f'<button type="button" class="st" data-step="{step}" aria-label="增大">＋</button>'
            f'</div>'
        )
        if hi - lo >= 20 and step <= 10:
            slider_value = current if current != "" else str(lo)
            out += (
                f'<input type="range" class="rng" data-key="{safe_key}" min="{lo}" max="{hi}" '
                f'step="{step}" value="{esc(slider_value)}" aria-label="{safe_name}">'
            )
        return out

    return f'<span class="pill">{esc(raw or "未设置")}</span>'


def fmt_display(defn, raw):
    """把原始值换算成带单位的物理量，只用于右对齐显示，控件里仍是原始值。

    defn 里可选两个字段：
      "scale": 原始值 -> 物理量的系数（缺省则不换算，直接显示原值）
      "unit" : 单位后缀
    """
    if raw is None or raw == "":
        return "未设置"
    scale = defn.get("scale")
    if scale is None:
        return raw
    try:
        val = float(raw) * float(scale)
    except (TypeError, ValueError):
        return raw
    if float(scale) >= 1:
        # 精度 1 或更粗：整数不带小数点，非整数保留两位
        text = str(int(val)) if val == int(val) else ("%.2f" % val)
    else:
        # 精度 0.1 -> 一位小数，0.01 -> 两位，与步进保持一致
        text = "%.*f" % (1 if float(scale) >= 0.1 else 2, val)
    return text + defn.get("unit", "")


def render_row(key, defn, raw):
    search = " ".join([key, defn["name"], defn.get("desc", ""), defn["cato"]]).lower()
    desc = defn.get("desc") or ""
    desc_html = f'<div class="ds">{esc(desc)}</div>' if desc else ""
    return (
        f'<article class="row" data-cat="{esc(defn["cato"])}" data-key="{esc(key)}" data-search="{esc(search)}">'
        f'<div class="txt"><div class="nm"><span>{esc(defn["name"])}</span>'
        f'<b class="raw">{esc(fmt_display(defn, raw))}</b></div>{desc_html}</div>'
        f'<div class="ctl">{render_control(key, defn, raw)}</div>'
        f'</article>'
    )


def grouped_defs():
    groups = {}
    for key, defn in CONFIG_DEFS.items():
        if key in HIDDEN_ON_PAGE:
            continue
        groups.setdefault(defn["cato"], []).append((key, defn))
    ordered = []
    for cat in CATEGORY_ORDER:
        if cat in groups:
            ordered.append((cat, groups.pop(cat)))
    for cat in sorted(groups):
        ordered.append((cat, groups[cat]))
    return ordered


WARN_BANNER = '<div class="warn">该页面为调试页面，别乱点，小心撞死</div>'

API_DOC = (
    "写入参数: GET /?参数名=值\n"
    "读取全部: GET /?getconfig=true\n"
    "页面取值: GET /api/values\n"
    '页面写值: POST /api/set    {"key":"参数名","value":"值"}\n'
    '电源操作: POST /api/action {"action":"reboot"|"poweroff"}\n\n'
    "写值接口需带请求头 X-CSRF-Token（取自本页 Cookie），"
    "仅接受白名单参数与合法取值；参数名只允许字母、数字和下划线。"
)


def render_page():
    """返回 (页面 HTML, nonce, csrf token)。"""
    nonce = secrets.token_urlsafe(16)
    csrf = secrets.token_urlsafe(32)

    groups = grouped_defs()
    total = sum(len(items) for _, items in groups)

    tabs = [f'<button type="button" class="tab on" data-cat="">全部 {total}</button>']
    for cat, items in groups:
        tabs.append(
            f'<button type="button" class="tab" data-cat="{esc(cat)}">{esc(cat)} {len(items)}</button>'
        )
    tabs.append('<button type="button" class="tab" data-cat="设备">设备</button>')

    sections = []
    for cat, items in groups:
        rows = "".join(render_row(key, defn, read_param(key)) for key, defn in items)
        banner = WARN_BANNER if cat == "其它" else ""
        heading = '<h2 class="warnh">其它</h2>' if cat == "其它" else f"<h2>{esc(cat)}</h2>"
        sections.append(f'<section class="sec" data-cat="{esc(cat)}">{heading}{banner}{rows}</section>')

    info_rows = "".join(
        f'<div class="kv"><span>{esc(label)}</span><b>{esc(read_param(key) or "未知")}</b></div>'
        for key, label in INFO_KEYS
    )

    device_section = "".join([
        '<section class="sec" data-cat="设备" data-search="设备 重启 关机 电源 版本 序列号 接口 api">',
        '<h2>设备</h2>',
        f'<div class="card">{info_rows}</div>',
        '<div class="card"><div class="acts">',
        '<button type="button" data-action="reboot">重启设备</button>',
        '<button type="button" class="danger" data-action="poweroff">关机</button>',
        '</div></div>',
        '<details class="card"><summary>HTTP 接口说明（旧版 8889 功能已保留）</summary>',
        f'<pre>{esc(API_DOC)}</pre>',
        '</details>',
        '</section>',
    ])

    head = "".join([
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n',
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n',
        f'<meta name="csrf" content="{esc(csrf)}">\n',
        f'<title>openpilot 设置</title>\n<style nonce="{esc(nonce)}">{CSS}</style>\n',
        '</head>\n<body>\n<header>\n',
        f'<div class="bar"><div class="brand">openpilot 设置</div>',
        '<div class="stat" id="stat">在线</div></div>\n',
        '<div class="srow"><input id="q" type="search" placeholder="搜索名称 / 说明 / 参数名" autocomplete="off">',
        '<button type="button" id="btnRefresh">刷新</button></div>\n',
        f'<nav id="tabs">{"".join(tabs)}</nav>\n</header>\n<main>\n',
        f'<div class="cnt">共 {total} 项</div>\n',
        "\n".join(sections), "\n", device_section, "\n",
        '</main>\n<div id="toast"></div>\n',
        f'<script nonce="{esc(nonce)}">{JS}</script>\n',
        '</body>\n</html>\n',
    ])
    return head, nonce, csrf


# ---------------------------------------------------------------- HTTP 处理

def _safe_echo(text, limit=64):
    """回显用户输入前清理控制字符与 HTML/脚本元字符。"""
    cleaned = CTRL_RE.sub(" ", str(text))
    for ch in ('<', '>', '"', "'", '`', '&', '\\'):
        cleaned = cleaned.replace(ch, "_")
    return cleaned[:limit]


class Handler(BaseHTTPRequestHandler):
    server_version = "cfif/2.0"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # ---------- 通用响应 ----------

    def _send_bytes(self, code, body, content_type, extra_headers=None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (extra_headers or []):
            self.send_header(name, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(code, body, "application/json; charset=utf-8")

    def _send_empty(self, code):
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        try:
            path = urllib.parse.urlsplit(self.path).path[:80]
        except Exception:
            path = "-"
        # 轮询接口不写日志，避免刷爆 monitor.log
        if path in ("/api/values", "/favicon.ico"):
            return
        sys.stderr.write("[cfif] %s %s\n" % (self.command, path))

    # ---------- 页面 ----------

    def _send_page(self):
        page, nonce, csrf = render_page()
        csp = (
            f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
            "img-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        )
        cookie = f"cfif_csrf={csrf}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400"
        self._send_bytes(
            200, page.encode("utf-8"), "text/html; charset=utf-8",
            [("Content-Security-Policy", csp),
             ("X-Frame-Options", "DENY"),
             ("Set-Cookie", cookie)],
        )

    # ---------- 旧版接口 ----------

    def _send_all_configs(self):
        items = []
        for key, defn in CONFIG_DEFS.items():
            current = read_param(key)
            note = ""
            if defn["type"] == "enum":
                note = "可选值:" + ",".join(defn["values"])
            elif defn["type"] == "int":
                note = "范围:%d~%d" % (defn["min"], defn["max"])
            elif defn["type"] == "bool":
                note = "可选值:0,1"
            name = defn["name"] + (": " + defn["desc"] if defn.get("desc") else "")
            items.append({
                "分类": defn["cato"],
                "key": key,
                "名称": name,
                "说明": defn.get("desc", ""),
                "可选说明": note,
                "当前值": current if current else "未设置",
                "最小值": str(defn.get("min", "")) if defn["type"] == "int" else (
                    defn["values"][0] if defn["type"] == "enum" else "0"),
                "最大值": str(defn.get("max", "")) if defn["type"] == "int" else (
                    defn["values"][-1] if defn["type"] == "enum" else "1"),
            })
        self._send_json(200, {"status": "success", "message": "获取配置成功", "data": items})

    def _power_action(self, action):
        command = "poweroff" if action == "poweroff" else "reboot"
        path = shutil.which(command) or ("/sbin/" + command)

        def run_later():
            time.sleep(1.0)
            try:
                subprocess.Popen(
                    ["sudo", path],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True,
                )
            except OSError:
                pass

        threading.Thread(target=run_later, daemon=True).start()

    def _handle_legacy(self, query):
        for key, values in query.items():
            if not values:
                continue
            raw_value = values[0]
            if key == "getconfig":
                self._send_all_configs()
                return
            if key not in CONFIG_DEFS:
                self._send_json(400, {"status": "error",
                                      "message": "配置 '%s' 不存在" % _safe_echo(key)})
                return
            value, err = normalize_value(key, raw_value)
            if err:
                self._send_json(400, {"status": "error", "message": err})
                return
            if key == "device_go_off_road" and value in ("2", "3"):
                action = "reboot" if value == "2" else "poweroff"
                self._send_json(200, {"status": "success",
                                      "message": "设备%s指令已接收" % ("重启" if value == "2" else "关机"),
                                      "data": {"filename": key, "value": value}})
                self._power_action(action)
                return
            try:
                write_param(key, value)
            except (OSError, ValueError) as exc:
                self._send_json(500, {"status": "error", "message": "写入失败: %s" % _safe_echo(exc, 120)})
                return
            self._send_json(200, {"status": "success", "message": "设置成功",
                                  "data": {"filename": key, "value": value}})
            return
        self._send_page()

    # ---------- 新接口 ----------

    def _send_values(self):
        data = {key: read_param(key) for key in CONFIG_DEFS}
        self._send_json(200, {"status": "success", "message": "ok", "data": data})

    def _cookie_token(self):
        raw = self.headers.get("Cookie", "")
        for part in raw.split(";"):
            name, _, value = part.strip().partition("=")
            if name == "cfif_csrf":
                return value.strip()
        return ""

    def _csrf_ok(self):
        header = self.headers.get("X-CSRF-Token", "")
        cookie = self._cookie_token()
        if not header or not cookie:
            return False
        return secrets.compare_digest(header, cookie)

    def _read_json_body(self):
        if not self.headers.get("Content-Type", "").lower().startswith("application/json"):
            self._send_json(415, {"status": "error", "message": "需要 application/json"})
            return None
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"status": "error", "message": "Content-Length 非法"})
            return None
        if length <= 0 or length > MAX_BODY:
            self._send_json(413, {"status": "error", "message": "请求体过大或为空"})
            return None
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {"status": "error", "message": "JSON 解析失败"})
            return None
        if not isinstance(payload, dict):
            self._send_json(400, {"status": "error", "message": "JSON 必须是对象"})
            return None
        return payload

    def do_GET(self):
        try:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            if path in ("/", "/index.html"):
                query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                if not query:
                    self._send_page()
                else:
                    self._handle_legacy(query)
                return
            if path == "/api/values":
                self._send_values()
                return
            if path == "/favicon.ico":
                self._send_empty(204)
                return
            self._send_json(404, {"status": "error", "message": "not found"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            try:
                self._send_json(500, {"status": "error", "message": "internal error"})
            except Exception:
                pass

    def do_POST(self):
        try:
            path = urllib.parse.urlsplit(self.path).path
            if path not in ("/api/set", "/api/action"):
                self._send_json(404, {"status": "error", "message": "not found"})
                return
            if not self._csrf_ok():
                self._send_json(403, {"status": "error", "message": "CSRF 校验失败，请刷新页面"})
                return
            payload = self._read_json_body()
            if payload is None:
                return

            if path == "/api/set":
                key = payload.get("key")
                value = payload.get("value")
                if not isinstance(key, str) or not isinstance(value, (str, int, float)) or isinstance(value, bool):
                    self._send_json(400, {"status": "error", "message": "参数格式错误"})
                    return
                value, err = normalize_value(key, str(value))
                if err:
                    self._send_json(400, {"status": "error", "message": err})
                    return
                try:
                    write_param(key, value)
                except (OSError, ValueError) as exc:
                    self._send_json(500, {"status": "error", "message": "写入失败: %s" % _safe_echo(exc, 120)})
                    return
                self._send_json(200, {"status": "success", "message": "设置成功",
                                      "data": {"key": key, "value": value}})
                return

            action = payload.get("action")
            if action not in ("reboot", "poweroff"):
                self._send_json(400, {"status": "error", "message": "未知操作"})
                return
            try:
                write_param("device_go_off_road", "2" if action == "reboot" else "3")
            except (OSError, ValueError):
                pass
            self._send_json(200, {"status": "success", "message": "指令已接收", "data": {"action": action}})
            self._power_action(action)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            try:
                self._send_json(500, {"status": "error", "message": "internal error"})
            except Exception:
                pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    port = PORT
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass
    bind = os.environ.get("CFIF_BIND", "0.0.0.0")
    print("配置文件服务启动 (JSON API + 网页设置)")
    print("监听: http://%s:%d" % (bind, port))
    print("参数目录: %s" % PARAM_DIR)
    print("总共 %d 个配置项" % len(CONFIG_DEFS))
    print("页面: GET /    全部配置: GET /?getconfig=true    写值: GET /?参数名=值")
    Server((bind, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
