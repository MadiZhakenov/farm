#!/usr/bin/env python3
"""POST-2190 Bandle — текстволлы на дуэте «Алекс + мама» (Dropbox ТЗ «Video 2 - Duo»), 1000 TT + 1000 YT + 50 IG × 12 с.

Формула — от одобренных текстволлов 2185 (build_2185_gains_walls.py):
  * 8 текстов ТЗ дословно (assert), переносы по смыслу: | — фразы можно склеить в строку, || — конец предложения
    (строки не склеиваем, тут же режем на 2 экрана), ^ — запасной перенос, только если фраза не влезает;
  * один кегль на все тексты в режиме/стиле: режим 1 — весь текст одним экраном, режим 2 — 2 экрана, смена на 6 с;
  * стиль «box» — TikTok classic (чёрный текст на белых плашках строк, как в 2125 Bandle), «line» — белый с чёрной
    обводкой (фон тут светлый: бежевая стена и окно — белый без обводки не читается);
  * фон «cuts» — 4 куска по 3 с из разных дублей, наезд через раз (зум ≤ 1.35); «take» — один дубль 12 с подряд.
Звук — ТЗ: «the song from the game is the sound»: первый слой (барабаны / барабаны + бас) настоящей песни из записи
раунда Bandle (downloads/2125/rounds, без Queen/MJ/Disney и мелодий видеоигр), громкость −14 LUFS по замеру куска.
Исходники: downloads/2190_bandle_src/proxy/B0*.mp4 (4K HLG → 1080×1920 tonemap hable npl=120, ключ кадр 1 с).
Уникализация не включена.

  python build_2190_bandle_walls.py --test                       → output/_work/2190/test (8 текстов, все стили/фоны)
  python build_2190_bandle_walls.py --batch --upto 250 --jobs 8  → output/2190_bandle_{TT,YT}_200_p1 + _50_p2
  python build_2190_bandle_walls.py --batch --upto 1000 --ig     → остаток TT/YT до 1000 + output/2190_bandle_IG_50
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple)
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, DUR = 1080, 1920, 30, 12.0
NF = int(round(DUR * FPS))                                     # 360
SEG = 90                                                       # «cuts»: 4 куска по 3 с
PAGE_T = 6.0
SRC = ROOT / "downloads" / "2190_bandle_src" / "proxy"
GAME = ROOT / "downloads" / "2125" / "proxy" / "game"
ROUNDS = ROOT / "downloads" / "2125" / "rounds"
WORK = ROOT / "output" / "_work" / "2190"
LAY = WORK / "layers"
Y0, Y1 = 210, 1530
TX0, TX1 = 150, 930                                            # ширина текста в рамке 9:16 (x 140–940)
ZMAX = 1.35
CLIPS = {"B01": 467, "B02": 682, "B03": 388, "B04": 454, "B05": 437, "B06": 519, "B07": 411}   # кадров в прокси
HEAD, TAIL = 20, 15                                            # начало/конец дубля (хлопок, рука к телефону) не берём
COUNTS = {"TT": 1000, "YT": 1000, "IG": 50}
UPTO = 1000

T = [
    "my boyfriend just started crying during our Bandle and i said “babe, we still have vocals left” because i thought he was upset we couldn’t get it 😭 then the bass came in and i realized it was the song he proposed to me to. he goes “i thought you’d get it on drums.” babe you put the song on AFTER i said yes. i was a little busy.",
    "my boyfriend goes “that’s our song” before i’ve even heard the bass on Bandle. i’m sitting here smiling because wow, he remembers. then he goes “yeah, you played it for forty minutes the night you helped me build my desk.” i thought he meant our first kiss. apparently the most romantic night of his life was when i held an ikea drawer level for him. what instrument did you get it on?",
    "my mom heard me playing Bandle and yelled the answer from the kitchen before i could even turn the volume up. i asked how she got it from the drums and she goes “your dad used to sing this to me when he wanted me to stop being mad at him.” my dad, from the other room, goes “did it work?” she goes “you’re still here, aren’t you?”",
    "my boyfriend swears he’s “never heard this song in his life.” then the bass comes in on Bandle and he starts singing the NEXT PART, word for word. i ask him why he lied and he goes “i didn’t know it was a real song. i thought you made it up when you feed the dog.” i need to know if anyone else got it on bass because apparently the dog and i have been covering it for years.",
    "we’re playing Bandle and my boyfriend goes “no hints, no cheating” like he’s about to defend a title. then the drums come in and our roommate yells “TURN IT UP, THAT’S MY SONG” from the bathroom. my boyfriend pauses the game and yells back “what’s your song?” roommate goes “nice try.” anyway there are now three grown adults in this apartment refusing to give each other a hint.",
    "my boyfriend just heard two seconds of today’s Bandle and went “oh no.” i thought he’d already played it. then the bass came in and i remembered this is the song he put on the first time he cooked for me. the smoke alarm went off halfway through and we ate toast outside. he goes “i remember the drums because they’re literally the only part i heard before the alarm.” did anyone else get it that fast or do you also have to burn dinner?",
    "my boyfriend and i are playing Bandle in bed and he gets the song before i do. i’m like okay, impressive, until he goes “you don’t recognize it?” and plays a voice note i sent him two years ago. it’s eleven seconds of me singing this exact song in a parking lot because i forgot what it was called. he saved it. anyway he got it on drums and i got it on myself 😭",
    "my boyfriend just took his headphones off because he said i was “giving away the answer with my face” during Bandle. i ask what face. he goes “you smiled before the bass, so i knew it was a song you liked before we met.” excuse me?? then he guesses it and i ask how he knows i liked it back then. “you put it on the playlist you sent me and named it ‘normal songs’ like i wasn’t gonna notice.” what instrument did you get it on?",
]

PH = [
    "my boyfriend ^ just started crying | during our Bandle | and i said | “babe, we still have ^ vocals left” | because i thought ^ he was upset | we couldn’t get it 😭 || then the bass came in | and i realized | it was the song ^ he proposed to me to. || he goes | “i thought you’d get it ^ on drums.” || babe you put the song on | AFTER i said yes. | i was a little busy.",
    "my boyfriend goes | “that’s our song” | before i’ve even heard ^ the bass on Bandle. || i’m sitting here smiling | because wow, | he remembers. || then he goes | “yeah, you played it | for forty minutes | the night you helped me ^ build my desk.” || i thought he meant ^ our first kiss. || apparently | the most romantic night ^ of his life | was when i held ^ an ikea drawer level ^ for him. || what instrument ^ did you get it on?",
    "my mom heard me ^ playing Bandle | and yelled the answer ^ from the kitchen | before i could even ^ turn the volume up. || i asked how she got it ^ from the drums | and she goes || “your dad used to ^ sing this to me | when he wanted me | to stop being ^ mad at him.” || my dad, | from the other room, | goes “did it work?” || she goes | “you’re still here, ^ aren’t you?”",
    "my boyfriend swears he’s | “never heard this song ^ in his life.” || then the bass comes in ^ on Bandle | and he starts singing ^ the NEXT PART, | word for word. || i ask him why he lied | and he goes || “i didn’t know ^ it was a real song. | i thought you made it up | when you feed the dog.” || i need to know | if anyone else ^ got it on bass | because apparently | the dog and i | have been covering it ^ for years.",
    "we’re playing Bandle | and my boyfriend goes | “no hints, no cheating” | like he’s about to ^ defend a title. || then the drums come in | and our roommate yells | “TURN IT UP, ^ THAT’S MY SONG” | from the bathroom. || my boyfriend ^ pauses the game | and yells back | “what’s your song?” || roommate goes | “nice try.” || anyway | there are now ^ three grown adults | in this apartment | refusing to give ^ each other ^ a hint.",
    "my boyfriend just heard ^ two seconds | of today’s Bandle | and went “oh no.” || i thought he’d ^ already played it. || then the bass came in | and i remembered | this is the song he put on | the first time ^ he cooked for me. || the smoke alarm went off ^ halfway through | and we ate toast outside. || he goes | “i remember the drums | because they’re literally ^ the only part i heard | before the alarm.” || did anyone else ^ get it that fast | or do you also have to ^ burn dinner?",
    "my boyfriend and i | are playing Bandle in bed | and he gets the song ^ before i do. || i’m like | okay, impressive, | until he goes | “you don’t recognize it?” | and plays a voice note | i sent him ^ two years ago. || it’s eleven seconds of me | singing this exact song ^ in a parking lot | because i forgot ^ what it was called. || he saved it. || anyway | he got it on drums | and i got it on myself 😭",
    "my boyfriend just took ^ his headphones off | because he said i was | “giving away the answer ^ with my face” | during Bandle. || i ask what face. || he goes | “you smiled ^ before the bass, | so i knew it was a song | you liked before we met.” || excuse me?? || then he guesses it | and i ask how he knows | i liked it back then. || “you put it on the playlist ^ you sent me | and named it ^ ‘normal songs’ | like i wasn’t ^ gonna notice.” || what instrument ^ did you get it on?",
]


def sentences(k: int) -> list[list[str]]:
    return [[p.strip() for p in s.split("|") if p.strip()] for s in PH[k].split("||")]


def words(ph: str) -> str:
    return " ".join(x.strip() for x in ph.split("^"))


for _k in range(len(T)):                                        # слова и знаки — ровно как в ТЗ
    assert " ".join(words(p) for s in sentences(_k) for p in s).split() == T[_k].split(), _k


# ---------------- текст ----------------
STY = {  # lh — высота строки в кеглях; padx/pady — поля плашки; maxw — ширина строки текста
    "box": dict(lh=1.30, padx=0.40, pady=0.17),
    "line": dict(lh=1.20, padx=0.0, pady=0.0),
}


@functools.lru_cache(maxsize=None)
def font(px: int):
    return R._load_font(px)


@functools.lru_cache(maxsize=None)
def line_w(line: str, px: int) -> float:
    return A._line_width_mixed(line, font(px), px, 0)


def maxw(style: str, px: int) -> float:
    return (TX1 - TX0) - 2 * round(px * STY[style]["padx"]) - (2 * stroke(px) if style == "line" else 0)


def stroke(px: int) -> int:
    return max(2, round(px * 0.05))                            # тонкая обводка: толстая слепляет буквы (тест 11.12)


def adv(style: str, px: int) -> int:
    return round(px * STY[style]["lh"])


@functools.lru_cache(maxsize=None)
def pack(k: int, px: int, style: str) -> tuple[tuple[str, ...], tuple[int, ...]] | None:
    lines, ends = [], []
    mw = maxw(style, px)
    for s in sentences(k):
        units = []
        for ph in s:
            units += [words(ph)] if line_w(words(ph), px) <= mw else [x.strip() for x in ph.split("^")]
        cur = ""
        for u in units:
            if line_w(u, px) > mw:
                return None
            cand = f"{cur} {u}" if cur else u
            if cur and line_w(cand, px) > mw:
                lines.append(cur)
                cur = u
            else:
                cur = cand
        lines.append(cur)
        ends.append(len(lines))
    return tuple(lines), tuple(ends)


def block_h(style: str, px: int, n: int) -> int:
    return n * adv(style, px) + 2 * round(px * STY[style]["pady"])


@functools.lru_cache(maxsize=None)
def pages(k: int, px: int, mode: int, style: str) -> tuple[tuple[str, ...], ...] | None:
    p = pack(k, px, style)
    if p is None:
        return None
    lines, ends = p
    if mode == 1:
        out = (lines,)
    else:
        cut = min(ends[:-1], key=lambda e: max(e, len(lines) - e))
        out = (lines[:cut], lines[cut:])
    if block_h(style, px, max(len(pg) for pg in out)) > (Y1 - Y0) - 40:
        return None
    return out


@functools.lru_cache(maxsize=None)
def px_of(mode: int, style: str) -> int:
    """Один кегль на все 8 текстов: самый крупный, при котором каждый влезает."""
    for px in range(76, 33, -1):
        if all(pages(k, px, mode, style) for k in range(len(T))):
            return px
    raise SystemExit(f"режим {mode} {style}: не влезает")


def cys(k: int, mode: int, style: str) -> tuple[int, ...]:
    px = px_of(mode, style)
    h = block_h(style, px, max(len(pg) for pg in pages(k, px, mode, style)))
    lo, hi = Y0 + h / 2 + 4, Y1 - h / 2 - 4
    if hi <= lo:
        return (int((Y0 + Y1) / 2),)
    return tuple(sorted({int(lo + (hi - lo) * f) for f in (0.35, 0.5, 0.65)}))


def draw_text(img: Image.Image, d: ImageDraw.ImageDraw, x: float, y_top: int, line: str, px: int, style: str) -> None:
    f = font(px)
    base = y_top + f.getmetrics()[0]
    cx = x
    e_px = A._emoji_px(px)
    sw = stroke(px) if style == "line" else 0
    for kind, chunk in A._tokenize_runs(line):
        if not chunk:
            continue
        if kind == "emoji":
            em = A._apple_emoji_rgba(chunk, e_px)
            if em is not None:
                img.alpha_composite(em, (int(round(cx)), int(round(base - e_px * 0.84))))
        elif style == "box":
            d.text((cx, base), chunk, font=f, anchor="ls", fill=(0, 0, 0, 255))
        else:
            d.text((cx, base), chunk, font=f, anchor="ls", fill=(255, 255, 255, 255), stroke_width=sw,
                   stroke_fill=(0, 0, 0, 255))
        cx += A._chunk_width(chunk, kind, f, px, 0)


def layer(k: int, mode: int, page: int, cy: int, style: str) -> tuple[Path, int, int]:
    LAY.mkdir(parents=True, exist_ok=True)
    px = px_of(mode, style)
    lines = pages(k, px, mode, style)[page]
    hid = hashlib.md5(("\n".join(lines) + f"|{style}|{px}|{cy}|{stroke(px)}|v2").encode()).hexdigest()[:12]
    png = LAY / f"L{k}_{style}_m{mode}p{page}_{hid}.png"
    xy = png.with_suffix(".xy")
    if png.exists() and xy.exists():
        x, y = map(int, xy.read_text().split())
        return png, x, y
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    a = adv(style, px)
    st = STY[style]
    y = int(cy - block_h(style, px, len(lines)) / 2) + round(px * st["pady"])
    rows = []
    for ln in lines:
        lw = line_w(ln, px)
        rows.append(((W - lw) / 2, y, ln, lw))
        y += a
    if style == "box":                                         # плашки строк сливаются в одну форму
        px_pad, py_pad, r = round(px * st["padx"]), round(px * st["pady"]), round(px * 0.42)
        for x0, ty, _, lw in rows:
            d.rounded_rectangle((round(x0 - px_pad), ty - py_pad, round(x0 + lw + px_pad), ty + a + py_pad), radius=r,
                                fill=(255, 255, 255, 255))
    for x0, ty, ln, _ in rows:
        draw_text(img, d, x0, ty + (round(px * 0.08) if style == "box" else 0), ln, px, style)
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    bb = img.getbbox()
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tmp = png.with_name(png.stem + f".{time.time_ns()}.png")
    img.crop((x0, y0, bb[2], bb[3])).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
        xy.write_text(f"{x0} {y0}")
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, x0, y0


# ---------------- звук: первый слой песни из раунда Bandle ----------------
@functools.lru_cache(maxsize=None)
def rounds() -> tuple[dict, ...]:
    out = []
    for f in sorted(ROUNDS.glob("*.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            if not r["banned"] and not r["clip"].startswith("games") and r["run"] >= DUR + 0.3 and r["song"]:
                out.append(dict(clip=r["clip"], t0=r["t0"], run=r["run"], song=r["song"], row1=r["row1"]))
    return tuple(out)


def afx() -> str:
    return f"atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.03,afade=t=out:st={DUR - 0.4:.3f}:d=0.4"


def loud(clip: str, ss: float) -> str:
    """Громкость в два прохода, как в 2185: барабаны пиковые — простое усиление + лимитер давало −17.5 LUFS (тест 11.12)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.3f}", "-i", str(GAME / f"{clip}.mp4"), "-vn",
                        "-af", f"{afx()},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
            f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def lufs_of(path: Path) -> float:
    o = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    return float(o[o.rindex("I:"):].split()[1])


def audio_wav(clip: str, ss: float, dest: Path) -> float:
    """Звук ролика заранее: loudnorm в два прохода, потом замер итога и поправка (+ лимитер). Барабаны пиковые:
    один loudnorm на 12 с давал −16.5…−16.8 (тест 11.12). Возвращает итоговую громкость."""
    a = dest.with_suffix(".a.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-i", str(GAME / f"{clip}.mp4"), "-vn",
                    "-af", f"{afx()},{loud(clip, ss)},aresample=44100", "-ac", "2", str(a)], check=True)
    for _ in range(2):
        d = -14.0 - lufs_of(a)
        if abs(d) <= 0.6:
            break
        b = dest.with_suffix(".b.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a), "-af",
                        f"volume={d:.2f}dB,alimiter=limit=0.84:attack=3:release=60:level=false", str(b)], check=True)
        b.replace(a)
    a.replace(dest)
    return lufs_of(dest)


# ---------------- план ----------------
def rand_box(rng: random.Random, z: float) -> dict:
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-0.08, 0.08) * W
    cy = H / 2 + rng.uniform(-0.05, 0.07) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


def variant(rng: random.Random, plat: str, n: int, k: int, mode: int, style: str, bg: str, use: dict) -> dict:
    if bg == "take":
        ok = [c for c, nf in CLIPS.items() if nf - HEAD - TAIL >= NF]
        c = min(ok, key=lambda q: use.get(q, 0) + rng.random() * 1.5)
        use[c] = use.get(c, 0) + 1
        segs = [dict(clip=c, f0=rng.randint(HEAD, CLIPS[c] - TAIL - NF), nf=NF, **rand_box(rng, rng.uniform(1.0, 1.2)))]
    else:
        cs = sorted(CLIPS, key=lambda q: use.get(q, 0) + rng.random() * 1.5)[:4]
        rng.shuffle(cs)
        for c in cs:
            use[c] = use.get(c, 0) + 1
        za = rng.uniform(1.0, 1.12)
        zb = min(ZMAX, za + rng.uniform(0.12, 0.2))
        if rng.random() < 0.5:
            za, zb = zb, za
        segs = [dict(clip=c, f0=rng.randint(HEAD, CLIPS[c] - TAIL - SEG), nf=SEG, **rand_box(rng, za if i % 2 == 0 else zb))
                for i, c in enumerate(cs)]
    rr = rounds()
    r = rr[rng.randrange(len(rr))]
    ss = round(r["t0"] + rng.uniform(0.0, min(2.0, r["run"] - DUR - 0.3)), 2)
    v = dict(plat=plat, n=n, k=k, mode=mode, style=style, bg=bg, segs=segs, mirror=False,                       # зеркало выдаёт надпись «I'M A» на футболке мамы
             bri=round(rng.uniform(-0.06, -0.02), 3), cy=rng.choice(cys(k, mode, style)), song=r["song"],
             gclip=r["clip"], ss=ss)
    assert all(s["z"] <= ZMAX + 1e-6 for s in segs)
    return v


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    px = px_of(v["mode"], v["style"])
    n_pg = len(pages(v["k"], px, v["mode"], v["style"]))
    lays = [layer(v["k"], v["mode"], i, v["cy"], v["style"]) for i in range(n_pg)]
    ins, fc = [], []
    for i, s in enumerate(v["segs"]):
        crop = (s["x0"], s["y0"], s["w"], s["h"]) if s["z"] > 1.001 else None
        sk = max(0, s["f0"] - FPS)                             # перемотка на 1 с раньше (ключевые кадры прокси — каждую 1 с)
        ins += ["-ss", f"{sk / FPS:.4f}", *G.gpu_input(SRC / f"{s['clip']}.mp4", crop=crop, resize=(W, H) if crop else None)]
        off = s["f0"] - sk
        fc.append(f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,trim=start_frame={off}:end_frame={off + s['nf']},setpts=PTS-STARTPTS"
                  f"{',hflip' if v['mirror'] else ''},eq=brightness={v['bri']:.3f},format=yuv420p[s{i}]")
    n = len(v["segs"])
    fc.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,trim=end_frame={NF},setpts=PTS-STARTPTS[bg]")
    cur = "bg"
    for j, (png, tx, ty) in enumerate(lays):
        ins += ["-i", str(png)]
        en = "" if n_pg == 1 else (f":enable='lt(t,{PAGE_T - 0.01:.2f})'" if j == 0 else f":enable='gte(t,{PAGE_T - 0.01:.2f})'")
        out = "v" if j == n_pg - 1 else f"o{j}"
        fc.append(f"[{cur}][{n + j}:v]overlay={tx}:{ty}{en}[{out}]")
        cur = out
    fc.append(f"[{n + n_pg}:a]anull[a]")
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    wav = tmp.with_suffix(".wav")
    lu = audio_wav(v["gclip"], v["ss"], wav)
    if not -15.5 <= lu <= -12.5:
        wav.unlink(missing_ok=True)
        raise RuntimeError(f"громкость {lu:.1f} LUFS")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(wav),
                    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
                    *[("p2" if x == "p5" else x) for x in G.NVENC], "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)],
                   check=True, timeout=300)
    wav.unlink(missing_ok=True)
    bad = G.bad_frames(tmp)
    if bad:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def plan() -> list[dict]:
    """Тексты по кругу; режим 1/2 через один; стиль и фон — из STYLE_MIX/BG_MIX (решение по тестам)."""
    rows = []
    for plat in ("TT", "YT", "IG"):
        rng = random.Random({"TT": 21901, "YT": 21902, "IG": 21903}[plat])
        use: dict = {}
        for i in range(COUNTS[plat]):
            rows.append(variant(rng, plat, i, i % len(T), MODE_MIX[(i // len(T)) % len(MODE_MIX)], STYLE_MIX[i % len(STYLE_MIX)],
                                BG_MIX[(i // 2) % len(BG_MIX)], use))
    return rows


STYLE_MIX = ["line"]          # юзер 11.12: «чисто b» — белый с тонкой обводкой
MODE_MIX = [1]                # «размер текста как в t3_line_1ekr» — весь текст одним экраном, 53 px
BG_MIX = ["cuts", "take"]


def out_path(v: dict) -> Path:
    if v["plat"] == "IG":
        return ROOT / "output" / "2190_bandle_IG_50" / f"2190_bandle_ig_{v['n'] + 1:03d}_1.mp4"
    i = v["n"] // 200 + 1
    size = min(200, min(UPTO, COUNTS[v["plat"]]) - (i - 1) * 200)
    return ROOT / "output" / f"2190_bandle_{v['plat']}_{size}_p{i}" / f"2190_bandle_{v['plat'].lower()}_{v['n'] + 1:04d}_1.mp4"


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    for st in STY:
        for md in (1, 2):
            px = px_of(md, st)
            print(f"{st} режим {md}: {px} px, строк", [[len(pg) for pg in pages(k, px, md, st)] for k in range(len(T))],
                  flush=True)
    grid = [(1, "box", "cuts", "TT"), (2, "line", "take", "YT"), (1, "line", "cuts", "IG"), (2, "box", "take", "TT"),
            (1, "box", "take", "YT"), (2, "line", "cuts", "TT"), (1, "line", "take", "YT"), (2, "box", "cuts", "TT")]
    rng = random.Random(2190)
    use: dict = {}
    rows = [variant(rng, plat, k, k, md, st, bg, use) for k, (md, st, bg, plat) in enumerate(grid)]

    def one(v):
        dest = out / f"2190_t{v['k'] + 1}_{v['style']}_{v['mode']}ekr_{v['bg']}_{v['plat'].lower()}.mp4"
        render(v, dest)
        return dest, v
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        for d, v in ex.map(one, rows):
            print(d.name, "|", v["song"], v["gclip"], v["ss"], flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool, ig: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = [v for v in plan() if (v["plat"] == "IG" and ig) or (v["plat"] != "IG" and v["n"] < UPTO)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_2190_bandle_walls.py")
    for v in rows[:64]:                                        # слои заранее (заодно проверка безопасной зоны)
        for i in range(len(pages(v["k"], px_of(v["mode"], v["style"]), v["mode"], v["style"]))):
            layer(v["k"], v["mode"], i, v["cy"], v["style"])
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(3):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
                v = variant(rng, v["plat"], v["n"], v["k"], v["mode"], v["style"], v["bg"], {})
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2190 Bandle текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--upto", type=int, default=1000, help="первые N на площадку TT/YT (остальное — потом)")
    ap.add_argument("--ig", action="store_true", help="вместе с TT/YT собрать и 50 IG")
    a = ap.parse_args()
    global UPTO
    UPTO = a.upto
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse, a.ig)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
