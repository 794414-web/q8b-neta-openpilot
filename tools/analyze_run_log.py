#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""analyze_run_log.py —— 分析 lat_lon_recorder.py 的落盘，逐环定位抽动/出线/无纵向

用法：
  python tools/analyze_run_log.py drive_logs/run_20261201_040000.jsonl
  python tools/analyze_run_log.py --latest

输出 7 节：
  A 基本量         帧数 / 时长 / 车速范围 / latActive 占比
  B 横向命令跟随   |cmd - EPS实测角| 分布（EPS 是否在听）
  C 抖动频谱       |Δsa| / |Δcmd| 每帧变化量 + 过零率 + latActive 翻转次数
  D 车道偏差       模型左右线中心 vs 车头
  E 纵向链路       available/enabled/longActive/accelCmd 的逐环通过率
  F 最差 20 帧      |cmd - b1a| 最大的帧，带原始 hex
  G 结论           自动判定哪一环断了
"""
import argparse
import glob
import json
import os
import statistics
import sys


def pct(xs, q):
  if not xs:
    return float("nan")
  s = sorted(xs)
  i = int(len(s) * q)
  return s[min(i, len(s) - 1)]


def load(path):
  rows = []
  with open(path, encoding="utf-8") as f:
    for line in f:
      line = line.strip()
      if not line:
        continue
      try:
        rows.append(json.loads(line))
      except Exception:
        pass
  return rows


def sec(title):
  print("\n" + "=" * 78)
  print(title)
  print("=" * 78)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("path", nargs="?", default="")
  ap.add_argument("--latest", action="store_true")
  ap.add_argument("--dir", default="drive_logs")
  a = ap.parse_args()

  path = a.path
  if a.latest or not path:
    cand = sorted(glob.glob(os.path.join(a.dir, "run_*.jsonl")))
    if not cand:
      print("没有找到 run_*.jsonl（在 %s）" % a.dir)
      return 1
    path = cand[-1]
  if not os.path.exists(path):
    print("不存在", path)
    return 1

  rows = load(path)
  if len(rows) < 10:
    print("帧太少", len(rows))
    return 1

  print("文件:", path, " 帧数:", len(rows))

  # ---------- A 基本量 ----------
  sec("A 基本量")
  ts = [r["t"] for r in rows]
  dur = ts[-1] - ts[0]
  vs = [r["v"] for r in rows]
  n_lat = sum(1 for r in rows if r["lat"])
  n_lon = sum(1 for r in rows if r["lon"])
  n_en = sum(1 for r in rows if r["en"])
  print("时长 %.1fs   采样 %.1f Hz" % (dur, len(rows) / max(dur, 1e-6)))
  print("车速 min=%.2f max=%.2f mean=%.2f m/s (%.1f km/h max)" % (
    min(vs), max(vs), sum(vs) / len(vs), max(vs) * 3.6))
  print("enabled %d/%d = %.1f%%   latActive %d/%d = %.1f%%   longActive %d/%d = %.1f%%" % (
    n_en, len(rows), 100.0 * n_en / len(rows),
    n_lat, len(rows), 100.0 * n_lat / len(rows),
    n_lon, len(rows), 100.0 * n_lon / len(rows)))

  # ---------- B 横向命令跟随 ----------
  sec("B 横向命令跟随（cmd 是我方发给 EPS 的角度，b1a 是 EPS 实测方向盘角）")
  errs = [abs(r["cmd"] - r["b1a"]) for r in rows
          if r.get("cmd") is not None and r.get("b1a") is not None]
  if errs:
    print("帧 %d  |cmd-b1a|  mean=%6.2f  p50=%6.2f  p90=%6.2f  p99=%6.2f  max=%6.2f 度" % (
      len(errs), sum(errs) / len(errs), pct(errs, .5), pct(errs, .9), pct(errs, .99), max(errs)))
    near = sum(1 for e in errs if e < 3.0)
    print("误差 <3 度的占比 %.1f%%   <10 度 %.1f%%" % (
      100.0 * near / len(errs),
      100.0 * sum(1 for e in errs if e < 10.0) / len(errs)))
  else:
    print("无 cmd/b1a 数据（0x08E 或 0x0B1 没抓到）")

  cmds = [r["cmd"] for r in rows if r.get("cmd") is not None]
  if cmds:
    print("cmd     min=%8.2f max=%8.2f span=%7.2f 度" % (min(cmds), max(cmds), max(cmds) - min(cmds)))

  # ---------- C 抖动 ----------
  sec("C 抖动频谱")
  dsa, dcmd = [], []
  prev = None
  for r in rows:
    if prev is not None and r["t"] - prev["t"] < 0.05:
      dsa.append(abs(r["sa"] - prev["sa"]))
      if r.get("cmd") is not None and prev.get("cmd") is not None:
        dcmd.append(abs(r["cmd"] - prev["cmd"]))
    prev = r
  if dsa:
    print("|Δsa|  (EPS 实测角逐帧变化) mean=%5.3f p90=%5.3f p99=%5.3f max=%5.3f 度/帧" % (
      sum(dsa) / len(dsa), pct(dsa, .9), pct(dsa, .99), max(dsa)))
  if dcmd:
    print("|Δcmd| (我方命令逐帧变化)   mean=%5.3f p90=%5.3f p99=%5.3f max=%5.3f 度/帧" % (
      sum(dcmd) / len(dcmd), pct(dcmd, .9), pct(dcmd, .99), max(dcmd)))

  # 过零率（方向盘角度方向翻转）
  zero = 0
  prev_s = None
  for r in rows:
    s = r["sa"]
    if prev_s is not None and prev_s * s < 0 and abs(s) > 1.0:
      zero += 1
    prev_s = s
  print("方向盘角过零次数 %d  (%.2f 次/秒，>1 次/秒 说明在左右打摆)" % (zero, zero / max(dur, 1e-6)))

  # latActive 翻转
  flips = 0
  prev_l = None
  for r in rows:
    if prev_l is not None and r["lat"] != prev_l:
      flips += 1
    prev_l = r["lat"]
  print("latActive 翻转 %d 次  (%.2f 次/秒，>0.5 说明横向在反复释放)" % (flips, flips / max(dur, 1e-6)))

  # 高频谐波粗估：用 |Δcmd| 的自相关零交叉
  if len(dcmd) > 20:
    sign = [1 if dcmd[i] > dcmd[i - 1] else -1 for i in range(1, len(dcmd))]
    zc = sum(1 for i in range(1, len(sign)) if sign[i] != sign[i - 1])
    hz = zc / 2.0 / max(dur, 1e-6)
    print("Δcmd 方向变化 %d 次 → 抖动主频粗估 %.1f Hz" % (zc, hz))

  # ---------- D 车道偏差 ----------
  sec("D 车道偏差（模型左右线 y 的中心，正=偏左）")
  ctr = []
  for r in rows:
    lo = r.get("lo") or []
    if len(lo) >= 3:
      # lo[1]=左线, lo[2]=右线
      ctr.append((lo[1] + lo[2]) / 2.0)
  if ctr:
    print("车道中心偏差 mean=%+.3f m  |mean|=%+.3f  p90|.|=%+.3f  max|.|=%.3f m" % (
      sum(ctr) / len(ctr), abs(sum(ctr) / len(ctr)), pct([abs(x) for x in ctr], .9),
      max(abs(x) for x in ctr)))
  else:
    print("无车道线数据（模型没输出或未对齐）")
  lps = [r["lp"][1] if len(r.get("lp") or []) > 1 else None for r in rows]
  lps = [x for x in lps if x is not None]
  if lps:
    print("左线概率 mean=%.3f  min=%.3f   右线概率 mean=%.3f" % (
      sum(lps) / len(lps), min(lps),
      statistics.mean([r["lp"][2] for r in rows if len(r.get("lp") or []) > 2]) if any(
        len(r.get("lp") or []) > 2 for r in rows) else float("nan")))

  # ---------- E 纵向链路 ----------
  sec("E 纵向链路逐环通过率")
  n = len(rows)
  print("R1 CP 配了 OP 纵向      : 由 0x08E 是否持续有帧判定 -> %s" % (
    "是" if sum(1 for r in rows if r.get("e8e")) > n * 0.5 else "否/未知"))
  print("R2 carState.cruiseState.available : %5.1f%%" % (100.0 * sum(1 for r in rows if r["cav"]) / n))
  print("R3 carState.cruiseState.enabled   : %5.1f%%" % (100.0 * sum(1 for r in rows if r["cen"]) / n))
  print("R4 carControl.enabled             : %5.1f%%" % (100.0 * n_en / n))
  print("R5 carControl.longActive          : %5.1f%%" % (100.0 * n_lon / n))
  acs = [r["acm"] for r in rows if r.get("acm") is not None]
  if acs:
    nz = sum(1 for x in acs if abs(x) > 0.05)
    print("R6 0x08E accelCmd 非零帧          : %5.1f%%   值域 [%.3f, %.3f] m/s²" % (
      100.0 * nz / len(acs), min(acs), max(acs)))
  print("按键 0x15B 首字节取值集合: %s" % sorted({r["key"][0] for r in rows if r.get("key")})[:8])

  # ---------- F 最差帧 ----------
  sec("F |cmd-b1a| 最大的 20 帧")
  cand = [r for r in rows if r.get("cmd") is not None and r.get("b1a") is not None]
  cand.sort(key=lambda r: -abs(r["cmd"] - r["b1a"]))
  print("%8s %8s %8s %8s %8s %6s %5s %5s  b0 b1 b5 b12" % (
    "t", "cmd", "b1a", "err", "sa", "v", "lat", "lon"))
  for r in cand[:20]:
    e8e = r.get("e8e") or "00" * 16
    try:
      b = bytes.fromhex(e8e)
      bs = "%02X %02X %02X %02X" % (b[0], b[1], b[5], b[12])
    except Exception:
      bs = "-"
    print("%8.2f %8.2f %8.2f %8.2f %8.2f %6.2f %5d %5d  %s" % (
      r["t"], r["cmd"], r["b1a"], r["cmd"] - r["b1a"], r["sa"], r["v"],
      int(r["lat"]), int(r["lon"]), bs))

  # ---------- G 结论 ----------
  sec("G 结论")
  verdict = []
  if dur < 10:
    verdict.append("! 记录太短（%.1fs），结论仅供参考" % dur)
  if n_lat == 0:
    verdict.append("X 横向全程未激活：先查 enabled / latActive 链路，不是控制参数问题")
  else:
    if errs and sum(errs) / len(errs) > 5.0:
      verdict.append("X 命令与 EPS 实测角平均差 %.1f 度：EPS 没在跟命令（激活位/握手位不对，或命令单位错）"
                     % (sum(errs) / len(errs)))
    if dsa and pct(dsa, .99) > 3.0:
      verdict.append("X 实测角逐帧跳变 p99=%.1f 度：方向盘在被高频驱动（抽动）" % pct(dsa, .99))
    if dcmd and pct(dcmd, .99) > 5.0:
      verdict.append("X 命令逐帧跳变 p99=%.1f 度：命令源在抖（控制环自激或输入噪声）" % pct(dcmd, .99))
    if flips / max(dur, 1e-6) > 0.5:
      verdict.append("X latActive 每秒翻转 %.2f 次：横向在反复释放（模型失效判据误触发）"
                     % (flips / max(dur, 1e-6)))
    if ctr and abs(sum(ctr) / len(ctr)) > 0.3:
      verdict.append("X 车道中心偏差均值 %+.2f m：横向系统性跑偏（标定 offset 或转向比）"
                     % (sum(ctr) / len(ctr)))
  if n_lon == 0:
    verdict.append("X 纵向全程未激活：R2/R3 通过率见 E 节，卡在按键或 available")
  elif acs and sum(1 for x in acs if abs(x) > 0.05) == 0:
    verdict.append("X longActive 有但 accelCmd 恒 0：命令被 switch_to_stock_lon 或 clip 清零")
  if not verdict:
    verdict.append("OK 四环（横向激活/命令跟随/抖动/车道偏差）未触发已知坏判据")
  for v in verdict:
    print(" ", v)
  return 0


if __name__ == "__main__":
  sys.exit(main())
