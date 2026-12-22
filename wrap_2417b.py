"""POST-2417: те же форматы, что wrap_2417.render, но кадры идут ПАЧКАМИ по B (16) в половинной точности (fp16),
цвета раздельными плоскостями (N, 3, H, W). Одна команда на 16 кадров вместо 16 команд — Python и мелкие запуски
видеокарты больше не узкое место; перевод цвета — одна свёртка 1×1 (cudnn). Чтение/запись — один кусок на пачку.

Раскладки, размеры, тайминги — как в одобренных тестах (wrap_2417.render). Проверка — кадры 96×54 снимаются при сборке
(wrap_2417.THUMBS / AD_THUMBS), как и раньше."""
from __future__ import annotations

import os
import math
import queue
import subprocess
import threading
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

import wrap_2417 as Wr

DEV, H, W, FPS = Wr.DEV, Wr.H, Wr.W, Wr.FPS
G = Wr.G
B = 8
HF = torch.float16

_off = torch.tensor([16.0, 128.0, 128.0], device=DEV)
W_YUV = Wr._M.reshape(3, 3, 1, 1).to(HF)
B_YUV = _off.to(HF)
W_RGB = Wr._MI.reshape(3, 3, 1, 1).to(HF)
B_RGB = (-(Wr._MI @ _off)).to(HF)


def nv12_rgb(g: torch.Tensor, h: int, w: int) -> torch.Tensor:
    """(k, n) nv12 uint8 → (k, 3, h, w) RGB fp16 0…255."""
    k = g.shape[0]
    y = g[:, :h * w].view(k, 1, h, w).to(HF)
    uv = g[:, h * w:].view(k, h // 2, w // 2, 2).permute(0, 3, 1, 2).to(HF)
    uv = F.interpolate(uv, scale_factor=2, mode="nearest")
    return F.conv2d(torch.cat([y, uv], 1), W_RGB, B_RGB).clamp_(0, 255)


def to_yuv(x: torch.Tensor) -> torch.Tensor:
    """(k, 3, H, W) RGB → (k, H*W*3/2) nv12 uint8 (Y, затем UV через один) — кодировщику не нужно переводить формат
    (с yuv420p ffmpeg/NVENC переводил его ядрами видеокарты: ~20 % вычислений на каждый кодировщик)."""
    k = x.shape[0]
    yuv = F.conv2d(x.clamp(0, 255), W_YUV, B_YUV)
    uv = F.avg_pool2d(yuv[:, 1:3], 2).permute(0, 2, 3, 1)
    return torch.cat([yuv[:, 0].reshape(k, -1), uv.reshape(k, -1)], 1).round_().clamp_(0, 255).to(torch.uint8)


def thumbs(x: torch.Tensor) -> torch.Tensor:
    return F.interpolate(x, size=(96, 54), mode="area").round_().clamp_(0, 255).to(torch.uint8).permute(0, 2, 3, 1)


class Reader:
    """Кадры пачками: ffmpeg (NVDEC) → nv12 → закреплённая память → видеокарта одним куском → RGB fp16."""

    def __init__(self, path: Path, t0: float = 0.0, dur: float | None = None, size=None, crop=None, dec=None):
        # распаковка в полный размер (-hwaccel cuda, без -resize: уменьшение в cuvid идёт ядрами видеокарты ~15 % на
        # каждый поток); обрезка и уменьшение — здесь, одной командой на пачку
        self.crop, self.dec = crop, dec
        fr = Wr.FrameReader.__new__(Wr.FrameReader)
        Wr.FrameReader.__init__(fr, path, t0, dur, None if dec else size)
        self.p, self.w, self.h, self.n = fr.p, fr.w, fr.h, fr.n
        self.pins = [torch.empty((B, self.n), dtype=torch.uint8).pin_memory() for _ in range(2)]
        self.evs = [None, None]
        self.i = 0
        self.g = torch.empty((B, self.n), dtype=torch.uint8, device=DEV)
        self.last = None
        self.keep: list | None = None

    def read(self, k: int) -> torch.Tensor:
        pin = self.pins[self.i]
        if self.evs[self.i] is not None:
            self.evs[self.i].synchronize()
        mv = memoryview(pin.numpy()).cast("B")
        need, got = k * self.n, 0
        while got < need:
            r = self.p.stdout.readinto(mv[got:need])
            if not r:
                break
            got += r
        full = got // self.n
        out = None
        if full:
            g = self.g[:full]
            g.copy_(pin[:full], non_blocking=True)
            ev = torch.cuda.Event(blocking=True)
            ev.record()
            self.evs[self.i] = ev
            out = nv12_rgb(g, self.h, self.w)
            if self.dec:
                if self.crop:
                    t, b, l, r = self.crop
                    out = out[:, :, t:self.h - b, l:self.w - r]
                dw, dh = self.dec
                if out.shape[-2:] != (dh, dw):
                    out = F.interpolate(out, size=(dh, dw), mode="area")
            if self.keep is not None:
                self.keep.append(thumbs(out))
            self.last = out[-1:]
        self.i ^= 1
        if full < k:                                       # конец файла: держим последний кадр
            pad = self.last.expand(k - full, -1, -1, -1)
            out = pad.clone() if out is None else torch.cat([out, pad], 0)
        return out

    def close(self):
        self.p.kill()


class Writer:
    def __init__(self, out: Path):
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "nv12", "-s", f"{W}x{H}",
                                   "-r", str(FPS), "-i", "-", "-c:v", "h264_nvenc", "-preset", "p1", "-bf", "0", "-rc", "vbr",
                                   "-cq", "21", "-maxrate", "9M", "-bufsize", "18M", "-f", "h264", str(out)],
                                  stdin=subprocess.PIPE) if os.environ.get("W2417_TCP") != "1" else \
            __import__("core.tcp_io", fromlist=["x"]).PopenIn(
                ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "nv12", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                 "-c:v", "h264_nvenc", "-preset", "p1", "-bf", "0", "-rc", "vbr", "-cq", "21", "-maxrate", "9M", "-bufsize", "18M",
                 "-f", "h264", str(out)])   # вход по TCP (core/tcp_io.py); W2417_PIPE=1 — по-старому, трубой
        self.n = W * H * 3 // 2
        self.q: queue.Queue = queue.Queue(maxsize=3)
        self.th_: list = []
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def _run(self):
        pin = torch.empty((B, self.n), dtype=torch.uint8).pin_memory()
        while (it := self.q.get()) is not None:
            y, ev = it
            ev.synchronize()
            k = y.shape[0]
            pin[:k].copy_(y)
            self.p.stdin.write(memoryview(pin[:k].numpy()).cast("B"))

    def put(self, x: torch.Tensor):
        self.th_.append(thumbs(x))
        y = to_yuv(x)
        ev = torch.cuda.Event(blocking=True)
        ev.record()
        self.q.put((y, ev))

    def close(self):
        self.q.put(None)
        self.th.join()
        self.p.stdin.close()
        if self.th_:
            Wr.THUMBS[threading.get_ident()] = torch.cat(self.th_).cpu().numpy()
        return self.p.wait()


# ---------- помощники (N, 3, h, w) ----------
def blur_bg(x: torch.Tensor, dark: float, size) -> torch.Tensor:
    s = F.interpolate(x, size=(x.shape[2] // 12, x.shape[3] // 12), mode="area")
    for _ in range(3):
        s = F.avg_pool2d(F.pad(s, (3, 3, 3, 3), mode="replicate"), 7, stride=1)
    return F.interpolate(s, size=size, mode="bilinear", align_corners=False) * dark


def mask(m: torch.Tensor) -> torch.Tensor:
    """(h, w) маска → (1, 1, h, w) fp16."""
    return m.to(HF)[None, None]


def blend(dst: torch.Tensor, src, a, y: int, x: int) -> None:
    """dst (N,3,H,W); src (N|1,3,h,w) или цвет; a — (1|N,1,h,w) или число."""
    img = isinstance(src, torch.Tensor) and tuple(src.shape[-2:]) != (1, 1)
    h, w = src.shape[-2:] if img else a.shape[-2:]
    y0, y1, x0, x1 = max(0, y), min(dst.shape[2], y + h), max(0, x), min(dst.shape[3], x + w)
    if y0 >= y1 or x0 >= x1:
        return
    d = dst[:, :, y0:y1, x0:x1]
    s = src[:, :, y0 - y:y1 - y, x0 - x:x1 - x] if img else src
    if isinstance(a, torch.Tensor):
        aa = a[:, :, y0 - y:y1 - y, x0 - x:x1 - x]
        d.mul_(1 - aa).add_(s * aa)
    else:
        d.mul_(1 - a).add_(s * a)


def rgba_chw(t: torch.Tensor):
    """(h, w, 4) float 0…255 → (1,3,h,w) fp16, (1,1,h,w) альфа 0…1."""
    x = t.permute(2, 0, 1)[None].to(HF)
    return x[:, :3], x[:, 3:4] / 255


def shadow(al: torch.Tensor, k: int = 21, a: float = 0.45) -> torch.Tensor:
    """Мягкая тень альфы (N,1,h,w) того же размера (размытие в 1/4)."""
    h, w = al.shape[-2:]
    q = F.avg_pool2d(al, 4, ceil_mode=True)
    kk = max(3, (k // 4) | 1)
    for _ in range(3):
        q = F.avg_pool2d(q, kk, stride=1, padding=kk // 2)
    return F.interpolate(q, size=(h, w), mode="bilinear", align_corners=False) * a


def gather_cut(names_idx: list[tuple[str, int, bool]], pin: torch.Tensor) -> torch.Tensor:
    """Кадры креатора из заготовок npy (RGBA 540×960) → (k, 4, 960, 540) fp16 (зеркало по флагу)."""
    k = len(names_idx)
    for i, (name, idx, _) in enumerate(names_idx):
        if name not in Wr.CUTS:
            Wr.CUTS[name] = np.load(Wr.CUT_DIR / f"{name}.npy", mmap_mode="r")
        arr = Wr.CUTS[name]
        pin[i].numpy()[:] = arr[min(len(arr) - 1, idx)]
    g = pin[:k].to(DEV, non_blocking=False).permute(0, 3, 1, 2).to(HF)
    fl = [i for i, (_, _, f) in enumerate(names_idx) if f]
    if fl:
        g[fl] = g[fl].flip(3)
    return g


def crop_grid(src: torch.Tensor, rects: list[tuple[float, float, float, float]], oh: int, ow: int) -> torch.Tensor:
    """Из каждого кадра src (k,C,fh,fw) вырез (x0, y0, cw, ch) в пикселях → (k,C,oh,ow) (билинейно)."""
    k, _, fh, fw = src.shape
    t = np.zeros((k, 2, 3), np.float32)
    for i, (x0, y0, cw, ch) in enumerate(rects):
        t[i, 0, 0] = cw / fw
        t[i, 0, 2] = (2 * x0 + cw) / fw - 1
        t[i, 1, 1] = ch / fh
        t[i, 1, 2] = (2 * y0 + ch) / fh - 1
    th = torch.from_numpy(t).to(DEV)
    grid = F.affine_grid(th, (k, 1, oh, ow), align_corners=False).to(HF)
    return F.grid_sample(src, grid, mode="bilinear", padding_mode="border", align_corners=False)


def face_rect(box, fh, fw, out_h, out_w, face_frac, zoom, eye_y, shift):
    """Как wrap_2417.face_crop: прямоугольник выреза (x0, y0, cw, ch)."""
    face_h = (box[3] - box[1]) * fh
    ch = min(fh, face_h / face_frac / zoom)
    cw = ch * out_w / out_h
    if cw > fw:
        cw = fw
        ch = cw * out_h / out_w
    cx = (box[0] + box[2]) / 2 * fw
    cy = box[1] * fh + face_h * 0.42
    x0 = min(max(0, cx - cw / 2 + shift[0] * cw), fw - cw)
    y0 = min(max(0, cy - ch * eye_y + shift[1] * ch), fh - ch)
    return x0, y0, cw, ch


def creator_plan(cr: Wr.Creator, ts) -> tuple[list, list, list]:
    """На каждый момент t: (имя, кадр, зеркало), рамка лица (с учётом зеркала), номер куска."""
    ni, boxes, ks = [], [], []
    for t in ts:
        k = next((i for i, (a, b, _) in enumerate(cr.segs) if a <= t < b), len(cr.segs) - 1)
        a = cr.segs[k][0]
        name, st0, flip = cr.picks[k]
        cr.j = cr.lib[name]["j"]
        st = st0 + (t - a)
        box = cr.face_box(st)
        fl = cr.mirror != flip
        if fl:
            box = np.array([1 - box[2], box[1], 1 - box[0], box[3]])
        ni.append((name, int(round(st * FPS)), fl))
        boxes.append(box)
        ks.append(k)
    return ni, boxes, ks


def render(fmt: str, ad: Path, dest: Path, creator: str | None, lib: dict, *, mirror=False, other: Path | None = None,
           other_t0: float = 0.0, log=print, opts: dict | None = None) -> dict:
    opts = opts or {}
    Bt = Wr.beats(ad) if fmt in ("BC", "D1", "D2") else None
    D = Bt.dur if Bt else Wr.G_dur(ad)
    segs = Bt.segments() if Bt else []
    info = {"fmt": fmt, "ad": ad.name, "segs": segs}
    cr = None
    if fmt in ("BC", "D1", "D2"):
        names = Wr.PEOPLE[creator]
        r = Wr.plan_track({k: lib[k]["F"] for k in names}, segs)
        assert r, f"{creator}: нет кусков под такты"
        info["creator"], info["picks"], info["score"] = creator, r[1], r[0]
        cr = Wr.Creator(lib, segs, r[1], mirror=mirror)
    if fmt in ("D1", "D2"):
        rd = Reader(ad, 0, None, crop=(150, H - 150 - 1547, 0, 0), dec=(810, 1160))
    elif fmt in ("I", "C"):
        rd = Reader(ad, 0, None, dec=(G._even(W * 1160 / H), 1160))
    elif fmt == "F":
        rd = Reader(ad, 0, None, dec=(G._even(W * 0.8), G._even(H * 0.8)))
    else:
        rd = Reader(ad, 0, None, (W, H))
    rd.keep = []
    n = int(round(D * FPS))
    tmp = dest.with_suffix(".h264")
    wr = Writer(tmp)
    pre = 0.0
    import build_2417 as M
    sl = None
    if fmt == "A":                       # 1,6 с реакции + подпись, дальше реклама как есть
        pre = 1.6
        cap = M.text_layer(opts["cap"], M.font("bold", 64), 318, name=f"A_{dest.stem}")
        cap_rgb, cap_a = rgba_chw(torch.from_numpy(np.asarray(Image.open(cap).convert("RGBA"))).to(DEV).float())
        cap.unlink(missing_ok=True)
        fa = Reader(ROOT_GEN / f"{opts['face']}.mp4", opts["fs"], pre + 0.3, (W, H))
        left = int(round(pre * FPS))
        while left > 0:
            k = min(B, left)
            x = fa.read(k)
            if mirror:
                x = x.flip(3)
            blend(x, cap_rgb, cap_a, 0, 0)
            wr.put(x)
            left -= k
        fa.close()
    elif fmt == "F":
        bg = torch.tensor(opts.get("bg", (14, 14, 14)), device=DEV).float()
        title = M.text_layer(opts["title"], M.font("bold", 54), 262, accent={1: Wr.RED} if len(opts["title"]) > 1 else None,
                             name=f"F_{dest.stem}", shadow=False)
        tit = torch.from_numpy(np.asarray(Image.open(title).convert("RGBA"))).to(DEV).float()
        title.unlink(missing_ok=True)
        fw_, fh_ = G._even(W * 0.8), G._even(H * 0.8)
        fx, fy, fr_r = (W - fw_) // 2, 352, 36
        fmask = mask(Wr.rrect(fh_, fw_, fr_r))
        fring = (Wr.rrect(fh_ + 8, fw_ + 8, fr_r + 4) - F.pad(Wr.rrect(fh_, fw_, fr_r), (4, 4, 4, 4))).clamp(0, 1)
        fb = bg.expand(H, W, 3).clone()
        Wr.put_rgba(fb, tit, 0, 0)
        Wr.blend(fb, torch.tensor(Wr.RED, device=DEV).float().expand(fh_ + 8, fw_ + 8, 3), fring, fy - 4, fx - 4)
        fbase = fb.permute(2, 0, 1)[None].to(HF)
    elif fmt in ("C", "I"):
        OH, AH = 760, 1160
        aw = G._even(W * AH / H)
        amask = mask(Wr.rrect(AH, aw, 28))
        sw_, sh_ = Wr.RL.probe(other)[:2]
        if fmt == "C":
            y0_ = min(sh_ - OH, int(opts.get("slime_y", sh_ * 0.30)))
            sl = Reader(other, other_t0, D + 1, crop=(y0_, sh_ - y0_ - OH, 0, 0), dec=(W, OH))
        else:
            y0_ = int(sh_ * 0.30)
            ch_ = int(sw_ * OH / W) // 2 * 2
            sl = Reader(other, other_t0, D + 1, crop=(y0_, sh_ - y0_ - ch_, 0, 0), dec=(W, OH))
            trk = mask(Wr.rrect(14, 800, 7))
            xs = torch.arange(800, device=DEV).float() + 0.5
            ys = torch.arange(14, device=DEV).float()[:, None] + 0.5
            red = torch.tensor(Wr.RED, device=DEV).to(HF)[None, :, None, None]
            timers: dict = {}
    elif fmt in ("D1", "D2"):
        OH, AH = 760, 1160
        ay, oy = (OH, 0) if fmt == "D1" else (0, AH)
        aw = 810
        cpin = torch.empty((B, 960, 540, 4), dtype=torch.uint8).pin_memory()
    elif fmt == "BC":
        s_a, s_b = Bt.spans[0][0], Bt.spans[-1][1]
        CARD = 0.66
        FACE_PX, CUT_H, FACE_CX, LIFT = 235, 900, 790, 150
        cmask: dict = {}
        cpin = torch.empty((B, 960, 540, 4), dtype=torch.uint8).pin_memory()
        CY0 = max(0, H - CUT_H - 140)                     # холст выреза: низ кадра
        CHh = H - CY0
        Yc = torch.arange(CY0, H, device=DEV).float()[:, None]
        Xc = torch.arange(W, device=DEV).float()[None]
        fade = torch.ones(CHh, device=DEV)
        rr = (Yc[:, 0] - (H - LIFT)) / (LIFT + 19)
        fade = (1 - rr.clamp(0, 1))                       # низ мягко в ноль (по пояс)
        fade = fade.to(HF)[None, None, :, None]

    for i0 in range(0, n, B):
        k = min(B, n - i0)
        ts = [(i0 + i) / FPS for i in range(k)]
        a = rd.read(k)
        if fmt == "A":
            out = a
        elif fmt == "F":
            out = fbase.expand(k, -1, -1, -1).clone()
            blend(out, a, fmask, fy, fx)
        elif fmt == "C":
            out = torch.empty(k, 3, H, W, device=DEV, dtype=HF)
            s = sl.read(k)
            out[:, :, :OH] = s.flip(3) if mirror else s
            out[:, :, OH:] = blur_bg(a, 0.6, (AH, W))
            blend(out, a, amask, OH, (W - aw) // 2)
        elif fmt == "I":
            out = torch.empty(k, 3, H, W, device=DEV, dtype=HF)
            out[:, :, :OH] = sl.read(k)
            out[:, :, OH:] = blur_bg(a, 0.6, (AH, W))
            blend(out, a, amask, OH, (W - aw) // 2)
            blend(out, 255.0, trk * 0.45, OH - 7, 140)
            fwv = torch.tensor([max(14, int(800 * min(1.0, t / D))) for t in ts], device=DEV).float()[:, None, None]
            dx = torch.clamp(torch.maximum(7 - xs[None, None], xs[None, None] - (fwv - 7)), min=0)
            dy = torch.clamp(torch.maximum(7 - ys, ys - 7), min=0)[None]
            pm = torch.clamp(0.5 - (torch.sqrt(dx * dx + dy * dy) - 7) / 1.5, 0, 1) * (xs[None, None] < fwv)
            blend(out, red, pm[:, None].to(HF), OH - 7, 140)
            lefts = [max(0, int(math.ceil(D - t))) for t in ts]
            for lv in sorted(set(lefts)):
                if lv not in timers:
                    timers[lv] = rgba_chw(Wr.text_img(f"0:{lv:02d}", 44, outline=5))
                ti_rgb, ti_a = timers[lv]
                idx = [i for i, v in enumerate(lefts) if v == lv]
                sub = out[idx]
                blend(sub, ti_rgb, ti_a, OH - 7 - 14 - ti_rgb.shape[2], 940 - ti_rgb.shape[3])
                out[idx] = sub
        elif fmt in ("D1", "D2"):
            out = torch.zeros(k, 3, H, W, device=DEV, dtype=HF)
            out[:, :, ay:ay + AH] = blur_bg(a, 0.45, (AH, W))
            out[:, :, ay:ay + AH, (W - aw) // 2:(W + aw) // 2] = a
            ni, boxes, ks = creator_plan(cr, ts)
            src = gather_cut(ni, cpin)[:, :3]
            fh, fw = src.shape[-2:]
            rects = [face_rect(bx, fh, fw, OH, W, 0.36, 1.0 if kk % 2 == 0 else 1.18, 0.42, Wr.drift(t))
                     for bx, kk, t in zip(boxes, ks, ts)]
            out[:, :, oy:oy + OH] = crop_grid(src, rects, OH, W)
            sy = OH if fmt == "D1" else AH
            out[:, :, sy - 2:sy + 2] *= 0.3
        elif fmt == "BC":
            out = a.clone()
            kcs = [Wr.ease((t - s_a + 0.05) / 0.4) * (1 - Wr.ease((t - s_b + 0.3) / 0.4)) for t in ts]
            groups: dict = {}
            for i, kc in enumerate(kcs):
                if kc > 0.002:
                    sc = 1 - (1 - CARD) * kc
                    hh, w2 = int(H * sc) // 2 * 2, int(W * sc) // 2 * 2
                    xx = int(round((W - w2) / 2 * (1 - kc) + 30 * kc))
                    yy = int(round((H - hh) / 2 * (1 - kc) + 190 * kc))
                    groups.setdefault((hh, w2, xx, yy, round(kc, 3)), []).append(i)
            for (hh, w2, xx, yy, kc), idx in groups.items():
                aa = a[idx]
                o = blur_bg(aa, 0.5, (H, W)) * kc + aa * (1 - kc)
                key = (hh, w2, kc)
                if key not in cmask:
                    al_ = Wr.rrect(hh, w2, 44 * kc + 0.5)
                    cmask[key] = (mask(al_), mask(Wr.soft_shadow(al_, 30, 21, 0.5 * kc)))
                al, csh = cmask[key]
                blend(o, 0.0, csh, yy - 30 + 10, xx - 30)
                small = F.interpolate(aa, size=(hh, w2), mode="bilinear", align_corners=False, antialias=True)
                blend(o, small, al, yy, xx)
                out[idx] = o
            # вырез креатора: каждый кадр — своя рамка (лицо, дрейф), всё одной выборкой по холсту низа кадра
            ni, boxes, ks = creator_plan(cr, ts)
            src = gather_cut(ni, cpin)                          # (k,4,960,540)
            fh, fw = src.shape[-2:]
            tn = np.zeros((k, 2, 3), np.float32)
            wb = np.zeros((k, 4), np.float32)                    # окно выреза: py, py+oh, px, px+ow
            for i, (bx, kk, t) in enumerate(zip(boxes, ks, ts)):
                zoom = 1.0 if kk % 2 == 0 else 1.12
                face_h = (bx[3] - bx[1]) * fh
                sc_c = FACE_PX * zoom / face_h
                dx_, dy_ = Wr.drift(t, 0.6)
                chh = CUT_H / sc_c
                cw = min(fw, chh * 0.85)
                cx = (bx[0] + bx[2]) / 2 * fw + dx_ * cw
                y0 = max(0.0, bx[1] * fh - face_h * 0.6 + dy_ * chh)
                x0 = min(max(0.0, cx - cw / 2), fw - cw)
                y1 = min(fh, y0 + chh)
                y1 = min(y1, y0 + CUT_H / sc_c)
                y1 = y0 + min(y1 - y0, (H + 20 - 1240 + face_h * sc_c * 0.6) / sc_c)
                oh = int((y1 - y0) * sc_c) // 2 * 2
                ow = int(cw * sc_c) // 2 * 2
                px = int(FACE_CX - ow / 2)
                py = H - oh + 20
                sx, sy_ = ow / cw, oh / (y1 - y0)
                # холст (X, Y) → кадр: xs = x0 + (X - px)/sx ; ys = y0 + (Y - py)/sy (нормированные координаты)
                # affine_grid: нормированный X_n ∈[-1,1] по ширине W холста, Y_n по высоте CHh
                ax = (W / 2) / sx / (fw / 2)
                bx_ = ((W / 2 - 0.5 - px + 0.5) / sx + x0) / (fw / 2) - 1
                ay_ = (CHh / 2) / sy_ / (fh / 2)
                by_ = ((CY0 + CHh / 2 - py) / sy_ + y0) / (fh / 2) - 1
                tn[i, 0, 0], tn[i, 0, 2] = ax, bx_
                tn[i, 1, 1], tn[i, 1, 2] = ay_, by_
                wb[i] = (py, py + oh, px, px + ow)
            th = torch.from_numpy(tn).to(DEV)
            wbt = torch.from_numpy(wb).to(DEV)[:, :, None, None]
            win = ((Yc[None] >= wbt[:, 0:1]) & (Yc[None] < wbt[:, 1:2]) & (Xc[None] >= wbt[:, 2:3]) & (Xc[None] < wbt[:, 3:4]))
            win = win.to(HF)
            grid = F.affine_grid(th, (k, 1, CHh, W), align_corners=False).to(HF)
            im = F.grid_sample(src, grid, mode="bilinear", padding_mode="zeros", align_corners=False)
            al = im[:, 3:4] / 255 * win * fade
            reg = out[:, :, CY0:H]
            shd = shadow(al, 21, 0.45)
            shd = F.pad(shd, (0, 0, 8, 0))[:, :, :CHh]                     # тень на 8 px ниже
            reg.mul_(1 - shd)
            reg.mul_(1 - al).add_(im[:, :3] * al)
        wr.put(out)
    rd.close()
    Wr.AD_THUMBS[threading.get_ident()] = torch.cat(rd.keep).cpu().numpy() if rd.keep else None
    if sl:
        sl.close()
    wr.close()
    aud = ["-i", str(ad)]
    fc, amap = [], "1:a"
    if fmt == "A":
        dl = int(pre * 1000)
        aud += ["-i", str(M.whoosh_wav())]
        fc = ["-filter_complex", f"[1:a]aresample=48000,adelay={dl}|{dl}[aa];[2:a]aresample=48000,adelay={dl - 250}|{dl - 250},"
                                 f"volume=-6dB[wh];[aa][wh]amix=inputs=2:normalize=0:duration=first[a]"]
        amap = "[a]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-r", str(FPS), "-i", str(tmp), *aud, *fc, "-map", "0:v", "-map", amap,
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", *G.CLEAN, "-t", f"{D + pre:.3f}", str(dest)],
                   check=True)
    tmp.unlink(missing_ok=True)
    return info


ROOT_GEN = Wr.ROOT / "downloads/2417_gen/proxy"
