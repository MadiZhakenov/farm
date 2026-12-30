#!/usr/bin/env python3
"""Матрёшка 2676/2695: кадры собираются в torch на видеокарте (30.12). Раскладка, слои, звук и кодировщик — те же, что в
build_2619_v2.build (проверено сравнением), но игра распаковывается один раз на сцену, стримеры и надписи — один раз на партию.

Прежний путь: ~8 роликов/мин (каждый ролик заново распаковывал запись, PNG-слои и накладывал их процессором, видеокарта 15 %).

Всё в плоскостях YUV 4:2:0, как в ffmpeg-пути (картинки RGB → YUV по BT.601, как swscale): цвета ровно те же, что в сданном 2619.
Каждый готовый файл распаковывается и сверяется покадрово, по всему кадру, с тем, что собрано (блоки 40×40 px).
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import subprocess
import sys
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

import core.qos  # noqa: F401
import build_2676_matr as M
from core import gpu_ffmpeg as G
from core.safe_zones import check_box

V = M.V
torch.set_num_threads(2)                               # свои потоки torch только крутились вхолостую (30.12: 355 с ядра на 12 роликов)
W, H, FPS, SR = 1080, 1920, 30, 48000
DEV = "cuda"
CH = 8                                                   # кадров за один заход на видеокарту
GPU = threading.Lock()
CAP_MB = int(os.environ.get("MATR_CAP_MB", "2000"))      # 30.12: два процесса без лимита заняли 7,7 ГБ (потолок фермы 7,4)
torch.cuda.set_per_process_memory_fraction(CAP_MB / (torch.cuda.get_device_properties(0).total_memory / 2 ** 20))
ENC = threading.Semaphore(3)                             # одновременных кодировщиков (лимит видеопамяти)
FFX = [q for q in V.NVENC]


def _run_raw(args: list[str]) -> bytes:
    r = subprocess.run(["ffmpeg", "-v", "error", *args, "-f", "rawvideo", "-"], capture_output=True)
    if r.returncode or r.stderr.strip():
        raise RuntimeError(r.stderr.decode(errors="replace")[-400:])
    return r.stdout


class Yuv:
    """Кадры 4:2:0 в обычной памяти: Y [n,h,w], C [n,2,h/2,w/2], A [n,h,w] или None."""
    def __init__(self, y, c, a=None, pin=True):
        self.y, self.c, self.a = [t if t is None or not pin or t.is_pinned() else t.pin_memory() for t in (y, c, a)]      # видеокарта берёт прямо отсюда


def load_yuv(path: Path, w: int, h: int, ss: float | None = None, n: int | None = None, pin: bool = True) -> Yuv:
    n = n or V.B.nframes(path)
    a = ["-threads", "4", *(["-ss", f"{ss:.3f}"] if ss is not None else []), "-i", str(path), "-frames:v", str(n), "-pix_fmt", "yuv420p", "-fps_mode", "passthrough"]
    x = torch.empty((n, h * 3 // 2, w), dtype=torch.uint8)
    mv = memoryview(x.numpy()).cast("B")
    chk = subprocess.Popen(["ffmpeg", "-v", "error", *a, "-f", "rawvideo", "md5:"], stdout=subprocess.PIPE)      # вторая распаковка — только сумма
    p = subprocess.Popen(["ffmpeg", "-v", "error", *a, "-f", "rawvideo", "-"], stdout=subprocess.PIPE, bufsize=0)
    k = 0
    while k < len(mv):
        r = p.stdout.readinto(mv[k:k + (4 << 20)])
        if not r:
            break
        k += r
    p.stdout.close()
    if p.wait() or k != len(mv):
        raise RuntimeError(f"{path.name}: распаковано {k} из {len(mv)} байт")
    if hashlib.md5(mv).hexdigest() not in chk.communicate()[0].decode().lower():     # битая память ПК: две распаковки обязаны совпасть
        raise RuntimeError(f"{path.name}: две распаковки не совпали")
    return Yuv(x[:, :h].contiguous(), x[:, h:].reshape(-1, 2, h // 2, w // 2).contiguous(), pin=pin)


def rgba_yuva(im: np.ndarray) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """RGBA uint8 [n,h,w,4] (чётные стороны) → Y, C (4:2:0), A — BT.601, ограниченный диапазон, как swscale."""
    x = torch.from_numpy(im).to(DEV).float()
    r, g, b, a = x[..., 0], x[..., 1], x[..., 2], x[..., 3]
    y = 16 + 0.256788 * r + 0.504129 * g + 0.097906 * b
    u = 128 - 0.148223 * r - 0.290993 * g + 0.439216 * b
    v = 128 + 0.439216 * r - 0.367788 * g - 0.071427 * b
    c = F.avg_pool2d(torch.stack([u, v], 1), 2)
    q = lambda z: z.round().clamp(0, 255).to(torch.uint8).cpu()  # noqa: E731
    return q(y), q(c), q(a)


_L: dict = {}
_LK = threading.Lock()


def layer(pat: str) -> Yuv:
    """Анимация надписи (кадры PNG из gfx_2619.seq) → YUVA в памяти, один раз на партию."""
    with _LK:
        if pat not in _L:
            fs = sorted(Path(pat).parent.glob("*.png"))
            a = np.stack([np.asarray(Image.open(f).convert("RGBA")) for f in fs])
            a = np.pad(a, ((0, 0), (0, a.shape[1] % 2), (0, a.shape[2] % 2), (0, 0)))
            out = [rgba_yuva(a[k:k + 32]) for k in range(0, len(a), 32)]
            _L[pat] = Yuv(*(torch.cat(z) for z in zip(*out)))
        return _L[pat]


def clip(ck: str) -> Yuv:
    with _LK:
        if ck not in _L:
            if V.streamers()[V.CLIPS[ck]["f"]]["green"]:
                fs = sorted(V.key_dir(ck).glob("*.png"))
                with ThreadPoolExecutor(8) as ex:
                    a = np.stack(list(ex.map(lambda f: np.asarray(Image.open(f).convert("RGBA")), fs)))
                a = a[:, :a.shape[1] // 2 * 2, :a.shape[2] // 2 * 2]
                out = [rgba_yuva(a[k:k + 24]) for k in range(0, len(a), 24)]
                _L[ck] = Yuv(*(torch.cat(z) for z in zip(*out)))
            else:
                _L[ck] = load_yuv(V.proxy_path(ck), W, 640)
        return _L[ck]


_SC: collections.OrderedDict = collections.OrderedDict()
_SCK = collections.defaultdict(threading.Lock)


def scene(mid: str) -> tuple[Yuv, int]:
    """Кадры сцены целиком (одна распаковка процессором на все её ролики) и номер первого кадра в scenes.mp4. В памяти — две сцены."""
    with _SCK[mid]:
        if mid not in _SC:
            off = M.offsets()
            w = (M.WIN[mid][2] - M.WIN[mid][1]) if mid in M.WIN else M.OLD[mid][1] - M.OLD[mid][0]
            f0, n = round(off[mid][0] * FPS), round(w * FPS)
            _SC[mid] = (load_yuv(V.FIX, 1920, 886, max(0.0, f0 / FPS - 0.004), n, pin=False), f0)      # сцены сменяются: закреплённую память torch не отдаёт (01:50 — 15,7 ГБ на процесс и отказы)
            while len(_SC) > 2:
                _SC.popitem(last=False)
        return _SC[mid]


def _x_at(keys: list, t: float, lo: float, hi: float) -> float:
    """V.ease_expr числом."""
    keys = sorted(keys)
    cl = lambda q: min(max(q, lo), hi)  # noqa: E731
    if t < keys[0][0] or len(keys) == 1:
        return cl(keys[0][1])
    for (t0, x0), (t1, x1) in zip(keys, keys[1:]):
        if t < t1:
            return cl(x0) + (cl(x1) - cl(x0)) * (1 - math.cos(math.pi * (t - t0) / max(0.05, t1 - t0))) / 2
    return cl(keys[-1][1])


def _over(Y, C, y0, x0, ly, lc, la):
    """Слой поверх кадров (Y [n,H,W], C [n,2,H/2,W/2]) с обрезкой по краям; y0, x0 — чётные; ly/lc/la — float [n,…]."""
    h, w = ly.shape[-2:]
    a0, b0, a1, b1 = max(0, y0), max(0, x0), min(H, y0 + h), min(W, x0 + w)
    if a1 <= a0 or b1 <= b0:
        return
    sy, sx = a0 - y0, b0 - x0
    ly, la = ly[..., sy:sy + a1 - a0, sx:sx + b1 - b0], la[..., sy:sy + a1 - a0, sx:sx + b1 - b0] / 255
    lc = lc[..., sy // 2:(sy + a1 - a0) // 2, sx // 2:(sx + b1 - b0) // 2]
    q = Y[:, a0:a1, b0:b1]
    q += (ly - q) * la
    ca = F.avg_pool2d(la.unsqueeze(1), 2)
    q = C[:, :, a0 // 2:a1 // 2, b0 // 2:b1 // 2]
    q += (lc - q) * ca


_MASK: dict = {}


def _const(key, make):
    if key not in _MASK:
        _MASK[key] = make()
    return _MASK[key]


def _box(x: torch.Tensor, r: int = 3, k: int = 2) -> torch.Tensor:
    for _ in range(k):
        x = F.avg_pool2d(F.pad(x, (r, r, r, r), mode="replicate"), 2 * r + 1, 1)
    return x


def layout(v: dict) -> dict:
    """Те же числа, что в build_2619_v2.build."""
    m = V.MOMENTS[v["mid"]]
    nf = int(round(v["L"] * FPS))
    v = dict(v, L=nf / FPS)
    g0, L, split = v["g0"], v["L"], v["split"]
    track = V.streamer_track(v)
    gl, sl = V.voice_lines(v, track)
    pieces = V.fill_track(v, track)
    e2 = lambda q: int(round(q / 2)) * 2  # noqa: E731
    if split:
        by, bh = 640, H - 640
        promo_y, hook_y, gsub_y, ssub_y, stick_y = 692, 840, 1420, 556, 1150
    else:
        by, bh = 0, H
        promo_y, hook_y, gsub_y, stick_y, ssub_y = 262, 412, 612, 760, None
    ch = V.SH / v["z"]
    cw = ch * W / bh
    cw, ch = e2(min(cw, V.SW)), e2(min(ch, V.SH))
    geo = {c: V.streamer_geom(v, c, by if split else 0) for c in {p["clip"] for p in pieces}}
    sw, sth = max(g[1] for g in geo.values()), max(g[2] for g in geo.values())
    if split:
        sx = sy = 0
    else:
        sx = max(-80, min(W - sw + 80, {"c": (W - sw) // 2, "r": W - sw + 40, "l": -40}[v["side"]]))
        sy = H - sth
    lay = []

    def add(kind, key, make, cx, cy, a, b):
        pat, w_, h_, n_ = V.X.seq(kind, key, make, V.LOCAL / "gfx")
        ox, oy = V.X.seq_center(pat)
        x, y = int(round(cx - ox)) // 2 * 2, int(round(cy - oy)) // 2 * 2
        ck = (pat, x, y)
        if ck not in V._SAFE:
            full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            full.alpha_composite(Image.open(pat.replace("%04d", f"{n_ - 1:04d}")).convert("RGBA"), (x, y))
            bb = full.getchannel("A").point(lambda q: 255 if q > 90 else 0).getbbox()
            V._SAFE[ck] = check_box(W, H, bb) if bb else []
        if V._SAFE[ck]:
            raise RuntimeError(f"{kind}: текст вне безопасной зоны {V._SAFE[ck]}: {key[:50]}")
        lay.append((pat, x, y, a, b))
    X = V.X
    add("promo", f"{V.CODE}", lambda: X.promo_frames(V.CODE, 24.0), W // 2, promo_y, 0, L + 1)
    hk = v["hook"]
    add("hook", hk, lambda: X.hook_frames(hk), W // 2, hook_y + 28 * (len(hk.split("|")) - 1), 0.15, min(3.4, L - 1))
    for k, (a, b, t) in enumerate(gl):
        nb = gl[k + 1][0] if k + 1 < len(gl) else L
        yy = gsub_y if split else m.get("hsub_y", gsub_y + 70) if a < 3.4 else m.get("gsub_y", gsub_y) if not split else gsub_y
        add("gsub", t, lambda t=t: X.sub_frames(t, V.YEL, 46), W // 2, yy, a, min(b + 0.3, nb, L))
    for a, b, t in sl:
        add("ssub", t, lambda t=t: X.sub_frames(t, V.CYAN, 54), W // 2, ssub_y if split else max(gsub_y + 140, sy + 60), a, min(b + 0.35, L))
    sa, sb = [q - g0 for q in m["st_at"]] if "st_at" in m else (m["e"] - g0 + 0.35, m["e"] - g0 + 2.5)
    if not split and any(a < 3.4 and a < sb and b + 0.3 > sa for a, b, _ in gl):
        stick_y = m.get("hsub_y", gsub_y + 70) + 124                                                  # под хуком реплика стоит ниже — плашка к ней не прижимается
    if m.get("sticker") and 0 < sa < L - V.STK_TAIL - 0.1:
        add("stk", m["sticker"], lambda: X.sticker_frames(m["sticker"], -4.0), W // 2, stick_y, sa, min(L - V.STK_TAIL, sb))
    # стример покадрово: (клип, номер кадра) для каждого кадра ролика
    f_in = int(round(pieces[0]["a"] * FPS))
    seq = []
    for p in pieces:
        n_p = int(round(p["b"] * FPS)) - int(round(p["a"] * FPS))
        if n_p <= 0:
            continue
        green = V.streamers()[V.CLIPS[p["clip"]]["f"]]["green"]
        s0 = int(round(p["c0"] * FPS)) if green else math.ceil(p["c0"] * FPS - 1e-3)
        ix = [s0 + j for j in range(n_p)]
        seq += [(p["clip"], q) for q in (ix[::-1] if p["rev"] else ix)]
    st = [None] * nf
    for j, q in enumerate(seq):
        if 0 <= f_in + j < nf:
            st[f_in + j] = q
    t_in, t_out = f_in / FPS, (f_in + len(seq)) / FPS
    if split and any(q is None for q in st):
        raise RuntimeError(f"{v['mid']} {v['combo']}: полоса Папича пустует с кадра {st.index(None)}")
    return dict(v=v, m=m, nf=nf, track=track, gl=gl, sl=sl, by=by, bh=bh, cw=cw, ch=ch, cy=e2((V.SH - ch) / 2), geo=geo, sw=sw, sth=sth, sx=int(sx) // 2 * 2, sy=sy, lay=lay, st=st, t_in=t_in, t_out=t_out)


@torch.inference_mode()
def frames(q: dict, k0: int, k1: int, sc: Yuv, f0: int) -> tuple[torch.Tensor, torch.Tensor]:
    v, nf, by, bh, cw, ch = q["v"], q["nf"], q["by"], q["bh"], q["cw"], q["ch"]
    g_f = math.ceil(v["g0"] * FPS - 1e-3) - f0
    n = k1 - k0
    up = lambda t: t.to(DEV, non_blocking=True).float()  # noqa: E731


    def pick(t, ix):                                      # кадры ix одним непрерывным куском, перестановка — на видеокарте
        lo = min(ix)
        z = up(t[lo:max(ix) + 1])
        return z if ix == list(range(lo, lo + len(z))) else z[torch.tensor([i - lo for i in ix], device=DEV)]
    keys = [(t - v["g0"], x + v["dx"]) for t, x in q["m"]["cx"]]
    Y = torch.empty((n, H, W), device=DEV)
    C = torch.empty((n, 2, H // 2, W // 2), device=DEV)
    ids = [min(g_f + k, len(sc.y) - 1) for k in range(k0, k1)]
    if ids[0] < 0:
        raise RuntimeError("начало ролика раньше сцены")
    xs = [int(_x_at(keys, k / FPS, cw / 2, V.SW - cw / 2) - cw / 2) // 2 * 2 for k in range(k0, k1)]
    j = 0
    while j < n:                                         # соседние кадры с одним окном — одним заходом
        e = j
        while e < n and xs[e] == xs[j]:
            e += 1
        a, x, cy = slice(ids[j], ids[e - 1] + 1), xs[j], q["cy"]
        yy, cc = sc.y[a].to(DEV, non_blocking=True)[:, cy:cy + ch, x:x + cw].float(), sc.c[a].to(DEV, non_blocking=True)[:, :, cy // 2:(cy + ch) // 2, x // 2:(x + cw) // 2].float()
        if len(yy) < e - j:                               # хвост: последний кадр держится
            yy = torch.cat([yy, yy[-1:].expand(e - j - len(yy), -1, -1)])
            cc = torch.cat([cc, cc[-1:].expand(e - j - len(cc), -1, -1, -1)])
        Y[j:e, by:] = F.interpolate(yy[:, None], (bh, W), mode="bicubic", align_corners=False)[:, 0]
        C[j:e, :, by // 2:] = F.interpolate(cc, (bh // 2, W // 2), mode="bicubic", align_corners=False)
        j = e
    if by:
        Y[:, :by], C[:, :, :by // 2] = 16, 128
    if V.SOFT_CHAT:                                      # чат игры растворён
        s = int(round(V.SOFT_CHAT * (bh / H) / 2)) * 2
        sm = _const(("soft", s), lambda: torch.from_numpy(np.asarray(Image.open(V.soft_mask(s))).copy()).to(DEV).float()[None] / 255)
        d = int(round(s / 12 / 2)) * 2
        a = Y[:, by:by + s]
        b = F.interpolate(_box(F.interpolate(a[:, None], (d, 90), mode="area")), (s, W), mode="bicubic", align_corners=False)[:, 0]
        a += (b - a) * sm
        a = C[:, :, by // 2:(by + s) // 2]
        b = F.interpolate(_box(F.interpolate(a, (d // 2, 45), mode="area"), 1), (s // 2, W // 2), mode="bicubic", align_corners=False)
        a += (b - a) * F.avg_pool2d(sm[None], 2)
    gr = _const(("grad", by), lambda: torch.from_numpy(np.asarray(Image.open(V.gradient_png(by, by + 420, 0.62, "s") if by else V.gradient_png(0, 640, 0.55, "f")).convert("RGBA"))[..., 3].copy()).to(DEV).float()[None])
    _over(Y, C, by, 0, torch.full_like(gr, 16.0), torch.full((1, 2, gr.shape[1] // 2, W // 2), 128.0, device=DEV), gr)
    # --- стример
    j = 0
    while j < n:
        ck = q["st"][k0 + j]
        e = j + 1
        if ck is None:
            j = e
            continue
        t = (k0 + j) / FPS
        slide = lambda t: (max(0.0, q["t_in"] + 0.25 - t) / 0.25 * q["sth"] if q["t_in"] > 0.05 else 0) + (max(0.0, t - q["t_out"] + 0.25) / 0.25 * q["sth"] if q["t_out"] < nf / FPS - 0.05 else 0)  # noqa: E731
        y0 = int(q["sy"] + slide(t)) // 2 * 2
        while e < n and q["st"][k0 + e] and q["st"][k0 + e][0] == ck[0] and int(q["sy"] + slide((k0 + e) / FPS)) // 2 * 2 == y0:
            e += 1
        cl = clip(ck[0])
        ix = [min(max(0, q["st"][k0 + z][1]), len(cl.y) - 1) for z in range(j, e)]
        ly, lc = pick(cl.y, ix), pick(cl.c, ix)
        if cl.a is None:
            Y[j:e, :640], C[j:e, :, :320] = ly, lc
        else:
            _, tw, th = q["geo"][ck[0]]
            la = pick(cl.a, ix)
            z = F.interpolate(torch.stack([ly, la], 1), (th, tw), mode="bicubic", align_corners=False, antialias=th < ly.shape[1])
            lc = F.interpolate(lc, (th // 2, tw // 2), mode="bicubic", align_corners=False, antialias=th < ly.shape[1])
            _over(Y[j:e], C[j:e], y0 + q["sth"] - th, q["sx"] + (q["sw"] - tw) // 2 // 2 * 2, z[:, 0].clamp(0, 255), lc.clamp(0, 255), z[:, 1].clamp(0, 255))
        j = e
    # --- надписи
    for pat, x, y, a, b in q["lay"]:
        r = [k for k in range(k0, k1) if (a <= 0 and b >= nf / FPS) or a - 5e-4 <= k / FPS <= b - 0.001]
        if not r:
            continue
        ly = layer(pat)
        ix = [min(len(ly.y) - 1, max(0, math.floor((k / FPS - max(0.0, a)) * FPS + 1e-3))) for k in r]
        if ix[0] == ix[-1]:
            ix = ix[:1]
        s = slice(r[0] - k0, r[-1] - k0 + 1)
        _over(Y[s], C[s], y, x, pick(ly.y, ix), pick(ly.c, ix), pick(ly.a, ix))
    return Y.round_().clamp_(0, 255), C.round_().clamp_(0, 255)


_BUF = threading.local()


def build(v: dict, dest: Path, thr: float = 14.0) -> dict:
    q = layout(v)
    v, nf = q["v"], q["nf"]
    au = V.mix_audio(v, q["track"], q["gl"], q["sl"])
    wav = V.LOCAL / "tmp" / f"{dest.stem}.{threading.get_ident()}.{time.time_ns()}.f32"
    wav.parent.mkdir(parents=True, exist_ok=True)
    au.astype(np.float32).tofile(wav)
    sc, f0 = scene(v["mid"])
    part = dest.with_name(dest.stem + ".part.mp4")
    ref = torch.empty((nf, 3, 240, 135), dtype=torch.uint8, device=DEV)
    if not hasattr(_BUF, "b"):
        _BUF.b = torch.empty((CH, H * 3 // 2, W), dtype=torch.uint8).pin_memory()
    with ENC:
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                              "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav), "-map", "0:v", "-map", "1:a", "-frames:v", str(nf), *FFX,
                              "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", *G.CLEAN, str(part)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for k in range(0, nf, CH):
                e = min(nf, k + CH)
                with GPU:
                    try:
                        Y, C = frames(q, k, e, sc, f0)
                    except torch.cuda.OutOfMemoryError:
                        torch.cuda.empty_cache()
                        Y, C = frames(q, k, e, sc, f0)
                    out = _BUF.b[:e - k]
                    out.copy_(torch.cat([Y.to(torch.uint8), C.to(torch.uint8).reshape(e - k, H // 2, W)], 1), non_blocking=True)      # одним куском: лоскуты шли через лишний буфер
                    r = torch.cat([F.avg_pool2d(Y[:, None], 8), F.avg_pool2d(C, 4)], 1).round().to(torch.uint8)
                    ref[k:e].copy_(r)
                    ev = torch.cuda.Event(blocking=True)
                    ev.record()
                ev.synchronize()
                p.stdin.write(memoryview(out.numpy()).cast("B"))
            p.stdin.close()
            err = p.stderr.read().decode(errors="replace")
            if p.wait(120) or err.strip():
                raise RuntimeError(f"{dest.name}: ffmpeg {err[-400:]}")
        except BaseException:
            p.kill()
            p.wait()                                                   # иначе ffmpeg ещё держит звук, и его ошибка прячет настоящую
            raise
        finally:
            wav.unlink(missing_ok=True)
    q["worst"] = verify(part, ref, thr)
    part.replace(dest)
    return dict(glines=q["gl"], slines=q["sl"], worst=q["worst"], nf=nf)


def verify(part: Path, ref: torch.Tensor, thr: float) -> float:
    """Готовый файл = то, что собрано: каждый кадр, весь кадр, все три плоскости."""
    n, fb = len(ref), 3 * 240 * 135
    if not hasattr(_BUF, "v"):
        _BUF.v = torch.empty((64, 3, 240, 135), dtype=torch.uint8).pin_memory()
    mv = memoryview(_BUF.v.numpy()).cast("B")
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "3", "-i", str(part), "-vf", "scale=135:240:flags=area,format=yuv444p", "-pix_fmt", "yuv444p",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
    worst, k = [], 0
    while True:
        m = 0
        while m < len(mv):
            r = p.stdout.readinto(mv[m:])
            if not r:
                break
            m += r
        e = m // fb
        if e and k + e <= n:
            with GPU, torch.inference_mode():
                d = (_BUF.v[:e].to(DEV).to(torch.int16) - ref[k:k + e]).abs().amax(1, keepdim=True).float()
                worst += F.avg_pool2d(d, 5).amax((1, 2, 3)).tolist()
        k += e
        if m < len(mv):
            break
    err = p.stderr.read().decode(errors="replace").strip()
    p.stdout.close()
    if p.wait() or err or k != n:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{part.name}: кадров {k} из {n} {err[-300:]}")
    if max(worst) > thr:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{part.name}: кадры не как собрано {[i for i, x in enumerate(worst) if x > thr][:6]}, отличие {max(worst):.0f}")
    return round(max(worst), 1)


def qa(pid: str, only: str, jobs: int, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rows = M.plan(pid)
    want = [(m, c) for m in V.MOMENTS for c in V.PLAN_M[m]] if only == "all" else [tuple(x.split(":")) for x in only.split(",")]
    pick = [next(r for r in rows if r["mid"] == m and r["combo"] == c) for m, c in want]
    t0 = time.time()

    def one(v):
        d = out / f"{pid}_test_{v['mid']}_{v['combo']}.mp4"
        t = time.time()
        try:
            i = build(v, d)
        except Exception as e:  # noqa: BLE001
            return f"ОШИБКА {d.name}: {str(e)[-500:]}"
        return f"{d.name}: {i['nf'] / FPS:.1f} с, {time.time() - t:.1f} с, отличие {i['worst']} | {v['hook']} | " + " / ".join(
            f"{a:.1f}-{b:.1f} {x}" for a, b, x in sorted([*i["glines"], *[(a, b, "СТРИМЕР " + x) for a, b, x in i["slines"]]]))
    with ThreadPoolExecutor(jobs) as ex:
        for s in ex.map(one, pick):
            print(s, flush=True)
    print(f"{len(pick)} за {time.time() - t0:.0f} с = {len(pick) / (time.time() - t0) * 60:.0f}/мин, видеопамять пик {torch.cuda.max_memory_allocated() / 2 ** 20:.0f} МБ")


def batch(pid: str, jobs: int, part: int = 0, parts: int = 1) -> int:
    """Порядок: площадка → сцена (сцена распаковывается один раз). Готовое пропускается; ошибка — до 4 попыток, последние с другими числами."""
    from core.farm_node import Progress
    rows = M.plan(pid)
    pl = list(M.PROJ[pid])
    mids = list(V.MOMENTS)
    rows.sort(key=lambda v: (pl.index(v["plat"]), mids.index(v["mid"]), v["n"]))
    have = sum(M.out_path(pid, v).exists() for v in rows)
    todo = [v for v in rows[part::parts] if not M.out_path(pid, v).exists()]      # доля — по номеру в плане: процессы не пересекаются, когда бы ни стартовали
    prog = Progress(f"matr_gpu.py --id {pid}")
    log = M.ROOT / "output" / "_work" / pid / "built.jsonl"
    lk, made, errs, t0 = threading.Lock(), [0], [0], time.time()

    left, nxt = collections.Counter((v["plat"], v["mid"]) for v in todo), {}
    seq = list(left)
    for a, b in zip(seq, seq[1:]):
        nxt[a] = b[1]

    def ahead(v):                                          # за 10 роликов до смены сцены следующая уже распаковывается — без простоя
        with lk:
            key = (v["plat"], v["mid"])
            left[key] -= 1
            go = left[key] == 10 and key in nxt
        if go:
            threading.Thread(target=lambda: scene(nxt[key]), daemon=True).start()

    def one(v):
        ahead(v)
        d = M.out_path(pid, v)
        d.parent.mkdir(parents=True, exist_ok=True)
        for alt in (0, 0, 1, 2):
            try:
                i = build(v if not alt else V.make_row(v["i"], v["plat"], v["n"], alt, v["combo"], strict=False), d)
                break
            except Exception as e:  # noqa: BLE001
                print(time.strftime("%H:%M:%S"), "повтор", d.name, str(e)[-300:], flush=True)
        else:
            errs[0] += 1
            return
        with lk:
            made[0] += 1
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(f=d.name, mid=v["mid"], combo=v["combo"], hook=v["hook"], g0=v["g0"], nf=i["nf"], worst=i["worst"]), ensure_ascii=False) + "\n")
            prog(f"POST-{pid} Матрёшка: сборка", min(len(rows), have + made[0] * parts), len(rows))
            if made[0] % 50 == 0:
                print(time.strftime("%H:%M:%S"), f"часть {part + 1}/{parts}: {made[0]} из {len(todo)}, {made[0] / (time.time() - t0) * 60:.0f}/мин", flush=True)
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, todo))
    print(time.strftime("%H:%M:%S"), f"часть {part + 1}/{parts}: готово {made[0]} из {len(todo)}, ошибок {errs[0]}, {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 1 if errs[0] else 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["qa", "batch"])
    ap.add_argument("--id", default="2676", choices=list(M.PROJ))
    ap.add_argument("--only", default="all")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--out")
    ap.add_argument("--part", type=int, default=0)
    ap.add_argument("--parts", type=int, default=1)
    a = ap.parse_args()
    M.setup(a.id)
    if a.mode == "qa":
        qa(a.id, a.only, a.jobs, Path(a.out or M.ROOT / "output" / "_work" / a.id / "qa_gpu"))
    else:
        sys.exit(batch(a.id, a.jobs, a.part, a.parts))
