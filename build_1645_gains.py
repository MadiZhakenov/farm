#!/usr/bin/env python3
"""1645 GAINS TRADE — текстовые стены на селфи-реакциях (UGC Hooks footage), 600 YT + 600 TT, папки по 200, ≤ 7 с.

ТЗ: один селфи-клип, без озвучки, весь текст на экране — крупный белый шрифт с тенью, безопасные зоны TikTok;
тексты 1–7 — любые креаторы, 8–16 — только девушки. Музыка «как будто что-то случилось / драма»:
YT — Pixabay без Content ID, TT — популярный звук.
Текст сверху (от y 210) до глаз: может заходить на волосы и лоб, глаза и рот открыты. Длинные тексты — клипам,
где лицо ниже (faces.json: output/_work/gains_1645/faces.py).

  python build_1645_gains.py --test        → output/_work/gains_1645/test (4.0 с и 7.0 с «туда-обратно»)
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS = 1080, 1920, 30
SRC = ROOT / "downloads" / "gains_1645" / "src"
WORK = ROOT / "output" / "_work" / "gains_1645"
FACES = json.loads((WORK / "faces.json").read_text(encoding="utf-8"))
MUS = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
X0, X1, TOP = 140, 940, 210
GIRLS = ("Taryn Hall", "ilianniaangel")

T = {
    1: "my friend asked why i keep checking my laptop lately. told her i've been trading on Gains. she said \"since when are you a trader??\" girl i'm literally still asking myself that 😭",
    2: "pov: you finally followed your trading plan on Gains instead of letting your emotions make every decision",
    3: "my friends think i'm talking to someone new because i'm always checking my laptop but it's literally just my Gains trades 😭",
    4: "told the group chat i started trading on Gains and everyone had jokes. now they're asking me what a stop loss is like i'm their personal finance professor 😭",
    5: "a few months ago i knew absolutely nothing about trading. now i'm learning to read charts, manage risk and actually stick to a plan on Gains. kinda proud of that ngl",
    6: "my roommate asked why i was smiling while paying rent.\nbecause for once i had the whole amount ready BEFORE the deadline.\ni've been working on my finances and trading on Gains lately.\nSHE SAID \"SO YOU'RE RICH NOW?\"\nGIRL I JUST PAID RENT ON TIME 😭",
    7: "my friend asked why i wasn't panicking about rent this month.\ntold her i'd finally built up enough savings to cover it early and i've been getting more serious about trading on Gains.\nshe immediately asked if i could cover HER rent too.\nHER RENT TOO????\nBABE I SAID I'M DOING BETTER NOT THAT I OWN THE BUILDING 😭",
    8: "my bf told me i needed a hobby because apparently i was \"too obsessed with him.\"\nso i started learning about trading on Gains.\nnow every time i open my laptop he asks why i'm not paying attention to him.\nsir YOU literally asked me to get a hobby.\npick a struggle 😭",
    9: "my manager said \"what you do outside work is none of my business.\"\nso i started spending my evenings learning charts and trading on Gains.\nyesterday she saw a trading chart on my personal laptop during lunch.\nsuddenly she had a whole speech about my \"priorities.\"\ngirl it's literally my lunch break 💀",
    10: "my bf said he wanted a \"chill girlfriend who doesn't need constant attention.\"\nso i started spending more time on my own hobbies.\ngym, reading, learning about trading on Gains.\nnow he's complaining that i have too many things going on.\napparently \"chill\" meant sitting around waiting for him to text 💀",
    11: "my best friend said she'd support whatever new hobby i picked up.\nstarted trading on Gains and told her i've been learning about the markets.\nshe said \"that's the most boring thing you've ever told me.\"\nyesterday she called me at 11pm asking what a candlestick chart is.\nsupport apparently comes with office hours 💀",
    12: "my roommate told me to stop asking about her personal life.\nfair enough.\nyesterday she walked into my room, saw me trading on Gains and immediately asked what i was doing.\nthen asked how long i've been doing it.\nthen asked me to explain the entire chart.\nprivacy is apparently a one-way street 😭",
    13: "i told my bf i had a $500 profit on one of my Gains trades and he immediately started talking about where WE should go for dinner.\nWE?????\nBABE YOU DIDN'T EVEN KNOW WHAT A STOP LOSS WAS YESTERDAY",
    14: "my bf spent MONTHS making fun of me for learning how to trade on Gains.\nyesterday i showed him my trading journal and he immediately asked if i could pay for our weekend trip.\nSIR?????\nYOU CALLED THIS MY \"LITTLE HOBBY\" TWO DAYS AGO 😭",
    15: "my ex spent our entire relationship telling me i needed to stop wasting time on \"random hobbies.\"\nso after we broke up i started learning how to trade on Gains.\nyesterday he saw my new setup on my story and texted \"so you're doing finance now?\"\nSIR????\nYOU COULDN'T EVEN SUPPORT MY $20 GYM MEMBERSHIP 😭",
    16: "spent the last year working, saving and getting more serious about my finances.\neven started trading on Gains as part of learning how markets work.\nfinally moved into an apartment i've wanted for MONTHS.\nmy ex saw my story and texted \"who paid for that?\"\nWHO PAID FOR THAT????\nME. I PAID FOR THAT. HELLO????",
}


@__import__("functools").lru_cache(maxsize=None)
def lines_of(text: str, px: int) -> list[str | None]:
    """Перенос по ширине безопасной зоны; строки ТЗ — абзацы (None — небольшой отступ)."""
    font = R._load_font(px)
    out: list[str | None] = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            c = (cur + " " + w).strip()
            if cur and A._line_width_mixed(c, font, px, 0) > (X1 - X0) - 8:
                out.append(cur)
                cur = w
            else:
                cur = c
        if cur:
            out.append(cur)
        out.append(None)
    return out[:-1]


@__import__("functools").lru_cache(maxsize=None)
def block_h(text: str, px: int) -> int:
    adv = round(px * 1.2)
    return sum(adv if s is not None else round(adv * 0.35) for s in lines_of(text, px))


@__import__("functools").lru_cache(maxsize=None)
def fit_px(text: str, room: int, hi: int = 58, lo: int = 32) -> int | None:
    for px in range(hi, lo - 1, -2):
        if block_h(text, px) <= room:
            return px
    return None


def wall_png(text: str, px: int, dest: Path) -> tuple[int, int]:
    """Белый текст без обводки + мягкая тень; → (x, y) слоя (обрезан по содержимому)."""
    font, adv = R._load_font(px), round(px * 1.2)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = TOP
    for ln in lines_of(text, px):
        if ln is None:
            y += round(adv * 0.35)
            continue
        lw = A._line_width_mixed(ln, font, px, 0)
        A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, font, px, 0)
        y += adv
    if bad := check_overlay(img):
        raise SystemExit(f"текст вне безопасной зоны: {bad}")
    img = add_shadow(img, blur=6, opacity=0.55, offset=(0, 3), grow=2, pad=0)
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    img.crop((x0, y0, bb[2], bb[3])).save(dest, compress_level=1)
    return x0, y0


def room_of(clip: str, z: float = 1.0) -> int:
    """Место под текст: от TOP до глаз − 60 (с учётом наезда z к центру кадра)."""
    eyes = (FACES[clip]["eyes"] - H / 2) * z + H / 2
    return int(eyes - 60 - TOP)


def render(clip: str, text: str, dest: Path, work: Path, music: Path, m_ss: float, dur: float, boomerang: bool,
           mirror: bool, z: float = 1.0, xo: float = 0.0, s0: float = 0.0, bri: float = 0.0, sat: float = 1.0,
           box: tuple | None = None, room: int | None = None) -> None:
    room = room if room is not None else room_of(clip, z)
    px = fit_px(text, room)
    if px is None:
        raise SystemExit(f"{clip}: текст не помещается над глазами ({room} px)")
    png = work / f"wall_{abs(hash((text, px))) % 10 ** 10}.png"
    if png.exists():
        im = Image.open(png)
        tx, ty = map(int, (png.with_suffix(".xy").read_text().split()))
    else:
        tx, ty = wall_png(text, px, png)
        png.with_suffix(".xy").write_text(f"{tx} {ty}")
    cw, ch = round(W / z) // 2 * 2, round(H / z) // 2 * 2
    cx = (W - cw) / 2 * (1 + xo)
    crop = (int(cx) // 2 * 2, (H - ch) // 2 // 2 * 2, cw, ch)
    if box is not None:                                   # план 3: окно отобрано на видеокарте (plan_gpu.py)
        crop = tuple(int(v) // 2 * 2 for v in box)
        z = W / crop[2]
    v = f"[0:v]fps={FPS},setpts=PTS-STARTPTS"
    if mirror:
        v += ",hflip"
    if abs(bri) > 1e-3 or abs(sat - 1) > 1e-3:
        v += f",eq=brightness={bri:.3f}:saturation={sat:.3f}"
    if boomerang:
        v += (f",trim=start={s0:.3f}:end=4.0,setpts=PTS-STARTPTS,split[f][r];[r]reverse,trim=start_frame=1,"
              f"setpts=PTS-STARTPTS[rv];[f][rv]concat=n=2:v=1:a=0")
    v += "[bg];[bg][1:v]overlay=" + f"{tx}:{ty}[v]"
    fc = (v + f";[2:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={dur - 0.35:.3f}:d=0.35,"
          f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(SRC / clip, crop=crop if z > 1.001 else None,
                                                                 resize=(W, H) if z > 1.001 else None),
                    "-i", str(png), "-ss", f"{m_ss:.3f}", "-i", str(music), "-filter_complex", fc,
                    "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}", "-r", str(FPS), *G.NVENC,
                    "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest)


# ---------------- партия: 600 YT + 600 TT, папки по 200 ----------------
N_EACH, PACK, DUR = 600, 200, 7.0
YT_TRACKS = ["drama_491632.mp3", "trailer_576568.mp3", "trailer_627555.mp3", "trailer_524357.mp3"]   # без Content ID
YT_LEN = {"drama_491632.mp3": 67.3, "trailer_576568.mp3": 115.1, "trailer_627555.mp3": 148.2, "trailer_524357.mp3": 38.2}
TT_TRACK = ROOT / "downloads" / "gains_1645" / "music" / "oh_no_kreepa_6586947002464996102.mp3"     # «Oh No», 16,6 млн видео
TT_SS = 12.4                                                                                       # начало припева
ZOOMS = [1.0, 1.04, 1.08, 1.12, 1.16]
XOS = [-0.8, -0.3, 0.3, 0.8]


def out_path(plat: str, j: int) -> Path:
    """j — номер внутри платформы 0…599 → папка p1..p3 по 200, файл 001…200."""
    p, i = j // PACK + 1, j % PACK + 1
    return ROOT / "output" / f"1645_gains_{plat}_{PACK}_p{p}" / f"1645_gains_{plat.lower()}_{i:03d}_1.mp4"


def plan(seed: int = 16450) -> list[dict]:
    """1200 роликов: текст по кругу (по 75 на текст), клип — из тех, где текст влезает над глазами (8–16 — девушки),
    у каждого клипа варианты кадра не повторяются (зеркало × наезд × сдвиг), пока не исчерпаны."""
    rng = random.Random(seed)
    clips = sorted(FACES)
    girls = [c for c in clips if c.startswith(GIRLS)]
    combos = [(m, z, xo) for m in (0, 1) for z in ZOOMS for xo in (XOS if z > 1 else [0.0])]
    used = {c: [] for c in clips} | {c + "#k": [] for c in clips}
    load = {c: 0 for c in clips}
    music_spans = {}
    rows = []
    for j in range(2 * N_EACH):
        k = j % 16 + 1
        pool = clips if k <= 7 else girls
        ok = []
        for c in pool:
            fits = [cb for cb in combos if fit_px(T[k], room_of(c, cb[1]))]
            if fits:
                ok.append((c, fits))
        ok.sort(key=lambda x: (load[x[0]], rng.random()))
        c, fits = ok[0]
        free = [cb for cb in fits if cb not in used[c]] or             [cb for cb in fits if (cb, k) not in used[c + "#k"]] or fits
        m, z, xo = rng.choice(free)
        used[c].append((m, z, xo))
        used[c + "#k"].append(((m, z, xo), k))
        load[c] += 1
        plat = "YT" if j % 2 == 0 else "TT"
        rows.append(dict(j=j, plat=plat, n=j // 2, k=k, clip=c, mirror=bool(m), z=z, xo=xo,
                         s0=round(rng.uniform(0.0, 0.4), 3), bri=round(rng.uniform(-0.025, 0.025), 3),
                         sat=round(rng.uniform(0.94, 1.06), 3),
                         track=YT_TRACKS[(j // 2) % len(YT_TRACKS)] if plat == "YT" else TT_TRACK.name,
                         m_ss=round(rng.uniform(3, YT_LEN[YT_TRACKS[(j // 2) % len(YT_TRACKS)]] - 8), 2) if plat == "YT"
                         else round(TT_SS + rng.uniform(-0.2, 0.3), 2)))
    return rows


def batch(jobs: int, reverse: bool) -> int:
    from concurrent.futures import ThreadPoolExecutor
    from core.farm_node import Claims, Progress
    p3 = WORK / "plan3.json"
    rows = list(json.loads(p3.read_text(encoding="utf-8")).values()) if p3.exists() else plan()
    cl = Claims(WORK / "claims" / ("b1200v3" if p3.exists() else "b1200"))
    prog = Progress("build_1645_gains.py")
    work = WORK / "layers"
    work.mkdir(parents=True, exist_ok=True)
    order = rows[::-1] if reverse else rows
    made = [0]

    def one(r):
        key = f"v{r['j']}"
        dest = out_path(r["plat"], r["n"])
        if dest.exists() or not cl.take(key):
            return
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            mus = MUS / r["track"] if r["plat"] == "YT" else TT_TRACK
            render(r["clip"], T[r["k"]], dest, work, mus, r["m_ss"], DUR, True, r["mirror"], r["z"], r["xo"],
                   r["s0"], r["bri"], r["sat"], box=(r["x0"], r["y0"], r["w"], r["h"]) if "x0" in r else None,
                   room=r.get("room"))
        except Exception as e:                                   # один сбой не останавливает партию
            cl.drop(key)
            print("ошибка", key, dest.name, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        prog("1645 GAINS: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        for _ in ex.map(one, order):
            pass
    prog.close()
    print("эта машина собрала", made[0], flush=True)
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.plan:
        rows = plan()
        (WORK / "plan.json").write_text(json.dumps(rows, indent=0), encoding="utf-8")
        from collections import Counter
        print("тексты", Counter(r["k"] for r in rows)); print("клипы", sorted(Counter(r["clip"] for r in rows).values()))
        print("повторов (клип,зеркало,наезд,сдвиг):", len(rows) - len({(r["clip"], r["mirror"], r["z"], r["xo"], r["k"]) for r in rows}))
        return 0
    if a.batch:
        return batch(a.jobs, a.reverse)
    if a.test:
        out = WORK / "test"
        out.mkdir(parents=True, exist_ok=True)
        mus = MUS / "drama_491632.mp3"
        tests = [("Edvard K hook (14).mp4", 1, False, False), ("cody_willis hook (9).mp4", 6, True, True),
                 ("Taryn Hall hook (69).mp4", 14, False, True), ("ilianniaangel hook (57).mp4", 9, True, False)]
        for i, (clip, k, boom, mir) in enumerate(tests, 1):
            dur = 7.0 if boom else 4.0
            dest = out / f"1645_gains_test_{i}_{'7s' if boom else '4s'}_text{k}.mp4"
            render(clip, T[k], dest, out, mus, 20.0 + 9 * i, dur, boom, mir)
            print(dest.name, "кадров с ошибкой:", len(G.bad_frames(dest)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
