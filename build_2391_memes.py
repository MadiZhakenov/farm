#!/usr/bin/env python3
"""POST-2391 (Матрёшка РП, ZAHODI, RU, 500×4) и POST-2392 (Vibe City, DALEEE, PT, 500×3) · мемные ролики (17.12).

ТЗ: «мемные ролики … не делим по соц сетям», примеры — тренды из ТЗ (High/Low cortisol @gakidx, «teammate with no
mic» @mandoquando, «как ощущаются игроки, которые вернулись в игру» @lizushka_pubg, эдит «9x9=81» @heirusx15).
2391 — русский (юзер 17.12: «португальский» в ТЗ — ошибка копирования), 2392 — только португальский.
Четыре мема по кругу, в каждом — наша игра вместо игры из мема, звук мема как в оригинале:
  F1 cortisol (6 с) — квадрат по центру, подпись на чёрном сверху + кортизол-метр; хаос → вспышка → спокойный вайб;
  F2 no mic (6 с) — игра на весь экран, по центру герои мема без фона (RVM из 2169), подпись плашками/обводкой;
  F3 «вернулся в игру» (10,4 с) — 4,5 с наша игра в квадрате + подпись → гараж с машинами под пылью (из мема);
  F4 «9x9=81» (10,1 с) — эдит: склейки нашей игры точно в такт звука, тёмный «кино»-грейд, «9x9=81» по центру.
Промокод — маленькая плашка внизу (правило Матрёшки/Vibe City: дольше 5 с, мелко, экран не закрывает).

  python build_2391_memes.py --game matr --test      # тесты → output/_work/2391/test
  python build_2391_memes.py --game vibe --batch --jobs 8 [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2169_cortisol as C  # noqa: E402  (кортизол-метр)
import matreshka_rp as R  # noqa: E402  (шрифты, эмодзи, draw_line)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
SQ_Y = 370
REFS = ROOT / "downloads" / "2391_refs"
M_CORT = ROOT / "downloads" / "2169" / "meme" / "meme.mp4"           # @gakidx, звук с 3,3 с
M_NOMIC = ROOT / "downloads" / "2169" / "meme2" / "meme.mp4"         # @mandoquando
BOX_V = ROOT / "output" / "_work" / "2169nomic" / "meme2_box.mp4"
BOX_A = ROOT / "output" / "_work" / "2169nomic" / "meme2_a.mp4"
BOX_Y, BOX_H = 656, 608
M_BACK = REFS / "tt_7605934540644846855.mp4"                         # «вернулись в игру»: гараж с 4,5 с
M_9X9 = REFS / "tt_7627470345020116231.mp4"                          # «9x9=81»
BACK_CUT = 4.5
CUTS_9 = [0.0, 1.3, 2.4, 3.6, 4.3, 4.9, 6.1, 6.7, 7.3, 7.9, 8.5, 9.1]   # склейки в такт (по рефу)
DURS = {"F1": 6.0, "F2": 6.0, "F3": 10.4, "F4": 10.1}
FONTS = R.FONTS
F_BOLD = FONTS / "TikTokSans16pt-Bold.ttf"
F_SEMI = FONTS / "TikTokSans16pt-SemiBold.ttf"

SEG = ROOT / "downloads" / "2418" / "seg"                            # Матрёшка: 2340×1080, 30 к/с
GPX = ROOT / "downloads" / "2352" / "gpx"                            # Vibe City: 2340×1080, 30 к/с

GAMES = {
    "matr": dict(
        id="2391", code="ZAHODI", name="matreshka", parts=[500, 500, 500, 500],
        promo="промокод ZAHODI",
        hi=[(SEG / f"{k}.mp4", None, None) for k in
            ("crash184", "flip", "police_run", "omon", "omon2", "f1_brawl", "f1_brawl2", "f6_brawl", "f6_crash", "carsteal")],
        lo=[(SEG / f"{k}.mp4", None, None) for k in
            ("highway", "traffic", "bridge", "bridge2", "offroad", "f3_nightdrift", "pinkcar", "f3_rail")],
        bg=[(SEG / f"{k}.mp4", None, None) for k in
            ("drift", "highway", "traffic", "bridge", "bridge2", "offroad", "f3_jump", "f3_nightdrift", "f3_rail", "f6_drift",
             "pinkcar", "donut", "crash184", "flip", "police_run", "f6_crash")],
        calm=[(SEG / f"{k}.mp4", None, None) for k in ("parking", "parking2", "pinkcar", "highway", "bridge", "f6_street")],
        xr=(0.42, 0.62),                              # центр кропа по x (слева — чат сервера, справа — кнопки)
        cort=("Высокий кортизол|Матрёшка РП", "1f480", "НАСТОЯЩИЙ низкий кортизол|Матрёшка РП", "2705"),
        nomic=[["POV:", "тиммейт без микрофона", "пытается что-то объяснить 💀💀"],
               ["POV:", "друг без микро объясняет,", "куда ехать 💀💀"],
               ["POV:", "напарник без микрофона", "предупреждает про ментов 💀💀"]],
        back=["как ощущают себя игроки|Матрёшки РП, которые спустя|время вернулись в игру:",
              "когда зашёл в Матрёшку РП|спустя полгода:"],
    ),
    "vibe": dict(
        id="2392", code="DALEEE", name="vibecity", parts=[500, 500, 500],
        promo="código DALEEE",
        hi=[(GPX / "police_car_chase.mp4", 180.0, 250.0), (GPX / "1st_car_roadrage.mp4", 120.0, 175.0),
            (GPX / "police_car_chase.mp4", 90.0, 178.0), (GPX / "ride_along_shootout.mp4", 40.0, 85.0)],
        lo=[(GPX / "new_car_customisation_ride.mp4", 123.0, 247.0), (GPX / "car_1.mp4", 240.0, 300.0),
            (GPX / "car_1.mp4", 33.0, 118.0)],
        bg=[(GPX / "new_car_customisation_ride.mp4", 123.0, 247.0), (GPX / "police_car_chase.mp4", 33.0, 177.0),
            (GPX / "1st_car_roadrage.mp4", 9.0, 174.0), (GPX / "car_1.mp4", 33.0, 118.0), (GPX / "car_1.mp4", 190.0, 300.0)],
        calm=[(GPX / "new_car_customisation_ride.mp4", 123.0, 247.0), (GPX / "car_1.mp4", 240.0, 300.0)],
        xr=(0.45, 0.55),
        cort=("Cortisol alto|Vibe City", "1f480", "Cortisol baixo DE VERDADE|Vibe City", "2705"),
        nomic=[["POV:", "seu parceiro sem microfone", "tentando se comunicar 💀💀"],
               ["POV:", "seu amigo sem mic", "explicando pra onde ir 💀💀"],
               ["POV:", "o parceiro sem microfone", "avisando que a polícia tá vindo 💀💀"]],
        back=["como se sentem os jogadores|do Vibe City que voltaram|pro jogo depois de um tempo:",
              "quando você entra no Vibe City|depois de 6 meses:"],
    ),
}
GAME: dict = {}
WK = ROOT / "output" / "_work" / "2391"


def setup(game: str) -> None:
    global WK
    GAME.clear()
    GAME.update(GAMES[game], key=game)
    WK = ROOT / "output" / "_work" / GAME["id"]
    (WK / "layers").mkdir(parents=True, exist_ok=True)


@functools.lru_cache(maxsize=None)
def font(px: int, path: str = str(F_BOLD)) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px)


def lw(s: str, f) -> float:
    return R.line_w(f, s)


def emoji(code: str, px: int) -> Image.Image:
    return Image.open(C.EMO / f"{code}.png").convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)


@functools.lru_cache(maxsize=None)
def src_len(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def win(item) -> tuple[Path, float, float]:
    p, a, b = item
    if a is None:
        return p, 0.3, src_len(str(p)) - 0.4
    return p, a, b


@functools.lru_cache(maxsize=None)
def profile(p: str) -> tuple[frozenset, np.ndarray]:
    """Профиль записи (30 к/с от начала файла): кадры-повторы самой записи (рывки игры) и движение по кадрам."""
    cache = WK.parent / "srcdups" / (Path(p).stem + ".v2.npz")
    if cache.exists():
        z = np.load(cache)
        return frozenset(z["dups"].tolist()), z["mot"]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", p, "-vf", "scale=96:54,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 54, 96).astype(np.int16)
    d = np.abs(np.diff(f, axis=0)).mean((1, 2))
    nb = [min(d[i - 1] if i else 9e9, d[i + 1] if i + 1 < len(d) else 9e9) for i in range(len(d))]
    dups = np.array([i + 1 for i, x in enumerate(d) if x < max(0.3, 0.08 * nb[i])], np.int32)
    mot = np.concatenate([[0.0], d]).astype(np.float32)
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_name(cache.stem + f".{time.time_ns()}.tmp.npz")
    np.savez(tmp, dups=dups, mot=mot)
    try:
        tmp.replace(cache)
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return frozenset(dups.tolist()), mot


def dupset(p: str) -> frozenset:
    return profile(p)[0]


def motion(p: str, s: float, dur: float) -> float:
    m = profile(p)[1]
    a = round(s * FPS)
    w = m[a:a + round(dur * FPS)]
    return float(np.median(w)) if len(w) else 0.0


# ---------------- слои ----------------
def outline_text(img: Image.Image, lines: list[str], cy: float, px: int, fpath=F_BOLD, stroke=None, center_y=True) -> None:
    f = font(px, str(fpath))
    lh = round(px * 1.2)
    asc, desc = f.getmetrics()
    th = lh * (len(lines) - 1) + asc + desc
    top = cy - th / 2 if center_y else cy
    st = stroke if stroke is not None else max(3, round(px * 0.075))
    for i, s in enumerate(lines):
        R.draw_line(img, W / 2, top + i * lh + asc, s, f, (255, 255, 255, 255), stroke=st, sfill=(0, 0, 0, 255))


def promo_plate(y: int) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    text = GAME["promo"]
    head, code = text.rsplit(" ", 1)
    f1, f2 = font(40, str(F_SEMI)), font(46)
    w1, w2 = f1.getlength(head + " "), f2.getlength(code)
    tw = w1 + w2
    padx, h = 30, 74
    x0 = (W - tw) / 2 - padx
    k = 3
    pl = Image.new("RGBA", (W * k, H * k), (0, 0, 0, 0))
    ImageDraw.Draw(pl).rounded_rectangle([int(x0 * k), y * k, int((x0 + tw + 2 * padx) * k), (y + h) * k], radius=22 * k,
                                         fill=(12, 12, 12, 200))
    img.alpha_composite(pl.resize((W, H), Image.Resampling.LANCZOS))
    d = ImageDraw.Draw(img)
    cy = y + h / 2
    d.text(((W - tw) / 2, cy), head + " ", font=f1, fill=(235, 235, 235, 255), anchor="lm")
    d.text(((W - tw) / 2 + w1, cy), code, font=f2, fill=(255, 214, 10, 255), anchor="lm")
    return img


@functools.lru_cache(maxsize=None)
def shade(kind: str) -> Image.Image:
    """Тень, прячущая чат сервера вверху кадра игры: sq — верх квадрата уходит в чёрный фон; full — верх кадра."""
    a = np.zeros(H, np.float32)
    if kind == "sq":
        y = np.arange(150)
        a[SQ_Y:SQ_Y + 150] = (1 - y / 150) ** 1.6
    else:
        y = np.arange(700)
        a[:700] = 0.86 * (1 - y / 700) ** 1.3
    col = np.zeros((H, W, 4), np.uint8)
    col[..., 3] = (np.clip(a, 0, 1) * 255).astype(np.uint8)[:, None]
    return Image.fromarray(col, "RGBA")


def save_layer(img: Image.Image, name: str, sh: str = "") -> Path:
    if bad := check_box(W, H, img.getbbox()):
        raise SystemExit(f"{name}: вне безопасной зоны {bad}")
    if sh:
        img = Image.alpha_composite(shade(sh), img)
    p = WK / "layers" / f"{name}.png"
    if not p.exists():
        tmp = p.with_suffix(f".{time.time_ns()}.png")
        img.save(tmp, compress_level=1)
        try:
            tmp.replace(p)
        except PermissionError:
            tmp.unlink(missing_ok=True)
    return p


def cort_title(text: str, emo: str, level: float) -> Image.Image:
    lines = text.split("|")
    px = 56
    while max(font(px).getlength(s) for s in lines) + px * 1.25 > 780:
        px -= 1
    f = font(px)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    lh = round(px * 1.18)
    y0 = max(212, SQ_Y - 24 - lh * len(lines))
    for i, s in enumerate(lines):
        last = i == len(lines) - 1
        e = emoji(emo, round(px * 1.05)) if last else None
        tw = f.getlength(s) + (12 + e.width if e else 0)
        x0 = (W - tw) / 2
        cy = y0 + i * lh + lh / 2
        d.text((x0, cy), s, font=f, fill="white", anchor="lm")
        if e:
            lay.alpha_composite(e, (round(x0 + f.getlength(s) + 12), round(cy - e.height / 2 + 2)))
    g = C.gauge(level)
    lay.alpha_composite(g, (W - 150 - g.width, SQ_Y + 30))
    return lay


def layers() -> dict:
    L = {}
    hi, ehi, lo, elo = GAME["cort"]
    L["hi"] = save_layer(cort_title(hi, ehi, 0.97), "cort_hi", "sq")
    L["lo"] = save_layer(cort_title(lo, elo, 0.04), "cort_lo", "sq")
    for y in (1458, 1330, 1420):
        L[f"promo{y}"] = save_layer(promo_plate(y), f"promo{y}")
    for i, cap in enumerate(GAME["nomic"]):
        for st in ("label", "outline"):
            L[f"nomic{i}{st}"] = save_layer(nomic_cap(cap, st), f"nomic{i}_{st}", "full")
    for i, t in enumerate(GAME["back"]):
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        lines = t.split("|")
        px = 54
        while max(lw(s, font(px)) for s in lines) > 780:
            px -= 1
        outline_text(img, lines, SQ_Y + 540, px)
        L[f"back{i}"] = save_layer(img, f"back{i}", "sq")
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    f = font(44, str(F_SEMI))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((W / 2 + 2, H / 2 - 92), "9x9=81", font=f, fill=(0, 0, 0, 200), anchor="mm")
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(3)))
    ImageDraw.Draw(img).text((W / 2, H / 2 - 94), "9x9=81", font=f, fill=(255, 255, 255, 255), anchor="mm")
    L["9x9"] = save_layer(img, "9x9", "full")
    col = np.clip((BOX_H - 1 - np.arange(BOX_H)) / 28, 0, 1)
    bf = WK / "layers" / "box_fade.png"
    if not bf.exists():
        Image.fromarray(np.tile((col[:, None] * 255).astype(np.uint8), (1, W)), "L").save(bf)
    L["box_fade"] = bf
    return L


def nomic_cap(lines: list[str], style: str) -> Image.Image:
    px = 54
    while max(lw(t, font(px)) for t in lines) + 44 > 790:
        px -= 1
    f = font(px)
    lh = round(px * 1.32)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    y0 = 232
    asc, desc = f.getmetrics()
    if style == "label":
        k = 4
        pl = Image.new("RGBA", (W * k, H * k), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pl)
        for i, t in enumerate(lines):
            w = lw(t, f) + 40
            y = y0 + i * lh
            pd.rounded_rectangle([int((W - w) / 2 * k), int((y - 6) * k), int((W + w) / 2 * k), int((y + lh + 6) * k)],
                                 radius=16 * k, fill=(255, 255, 255, 255))
        img = pl.resize((W, H), Image.Resampling.LANCZOS)
    for i, t in enumerate(lines):
        base = y0 + i * lh + (lh - asc - desc) / 2 + asc
        if style == "label":
            R.draw_line(img, W / 2, base, t, f, (0, 0, 0, 255))
        else:
            R.draw_line(img, W / 2, base, t, f, (255, 255, 255, 255), stroke=max(3, round(px * 0.075)), sfill=(0, 0, 0, 255))
    return img


# ---------------- план ----------------
def even(v: float) -> int:
    return int(round(v / 2)) * 2


def crop_for(rng: random.Random, aspect: float, zr=(1.12, 1.3)) -> tuple[int, int, int, int, float]:
    """Кроп из 2340×1080 по низу (верх — чат/меню), центр по x в GAME['xr']; aspect = ширина/высота кадра."""
    z = rng.uniform(*zr)
    ch = even(1080 / z)
    cw = even(ch * aspect)
    cx = 2340 * rng.uniform(*GAME["xr"])
    x0 = even(min(max(cx - cw / 2, 0), 2340 - cw))
    z = round(1080 / ch, 4)
    assert z <= 1.35 + 1e-6, z
    return x0, 1080 - ch, cw, ch, z


def piece(rng: random.Random, pool: list, dur: float, aspect: float, zr=(1.12, 1.3), avoid: set | None = None,
          mode: str = "") -> dict:
    """Окно записи. mode="hi" — из 10 случайных окон самое движущееся (хаос), "lo" — спокойное, но не стоп-кадр."""
    cands = []
    for _ in range(60):
        it = rng.choice(pool)
        p, a, b = win(it)
        if b - a < dur + 0.2:
            continue
        s = round(rng.uniform(a, b - dur - 0.1) * FPS) / FPS
        key = (str(p), round(s))
        if avoid is not None and key in avoid:
            continue
        cands.append((str(p), s, key))
        if len(cands) >= (10 if mode else 1):
            break
    if not cands:
        raise RuntimeError("нет окна")
    if mode == "hi":
        cands.sort(key=lambda c: -motion(c[0], c[1], dur))
    elif mode == "lo":
        cands = [c for c in cands if 1.0 < motion(c[0], c[1], dur) < 9.0] or cands
        cands.sort(key=lambda c: abs(motion(c[0], c[1], dur) - 4.0))
    p, s, key = cands[0]
    x, y, w, h, z = crop_for(rng, aspect, zr)
    if avoid is not None:
        avoid.add(key)
    return dict(src=p, ss=round(s, 4), dur=dur, crop=[x, y, w, h], z=z, flip=False, mot=round(motion(p, s, dur), 2))


def part_of(i: int) -> tuple[int, int]:
    a = 0
    for k, n in enumerate(GAME["parts"]):
        if i < a + n:
            return k + 1, i - a
        a += n
    raise IndexError(i)


def total() -> int:
    return sum(GAME["parts"])


def plan(i: int, salt: int = 0) -> dict:
    rng = random.Random(f"{GAME['id']}-{i}-{salt}")
    fmt = ("F1", "F2", "F3", "F4")[i % 4]
    v = dict(i=i, fmt=fmt, dur=DURS[fmt], pieces=[])
    if fmt == "F1":
        n_hi = rng.choice((1, 2))
        d1 = [2.4] if n_hi == 1 else [1.2, 1.2]
        av: set = set()
        for d in d1:
            v["pieces"].append(piece(rng, GAME["hi"], d, 1.0, (1.26, 1.35), av, "hi"))
        v["pieces"].append(piece(rng, GAME["lo"], 3.6, 1.0, (1.26, 1.35), av, "lo"))
    elif fmt == "F2":
        v["pieces"].append(piece(rng, GAME["bg"], 6.0, W / H, (1.18, 1.3)))
        v["cap"] = rng.randrange(len(GAME["nomic"]))
        v["style"] = rng.choice(("label", "outline"))
    elif fmt == "F3":
        v["pieces"].append(piece(rng, GAME["calm"], BACK_CUT, 1.0, (1.26, 1.35), None, "lo"))
        v["cap"] = rng.randrange(len(GAME["back"]))
    else:
        av = set()
        cuts = CUTS_9 + [DURS["F4"]]
        for a, b in zip(cuts, cuts[1:]):
            v["pieces"].append(piece(rng, GAME["bg"], round(b - a, 4), W / H, (1.18, 1.3), av))
    for p in v["pieces"]:
        p["flip"] = False                                   # интерфейс игры читается — без зеркала
    return v


# ---------------- сборка ----------------
def gin(p: dict, size: tuple[int, int]) -> list:
    a = G.gpu_input(Path(p["src"]), crop=tuple(p["crop"]), resize=size)
    return [*a[:2], "-surfaces", "8", *a[2:-2], "-ss", f"{p['ss']:.4f}", "-t", f"{p['dur'] + 0.3:.3f}", *a[-2:]]


def gin_cpu(p: dict, size: tuple[int, int]) -> tuple[list, str]:
    """Вход без распаковщика видеокарты (F4: 12 кусков = 12 распаковщиков на ролик — видеопамять); кроп/масштаб — фильтром."""
    x, y, w, h = p["crop"]
    return (["-ss", f"{p['ss']:.4f}", "-t", f"{p['dur'] + 0.3:.3f}", "-i", p["src"]],
            f"crop={w}:{h}:{x}:{y},scale={size[0]}:{size[1]}:flags=bicubic,setsar=1,")


def nf(d: float) -> int:
    return round(d * FPS)


def render(v: dict, dest: Path, L: dict) -> None:
    fmt, dur = v["fmt"], v["dur"]
    N = nf(dur)
    ins, fc = [], []
    tail = "setsar=1,format=yuv420p"
    if fmt in ("F1", "F3"):
        for k, p in enumerate(v["pieces"]):
            ins += gin(p, (W, W))
            fc.append(f"[{k}:v]fps={FPS},trim=end_frame={nf(p['dur'])},setpts=PTS-STARTPTS,{tail}[p{k}]")
        n = len(v["pieces"])
        if fmt == "F1":
            sw = sum(p["dur"] for p in v["pieces"][:-1])
            fc[-1] = fc[-1].replace(f"[p{n - 1}]", f",fade=t=in:st=0:d=0.25:color=white[p{n - 1}]")
            cat = "".join(f"[p{k}]" for k in range(n))
            fc.append(f"{cat}concat=n={n}:v=1:a=0[sq]")
            ins += ["-i", str(L["hi"]), "-i", str(L["lo"]), "-i", str(L["promo1458"]),
                    "-ss", "3.3", "-t", f"{dur:.3f}", "-i", str(M_CORT)]
            fc.append(f"color=black:s={W}x{H}:r={FPS}:d={dur}[bg];[bg][sq]overlay=0:{SQ_Y}:shortest=1[v0];"
                      f"[v0][{n}:v]overlay=0:0:enable='lt(t,{sw})'[v1];[v1][{n + 1}:v]overlay=0:0:enable='gte(t,{sw})'[v2];"
                      f"[v2][{n + 2}:v]overlay=0:0:enable='gte(t,{sw})',format=yuv420p[v]")
            ai = n + 3
        else:
            ins += ["-ss", f"{BACK_CUT:.3f}", "-t", f"{dur - BACK_CUT + 0.3:.3f}", "-i", str(M_BACK),
                    "-i", str(L[f"back{v['cap']}"]), "-i", str(L["promo1458"]), "-t", f"{dur:.3f}", "-i", str(M_BACK)]
            fc.append(f"[1:v]fps={FPS},setpts=PTS-STARTPTS,crop=1080:1084:0:268,scale={W}:{W}:flags=lanczos,"
                      f"trim=end_frame={N - nf(BACK_CUT)},{tail}[gar];[p0][gar]concat=n=2:v=1:a=0[sq];"
                      f"color=black:s={W}x{H}:r={FPS}:d={dur}[bg];[bg][sq]overlay=0:{SQ_Y}:shortest=1[v0];"
                      f"[v0][2:v]overlay=0:0:enable='lt(t,{BACK_CUT})'[v1];"
                      f"[v1][3:v]overlay=0:0:enable='gte(t,{BACK_CUT})',format=yuv420p[v]")
            ai = 4
    elif fmt == "F2":
        p = v["pieces"][0]
        ins += gin(p, (W, H))
        ins += ["-t", f"{dur + 0.3:.2f}", *G.gpu_input(BOX_V), "-t", f"{dur + 0.3:.2f}", *G.gpu_input(BOX_A),
                "-i", str(L["box_fade"]), "-i", str(L[f"nomic{v['cap']}{v['style']}"]), "-i", str(L["promo1330"]),
                "-t", f"{dur:.3f}", "-i", str(M_NOMIC)]
        t2 = f"trim=end_frame={N},setpts=PTS-STARTPTS,settb=1/{FPS},setpts=N"
        fc.append(f"[0:v]fps={FPS},setsar=1,{t2}[bg];"
                  f"[1:v]fps={FPS},setsar=1,{t2},format=yuva420p[bx];[2:v]fps={FPS},setsar=1,{t2},format=gray[ba0];"
                  f"[3:v]format=gray,loop=loop={N}:size=1:start=0,{t2}[bf];[ba0][bf]blend=all_mode=multiply[ba];"
                  f"[bx][ba]alphamerge[hero];[bg][hero]overlay=0:{BOX_Y}[v0];[v0][4:v]overlay=0:0[v1];"
                  f"[v1][5:v]overlay=0:0:enable='gte(t,1.0)',format=yuv420p[v]")
        ai = 6
    else:
        for k, p in enumerate(v["pieces"]):
            a, pre = gin_cpu(p, (W, H))
            ins += a
            fc.append(f"[{k}:v]{pre}fps={FPS},trim=end_frame={nf(p['dur'])},setpts=PTS-STARTPTS,"
                      f"eq=contrast=1.12:brightness=-0.05:saturation=0.78,{tail}[p{k}]")
        n = len(v["pieces"])
        cat = "".join(f"[p{k}]" for k in range(n))
        ins += ["-i", str(L["9x9"]), "-i", str(L["promo1420"]), "-t", f"{dur:.3f}", "-i", str(M_9X9)]
        fc.append(f"{cat}concat=n={n}:v=1:a=0,vignette=angle=0.55[c];[c][{n}:v]overlay=0:0[v1];"
                  f"[v1][{n + 1}:v]overlay=0:0:enable='gte(t,4.3)',format=yuv420p[v]")
        ai = n + 2
    fc.append(f"[{ai}:a]asetpts=PTS-STARTPTS,atrim=0:{dur:.3f},afade=t=out:st={dur - 0.25:.3f}:d=0.25,"
              f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
    tmp = dest.with_name(dest.stem + f".{random.randrange(10 ** 6)}.part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
           "-frames:v", str(N), "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg: " + r.stderr[-600:])
    tmp.replace(dest)


def frame_map(v: dict) -> list:
    """Кадр ролика → (файл игры, кадр файла) или None (мем/статичный кусок)."""
    out = []
    fmt = v["fmt"]
    t = 0
    for p in v["pieces"]:
        s0 = round(p["ss"] * FPS)
        out += [(p["src"], s0 + k) for k in range(nf(p["dur"]))]
        t += nf(p["dur"])
    out += [None] * (nf(v["dur"]) - len(out))
    if fmt == "F2":
        out = [None] * nf(v["dur"])                      # герои мема поверх — их повторы как в оригинале
    return out


def check(v: dict, dest: Path) -> dict:
    N = nf(v["dur"])
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets",
                        "-of", "csv=p=0", str(dest)], capture_output=True, text=True).stdout.split()
    nv = [int(x.split(",")[1]) for x in r if x.startswith("video,")]
    res = dict(frames=nv[0] if nv else 0, audio=any(x.startswith("audio,") for x in r))
    bad = G.bad_frames(dest)
    fm = frame_map(v)
    keep = []
    for k in bad:
        m = fm[k] if k < len(fm) else None
        if m is not None and {m[1], m[1] + 1} & dupset(m[0]):   # повтор в самой записи игры (-ss cuvid: +1 кадр)
            continue
        if m is None and v["fmt"] in ("F2", "F3"):         # мем: его собственные паузы
            continue
        keep.append(k)
    res["bad"] = keep
    res["ok"] = res["frames"] == N and res["audio"] and not keep
    return res


def out_path(i: int) -> Path:
    k, j = part_of(i)
    n = GAME["parts"][k - 1]
    return ROOT / "output" / f"{GAME['id']}_{GAME['name']}_{GAME['code']}_{n}_p{k}" / \
        f"{GAME['id']}_{GAME['name']}_{k}_{j + 1:03d}_1.mp4"


def prep() -> dict:
    L = layers()
    srcs = sorted({str(win(it)[0]) for key in ("hi", "lo", "bg", "calm") for it in GAME[key]})
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(dupset, srcs))
    return L


def test(n: int) -> int:
    L = prep()
    d = WK / "test"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("*.mp4"):
        f.unlink()
    t0 = time.time()

    def one(i):
        v = plan(i)
        dest = d / f"{GAME['id']}_t{i + 1:02d}_{v['fmt']}.mp4"
        render(v, dest, L)
        return dest, v, check(v, dest)

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, range(n)))
    for dest, v, r in res:
        print(dest.name, "ok" if r["ok"] else "БРАК", r, flush=True)
    print(f"тестов {n} за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    L = prep()
    cl = Claims(WK / "claims")
    prog = Progress(f"build_2391_memes.py {GAME['key']}")
    made, t0 = [0], time.time()
    TOT = total()

    def one(i):
        key = f"{i:04d}"
        dest = out_path(i)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        for salt in range(16):
            v = plan(i, salt)
            try:
                tmp = dest.with_name(dest.stem + ".chk.mp4")
                render(v, tmp, L)
                r = check(v, tmp)
                if r["ok"]:
                    tmp.replace(dest)
                    break
                tmp.unlink(missing_ok=True)
                print("брак", key, salt, r, flush=True)
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, salt, str(e)[-300:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, 0.01)
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"{GAME['id']} мемы {GAME['name']}: сборка + проверка ({rate:.1f}/мин)", len(list(cl.d.glob("*.done"))), TOT)

    rows = list(range(TOT))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", choices=list(GAMES), required=True)
    ap.add_argument("--test", type=int, nargs="?", const=8)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    setup(a.game)
    if a.test:
        return test(a.test)
    if a.batch:
        return batch(a.jobs, a.reverse)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
