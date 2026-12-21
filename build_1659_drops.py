#!/usr/bin/env python3
"""
1659 Drops — «whimsical websites to train your ear», TikTok Photo Mode: 5 слайдов (обложка + 4 сайта), тексты ТЗ дословно.
Оформление — реф @cowsites.net 7689935219767495958 (downloads/drops_ear/ref): светлая бумага, чёрный рукописный шрифт,
на слайдах 2–5 один шаблон: домен сверху → крупный скрин по центру → короткий текст снизу. Обложка — заголовок в две
строки + музыкальные вырезки по углам. Drops — третий слайд, в том же стиле.
Скрины: musicmap — крупные участки карты (capture_1659_sites.py), Drops — кадры геймплея из видео клиента (Dropbox),
whosampled — страница трека с блоком «Contains samples of», samplette — трек + панель Filters.

Карусели 3:4 1080×1440 (3 папки × 200), видео 9:16 из тех же слайдов: TT 200 (звук 1391, смены из тюнера 1582) +
YT 200 (потом музыка без Content ID — output/_work/yt_music_fix_1119/swap_audio2.py).
Уникальность: у каждого слайда свой скрин × своё окно (наезд/сдвиг) × место блока × бумага; приёмка — ни один слайд не
ближе --thr бит (dHash 16×16 + зеркало) к слайдам принятых.

  python build_1659_drops.py --test                      # 3 карусели + 2 видео → output/_work/1659/test
  python build_1659_drops.py --part car -n 600           # → output/drops_1659_carousel_200_p1..p3
  python build_1659_drops.py --part tt -n 200            # → output/drops_1659_TT_200
  python build_1659_drops.py --part yt -n 200            # → output/drops_1659_YT_200 (звук потом меняется)
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core.safe_zones import check_box, text_rect  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402
import core.gpu_ffmpeg  # noqa: E402,F401  — на ноутбуке переводит NVENC → Quick Sync (core/hw.py)

ID = "1659"
FONT = Path("C:/Windows/Fonts/Inkfree.ttf")                       # рукописный маркер, как у рефа
INK = (26, 25, 24)
SH_OLD = ROOT / "downloads" / "drops_ear" / "shots"
SH = ROOT / "downloads" / "drops_1659" / "shots"
GAME = ROOT / "output" / "_work" / "1659"
OBJ = ROOT / "downloads" / "drops_inspire" / "objects"           # вырезки: кассета, гитары, наушники, микрофон…
WORK = ROOT / "output" / "_work" / "1659"
TIMING = ROOT / "downloads" / "drops_ear" / "_start.json"        # смены, подобранные юзером в тюнере (1582)
MUSIC_TT = ROOT / "downloads" / "1391" / "music" / "sound.mp3"
FPS = 30

COVER = ("whimsical websites", "to train your ear")              # ТЗ: «крупно в две строки»
SITES = [  # ключ, домен, текст ТЗ дословно (строки по смыслу)
    ("musicmap", "musicmap.info", ["Follow the rabbit hole", "of where your", "favorite genres came from."]),
    ("drops", "drops.game", ["Turn a song you made into a game.", "Send your friends a link",
                             "and they can play it", "in their browser."]),
    ("whosampled", "whosampled.com", ["Find out where that one sample", "you keep replaying came from."]),
    ("samplette", "samplette.io", ["Hit shuffle and dig up", "a random track.", "Filter by genre, tempo, or key."]),
]
ZMAX = {"musicmap": 1.35, "drops": 1.25, "whosampled": 1.04, "samplette": 1.05}
ASPECT = {"samplette": 1.6, "whosampled": 1.65}                                     # трек во всю ширину + панель фильтров справа
PANEL = (560, 56, 1560, 1224)                                     # панель Filters на samplette_*f.png


# ---------------- библиотеки ----------------
def libs() -> dict:
    """Скрины по сайтам: (файл, рабочая область x0,y0,x1,y1 в px)."""
    out: dict = {}
    mm = sorted(SH.glob("musicmap_*.png"))
    out["musicmap"] = [(str(f), (0, 0, 2364, 1800)) for f in mm]                    # справа полоса прокрутки
    ok = json.loads((GAME / "frames_ok.json").read_text(encoding="utf-8"))
    per: dict = {}
    for r in ok:                                                                    # не больше 12 кадров с ролика
        per.setdefault(r["f"].split("_")[0], []).append(r["f"])
    games = []
    for k, fs in per.items():
        fs.sort()
        step = max(1, len(fs) // 12)
        games += fs[::step][:12]
    out["drops"] = [(str(GAME / "frames_raw" / f), (0, 95, 1438, 1060)) for f in sorted(games)]
    who = sorted(SH.glob("whosampled_*b.png"))
    out["whosampled"] = [(str(f), (20, 300, 1700, 1320)) for f in who]         # название трека + «Contains samples of»
    out["samplette"] = [(str(f), (80, 100, 2010, 980)) for f in sorted(SH.glob("samplette_*a.png"))]
    out["panel"] = [str(f) for f in sorted(SH.glob("samplette_*f.png"))]
    out["objs"] = [str(f) for f in sorted(OBJ.glob("*.png"))]
    return out


@lru_cache(maxsize=64)
def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), px)


@lru_cache(maxsize=8)
def objs_img(path: str) -> Image.Image:
    o = Image.open(path).convert("RGBA")
    bb = o.getbbox()
    return o.crop(bb) if bb else o


@lru_cache(maxsize=40)
def shot_img(path: str) -> Image.Image:
    return Image.open(path).convert("RGB")


# ---------------- бумага и текст ----------------
PAPERS = WORK / "papers"                                          # 16 больших листов бумаги, из них — случайный кусок


def make_papers(n: int = 16) -> None:
    PAPERS.mkdir(parents=True, exist_ok=True)
    for k in range(n):
        f = PAPERS / f"paper_{k:02d}.png"
        if not f.exists():
            _paper(1500, 2400, random.Random(16590 + k)).convert("RGB").save(f, compress_level=1)


@lru_cache(maxsize=16)
def paper_src(k: int) -> np.ndarray:
    return np.asarray(Image.open(PAPERS / f"paper_{k:02d}.png").convert("RGB"), np.int16)


def paper(W: int, H: int, rng: random.Random) -> Image.Image:
    """Кусок готового листа: свой лист, сдвиг, отражение и лёгкий тон на каждый слайд (быстро: ~10 мс)."""
    a = paper_src(rng.randrange(16))
    y0, x0 = rng.randint(0, a.shape[0] - H), rng.randint(0, a.shape[1] - W)
    c = a[y0:y0 + H, x0:x0 + W]
    if rng.random() < 0.5:
        c = c[:, ::-1]
    if rng.random() < 0.5:
        c = c[::-1]
    tone = np.array([rng.randint(-3, 3) for _ in range(3)], np.int16)
    return Image.fromarray(np.clip(c + tone, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


def _paper(W: int, H: int, rng: random.Random) -> Image.Image:
    """Светлая бумага как у рефа: тёплый серо-белый, горизонтальные волокна, мелкое зерно, мягкие пятна."""
    r = np.random.default_rng(rng.randrange(1 << 30))
    base = np.array([243.0, 241.0, 236.0]) + r.uniform(-3, 3, 3)
    fib = Image.fromarray(r.normal(0, 1, (H // 3 + 1, W // 18 + 1)).astype(np.float32), "F")
    fib = np.asarray(fib.resize((W, H), Image.Resampling.BILINEAR), np.float32)
    grain = r.normal(0, 1, (H, W)).astype(np.float32)
    mot = Image.fromarray(r.normal(0, 1, (H // 90 + 2, W // 90 + 2)).astype(np.float32), "F")
    mot = np.asarray(mot.resize((W, H), Image.Resampling.BICUBIC), np.float32)
    lum = fib * 2.6 + grain * 1.8 + mot * 2.2
    a = np.clip(base[None, None, :] + lum[..., None], 0, 255).astype(np.uint8)
    return Image.fromarray(a, "RGB").filter(ImageFilter.GaussianBlur(0.45)).convert("RGBA")


def line_img(s: str, px: int, rng: random.Random, bold: int = 0, track: float = 0.05) -> Image.Image:
    """Строка рукописным шрифтом с разрядкой и лёгким «дрожанием» букв по высоте (как от руки)."""
    f = font(px)
    asc, desc = f.getmetrics()
    w = int(sum(f.getlength(c) for c in s) + track * px * (len(s) - 1)) + 2 * bold + 12
    im = Image.new("RGBA", (w, asc + desc + 2 * bold + 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 6 + bold
    for c in s:
        d.text((x, 6 + bold + rng.uniform(-px * 0.02, px * 0.02)), c, font=f, fill=INK + (255,),
               stroke_width=bold, stroke_fill=INK + (255,))
        x += f.getlength(c) + track * px
    bb = im.getbbox()
    return im.crop((bb[0], 0, bb[2], im.height)) if bb else im


def block(lines: list[str], px: int, maxw: int, rng: random.Random, bold: int = 0, lead: float = 1.42,
          minpx: int = 26, track: float = 0.05) -> tuple[Image.Image, int]:
    """Строки по центру; кегль уменьшается, пока самая длинная влезает в maxw."""
    while True:
        ims = [line_img(s, px, rng, bold, track) for s in lines]
        if max(i.width for i in ims) <= maxw or px <= minpx:
            break
        px -= 2
    lh = int(px * lead)
    h = lh * (len(ims) - 1) + ims[-1].height
    w = max(i.width for i in ims)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for k, i in enumerate(ims):
        out.alpha_composite(i, ((w - i.width) // 2 + rng.randint(-4, 4) if len(ims) > 1 else 0, k * lh))
    return out, px


def ink_boxes(im: Image.Image, x: int, y: int) -> tuple[int, int, int, int]:
    bb = im.getbbox() or (0, 0, im.width, im.height)
    return x + bb[0], y + bb[1], x + bb[2], y + bb[3]


# ---------------- скрины ----------------
def window(rect: tuple, aspect: float, z: float, fx: float, fy: float) -> tuple[int, int, int, int]:
    """Окно с пропорцией aspect внутри rect: наезд z ≥ 1, положение fx, fy ∈ [0, 1]."""
    x0, y0, x1, y1 = rect
    rw, rh = x1 - x0, y1 - y0
    if rw / rh > aspect:
        wh, ww = rh, rh * aspect
    else:
        ww, wh = rw, rw / aspect
    ww, wh = ww / z, wh / z
    ox, oy = x0 + (rw - ww) * fx, y0 + (rh - wh) * fy
    return int(ox), int(oy), int(ox + ww), int(oy + wh)


def rounded(im: Image.Image, r: int) -> Image.Image:
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), r, fill=255)
    im = im.convert("RGBA")
    im.putalpha(m)
    return im


def shot_block(key: str, sh: dict, bw: int, bh: int, rng: random.Random) -> Image.Image:
    """Скрин сайта в размер bw×bh (тонкая серая рамка как у рефа); у samplette — поверх панель Filters."""
    src = shot_img(sh["file"])
    win = window(tuple(sh["rect"]), bw / bh, sh["z"], sh["fx"], sh["fy"])
    im = src.crop(win).resize((bw, bh), Image.Resampling.LANCZOS)
    if key == "samplette":
        p = shot_img(sh["panel"]).crop(PANEL)
        ph = int(bh * sh["ph"])
        p = rounded(p.resize((int(p.width * ph / p.height), ph), Image.Resampling.LANCZOS), int(ph * 0.025))
        s = add_shadow(p, blur=14, opacity=0.3, offset=(0, 8), grow=1, pad=30)
        base = im.convert("RGBA")
        px_ = int(bw - p.width - bw * sh["px"])
        py_ = int(bh * sh["py"])
        base.alpha_composite(s, (px_ - 30, py_ - 30))
        im = base.convert("RGB")
    out = Image.new("RGB", (bw + 4, bh + 4), (178, 176, 172))
    out.paste(im, (2, 2))
    return out.convert("RGBA")


# ---------------- слайды ----------------
def site_slide(k: int, job: dict, W: int, H: int, rng: random.Random) -> tuple[Image.Image, list]:
    key, domain, lines = SITES[k]
    video = H > W * 1.5
    im = paper(W, H, rng)
    zx0, zy0, zx1, zy1 = text_rect(W, H)
    zw = zx1 - zx0 - 16
    dom, _ = block([domain], 86 if not video else 92, zw, rng, bold=2)
    cap, _ = block(lines, 44 if not video else 50, zw, rng, bold=1)
    g1, g2 = rng.randint(34, 50), rng.randint(32, 46)
    bw = rng.randint(790, 860) if not video else rng.randint(840, 900)
    aspect = ASPECT.get(key, 4 / 3 if not video else 5 / 4)
    room = (zy1 - zy0 - 12) - dom.height - cap.height - g1 - g2
    bh = min(int(bw / aspect), room)
    bw = int(bh * aspect)
    sb = shot_block(key, job["shots"][k], bw, bh, rng)
    total = dom.height + g1 + sb.height + g2 + cap.height
    top = zy0 + 6 + int((zy1 - zy0 - 12 - total) * rng.uniform(0.2, 0.75))
    cx = W // 2 + rng.randint(-10, 10)
    dx = cx - dom.width // 2 + rng.randint(-14, 14)
    sx = max(24, min(W - 24 - sb.width, cx - sb.width // 2 + rng.randint(-18, 18)))
    kx = cx - cap.width // 2 + rng.randint(-14, 14)
    cb = cap.getbbox()
    kx = max(zx0 + 2 - cb[0], min(zx1 - 2 - cb[2], kx))                # подпись строго в безопасной рамке
    db = dom.getbbox()
    dx = max(zx0 + 2 - db[0], min(zx1 - 2 - db[2], dx))
    y = top
    im.alpha_composite(dom, (dx, y))
    boxes = [ink_boxes(dom, dx, y)]
    y += dom.height + g1
    im.alpha_composite(sb, (sx, y))
    y += sb.height + g2
    im.alpha_composite(cap, (kx, y))
    boxes.append(ink_boxes(cap, kx, y))
    return im.convert("RGB"), boxes


def cover_slide(job: dict, W: int, H: int, rng: random.Random) -> tuple[Image.Image, list]:
    video = H > W * 1.5
    im = paper(W, H, rng)
    zx0, zy0, zx1, zy1 = text_rect(W, H)
    t, _ = block(list(COVER), 120 if not video else 128, zx1 - zx0 - 8, rng, bold=3, lead=1.3, track=0.0)
    cy = (zy0 + zy1) // 2 + rng.randint(-50, 40)
    bb = t.getbbox()
    tx = W // 2 - t.width // 2 + rng.randint(-10, 10)
    tx = max(zx0 + 2 - bb[0], min(zx1 - 2 - bb[2], tx))                 # надпись строго в безопасной рамке
    ty = cy - t.height // 2
    tb = ink_boxes(t, tx, ty)
    # вырезки по углам (как у рефа): сверху над надписью, снизу под ней; не заходят на текст
    side = (290, 390) if not video else (330, 430)
    slots = ["tl", "tr", "bl", "br"]
    rng.shuffle(slots)
    for pos, f in zip(slots, job["objs"]):
        o = objs_img(f)
        s = rng.randint(*side) / max(o.size)
        o = o.resize((max(1, round(o.width * s)), max(1, round(o.height * s))), Image.Resampling.LANCZOS)
        o = o.rotate(rng.uniform(-13, 13), Image.Resampling.BICUBIC, expand=True)
        if pos[0] == "t":
            lo, hi = (40 if not video else 120), tb[1] - 40 - o.height
        else:
            lo, hi = tb[3] + 40, H - o.height - (40 if not video else 200)
        y = rng.randint(lo, max(lo, hi)) if hi >= lo else (lo if pos[0] == "b" else max(10, hi))
        x = rng.randint(24, 140) if pos[1] == "l" else W - o.width - rng.randint(24, 140)
        sh = add_shadow(o, blur=10, opacity=0.25, offset=(0, 7), grow=1, pad=30)
        im.alpha_composite(sh, (x - 30, y - 30))
    im.alpha_composite(t, (tx, ty))
    return im.convert("RGB"), [tb]


def slide_hash(im: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """Отпечаток как у check_uniq_allframes: весь кадр → 17×16 серых, dHash 256 бит, и зеркальный."""
    a = np.asarray(im.convert("L").resize((17, 16), Image.Resampling.BOX), np.int16)
    h = (a[:, 1:] > a[:, :-1]).reshape(-1)
    m = (a[:, ::-1][:, 1:] > a[:, ::-1][:, :-1]).reshape(-1)
    return h, m


def render(job: dict, video: bool, cand: str) -> tuple:
    try:
        return _render(job, video, cand)
    except Exception as e:                                              # брак — в главный процесс, там замена
        return job, None, str(e)


def _render(job: dict, video: bool, cand: str) -> tuple:
    W, H = (1080, 1920) if video else (1080, 1440)
    r = random.Random(job["seed"])
    slides = [cover_slide(job, W, H, r)] + [site_slide(k, job, W, H, r) for k in range(len(SITES))]
    for k, (_im, boxes) in enumerate(slides, 1):
        for b in boxes:
            if bad := check_box(W, H, b):
                raise RuntimeError(f"{job['i']} слайд {k}: текст вне безопасной зоны {b} — {bad}")
    paths, hs = [], []
    for k, (im, _) in enumerate(slides, 1):
        f = Path(cand) / f"{job['i']:04d}_{job['seed']}_{k}.{'png' if video else 'jpg'}"
        if video:
            im.save(f, compress_level=1)
        else:
            im.save(f, quality=94)
        paths.append(str(f))
        hs.append(slide_hash(im))
    return job, paths, hs


# ---------------- план ----------------
def new_job(i: int, L: dict, rng: random.Random) -> dict:
    shots = []
    for key, *_ in SITES:
        f, rect = rng.choice(L[key])
        sh = dict(file=f, rect=rect, z=rng.uniform(1.0, ZMAX[key]), fx=rng.random(), fy=rng.random())
        if key == "drops":                                 # персонаж внизу по центру игрового поля
            sh["fx"], sh["fy"] = rng.uniform(0.3, 0.7), rng.uniform(0.45, 1.0)
        if key == "samplette":                             # трек (видео + название) слева, панель фильтров справа
            sh.update(panel=rng.choice(L["panel"]),        # поверх серых заглушек правой колонки, название трека видно
                      ph=rng.uniform(0.6, 0.68), px=rng.uniform(0.02, 0.05), py=rng.uniform(0.27, 0.31))
        shots.append(sh)
    return dict(i=i, seed=rng.randrange(10 ** 9), shots=shots, objs=rng.sample(L["objs"], 4))


def timing() -> tuple[float, list[float], float]:
    st = json.loads(TIMING.read_text(encoding="utf-8"))
    cuts = [0.0] + [t - st["start"] for t in st["cuts"]]
    return st["start"], [round(t * FPS) / FPS for t in cuts], round((st["end"] - st["start"]) * FPS) / FPS


def music(a0: float, end: float) -> Path:
    out = WORK / f"music_tt_{a0:.3f}_{end:.3f}.wav"
    if not out.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a0:.3f}", "-i", str(MUSIC_TT), "-t", f"{end:.3f}",
                        "-af", f"afade=t=out:st={end - 0.25:.3f}:d=0.25,loudnorm=I=-14:TP=-1.5:LRA=11",
                        "-ar", "44100", "-ac", "2", str(out)], check=True)
    return out


def encode(paths: list[str], dest: str) -> str:
    a0, cuts, end = timing()
    wav = music(a0, end)
    lst = Path(dest).with_suffix(".txt")
    durs = [b - a for a, b in zip(cuts, cuts[1:] + [end])]
    lines = []
    for f, d in zip(paths, durs):
        lines += [f"file '{Path(f).as_posix()}'", f"duration {d:.4f}"]
    lines.append(f"file '{Path(paths[-1]).as_posix()}'")
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    part = Path(dest).with_suffix(".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav),
                    "-vf", f"fps={FPS},format=yuv420p", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr",
                    "-cq", "24", "-b:v", "0", "-maxrate", "8M", "-bufsize", "16M", "-profile:v", "high",
                    "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-t", f"{end:.3f}",
                    "-bsf:v", "filter_units=remove_types=6", "-map_metadata", "-1", "-fflags", "+bitexact",
                    "-flags:v", "+bitexact", "-flags:a", "+bitexact", "-metadata:s:v:0", "encoder=",
                    "-metadata:s:v:0", "handler_name=", "-metadata:s:a:0", "handler_name=",
                    "-movflags", "+faststart", str(part)], check=True)
    part.replace(dest)
    lst.unlink()
    for p in paths:
        Path(p).unlink(missing_ok=True)
    return Path(dest).name


def out_path(part: str, i: int, test: bool) -> list[Path] | Path:
    if test:
        d = WORK / "test"
        return [d / f"{part}_{i}_{k}.jpg" for k in range(1, 6)] if part == "car" else d / f"drops_1659_{part}_{i:03d}_{ID}.mp4"
    if part == "car":
        p, n = (i - 1) // 200 + 1, (i - 1) % 200 + 1
        d = ROOT / "output" / f"drops_{ID}_carousel_200_p{p}"
        return [d / f"sort_{k}_{n}_{ID}.jpg" for k in range(1, 6)]
    return ROOT / "output" / f"drops_{ID}_{part.upper()}_200" / f"drops_{ID}_{part}_{i:03d}_{ID}.mp4"


def progress(stage: str, done: int, total: int) -> None:
    import os
    d = ROOT / "output" / "_work" / "_qa_progress"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{os.getpid()}.json").write_text(json.dumps(dict(name=f"1659 drops {stage}", stage=stage, done=done,
                                                           total=total)), encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=["car", "tt", "yt"], default="car")
    ap.add_argument("-n", type=int, default=3)
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--seed", type=int, default=16590)
    ap.add_argument("--jobs", type=int, default=12)
    ap.add_argument("--thr", type=int, default=48)
    ap.add_argument("--bank", type=Path, action="append", default=[], help="банк(и) отпечатков другой части (.npy)")
    a = ap.parse_args()
    if a.test:
        (WORK / "test").mkdir(parents=True, exist_ok=True)
    video = a.part != "car"
    make_papers()
    L = libs()
    print({k: len(v) for k, v in L.items()}, flush=True)
    rng = random.Random(a.seed + {"car": 0, "tt": 1, "yt": 2}[a.part] * 7919)
    todo = []
    for i in range(1, a.n + 1):
        o = out_path(a.part, i, a.test)
        if (o[-1] if isinstance(o, list) else o).exists():
            continue
        todo.append(new_job(i, L, rng))
    cand = WORK / f"cand_{a.part}"
    cand.mkdir(parents=True, exist_ok=True)
    bankf = WORK / f"bank_{a.part}{'_test' if a.test else ''}.npy"
    bank = np.load(bankf) if bankf.exists() and len(todo) < a.n else np.zeros((0, 256), np.float32)
    for b in a.bank:
        if b.exists():
            bank = np.concatenate([bank, np.load(b)])
    if video:
        t0, _, t1 = timing()
        music(t0, t1)
    print(f"{a.part}: собрать {len(todo)} из {a.n}, банк {len(bank)}", flush=True)
    rej, done = 0, 0
    accepted = []
    enc = ThreadPoolExecutor(3)
    encs = []

    def near(hs) -> bool:
        if not len(bank):
            return False
        q = np.stack([h for h, _ in hs]).astype(np.float32) * 2 - 1
        return bool(((256 - q @ bank.T) / 2 <= a.thr).any())

    with ProcessPoolExecutor(min(a.jobs, max(1, len(todo)))) as ex:
        live = {ex.submit(render, j, video, str(cand)) for j in todo}
        while live:
            fin, live = wait(live, return_when=FIRST_COMPLETED)
            for fu in fin:
                job, paths, hs = fu.result()
                if paths is None:                                       # брак одного — замена, партия идёт
                    print("  сбой:", str(hs)[:160], flush=True)
                    live.add(ex.submit(render, new_job(job["i"], L, rng), video, str(cand)))
                    continue
                if near(hs):
                    rej += 1
                    for p in paths:
                        Path(p).unlink(missing_ok=True)
                    live.add(ex.submit(render, new_job(job["i"], L, rng), video, str(cand)))
                    continue
                add = np.concatenate([np.stack([h for h, _ in hs]), np.stack([m for _, m in hs])]).astype(np.float32) * 2 - 1
                bank = np.concatenate([bank, add])
                accepted.append(job)
                o = out_path(a.part, job["i"], a.test)
                if video:
                    o.parent.mkdir(parents=True, exist_ok=True)
                    encs.append(enc.submit(encode, paths, str(o)))
                else:
                    o[0].parent.mkdir(parents=True, exist_ok=True)
                    for p, d in zip(paths, o):
                        Path(p).replace(d)
                done += 1
                if done % 20 == 0:
                    print(f"  принято {done}/{len(todo)}, заменено похожих {rej}", flush=True)
                    progress(a.part, done, len(todo))
                    np.save(bankf, bank)
    for f in encs:
        f.result()
    enc.shutdown()
    np.save(bankf, bank)
    progress(a.part, done, len(todo))
    man = WORK / f"manifest_{a.part}{'_test' if a.test else ''}.json"
    old = json.loads(man.read_text(encoding="utf-8")) if man.exists() and not a.test else []
    man.write_text(json.dumps(old + sorted(accepted, key=lambda j: j["i"]), ensure_ascii=False), encoding="utf-8")
    if not video and not a.test:
        for p in sorted((ROOT / "output").glob(f"drops_{ID}_carousel_200_p*")):
            subprocess.run([sys.executable, str(ROOT / "strip_jpeg_meta.py"), str(p)], check=False)
    print(f"готово {a.part}: {done}, заменено похожих {rej}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
