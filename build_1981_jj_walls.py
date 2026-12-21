#!/usr/bin/env python3
"""1981 June's Journey — повтор 1815 «бабушка-детектив» (YT -Z_JwONPkmc = 1815_jj_face2), 1500 TT + 1500 YT, 7 с.

Правило юзера 27.11: повтор → немного другой концепт, формула та же (смешная история бабушки-детектива одной
«стеной» текста поверх живых кадров: лицо 3 с → телефон с June's Journey / бабушка сбоку 4 с).
Что изменено против 1815:
  • текст — нативные плашки TikTok (чёрный TikTok Sans на белых скруглённых плашках по строкам) вместо белого с тенью;
  • 10 историй вместо 4: к 4 текстам 1815 добавлены 6 новых в том же стиле (бабушка/мама ведёт «расследование»).
Кадры, сборка (cuvid → память → NVENC), музыка noCID — из build_1815_jj_walls. Уникализация выключена (правило 24.11).

  python build_1981_jj_walls.py --test
  python build_1981_jj_walls.py --batch --tt 1500 --yt 1500 --jobs 10
"""
from __future__ import annotations

import argparse
import functools
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1815_jj_walls as M  # noqa: E402
import build_millie_v2 as V  # noqa: E402  (tt_layer — плашки TikTok)
from PIL import Image, ImageDraw  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H = M.W, M.H
WORK = ROOT / "output" / "_work" / "1981"
LAY = WORK / "layers"
OUT_TEST = ROOT / "output" / "_work" / "marathon_1128" / "tests" / "1981"
FOLDER = {"TT": "1981_junes_journey_TT_1500", "YT": "1981_junes_journey_YT_1500"}
_NEW = {
    5: ("my grandma called me at 11pm whispering. she said she needed my help with a case. i asked what case."
        " she said the butler is lying, i can feel it. i said grandma we don't have a butler."
        " she said not ours, the one in june's journey. then she asked me to come over because she needed"
        " a second opinion on a footprint. i went. it was a very convincing footprint."),
    6: ("my grandma hasn't watched her soap operas in three weeks. my mom got worried and asked if she was feeling okay."
        " grandma said she's never felt better. she said she's busy solving a murder from 1920."
        " my mom said that's nice mom. grandma said it's not nice, it's a murder. she's on chapter forty"
        " and she already has a suspect. she won't tell us who because we might leak it."),
    7: ("i asked my grandma what she wanted for her birthday and she said a magnifying glass."
        " i thought it was for reading. it was not for reading. she uses it to look at her phone while she plays"
        " june's journey. she says the clues are very small and she doesn't trust the zoom."
        " she found three hidden objects my grandpa missed and now they're not speaking."),
    8: ("my grandma made me sit down and listen to her theory for twenty minutes. she had sticky notes on the fridge."
        " she had arrows. she said the cousin did it because he lied about the train schedule."
        " i said grandma which cousin. she said keep up, june's cousin. then she asked me to get her reading glasses"
        " because the next chapter was about to unlock."),
    9: ("my grandma's book club found out she's been playing june's journey instead of reading the book."
        " she told them the book had no plot twists. now the whole book club plays june's journey."
        " they meet on thursdays to compare suspects. my grandma is the president. there is a waiting list."),
    10: ("i caught my grandma taking notes during dinner. she was writing down what everyone said."
         " when i asked why, she said old habits. i said grandma you were a librarian."
         " she said a librarian who solves cases in june's journey every night."
         " then she looked at my uncle and asked where he was on tuesday."),
}
M.T.update({k: " ".join(v.split()) for k, v in _NEW.items()})
TEXTS = sorted(M.T)
Y0, Y1 = 215, 1525


def _lines(k: int, px: int, wrap: int) -> list[str]:
    return list(M.lines_of(M.T[k], px, wrap))


@functools.lru_cache(maxsize=None)
def layouts(k: int) -> tuple:
    """(px, cy, wrap): плашки по строкам, блок целиком в рамке 9:16 (y 215–1525)."""
    out = []
    for wrap in (720, 680, 640):
        for px in range(52, 33, -2):
            h = int(px * 1.34) * len(_lines(k, px, wrap)) + 8
            if h <= Y1 - Y0 - 20:
                lo, hi = Y0 + h / 2 + 6, Y1 - h / 2 - 6
                for f in (0.2, 0.5, 0.8):
                    out.append((px, int(lo + (hi - lo) * f) if hi > lo else (Y0 + Y1) // 2, wrap))
                break
    return tuple(sorted(set(out)))


def shadow_layer(lines: list[str], px: int, cy: int, wrap: int = 800) -> Image.Image:
    """Юзер 27.11: без белых плашек — белый TikTok Sans + заметная, но полупрозрачная мягкая тень (эмодзи Apple)."""
    import build_1797_ibt as I
    from PIL import ImageFont
    from core.text_shadow import shadow_full_frame
    img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))

    def widths(p):
        f = ImageFont.truetype(str(V.TT), p)
        return f, [I.line_w(f, ln) for ln in lines]
    f, ws = widths(px)
    while px > 40 and max(ws) + 0.9 * px > wrap:
        px -= 2
        f, ws = widths(px)
    lh = int(px * 1.34)
    y0 = cy - lh * len(lines) // 2
    asc = f.getmetrics()[0]
    for i, ln in enumerate(lines):
        I.draw_line(img, 540, y0 + i * lh + int(px * 0.12) + asc, ln, f, (255, 255, 255, 255))
    img = shadow_full_frame(img, blur=max(6, px * 0.24), opacity=0.62, offset=(0, 3), grow=max(3, px // 9), pad=40)
    if bad := check_overlay(img):
        raise SystemExit(f"вне безопасной зоны: {lines} {bad}")
    return img


def layer(k: int, px: int, cy: int, wrap: int = 720) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / f"sw_t{k}_{px}_{cy}_w{wrap}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    img = shadow_layer(_lines(k, px, wrap), px, cy, wrap=wrap + 80)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_suffix(f".{time.time_ns()}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    xy.write_text(f"{x0} {y0}")
    try:
        tmp.replace(png)
    except PermissionError:                                   # другая машина/поток уже положил тот же слой
        tmp.unlink(missing_ok=True)
    return png, x0, y0


M.layer = layer                                               # render 1815 берёт слой отсюда


def rows_plan(tt: int, yt: int) -> list[dict]:
    rng = random.Random(1981)
    lays = {k: layouts(k) for k in TEXTS}
    fc = M.face_clips()
    rows = []
    for plat, n in ((p, i) for p, c in (("TT", tt), ("YT", yt)) for i in range(c)):
        j = len(rows)
        k = TEXTS[(j * 7 + (3 if plat == "YT" else 0)) % len(TEXTS)]
        v = M.variant(rng, plat, n, k, fc[j % len(fc)], lays)
        rows.append(v)
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"1981_jj_{v['plat'].lower()}_{v['n'] + 1:04d}_1.mp4"


def test() -> int:
    OUT_TEST.mkdir(parents=True, exist_ok=True)
    rows = rows_plan(5, 5)
    pick = rows[:6]
    for k in TEXTS:                                           # по тесту на каждую из новых историй + 2 старых
        pass
    jobs = []
    rng = random.Random(7)
    lays = {k: layouts(k) for k in TEXTS}
    fc = M.face_clips()
    for i, k in enumerate([2, 5, 6, 7, 8, 9, 10, 1]):
        v = M.variant(rng, "TT" if i % 2 == 0 else "YT", i, k, fc[i % len(fc)], lays)
        jobs.append((v, OUT_TEST / f"1981_t{k}_{v['plat'].lower()}.mp4"))
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda a: M.render(*a), jobs))
    for v, d in jobs:
        print(d, flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress
    rows = rows_plan(tt, yt)
    for k in TEXTS:                                           # слои заранее — без гонки ПК/ноутбук
        for L in layouts(k):
            layer(k, *L)
    cl = Claims(WORK / "claims")
    prog = Progress("build_1981_jj_walls.py")
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(3):
            try:
                M.render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-160:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        prog("1981 JJ walls: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=1500)
    ap.add_argument("--yt", type=int, default=1500)
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
