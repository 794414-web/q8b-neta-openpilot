#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""amap_passive_sniff.py —— 被动记录哪吒 App <-> openpilot 的 UDP 报文

为什么不用 bind：
  4210/4211/4213/7705 已经被 carrot_man 绑住，再 bind 要么失败、要么把包抢走。
  这里用 AF_PACKET 抓链路层副本，零干扰、不占端口、不需要 App 配合。
  车上没法像模拟器那样主动发 getinfo 触发响应，只能等 App 自己发 —— 本脚本就是干这个的。

用法（车机上，需要 root）：
  sudo python3 tools/amap_passive_sniff.py                      # 一直跑，Ctrl+C 出汇总
  sudo python3 tools/amap_passive_sniff.py --secs 300           # 跑 5 分钟
  sudo python3 tools/amap_passive_sniff.py --out /tmp/amap.jsonl --quiet
  sudo python3 tools/amap_passive_sniff.py --iface eth0         # 指定网卡

输出：
  1) 每个包一行摘要。方向由 **payload 内容** 判定，不靠端口（App 和 OP 都可能用临时源端口）
  2) 首次出现的 JSON 字段立刻打印 —— 这是发现「协议文档里没写、但 App 真在发」的唯一办法
  3) 结束时打印汇总：端口 / 方向 / 包数 / 频率 / 字段全集
  4) --out 写 jsonl：{ts, src, dst, sport, dport, dir, kind, len, json, hex}

判据（与 08_红熊发帧与门禁核查 第 6 节一致）：
  App -> OP : cmd=getinfo(4210) / 心跳(4211) / 车道(4213) / 命令 TURN|OVERTAKE(7705 或 4211)
  OP  -> App: device=op / IsOnroad / v_ego_kph / 回包带 ip+port+device_id(5510)

没有 AF_PACKET 权限时（Android / 内核裁剪），脚本会提示改用：
  sudo tcpdump -i any -n -A 'udp and (port 4210 or port 4211 or port 4213 or port 5510 or port 7705 or port 7706)'
"""

import argparse
import json
import socket
import struct
import sys
import time
from collections import Counter, defaultdict

# App / OP 之间用到的全部 UDP 端口
PORTS = {4210, 4211, 4212, 4213, 5510, 7705, 7706}

ETH_P_ALL = 0x0003
ETH_P_IP = 0x0800
ETH_P_VLAN = 0x8100
IPPROTO_UDP = 17


def parse_eth_ipv4_udp(frame):
    """从以太网帧里取出 (src_ip, dst_ip, sport, dport, payload)。

    不是 IPv4/UDP 就返回 None。支持一层 802.1Q VLAN。
    纯字节操作，不依赖 scapy，方便在车机上直接跑。
    """
    if len(frame) < 14:
        return None
    eth_type = struct.unpack('!H', frame[12:14])[0]
    off = 14
    if eth_type == ETH_P_VLAN:
        if len(frame) < 18:
            return None
        eth_type = struct.unpack('!H', frame[16:18])[0]
        off = 18
    if eth_type != ETH_P_IP:
        return None

    ip = frame[off:]
    if len(ip) < 20:
        return None
    ver_ihl = ip[0]
    if (ver_ihl >> 4) != 4:
        return None
    ihl = (ver_ihl & 0x0F) * 4
    if ihl < 20 or len(ip) < ihl + 8:
        return None
    if ip[9] != IPPROTO_UDP:
        return None

    total_len = struct.unpack('!H', ip[2:4])[0]
    src_ip = socket.inet_ntoa(ip[12:16])
    dst_ip = socket.inet_ntoa(ip[16:20])

    udp = ip[ihl:]
    sport, dport, ulen = struct.unpack('!HHH', udp[:6])
    payload = udp[8:ulen] if 8 <= ulen <= len(udp) else udp[8:]
    # IP 头里声明了总长时以它为准，避免把以太网填充当载荷
    if 20 <= total_len <= len(ip):
        payload = payload[:max(0, total_len - ihl - 8)]
    return src_ip, dst_ip, sport, dport, payload


def classify(payload):
    """按 payload 内容判方向和类别，返回 (dir, kind, obj)。"""
    try:
        obj = json.loads(payload.decode('utf-8', 'replace'))
    except Exception:
        return '?', 'raw', None
    if not isinstance(obj, dict):
        return '?', 'raw', None

    cmd = str(obj.get('cmd', '')).upper()
    if cmd == 'GETINFO':
        return 'app', 'getinfo', obj
    if cmd in ('TURN', 'OVERTAKE', 'LANECHANGE'):
        return 'app', 'cmd', obj
    # 先判状态推送：它和 discovery 回包都带 device="op"，只能靠状态字段区分
    if 'IsOnroad' in obj or 'v_ego_kph' in obj or 'nRoadLimitSpeed' in obj or 'lidar_lblind' in obj:
        return 'op', 'state', obj
    if 'device_id' in obj or 'board' in obj or 'detect_side' in obj or 'registered' in obj:
        return 'op', 'discovery_reply', obj
    if obj.get('device') == 'op':
        return 'op', 'op_other', obj
    if obj.get('resp') == 'lane' or 'left_lane' in obj or 'right_lane' in obj:
        return 'app', 'lane', obj
    if obj.get('device') == 'app':
        return 'app', 'app_hb', obj
    if 'blinker' in obj or 'ctrl' in obj:
        return 'app', 'ctrl', obj
    return '?', 'other', obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--secs', type=float, default=0.0, help='抓多久，0=一直跑到 Ctrl+C')
    ap.add_argument('--iface', default='', help='网卡名，空=全部')
    ap.add_argument('--out', default='', help='jsonl 落盘路径')
    ap.add_argument('--quiet', action='store_true', help='只打新字段和汇总，不打每个包')
    ap.add_argument('--ports', default='', help='覆盖端口集合，逗号分隔，如 4210,4211')
    a = ap.parse_args()

    ports = set(int(x, 0) for x in a.ports.split(',')) if a.ports else set(PORTS)

    try:
        sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ALL))
        if a.iface:
            sock.bind((a.iface, 0))
    except PermissionError:
        print('[FATAL] 需要 root：sudo python3 tools/amap_passive_sniff.py')
        return 2
    except (AttributeError, OSError) as e:
        print('[FATAL] 本机不支持 AF_PACKET（%r）。改用 tcpdump：' % (e,))
        print("  sudo tcpdump -i any -n -A 'udp and (port 4210 or port 4211 or port 4213 "
              "or port 5510 or port 7705 or port 7706)' -w /tmp/amap.pcap")
        return 2

    sock.settimeout(0.5)

    fout = open(a.out, 'w', encoding='utf-8') if a.out else None
    seen_fields = defaultdict(set)          # (dir,kind) -> 字段集合
    per_key = Counter()                     # (dir,kind,dport) -> 包数
    src_set = defaultdict(set)              # (dir,kind) -> 源 IP 集合
    first_ts = {}
    last_ts = {}
    n_total = n_hit = 0

    t0 = time.time()
    print('=' * 92)
    print('amap 被动监听  ports=%s  iface=%s  out=%s' %
          (sorted(ports), a.iface or 'all', a.out or '-'))
    print('提示：这里只记录 App 自己发出来的包，不会主动发任何东西。')
    print('=' * 92)
    sys.stdout.flush()

    try:
        while True:
            if a.secs and (time.time() - t0) >= a.secs:
                break
            try:
                frame = sock.recv(65535)
            except socket.timeout:
                continue
            n_total += 1
            r = parse_eth_ipv4_udp(frame)
            if r is None:
                continue
            src, dst, sport, dport, payload = r
            if dport not in ports and sport not in ports:
                continue
            n_hit += 1
            now = time.time()
            direction, kind, obj = classify(payload)
            key = (direction, kind)
            first_ts.setdefault(key, now)
            last_ts[key] = now
            src_set[key].add(src)
            per_key[(direction, kind, dport)] += 1

            new_fields = []
            if obj:
                for k in obj.keys():
                    if k not in seen_fields[key]:
                        seen_fields[key].add(k)
                        new_fields.append(k)

            line = ('%s %-3s %-14s -> %-14s :%5d->%5d %4dB %-14s %s' % (
                time.strftime('%H:%M:%S', time.localtime(now)),
                direction, src, dst, sport, dport, len(payload),
                kind, ('cmd=' + str(obj.get('cmd'))) if obj and 'cmd' in obj else ''))

            if not a.quiet:
                print(line)
            if new_fields:
                print('  [NEW FIELD] %s/%s +%s' % (direction, kind, ','.join(new_fields)))
                if a.quiet:
                    print(line)
            sys.stdout.flush()

            if fout:
                fout.write(json.dumps({
                    'ts': round(now, 3), 'src': src, 'dst': dst,
                    'sport': sport, 'dport': dport,
                    'dir': direction, 'kind': kind,
                    'len': len(payload), 'json': obj,
                    'hex': payload[:256].hex().upper(),
                }, ensure_ascii=False) + '\n')

    except KeyboardInterrupt:
        print('\n[中断]')
    finally:
        if fout:
            fout.close()
        sock.close()

    dur = max(1e-6, time.time() - t0)
    print()
    print('=' * 92)
    print('汇总：抓帧 %d，命中 %d，时长 %.1fs' % (n_total, n_hit, dur))
    print('-' * 92)
    print('%-4s %-16s %-6s %8s %9s  %s' % ('方向', '类别', '端口', '包数', '频率Hz', '源IP'))
    for (direction, kind, dport), cnt in sorted(per_key.items(), key=lambda x: -x[1]):
        print('%-4s %-16s %-6d %8d %9.2f  %s' % (
            direction, kind, dport, cnt, cnt / dur, ','.join(sorted(src_set[(direction, kind)]))))
    print('-' * 92)
    print('字段全集（这就是 App 实际发了什么，拿去和协议文档对）：')
    for (direction, kind) in sorted(seen_fields):
        print('  %s/%-16s %s' % (direction, kind, ','.join(sorted(seen_fields[(direction, kind)]))))

    # 没收到任何东西时给出排查方向，避免误以为脚本坏了
    if n_hit == 0:
        print()
        print('[提示] 一个包都没命中。依次确认：')
        print('  1) App 是否在连车机（点一次连接）')
        print('  2) 网卡是否抓对：ip -4 addr；试试 --iface <网卡名>')
        print('  3) 端口是否被改过：--ports 4210,4211,4213,7705')
        print('  4) 车机是不是 Android 命名空间，宿主机抓不到：改用 tcpdump 在车机侧抓')
    return 0


if __name__ == '__main__':
    sys.exit(main())
