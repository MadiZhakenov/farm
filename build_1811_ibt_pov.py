#!/usr/bin/env python3
"""1811 Idle Bank Tycoon · Work POV — карусель 6 слайдов (ТЗ 27.11), 3:4 1080×1440.

Фото — Flow юзера (downloads/1811/flow1): одна сотрудница на всех слайдах, снято как на айфон, без цветокора.
Текст ТЗ дословно (lowercase, без точки) — снапчат-плашка во всю ширину (чёрная ~55 %, белый Inter), по центру
по горизонтали; по высоте — мимо лица и главного (экран игры/почта/календарь), внутри рамки каруселей
(core/safe_zones: x 180–900, y 6–78 %). Слайд 1 — уведомление iOS о новом подписчике (рисуем сами).
Слайд 5 — настоящая игра на экране (Flow по скрину IBT как Image 1, экран ~90 % фото).

  python build_1811_ibt_pov.py --test      → output/_work/1811/test (1 карусель + лист с рамкой)
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (эмодзи Apple + замер строки)
from core.safe_zones import check_box, draw_overlay  # noqa: E402

W, H = 1080, 1440
SRC = ROOT / "downloads" / "1811"
WORK = ROOT / "output" / "_work" / "1811"
FONT = ROOT / "fonts" / "inter"

# (строки текста ТЗ — переносы по смыслу, центр плашки по высоте в долях кадра)
SLIDES = [
    (["pov: your boss just followed you"], 0.71),
    (["i loooove answering emails", "after hours 😊"], 0.70),
    (['i love "quick" 4:58pm meetings 😊'], 0.72),
    (["i love lunch at my desk 😊"], 0.14),
    (["just doing some extra", "banking training 🥰"], 0.15),
    (["i love thinking about work", "at 3am 🥰"], 0.70),
]
# фото слайдов: flow1 — первый набор, flow2 — «серийная съёмка» того же кадра (сдвиг камеры) — юзер 27.11
POOLS = [
    ["flow1/Woman_looking_at_phone_in_2d0835d6.jpg", "flow2/Burst_mode_photograph_camera_shift_b1c6588d.jpg",
     "flow2/Camera_shake_in_burst_mode_714ddcc5.jpg", "flow2/Camera_shift_burst_mode_photo_8b276b0c.jpg",
     "flow2/Camera_shift_in_burst_mode_b4d4c70d.jpg"],
    ["flow1/Woman_giving_thumbs_up_e9c46562.jpg", "flow2/Burst_photo_camera_shift_shake_d75ba878.jpg",
     "flow2/Camera_shift_in_burst_mode_0b662136.jpg", "flow2/Camera_shift_in_burst_mode_ce19ce44.jpg",
     "flow2/Camera_shifted_in_burst_mode_faa4d454.jpg"],
    ["flow1/Woman_sitting_at_office_desk_a0534cc3.jpg", "flow2/Burst_mode_camera_shot_sequence_506b2059.jpg",
     "flow2/Camera_shift_burst_mode_photo_38d49908.jpg", "flow2/Camera_shift_in_burst_mode_dc810261.jpg",
     "flow2/Camera_shifted_in_burst_mode_6aadf27f.jpg"],
    ["flow1/Woman_eating_lunch_at_desk_77247ce2.jpg", "flow2/Burst_mode_camera_shift_e9eb3a68.jpg",
     "flow2/Burst_shot_with_camera_shift_6d046175.jpg", "flow2/Camera_shift_in_burst_mode_32e64020.jpg",
     "flow2/Camera_shift_in_burst_mode_994ecb96.jpg"],
    ["flow1/Woman_holding_smartphone_playing…_67dca246.jpg", "flow2/Burst_mode_camera_scene_variation_aeb7a19e.jpg",
     "flow2/Burst_mode_scene_shift_c9c30f0a.jpg", "flow2/Camera_shift_in_burst_mode_3008f475.jpg",
     "flow2/Camera_shift_in_burst_mode_5d6a5c6f.jpg"],
    ["flow1/Woman_smiling_at_kitchen_table_3800e51b.jpg", "flow2/Burst_mode_camera_scene_shifted_9deeb7cb.jpg",
     "flow2/Burst_shot_camera_shift_shaking_498c7477.jpg"],
]
# селфи (1, 3): внизу кадра виден её телефон — «второй телефон» в селфи; кадр берём от верха с зумом 1.08–1.12
TOP_CROP = {0, 2}
BOSS = "david.miller"


def font(name: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT / f"Inter-{name}.ttf"), px)


def photo(name: str, k: int, rng: random.Random) -> Image.Image:
    im = Image.open(SRC / name).convert("RGB")
    z = rng.uniform(1.08, 1.12) if k in TOP_CROP else rng.uniform(1.0, 1.12)   # карусели: зум ≤ 1.6 (берём мягко)
    s = max(W / im.width, H / im.height) * z
    im = im.resize((round(im.width * s), round(im.height * s)), Image.Resampling.LANCZOS)
    x = rng.randint(0, im.width - W)
    y = rng.randint(0, min(12, im.height - H)) if k in TOP_CROP else rng.randint(0, im.height - H)
    return im.crop((x, y, x + W, y + H))


def snap_bar(img: Image.Image, lines: list[str], cy: float) -> None:
    """Подпись Snapchat: полоса во всю ширину, чёрная ~55 %, белый текст по центру; текст — в рамке каруселей."""
    px = 46
    while max(I.line_w(font("Medium", px), ln) for ln in lines) > 700:
        px -= 2
    f = font("Medium", px)
    adv, pad = round(px * 1.28), round(px * 0.42)
    bh = adv * len(lines) + 2 * pad - (adv - px)
    y0 = round(cy * H - bh / 2)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rectangle((0, y0, W, y0 + bh), fill=(0, 0, 0, 140))
    tw = max(I.line_w(f, ln) for ln in lines)
    for i, ln in enumerate(lines):
        I.draw_line(lay, W / 2, y0 + pad + i * adv + round(px * 0.80), ln, f, (255, 255, 255, 255))
    if bad := check_box(W, H, (round(W / 2 - tw / 2), y0 + pad - 4, round(W / 2 + tw / 2), y0 + bh - pad + 8)):
        raise SystemExit(f"текст вне безопасной зоны: {lines} {bad}")
    img.alpha_composite(lay)


def follow_banner(img: Image.Image, y0: int = 104) -> None:
    """Уведомление iOS (матовое стекло) о новом подписчике — внутри рамки каруселей."""
    x0, x1, h, r = 180, 900, 150, 38
    box = (x0, y0, x1, y0 + h)
    frost = img.crop(box).filter(ImageFilter.GaussianBlur(22))
    frost = Image.blend(frost, Image.new("RGBA", frost.size, (246, 246, 248, 255)), 0.72)
    m = Image.new("L", frost.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, frost.width - 1, frost.height - 1), r, fill=255)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0, y0 + 8, x1, y0 + h + 8), r, fill=(0, 0, 0, 70))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))
    img.paste(frost, box[:2], m)
    s = 84                                         # юзер 27.11: «иконка инсты, будто с инсты»
    img.alpha_composite(insta_icon(s), (x0 + 24, y0 + (h - s) // 2))
    d = ImageDraw.Draw(img)
    tx = x0 + 24 + s + 20
    d.text((tx, y0 + 40), "Instagram", font=font("SemiBold", 31), fill=(20, 20, 22), anchor="ls")
    d.text((x1 - 26, y0 + 40), "now", font=font("Regular", 26), fill=(120, 120, 126), anchor="rs")
    d.text((tx, y0 + 82), f"{BOSS} started", font=font("Regular", 30), fill=(28, 28, 30), anchor="ls")
    d.text((tx, y0 + 120), "following you.", font=font("Regular", 30), fill=(28, 28, 30), anchor="ls")


def insta_icon(s: int) -> Image.Image:
    """Значок приложения Instagram: радиальный градиент (жёлтый снизу слева → оранжевый → розовый → фиолетовый)
    + белая камера (скруглённый квадрат, круг, точка). Рисуется в 4× и сжимается — края гладкие."""
    import numpy as np
    S = s * 4
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / S
    r = np.clip(np.hypot(xx - 0.15, yy - 1.05) / 1.25, 0, 1)[..., None]
    stops = np.array([[0.0, 254, 218, 117], [0.25, 250, 126, 30], [0.5, 214, 41, 118], [0.75, 150, 47, 191],
                      [1.0, 79, 91, 213]], np.float32)
    col = np.zeros((S, S, 3), np.float32)
    for (p0, *c0), (p1, *c1) in zip(stops, stops[1:]):
        t = np.clip((r - p0) / (p1 - p0), 0, 1)
        m = (r >= p0) & (r <= p1)
        col = np.where(m, np.array(c0) + (np.array(c1) - np.array(c0)) * t, col)
    ic = Image.fromarray(col.astype(np.uint8), "RGB").convert("RGBA")
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, S - 1, S - 1), round(S * 0.235), fill=255)
    ic.putalpha(m)
    d = ImageDraw.Draw(ic)
    w = round(S * 0.075)
    a, b = round(S * 0.2), round(S * 0.8)
    d.rounded_rectangle((a, a, b, b), round(S * 0.18), outline="white", width=w)
    c, rr = S / 2, S * 0.145
    d.ellipse((c - rr, c - rr, c + rr, c + rr), outline="white", width=w)
    dx, dr = S * 0.66, S * 0.045
    d.ellipse((dx - dr, S * 0.34 - dr, dx + dr, S * 0.34 + dr), fill="white")
    return ic.resize((s, s), Image.Resampling.LANCZOS)


def slide(k: int, rng: random.Random, name: str) -> Image.Image:
    lines, cy = SLIDES[k]
    img = photo(name, k, rng).convert("RGBA")
    if k == 0:
        follow_banner(img, y0=rng.randint(96, 124))
    snap_bar(img, lines, cy + rng.uniform(-0.02, 0.02))
    return img.convert("RGB")


def carousel(n: int, out: Path) -> list[Path]:
    """Карусель n: фото каждого слайда по кругу из пула (соседние карусели — разные кадры), кроп/зум/сдвиг плашки."""
    rng = random.Random(1811 * 1000 + n)
    paths = []
    for k in range(len(SLIDES)):
        pool = POOLS[k]
        name = pool[(n + k * 2) % len(pool)]
        p = out / f"sort_{k + 1}_{n + 1}_1.jpg"
        slide(k, rng, name).save(p, quality=93)
        paths.append(p)
    return paths


def test(n: int = 3) -> int:
    out = WORK / "test2"
    out.mkdir(parents=True, exist_ok=True)
    rows = [carousel(i, out) for i in range(n)]
    tw, th = W // 4, H // 4
    sh = Image.new("RGB", (6 * (tw + 8), n * (th + 8)), "white")
    for r, ps in enumerate(rows):
        for k, p in enumerate(ps):
            sh.paste(draw_overlay(Image.open(p).convert("RGB")).resize((tw, th)), (k * (tw + 8), r * (th + 8)))
    sh.save(out / "qa_zones.jpg", quality=85)
    print("готово:", out)
    return 0


def batch(n: int) -> int:
    """n каруселей → output/1811_kolibri_workpov_TT_<n> (плоская папка sort_{слайд}_{карусель}_1.jpg)."""
    import time
    from concurrent.futures import ProcessPoolExecutor
    out = ROOT / "output" / f"1811_kolibri_workpov_TT_{n}"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    todo = [i for i in range(n) if not (out / f"sort_6_{i + 1}_1.jpg").exists()]
    with ProcessPoolExecutor(12) as ex:
        for k, _ in enumerate(ex.map(carousel, todo, [out] * len(todo), chunksize=8), 1):
            if k % 100 == 0:
                print(f"  {k}/{len(todo)} каруселей, {time.time() - t0:.0f} с", flush=True)
    print(f"готово {n} каруселей за {time.time() - t0:.0f} с:", out, flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", type=int, default=0)
    a = ap.parse_args()
    return test() if a.test else batch(a.batch) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
