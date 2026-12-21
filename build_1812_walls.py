#!/usr/bin/env python3
"""18.12 — четыре текстволла на 15 своих Veo-клипах (Flow, downloads/flow_1812/px — петли 1080×1920 30 к/с из prep.py):

  2387 DateMyAge «Feeling Lonely»   500 TT + 500 YT × 10 с, лица A1–A7 (женщины 54–61), 1 или 2 экрана текста
  2414 DateMyAge Рождество          600 TT + 600 YT + 20 IG × 6 с, лица A1–A7, 1 экран
  2416 June's Journey, мама играет  600 TT + 600 YT + 20 IG × 7 с, лица B1–B7 (B6/B7 — мама с телефоном/планшетом сзади)
  2413 Inspoy, рождественские образы 600 TT + 600 YT + 50 IG × 6,5 с: лицо 5,5 с с текстом → Inspoy в руке 1 с (B1–B5, B8)

Одно лицо на ролик (как реф Карины — селфи во фронталку + текст), клип по кругу «вперёд-назад» или стоп-кадр с
лёгким покачиванием (где Veo шевелит губами). Разнообразие без уникализации: клип и место в нём, зеркало, зум ≤ 1,2
(исходник 720p), окно кадра, цвет, раскладка текста (по центру / сверху мельче), стиль (обводка / тень), трек.
Переносы — по смыслу (знаки препинания → союзы → предлоги), каждое предложение с новой строки.
Тексты — из ТЗ (downloads/tz_1812/<id>.txt) дословно; в 2387 (ТЗ: «можно видоизменять») рассказчицы — женщины:
в 3, 5, 6 собеседник — мужчина.

  python build_1812_walls.py --test [--only 2387,2414]   → output/_work/<id>/test + text_sheet.jpg
  python build_1812_walls.py --batch --proj 2387 --jobs 6 → output/<id>_<brand>_<PL>_<N>
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import assemble_ugc_reels as A  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core import renderer as R  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS = 1080, 1920, 30
PX = ROOT / "downloads" / "flow_1812" / "px"          # петли 1080 (геометрия, faces.json, meta)
PX720 = ROOT / "downloads" / "flow_1812" / "px720"    # те же петли в родном 720p Veo — их и распаковываем (в 2,25 раза легче)
META = json.loads((PX / "meta.json").read_text(encoding="utf-8"))
# лица, что были «картинкой», — живое видео целиком, вперёд-назад (юзер 18.12: «пусть болтают», «пусть не будет картина»)
PXT = ROOT / "downloads" / "flow_1812" / "px720t"
TALK = json.loads((PXT / "meta.json").read_text(encoding="utf-8"))
META.update(TALK)
TZ = ROOT / "downloads" / "tz_1812"
Y0, Y1 = 210, 1530
MAXW = 770
ZMAX = 1.2
APPDIR = ROOT / "downloads" / "inspoy_what" / "px"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TREND = ROOT / "downloads" / "drops_ghost" / "music"
JJ5 = ROOT / "downloads" / "junes_journey_5" / "music"

A_FACES = [f"A{i}" for i in range(1, 8)]
PROJ = {
    "2387": dict(brand="datemyage", dur=10.0, faces=A_FACES, counts={"TT": 500, "YT": 500}, mus="dma"),
    "2414": dict(brand="datemyage", dur=6.0, faces=A_FACES, counts={"TT": 600, "YT": 600, "IG": 20}, mus="dma"),
    "2416": dict(brand="junes_journey", dur=7.0, faces=["B1", "B2", "B3", "B4", "B5", "B6", "B6", "B7", "B7"],
                 counts={"TT": 600, "YT": 600, "IG": 20}, mus="jj"),
    "2413": dict(brand="inspoy", dur=6.5, face_dur=5.5, faces=["B1", "B2", "B3", "B4", "B5", "B8", "B8"],
                 counts={"TT": 600, "YT": 600, "IG": 50}, mus="inspoy"),
}
MUS = {
    "dma": dict(TT=[TREND / f for f in ("piano_hush_7673184751242676258.mp3", "paper_moon_static_7684150368565250075.mp3",
                                       "wyw_sweetie_7693157397116799762.mp3")],
                YT=[NOCID / f for f in ("piano_508963.mp3", "sadpiano_575883.mp3", "lofi_568156.mp3", "lofi_568164.mp3",
                                       "lofi_573883.mp3", "warm_acoustic_232912.mp3")]),
    "jj": dict(ALL=[NOCID / f for f in ("piano_508963.mp3", "lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3",
                                       "warm_acoustic_232912.mp3")] + sorted(JJ5.glob("*.mp3"))),
    "inspoy": dict(TT=[TREND / f for f in ("wyw_sweetie_7693157397116799762.mp3", "paper_moon_static_7684150368565250075.mp3",
                                          "piano_hush_7673184751242676258.mp3", "housewife_7697010651306838068.mp3")],
                   YT=[NOCID / f for f in ("sadpiano_575883.mp3", "piano_508963.mp3", "lofi_568156.mp3", "lofi_573883.mp3",
                                          "warm_acoustic_232912.mp3")]),
}
# Inspoy в руке (из 2133/2312): (прокси, момент, когда на экране УЖЕ готовые образы/вещи, зум, центр y) — сверено по
# кадрам (output/_work/review_1812/fr/app_all.jpg): 1 с от этого момента — только результаты, без «Analyzing…»
APP = [("o4", 3.9, 1.12, 0.52), ("o4b", 7.6, 1.10, 0.50), ("o6", 9.6, 1.12, 0.50), ("o7", 9.6, 1.18, 0.52),
       ("o8", 12.3, 1.05, 0.50), ("o8b", 10.6, 1.20, 0.52), ("o9", 9.5, 1.12, 0.52), ("o3b", 21.4, 1.20, 0.50),
       ("o1b", 22.4, 1.20, 0.50), ("o2b", 22.0, 1.20, 0.50), ("o2", 49.9, 1.20, 0.55)]

EDITS = {   # 2387: рассказчица — женщина 50+, собеседник с DateMyAge — мужчина (ТЗ: «текста можно видоизменять»)
    ("2387", 3): [("a woman on DateMyAge had told me she lived", "a man on DateMyAge had told me he lived"),
                  ("she got there during the previews", "he got there during the previews"), ("she was wrong.", "he was wrong.")],
    ("2387", 5): [("a woman i’d been getting to know", "a man i’d been getting to know"),
                  ("she said “i’ve got glasses.", "he said “i’ve got glasses."), ("she actually showed up", "he actually showed up")],
    ("2387", 6): [("the woman i’d met on DateMyAge", "the man i’d met on DateMyAge"), ("and she said “look up.”", "and he said “look up.”"),
                  ("she was at the next table. she had a book", "he was at the next table. he had a book")],
}


@functools.lru_cache(maxsize=None)
def texts(pid: str) -> dict[int, str]:
    raw = (TZ / f"{pid}.txt").read_text(encoding="utf-8-sig").replace("\r", "")
    out = {}
    for m in re.finditer(r"(?m)^(\d+)\.\s*\n+(.+?)\s*$", raw):
        k, t = int(m.group(1)), " ".join(m.group(2).split())
        for a, b in EDITS.get((pid, k), []):
            assert a in t, (pid, k, a)
            t = t.replace(a, b)
        out[k] = t
    assert sorted(out) == list(range(1, 8)), (pid, sorted(out))
    short = TZ / f"{pid}_short.json"        # 2387: ТЗ «40–70 слов, текста можно видоизменять» → сокращены до ~70
    if short.exists():
        out = {int(k): v for k, v in json.loads(short.read_text(encoding="utf-8")).items()}
    return out


# ---------------- текст: переносы по смыслу ----------------
CONJ = {"and", "but", "because", "then", "so", "when", "while", "if", "that", "until", "after", "before", "since", "or",
        "who", "which", "where", "what", "why", "how", "than", "though", "even", "just", "anyway", "turns", "apparently"}
PREP = {"on", "in", "at", "to", "for", "with", "from", "of", "about", "over", "by", "into", "through", "around", "under",
        "behind", "like", "as", "next", "out"}
STICK = {"a", "an", "the", "my", "his", "her", "our", "their", "your", "i", "i’m", "i’d", "i’ve", "i’ll", "we", "he", "she",
         "they", "not", "no", "very", "so", "too", "one", "two", "this", "that", "these", "those", "every", "each",
         "some", "any", "all", "both", "last", "first", "next", "same", "other", "little", "few", "you", "do", "does",
         "did", "would", "could", "can", "will", "was", "were", "is", "are", "am", "have", "had", "has", "what", "why",
         "how", "where", "who", "which", "when", "if", "to", "and", "or", "but", "of", "about", "for", "at", "in", "on",
         "before", "after", "until", "because", "since", "while", "than", "then", "just", "even", "with", "from", "by"}
NOBRK = {"up", "down", "off", "back", "away", "it", "them", "him", "me", "her", "us", "years", "minutes", "days"}
SUBJ = {"i", "i’m", "i’d", "i’ve", "he", "she", "they", "we", "you", "nobody", "everyone", "everybody", "someone",
        "somebody", "too"}
DET = {"the", "a", "an", "my", "his", "her", "their", "our", "your"}
PART = {"over", "in", "out", "down", "up", "back", "home", "on", "off", "away", "around"}
VERBS = {"come", "came", "coming", "go", "went", "going", "sit", "sat", "walk", "walked", "stay", "stayed", "bring",
         "bringing", "brought", "get", "got", "put", "turned", "turn", "moved", "move", "showed", "show", "drop", "dropped",
         "scooted", "picked", "pick", "look", "looked", "hang", "set", "keep", "kept", "wrote", "write", "let", "figure",
         "wait", "check", "find", "found", "help", "helped", "changed", "called", "call", "texted", "ended"}
NUM = re.compile(r"(?i)^(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|"
                 r"sixty|twenty-\w+|thirty-\w+|forty-\w+|fifty-\w+|sixty-\w+)$")


def sent_split(t: str) -> list[list[str]]:
    words = t.split()
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        end = ((re.search(r"[.?!][”\"’)]*$", w) and not re.fullmatch(r"(?i)(mr|mrs|ms|dr|st)\.", w))
               or not re.search(r"[\w“”\"’,.?!]", w))                     # эмодзи — конец фразы
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if end and (not nxt or not nxt[:1].isdigit()):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def brk_cost(ws: list[str], j: int) -> float:
    """Цена переноса перед словом ws[j]."""
    prev, nxt = ws[j - 1], ws[j].lower().strip("“\"(")
    pl = prev.lower()
    if (re.search(r"[,;:—–.?!][”\"’)]*$", prev) or prev.endswith("”")
            or not re.search(r"[\w“”\"’,.?!]", prev)):                    # конец фразы / предложения / эмодзи
        return 0.0
    if ws[j][:1] in "“\"":
        return 0.15
    if pl in STICK or pl.startswith("“") and not re.search(r"[”.,?!]$", pl):
        return 6.0
    if nxt in CONJ:
        return 0.5
    if NUM.match(prev) or nxt in NOBRK:
        return 6.0
    if nxt in PART and re.sub(r"[^a-z’]", "", pl) in VERBS:       # come over, bringing in — не рвём
        return 6.0
    if nxt in SUBJ:
        return 1.0
    if nxt in PREP:
        return 1.1
    if nxt in DET:
        return 1.6
    return 3.0


@functools.lru_cache(maxsize=None)
def line_w(line: str, px: int, stroke: int) -> float:
    return A._line_width_mixed(line, R._load_font(px), px, stroke)


def wrap_sentence(ws: list[str], px: int, stroke: int, maxw: int) -> list[str] | None:
    n = len(ws)
    best = [0.0] + [float("inf")] * n
    back = [0] * (n + 1)
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            ln = " ".join(ws[i:j])
            w = line_w(ln, px, stroke)
            if w > maxw:
                break
            slack = (maxw - w) / maxw
            c = best[i] + slack * slack * (0 if j == n else 1) + (brk_cost(ws, j) if j < n else 0)
            c += 1.5 if j - i == 1 and n > 1 else 0
            c += 0.8 if j < n and w < 0.5 * maxw else 0
            if c < best[j]:
                best[j], back[j] = c, i
    if best[n] == float("inf"):
        return None
    lines, j = [], n
    while j > 0:
        lines.append(" ".join(ws[back[j]:j]))
        j = back[j]
    return lines[::-1]


@functools.lru_cache(maxsize=None)
def wrap(t: str, px: int, stroke: int, maxw: int = MAXW) -> tuple[str, ...] | None:
    """Весь текст одним потоком: перенос в конце предложения бесплатный, внутри — по смыслу (brk_cost)."""
    ls = wrap_sentence(t.split(), px, stroke, maxw)
    return tuple(ls) if ls else None


def adv(px: int) -> int:
    return round(px * 1.2)


STYLES = {"outline": 3, "shadow": 0}
PXMAX, PXMIN = 50, 34
TXT_Y0 = Y0 + 10            # верх текста
FACE_GAP = 24               # текст кончается выше лба на столько
FACES = json.loads((PX / "faces.json").read_text(encoding="utf-8"))   # лоб…подбородок каждой петли (faces.py)
FACES.update(json.loads((PXT / "faces.json").read_text(encoding="utf-8")))


@functools.lru_cache(maxsize=None)
def fit(t: str, room: int, style: str) -> tuple[int, tuple[str, ...]]:
    """Самый крупный кегль, при котором весь текст влезает по высоте в room над лицом."""
    st = STYLES[style]
    for px in range(PXMAX, PXMIN - 1, -1):
        ls = wrap(t, px, st)
        if ls and len(ls) * adv(px) <= room:
            return px, ls
    return 0, ()


def face_room(face: str, b: dict) -> int:
    """Сколько места над лбом после кропа/зума (зеркало по вертикали не влияет)."""
    top = (FACES[face]["top"] - b["y0"]) * b["z"]
    return int(top - FACE_GAP - TXT_Y0)


def layer(pid: str, v: dict) -> tuple[Path, int, int]:
    """Текст одним блоком над лицом + мягкое затемнение верха кадра под текстом (лицо не темним)."""
    d = ROOT / "output" / "_work" / pid / "layers"
    d.mkdir(parents=True, exist_ok=True)
    px, st, ty = v["px"], STYLES[v["style"]], v["ty"]
    lines = wrap(texts(pid)[v["k"]], px, st)
    a0 = 0.52 if st == 0 else 0.38
    hid = hashlib.md5(("\n".join(lines) + f"{v['style']}{px}{ty}{a0}").encode()).hexdigest()[:12]
    png = d / f"L{v['k']}_{hid}.png"
    if png.exists():
        return png, 0, 0
    font, a = R._load_font(px), adv(px)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    y = ty
    for ln in lines:
        lw = A._line_width_mixed(ln, font, px, st)
        A._draw_line_mixed(img, dr, int((W - lw) / 2), y, ln, font, px, st)
        y += a
    if bad := check_overlay(img):
        raise SystemExit(f"{pid} текст {v['k']} вне безопасной зоны: {bad}")
    img = (add_shadow(img, blur=7, opacity=0.55, offset=(0, 3), grow=2, pad=0) if st else
           add_shadow(img, blur=5, opacity=0.85, offset=(0, 3), grow=3, pad=0))
    tb = ty + len(lines) * a                                   # низ текста
    import numpy as np
    yy = np.arange(H, dtype=np.float32)
    al = np.clip(1 - (yy - (tb - 80)) / 150, 0, 1) * a0        # до tb-80 — a0, к tb+70 — ноль
    grad = np.zeros((H, W, 4), np.uint8)
    grad[..., 3] = (al * 255).astype(np.uint8)[:, None]
    out = Image.fromarray(grad, "RGBA")
    out.alpha_composite(img)
    bb = out.getbbox()
    tmp = png.with_name(png.stem + f".{random.randrange(10 ** 9)}.png")
    out.crop((0, 0, W, bb[3] // 2 * 2 + 2)).save(tmp, compress_level=1)
    try:
        tmp.replace(png)
    except PermissionError:
        tmp.unlink(missing_ok=True)
    return png, 0, 0


# ---------------- фон ----------------
@functools.lru_cache(maxsize=None)
def luma() -> dict:
    cache = PX / "luma.json"
    have = json.loads(cache.read_text()) if cache.exists() else {}
    for c, m in META.items():
        if c in have:
            continue
        vals = []
        for f in (0.1, 0.3, 0.5, 0.7, 0.9):
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{m['n'] / FPS * f:.2f}", "-i", str(PX / f"{c}.mp4"),
                                "-frames:v", "1", "-vf", "scale=54:96,format=gray", "-f", "rawvideo", "-"], capture_output=True)
            if r.stdout:
                vals.append(sum(r.stdout) / len(r.stdout) / 255)
        have[c] = round(sum(vals) / len(vals), 3)
    cache.write_text(json.dumps(have, indent=1))
    return have


def dim(c: str) -> float:
    """Общее затемнение лёгкое — лицо должно быть видно; под текстом темнит градиент слоя."""
    return round(min(0.97, max(0.84, 0.46 / max(luma()[c], 0.05))), 3)


def face_box(rng: random.Random, face: str, z: float) -> dict:
    """Окно кропа: сверху (лицо уходит ниже — над ним место для текста), по x — сдвиг, лицо целиком в кадре."""
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    f = FACES[face]
    y0 = int(rng.uniform(0, min(H - h, 36))) // 2 * 2
    lo = max(0, f["right"] - w + int(40 / z))                 # правый край лица в кадре
    hi = min(W - w, f["left"] - int(40 / z))                  # левый край лица в кадре
    x0 = int(rng.uniform(lo, hi) if hi > lo else (W - w) / 2) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


@functools.lru_cache(maxsize=None)
def tlen(p: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)


def tracks(pid: str, plat: str) -> list[Path]:
    m = MUS[PROJ[pid]["mus"]]
    return [p for p in m.get("ALL") or m["YT" if plat == "YT" else "TT"] if p.exists()]


def variant(rng: random.Random, pid: str, plat: str, n: int, k: int, use: dict, face: str | None = None,
            style: str | None = None) -> dict:
    P = PROJ[pid]
    dur = P["dur"]
    fdur = P.get("face_dur", dur)
    nf_face = int(round(fdur * FPS))
    if face is None:
        face = min(P["faces"], key=lambda c: use.get(c, 0) / P["faces"].count(c) + rng.random() * 0.8)
    use[face] = use.get(face, 0) + 1
    style = style or rng.choice(tuple(STYLES))
    t = texts(pid)[k]
    cands = []
    for z in [rng.uniform(1.05, ZMAX) for _ in range(3)] + [ZMAX]:
        b = face_box(rng, face, z)
        px, ls = fit(t, face_room(face, b), style)
        cands.append((px, rng.random(), b, ls))
    px, _, box, ls = max(cands[:3], key=lambda c: c[:2]) if max(c[0] for c in cands[:3]) >= 38 else max(cands, key=lambda c: c[:2])
    if not px:                                         # длинный текст + лицо высоко: окно у самого верха, зум 1,2
        box = dict(face_box(rng, face, ZMAX), y0=0)
        px, ls = fit(t, face_room(face, box), style)
    if not px:
        raise RuntimeError(f"{pid} t{k} {face}: текст не влезает над лицом")
    room = face_room(face, box)
    ty = int(TXT_Y0 + (room - len(ls) * adv(px)) * rng.uniform(0, 0.45))
    m = META[face]
    f0 = rng.randint(0, max(0, m["n"] - nf_face - 2))
    trs = tracks(pid, plat)
    tr = trs[(n + rng.randrange(len(trs))) % len(trs)]
    v = dict(pid=pid, plat=plat, n=n, k=k, face=face, f0=f0, box=box, mirror=rng.random() < 0.5, style=style,
             px=px, ty=ty, sat=round(rng.uniform(0.9, 1.08), 3), con=round(rng.uniform(0.97, 1.05), 3),
             hue=round(rng.uniform(-4, 4), 1), dim=dim(face), track=str(tr),
             ss=round(rng.choice([0.5 + i * 7.3 for i in range(8) if 0.5 + i * 7.3 < tlen(str(tr)) - dur - 1]), 2))
    if "face_dur" in P:
        a = min(APP, key=lambda q: use.get(q[0], 0) + rng.random() * 1.5)
        use[a[0]] = use.get(a[0], 0) + 1
        v["app"] = dict(clip=a[0], t0=round(a[1] + rng.uniform(0.0, 0.5), 3),
                        **rand_box(rng, min(ZMAX, a[2] * rng.uniform(0.97, 1.04)), a[3], 0.02))
    assert v["box"]["z"] <= ZMAX + 1e-6 and v.get("app", {"z": 1})["z"] <= ZMAX + 1e-6
    return v


def rand_box(rng: random.Random, z: float, cyf: float = 0.5, jit: float = 0.05) -> dict:
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    cx = W / 2 + rng.uniform(-jit, jit) * W
    cy = H * cyf + rng.uniform(-jit, jit) * H
    x0 = int(min(max(cx - w / 2, 0), W - w)) // 2 * 2
    y0 = int(min(max(cy - h / 2, 0), H - h)) // 2 * 2
    return dict(x0=x0, y0=y0, w=w, h=h, z=round(z, 3))


# ---------------- звук ----------------
_LOUD: dict = {}


def afx(dur: float) -> str:
    return f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.05,afade=t=out:st={dur - 0.4:.3f}:d=0.4"


def loud(mus: str, ss: float, dur: float) -> str:
    key = (mus, ss, dur)
    if key not in _LOUD:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", mus, "-af",
                            f"{afx(dur)},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True)
        m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
        _LOUD[key] = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
                      f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    return _LOUD[key]


# ---------------- сборка ----------------
def checks(path: Path) -> tuple[list[int], int]:
    """Одна распаковка готового ролика (54×96): брак кадров (G.bad_frames_arr) + «кислотно-зелёные» точки в худшем
    кадре (мусор видеодекодера под нагрузкой давал тысячи; ёлки — 0–5)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-i", str(path), "-vf", "scale=54:96", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    a = fr.astype(np.int16)
    g = (a[..., 1] > a[..., 0] + 50) & (a[..., 1] > a[..., 2] + 50)
    return G.bad_frames_arr(fr), int(g.reshape(len(a), -1).sum(1).max())


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    P = PROJ[v["pid"]]
    dur = P["dur"]
    fdur = P.get("face_dur", dur)
    nf, nf_face = int(round(dur * FPS)), int(round(fdur * FPS))
    png, tx, ty = layer(v["pid"], v)
    b = v["box"]
    # распаковка процессором, кроп/масштаб — в памяти, кодирование — NVENC. Видеодекодер под нагрузкой (7 сборок + чужие
    # задачи) давал зелёный мусор (h264_cuvid и -hwaccel cuda, тесты 2413 t7, 2414 t1/t6) и зависания (2416 t1), 18.12
    ev = lambda x: int(round(x * 2 / 3)) // 2 * 2                    # окно 1080-координат → 720p-заготовка
    src = (PXT if v["face"] in TALK else PX720) / f"{v['face']}.mp4"
    ins = ["-threads", "3", "-i", str(src)]
    fc = [f"[0:v]fps={FPS},trim=start_frame={v['f0']}:end_frame={v['f0'] + nf_face},setpts=PTS-STARTPTS,"
          f"crop={ev(b['w'])}:{ev(b['h'])}:{ev(b['x0'])}:{ev(b['y0'])},scale={W}:{H}:flags=bicubic"
          f"{',hflip' if v['mirror'] else ''},format=yuv420p,lutyuv=y='(val-16)*{v['dim']:.3f}+16',"
          f"eq=saturation={v['sat']}:contrast={v['con']},setsar=1[f]"]
    cur, n = "f", 1
    if "app" in v:
        a = v["app"]
        ins += ["-ss", f"{a['t0']:.3f}", "-i", str(APPDIR / f"{a['clip']}.mp4")]
        fc.append(f"[1:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={nf - nf_face},setpts=PTS-STARTPTS,"
                  f"crop={a['w']}:{a['h']}:{a['x0']}:{a['y0']},scale={W}:{H}:flags=lanczos,"
                  f"eq=saturation={v['sat']},setsar=1,format=yuv420p[ap];[f][ap]concat=n=2:v=1:a=0[fa]")
        cur, n = "fa", 2
    ins += ["-i", str(png)]
    en = f":enable='lt(t,{fdur - 0.01:.3f})'" if "app" in v else ""
    fc.append(f"[{cur}][{n}:v]overlay={tx}:{ty}{en}[v]")
    fc.append(f"[{n + 1}:a]{afx(dur)},{loud(v['track'], v['ss'], dur)},aresample=44100[a]")
    tdir = local_dir(ROOT / "output" / "_work" / v["pid"] / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-ss", f"{v['ss']:.2f}", "-i", v["track"],
                        "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}", "-r", str(FPS),
                        *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)], check=True, timeout=90)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg: {type(e).__name__}") from e
    bad, gp = checks(tmp)
    if bad or gp > 25:
        dbg = ROOT / "output" / "_work" / v["pid"] / "rejected"           # разбор брака (до 6 файлов)
        dbg.mkdir(parents=True, exist_ok=True)
        if len(list(dbg.glob("*.mp4"))) < 6:
            shutil.copy2(tmp, dbg / f"{dest.stem}_{bad[:1]}.mp4".replace("[", "").replace("]", ""))
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"плохие кадры {bad[:5]} / зелёные точки {gp}")
    import build_2127_motion as M2
    M2.put(tmp, dest)


def folder(pid: str, plat: str) -> Path:
    P = PROJ[pid]
    return ROOT / "output" / f"{pid}_{P['brand']}_{plat}_{P['counts'][plat]}"


def out_path(v: dict) -> Path:
    P = PROJ[v["pid"]]
    return folder(v["pid"], v["plat"]) / f"{v['pid']}_{P['brand']}_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def plan(pid: str) -> list[dict]:
    """Площадки вперемешку, истории по кругу, лица — реже использованные первыми."""
    P = PROJ[pid]
    rng = random.Random(int(pid) * 7)
    use: dict = {}
    rows, cnt = [], {p: 0 for p in P["counts"]}
    order = [p for p in ("TT", "YT") for _ in range(P["counts"].get(p, 0))]
    tt = P["counts"].get("TT", 0)
    order = [x for pr in zip(order[:tt], order[tt:]) for x in pr] + ["IG"] * P["counts"].get("IG", 0)
    for p in order:
        rows.append(variant(rng, pid, p, cnt[p], cnt[p] % 7 + 1, use))
        cnt[p] += 1
    return rows


TESTS = {   # (история, лицо, площадка, стиль)
    "2387": [(1, "A1", "TT", "outline"), (2, "A3", "YT", "shadow"), (3, "A4", "TT", "shadow"), (4, "A5", "YT", "outline"),
             (5, "A7", "TT", "outline"), (6, "A2", "YT", "shadow"), (7, "A6", "TT", "outline")],
    "2414": [(1, "A7", "TT", "shadow"), (2, "A4", "YT", "outline"), (3, "A3", "IG", "outline"), (4, "A6", "TT", "shadow"),
             (5, "A1", "YT", "outline"), (6, "A5", "TT", "shadow"), (7, "A2", "YT", "outline")],
    "2416": [(1, "B6", "TT", "outline"), (2, "B7", "YT", "shadow"), (3, "B1", "TT", "shadow"), (4, "B6", "IG", "shadow"),
             (5, "B7", "TT", "outline"), (6, "B2", "YT", "outline"), (7, "B4", "TT", "shadow")],
    "2413": [(1, "B8", "TT", "outline"), (2, "B5", "YT", "shadow"), (3, "B1", "TT", "shadow"), (4, "B2", "IG", "outline"),
             (5, "B3", "TT", "outline"), (6, "B4", "YT", "shadow"), (7, "B8", "TT", "shadow")],
}


def check_fit() -> None:
    """Все истории × все лица проекта влезают над лицом хотя бы при наибольшем зуме."""
    for pid, P in PROJ.items():
        worst = []
        for face in sorted(set(P["faces"])):
            b = dict(x0=0, y0=0, w=int(W / ZMAX), h=int(H / ZMAX), z=ZMAX)
            for k, t in texts(pid).items():
                for style in STYLES:
                    worst.append((fit(t, face_room(face, b), style)[0], face, k, style))
        print(pid, "кегль над лицом: мин", min(worst)[:3], "· медиана", sorted(worst)[len(worst) // 2][0], flush=True)


def test(only: list[str]) -> int:
    check_fit()
    rows = []
    for pid in only:
        out = ROOT / "output" / "_work" / pid / "test"
        out.mkdir(parents=True, exist_ok=True)
        for f in out.glob("*.mp4"):
            f.unlink()
        rng = random.Random(int(pid) + 1)
        use: dict = {}
        for i, (k, face, plat, style) in enumerate(TESTS[pid]):
            rows.append(variant(rng, pid, plat, i, k, use, face, style))

    def one(v):
        dest = ROOT / "output" / "_work" / v["pid"] / "test" / f"{v['pid']}_t{v['k']}_{v['face']}_{v['style']}_{v['plat'].lower()}.mp4"
        rr = random.Random(v["n"] * 31 + int(v["pid"]))
        for att in range(4):
            try:
                render(v, dest)
                return dest, v
            except RuntimeError as e:
                print("повтор", dest.name, e, flush=True)
                v = variant(rr, v["pid"], v["plat"], v["n"], v["k"], {}, v["face"], v["style"])
        raise RuntimeError(f"{dest.name}: 4 попытки")
    t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        for d, v in ex.map(one, rows):
            print(d.name, f"кегль {v['px']} зум {v['box']['z']}", flush=True)
    print(f"тесты за {time.time() - t0:.0f} с", flush=True)
    return 0


def batch(pid: str, jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan(pid)
    cl = Claims(ROOT / "output" / "_work" / pid / "claims")
    prog = Progress(f"build_1812_walls.py {pid}")
    luma()
    made = [0]
    t0 = time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _att in range(4):
            try:
                render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-160:], flush=True)
                v = variant(rng, pid, v["plat"], v["n"], v["k"], {})
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"{pid} текстволлы: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--only", default="2387,2414,2416,2413")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--proj", default="")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    only = [p for p in a.only.split(",") if p]
    if a.sheet:
        check_fit()
        return 0
    if a.test:
        return test(only)
    if a.batch:
        return batch(a.proj, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
