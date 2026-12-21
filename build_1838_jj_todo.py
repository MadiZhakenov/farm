#!/usr/bin/env python3
"""1838 June's Journey · Detective's to-do list (ТЗ 27.11): 500 TT + 500 YT, 9 с.

Видео: ОДИН спокойный UGC-кадр на весь ролик — женщина отдыхает дома вечером (кресло/диван/плед, чай, книга, телефон;
со спины/сбоку/руки), клипы клиента (Kristie / Arwen, downloads/1815/pool), лёгкий наезд 1.00→1.06.
Текст: 6 списков ТЗ дословно — заголовок + пункты, как в примере визуала (@launchclub «Today's to do list: 1. …»):
белый TikTok Sans с тёмной обводкой и тенью, выравнивание по левому краю, крупно, ВЕСЬ СРАЗУ; если в кадре телефон —
стена на другой стороне (положение телефона — curated.json из 1830). Музыка спокойная без Content ID (юзер 27.11).

  python build_1838_jj_todo.py --test           → output/_work/1838/test (4) + лист
  python build_1838_jj_todo.py --batch --jobs 8 → output/1838_junes_journey_{TT,YT}_500
"""
from __future__ import annotations

import argparse
import functools
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи)
import build_1837_jj_mom as J  # noqa: E402  (треки без Content ID)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

WORK = ROOT / "output" / "_work" / "1838"
LAY = WORK / "layers"
SRC = ROOT / "downloads" / "1815" / "pool"
W, H, FPS, DUR = 1080, 1920, 30, 9.0
NF = int(DUR * FPS)
COUNTS = {"TT": 500, "YT": 500}
FOLDER = {"TT": "1838_junes_journey_TT_500", "YT": "1838_junes_journey_YT_500"}
X_L, X_R = 150, 930

LISTS = {
    1: ("things i stopped apologizing for after 50", ["leaving the party at 8", "not answering \"quick question\" texts",
        "eating dessert first", "spending an hour looking for a stolen ring in a hotel room from the 1920s"]),
    2: ("Saturday night to-do list:", ["Tell my husband I'm reading", "Not read",
        "Interrogate a suspicious butler in 1920s Chicago"]),
    3: ("Sunday to-do list at 55:", ["Call my mother back. It's been a week", "Water the plants I keep forgetting about",
        "Watch my husband fall asleep during the game", "Catch a killer while he snores"]),
    4: ("Things I care about at 50:", ["My coffee", "My quiet", "My good mug", "Who killed the jazz singer in 1920s Paris"]),
    5: ("Family dinner to-do list:", ["Cook for six people", "Call everyone down three times", "Say \"start without me\"",
        "Find out who poisoned the heiress first"]),
    6: ("My Friday night at 51:", ["Pyjamas on by 6pm. Not sorry", "Phone on silent. If it's important, they'll text twice",
        "Tea in the good mug. Nobody else touches the good mug", "Solve a murder. Nancy Drew would be proud"]),
}

# спокойные окна ≥ 9.3 с (по листам 1830): клип (часть имени), с, по, где телефон (доля высоты; None — телефона нет/неважно)
SHOTS = [
    ("IMG_8159", 0, 10.9, .35), ("IMG_8160", 0, 15.1, .35), ("IMG_8162", 0, 13.5, .4), ("IMG_8163", 0, 23.8, .38),
    ("IMG_8165", 0, 18.3, .38), ("IMG_8167", 0, 26.4, .4), ("IMG_8168", 0, 12.6, .4), ("IMG_8157", 0, 9.8, .38),
    ("IMG_8344", 2.0, 22.9, .6), ("IMG_8345", 0, 19.6, .6), ("IMG_8350", 0, 28.8, .55), ("IMG_8348", 0, 23.3, .5),
    ("IMG_8329", 0, 45.5, .65), ("IMG_8337", 0, 41.8, .62), ("IMG_8338", 0, 47.4, .65),
    ("4_21_25", 0, 34.0, .7), ("4_22_28", 7.8, 35.8, .7), ("4_40_11", 0, 32.2, None), ("4_45_04", 9.0, 41.5, .62),
    ("4_46_05", 15.2, 77.0, .6), ("4_48_35", 0, 38.5, None), ("4_50_36", 9.2, 24.8, None), ("4_54_56", 0, 31.2, .62),
    ("4_55_41", 0, 38.2, .43),
]


@functools.lru_cache(maxsize=None)
def clip_path(key: str) -> Path:
    return next(p for p in SRC.glob("broll_*.mp4") if key in p.name)


@functools.lru_cache(maxsize=None)
def wrap(text: str, px: int, width: int) -> tuple:
    font = R._load_font(px)
    out, cur = [], ""
    for w in text.split():
        c = (cur + " " + w).strip()
        if cur and A._line_width_mixed(c, font, px, 0) > width:
            out.append(cur)
            cur = w
        else:
            cur = c
    return tuple(out + [cur])


def region(side: str) -> tuple[int, int]:
    return {"top": (230, 1000), "bottom": (880, 1515), "mid": (480, 1360)}[side]


@functools.lru_cache(maxsize=None)
def layout(k: int, side: str) -> tuple:
    """Заголовок + «1. …» пунктами, по левому краю; самый крупный кегль, при котором список влезает в свою зону."""
    title, items = LISTS[k]
    y0, y1 = region(side)
    for px in range(66, 39, -2):
        lh, gap = int(px * 1.2), int(px * 0.35)
        tp = next((q for q in (px + 4, px + 2, px, px - 2, px - 4, px - 6)
                   if len(wrap(title, q, X_R - X_L)) == 1 or len(wrap(title, q, X_R - X_L)[-1].split()) > 1), px)
        lines = [(wrap(title, tp, X_R - X_L), tp)]           # без «висящего» одного слова в заголовке
        for i, it in enumerate(items, 1):
            first = f"{i}. "
            wr = wrap(first + it, px, X_R - X_L)
            lines.append((wr, px))
        h = sum(len(l) * int(p * 1.2) for l, p in lines) + gap * len(items)
        if h <= y1 - y0:
            break
    top = int(y0 + (y1 - y0 - h) / 2)
    return px, top, tuple(lines)


def text_png(k: int, side: str) -> Path:
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / f"t{k}_{side}.png"
    if png.exists():
        return png
    px, y, lines = layout(k, side)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for li, (wr, p) in enumerate(lines):
        font = R._load_font(p)
        for ln in wr:
            # тёмная обводка (как TikTok Classic в примере) + белый текст
            for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3), (-2, -2), (2, 2), (-2, 2), (2, -2)):
                d.text((X_L + dx, y + dy), ln, font=font, fill=(0, 0, 0, 255))
            A._draw_line_mixed(img, d, X_L, y, ln, font, p, 0)
            y += int(p * 1.2)
        y += int(px * 0.35) if li < len(lines) - 1 else 0
    if bad := check_overlay(img):
        raise SystemExit(f"1838 текст {k} вне безопасной зоны: {bad}")
    a = img.split()[3].filter(ImageFilter.GaussianBlur(7))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.putalpha(a.point(lambda v: int(v * 0.45)))
    out = Image.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 0)), sh.transform(sh.size, Image.AFFINE, (1, 0, 0, 0, 1, -3)))
    Image.alpha_composite(out, img).save(png, compress_level=1)
    return png


def order_rows() -> list[tuple[str, int]]:
    return [(("TT", "YT")[i % 2], i // 2) for i in range(sum(COUNTS.values()))]


def plan(seed: int = 1838) -> list[dict]:
    rng = random.Random(seed)
    use = {s[0]: 0 for s in SHOTS}
    rows = []
    for j, (plat, n) in enumerate(order_rows()):
        k = j % len(LISTS) + 1
        key, a, b, py = min(SHOTS, key=lambda s: use[s[0]] + rng.random() * 2)
        use[key] += 1
        side = "mid" if py is None else ("top" if py >= 0.6 else "bottom" if py <= 0.45 else "top")
        rows.append(dict(plat=plat, n=n, k=k, clip=key, side=side, t=round(rng.uniform(a, b - DUR - 0.2), 2),
                         z1=round(rng.uniform(1.04, 1.07), 3), track=j % len(J.TRACKS), mss=round(rng.uniform(3, 40), 1)))
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"1838_jj_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def render(v: dict, dest: Path) -> None:
    png = text_png(v["k"], v["side"])
    mus = J.TRACKS[v["track"]]
    mdur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mus],
                                capture_output=True, text=True).stdout or 60)
    mss = min(v["mss"], max(0.0, mdur - DUR - 1))
    fc = (f"[0:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,eq=brightness=-0.06,"
          f"tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={NF},setpts=PTS-STARTPTS,"
          f"scale={int(W * 1.1)}:{int(H * 1.1)},zoompan=z='1+({v['z1']}-1)*on/{NF}':d=1:x='iw/2-(iw/zoom/2)':"
          f"y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS}[bg];[bg][1:v]overlay=0:0[v];"
          f"[2:a]atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=in:d=0.4,afade=t=out:st={DUR - 0.8}:d=0.8,"
          f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['t']:.2f}", "-t", f"{DUR + 0.6:.2f}", "-i", str(clip_path(v["clip"])),
           "-i", str(png), "-ss", f"{mss:.1f}", "-i", mus, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
           "-t", f"{DUR}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    err = ""
    for att in range(3):
        r = subprocess.run(cmd, capture_output=True, text=True)
        err = r.stderr[-300:]
        if r.returncode == 0 and J.nframes(tmp) == NF:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    raise RuntimeError(f"{dest.name}: {err}")


def test() -> int:
    rows = plan()
    pick = [rows[0], rows[1], rows[3], rows[5]]
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"1838_t{v['k']}_{v['clip']}_{v['plat'].lower()}.mp4") for v in pick]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for _, d in jobs:
        ins += ["-ss", "4.5", "-i", str(d)]
        fl.append(f"[{len(fl)}:v]scale=270:480[x{len(fl)}]")
    n = len(fl)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n))
                    + f"hstack=inputs={n}", "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["side"])
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_1838_jj_todo.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-200:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("1838 June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
