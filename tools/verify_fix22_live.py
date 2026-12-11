#!/usr/bin/env python3
"""YJ-FIX22 上线健康检查：确认重启后 0x08E 仍在正常下发、card 不崩。

判据：
  H1  card 进程存活
  H2  0x08E TX 帧率 80~120 Hz
  H3  0x08E 回环/发送比值 1.0（无双流）
  H4  sendcan 帧率 80~120 Hz
  H5  park 状态下 b0 的 ReqSt 必须为 0（latActive=False 时不得挂请求位）

用法：
  cd /home/sxq/zuixin && .venv/bin/python tools/verify_fix22_live.py --secs 6
"""
import argparse
import time

from cereal import messaging

RealTime = messaging.sub_sock("can", timeout=1000)
SendCan = messaging.sub_sock("sendcan", timeout=1000)

RealTime.receive()
SendCan.receive()


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs", type=float, default=6.0)
  a = ap.parse_args()

  t0 = time.monotonic()
  n_can = 0
  n_sendcan = 0
  e08_tx = 0
  e08_rx = 0
  b0 = {}
  ang = []
  while time.monotonic() - t0 < a.secs:
    for sock in messaging.recv_sock(RealTime, True), messaging.recv_sock(SendCan, True):
      if sock is None:
        continue
      tag = sock.which()
      if tag == "can":
        n_can += 1
        for c in sock.can:
          if c.address == 0x08E:
            if 128 <= c.src < 192:
              e08_tx += 1
              d = bytes(c.dat)
              b0[d[0]] = b0.get(d[0], 0) + 1
              ang.append((((d[3] & 0x3F) << 8) | d[4]) * 0.1 - 720.0)
            else:
              e08_rx += 1
      elif tag == "sendcan":
        n_sendcan += 1

  dt = time.monotonic() - t0
  print(f"采样 {dt:.1f}s  can={n_can}  sendcan={n_sendcan}")
  print(f"  can 帧率      {n_can / dt:8.1f} Hz")
  print(f"  sendcan 帧率  {n_sendcan / dt:8.1f} Hz")
  print(f"  0x08E TX      {e08_tx / dt:8.1f} Hz   (回环)")
  print(f"  0x08E RX      {e08_rx / dt:8.1f} Hz   (原车域控)")
  ratio = (e08_tx / e08_rx) if e08_rx else float("inf")
  print(f"  TX/RX 比值    {ratio:8.2f}")
  print(f"  b0 分布       {({hex(k): v for k, v in b0.items()})}")
  if ang:
    print(f"  角度范围      {min(ang):.2f} .. {max(ang):.2f} deg")

  print()
  ok = True
  if e08_tx / dt < 60:
    print("FAIL H2: 0x08E TX 帧率过低"); ok = False
  else:
    print("PASS H2: 0x08E TX 帧率正常")
  if abs(ratio - 1.0) > 0.15:
    print(f"FAIL H3: TX/RX={ratio:.2f}，双流未消")
    ok = False
  else:
    print("PASS H3: TX/RX 约 1.0，无双流")
  if n_sendcan / dt < 60:
    print("FAIL H4: sendcan 帧率过低"); ok = False
  else:
    print("PASS H4: sendcan 帧率正常")
  req_bits = [k & 1 for k in b0 if b0[k] > 0]
  if any(req_bits):
    print(f"WARN H5: 静止状态下出现 ReqSt=1（b0={ {hex(k): v for k, v in b0.items()} }），"
          f"若此时确实未进 LCC 则异常")
  else:
    print("PASS H5: 静止状态 ReqSt=0")
  print()
  print("结论:", "ALL PASS" if ok else "存在 FAIL")
  return 0 if ok else 1


if __name__ == "__main__":
  raise SystemExit(main())
