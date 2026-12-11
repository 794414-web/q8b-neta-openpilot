#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yj_param.py —— 读写本机的 Param（YJ 系列调试开关）。

用法：
  .venv/bin/python tools/yj_param.py --list                 # 列出所有 YJ 开头的 Param
  .venv/bin/python tools/yj_param.py --get YJ193Force
  .venv/bin/python tools/yj_param.py --set YJ193Force 1
  .venv/bin/python tools/yj_param.py --del YJ193Force
  .venv/bin/python tools/yj_param.py --set YJ193Force=1 YJ193Hz=20
"""
import argparse
import sys

sys.path.insert(0, "opendbc_repo")
from common.params import Params  # noqa: E402


def show(v):
  """INT 类型键 get 回来是 int，STRING 类型是 bytes，统一成可打印形式。"""
  if v is None:
    return "None"
  if isinstance(v, bytes):
    return v.decode("utf-8", "replace")
  return repr(v)


def main() -> int:
  ap = argparse.ArgumentParser()
  ap.add_argument("--list", action="store_true")
  ap.add_argument("--get", default=None)
  ap.add_argument("--set", nargs="*", default=None)
  ap.add_argument("--del", dest="delete", default=None)
  args = ap.parse_args()

  p = Params()

  if args.list:
    keys = [k for k in p.keys() if k.startswith("YJ") or k.startswith("Carrot")]
    for k in sorted(keys):
      print("%-28s = %s" % (k, show(p.get(k))))
    print("(%d 个)" % len(keys))
    return 0

  if args.get:
    print("%s = %s" % (args.get, show(p.get(args.get))))
    return 0

  if args.set is not None:
    if len(args.set) == 2 and "=" not in args.set[0]:
      pairs = [(args.set[0], args.set[1])]
    else:
      pairs = []
      for item in args.set:
        if "=" not in item:
          print("!! --set 需要 key=value 形式: %s" % item)
          return 2
        k, v = item.split("=", 1)
        pairs.append((k, v))
    for k, v in pairs:
      # INT 类型的键必须写 int，写 bytes 会抛 Type mismatch。
      try:
        iv = int(v)
      except ValueError:
        p.put(k, v.encode("utf-8"))
        print("set %s = %s (string)" % (k, v))
        continue
      try:
        p.put(k, iv)
        print("set %s = %d (int)" % (k, iv))
      except TypeError:
        p.put(k, v.encode("utf-8"))
        print("set %s = %s (string)" % (k, v))
    return 0

  if args.delete:
    p.remove(args.delete)
    print("removed %s" % args.delete)
    return 0

  ap.print_help()
  return 0


if __name__ == "__main__":
  sys.exit(main())
