"""nezha_cksum —— 哪吒 L 0x08E（ADCS_Fr02_08E_REV）校验和

从电脑端已验证控车配方原样移植（E:\\opopop\\_collab_neta_l_2026-10-23\\06_证据报告\\10-19成果汇总）。
290,616 帧实车抓包离线反推，全量验证失配 0；10-19 官方 API 全新抓包交叉验证双风味种子常数。

模型：cksum = A·content ^ T'[cnt] ^ seed_xor
  content = 去掉 byte7 的 15 字节（b0..b6, b8..b15）的大端 120 位整数
  cnt     = byte6 低 4 位（counter，实测每帧 +1）
  A/c'    = 8×121 GF(2) 线性解（A 的 bit120 是常数项），见 cksum_model.json
  T'      = 16 项 counter 查找表

使用限制（重要）：
  只能改动「已识别位」——角度 b3[5:0]+b4[7:0]、使能 b0.bit0、b1.bit3/bit4、
  b5.bit0-4、b12.bit0-4、b13 全位、b14.bit4-7、counter（b6 低 4 位）；
  其余位必须沿用实车帧原值（其系数未识别，改动会使校验和算错）。

风味（seed）不要猜，用 seed_of(frame) 从实车帧现场反解：
     seed = frame[7] ^ cksum_08e(frame, seed_xor=0)
  b5=0x00 → 0x4C（待机/介入风味）；b5=0x01/0x02 → 0x00（驾驶风味）
"""
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))


def _find(name):
    """在几个常见位置找系数文件（成果包把 json 放在 ../数据/ 下）。"""
    cands = [
        os.path.join(_HERE, name),
        os.path.join(_HERE, "..", "数据", name),
        os.path.join(_HERE, "..", name),
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    raise FileNotFoundError("cannot find %s (tried: %s)" % (name, cands))


with open(_find("cksum_model.json"), "r") as _f:
    _M = json.load(_f)
_A = _M["A"]                 # 8 个 121 位整数（bit120 = 常数项）
_T = _M["Tprime"]            # 16 项 counter 表
_CONST_BIT = 1 << 120

# 帧风味种子常数：0x00 = 旧语料风味（b5∈{01,02}）；0x4C = 10-19 实测风味（b5=00）
SEED_OLD = 0x00
SEED_NEW = 0x4C

# 2026-10-20 补齐的「欠定位」增量表：(字节下标, 位掩码, 校验和异或量)
EXTRA_BITS = (
    (1,  0x08, 0x37),   # b1.bit3
    (12, 0x01, 0xAD),   # b12.bit0  ＝ 纵向在控
    (12, 0x02, 0x75),   # b12.bit1
    (5,  0x08, 0x1F),   # b5.bit3
    (5,  0x10, 0x3E),   # b5.bit4
)


def _extra(fr):
    v = 0
    for i, m, x in EXTRA_BITS:
        if fr[i] & m:
            v ^= x
    return v


def _base(content):
    out = 0
    c = content | _CONST_BIT
    for k in range(8):
        out |= ((_A[k] & c).bit_count() & 1) << k
    return out


def cksum_08e(frame, cnt=None, seed_xor=SEED_NEW):
    """计算 0x08E 帧的正确校验和字节。

    frame: 16 字节 bytes/bytearray（byte7 内容忽略，会被覆盖）
    cnt:   counter 值（0..15），默认取 frame[6] & 0xF
    seed_xor: 风味种子常数，默认 0x4C；不确定就用 seed_of() 从实车帧反解。
    返回: 正确的 byte7 校验和
    """
    fr = bytes(frame)
    if len(fr) != 16:
        raise ValueError("need 16 bytes, got %d" % len(fr))
    if cnt is None:
        cnt = fr[6] & 0xF
    content = int.from_bytes(fr[:7] + fr[8:], "big")
    return _base(content) ^ _T[cnt & 0xF] ^ seed_xor ^ _extra(fr)


def seed_of(frame):
    """从一帧真实 0x08E 反解它用的风味种子：seed = 实际b7 ^ 模型(seed=0)。"""
    fr = bytes(frame)
    return fr[7] ^ cksum_08e(fr, seed_xor=0)


def fix_cksum(frame, cnt=None, seed_xor=SEED_NEW):
    """就地写入正确校验和到 frame[7]（传入 bytearray），返回 cksum 值。"""
    ck = cksum_08e(frame, cnt, seed_xor)
    frame[7] = ck
    return ck


if __name__ == "__main__":
    tpl = bytes.fromhex("0110001c23000af100007f00007ed000")
    d = bytearray(tpl)
    s = seed_of(d)
    d[13] = 0x7F + 9
    ck = fix_cksum(d, cnt=d[6] & 0xF, seed_xor=s)
    print("模板 %s  seed=0x%02X" % (tpl.hex(), s))
    print("b13=0x88 -> %s  cksum=0x%02X" % (bytes(d).hex(), ck))
