"""Skinive 2000 — сборка ролика на видеокарте (20.11, юзер: «пусть видюха работает больше, проц — меньше»).

То же, что skinive2000_batch.render_fused, но склейка слоёв — в torch на видеокарте:
  • ffmpeg только распаковывает (cuvid: обрезка и масштаб в распаковщике) куски в сырые кадры nv12 и кодирует (NVENC)
    готовые кадры yuv420p — процессорных фильтров (pad, overlay ×4–8, alphamerge, перевод форматов) больше нет;
  • слои «света», дисклеймер, подписи/наклейка — один раз переводятся в Y/U/V + альфа (BT.601, как overlay ffmpeg)
    и накладываются на кадры кусками по 30 кадров;
  • вырез реакции — из matte/<имя>_stack.mp4 (человек сверху, маска снизу), место по кускам как в render_fused.
Проверки — прежние (одна распаковка готового, покадровая сверка с исходниками, пустые/повторы, отпечатки).
"""
from __future__ import annotations

import math
import random
import subprocess
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as TF
from PIL import Image

W, H, FPS = 1080, 1920, 30
DEV = "cuda" if torch.cuda.is_available() else "cpu"
DT = torch.float16 if DEV == "cuda" else torch.float32
CH = 30                                                    # кадров за раз (память видеокарты)


def _even_box(bb):
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    x1, y1 = min(W, (bb[2] + 1) // 2 * 2), min(H, (bb[3] + 1) // 2 * 2)
    return x0, y0, x1, y1


def _yuva(img: Image.Image):
    """RGBA → (Y, U, V, A, A2) на видеокарте: BT.601 «tv» (как перевод ffmpeg перед overlay), цвет — 4:2:0."""
    a = torch.from_numpy(np.asarray(img.convert("RGBA"), np.uint8).copy()).to(DEV).float()
    r, g, b, al = a[..., 0], a[..., 1], a[..., 2], a[..., 3] / 255
    y = 16 + 0.257 * r + 0.504 * g + 0.098 * b
    u = 128 - 0.148 * r - 0.291 * g + 0.439 * b
    v = 128 + 0.439 * r - 0.368 * g - 0.071 * b
    p = lambda t: TF.avg_pool2d(t[None, None], 2)[0, 0]  # noqa: E731
    return y.to(DT), p(u).to(DT), p(v).to(DT), al.to(DT), p(al).to(DT)


def _pad_yuv(hexcol: str):
    c = hexcol.replace("0x", "")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (16 + 0.257 * r + 0.504 * g + 0.098 * b, 128 - 0.148 * r - 0.291 * g + 0.439 * b,
            128 + 0.439 * r - 0.368 * g - 0.071 * b)


class Reader:
    """Кусок исходника → сырые кадры nv12 (распаковка видеокартой, обрезка/масштаб в распаковщике)."""

    def __init__(self, src: str, crop, size, t: float, n: int, rate: int):
        from core import gpu_ffmpeg as G
        gi = G.gpu_input(Path(src), crop=crop, resize=size, ss=t or None)
        gi[-2:-2] = ["-t", f"{(n * rate + 8) / FPS:.4f}"]
        vf = "setpts=PTS-STARTPTS," + (f"setpts=PTS/{rate}," if rate != 1 else "") + f"fps={FPS}"
        self.w, self.h = size
        self.fs = self.w * self.h * 3 // 2
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", *gi, "-vf", vf, "-pix_fmt", "nv12", "-f", "rawvideo", "-"],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=self.fs * 4)
        self.last = None

    def read(self, k: int):
        """k кадров → (Y [k,h,w], UV [k,h/2,w/2,2]) uint8 на видеокарте; не хватило — повтор последнего (tpad clone)."""
        raw = self.p.stdout.read(self.fs * k) if self.p else b""
        m = len(raw) // self.fs
        if m:
            a = torch.from_numpy(np.frombuffer(raw[:m * self.fs], np.uint8).reshape(m, self.fs).copy()).to(DEV)
            self.last = a[-1:]
        else:
            a = None
        if m < k:
            if self.last is None:
                raise RuntimeError("кусок не распаковался")
            pad = self.last.expand(k - m, -1)
            a = pad if a is None else torch.cat([a, pad])
        y = a[:, :self.w * self.h].view(k, self.h, self.w)
        uv = a[:, self.w * self.h:].view(k, self.h // 2, self.w // 2, 2)
        return y, uv

    def close(self):
        if self.p:
            try:
                self.p.stdout.close()
            except OSError:
                pass
            self.p.kill()
            self.p.wait()
            self.p = None


def _blend(dst, src, a):
    dst.mul_(1 - a).add_(src * a)


def render_gpu(c: dict, parts: list | None, layers: list, cut: dict | None, keep: Path, dest: Path) -> dict:
    import build_skinive2000 as B
    import build_skinive10 as S10
    from core import gpu_ffmpeg as G
    from core.gpu_slots import gpu_slot
    pp = S10.prepare(c, keep)
    pcs = pp["pieces"]
    if parts:
        intro = [dict(pcs[0], src=str(B.clip(nm)), t=a, n=round(ln * FPS)) for nm, a, ln in parts]
        pcs = intro + pcs[1:]
        pp["pieces"] = pcs
        pp["n_in"] = sum(q["n"] for q in intro)
    for q in pcs:                                          # как в render_fused: кадр k, t = k − ¼ кадра
        k = math.ceil(q["t"] * FPS - 1e-6)
        q["t"] = (k - 0.25) / FPS if k > 0 else 0.0
    nf = pp["nf"] = sum(q["n"] for q in pcs)
    pp["total"] = total = nf / FPS
    n_in = pp["n_in"]
    i_st = next(i for i, q in enumerate(pcs) if q["kind"] == "store")
    a_ph, n_ph = sum(q["n"] for q in pcs[:i_st + 1]), pcs[i_st + 1]["n"]
    mus = keep / "music.wav"
    S10.U.music(mus, total, random.Random(c["seed"] + 1))

    # реакция: куски подряд до конца ролика, размер по лицу, место — по кускам (как render_fused)
    cutplan = None
    if cut:
        segs, have = [], 0.0
        while total + 0.1 - have > 0.05:
            for nm, t0, ln in cut["segs"]:
                ln = min(ln, total + 0.1 - have)
                if ln <= 0.05:
                    break
                segs.append((nm, t0, ln))
                have += ln
        boxes = [B.face_box(nm, t0 + min(1.0, ln / 2)) for nm, t0, ln in segs]
        fh_med = sorted(b_[2] for b_ in boxes)[len(boxes) // 2]
        sc = cut.get("s") or min(0.62, max(0.42, 300 / max(1.0, fh_med * H)))
        cw, chh = round(W * sc / 2) * 2, round(H * sc / 2) * 2
        pos, f0 = [], 0
        for (nm, t0, ln), (ffx, ffy, _) in zip(segs, boxes):
            nfs = round(ln * FPS)
            x = int(min(max(cut.get("fx", 780) - ffx * cw, W - cw - 40), W - cw * 0.35)) // 2 * 2
            y = int(max(cut.get("fy", 1320) - ffy * chh, H - chh)) // 2 * 2
            pos.append((f0, f0 + nfs, nm, t0, ln, x, y))
            f0 += nfs
        cutplan = dict(cw=cw, chh=chh, pos=pos, mirror=bool(cut.get("mirror")))

    t0 = time.time()
    with gpu_slot():
        t1 = time.time()
        with torch.no_grad():
            L = {k: _yuva(Image.open(keep / f"layer_{k}.png")) for k in ("intro", "main", "photo")}
            disc = Image.open(keep / "disc.png")
            dbb = _even_box(disc.getbbox())
            Ld = (_yuva(disc.crop(dbb)), dbb)
            caps = []
            for img, a, b in layers:
                a0, b0 = max(0, round(a * FPS)), min(nf, round(b * FPS))
                if b0 > a0:
                    bb = _even_box(img.getbbox())
                    caps.append((a0, b0, bb, _yuva(img.crop(bb))))
            enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}",
                                    "-r", str(FPS), "-i", "-", "-i", str(mus), "-map", "0:v", "-map", "1:a", *G.NVENC,
                                    "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", *G.CLEAN, str(dest)],
                                   stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            # реакция: читатели кусков открываются по очереди
            cut_rd, cut_i, cut_left = None, -1, 0

            def cut_frames(k):
                nonlocal cut_rd, cut_i, cut_left
                out = []
                while k > 0:
                    if cut_left == 0:
                        if cut_rd:
                            cut_rd.close()
                        cut_i += 1
                        if cut_i >= len(cutplan["pos"]):
                            return out
                        _, _, nm, ts, ln, _, _ = cutplan["pos"][cut_i]
                        cut_rd = Reader(str(B.MATTE / f"{nm}_stack.mp4"), None, (cutplan["cw"], 2 * cutplan["chh"]), ts,
                                        round(ln * FPS), 1)
                        cut_left = round(ln * FPS)
                    m = min(k, cut_left)
                    y, uv = cut_rd.read(m)
                    out.append((cut_i, y, uv))
                    cut_left -= m
                    k -= m
                return out

            f = 0
            try:
                for q in pcs:
                    rd = Reader(q["src"], q["crop"], q["size"], q["t"], q["n"], q["rate"])
                    left = q["n"]
                    while left > 0:
                        k = min(CH, left)
                        y, uv = rd.read(k)
                        if q["mirror"]:
                            y, uv = y.flip(-1), uv.flip(-2)
                        pw, ph = q["size"]
                        if pw == W and ph == H and not q["pad"]:
                            Y = y.to(DT)
                            U = uv[..., 0].to(DT)
                            V = uv[..., 1].to(DT)
                        else:
                            py, pu, pv = _pad_yuv(q["pad"] or "0x000000")
                            Y = torch.full((k, H, W), py, dtype=DT, device=DEV)
                            U = torch.full((k, H // 2, W // 2), pu, dtype=DT, device=DEV)
                            V = torch.full((k, H // 2, W // 2), pv, dtype=DT, device=DEV)
                            x0, y0 = q["pos"]
                            Y[:, y0:y0 + ph, x0:x0 + pw] = y.to(DT)
                            U[:, y0 // 2:(y0 + ph) // 2, x0 // 2:(x0 + pw) // 2] = uv[..., 0].to(DT)
                            V[:, y0 // 2:(y0 + ph) // 2, x0 // 2:(x0 + pw) // 2] = uv[..., 1].to(DT)
                        idx = torch.arange(f, f + k, device=DEV)
                        # свет: начало / остальное; фото — свой слой сверху
                        for key, sel in (("intro", idx < n_in), ("main", idx >= n_in),
                                         ("photo", (idx >= a_ph) & (idx < a_ph + n_ph))):
                            if bool(sel.any()):
                                ly, lu, lv, la, la2 = L[key]
                                s = sel.to(DT)[:, None, None]
                                _blend(Y, ly, la * s)
                                _blend(U, lu, la2 * s)
                                _blend(V, lv, la2 * s)
                        if f + k > nf - FPS:                    # дисклеймер — последняя секунда
                            (dy, du, dv, da, da2), (x0, y0, x1, y1) = Ld
                            s = (idx >= nf - FPS).to(DT)[:, None, None]
                            _blend(Y[:, y0:y1, x0:x1], dy, da * s)
                            _blend(U[:, y0 // 2:y1 // 2, x0 // 2:x1 // 2], du, da2 * s)
                            _blend(V[:, y0 // 2:y1 // 2, x0 // 2:x1 // 2], dv, da2 * s)
                        if cutplan:
                            j = 0
                            for ci, cy, cuv in cut_frames(k):
                                m = len(cy)
                                _, _, _, _, _, x, yy = cutplan["pos"][ci]
                                cw_, ch_ = cutplan["cw"], cutplan["chh"]
                                fy = cy[:, :ch_].to(DT)
                                fu, fv = cuv[:, :ch_ // 2, :, 0].to(DT), cuv[:, :ch_ // 2, :, 1].to(DT)
                                al = ((cy[:, ch_:].to(DT) - 16) / 219).clamp(0, 1)
                                if cutplan["mirror"]:
                                    fy, fu, fv, al = fy.flip(-1), fu.flip(-1), fv.flip(-1), al.flip(-1)
                                al2 = TF.avg_pool2d(al[:, None].float(), 2)[:, 0].to(DT)
                                xe, ye = min(W, x + cw_), min(H, yy + ch_)
                                wv, hv = xe - x, ye - yy
                                if wv > 0 and hv > 0:
                                    _blend(Y[j:j + m, yy:ye, x:xe], fy[:, :hv, :wv], al[:, :hv, :wv])
                                    sl = (slice(j, j + m), slice(yy // 2, ye // 2), slice(x // 2, xe // 2))
                                    _blend(U[sl], fu[:, :hv // 2, :wv // 2], al2[:, :hv // 2, :wv // 2])
                                    _blend(V[sl], fv[:, :hv // 2, :wv // 2], al2[:, :hv // 2, :wv // 2])
                                j += m
                        for a0, b0, (x0, y0, x1, y1), (cy_, cu_, cv_, ca, ca2) in caps:   # подписи / наклейка
                            lo, hi = max(a0, f), min(b0, f + k)
                            if hi <= lo:
                                continue
                            s = slice(lo - f, hi - f)
                            _blend(Y[s, y0:y1, x0:x1], cy_, ca)
                            _blend(U[s, y0 // 2:y1 // 2, x0 // 2:x1 // 2], cu_, ca2)
                            _blend(V[s, y0 // 2:y1 // 2, x0 // 2:x1 // 2], cv_, ca2)
                        out = torch.cat([Y.round().clamp(0, 255).to(torch.uint8).view(k, -1),
                                         U.round().clamp(0, 255).to(torch.uint8).view(k, -1),
                                         V.round().clamp(0, 255).to(torch.uint8).view(k, -1)], 1)
                        enc.stdin.write(out.cpu().numpy().tobytes())
                        f += k
                        left -= k
                    rd.close()
            finally:
                if cut_rd:
                    cut_rd.close()
                try:
                    enc.stdin.close()
                except OSError:
                    pass
                err = enc.stderr.read()
                enc.wait()
            if enc.returncode:
                raise RuntimeError(f"ffmpeg (NVENC): {err[-400:]!r}")
        if DEV == "cuda":
            torch.cuda.empty_cache()
    pp["_t"] = dict(wait=t1 - t0, ff=time.time() - t1)
    return pp
