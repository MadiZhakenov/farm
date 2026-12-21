#!/usr/bin/env python3
"""
1685 (20.11) — карусели 1390 «clothes i find extremely swaggy in fall» (Inspoy), 500 TikTok, по 250 в папке.
ТЗ: «сделать рекомендации инспоя только на двух последних слайдах» → подпись «i put all of these together in Inspoy…»
только на studded (8) и raw denim (9, там же карточка App Store); раньше была с cargo (7).

Основа — build_1390_carousels (9 слайдов 3:4, обложка + 8 пар джинсов 2×2 + плашка). Уникальность каждой карусели:
- плитки: зум 1.0–1.28 + сдвиг, свой свет/цвет на слайд; обложки — 14 шт. (pick9 + pick10), зум 1.0–1.08 и сдвиг ±3 %
  (текст остаётся на пустой стороне);
- мягкое поле света ±3 % по сетке отпечатка 16×17 на каждом слайде (1629: так совпадения пар падали с 90 % до единиц);
- приём: ни один слайд не ближе 40 бит (dHash 16×17 + зеркало) ни к слайдам сданных 1390-каруселей
  (1390_300_car, inspoy_1390_100_car_cover2), ни к уже принятым; иначе карусель собирается заново с новым случаем.

  python build_1685_carousels.py --test 4          → output/_work/1685_car/test + qa
  python build_1685_carousels.py -n 500 --jobs 6   → output/1685_inspoy_carousel_250_p1..p2/sort_<слайд>_<n>_1685.jpg
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

ID = 1685
WORK = ROOT / "output" / "_work" / "1685_car"
OLD_DIRS = [ROOT / "output" / "1390_300_car", ROOT / "output" / "inspoy_1390_100_car_cover2"]
THR = int(os.environ.get("CAR_THR", "40"))   # 20.11: при пересборке — с запасом на сжатие JPEG (43)
NSL = 9


def out_dir(n: int) -> Path:
    return ROOT / "output" / f"{ID}_inspoy_carousel_250_p{(n - 1) // 250 + 1}"


# ---------------- отпечатки слайдов ----------------
def hash_img(im: Image.Image) -> np.ndarray:
    """dHash 16×17 (как real_hash: площадь → серый) → (2, 256) 0/1: прямой и зеркальный."""
    g = np.asarray(im.convert("L").resize((17, 16), Image.Resampling.BOX), np.int16)
    h = (g[:, 1:] > g[:, :-1]).reshape(-1)
    m = (g[:, ::-1][:, 1:] > g[:, ::-1][:, :-1]).reshape(-1)
    return np.stack([h, m]).astype(np.uint8)


def old_bank() -> np.ndarray:
    cache = WORK / "old_slides.npy"
    if cache.exists():
        return np.load(cache)
    rows = []
    for d in OLD_DIRS:
        for f in sorted(d.rglob("*.jpg")):
            rows.append(hash_img(Image.open(f))[0])
    a = np.array(rows, np.uint8)
    WORK.mkdir(parents=True, exist_ok=True)
    np.save(cache, a)
    return a


# ---------------- сборка карусели (в отдельном процессе) ----------------
_R = None


def _setup():
    global _R
    if _R is not None:
        return _R
    import build_1390_carousels as C
    R = C.R
    R.CAPTION_FROM = 7                                    # подпись Inspoy — только studded + raw denim (+ карточка)

    def collage(a: Path, b: Path, label: str, caption: bool, card: bool = False):
        """Как R.collage, но для уника: раскладка A-B-B-A или B-A-A-B, плашка/подпись/карточка чуть смещены
        (в пределах рамки каруселей x 180–900, y 6–78 %)."""
        ta, tb = R.tile(a), R.tile(b)
        if R.JIT.random() < 0.5:
            ta, tb = tb, ta
        im = Image.new("RGBA", (R.W, R.H))
        for (x, y), t in zip(((0, 0), (R.W // 2, 0), (0, R.H // 2), (R.W // 2, R.H // 2)), (ta, tb, tb, ta)):
            im.paste(t, (x, y))
        p = R.plate(label, [ta, tb])
        x = (R.W - p.width) // 2 + R.JIT.randint(-40, 40)
        y = (R.H - p.height) // 2 + R.JIT.randint(-70, 70)
        im.alpha_composite(p, (x, y))
        boxes = [(x, y, x + p.width, y + p.height)]
        if caption:
            c = R.B.text_block(R.CAPTION, R.H, R.CAPTION_PX)
            cx = (R.W - c.width) // 2 + R.JIT.randint(-20, 20)
            cy = round((R.CAPTION_CY + R.JIT.uniform(-0.035, 0.035)) * R.H - c.height / 2)
            im.alpha_composite(c, (cx, cy))
            boxes.append((cx, cy, cx + c.width, cy + c.height))
        if card:
            s = R.store_card()
            sx = (R.W - s.width) // 2 + R.JIT.randint(-8, 8)
            sy = round((R.CARD_CY + R.JIT.uniform(-0.045, -0.005)) * R.H - s.height / 2)
            im.alpha_composite(s, (sx, sy))
            pad = (s.width - R.CARD_W) // 2
            boxes.append((sx + pad, sy + pad, sx + s.width - pad, sy + s.height - pad))
        return im.convert("RGB"), boxes
    R.collage = collage

    def tile(src: Path) -> Image.Image:
        z = 1 + R.JIT.uniform(0.0, 0.6)
        big = R.fit_hq(R.close_up(src), (round(R.W / 2 * z), round(R.H / 2 * z)))
        x, y = R.JIT.randint(0, big.width - R.W // 2), R.JIT.randint(0, big.height - R.H // 2)
        t = big.crop((x, y, x + R.W // 2, y + R.H // 2))
        t = ImageEnhance.Brightness(t).enhance(R.JIT.uniform(0.94, 1.06))
        return ImageEnhance.Color(t).enhance(R.JIT.uniform(0.9, 1.12))
    R.tile = tile
    orig_bg = R.cover_bg

    def cover_bg(src: Path, fmt: str) -> Image.Image:
        im = orig_bg(src, fmt)
        z = R.JIT.uniform(1.0, 1.14)                      # 20.11: обложки (14 шт.) упирались в банк — шире
        w, h = im.size
        cw, ch = w / z, h / z
        x0 = (w - cw) * R.JIT.uniform(0.05, 0.95)
        y0 = (h - ch) * R.JIT.uniform(0.1, 0.9)
        im = im.crop((round(x0), round(y0), round(x0 + cw), round(y0 + ch))).resize((w, h), Image.Resampling.LANCZOS)
        return ImageEnhance.Color(ImageEnhance.Brightness(im).enhance(R.JIT.uniform(0.95, 1.05))).enhance(
            R.JIT.uniform(0.92, 1.1))
    R.cover_bg = cover_bg
    _R = (C, R)
    return _R


def light_field(rng: random.Random, size: tuple[int, int]) -> np.ndarray:
    """Мягкое поле ±3 % (знаковое): клетки сетки отпечатка 16×17 + волна, плавно на весь слайд."""
    cells = np.array([[rng.uniform(-1, 1) for _ in range(17)] for _ in range(16)], np.float32)
    f = np.asarray(Image.fromarray(cells, "F").resize(size, Image.Resampling.BICUBIC), np.float32)
    xs = np.linspace(0, 1, size[0], dtype=np.float32)[None, :]
    ys = np.linspace(0, 1, size[1], dtype=np.float32)[:, None]
    wave = np.sin(2 * np.pi * rng.uniform(0.8, 2.0) * xs + ys * rng.uniform(-4, 4) + rng.uniform(0, 6.28))
    return np.clip(0.7 * f + 0.3 * wave, -1, 1) * rng.uniform(0.038, 0.052) * 255


def build(job: tuple) -> dict:
    n, seed, combo, tmp = job
    C, R = _setup()
    rng = random.Random(seed)
    R.JIT = random.Random(seed + 1)
    tmp = Path(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    hs, boxes_all = [], []
    last = len(R.SLIDES) - 1
    for k, ((slot, text), photos) in enumerate(zip(R.SLIDES, combo)):
        photos = [Path(p) for p in photos]
        if k == 0:
            im, boxes = C.cover(photos[0], text)
        else:
            im, boxes = R.collage(photos[0], photos[1], text, k >= R.CAPTION_FROM, card=k == last)
        for b in boxes:
            if C.check_box(R.W, R.H, b):
                return dict(ok=False, n=n, why=f"слайд {k + 1}: текст вне рамки {b}")
        a = np.asarray(im.convert("RGB"), np.float32) + light_field(rng, im.size)[..., None]
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        im.save(tmp / f"{k + 1}.jpg", quality=92)
        hs.append(hash_img(im))
        boxes_all.append(boxes)
    return dict(ok=True, n=n, h=np.stack(hs), tmp=str(tmp), boxes=boxes_all)


# ---------------- партия ----------------
def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=0)
    ap.add_argument("--test", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1685)
    a = ap.parse_args()
    t0 = time.time()
    C, R = _setup()
    ps = R.pools()
    ps[0] = sorted(set(ps[0]) | set((ROOT / "output" / "1390_pick10" / "cover").glob("cover2_*.jpg")))
    print(f"обложек {len(ps[0])}, пар по слотам {[len(p) for p in ps[1:]]}", flush=True)
    old = old_bank()
    print(f"слайдов сданных 1390-каруселей в банке: {len(old)} ({time.time() - t0:.0f} с)", flush=True)
    bank = [r for r in old.astype(np.float32) * 2 - 1]
    B = np.array(bank, np.float32)
    total = a.test or a.n
    plan = R.plan(total * 3, ps, random.Random(a.seed))          # запас наборов: отбракованные берут следующий
    tmp_root = WORK / ("test_tmp" if a.test else "tmp")
    shutil.rmtree(tmp_root, ignore_errors=True)
    accepted: list = []
    acc_h = np.zeros((0, 256), np.float32)
    next_combo = 0
    stat = dict(sim=0, bad=0)
    done_n = 0
    qa = []

    def near(h2: np.ndarray) -> bool:
        """h2 (9, 2, 256) 0/1 → какой-то слайд (прямой или зеркальный) ближе THR к банку."""
        q = h2.reshape(-1, 256).astype(np.float32) * 2 - 1
        for M in (B, acc_h):
            if len(M):
                d = (256 - q @ M.T) / 2
                if (d <= THR).any():
                    return True
        return False

    have = set()
    if not a.test:
        rows = []
        for n in range(1, total + 1):
            fs = [out_dir(n) / f"sort_{k + 1}_{n}_{ID}.jpg" for k in range(NSL)]
            if all(f.exists() for f in fs):
                have.add(n)
                rows += [hash_img(Image.open(f))[0] for f in fs]
        if rows:
            acc_h = np.array(rows, np.float32) * 2 - 1
            done_n = len(have)
            accepted = sorted(have)
            print(f"уже принято раньше: {len(have)} (в банке)", flush=True)
    jobs_q = [n for n in range(1, total + 1) if n not in have]
    with ProcessPoolExecutor(a.jobs) as ex:
        futs = {}

        def submit(n):
            nonlocal next_combo
            combo = [[str(p) for p in t] for t in plan[next_combo % len(plan)]]
            next_combo += 1
            seed = a.seed * 100003 + n * 101 + next_combo
            futs[ex.submit(build, (n, seed, combo, str(tmp_root / f"{n:04d}_{next_combo}")))] = n
        for n in jobs_q[:a.jobs * 2]:
            submit(n)
        pending = jobs_q[a.jobs * 2:]
        while futs:
            f = next(iter(__import__("concurrent.futures").futures.as_completed(futs)))
            n = futs.pop(f)
            r = f.result()
            if not r["ok"]:
                stat["bad"] += 1
                submit(n)
                continue
            if near(r["h"]):
                stat["sim"] += 1
                shutil.rmtree(r["tmp"], ignore_errors=True)
                submit(n)
                continue
            acc_h = np.concatenate([acc_h, r["h"][:, 0].astype(np.float32) * 2 - 1])
            if a.test:
                d = WORK / "test" / f"{n:03d}"
                shutil.rmtree(d, ignore_errors=True)
                shutil.move(r["tmp"], d)
                qa.append((d, r["boxes"]))
            else:
                od = out_dir(n)
                od.mkdir(parents=True, exist_ok=True)
                for k in range(NSL):
                    shutil.move(str(Path(r["tmp"]) / f"{k + 1}.jpg"), od / f"sort_{k + 1}_{n}_{ID}.jpg")
                shutil.rmtree(r["tmp"], ignore_errors=True)
            accepted.append(n)
            done_n += 1
            if done_n % 10 == 0 or done_n == total:
                el = time.time() - t0
                print(f"  [{done_n}/{total}] {el / 60:.1f} мин, {done_n / max(el / 60, 0.01):.1f}/мин {stat}", flush=True)
            if pending:
                submit(pending.pop(0))
    shutil.rmtree(tmp_root, ignore_errors=True)
    import strip_jpeg_meta
    dirs = [str(WORK / "test")] if a.test else sorted({str(out_dir(n)) for n in accepted})
    sys.argv = ["strip", *dirs]
    strip_jpeg_meta.main()
    if a.test:
        from core.safe_zones import draw_overlay
        rows = []
        for d, boxes in qa:
            row = Image.new("RGB", (NSL * 240, 320))
            for k in range(NSL):
                im = draw_overlay(Image.open(d / f"{k + 1}.jpg"))
                for b in boxes[k]:
                    ImageDraw.Draw(im).rectangle(b, outline=(255, 200, 0), width=4)
                row.paste(im.resize((240, 320)), (k * 240, 0))
            rows.append(row)
        sheet = Image.new("RGB", (NSL * 240, 320 * len(rows)))
        for i, r in enumerate(rows):
            sheet.paste(r, (0, i * 320))
        sheet.save(WORK / "test_qa.jpg", quality=85)
        print("QA:", WORK / "test_qa.jpg")
    print(f"ГОТОВО {done_n} из {total}, {stat}, {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
