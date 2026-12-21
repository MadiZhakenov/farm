#!/usr/bin/env python3
"""1980 Gains — повтор ТЗ UGC-текстволлов (TikTok @monicastylingg = ID 1667, формат 1645), но ВСЕ ролики ≤ 5 с.
250 TT + 250 YT.

Формула 1645/1667: селфи-реакция креатора (UGC hooks, 4 с) + «стена» текста ТЗ сверху (дословно), драма-музыка.
Что изменено (правило юзера 27.11: повтор → немного другой концепт):
  • длина 4,0–5,0 с (4 с клипа + короткий «туда-обратно» до 1 с);
  • текст — белый с тонкой чёрной обводкой (классический TikTok) вместо белого с тенью; блок прижат к верху рамки,
    может заходить на лоб/глаза (текстволлы на UGC — можно, юзер 23.11).
Звук: TT — «Oh No» (как 1645), YT — Pixabay без Content ID (драма/трейлер).

  python build_1980_gains.py --test
  python build_1980_gains.py --batch --tt 250 --yt 250 --jobs 10
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
SRC = ROOT / "downloads" / "gains_1645" / "src"
WORK = ROOT / "output" / "_work" / "1980"
LAY = WORK / "layers"
OUT_TEST = ROOT / "output" / "_work" / "marathon_1128" / "tests" / "1980"
FOLDER = {"TT": "1980_gains_TT_250", "YT": "1980_gains_YT_250"}
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
YT_TRACKS = [NOCID / f for f in ("drama_491632.mp3", "trailer_576568.mp3", "trailer_627555.mp3", "trailer_524357.mp3")]
TT_TRACK = ROOT / "downloads" / "gains_1645" / "music" / "oh_no_kreepa_6586947002464996102.mp3"
TT_SS = 12.4
X0, X1, TOP, BOT = 140, 940, 212, 1500
GIRLS = ("Taryn Hall", "ilianniaangel")
T = {   # ТЗ 1645/1667 дословно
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


@functools.lru_cache(maxsize=None)
def lines_of(text: str, px: int) -> tuple:
    font = R._load_font(px)
    out: list = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            c = (cur + " " + w).strip()
            if cur and A._line_width_mixed(c, font, px, 0) > (X1 - X0) - 16:
                out.append(cur)
                cur = w
            else:
                cur = c
        if cur:
            out.append(cur)
        out.append(None)
    return tuple(out[:-1])


def block_h(text: str, px: int) -> int:
    adv = round(px * 1.2)
    return sum(adv if s is not None else round(adv * 0.35) for s in lines_of(text, px))


def wall_png(k: int, px: int) -> tuple[Path, int, int]:
    """Белый текст с тонкой чёрной обводкой, блок от верха рамки; слой обрезан по содержимому."""
    LAY.mkdir(parents=True, exist_ok=True)
    png = LAY / f"w{k}_{px}.png"
    if png.exists() and png.with_suffix(".xy").exists():
        x, y = map(int, png.with_suffix(".xy").read_text().split())
        return png, x, y
    text = T[k]
    font, adv = R._load_font(px), round(px * 1.2)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sw = max(3, px // 13)
    y = TOP
    for ln in lines_of(text, px):
        if ln is None:
            y += round(adv * 0.35)
            continue
        lw = A._line_width_mixed(ln, font, px, 0)
        A._draw_line_mixed(img, d, int((W - lw) / 2), y, ln, font, px, 0)
        y += adv
    ring = img.getchannel("A").filter(ImageFilter.MaxFilter(2 * sw + 1))   # обводка: расширенная маска текста
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    stroke = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    stroke.putalpha(ring)
    out.alpha_composite(stroke)
    out.alpha_composite(img)
    img = out
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_suffix(f".{time.time_ns()}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    png.with_suffix(".xy").write_text(f"{x0} {y0}")
    try:
        tmp.replace(png)
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0


def fit_px(k: int) -> int:
    for px in range(56, 31, -2):
        if block_h(T[k], px) <= BOT - TOP - 40:
            return px
    return 32


def clips() -> list[str]:
    return sorted(p.name for p in SRC.glob("*.mp4"))


def variant(rng: random.Random, plat: str, k: int) -> dict:
    pool = [c for c in clips() if k <= 7 or c.startswith(GIRLS)]
    z = rng.choice([1.0, 1.04, 1.08, 1.12, 1.16])
    return dict(plat=plat, k=k, clip=rng.choice(pool), dur=round(rng.uniform(4.0, 5.0), 2), mirror=rng.random() < 0.5,
                z=z, xo=rng.choice([-0.8, -0.3, 0.3, 0.8]) if z > 1 else 0.0, s0=round(rng.uniform(0.0, 0.3), 2),
                bri=round(rng.uniform(-0.025, 0.025), 3), sat=round(rng.uniform(0.94, 1.06), 3),
                yt=rng.randrange(len(YT_TRACKS)), m_ss=round(rng.uniform(3, 30), 2))


def render(v: dict, dest: Path) -> None:
    png, tx, ty = wall_png(v["k"], fit_px(v["k"]))
    z = v["z"]
    cw, ch = round(W / z) // 2 * 2, round(H / z) // 2 * 2
    crop = (int((W - cw) / 2 * (1 + v["xo"])) // 2 * 2, (H - ch) // 2 // 2 * 2, cw, ch)
    dur = v["dur"]
    vf = f"[0:v]fps={FPS},setpts=PTS-STARTPTS{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']}:saturation={v['sat']}"
    back = dur - (4.0 - v["s0"])
    if back > 0.05:                                              # 4 с клипа + «туда-обратно» до 1 с
        vf += (f",trim=start={v['s0']:.3f}:end=4.0,setpts=PTS-STARTPTS,split[f][r];[r]reverse,trim=start_frame=1,"
               f"setpts=PTS-STARTPTS[rv];[f][rv]concat=n=2:v=1:a=0")
    else:
        vf += f",trim=start={v['s0']:.3f},setpts=PTS-STARTPTS"
    mus = TT_TRACK if v["plat"] == "TT" else YT_TRACKS[v["yt"]]
    ss = TT_SS if v["plat"] == "TT" else v["m_ss"]
    fc = (vf + f",trim=end_frame={round(dur * FPS)}[bg];[bg][1:v]overlay={tx}:{ty}[v];"
          f"[2:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={dur - 0.35:.3f}:d=0.35,"
          f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(SRC / v["clip"], crop=crop if z > 1.001 else None,
                                                                     resize=(W, H) if z > 1.001 else None),
                        "-i", str(png), "-ss", f"{ss:.3f}", "-i", str(mus), "-filter_complex", fc, "-map", "[v]",
                        "-map", "[a]", "-t", f"{dur:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
                        *G.CLEAN, str(tmp)], check=True, capture_output=True)
    tmp.replace(dest)


def rows_plan(tt: int, yt: int) -> list[dict]:
    rng = random.Random(1980)
    rows = []
    for plat, n in ((p, i) for p, c in (("TT", tt), ("YT", yt)) for i in range(c)):
        k = (n + (5 if plat == "YT" else 0)) % 16 + 1
        rows.append(dict(variant(rng, plat, k), n=n))
    return rows


def test() -> int:
    OUT_TEST.mkdir(parents=True, exist_ok=True)
    rng = random.Random(7)
    jobs = []
    for i, k in enumerate([1, 4, 6, 9, 13, 16]):
        v = variant(rng, "TT" if i % 2 == 0 else "YT", k)
        jobs.append((v, OUT_TEST / f"1980_t{k}_{v['plat'].lower()}_{v['dur']:.1f}s.mp4"))
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda a: render(*a), jobs))
    for _, d in jobs:
        print(d, flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress
    rows = rows_plan(tt, yt)
    for k in T:
        wall_png(k, fit_px(k))
    cl = Claims(WORK / "claims")
    prog = Progress("build_1980_gains.py")
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = ROOT / "output" / FOLDER[v["plat"]] / f"1980_gains_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-160:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        prog("1980 Gains: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--tt", type=int, default=250)
    ap.add_argument("--yt", type=int, default=250)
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
