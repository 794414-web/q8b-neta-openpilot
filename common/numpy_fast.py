# compat shim: 老版本 openpilot 的 openpilot.common.numpy_fast
# 新版 common 里已移除，加密版 neta/carcontroller.py 仍然 import clip
import numpy as np


def clip(x, lo, hi):
  return np.clip(x, lo, hi)
