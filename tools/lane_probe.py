#!/usr/bin/env python3
"""实线/车道位注入测试：验证 4213 lane 通路与 lane_online 超时清零。

发送 {"resp":"lane","left_lane":N,"right_lane":N} 到 127.0.0.1:4213，
用同一 socket 收回包，再读 amapNavi 看 leftLine/leftBlind/lineValid 是否跟随，
最后等 6 秒确认超时是否把车道位清零。

用法: sudo python3 lane_probe.py [--lane 2] [--wait 6]
"""
import argparse
import json
import socket
import time

import cereal.messaging as messaging


def read_amap(sm, tag):
    sm.update(0)
    if not sm.seen["amapNavi"]:
        print("[%s] 没收到 amapNavi" % tag)
        return None
    a = sm["amapNavi"]
    print("[%s] leftBlind=%d rightBlind=%d lineValid=%s leftLine=%d rightLine=%d" % (
        tag, a.leftBlind, a.rightBlind, a.lineValid, a.leftLine, a.rightLine))
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lane", type=int, default=2)
    ap.add_argument("--wait", type=float, default=6.0)
    ap.add_argument("--port", type=int, default=5514)
    args = ap.parse_args()

    sm = messaging.SubMaster(["amapNavi"])
    t0 = time.time()
    while time.time() - t0 < 3 and not sm.seen["amapNavi"]:
        sm.update(100)
    read_amap(sm, "注入前")

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", args.port))
    s.settimeout(2.0)

    pkt = {"resp": "lane", "left_lane": args.lane, "right_lane": args.lane}
    s.sendto(json.dumps(pkt).encode(), ("127.0.0.1", 4213))
    print("已发 %s -> 4213" % json.dumps(pkt))
    try:
        data, addr = s.recvfrom(4096)
        print("回包 from %s:%d len=%d %s" % (addr[0], addr[1], len(data), data.decode()[:120]))
    except socket.timeout:
        print("!! 4213 没有回包（lane_recv 线程可能没在收）")

    time.sleep(0.5)
    t1 = time.time()
    while time.time() - t1 < 1.0:
        sm.update(100)
    read_amap(sm, "注入后")

    print("等 %.0f 秒看超时清零..." % args.wait)
    t2 = time.time()
    while time.time() - t2 < args.wait:
        sm.update(100)
    read_amap(sm, "超时后")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
