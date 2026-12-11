#!/usr/bin/env python3
"""握手自测：模拟哪吒 App 发 getinfo，验证 discovery 回包是否真的能回到发送方。

与 App 的唯一差别：把回包地址声明成 127.0.0.1（本机可路由），
这样能验证「车端回包逻辑本身是否成立」。App 现场发的是 172.16.80.50 / 10.0.2.15，
那两个地址在这条链路上不可路由，回包会从默认网关丢掉。

用法: sudo python3 hs_selftest.py [--port 5511] [--rounds 3]
"""
import argparse
import json
import socket
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5511)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=2.0)
    args = ap.parse_args()

    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    rx.bind(("127.0.0.1", args.port))
    rx.settimeout(args.timeout)

    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    ok = 0
    for i in range(args.rounds):
        pkt = {"index": 9000 + i, "cmd": "getinfo", "ip": "127.0.0.1", "port": args.port}
        tx.sendto(json.dumps(pkt).encode(), ("127.0.0.1", 4210))
        t0 = time.time()
        try:
            data, addr = rx.recvfrom(4096)
            dt = (time.time() - t0) * 1000
            obj = json.loads(data.decode())
            ok += 1
            print("[round %d] reply %.1fms from %s:%d len=%d" % (i, dt, addr[0], addr[1], len(data)))
            print("           %s" % json.dumps(obj, ensure_ascii=False))
            required = ["ip", "port", "device", "device_id", "version", "board", "registered", "detect_side"]
            missing = [k for k in required if k not in obj]
            print("           missing_fields=%s device=%s port=%s reply_ip=%s" % (
                missing or "none", obj.get("device"), obj.get("port"), obj.get("ip")))
        except socket.timeout:
            print("[round %d] TIMEOUT (%.1fs) 没有回包" % (i, args.timeout))
        time.sleep(0.5)

    print("\n=== 握手自测: %d/%d 回包成功 ===" % (ok, args.rounds))
    return 0 if ok == args.rounds else 1


if __name__ == "__main__":
    raise SystemExit(main())
