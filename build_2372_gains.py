#!/usr/bin/env python3
"""POST-2372 Gains — 4-й повтор карусели 1646 «5 trading apps I'll never uninstall» с новым визуалом (15.12), 500 шт.

Тексты, иконки, плашки — как 2147 (подложка под подписью на слайдах 2–6). Фоны — новые кадры Flow: downloads/2372/flow
(s1_* … s6_*): Мальдивы, вилла на Бали, гольф, бизнес-зал аэропорта, стеклянный кабинет в лесу, телефон с Gains.
500 каруселей TikTok 3:4 → pub_booster.py → одна папка на NAS (карусели не делим).

  python build_2372_gains.py --test          # 3 карусели → output/_work/2372/test (+ лист)
  python build_2372_gains.py --carousels 500
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1763_gains as M  # noqa: E402

ID = "2372"
FLOW = ROOT / "downloads" / "2372" / "flow"
WORK = ROOT / "output" / "_work" / "2372"
IMG = (".png", ".jpg", ".jpeg", ".webp")


def pool(k: int) -> list[Path]:
    fs = [p for p in FLOW.glob(f"s{k}_*") if p.suffix.lower() in IMG]
    fs += [p for p in (FLOW / f"s{k}").glob("*") if p.suffix.lower() in IMG] if (FLOW / f"s{k}").is_dir() else []
    return sorted(fs)


M.pool = pool


def slides(frames: list[Path], rng: random.Random, w: int, h: int, top0: int) -> list[Image.Image]:
    """6 слайдов размером w×h (3:4 — карусель, 9:16 — видео): фон без зума, слои как в 1646."""
    M.G6.W, M.G6.H, M.E.W, M.E.H = w, h, w, h
    out = []
    bg = lambda p: M.ImageOps.fit(M.ImageOps.exif_transpose(Image.open(p)).convert("RGB"), (w, h),  # noqa: E731
                                Image.Resampling.LANCZOS).convert("RGBA")
    s1 = bg(frames[0])
    M.E.place_text(s1, M.G6.COVER, 78, w // 2 + rng.randint(-8, 8), top0 + rng.randint(-40, 40), 1)        # 2372: обложка выше — в небе, не на голове
    out.append(s1)
    for k in range(2, 7):
        im = bg(frames[k - 1])
        name, lines, ic = M.G6.APPS[k]
        ico = M.G6.icon(ic, 230)
        top = top0 + rng.randint(-90, 120)
        M.G6.shadowed(im, ico, (w - ico.width) // 2 + rng.randint(-6, 6), top)
        y = M.G6.pill(im, name, top + ico.height + 95 + rng.randint(-6, 8), px=58)
        if True:                                               # как 2147 (юзер 09.12): подложка под подписью на ВСЕХ слайдах 2–6
            tmp = Image.new("RGBA", im.size, (0, 0, 0, 0))
            bx = M.E.place_text(tmp, lines, 50, w // 2 + rng.randint(-8, 8), y + 44 + rng.randint(-4, 8), k)
            lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
            M.ImageDraw.Draw(lay).rounded_rectangle((bx[0] - 26, bx[1] - 16, bx[2] + 26, bx[3] + 18), 22,
                                                  fill=(10, 12, 14, 175))
            im.alpha_composite(lay)
            im.alpha_composite(tmp)
        else:
            M.E.place_text(im, lines, 50, w // 2 + rng.randint(-8, 8), y + 44 + rng.randint(-4, 8), k)
        out.append(im)
    return out


M.slides = slides
_combos = M.combos


def combos(total: int, seed: int) -> list[list[Path]]:
    """Сочетаний меньше, чем нужно (тест на 1 кадре на слайд) — повторяем; в партии сочетаний должно хватать."""
    n = 1
    for k in range(1, 7):
        n *= len(pool(k))
    return _combos(total, seed) if n >= total else [c for _ in range(total) for c in _combos(n, seed)][:total]


M.combos = combos
M.FLOW, M.WORK, M.ID = FLOW, WORK, ID


def one(args) -> int:
    n, frames, out, seed = args
    for k, im in enumerate(M.slides(frames, random.Random(seed * 1000 + n), 1080, 1440, 300), 1):
        im.convert("RGB").save(out / f"sort_{k}_{n}_{ID}.jpg", quality=94)
    return n


def carousels(total: int, out: Path, seed: int = 23720, jobs: int = 12) -> None:
    out.mkdir(parents=True, exist_ok=True)
    cs = M.combos(total, seed)
    with ProcessPoolExecutor(jobs) as ex:                 # PIL на процессоре — параллельно по каруселям
        list(ex.map(one, [(n, cs[n - 1], out, seed) for n in range(1, total + 1)]))
    print("карусели:", out, len(list(out.glob("*.jpg"))), flush=True)


def sheet(folder: Path, n: int) -> Path:
    rows = []
    for i in range(1, n + 1):
        ims = [Image.open(folder / f"sort_{k}_{i}_{ID}.jpg").resize((270, 360)) for k in range(1, 7)]
        row = Image.new("RGB", (270 * 6, 360))
        for k, im in enumerate(ims):
            row.paste(im, (270 * k, 0))
        rows.append(row)
    S = Image.new("RGB", (270 * 6, 360 * n))
    for i, r in enumerate(rows):
        S.paste(r, (0, 360 * i))
    S.save(folder / "sheet.jpg", quality=90)
    return folder / "sheet.jpg"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--carousels", type=int, default=0)
    a = ap.parse_args()
    print("кадров по слайдам:", [len(pool(k)) for k in range(1, 7)], flush=True)
    if a.test:
        carousels(3, WORK / "test", seed=2372, jobs=3)
        print(sheet(WORK / "test", 3))
    if a.carousels:
        raw = WORK / f"raw_{a.carousels}"
        carousels(a.carousels, raw)
        dest = ROOT / "output" / f"{ID}_gains_TT_carousel_{a.carousels}"
        subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(dest), "--jobs", "16"], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
