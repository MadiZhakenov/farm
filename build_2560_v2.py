#!/usr/bin/env python3
"""POST-2560 переводчик · v2 (23.12): кадры Flow с нашими героями (Mia + Julien), один «золотой» вайб.

Кадры — output/_work/2560/v2/final/<слайд>/*.jpg (подготовка --prep: из выгрузок Flow, лёгкая подгонка цвета к образцу
S_style — крыша в Париже). Текст — дословно из ТЗ (STORY из build_2560_translator), место текста на каждом слайде своё:
мимо лиц и главного предмета (ключ, телефон, руки), внутри рамки 3:4. Слайд 7 — экран переводчика уже на телефоне
в кадре (Flow по нашему скрину). Слайд 11 — страница App Store поверх размытого 10-го.

  python build_2560_v2.py --prep        # кадры Flow → final/
  python build_2560_v2.py --test        # 2 карусели → output/_work/2560/test (вкладка «Тесты»)
  python build_2560_v2.py --batch 500   # → output/2560_translator_carousel_500
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2560_translator as B  # noqa: E402
from core.carousel_gpu import Slides  # noqa: E402

ID, W, H = "2560", 1080, 1440
V = ROOT / "output" / "_work" / ID / "v2"
FINAL = V / "final"
ANCHOR = V / "flow_v3" / "S_style.jpg"

# выгрузки Flow → слайд (шаблон имени файла в папке выгрузки)
SRC = {1: ("flow_in_18", "Editing_faces_in_restaurant"), 2: ("flow_in_18", "Edit_image_lighting_and_colors"),
       3: ("flow_in_18", "Edit_man_on_rooftop"), 4: ("flow_in_18", "Apartment_key"),
       5: ("flow_in_18", "Editing_lighting_and_colors_of"), 6: ("flow_in_18", "Editing_image_colors_and_lighting"),
       7: ("flow_in_18", "Sitting_at_airport_gate"), 8: ("flow_in_18", "Editing_image_lighting_and_colors"),
       9: ("flow_in_18", "Man_walking"), 10: ("flow_in_18", "Adding_gold_ring")}

# место текста: ("top", макс. высота) / ("y", верх, макс.) / ("bottom", макс.) / ("split", …) — доли высоты кадра
ZONE = {1: ("split",), 2: ("top", 0.40), 3: ("y", 0.30, 0.27), 4: ("top", 0.46), 5: ("top", 0.40), 6: ("bottom", 0.25),
        7: ("top", 0.40), 8: ("top", 0.44), 9: ("bottom", 0.30), 10: ("top", 0.44)}
TOP, END = 0.065, 0.78
OUT_NAME = "2560_translator_carousel_{total}"
LAST = 11                      # последний слайд (v5: 10 — App Store в ТЗ не было)


def grade(a: np.ndarray, ref: np.ndarray, k: float = 0.35) -> np.ndarray:
    """Лёгкая подгонка цвета к образцу: средние L/a/b сдвигаем на долю k (вайб один, кадр не «перекрашен»)."""
    la = cv2.cvtColor(a, cv2.COLOR_RGB2LAB).astype(np.float32)
    lr = cv2.cvtColor(ref, cv2.COLOR_RGB2LAB).astype(np.float32)
    for c, kk in ((0, k * 0.5), (1, k), (2, k)):
        la[..., c] += (lr[..., c].mean() - la[..., c].mean()) * kk
    return cv2.cvtColor(la.clip(0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)


def prep() -> None:
    ref = np.asarray(Image.open(ANCHOR).convert("RGB").resize((300, 400)))
    for s, (folder, pat) in SRC.items():
        d = FINAL / str(s)
        d.mkdir(parents=True, exist_ok=True)
        for f in sorted((V / folder).glob(pat + "*")):
            a = np.asarray(Image.open(f).convert("RGB"))
            Image.fromarray(grade(a, ref)).save(d / (f.stem[-8:] + ".jpg"), quality=96)
        print(s, len(list(d.glob("*.jpg"))), flush=True)


def fit(pars: list[str], px: int, style: str, max_h: float) -> tuple[list, int, int]:
    while True:
        lines, px2 = B.layout_text(pars, px, style)
        hgt = sum(round(px2 * (0.55 if ln is None else 1.24)) for ln in lines)
        if hgt <= max_h * H or px2 <= 34:
            return lines, px2, hgt
        px -= 2


def put(S: Slides, t, pars, px, style, zone) -> None:
    kind = zone[0]
    if kind == "split":                                  # обложка: 1-й абзац сверху, 2-й снизу (лица посередине)
        l1, p1, _ = fit(pars[:1], px, style, 0.20)
        S.text(t, [f"§{style}"] + l1, p1, W // 2, round(H * TOP))
        l2, p2, h2 = fit(pars[1:], p1, style, 0.16)
        S.text(t, [f"§{style}"] + l2, p2, W // 2, round(H * END) - h2 - 10)
        return
    if kind == "top":
        lines, p, _ = fit(pars, px, style, zone[1])
        top = round(H * TOP)
    elif kind == "y":
        lines, p, _ = fit(pars, px, style, zone[2])
        top = round(H * zone[1])
    else:
        lines, p, hgt = fit(pars, px, style, zone[1])
        top = round(H * END) - hgt - 10
    S.text(t, [f"§{style}"] + lines, p, W // 2, top)


def plan(total: int, pools: dict, seed: int) -> list[dict]:
    out = []
    for n in range(total):
        rng = random.Random(seed * 1000 + n)
        out.append({"ph": {s: rng.choice(pools[s]) for s in pools}, "style": "outline" if n % 2 == 0 else "soft",
                    "seed": seed * 1000 + n, "card_w": rng.choice([600, 630, 660])})
    return out


def build_one(S: Slides, p: dict, dest_dir: Path, n: int, cards: dict) -> None:
    rng = random.Random(p["seed"])
    style = p["style"]
    S._text_layer = B.text_layer_factory(style)
    st = B.STYLE[style]
    S._add_shadow = lambda lay, **kw: B.shadow(lay, blur=6, opacity=st["shadow"], offset=(0, 3), grow=2, pad=0)
    for s in range(1, LAST + 1):
        if s == 11:
            t = S.photo(p["ph"][10], cy=0.5, rng=rng, zoom=(1.15, 1.3))
            t = torch.nn.functional.avg_pool2d(t[None], 31, stride=1, padding=15)[0]
            B.dim(t, 0.72)
            card = cards[("store", p["card_w"])]
            B.overlay(S, t, card, (W - card.width) // 2, (H - card.height) // 2 - 40)
        else:
            t = S.photo(p["ph"][s], cy=0.5, rng=rng, zoom=(1.0, 1.06))
            B.dim(t, 0.9)
            put(S, t, B.STORY[s - 1], 60 if s == 1 else 46, style, ZONE[s])
        S.save(t, dest_dir / f"sort_{s}_{n}_{ID}.jpg", quality=93, grain=2.0, seed=p["seed"] + s)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", type=int, default=0)
    a = ap.parse_args()
    if a.prep:
        prep()
        return 0
    pools = {s: [str(f) for f in sorted((FINAL / str(s)).glob("*.jpg"))] for s in range(1, 11)}
    assert all(pools.values()), {s: len(v) for s, v in pools.items()}
    S = Slides(W=W, H=H, safe=(184, 896, 90, 0.78))
    cards = {("store", cw): B.card_with_shadow(B.store_card(), cw + 60, 44) for cw in (600, 630, 660)}
    total = a.batch or 2
    out = (ROOT / "output" / "_work" / ID / "test") if a.test else ROOT / "output" / OUT_NAME.format(total=total)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for n, p in enumerate(plan(total, pools, 25602), 1):
        build_one(S, p, out, n, cards)
        S._photos.clear()
    print(f"готово {total} × {LAST} за {time.time() - t0:.0f} с → {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
