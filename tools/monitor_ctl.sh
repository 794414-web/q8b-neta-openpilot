#!/usr/bin/env bash
# tools/monitor_ctl.sh —— 车上横向/纵向监控器开关
#
# 用法（在车上 /home/sxq/zuixin 下）：
#   bash tools/monitor_ctl.sh start          # 启动 100Hz 落盘监控
#   bash tools/monitor_ctl.sh status         # 看是否在跑 + 已录多少帧
#   bash tools/monitor_ctl.sh stop           # 停止并打印日志路径
#   bash tools/monitor_ctl.sh analyze        # 停掉后跑分析器出报告
#   bash tools/monitor_ctl.sh tail           # 实时看录制器 stdout
#
# 产物：
#   drive_logs/run_<YYYYmmdd_HHMMSS>.jsonl    原始记录（100Hz）
#   drive_logs/run_<...>.recorder.log         录制器自身输出
#   drive_logs/monitor.pid                    当前录制器 pid
#   drive_logs/monitor.current                当前记录文件路径
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1

PY="$ROOT/.venv/bin/python"
LOGDIR="$ROOT/drive_logs"
PIDF="$LOGDIR/monitor.pid"
CURF="$LOGDIR/monitor.current"
mkdir -p "$LOGDIR"

pid_alive() {
  local p="${1:-}"
  [ -n "$p" ] && kill -0 "$p" 2>/dev/null
}

cur_pid() {
  [ -f "$PIDF" ] || { echo ""; return; }
  tr -dc '0-9' < "$PIDF"
}

cmd_start() {
  local p; p="$(cur_pid)"
  if pid_alive "$p"; then
    echo "已在运行 pid=$p  file=$(cat "$CURF" 2>/dev/null)"
    return 0
  fi
  local ts file logf
  ts="$(date +%Y%m%d_%H%M%S)"
  file="$LOGDIR/run_${ts}.jsonl"
  logf="$LOGDIR/run_${ts}.recorder.log"
  printf '%s\n' "$file" > "$CURF"
  setsid "$PY" -u tools/lat_lon_recorder.py --out "$file" \
      >> "$logf" 2>&1 < /dev/null &
  local np=$!
  printf '%s\n' "$np" > "$PIDF"
  sleep 2
  if pid_alive "$np"; then
    echo "STARTED pid=$np"
    echo "  file=$file"
    echo "  log =$logf"
    echo "  lines=$(wc -l < "$file" 2>/dev/null || echo 0)"
  else
    echo "START FAILED，log 尾部："
    tail -20 "$logf" 2>/dev/null
    rm -f "$PIDF"
    return 1
  fi
}

cmd_status() {
  local p f; p="$(cur_pid)"; f="$(cat "$CURF" 2>/dev/null || true)"
  if pid_alive "$p"; then
    echo "RUNNING pid=$p"
  else
    echo "NOT RUNNING (pid=${p:-none})"
  fi
  echo "  file=$f"
  if [ -n "$f" ] && [ -f "$f" ]; then
    local n sz
    n="$(wc -l < "$f")"
    sz="$(du -h "$f" | cut -f1)"
    echo "  lines=$n  size=$sz"
    echo "  first=$(head -1 "$f" | cut -c1-160)"
    echo "  last =$(tail -1 "$f" | cut -c1-160)"
  fi
  echo "  openpilot=$(systemctl is-active openpilot 2>/dev/null)"
}

cmd_stop() {
  local p f; p="$(cur_pid)"; f="$(cat "$CURF" 2>/dev/null || true)"
  if pid_alive "$p"; then
    kill -TERM "$p" 2>/dev/null
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      pid_alive "$p" || break
      sleep 0.3
    done
    pid_alive "$p" && kill -KILL "$p" 2>/dev/null
    echo "STOPPED pid=$p"
  else
    echo "未在运行"
  fi
  rm -f "$PIDF"
  if [ -n "$f" ] && [ -f "$f" ]; then
    echo "  file=$f  lines=$(wc -l < "$f")"
  fi
}

cmd_tail() {
  local f; f="$(cat "$CURF" 2>/dev/null || true)"
  [ -n "$f" ] || { echo "当前无记录文件"; return 1; }
  local logf="${f%.jsonl}.recorder.log"
  tail -n 40 "$logf" 2>/dev/null
}

cmd_analyze() {
  local f; f="$(cat "$CURF" 2>/dev/null || true)"
  if [ -z "$f" ] || [ ! -f "$f" ]; then
    echo "没有可用记录文件"
    return 1
  fi
  "$PY" tools/analyze_run_log.py "$f"
}

case "${1:-}" in
  start)   cmd_start ;;
  status)  cmd_status ;;
  stop)    cmd_stop ;;
  tail)    cmd_tail ;;
  analyze) cmd_analyze ;;
  *)
    echo "用法: bash tools/monitor_ctl.sh {start|status|stop|tail|analyze}"
    exit 2
    ;;
esac
