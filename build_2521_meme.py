#!/usr/bin/env python3
"""POST-2521 (Матрёшка РП, слитый промокод TOPCHIK, RU) и POST-2522 (Vibe City, слитый код VAMOOO, pt-BR) —
формат «мем-слив» (21.12). Формат 1 (переписка) и 2 (текстволл) — build_2521_leak.py.

Мем High / Low cortisol (@gakidx, звук мема как в 2169/2391: кусок с 3,3 с, смена на 2,4 с попадает в начало музыки):
  0–2,4 с  «Высокий кортизол 💀» + ситуация «без кода» (копить на тачку, разбить тачку, менты, лесопилка…) — хаос из игры
           (кусок подобран к ситуации), квадрат 1:1 на чёрном, кортизол-метр в красном;
  2,4–7,2 с белая вспышка → «НАСТОЯЩИЙ низкий кортизол ✅» + «ввести слитый промик…» — НАСТОЯЩАЯ запись ввода кода:
           Матрёшка — запись юзера (output/_work/2211/bottom/B_*.mp4: форма → клавиатура → «TOPCHIK ✓»),
           Vibe City — низ рефа (output/_work/2394/bottom.mp4: VAMOOO ✓ → Loading → «Promo Code Activated»).
  Щелчок на галочке/«Activated». Промокод — тёмная пилюля внизу квадрата с 0,8 с до конца (≥ 5 с, мелко).

  python build_2521_meme.py --game matr --test          # 3 теста → output/_work/2521/test/meme_*.mp4
  python build_2521_meme.py --game vibe --batch --plat TT --n 167 [--offset 0] [--out DIR] --jobs 8 [--reverse]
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

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2169_cortisol as C  # noqa: E402  (кортизол-метр, эмодзи 160 px)
import matreshka_rp as R  # noqa: E402  (шрифты, звук)
import promo_badge_2521 as PB  # noqa: E402  (купон промокода)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
SQ_Y = 440                                   # квадрат 1080×1080: 440–1520 (заголовок в 3 строки над ним)
HI_D, DUR = 2.4, 7.2
NF = round(DUR * FPS)
LO_D = DUR - HI_D
M_CORT = ROOT / "downloads" / "2169" / "meme" / "meme.mp4"
F_BOLD = R.FONTS / "TikTokSans16pt-Bold.ttf"
F_SEMI = R.FONTS / "TikTokSans16pt-SemiBold.ttf"
SEG = ROOT / "downloads" / "2418" / "seg"                            # Матрёшка: 2340×1080, 30 к/с
GPX = ROOT / "downloads" / "2352" / "gpx"                            # Vibe City: 2340×1080, 30 к/с
PILL_Y, PILL_H, PILL_T0 = 1426, 66, 0.8
BADGE_CY = 1520 - 18 - 50                    # купон промокода внизу квадрата (y 1402–1502)


def _seg(*names: str) -> list:
    return [(SEG / f"{k}.mp4", None, None) for k in names]


GAMES = {
    "matr": dict(
        id="2521", code="TOPCHIK", name="matreshka", lang="ru",
        promo=("промокод", "TOPCHIK"),
        entry=[ROOT / "output" / "_work" / "2211" / "bottom" / f"B_{k}.mp4" for k in (0, 1)],
        c0=0.2, ok=3.65,                     # «TOPCHIK ✓» в кадре на 3,65 с клипа; старт с 0,2 с (форма видна)
        head=("Высокий кортизол", "1f480", "Низкий кортизол", "2705"),
        groups={
            "crash": (((SEG / "crash184.mp4", 14.6, 18.2), (SEG / "flip.mp4", 14.4, 18.0), (SEG / "spin.mp4", 1.0, 5.6),
                       (SEG / "spin.mp4", 8.6, 12.6)), "hi"),                     # окна с аварией/заносом (по листам)
            "police": (_seg("police_run", "omon", "omon2"), "hi"),
            "lumber": (((SEG / "a_lumber.mp4", 0.5, 31.0),), ""),
            "exam": (((SEG / "f5_exam.mp4", 0.5, 29.0),), "hi"),
            "steal": (_seg("carsteal"), "hi"),
            "brawl": (_seg("f1_brawl", "f1_brawl2", "f6_brawl"), "hi"),
            "any": (((SEG / "crash184.mp4", 14.6, 18.2), (SEG / "flip.mp4", 14.4, 18.0), (SEG / "spin.mp4", 1.0, 5.6),
                     *_seg("police_run", "omon", "omon2", "f1_brawl", "f1_brawl2", "f6_brawl", "carsteal")), "hi"),
        },
        xr=(0.42, 0.62), xlim=(790, 1960),       # x 790–1960: без отладочного текста FPS/VPN и кнопок
        # (группа хаоса, «высокий» — ситуация без кода, «низкий» — со слитым кодом); «|» — перенос по смыслу
        pairs=[
            ("crash", "разбить тачку,|на которую копил месяц", "ввести слитый промик|и взять новую тачку"),
            ("police", "убегать от ментов|без прав", "ввести промик,|пока его не прикрыли"),
            ("lumber", "пахать на лесопилке|за 625 рублей", "ввести промик,|который слили в чате"),
            ("any", "зайти в Матрёшку|без промика", "зайти в Матрёшку|со слитым промиком"),
            ("steal", "угонять тачку,|потому что нет денег", "ввести промик|и купить свою"),
            ("exam", "сдавать на права|в пятый раз", "ввести промик|и сразу за руль"),
            ("any", "начинать с нуля|без копейки", "начать со слитым|промиком"),
            ("brawl", "выбивать долг|у кента", "ввести промик|и забыть про долги"),
            ("any", "просить у друзей|денег на тачку", "ввести промик,|про который они не знают"),
            ("crash", "копить на ремонт|после аварии", "ввести промик|и не париться"),
        ],
    ),
    "vibe": dict(
        id="2522", code="VAMOOO", name="vibecity", lang="pt",
        promo=("código", "VAMOOO"),
        entry=[ROOT / "output" / "_work" / "2394" / "bottom.mp4"],
        c0=0.0, ok=3.0,                      # «Promo Code Activated» на 3,0 с клипа (VAMOOO ✓ — на 2,0 с)
        head=("Cortisol alto", "1f480", "Cortisol baixo", "2705"),
        groups={
            "police": (((GPX / "police_car_chase.mp4", 180.0, 250.0), (GPX / "police_car_chase.mp4", 90.0, 178.0)), "hi"),
            "crash": (((GPX / "1st_car_roadrage.mp4", 120.0, 175.0),), "hi"),
            "shoot": (((GPX / "ride_along_shootout.mp4", 40.0, 85.0),), "hi"),
            "any": (((GPX / "police_car_chase.mp4", 180.0, 250.0), (GPX / "1st_car_roadrage.mp4", 120.0, 175.0),
                     (GPX / "police_car_chase.mp4", 90.0, 178.0), (GPX / "ride_along_shootout.mp4", 40.0, 85.0)), "hi"),
        },
        xr=(0.45, 0.55), xlim=(0, 2340),
        pairs=[
            ("crash", "bater o carro que|levou um mês pra comprar", "usar o código vazado|e pegar outro"),
            ("police", "fugir da polícia|sem habilitação", "usar o código|antes que apaguem"),
            ("any", "entrar no Vibe City|sem código", "entrar no Vibe City|com o código vazado"),
            ("any", "juntar grana pro|primeiro carro", "colocar o código vazado|e pronto"),
            ("any", "pedir grana|pros amigos", "usar o código|que eles não sabem"),
            ("any", "começar do zero|sem um real", "começar com o|código vazado"),
            ("shoot", "trocar tiro|por causa de grana", "pegar 50 mil|com um código"),
            ("police", "procurar código|em todo grupo", "achar o código|que vazaram"),
        ],
    ),
}
GAME: dict = {}
WK = ROOT / "output" / "_work" / "2521"


def setup(game: str) -> None:
    global WK
    GAME.clear()
    GAME.update(GAMES[game], key=game)
    WK = ROOT / "output" / "_work" / GAME["id"]
    (WK / "meme_layers").mkdir(parents=True, exist_ok=True)


@functools.lru_cache(maxsize=None)
def font(px: int, path: str = str(F_BOLD)) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px)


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
    """Профиль записи (30 к/с от начала файла): кадры-повторы самой записи и движение по кадрам (кэш как в 2391)."""
    cache = ROOT / "output" / "_work" / "srcdups" / (Path(p).stem + ".v2.npz")
    if Path(p).parent.name == "bottom":                     # клипы ввода кода: свой кэш (имена B_0 / bottom)
        cache = cache.with_name(f"entry_{Path(p).parent.parent.name}_{Path(p).stem}.v2.npz")
    if cache.exists():
        z = np.load(cache)
        return frozenset(z["dups"].tolist()), z["mot"]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-vf", "scale=96:54,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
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


def motion(p: str, s: float, dur: float) -> float:
    m = profile(p)[1]
    a = round(s * FPS)
    w = m[a:a + round(dur * FPS)]
    return float(np.median(w)) if len(w) else 0.0


# ---------------- слои ----------------
def emoji(code: str, px: int) -> Image.Image:
    return Image.open(C.EMO / f"{code}.png").convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)


def fit(lines: list[str], px: int, path: Path, max_w: float, extra: float = 0) -> int:
    while px > 30 and max(font(px, str(path)).getlength(s) for s in lines) + extra * px > max_w:
        px -= 1
    return px


def title(head: str, emo: str, situ: str, level: float) -> Image.Image:
    """Мем: строка «Высокий кортизол 💀» (крупно) + ситуация 1–2 строки (мельче) — белым на чёрном над квадратом;
    кортизол-метр — в правом верхнем углу квадрата."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    p1 = fit([head], 60, F_BOLD, 790, 1.2)
    sl = situ.split("|")
    p2 = fit(sl, 50, F_SEMI, 790)
    p2 = min(p2, p1 - 4)
    lh1, lh2 = round(p1 * 1.2), round(p2 * 1.24)
    th = lh1 + 6 + lh2 * len(sl)
    y0 = max(214, SQ_Y - 26 - th)
    f1 = font(p1)
    e = emoji(emo, round(p1 * 1.08))
    tw = f1.getlength(head) + 14 + e.width
    x0, cy = (W - tw) / 2, y0 + lh1 / 2
    d.text((x0, cy), head, font=f1, fill="white", anchor="lm")
    lay.alpha_composite(e, (round(x0 + f1.getlength(head) + 14), round(cy - e.height / 2 + 2)))
    f2 = font(p2, str(F_SEMI))
    for i, s in enumerate(sl):
        d.text((W / 2, y0 + lh1 + 6 + i * lh2 + lh2 / 2), s, font=f2, fill=(255, 255, 255, 235), anchor="mm")
    g = C.gauge(level)
    lay.alpha_composite(g, (W - 150 - g.width, SQ_Y + 30))
    return lay


def pill() -> Image.Image:
    """Промокод: тёмная полупрозрачная пилюля внизу квадрата, код жёлтым (не плашка под текстом — бейдж кода)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    head, code = GAME["promo"]
    f1, f2 = font(38, str(F_SEMI)), font(44)
    w1, w2 = f1.getlength(head + " "), f2.getlength(code)
    tw = w1 + w2
    padx = 30
    x0 = (W - tw) / 2 - padx
    k = 3
    pl = Image.new("RGBA", (W * k, H * k), (0, 0, 0, 0))
    ImageDraw.Draw(pl).rounded_rectangle([int(x0 * k), PILL_Y * k, int((x0 + tw + 2 * padx) * k), (PILL_Y + PILL_H) * k],
                                         radius=PILL_H * k // 2, fill=(10, 10, 10, 205))
    img.alpha_composite(pl.resize((W, H), Image.Resampling.LANCZOS))
    d = ImageDraw.Draw(img)
    cy = PILL_Y + PILL_H / 2
    d.text(((W - tw) / 2, cy), head + " ", font=f1, fill=(235, 235, 235, 255), anchor="lm")
    d.text(((W - tw) / 2 + w1, cy), code, font=f2, fill=(255, 214, 10, 255), anchor="lm")
    return img


@functools.lru_cache(maxsize=None)
def shade() -> Image.Image:
    """Тень сверху квадрата: верх кадра игры (чат сервера) уходит в чёрный фон."""
    a = np.zeros(H, np.float32)
    y = np.arange(150)
    a[SQ_Y:SQ_Y + 150] = (1 - y / 150) ** 1.6
    col = np.zeros((H, W, 4), np.uint8)
    col[..., 3] = (np.clip(a, 0, 1) * 255).astype(np.uint8)[:, None]
    return Image.fromarray(col, "RGBA")


def save_layer(img: Image.Image, name: str, sh: bool = False) -> Path:
    if bad := check_box(W, H, img.getbbox()):
        raise SystemExit(f"{name}: вне безопасной зоны {bad}")
    if sh:
        img = Image.alpha_composite(shade(), img)
    p = WK / "meme_layers" / f"{name}.png"
    if not p.exists():
        tmp = p.with_suffix(f".{time.time_ns()}.png")
        img.save(tmp, compress_level=1)
        try:
            tmp.replace(p)
        except PermissionError:
            tmp.unlink(missing_ok=True)
    return p


def layers() -> dict:
    L = {}
    hh, ehi, lh, elo = GAME["head"]
    for i, (_, hi, lo) in enumerate(GAME["pairs"]):
        L[f"hi{i}"] = save_layer(title(hh, ehi, hi, 0.97), f"hi{i}", True)
        L[f"lo{i}"] = save_layer(title(lh, elo, lo, 0.04), f"lo{i}", True)
    L["pill"] = save_layer(pill(), "pill")
    return L


# ---------------- план ----------------
def even(v: float) -> int:
    return int(round(v / 2)) * 2


def crop_for(rng: random.Random, zr=(1.26, 1.35)) -> tuple[int, int, int, int, float]:
    """Квадрат из 2340×1080 по низу (верх — чат/меню), центр по x в GAME['xr']."""
    z = rng.uniform(*zr)
    ch = even(1080 / z)
    cw = ch
    cx = 2340 * rng.uniform(*GAME["xr"])
    lo, hi = GAME["xlim"]
    x0 = even(min(max(cx - cw / 2, lo), hi - cw))
    z = round(1080 / ch, 4)
    assert z <= 1.35 + 1e-6, z
    return x0, 1080 - ch, cw, ch, z


def piece(rng: random.Random, pool, dur: float, avoid: set, mode: str) -> dict:
    """Окно записи. mode="hi" — из 10 случайных окон самое движущееся (хаос)."""
    cands = []
    for _ in range(80):
        p, a, b = win(rng.choice(pool))
        if b - a < dur + 0.2:
            continue
        s = round(rng.uniform(a, b - dur - 0.1) * FPS) / FPS
        key = (str(p), round(s))
        if key in avoid:
            continue
        cands.append((str(p), s, key))
        if len(cands) >= (10 if mode else 1):
            break
    if not cands:
        raise RuntimeError("нет окна")
    if mode == "hi":
        cands.sort(key=lambda c: -motion(c[0], c[1], dur))
    p, s, key = cands[0]
    x, y, w, h, z = crop_for(rng)
    avoid.add(key)
    return dict(src=p, ss=round(s, 4), dur=dur, crop=[x, y, w, h], z=z, mot=round(motion(p, s, dur), 2))


def plan(i: int, plat: str = "TT", salt: int = 0) -> dict:
    rng = random.Random(f"{GAME['id']}-meme-{plat}-{i}-{salt}")
    np_ = len(GAME["pairs"])
    pi = (i + (np_ // 2 if plat == "YT" else 0)) % np_
    grp = GAME["pairs"][pi][0]
    pool, mode = GAME["groups"][grp]
    n_hi = 1 if grp == "lumber" else rng.choice((1, 2))
    av: set = set()
    pieces = [piece(rng, pool, round(HI_D / n_hi, 4), av, mode) for _ in range(n_hi)]
    entry = GAME["entry"][rng.randrange(len(GAME["entry"]))]
    return dict(i=i, plat=plat, pair=pi, grp=grp, pieces=pieces, entry=str(entry), c0=GAME["c0"],
                pop=round(HI_D + GAME["ok"] - GAME["c0"], 3), pw=rng.randrange(2))


# ---------------- звук ----------------
def audio(v: dict, dest: Path) -> None:
    n = NF * R.SR // FPS
    mix = R.load_audio(M_CORT, 3.3, n / R.SR)
    mix *= 10 ** ((-16.0 - R.lufs(mix)) / 20)
    s_ = R.load_audio(R.POP[v["pw"]], 0.0, 0.5)
    s_ *= 10 ** ((-15.0 - R.loud_db(s_)) / 20)
    i0 = int(v["pop"] * R.SR)
    k = min(len(s_), n - i0)
    if k > 0:
        mix[i0:i0 + k] += s_[:k]
    fo = int(0.3 * R.SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    R.write_wav(R.finish_mix(mix), dest)


# ---------------- сборка ----------------
def gin(p: dict) -> list:
    a = G.gpu_input(Path(p["src"]), crop=tuple(p["crop"]), resize=(W, W))
    return [*a[:2], "-surfaces", "8", *a[2:-2], "-ss", f"{p['ss']:.4f}", "-t", f"{p['dur'] + 0.3:.3f}", *a[-2:]]


def entry_filter(v: dict) -> str:
    """Клип ввода кода → квадрат 1080×1080 на LO_D с. Vibe (1080×952): масштаб до высоты 1080, кроп по x меняется
    на склейках клипа: форма — правее (панель целиком), клавиатура и «Activated» — по центру."""
    c0 = v["c0"]
    f = f"trim=start={c0:.3f},setpts=PTS-STARTPTS,fps={FPS},trim=end_frame={round(LO_D * FPS)},setpts=PTS-STARTPTS,"
    if GAME["key"] == "vibe":
        e0 = round(c0 * FPS)                                # склейки клипа: 12 (клавиатура), 59 (форма ✓), 74 (Loading)
        f += (f"scale=1226:1080:flags=lanczos,crop={W}:{W}:'if(lt(n+{e0},12)+between(n+{e0},59,73),146,73)':0,")
    return f + "setsar=1,format=yuv420p,fade=t=in:st=0:d=0.25:color=white"


def render(v: dict, dest: Path, L: dict, keep: Path) -> None:
    keep.mkdir(parents=True, exist_ok=True)
    audio(v, keep / "a.wav")
    ins, fc = [], []
    tail = "setsar=1,format=yuv420p"
    for k, p in enumerate(v["pieces"]):
        ins += gin(p)
        fc.append(f"[{k}:v]fps={FPS},trim=end_frame={round(p['dur'] * FPS)},setpts=PTS-STARTPTS,{tail}[p{k}]")
    n = len(v["pieces"])
    ins += ["-i", v["entry"], "-i", str(L[f"hi{v['pair']}"]), "-i", str(L[f"lo{v['pair']}"]), "-framerate", str(FPS), "-i", PB.badge_seq(GAME["key"])[0],
            "-i", str(keep / "a.wav")]
    fc.append(f"[{n}:v]{entry_filter(v)}[lo]")
    cat = "".join(f"[p{k}]" for k in range(n)) + "[lo]"
    fc.append(f"{cat}concat=n={n + 1}:v=1:a=0[sq];color=black:s={W}x{H}:r={FPS}:d={DUR}[bg];"
              f"[bg][sq]overlay=0:{SQ_Y}:shortest=1[v0];"
              f"[v0][{n + 1}:v]overlay=0:0:enable='lt(t,{HI_D})'[v1];[v1][{n + 2}:v]overlay=0:0:enable='gte(t,{HI_D})'[v2];"
              f"[{n + 3}:v]setpts=PTS-STARTPTS+{PILL_T0}/TB[bd];"
              f"[v2][bd]overlay={(W - PB.BW) // 2}:{BADGE_CY - PB.BH // 2}:eof_action=repeat,format=yuv420p[v]")
    tmp = dest.with_name(dest.stem + f".{random.randrange(10 ** 6)}.part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{n + 4}:a",
           "-frames:v", str(NF), "-r", str(FPS), *G.NVENC, *R.LOUD, "-t", f"{DUR:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg: " + r.stderr[-600:])
    tmp.replace(dest)


def frame_map(v: dict) -> list:
    """Кадр ролика → (файл, кадр файла): куски игры и клип ввода кода."""
    out = []
    for p in v["pieces"]:
        s0 = round(p["ss"] * FPS)
        out += [(p["src"], s0 + k) for k in range(round(p["dur"] * FPS))]
    e0 = round(v["c0"] * FPS)
    out += [(v["entry"], e0 + k) for k in range(NF - len(out))]
    return out


def check(v: dict, dest: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets",
                        "-of", "csv=p=0", str(dest)], capture_output=True, text=True).stdout.split()
    nv = [int(x.split(",")[1]) for x in r if x.startswith("video,")]
    res = dict(frames=nv[0] if nv else 0, audio=any(x.startswith("audio,") for x in r))
    bad = G.bad_frames(dest)
    fm = frame_map(v)
    keep = []
    for k in bad:
        m = fm[k] if k < len(fm) else None
        if m is not None and {m[1] - 1, m[1], m[1] + 1} & profile(m[0])[0]:   # повтор в самой записи (-ss cuvid: ±1)
            continue
        keep.append(k)
    res["bad"] = keep
    res["ok"] = res["frames"] == NF and res["audio"] and not keep
    return res


def prep() -> dict:
    for e in GAME["entry"]:
        if not e.exists():
            if GAME["key"] == "matr":
                import build_2211_matreshka as B
                B.prep()
            if not e.exists():
                raise SystemExit(f"нет клипа ввода кода: {e}")
    if not M_CORT.exists():
        M_CORT.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["robocopy", r"\\192.168.11.87\Madi\_farm_archive\downloads\2169\meme", str(M_CORT.parent),
                        "meme.mp4", "/R:2", "/W:2"], capture_output=True)
    L = layers()
    srcs = sorted({str(win(it)[0]) for pool, _ in GAME["groups"].values() for it in pool} | {str(e) for e in GAME["entry"]})
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(profile, srcs))
    return L


def build_one(v: dict, dest: Path, L: dict, keep_root: Path) -> dict:
    render(v, dest, L, keep_root / dest.stem)
    return check(v, dest)


def test(n: int) -> int:
    L = prep()
    d = WK / "test"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("meme_*.mp4"):
        f.unlink()
    t0 = time.time()
    picks = [(i, "TT") for i in range(n)]

    def one(p):
        i, plat = p
        v = plan(i, plat)
        dest = d / f"meme_{i + 1}_{v['grp']}.mp4"
        return dest, v, build_one(v, dest, L, WK / "meme_keep")

    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(one, picks))
    for dest, v, r in res:
        print(dest.name, "ok" if r["ok"] else "БРАК", r, f"зум {[p['z'] for p in v['pieces']]}", flush=True)
    (WK / f"meme_plans_{GAME['key']}.json").write_text(json.dumps([v for _, v, _ in res], ensure_ascii=False, indent=1),
                                                     encoding="utf-8")
    print(f"тестов {n} за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(plat: str, n: int, offset: int, out: str, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress, local_dir
    L = prep()
    od = Path(out) if out else ROOT / "output" / f"{GAME['id']}_{GAME['name']}_{GAME['code']}_{plat}_meme"
    od.mkdir(parents=True, exist_ok=True)
    cl = Claims(WK / "claims_meme" / plat)
    keep_root = local_dir(WK / "meme_jobs")
    prog = Progress(f"build_2521_meme.py {GAME['key']} {plat}")
    made, t0 = [0], time.time()

    def one(i):
        key = f"{i:04d}"
        dest = od / f"{GAME['id']}_{GAME['name']}_{plat.lower()}_{offset + i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        for salt in range(12):
            v = plan(i, plat, salt)
            tmp = dest.with_name(dest.stem + ".chk.mp4")
            try:
                r = build_one(v, tmp, L, keep_root)
                if r["ok"]:
                    tmp.replace(dest)
                    break
                print("брак", key, salt, r, flush=True)
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, salt, str(e)[-300:], flush=True)
            tmp.unlink(missing_ok=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, 0.01)
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {rate:.1f}/мин", flush=True)
        prog(f"{GAME['id']} мем-слив {GAME['name']} {plat}: сборка + проверка ({rate:.1f}/мин)",
             len(list(cl.d.glob("*.done"))), n)

    rows = list(range(n))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", choices=list(GAMES), required=True)
    ap.add_argument("--test", type=int, nargs="?", const=3)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--plat", choices=("TT", "YT"), default="TT")
    ap.add_argument("--n", type=int, default=167)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--out", default="")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    setup(a.game)
    if a.test:
        return test(a.test)
    if a.batch:
        return batch(a.plat, a.n, a.offset, a.out, a.jobs, a.reverse)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
