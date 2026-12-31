#!/usr/bin/env python3
"""2732 v2 (юзер 31.12: «полностью бэкграунд вырезать»): Паулиньо без фона → output/_work/2732/cut/<имя>.mp4 (слева цвет, справа маска) + .json
  t0 — секунда стрима первого кадра, n — кадров, big — крупно во всю ширину, иначе камера из угла (у правого края).   python prep_2732_cut.py [имена]"""
import json
import subprocess
import sys

import core.qos  # noqa: F401
import cv2
import numpy as np
import torch

import prep_2712_cut as C

WK = C.K.ROOT / "output/_work/2732"
C.CUT = WK / "cut"
SEG = json.loads((WK / "segs.json").read_text())
AD = [52, "ad"]
# имя: (файл, начало, конец, [склейки внутри]) — секунды стрима
BIG = {"end": ("ad", 155.5, 160.0, [157.867]), "phone": ("ad", 56.3, 58.6, []),
       "car1": ("carona", 637.95, 638.95, []), "car2": ("carona", 645.62, 646.28, []), "car3": ("carona", 650.88, 652.32, []), "mun": ("municao", 196.68, 197.78, [])}
SMALL = {"in1": ("ad", 85.57, 91.67, []), "in2": ("ad", 93.2, 102.8, []), "in3": ("ad", 105.3, 128.33, []), "in0": ("ad", 66.27, 67.03, [])}


def frames(src, a, b, vf, w, h):
    t0 = SEG[src]["t0"]
    f, n = round((a - t0) * 30), round((b - a) * 30)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, (f - .25) / 30):.4f}", "-i", str(WK / "px" / f"{src}.mp4"), "-frames:v", str(n), "-vf", vf,
                        "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(r, np.uint8).reshape(-1, h, w, 3), t0 + f / 30


def matte(fr, cuts, net, ds):
    F, A, rec = [], [], [None] * 4
    with torch.inference_mode():
        for i in range(len(fr)):
            warm = 6 if i in cuts else 0
            if warm:
                rec = [None] * 4
            for _ in range(warm + 1):
                x = torch.from_numpy(fr[i].copy()).cuda().permute(2, 0, 1)[None].float() / 255
                f, a, *rec = net(x, *rec, ds)
            F.append((f[0].clamp(0, 1) * 255).round().byte().permute(1, 2, 0).cpu().numpy())
            A.append((a[0, 0].clamp(0, 1) * 255).round().byte().cpu().numpy())
    torch.cuda.empty_cache()
    return F, A


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    C.CUT.mkdir(parents=True, exist_ok=True)
    torch.cuda.set_per_process_memory_fraction(0.35)
    net = torch.jit.load(str(C.K.ROOT / "models" / "rvm_resnet50_fp32.torchscript")).cuda().eval()
    for name in sys.argv[1:] or [*BIG, *SMALL]:
        big = name in BIG
        src, a, b, cuts = (BIG if big else SMALL)[name]
        if big:
            fr, t0 = frames(src, a, b, "null", 1920, 1080)
        else:
            fr, t0 = frames(src, a, b, "crop=364:350:40:27,scale=910:876:flags=lanczos", 910, 876)
        F, A = matte(fr, {0, *[round((c - t0) * 30) for c in cuts]}, net, 0.4 if big else 0.6)
        H, W = A[0].shape
        for i, m in enumerate(A):                                    # полупрозрачное кресло за спиной — убрать, волосы — оставить; мелкие островки — тоже
            v = np.clip((m.astype(np.float32) - 95) / 125, 0, 1)
            _, lb, st, _ = cv2.connectedComponentsWithStats((v > .1).astype(np.uint8))
            keep = [j for j in range(1, len(st)) if st[j, 4] > .02 * H * W]
            v[~np.isin(lb, keep)] = 0
            if name in ("in1", "in2") and np.where((v[60:260] > .5).any(0))[0].mean() > 430:      # чёрная спинка кресла слева от шеи и руки — по цвету
                c = cv2.GaussianBlur(fr[i], (0, 0), 2).astype(np.int16)
                r, g, b = c[..., 0], c[..., 1], c[..., 2]
                bk = ((r <= b + 5) | (r < 85)) & ~((g > b + 8) & (g > r + 15))       # не кожа и не зелёная майка
                kill = np.zeros((H, W), np.uint8)
                kill[375:560, :352] = bk[375:560, :352]
                kill[330:375, :318] = bk[330:375, :318]
                kill[400:, :230] |= (bk & (r < 85))[400:, :230]
                v *= 1 - cv2.GaussianBlur(cv2.dilate(kill, np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), 1.2)
            if name == "phone":                                      # микрофон перед майкой: не дырка, а как в кадре
                v[1000:, 1040:1200] = 1
            A[i] = (v * 255).round().astype(np.uint8)
        if name == "end":                                            # исходник гаснет в чёрное с 159,03 — держим последний хороший кадр
            z = round((159.0 - t0) * 30)
            fr = np.concatenate([fr[:z], np.repeat(fr[z - 1:z], len(fr) - z, 0)])
            F[z:], A[z:] = [F[z - 1]] * (len(fr) - z), [A[z - 1]] * (len(fr) - z)
        u = np.mean([x > 128 for x in A[::3]], 0) > 0.3
        k = cv2.morphologyEx(u.astype(np.uint8), cv2.MORPH_OPEN, np.ones((25, 25), np.uint8))
        ys, xs = np.where(k.any(1))[0], np.where(k.any(0))[0]
        y0, x0, x1 = int(ys[0]), int(xs[0]), int(xs[-1]) + 1
        head = k[y0:y0 + 260]                                        # центр головы
        cx = int(np.where(head.any(0))[0].mean())
        if big:
            s = min(0.92, (1920 - 1100) / (H - y0))                 # макушка на y≈1100
            w, top = 1080, max(0, y0 - 40)
            X0 = min(max(cx - w / s / 2, 0), W - w / s)
        else:
            s, w, top, X0 = 0.66, round(W * 0.66) // 2 * 2, 0, 0
        h = round((H - top) * s) // 2 * 2
        M = np.float32([[s, 0, -X0 * s], [0, s, -top * s]])
        it = ((cv2.warpAffine(np.where((m > 245)[..., None], o, f), M, (w, h), flags=cv2.INTER_AREA), cv2.warpAffine(m, M, (w, h), flags=cv2.INTER_LINEAR)) for o, f, m in zip(fr, F, A))
        print(C.write(name, it, dict(w=w, h=h, n=len(fr), t0=round(t0, 4), big=big, s=round(s, 2), y0=y0, x0=x0, x1=x1, cx=cx, W=W)), flush=True)


if __name__ == "__main__":
    main()
