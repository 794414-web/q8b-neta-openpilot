#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_lon_downstream.py —— 找 0x08E 纵向命令的下游消费者（车上跑）

要解决的问题
------------
我方 0x08E 的 accel 命令已经按语料主形态发出（b1=0x18 b12=0x01 b13/b14 非 idle），
csp=8.33 m/s 而 v_ego 只有 1.9 m/s，误差 6.4 m/s ⇒ LongControl 输出打满
（actuators.accel 中位数 1.50、p90 1.70），车却完全不动。

控制层没问题，命令已上线，车不动 ⇒ 命令没有被执行。执行者是谁？
本工具用"同一台车、同一档位、脚不动"的 A/B 两段对比来回答：

  段 A：longActive=False（0x08E 纵向字段 idle）
  段 B：longActive=True （0x08E 纵向字段带 accel）

对总线上每一个 (src, addr) 的每一个字节，统计两段的取值分布。
只有在段 B 出现、段 A 从不出现的取值，才是"被 0x08E 激活"的下游响应。
如果全总线一个字节都不变 ⇒ 没有任何 ECU 监听这条纵向命令，问题在报文
路由（ADCS 域控不在本总线 / 需要 0x193 之类的握手帧）。

用法（挂 D 档、脚离开刹车、车静止即可，不需要真跑）
------------------------------------------------
  cd /home/sxq/zuixin && .venv/bin/python tools/probe_lon_downstream.py --secs-a 5 --secs-b 10

  加 --auto 让工具自己写 YJForceAccEnabled 触发，否则等你自己按 SET / 用
  tools/force_acc_toggle.py --on。

输出
----
  [A] 基线段：总帧数、longActive 占比、0x08E 形态
  [B] 激活段：同上
  [C] 差异排行：只在 B 出现的字节取值（前 30）
  [D] 反向差异：只在 A 出现的字节取值（前 15，用于排除噪声）
  [E] 结论：有下游响应 / 无下游响应
"""
import argparse
import collections
import sys
import time

sys.path.insert(0, "opendbc_repo")

A_08E = 0x08E
ACCEL_K = 0.0106875
ENC0 = 1023


def g(obj, name, default=0):
  try:
    v = getattr(obj, name)
    return default if v is None else v
  except Exception:
    return default


def enum_int(v):
  try:
    return int(v)
  except Exception:
    try:
      return int(v.raw)
    except Exception:
      return -1


def dec_accel(d):
  """(b13<<3)|(b14>>5) 是本车实测自洽的解码，与本文件打包端一致。"""
  if len(d) < 15:
    return None
  enc = (d[13] << 3) | (d[14] >> 5)
  return round((enc - ENC0) * ACCEL_K, 4)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("--secs-a", type=float, default=5.0, help="基线段时长")
  ap.add_argument("--secs-b", type=float, default=10.0, help="激活段时长")
  ap.add_argument("--auto", action="store_true", help="自动写 YJForceAccEnabled=1 触发")
  ap.add_argument("--max-ids", type=int, default=30, help="差异排行条数")
  ap.add_argument("--min-frames", type=int, default=30, help="ID 最少帧数，低于此不参与对比")
  args = ap.parse_args()

  from cereal import messaging
  sm = messaging.SubMaster(["can", "carControl", "carState", "controlsState"])
  sm.update(0)

  # stats[(src,addr)][byte] = Counter(value)
  stats_a = collections.defaultdict(lambda: [collections.Counter() for _ in range(16)])
  stats_b = collections.defaultdict(lambda: [collections.Counter() for _ in range(16)])
  cnt_a = collections.Counter()
  cnt_b = collections.Counter()
  n_a = n_b = 0
  la_a = la_b = 0
  acc_a = []
  acc_b = []
  e8e_a = None
  e8e_b = None
  b1223_a = collections.Counter()
  b1223_b = collections.Counter()

  def harvest(secs, stats, cnt, tag):
    nonlocal n_a, n_b, la_a, la_b, e8e_a, e8e_b
    nonlocal b1223_a, b1223_b
    accs = acc_a if tag == "a" else acc_b
    n = 0
    la = 0
    e8e_last = None
    t0 = time.monotonic()
    while time.monotonic() - t0 < secs:
      sm.update(100)
      if not sm.all_checks():
        continue
      n += 1
      la_now = int(bool(g(sm["carControl"], "longActive", False)))
      if la_now:
        la += 1
      for c in sm["can"]:
        addr = int(c.address)
        src = int(g(c, "src", 0))
        d = bytes(c.dat)
        key = (src, addr)
        cnt[key] += 1
        st = stats[key]
        for i in range(min(len(d), 16)):
          st[i][d[i]] += 1
        if addr == A_08E:
          e8e_last = d
          if tag == "a":
            b1223_a[(d[1], d[12], d[13], d[14])] += 1
          else:
            b1223_b[(d[1], d[12], d[13], d[14])] += 1
          a = dec_accel(d)
          if a is not None:
            accs.append(a)
    if tag == "a":
      n_a, la_a, e8e_a = n, la, e8e_last
    else:
      n_b, la_b, e8e_b = n, la, e8e_last

  print("=" * 100)
  print("[A] 基线段 %.1fs —— 请保持 longActive=False（不要按 SET）" % args.secs_a)
  harvest(args.secs_a, stats_a, cnt_a, "a")
  print("    frames=%d  longActive=%d (%.0f%%)  0x08E=%s" % (
      n_a, la_a, 100.0 * la_a / max(n_a, 1), e8e_a.hex() if e8e_a else "-"))

  if args.auto:
    try:
      from openpilot.common.params import Params
      p = Params()
      p.put("YJForceAccEnabled", 1)
      print("    已写 YJForceAccEnabled=1（一次性触发，车须挂 D 且未踩刹车）")
    except Exception as e:
      print("    写 Param 失败: %s" % e)

  print("-" * 100)
  print("[B] 激活段 %.1fs —— 等 longActive 变 True" % args.secs_b)
  harvest(args.secs_b, stats_b, cnt_b, "b")
  print("    frames=%d  longActive=%d (%.0f%%)  0x08E=%s" % (
      n_b, la_b, 100.0 * la_b / max(n_b, 1), e8e_b.hex() if e8e_b else "-"))

  print("-" * 100)
  print("[A2] 0x08E 在基线段的 (b1,b12,b13,b14) 分布 top5")
  for k, v in b1223_a.most_common(5):
    print("     b1=%02x b12=%02x b13=%02x b14=%02x   %6d  accel=%+.3f" % (
        k[0], k[1], k[2], k[3], v, round((((k[2] << 3) | (k[3] >> 5)) - ENC0) * ACCEL_K, 3)))
  print("[B2] 0x08E 在激活段的 (b1,b12,b13,b14) 分布 top5")
  for k, v in b1223_b.most_common(5):
    print("     b1=%02x b12=%02x b13=%02x b14=%02x   %6d  accel=%+.3f" % (
        k[0], k[1], k[2], k[3], v, round((((k[2] << 3) | (k[3] >> 5)) - ENC0) * ACCEL_K, 3)))
  if acc_a:
    acc_a_s = sorted(acc_a)
    print("     基线 accel: min=%+.3f p50=%+.3f max=%+.3f" % (
        acc_a_s[0], acc_a_s[len(acc_a_s) // 2], acc_a_s[-1]))
  if acc_b:
    acc_b_s = sorted(acc_b)
    print("     激活 accel: min=%+.3f p50=%+.3f max=%+.3f" % (
        acc_b_s[0], acc_b_s[len(acc_b_s) // 2], acc_b_s[-1]))

  # ---------------- C: 只在 B 出现的取值
  rows = []
  for key in stats_b:
    if cnt_b[key] < args.min_frames or cnt_a[key] < args.min_frames:
      continue
    src, addr = key
    if addr == A_08E and src == 0:
      continue  # 我方自己发的，已知会变
    for i in range(16):
      ca = stats_a[key][i]
      cb = stats_b[key][i]
      ta = sum(ca.values())
      tb = sum(cb.values())
      if not ta or not tb:
        continue
      only_b = {v: n for v, n in cb.items() if v not in ca}
      only_a = {v: n for v, n in ca.items() if v not in cb}
      share_b = 100.0 * sum(only_b.values()) / tb
      share_a = 100.0 * sum(only_a.values()) / ta
      if share_b > 2.0 or share_a > 2.0:
        rows.append((max(share_b, share_a), src, addr, i, share_b, share_a, only_b, only_a, tb))

  rows.sort(key=lambda x: -x[0])
  print("-" * 100)
  print("[C] 字节差异排行（只在 B 出现的取值 = 被纵向激活的下游响应）")
  print("    %-4s %-7s %-3s %-8s %-9s %s" % ("src", "ID", "字节", "B独有%", "A独有%", "B 独有的取值(计数)"))
  shown = 0
  for sc, src, addr, i, sb, sa, only_b, only_a, tb in rows:
    if sb <= 2.0:
      continue
    vals = sorted(only_b.items(), key=lambda x: -x[1])[:5]
    txt = " ".join("%02x:%d" % (v, n) for v, n in vals)
    print("    %-4d 0x%03X  b%-2d %7.1f%%  %7.1f%%   %s" % (src, addr, i, sb, sa, txt))
    shown += 1
    if shown >= args.max_ids:
      break
  if shown == 0:
    print("    （无）")

  print("-" * 100)
  print("[D] 反向差异（只在 A 出现的取值，用于排除随机噪声）")
  print("    %-4s %-7s %-3s %-8s %-9s %s" % ("src", "ID", "字节", "A独有%", "B独有%", "A 独有的取值(计数)"))
  shown = 0
  for sc, src, addr, i, sb, sa, only_b, only_a, tb in rows:
    if sa <= 5.0:
      continue
    vals = sorted(only_a.items(), key=lambda x: -x[1])[:5]
    txt = " ".join("%02x:%d" % (v, n) for v, n in vals)
    print("    %-4d 0x%03X  b%-2d %7.1f%%  %7.1f%%   %s" % (src, addr, i, sa, sb, txt))
    shown += 1
    if shown >= 15:
      break
  if shown == 0:
    print("    （无）")

  # ---------------- E: 结论
  print("=" * 100)
  lat_ok = la_b > 0.5 * n_b
  if not lat_ok:
    print("结论: 激活段 longActive 占比只有 %.0f%%，没抓到有效样本。" % (100.0 * la_b / max(n_b, 1)))
    print("      车必须挂 D 档、脚离开刹车、v_ego < 分段阈值；或先跑 tools/force_acc_toggle.py --on 再重试。")
    return 2
  hit = [r for r in rows if r[4] > 5.0]
  if not hit:
    print("结论: 全总线没有任何 ECU 响应我方的纵向 accel 命令 ⇒ 0x08E 的纵向字段没有消费者。")
    print("      排查顺序：")
    print("        1) ADCS 域控是否与 EPS 同总线（pandad can 流里看 0x08E 的 src 来源）")
    print("        2) 是否需要先发 0x193（ADCS8_ACCState=2）让域控进入 ACC 状态机")
    print("           Param: YJ193Enable=1")
    print("        3) 0x08E 是否需要同时发 bus2：Param YJ08EDualBus=1（会与原车域控同 ID 冲突）")
  else:
    print("结论: 检出 %d 个字节随纵向激活而改变，下游消费者存在。" % len(hit))
    print("      按上表 [C] 的顺序逐个对照 DBC，第一个不属于 0x08E/0x0B1/0x0B2 的 ID 就是执行链的下一跳。")
  return 0


if __name__ == "__main__":
  sys.exit(main())
