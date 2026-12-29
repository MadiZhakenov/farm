"""POST-2677 Kolibri · карусели A3 «Your boss followed you» · 1000 TT.

ТЗ: слайд 1 — испуганное селфи + хук → 2–3 слайда «идеальный сотрудник» → слайд с игрой в телефоне → 1–2 ещё «i love…».
Тексты — из ТЗ дословно. Одна героиня на проект (та же, что в 2660): кадры Flow юзера downloads/2677/flow/p_*.jpg.
Слайд с игрой — кадр B-roll клиента «телефон в одной руке» (output/_work/2660/frames/h02_*, h03_*): в кадре Flow
p_game2h телефон в двух руках — «нереалистично, вторая рука фоткает» (юзер 29.12).
Формат 3:4 1080×1440, белый текст с обводкой и тенью в рамке каруселей (x 180–900, y 6–78 %).

  python build_2677_kolibri.py test [--n 6] [--seed N]
  python build_2677_kolibri.py batch [--n 1000]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

from PIL import Image, ImageEnhance

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401  (не на E-ядрах)
import build_2660_kolibri as K  # noqa: E402  (текст с эмодзи, тень, проверка рамки)

ID = "2677"
WORK = ROOT / "output" / "_work" / ID
FLOW = ROOT / "downloads" / ID / "flow"
BROLL = ROOT / "output" / "_work" / "2660" / "frames"
W, H = 1080, 1440

HOOK = ("p_hook", 120, 0.12, "pov: your boss|followed you on socials")
# кадр, y0 окна 3:4 в 1080×1920, центр текста, текст
IDEAL = [("p_working", 240, 0.15, "i love working 😊"),
         ("p_early", 240, 0.18, "i love getting to|meetings early 😊"),
         ("p_helping", 240, 0.17, "i love helping|my coworkers 😊")]
END = [("p_late", 240, 0.17, "i love staying late 😊"),
       ("p_emails", 240, 0.12, "i love answering|emails at 11pm 😊")]
LAST = ("p_3am", 150, 0.13, "i love thinking about|work at 3am 🥰")
GAME = [("p_game2h", 150, 0.12)]   # юзер 29.12: «кадр с видео лишний — только мои кадры» → кадр Flow; текст над телефоном
GAME_TXT = ["learning banking together|in idle bank tycoon 🥰🥰🥰",
            "we play a game about|our job together 🥰🥰🥰",
            "i love doing extra|training after hours 🥰"]


def photo(name: str, y0: int, rng: random.Random, zmax: float = 1.08) -> Image.Image:
    f = (FLOW / f"{name}.jpg") if name.startswith("p_") else (BROLL / f"{name}.jpg")
    im = Image.open(f).convert("RGB")
    if im.size != (1080, 1920):
        im = im.resize((1080, 1920), Image.Resampling.LANCZOS)
    z = rng.uniform(1.0, zmax)                             # зум каруселей ≤ 1,6; здесь ≤ 1,08 — текст не наезжает
    cw, ch = round(W / z), round(H / z)
    cx = W / 2 + rng.uniform(-1, 1) * (W - cw) / 2
    cy = y0 + H / 2 + rng.uniform(-0.5, 0.5) * (H - ch) / 2
    cy = min(max(cy, ch / 2), 1920 - ch / 2)
    box = (round(cx - cw / 2), round(cy - ch / 2), round(cx - cw / 2) + cw, round(cy - ch / 2) + ch)
    im = im.crop(box).resize((W, H), Image.Resampling.LANCZOS)
    im = ImageEnhance.Brightness(im).enhance(rng.uniform(0.97, 1.03))
    return ImageEnhance.Contrast(im).enhance(rng.uniform(0.98, 1.04))


def slide(name: str, y0: int, cy: float, txt: str, rng: random.Random, zmax: float = 1.08) -> Image.Image:
    im = photo(name, y0, rng, zmax).convert("RGBA")
    im.alpha_composite(K.text_layer(txt, cy))
    return im.convert("RGB")


def carousel(n: int, out: Path, seed: int) -> list[Path]:
    rng = random.Random(seed * 7919 + n)
    k, m = rng.choice([(2, 1), (2, 2), (3, 1)])            # 5–6 слайдов, как у клиента
    plan = [HOOK] + rng.sample(IDEAL, k)
    g = rng.choice(GAME)
    plan.append((g[0], g[1], g[2], rng.choice(GAME_TXT)))
    ends = rng.sample(END + [LAST], m)
    if LAST in ends:                                       # «3am» — всегда последним
        ends.remove(LAST); ends.append(LAST)
    plan += ends
    paths = []
    for i, (name, y0, cy, txt) in enumerate(plan, 1):
        im = slide(name, y0, cy, txt, rng, 1.03 if name.startswith("h0") else 1.08)
        p = out / f"sort_{i}_{n}_{ID}.jpg"
        im.save(p, quality=97)
        paths.append(p)
    return paths


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["test", "batch"])
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--seed", type=int, default=2677)
    ap.add_argument("--name", default="")
    a = ap.parse_args()
    out = WORK / "test" if a.mode == "test" else ROOT / "output" / (a.name or f"{ID}_kolibri_bossfollowed_TT_{a.n}")
    out.mkdir(parents=True, exist_ok=True)
    if a.mode == "test":
        for n in range(1, a.n + 1):
            carousel(n, out, a.seed)
    else:
        from concurrent.futures import ProcessPoolExecutor, as_completed
        prog = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
        prog.parent.mkdir(parents=True, exist_ok=True)
        t0, done = time.time(), 0
        todo = [n for n in range(1, a.n + 1) if not list(out.glob(f"sort_5_{n}_{ID}.jpg"))]
        with ProcessPoolExecutor(12) as ex:
            for fu in as_completed([ex.submit(carousel, n, out, a.seed) for n in todo]):
                fu.result(); done += 1
                if done % 50 == 0 or done == len(todo):
                    prog.write_text(json.dumps({"stage": f"POST-2677 Kolibri: карусели {done}/{len(todo)}",
                                                "done": done, "total": len(todo)}, ensure_ascii=False), encoding="utf-8")
        print(f"{len(todo)} каруселей за {time.time() - t0:.0f} с")
    print(f"{a.n} каруселей → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
