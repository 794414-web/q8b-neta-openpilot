#!/usr/bin/env python3
"""
eps_watch.py —— EPS 接管实时观测台（车上跑，用户开车时看这个）

同时显示:
  EPS 侧 (0x0B2)   ADAS_Available / ADAS_Active / PA_Available / 实际扭矩反馈
  我方侧 (0x08E)   ADAS_EPSAngleReqSt / EPSAngleReq / LateralCtrlType / 目标角
  车辆侧            车速 / 方向盘角 / 手力矩 / 挡位
  状态侧            latActive / longActive / selfdriveState

判据（EPS 真正接管 = 三列同时满足）:
  ACT=1   EPS2_ADAS_Active 置位       —— EPS 认领
  REQ=1   0x08E ReqSt 置位            —— 我方请求
  TQ      EPS2_MotCntrl != 0          —— EPS 实际出力

用法:
  .venv/bin/python tools/eps_watch.py
  .venv/bin/python tools/eps_watch.py --hz 10 --csv /tmp/eps_watch.csv
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cereal import messaging  # noqa: E402

DBC_O_ANG = -720.0
DBC_S_ANG = 0.1


def decode_angle_08e(d):
    raw = ((d[3] & 0x3F) << 8) | d[4]
    return raw * DBC_S_ANG + DBC_O_ANG


def decode_motcntrl_0b2(d):
    # EPS2_MotCntrl : 10|11@0+ (0.01,-8)  -> 从 bit10 起 11 位
    raw = ((d[1] >> 2) | (d[2] << 6)) & 0x7FF
    return raw * 0.01 - 8.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hz", type=float, default=10.0)
    ap.add_argument("--csv", default="")
    ap.add_argument("--secs", type=float, default=0.0, help="0=不限")
    a = ap.parse_args()

    sm = messaging.SubMaster(["can", "carState", "carControl", "controlsState", "selfdriveState"])
    period = 1.0 / a.hz
    csv_f = open(a.csv, "w", buffering=1) if a.csv else None
    if csv_f:
        csv_f.write("t,v_kph,ang_deg,tq_hand,b02,b02_av,b02_act,mot_tq,"
                    "e08_b0,e08_req,e08_type,e08_ang_des,busy,fps,latActive,longActive\n")

    t0 = time.monotonic()
    n = 0
    last_print = 0.0
    print("\033[2J")  # 清屏
    while True:
        sm.update(int(period * 1000))
        now = time.monotonic()
        if now - last_print < period and a.secs == 0:
            continue
        last_print = now

        b02 = None
        e08 = None
        rx_cnt = 0
        if sm.seen["can"]:
            for c in sm["can"]:
                d = bytes(c.dat)
                if c.address == 0x0B2 and c.src < 128:
                    b02 = d
                elif c.address == 0x08E and c.src < 128:
                    e08 = d
                    rx_cnt += 1

        cs = sm["carState"] if sm.seen["carState"] else None
        cc = sm["carControl"] if sm.seen["carControl"] else None
        sd = sm["selfdriveState"] if sm.seen["selfdriveState"] else None

        v = (cs.vEgo * 3.6) if cs is not None else 0.0
        ang = cs.steeringAngleDeg if cs is not None else 0.0
        tqh = cs.steeringTorque if cs is not None else 0.0
        eps_av = cs.cruiseState.epsAvailable if cs is not None else False
        eps_ac = cs.cruiseState.epsActive if cs is not None else False
        lat_a = cc.latActive if cc is not None else False
        lon_a = cc.longActive if cc is not None else False
        sdstate = sd.state if sd is not None else "?"
        sd_en = sd.enabled if sd is not None else False

        b02_b0 = b02[0] if b02 else -1
        av = (b02_b0 & 1) if b02 else 0
        act = ((b02_b0 >> 1) & 1) if b02 else 0
        mot = decode_motcntrl_0b2(b02) if b02 else 0.0

        e08_b0 = e08[0] if e08 else -1
        req = (e08_b0 & 1) if e08 else 0
        etype = ((e08[1] >> 3) & 0x0F) if e08 else 0
        eang = decode_angle_08e(e08) if e08 else 0.0

        ok = (act == 1) and (req == 1) and (abs(mot) > 0.01)
        color = "\033[42;30m" if ok else ("\033[43;30m" if (av == 1 and lat_a) else "\033[0m")

        line = (
            f"{color}"
            f"v={v:5.1f}km/h  ang={ang:7.2f}°  tq_hand={tqh:6.2f}  |  "
            f"EPS[AV={av} ACT={act} mot={mot:6.2f}Nm b0=0x{b02_b0 & 0xFF:02X}]  |  "
            f"08E[REQ={req} type={etype} des={eang:7.2f}° b0=0x{e08_b0 & 0xFF:02X}]  |  "
            f"latA={int(lat_a)} lonA={int(lon_a)} sd={sdstate}/{int(sd_en)}  "
            f"{'<<< EPS已接管 >>>' if ok else ''}"
            f"\033[0m"
        )
        print("\r" + line + " " * 10, end="", flush=True)

        if csv_f:
            csv_f.write(f"{now - t0:.3f},{v:.2f},{ang:.2f},{tqh:.3f},{b02_b0},{av},{act},"
                        f"{mot:.3f},{e08_b0},{req},{etype},{eang:.2f},{rx_cnt},{sm.frame},"
                        f"{int(lat_a)},{int(lon_a)}\n")
        n += 1
        if a.secs and (now - t0) >= a.secs:
            break

    print()
    if csv_f:
        csv_f.close()
        print(f"CSV 已写入 {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
