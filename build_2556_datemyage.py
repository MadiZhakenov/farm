#!/usr/bin/env python3
"""POST-2556 DateMyAge — 3 карусели по ТЗ (doc 18SWJPJAeh…), по кадру Flow на слайд (output/_work/2556/PROMPTS_2556.md).

Стиль прошлых каруселей DateMyAge (2172): 3:4, белый текст с мягкой тенью в безопасной зоне, обложки 2/3 — текст внизу
на груди, остальные — сверху; на слайде DateMyAge настоящий сайт на экране ноутбука. Текст клиента дословно.

Кадры: downloads/2556/flow/<карусель>-<слайд>_*.jpg (1-1_…, 2-4_…). Выход: output/2556_datemyage_carousel_3/<n>/
sort_<слайд>_<n>_2556.jpg → PUB → без EXIF.

  python build_2556_datemyage.py            # все 3 (каких кадров нет — пропуск с сообщением)
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

import build_2172_datemyage as M

ROOT = Path(__file__).resolve().parent
ID = "2556"
FLOW = ROOT / "downloads" / ID / "flow"
SITE = ROOT / "downloads" / "2172" / "site" / "datemyage_screen.png"
OUT = ROOT / "output" / f"{ID}_datemyage_carousel_3"
W, H = M.W, M.H
M.FONTS.append((M.FONTS[0][1], M.FONTS[0][1]))            # 2: абзац-история — SemiBold и в «заголовке»
STORY = len(M.FONTS) - 1

# (заголовок, абзац) — дословно из ТЗ
TX = {
    1: [("my mom agreed to let me download a dating app for her on one condition. “sundays are mine.”", ""),
        ("she’d lived on her own for years. on sundays she did the crossword in pen, drank coffee out of her favorite "
         "mug, and made apple pie. even i knew to text before coming over.", ""),
        ("i installed DateMyAge and helped her pick a photo. when her first message came in, i leaned over to see. "
         "she turned the phone away and said, “i can take it from here.”", ""),
        ("she met Dan on there. they did wednesday coffee for a while. then one saturday she called and asked me to "
         "bring ice cream the next day. “Dan likes it with his pie.” that was the whole announcement.", ""),
        ("two years later, i’m at their house on a sunday. the dog is asleep on my feet, Dan’s cutting the pie, and "
         "mom’s asking him for a seven-letter word. she already knows the answer.", ""),
        ("i reminded her what she’d said about sundays. she looked around the table, handed me a plate, and said, "
         "“they still are, honey.”", "")],
    2: [("what i learned as a 47-year-old woman who built her own business", ""),
        ("1. “i got it” became my default.",
         "i said it about payroll, the jammed printer, and a couch i absolutely should’ve asked someone to help me move."),
        ("2. there’s always one more email.",
         "i kept saying i’d make time to date when work slowed down. i own the business. i’m the one who gets to close "
         "the laptop."),
        ("3. i like a simple first date.",
         "give me a coffee and a walk around the park. i can tell a lot about someone by how they talk when we’ve got "
         "nowhere to be."),
        ("4. i like getting to know someone at my own pace.",
         "i met Paul on DateMyAge. we chatted for a few days. when he asked what i was doing saturday, i told him about "
         "my walk and asked if he wanted to join."),
        ("5. little things get me.",
         "the next saturday he showed up with two coffees. mine was black with one sugar. i’d mentioned it once. i was "
         "the one who asked if he had time for another lap.")],
    3: [("what i learned after spending my whole adult life without a man", ""),
        ("1. i made a life that felt like mine.",
         "i painted the kitchen yellow, had friends over on fridays, and grew tomatoes on the porch."),
        ("2. i got good at making my own plans.",
         "once i drove three hours to see my favorite band. i bought one ticket and got a seat right up front."),
        ("3. i wanted someone i’d enjoy doing the boring stuff with.",
         "pretty much anyone can talk through a nice dinner. i wanted to know who’d still make me laugh in the checkout "
         "line."),
        ("4. the first date can be an errand.",
         "i met Tom on DateMyAge. he asked what i was up to that saturday. i said i was going to buy tomato plants. he "
         "said, “want company?”"),
        ("5. sometimes you’re just buying tomatoes.",
         "Tom’s my husband now. we bought two plants that first saturday. this spring he came home with twelve. "
         "apparently my porch is “our farm” now.")],
}
LAPTOP = {1: 3, 2: 5, 3: 5}                                 # слайд с DateMyAge на экране ноутбука
COVER_BOTTOM = {2, 3}                                       # обложка: текст внизу на груди
M.KEEP = tuple(M.KEEP) + ("seven-letter word", "one sugar", "two coffees", "one ticket", "tomato plants",
                          "“our farm”", "47-year-old", "right up front", "another lap", "apple pie")


_ORIG_MASK = M.B49._screen_mask


def _screen_mask(a):
    """Экраны в новых кадрах серо-белые (~210–225), а не >232: если старый порог не нашёл, ищем ровный светлый
    малонасыщенный прямоугольник с тёмной рамкой вокруг."""
    m = _ORIG_MASK(a)
    if m is not None:
        return m
    import cv2
    from scipy import ndimage
    f = a.astype(np.float32)
    lum, sat = f.mean(2), f.max(2) - f.min(2)
    mu = cv2.blur(lum, (9, 9))
    sd = np.sqrt(np.maximum(cv2.blur(lum * lum, (9, 9)) - mu * mu, 0))
    cand = (lum > 165) & (sat < 28) & (sd < 7)
    cand = ndimage.binary_fill_holes(ndimage.binary_opening(cand, iterations=3))
    lab, n = ndimage.label(cand)
    best, bs = None, 0.0
    for i in range(1, n + 1):
        cm = lab == i
        s = int(cm.sum())
        if s < cand.size * 0.03:
            continue
        cs, _ = cv2.findContours(cm.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        (_, _), (rw, rh), _ = cv2.minAreaRect(max(cs, key=cv2.contourArea))
        rect = s / max(1.0, rw * rh)
        ring = ndimage.binary_dilation(cm, iterations=14) & ~ndimage.binary_dilation(cm, iterations=3)
        dark = float(np.median(lum[cm])) - float(np.percentile(lum[ring], 30))
        if rect < 0.8 or dark < 60:
            continue
        if s * rect > bs:
            best, bs = cm, s * rect
    return best


M.B49._screen_mask = _screen_mask


def frame(c: int, k: int) -> Path | None:
    fs = sorted(p for p in FLOW.glob(f"{c}-{k}_*") if p.suffix.lower() in M.IMG)
    return fs[0] if fs else None


def bg(p: Path) -> Image.Image:
    im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
    return ImageOps.fit(im, (W, H), Image.Resampling.LANCZOS)


# Верх головы ближайшего к верху человека (в координатах 1080×1440 до зума) — текст должен кончаться выше с запасом.
# Мерил по сетке на кадрах; новый кадр → добавить сюда. Нет решения даже при зуме 1,35 → кадр перегенерировать.
CLEAR = {(1, 1): 345, (1, 5): 495, (1, 6): 350, (2, 6): 478, (3, 2): 550, (3, 4): 505, (3, 6): 495}


def zoom_top(im: Image.Image, z: float) -> Image.Image:
    """Зум от верхнего края (лица уходят вниз от текста), по ширине — по центру. Карусели: зум ≤ 1,6."""
    assert z <= 1.6
    if z <= 1.0:
        return im
    cw, ch = W / z, H / z
    x0 = (W - cw) / 2
    return im.resize((W, H), Image.Resampling.LANCZOS, box=(x0, 0, x0 + cw, ch))


def slide(c: int, k: int, rng: random.Random) -> Image.Image:
    p = frame(c, k)
    seed = rng.randrange(1 << 30)
    clear = CLEAR.get((c, k))
    head, body = TX[c][k - 1]
    story = c == 1
    fam = STORY if story else 0
    for z in ((1.0, 1.05, 1.1, 1.15, 1.2, 1.25, 1.3, 1.35) if clear else (1.0,)):
        r = random.Random(seed)
        im = zoom_top(bg(p), z)
        q = M.screen_quad(im) if LAPTOP[c] == k else None
        if LAPTOP[c] == k:
            if q is None:
                raise RuntimeError(f"экран ноутбука не найден: {p.name}")
            im = M.warp_site(im, SITE, q)
        im = M.grade(im, r)
        lim = round(clear * z) - 28 if clear else None
        try:
            if k == 1 and c in COVER_BOTTOM:
                M.put(im, head, "", 0, None, M.Y1 - 10, round(H * 0.26), 66, 40, r)
            elif q is not None:
                scr_top = int(q[:, 1].min())
                M.put(im, head, body, fam, M.Y0, None, scr_top - 40 - M.Y0, 46 if story else 52, 37, r, min_bp=25)
            elif k == 1:                                     # обложка 1: крупно сверху
                M.put(im, head, "", 0, M.Y0 + 10, None, min(round(H * 0.36), (lim or 10 ** 6) - M.Y0 - 10), 60, 40,
                      r, min_bp=34)
            else:
                top = M.Y0 + 10
                mh = round(H * 0.47) - M.Y0 if lim is None else lim - top
                M.put(im, head, body, fam, top, None, mh, 46 if story else 56, 38, r,
                      min_bp=35 if story else 32)
        except RuntimeError:
            continue
        if z > 1:
            print(f"  {c}-{k}: зум {z} от верха — текст выше голов")
        return im.convert("RGB")
    raise RuntimeError(f"{c}-{k}: текст не помещается над головами даже при зуме 1,35 — кадр перегенерировать")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    only = [int(a) for a in sys.argv[1:] if a.isdigit()] or [1, 2, 3]
    for c in only:
        miss = [k for k in range(1, 7) if frame(c, k) is None]
        if miss:
            print(f"карусель {c}: нет кадров для слайдов {miss} — пропуск")
            continue
        rng = random.Random(25560 + c)
        d = OUT / str(c)
        d.mkdir(parents=True, exist_ok=True)
        bad = []
        for k in range(1, 7):
            try:
                slide(c, k, rng).save(d / f"sort_{k}_{c}_{ID}.jpg", quality=94, subsampling=0)
            except RuntimeError as e:
                bad.append(str(e))
        print(f"карусель {c}: " + ("готово → " + str(d) if not bad else "ОШИБКИ: " + "; ".join(bad)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
