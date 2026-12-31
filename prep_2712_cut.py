#!/usr/bin/env python3
"""2712 v2 (юзер 31.12: «вырежи именно бэкграунд, чтобы сам мем оставался… геймплей закрывать нельзя»): чистые вырезки без фона и контура.
  python prep_2712_cut.py memes | girls     → output/_work/2712/cut/<имя>_<map|up>.mp4 (слева цвет, справа маска) + .json
Мягкая тень вместо белого контура; края записи (срез снизу / сбоку) помечены — сборщик прижимает их к краю экрана."""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import core.qos  # noqa: F401
import cv2
import numpy as np

import build_2712_kolibri as K
import prep_2712_memes as P

CUT = K.WK / "cut"
MEMES = ["scream", "stare", "bdog", "crunch", "scuba", "tired", "clap", "goat", "kit"]
GIRLS = ["P4", "P5", "P6", "I1", "I2", "I3", "I4", "I5", "I6", "I7"]
BOX = {"map": (760, 720), "up": (610, 600)}                         # предел размера: игра должна оставаться видна
SM = 30                                                             # поля под тень


def write(name, frames, info):
    """frames: (цвет RGB, маска) уже в размере окна w×h."""
    w, h = info["w"], info["h"]
    p = P.nv(CUT / f"{name}.mp4", w * 2, h)
    for c, a in frames:
        m = a.astype(np.float32) / 255
        sh = cv2.GaussianBlur(cv2.warpAffine(m, np.float32([[1, 0, 0], [0, 1, 6]]), (w, h), borderMode=cv2.BORDER_REPLICATE), (0, 0), 9) * 0.42
        o = m + (1 - m) * sh
        rgb = c.astype(np.float32) * (m / np.maximum(o, 1e-3))[..., None]
        p.stdin.write(np.hstack([np.clip(rgb, 0, 255).astype(np.uint8), np.repeat((o * 255).round().astype(np.uint8)[..., None], 3, 2)]).tobytes())
    p.stdin.close()
    assert p.wait() == 0
    (CUT / f"{name}.json").write_text(json.dumps(info))
    return f"{name}: {w}×{h}, {info}"


def meme(m):
    fg, al = P.load(m)
    H, W = al.shape[1:]
    u = (al[::3] > 100).any(0)
    ys, xs = np.where(u.any(1))[0], np.where(u.any(0))[0]
    x0, x1, y0, y1 = int(xs[0]), int(xs[-1]) + 1, int(ys[0]), int(ys[-1]) + 1
    e = dict(l=x0 <= 3, r=x1 >= W - 3, b=y1 >= H - 3)                # где запись обрезала зверя
    if e["l"]:
        x0 = 3
    if e["r"]:
        x1 = W - 3
    if e["b"]:
        y1 = H - 3
    out = []
    for kind, (mw, mh) in BOX.items():
        if not e["b"]:
            mh = 700 if kind == "map" else 520
        s = min(mw / (x1 - x0), mh / (y1 - y0), 2.1)
        pl, pr, pt, pb = (0 if e["l"] else SM), (0 if e["r"] else SM), SM, (0 if e["b"] else SM)
        w, h = round((x1 - x0) * s + pl + pr) // 2 * 2, round((y1 - y0) * s + pt + pb) // 2 * 2
        M = np.float32([[s, 0, pl - x0 * s], [0, s, pt - y0 * s]])
        it = ((cv2.warpAffine(f, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), cv2.warpAffine(a, M, (w, h), flags=cv2.INTER_LINEAR)) for f, a in zip(fg, al))
        out.append(write(f"{m}_{kind}", it, dict(w=w, h=h, n=len(fg), s=round(s, 2), **e)))
    return "\n".join(out)


def girls(names):
    import torch
    torch.cuda.set_per_process_memory_fraction(0.35)
    net = torch.jit.load(str(K.ROOT / "models" / "rvm_resnet50_fp32.torchscript")).cuda().eval()
    for g in names:
        fr = K.frames(K.PX / f"{g}.mp4", 1080, 1920, "rgb24", 3)[:300]
        rec, F, A = [None] * 4, [], []
        with torch.inference_mode():
            for i in [0] * 6 + list(range(len(fr))):                 # разгон на первом кадре: маска сразу полная
                x = torch.from_numpy(fr[i].copy()).cuda().permute(2, 0, 1)[None].float() / 255
                f, a, *rec = net(x, *rec, 0.4)
                F.append((f[0].clamp(0, 1) * 255).round().byte().permute(1, 2, 0).cpu().numpy())
                A.append((a[0, 0].clamp(0, 1) * 255).round().byte().cpu().numpy())
        F, A = F[6:], A[6:]
        torch.cuda.empty_cache()
        u = np.mean([a > 128 for a in A[::3]], 0) > 0.3
        k = cv2.morphologyEx(u.astype(np.uint8), cv2.MORPH_OPEN, np.ones((25, 25), np.uint8))
        ys, xs = np.where(k.any(1))[0], np.where(k.any(0))[0]
        x0, x1, y0 = int(xs[0]), int(xs[-1]) + 1, int(ys[0])
        e = dict(l=x0 <= 6, r=x1 >= 1074, b=True)
        s = 1.0 if e["l"] and e["r"] else 0.9                        # руки обрезаны с двух сторон → во всю ширину экрана
        top = max(0, y0 - 40)
        vis = 900 if s < 1 else 880                                  # сколько пикселей экрана снизу занимает девушка
        X0, X1 = 0 if e["l"] else max(0, x0 - 60), 1080 if e["r"] else min(1080, x1 + 60)
        w, h = round((X1 - X0) * s) // 2 * 2, min(vis, round((1920 - top) * s)) // 2 * 2
        M = np.float32([[s, 0, -X0 * s], [0, s, -top * s]])
        it = ((cv2.warpAffine(np.where((a > 245)[..., None], o, f), M, (w, h), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR), cv2.warpAffine(a, M, (w, h), flags=cv2.INTER_LINEAR))
              for o, f, a in zip(fr, F, A))
        print(write(f"{g}_map", it, dict(w=w, h=h, n=len(fr), s=s, **e)), flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    CUT.mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "girls":
        girls(sys.argv[2:] or GIRLS)
    else:
        with ThreadPoolExecutor(5) as ex:
            for r in ex.map(meme, sys.argv[2:] or MEMES):
                print(r, flush=True)
