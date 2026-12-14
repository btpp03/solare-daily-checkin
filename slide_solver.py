#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""纯标准库的滑块/PNG/PoW 工具（从 solare_sigunp 的 runbook 脚本抽出，零依赖）。
- solve_slide(ch): NCC 模板匹配定位拼图 x（MSE 会被背景噪点骗 50px，别换）
- solve_pow(salt, bits): sha256(salt+":"+n) 前 bits 位为 0 的 n
- human_path(x): 伪造人类拖拽轨迹
"""
import base64
import hashlib
import random
import struct
import zlib
# ============================================================ pure-python PNG
def png_decode(data):
    """最小 PNG 解码器：8bit、非隔行、color type 0/2/4/6 → (w, h, channels, bytes)"""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos, idat, hdr = 8, b"", None
    while pos < len(data):
        (ln,) = struct.unpack(">I", data[pos:pos + 4])
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif typ == b"IDAT":
            idat += body
        elif typ == b"IEND":
            break
    w, h, depth, ctype, comp, filt, inter = hdr
    assert depth == 8 and inter == 0, f"unsupported png depth={depth} interlace={inter}"
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
    raw = zlib.decompress(idat)
    stride = w * ch
    out = bytearray(h * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        f = raw[p]; p += 1
        line = bytearray(raw[p:p + stride]); p += stride
        if f == 1:
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 0xFF
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif f == 3:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif f == 4:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return w, h, ch, bytes(out)


def data_uri_bytes(uri):
    return base64.b64decode(uri.split(",", 1)[1])


def box_blur(w, h, ch, px, rad=1):
    """3x3 均值模糊——用来压掉背景上的白噪点（这一步是保命的关键）。"""
    out = bytearray(len(px))
    for y in range(h):
        for x in range(w):
            for c in range(ch):
                s = n = 0
                for dy in (-rad, 0, rad):
                    yy = y + dy
                    if yy < 0 or yy >= h:
                        continue
                    for dx in (-rad, 0, rad):
                        xx = x + dx
                        if xx < 0 or xx >= w:
                            continue
                        s += px[(yy * w + xx) * ch + c]
                        n += 1
                out[(y * w + x) * ch + c] = s // n
    return bytes(out)


def solve_slide(ch, debug=False):
    """滑块拼图：piece(p×p, 带 alpha) 要贴进 bg 的 (x, ch['y'])，返回 x。

    ⚠️ 别用「均值绝对差」——背景叠了白色噪点，那个度量会被骗到偏 50px 还看不出来。
       对**内缩后的不透明像素**做零均值归一化互相关（NCC）才干净（实测峰值 0.95 vs 次峰 0.62）。
    """
    w, h, chn, bg = png_decode(data_uri_bytes(ch["bg"]))
    pw, ph, pch, pcs = png_decode(data_uri_bytes(ch["piece"]))
    p, y = int(ch["p"]), int(ch["y"])
    assert pw == p and ph == p and pch == 4, "piece 不是 p×p RGBA"

    # 不透明像素 → 内缩（去掉拼图边缘抗锯齿）
    mask = [[pcs[(yy * pw + xx) * 4 + 3] > 200 for xx in range(pw)] for yy in range(ph)]
    for _ in range(3):
        mask = [[mask[yy][xx] and all(
            mask[yy + dy][xx + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)
            if 0 <= yy + dy < ph and 0 <= xx + dx < pw)
            for xx in range(pw)] for yy in range(ph)]
    pts = [(yy, xx) for yy in range(ph) for xx in range(pw) if mask[yy][xx]]

    bl = box_blur(w, h, chn, bg)          # 背景降噪
    pl = box_blur(pw, ph, pch, pcs)       # 素材同口径处理
    reg = [pl[(yy * pw + xx) * 4 + c] for (yy, xx) in pts for c in range(3)]
    pv = [0.0] * (len(pts) * 3)
    mean_p = sum(reg) / len(reg)
    for i, v in enumerate(reg):
        pv[i] = v - mean_p
    den_p = sum(v * v for v in pv) ** 0.5

    best = (-2.0, 0)
    for x in range(0, w - p + 1):
        vals = []
        for (yy, xx) in pts:
            base = ((y + yy) * w + (x + xx)) * chn
            vals.append(bl[base]); vals.append(bl[base + 1]); vals.append(bl[base + 2])
        mean_r = sum(vals) / len(vals)
        num = den_r = 0.0
        for i, v in enumerate(vals):
            rv = v - mean_r
            num += pv[i] * rv
            den_r += rv * rv
        score = num / (den_p * den_r ** 0.5) if den_r else -1.0
        if score > best[0]:
            best = (score, x)
    if debug:
        print(f"    slide: best x={best[1]} ncc={best[0]:.3f} (masked px {len(pts)})",
              file=sys.stderr)
    return best[1]


def human_path(x, n=28):
    """伪造人类拖拽轨迹 [[t_ms, x], ...]；最后一点必须精确等于 x。"""
    out, t = [[0, 0]], 0
    for i in range(1, n + 1):
        t += random.randint(18, 34)
        out.append([t, x if i == n else int(round(x * (i / n) ** 0.85 + random.uniform(-1.5, 1.5)))])
    return out


def solve_pow(salt, bits):
    """sha256(f'{salt}:{n}') 前 bits 位为 0（与站点 /assets/pow-worker.js 一致）。"""
    prefix = (salt + ":").encode()
    mask = 0xFFFFFFFF if bits >= 32 else (~(0xFFFFFFFF >> bits)) & 0xFFFFFFFF
    n = 0
    while True:
        if int.from_bytes(hashlib.sha256(prefix + str(n).encode()).digest()[:4], "big") & mask == 0:
            return n
        n += 1


