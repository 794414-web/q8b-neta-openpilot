#!/usr/bin/env python3
"""刷 panda 固件（redPanda / STM32H7），刷完自检。

用法（必须先停服务释放 USB/SPI）:
    sudo systemctl stop openpilot
    .venv/bin/python tools/flash_now.py
    sudo systemctl start openpilot
"""
import os
import sys
import time
import traceback

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)


def _try(fn, label):
    try:
        return fn()
    except Exception as e:
        print("  %-10s = <读不到: %r>" % (label, e))
        return None


def main():
    from panda import Panda
    from panda.python.constants import FW_PATH

    print("=== 1. 连接 panda ===")
    try:
        p = Panda()
    except Exception as e:
        print("连接失败: %r" % (e,))
        traceback.print_exc()
        return 1

    try:
        mcu = p.get_mcu_type()
        print("  mcu_type   =", mcu)
        print("  bootstub   =", p.bootstub)
        ver = "bootstub" if p.bootstub else _try(lambda: p.get_version(), "当前版本")
        if not p.bootstub:
            print("  当前版本   =", ver)
        cur_sig = b"" if p.bootstub else p.get_signature()
        print("  当前签名   =", cur_sig.hex()[:16])
        _try(lambda: p.get_safety_mode(), "safety")
        _try(lambda: p.get_health(), "health")

        fn = os.path.join(FW_PATH, mcu.config.app_fn)
        print("=== 2. 固件文件 ===")
        print("  路径       =", fn)
        if not os.path.isfile(fn):
            print("  文件不存在，中止")
            return 1
        print("  大小       = %d bytes" % os.path.getsize(fn))
        exp_sig = Panda.get_signature_from_firmware(fn)
        print("  期望签名   =", exp_sig.hex()[:16])
        need = bool(p.bootstub or cur_sig != exp_sig)
        print("  需要刷写   =", need)
        if not need:
            print("  签名已一致，跳过刷写")
            return 0

        print("=== 3. 开始刷写 ===")
        t0 = time.monotonic()
        p.flash()
        print("  刷写耗时   = %.1fs" % (time.monotonic() - t0))
    finally:
        try:
            p.close()
        except Exception:
            pass

    time.sleep(3)
    print("=== 4. 刷后自检 ===")
    from panda import Panda as P2
    p2 = P2()
    try:
        print("  bootstub   =", p2.bootstub)
        print("  新版本     =", _try(lambda: p2.get_version(), "新版本"))
        print("  新签名     =", p2.get_signature().hex()[:16])
        _try(lambda: p2.get_health(), "health")
        _try(lambda: p2.get_safety_mode(), "safety")
        ok = (not p2.bootstub)
        print("=== 结论:", "OK 固件已运行" if ok else "FAIL 仍停在 bootstub", "===")
        return 0 if ok else 2
    finally:
        try:
            p2.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
