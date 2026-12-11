#!/usr/bin/env python3
"""状态推送探针：注册一个 device=navi 的假客户端（只影响 extState 计数，
不碰 lidar/camera 盲区位），测 amapNavi 向 7705 推状态的实际频率与字段。

为什么不用 tcpdump：车上没装 tcpdump。这里用 AF_PACKET 抓链路层副本，
同时用普通 UDP socket 发注册包。

用法: sudo python3 push_probe.py [--secs 8] [--port 4211]
输出: 每包时间戳/长度，末尾给频率统计与字段并集。
"""
import argparse
import json
import socket
import struct
import threading
import time

ETH_P_ALL = 0x0003
ETH_P_IP = 0x0800


def parse_udp(frame):
    if len(frame) < 14:
        return None
    proto = struct.unpack("!H", frame[12:14])[0]
    off = 14
    if proto != ETH_P_IP and len(frame) >= 16:
        if struct.unpack("!H", frame[14:16])[0] == ETH_P_IP:
            proto = ETH_P_IP
            off = 16
    if proto != ETH_P_IP or len(frame) < off + 28:
        return None
    ihl = (frame[off] & 0x0F) * 4
    if frame[off + 9] != 17 or len(frame) < off + ihl + 8:
        return None
    src = socket.inet_ntoa(frame[off + 12:off + 16])
    dst = socket.inet_ntoa(frame[off + 16:off + 20])
    u = off + ihl
    sport, dport, ulen = struct.unpack("!HHH", frame[u:u + 6])
    return src, dst, sport, dport, frame[u + 8:u + ulen]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--secs", type=float, default=8.0)
    ap.add_argument("--port", type=int, default=4211)
    ap.add_argument("--dstport", type=int, default=7705)
    args = ap.parse_args()

    recs = []
    stop = threading.Event()

    def sniff():
        s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ALL))
        s.settimeout(0.4)
        while not stop.is_set():
            try:
                frame, _ = s.recvfrom(65535)
            except socket.timeout:
                continue
            r = parse_udp(frame)
            if not r:
                continue
            src, dst, sport, dport, payload = r
            if dport == args.dstport:
                recs.append((time.time(), src, sport, dst, payload))
        s.close()

    th = threading.Thread(target=sniff, daemon=True)
    th.start()
    time.sleep(0.5)

    snd = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    reg = json.dumps({"device": "navi", "port": 5511}).encode()
    t0 = time.time()
    n_sent = 0
    while time.time() - t0 < args.secs:
        snd.sendto(reg, ("127.0.0.1", args.port))
        n_sent += 1
        time.sleep(0.3)

    time.sleep(0.8)
    stop.set()
    th.join(timeout=2)

    print("注册包发出 %d 个（device=navi, 0.3s 一次, 目标 127.0.0.1:%d）" % (n_sent, args.port))
    print("抓到 dst_port=%d 的包 %d 个\n" % (args.dstport, len(recs)))

    if not recs:
        print("(没抓到推送包：检查 amapNavi 是否在跑、注册是否被接受)")
        return 1

    fields = set()
    shown = 0
    gaps = []
    last = None
    for ts, src, sport, dst, payload in recs:
        if last is not None:
            gaps.append(ts - last)
        last = ts
        try:
            obj = json.loads(payload.decode())
            fields |= set(obj.keys())
            if shown < 3 and len(payload) > 100:
                print("[%6.3fs] %s:%d -> %s:%d len=%d\n   %s" % (
                    ts - t0, src, sport, dst, len(payload), json.dumps(obj, ensure_ascii=False)))
                shown += 1
        except Exception:
            pass

    lens = [len(p) for _, _, _, _, p in recs]
    avg = sum(gaps) / len(gaps) if gaps else 0.0
    print("\n=== 按目的地址分组 ===")
    groups = {}
    for ts, src, sport, dst, payload in recs:
        key = (dst, len(payload))
        groups.setdefault(key, []).append(ts)
    for key, tss in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        g = [b - a for a, b in zip(tss, tss[1:])]
        ga = sum(g) / len(g) if g else 0.0
        print("  dst=%-18s len=%-4d pkts=%-4d avg_gap=%.3fs (%.1f Hz)" % (
            key[0], key[1], len(tss), ga, (1.0 / ga) if ga else 0))

    big = max(recs, key=lambda r: len(r[4]))
    try:
        print("\n最长载荷 %d B (dst=%s):\n%s" % (
            len(big[4]), big[3], json.dumps(json.loads(big[4].decode()), ensure_ascii=False, indent=1)))
    except Exception:
        pass

    print("\n=== 统计 ===")
    print("包数=%d  时长=%.2fs  平均间隔=%.3fs (%.1f Hz)  长度 min/max=%d/%d" % (
        len(recs), args.secs, avg, (1.0 / avg) if avg else 0, min(lens), max(lens)))

    # AF_PACKET 会把同一帧以 PACKET_OUTGOING / 入向各交一份，导致频次翻倍。
    # 按 (目的地址, 长度, 毫秒时间戳) 去重后重算净频率。
    seen = set()
    uniq = []
    for ts, src, sport, dst, payload in recs:
        k = (dst, len(payload), int(ts * 1000))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(ts)
    ug = [b - a for a, b in zip(uniq, uniq[1:])]
    uga = sum(ug) / len(ug) if ug else 0.0
    print("去重后（同一毫秒同长度只算一次）: 包数=%d  平均间隔=%.3fs (%.1f Hz)" % (
        len(uniq), uga, (1.0 / uga) if uga else 0))
    print("字段并集: %s" % sorted(fields))
    for k in ("IsOnroad", "v_ego_kph", "auth", "nRoadLimitSpeed"):
        print("  含 %-16s: %s" % (k, "YES" if k in fields else "NO"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
