#!/usr/bin/env python3
"""无依赖 UDP 抓包器：AF_PACKET raw socket，按端口白名单过滤并打印载荷摘要。

用法:
  sudo python3 udp_sniff.py --secs 25 --ports 5510,4210,4211,4213,7705,7706
  sudo python3 udp_sniff.py --secs 25 --ports 5510 --dump 96

输出每包一行:
  <ts> <src>:<sport> -> <dst>:<dport> len=<payload_len> | <ascii/hex 摘要>

结束时打印统计: 每个 (sport->dport) 的包数、字节数、平均间隔。
"""
import argparse
import socket
import struct
import sys
import time
from collections import defaultdict

ETH_P_ALL = 0x0003
ETH_P_IP = 0x0800


def parse_udp(frame):
    """从以太网帧中解析 IPv4+UDP，返回 (src, dst, sport, dport, payload) 或 None。

    兼容 Linux cooked capture (SLL) 与 loopback 帧头。
    """
    if len(frame) < 14:
        return None
    eth_proto = struct.unpack("!H", frame[12:14])[0]
    off = 14
    # Linux cooked capture v1/v2 常见于 any 接口
    if eth_proto not in (ETH_P_IP, 0x86DD):
        # 尝试 SLL: 16 字节头，协议在 [14:16]
        if len(frame) >= 16:
            sll_proto = struct.unpack("!H", frame[14:16])[0]
            if sll_proto == ETH_P_IP:
                eth_proto = ETH_P_IP
                off = 16
    if eth_proto != ETH_P_IP:
        return None
    if len(frame) < off + 20:
        return None
    ihl = (frame[off] & 0x0F) * 4
    if ihl < 20 or len(frame) < off + ihl + 8:
        return None
    proto = frame[off + 9]
    if proto != 17:  # UDP
        return None
    src = socket.inet_ntoa(frame[off + 12:off + 16])
    dst = socket.inet_ntoa(frame[off + 16:off + 20])
    uoff = off + ihl
    sport, dport, ulen = struct.unpack("!HHH", frame[uoff:uoff + 6])
    payload = frame[uoff + 8:uoff + ulen] if ulen >= 8 else b""
    return src, dst, sport, dport, payload


def summarize(payload, dump):
    if not payload:
        return "<empty>"
    head = payload[:dump]
    txt = "".join(chr(b) if 32 <= b < 127 else "." for b in head)
    hexs = head[:16].hex()
    return "%s | hex=%s%s" % (txt, hexs, "..." if len(payload) > dump else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--secs", type=float, default=20.0)
    ap.add_argument("--ports", default="5510,4210,4211,4213,7705,7706")
    ap.add_argument("--dump", type=int, default=64)
    ap.add_argument("--pcap", default="", help="可选：写出 pcap 文件路径")
    args = ap.parse_args()

    ports = set(int(p, 0) for p in args.ports.split(",") if p.strip())
    try:
        s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ALL))
    except PermissionError:
        print("需要 root：sudo python3 udp_sniff.py ...", file=sys.stderr)
        return 2
    s.settimeout(0.5)

    pcap_fp = None
    if args.pcap:
        pcap_fp = open(args.pcap, "wb")
        pcap_fp.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))

    t0 = time.time()
    stats = defaultdict(lambda: [0, 0, []])
    n_total = 0
    n_hit = 0
    last_ts = defaultdict(float)

    while time.time() - t0 < args.secs:
        try:
            frame, addr = s.recvfrom(65535)
        except socket.timeout:
            continue
        n_total += 1
        r = parse_udp(frame)
        if not r:
            continue
        src, dst, sport, dport, payload = r
        if sport not in ports and dport not in ports:
            continue
        n_hit += 1
        now = time.time()
        key = (src, sport, dst, dport)
        st = stats[key]
        st[0] += 1
        st[1] += len(payload)
        if last_ts[key]:
            st[2].append(now - last_ts[key])
        last_ts[key] = now
        print("%.3f %s:%d -> %s:%d len=%d | %s" % (
            now - t0, src, sport, dst, dport, len(payload), summarize(payload, args.dump)), flush=True)
        if pcap_fp is not None:
            ts = now
            pcap_fp.write(struct.pack("<IIII", int(ts), int((ts % 1) * 1e6), len(frame), len(frame)))
            pcap_fp.write(frame)

    if pcap_fp is not None:
        pcap_fp.close()

    print("\n=== 统计 %.1fs, 共收帧 %d, 命中 %d ===" % (time.time() - t0, n_total, n_hit))
    if not stats:
        print("(无命中：白名单端口上没有任何 UDP 流量)")
    for key, st in sorted(stats.items(), key=lambda kv: -kv[1][0]):
        gaps = st[2]
        avg = sum(gaps) / len(gaps) if gaps else 0.0
        print("%s:%d -> %s:%d  pkts=%d bytes=%d avg_gap=%.3fs rate=%.1fHz" % (
            key[0], key[1], key[2], key[3], st[0], st[1], avg, (1.0 / avg) if avg else 0.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
