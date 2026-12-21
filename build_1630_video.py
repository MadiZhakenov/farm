#!/usr/bin/env python3
"""
1630 Inspoy — «соседка 62 и первое свидание» как видео 9:16 для YouTube: 7 слайдов листаются свайпом влево
(движок build_dad_trucker_video, партия-2-режим: слайды ровно каждые 2.35 с, последний 3.2 с, у каждого видео свой
старт песни). Тексты ТЗ дословно (build_neighbor_carousels.SLIDES), весь текст посередине (как карусели v2),
s1 — новый шок-кадр у двери (юзер 19.11), s6 — переписка iMessage с фото цветов, s7 — платье + карточка Inspoy.
Песня — Pixabay «Warm Acoustic Guitar» 232912 (не в Content ID).

  python build_1630_video.py -n 3 --out output/_work/1630/test_video
  python build_1630_video.py --yt 200 --name inspoy_1630 --jobs 4     # → output/inspoy_1630_YT_200
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg  # noqa: E402,F401  (на ноутбуке переводит h264_nvenc → Quick Sync)
import build_dad_trucker_video as V  # noqa: E402
import build_neighbor_carousels as NB  # noqa: E402
from core.safe_zones import check_box, text_rect  # noqa: E402

W, H = V.W, V.H
# переписка и подписи — в рамке 9:16 (функции build_neighbor_carousels берут W/H/X0… из своего модуля)
NB.W, NB.H = W, H
NB.X0, NB.Y0, NB.X1, NB.Y1 = text_rect(W, H)
POOL = ROOT / "output" / "1630" / "slides"
MUSIC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID" / "warm_acoustic_232912.mp3"
# центр и высота полосы текста 9:16: всё посередине; s1 — ниже лиц (лица в шок-кадре до ~0.47 H), s7 — над карточкой
BAND = [(0.60, 0.15), (0.50, 0.13), (0.50, 0.10), (0.50, 0.15), (0.50, 0.16), None, (0.38, 0.13)]


def caption(k: int, rng: random.Random) -> tuple[Image.Image, tuple]:
    text = NB.SLIDES[k][0]
    cy, mh = BAND[k]
    return NB.caption(text, cy, mh, rng)


def slide(k: int, src: Path, rng: random.Random) -> Image.Image:
    if k == 5:                                          # переписка: её фото цветов + сообщение, подпись под шапкой
        out, box = NB.imessage(src, rng)
        if bad := check_box(W, H, box):
            raise SystemExit(f"слайд 6: текст вне безопасной зоны {box} — {bad}")
        return out
    im = V.D.vivid(V.frame916(src, rng), rng).convert("RGBA")
    layer, box = caption(k, rng)
    if bad := check_box(W, H, box):
        raise SystemExit(f"слайд {k + 1}: текст вне безопасной зоны {box} — {bad}")
    if k == 6:
        V.D.CARD_W = 640
        card = V.D.store_card()
        cx, cy = (W - card.width) // 2, round(V.CARD_CY * H - card.height / 2)
        im.alpha_composite(card, (cx, cy))
        pad = (card.width - V.D.CARD_W) // 2
        if bad := check_box(W, H, (cx + pad, cy + pad, cx + card.width - pad, cy + card.height - pad)):
            raise SystemExit(f"карточка App Store вне безопасной зоны — {bad}")
    return Image.alpha_composite(im, layer).convert("RGB")


V.slide = slide                                         # движок видео рисует наши слайды


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--pool" not in args:
        args += ["--pool", str(POOL)]
    if "--music" not in args:
        args += ["--music", str(MUSIC), "--music-from", "2.0"]
    if "--seed" not in args:
        args += ["--seed", "1630"]
    sys.argv = [sys.argv[0]] + args
    raise SystemExit(V.main())
