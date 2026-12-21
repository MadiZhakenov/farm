#!/usr/bin/env python3
"""IMG_1053 карусели (юзер 03.12: «а ты можешь здесь сделать карусели?» → «сделать?»): фото-дамп прогулки по зимнему
двору из одного видео (downloads/img1053/IMG_1053.mp4, 720×1280, 100.9 с).

  N каруселей × S фото, 3:4 1080×1440 (правило «карусели 3:4»). Видео делится на N·S отрезков подряд; из каждого
  берётся самый РЕЗКИЙ кадр (дисперсия лапласиана — при ходьбе много смаза). Слайд j каждой карусели — из j-й части прогулки, отрезок внутри части —
  своя перестановка на каждый слайд (соседние карусели не похожи); кадры между каруселями не повторяются.
  Разнообразие: окно 3:4 (зум 1.0–1.25 ≤ 1.6, своё положение), зеркало на карусель. Текста нет (в ТЗ нет).
  Дальше — PUB (pub_booster.py, правило 27.11) + метаданные удалены → одна папка на NAS (карусели не дробим).

  python build_img1053_carousel.py --n 25 --slides 5
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "downloads" / "img1053" / "IMG_1053.mp4"
WORK = ROOT / "output" / "_work" / "img1053"
SW, SH = 720, 1280
W, H = 1080, 1440
PW, PH = 180, 320                                         # проход резкости


def decode(scale: str, pix: str, ch: int, w: int, h: int, select: str | None = None) -> np.ndarray:
    vf = (f"select={select}," if select else "") + scale
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(SRC), "-vf", vf, "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", pix, "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, ch) if ch > 1 else np.frombuffer(raw, np.uint8).reshape(-1, h, w)


def grab(idx: list[int]) -> list[np.ndarray]:
    """Полные кадры с номерами idx одной распаковкой (поток rgb24, лишние кадры отбрасываются)."""
    want, got, fsz = set(idx), {}, SW * SH * 3
    pr = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(SRC), "-fps_mode", "passthrough", "-f", "rawvideo",
                           "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    k = 0
    while len(got) < len(want):
        buf = pr.stdout.read(fsz)
        if len(buf) < fsz:
            break
        if k in want:
            got[k] = np.frombuffer(buf, np.uint8).reshape(SH, SW, 3)
        k += 1
    pr.kill()
    return [got[i] for i in idx if i in got]


def sharpness(g: np.ndarray) -> np.ndarray:
    """Дисперсия лапласиана каждого кадра (N, H, W) — на видеокарте, если есть torch+cuda."""
    try:
        import torch
        t = torch.from_numpy(g.copy()).cuda().half().unsqueeze(1)
        k = torch.tensor([[0, 1, 0], [1, -4, 1], [0, 1, 0]], device="cuda", dtype=torch.half).view(1, 1, 3, 3)
        out = torch.cat([torch.nn.functional.conv2d(t[i:i + 256], k).float().flatten(1).var(1)
                         for i in range(0, len(t), 256)]).cpu().numpy()
        del t
        torch.cuda.empty_cache()
        return out
    except Exception:  # noqa: BLE001
        f = g.astype(np.float32)
        lap = f[:, 1:-1, :-2] + f[:, 1:-1, 2:] + f[:, :-2, 1:-1] + f[:, 2:, 1:-1] - 4 * f[:, 1:-1, 1:-1]
        return lap.reshape(len(f), -1).var(1)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=25)
    ap.add_argument("--slides", type=int, default=5)
    ap.add_argument("--seed", type=int, default=1053)
    a = ap.parse_args()
    n, s = a.n, a.slides
    rng = random.Random(a.seed)
    t0 = time.time()
    g = decode(f"scale={PW}:{PH}", "gray", 1, PW, PH)
    sh = sharpness(g)
    nf = len(sh)
    slots = n * s
    edge = 6                                               # не брать кадры у самой границы отрезка
    picks = []
    for k in range(slots):
        lo, hi = k * nf // slots + edge, (k + 1) * nf // slots - edge
        picks.append(lo + int(np.argmax(sh[lo:hi])))
    print(f"кадров {nf}, резкость за {time.time() - t0:.1f} с; медиана выбранных {np.median(sh[picks]):.0f} "
          f"против медианы всех {np.median(sh):.0f}")
    full = grab(picks)                                     # длинный select ffmpeg не берёт — читаем поток кадров
    assert len(full) == slots, (len(full), slots)
    raw = WORK / "car_raw"
    raw.mkdir(parents=True, exist_ok=True)
    for f in raw.glob("*.jpg"):
        f.unlink()
    perms = [rng.sample(range(n), n) for _ in range(s)]    # своя перестановка на позицию слайда: соседние карусели
    for i in range(n):                                     # берут разные места прогулки, а не кадры через 0.8 с
        mir = rng.random() < 0.5
        imgs = []
        for j in range(s):
            img = Image.fromarray(full[perms[j][i] + j * n])
            z = rng.uniform(1.0, 1.25)
            assert z <= 1.6
            cw = int(SW / z)
            chh = int(cw * 4 / 3)
            x0 = rng.randint(0, SW - cw)
            y0 = rng.randint(0, int((SH - chh) * 0.45))           # выше: дома/кусты, меньше снега под ногами
            img = img.crop((x0, y0, x0 + cw, y0 + chh)).resize((W, H), Image.LANCZOS)
            imgs.append(ImageOps.mirror(img) if mir else img)
        # обложка — самый контрастный кадр (дома/лавки), а не снег под ногами; остальные — по ходу прогулки
        top = int(np.argmax([np.asarray(im.convert("L").resize((90, 120)), np.float32).std() for im in imgs]))
        imgs.insert(0, imgs.pop(top))
        for j, img in enumerate(imgs):
            img.save(raw / f"sort_{j + 1}_{i + 1}_1.jpg", quality=95, subsampling=0)
    out = ROOT / "output" / f"img1053_1_carousel_{n}"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.jpg"):
        f.unlink()
    subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(out), "--jobs", "16"], check=True)
    print(f"{len(list(out.glob('*.jpg')))} фото ({n} × {s}) за {time.time() - t0:.1f} с → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
