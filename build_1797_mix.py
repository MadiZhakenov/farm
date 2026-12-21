#!/usr/bin/env python3
"""1797 IBT — пересборка всех 1000 (26.11). Два вида роликов, тексты ТЗ дословно:

  TZ (50 %) — по ТЗ: ночная реакция девушки Veo (как skinive_emo) во весь экран 2,5 с → драма без обрывов.
  GS (50 %) — свой: драма с первого кадра без обрывов, девушка вырезана без фона (Robust Video Matting,
              как skinive2000) крупно снизу сбоку поверх драмы, пока длится её клип (~5–7 с).

  • Текст ТЗ — белый с чёрной обводкой (без плашки), сверху в безопасной зоне, весь ролик до концовки.
  • Драма: кусок 8–15 с + (FruitSoap) 2 с игры и концовка «part 2? IDLE BANK TYCOON»; голуби — со своей игрой.
    Игра 16:9 с размытыми краями исходника → только чёткая полоса ×1,33 на чёрном (без размытых полос).
  • Звук: звук драмы целиком (не обрывается) + тихая подложка (noCID без «детских» треков).
Банков/сравнения пар нет (CLAUDE.md: уникализация — только по команде).

  python build_1797_mix.py --test
  python build_1797_mix.py --batch --tt 500 --yt 500 --jobs 10
"""
from __future__ import annotations

import argparse
import hashlib
import random
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = I.W, I.H, I.FPS, I.SR
PX = I.PX
WORK = I.WORK / "mix"
FOLDER = {"TT": "1797_kolibri_TT_500", "YT": "1797_kolibri_YT_500"}   # 27.11 партия «3am»: лицо → история → игра
SUB_BOT, HEAD_TOP = 1440, 250
TEXT_Y = 230
NR = 75
TZ_SHARE = 1.0                                # 27.11: только формат рефа (реакция во весь экран → драма)
MATTE = WORK / "matte"                      # <имя>_stack.mp4: девушка сверху + маска снизу (matte_1797.py, RVM)
MW, MH = 670, 1190
GS_Z = 0.86                                   # GS: драма уменьшена и прижата к верху
GS_DW, GS_DH = round(W * GS_Z / 2) * 2, round(H * GS_Z / 2) * 2
GS_SUB = round(SUB_BOT * GS_Z)
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
MUSIC = [NOCID / f for f in ("drama_491632.mp3", "trailer_524357.mp3", "trailer_576568.mp3", "trailer_627555.mp3",
                             "lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3", "piano_508963.mp3",
                             "hiphop90s_617537.mp3", "hiphop_525029.mp3")]
BORDER = 6
GAME_FULL = {("EP1_TheAudit", 701), ("EP1_TheAudit", 806), ("EP3_TheMissingBag", 963), ("EP4_TheCousin", 605),
             ("EP4_TheCousin", 672), ("Pigeon01_Auditor", 246), ("Pigeon03_3am", 177), ("Pigeon03_3am", 255)}
GAME_BAND = (642, 634)                       # чёткая полоса игры 16:9 (по листу games.jpg)


# ---------------- текст: белый с чёрной обводкой ----------------
def text_png(ti: int, px: int) -> tuple[Path, int, int]:
    lines = I.TEXTS[ti][0]
    key = hashlib.md5(f"outline|v1|{ti}|{px}".encode()).hexdigest()[:16]
    d = WORK / "text"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{key}.png"
    if not p.exists():
        while px > 40 and max(I.line_w(I.font(px), ln) for ln in lines) > 780:
            px -= 2
        f = I.font(px)
        asc, desc = f.getmetrics()
        adv = round(px * 1.18)
        tw = max(I.line_w(f, ln) for ln in lines)
        th = adv * (len(lines) - 1) + asc + desc
        sw = max(4, round(px * 0.1))
        pad = sw + 14
        img = Image.new("RGBA", (round(tw) + 2 * pad, th + 2 * pad), (0, 0, 0, 0))
        for i, ln in enumerate(lines):
            I.draw_line(img, img.width / 2, pad + i * adv + asc, ln, f, (255, 255, 255, 255))
        a = img.getchannel("A")
        ring = a.filter(ImageFilter.MaxFilter(2 * sw + 1))
        out = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sh.putalpha(ring.point(lambda v: v * 90 // 255).filter(ImageFilter.GaussianBlur(6)))
        out.alpha_composite(sh, (0, 0))
        stroke = Image.new("RGBA", img.size, (0, 0, 0, 255))
        stroke.putalpha(ring)
        out.alpha_composite(stroke)
        out.alpha_composite(img)
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.alpha_composite(out, ((W - out.width) // 2, TEXT_Y))
        if bad := check_overlay(full):
            raise SystemExit(f"текст {ti} вне безопасной зоны: {bad}")
        out.save(p)
    with Image.open(p) as im:
        return p, im.width, im.height


# ---------------- истории (26.11, юзер: «≤ 9 с, но со смыслом, а не рандомные кадры») ----------------
# Законченные мини-истории эпизодов (завязка → панчлайн) по листам output/_work/1797/mix/eps/*.jpg и ASR:
# куски (начало, конец) в секундах заготовки d_<эп>.mp4; тексты ТЗ — только подходящие по смыслу.
# (эпизод, история ~8,5 с, тексты, предыстория ~2,5 с — только в GS, где нет реакции в начале). TZ = 2,5 + 8,5 = 11 с.
# 27.11 (юзер: «в сериале что-то недосказывается или начало непонятное»): каждая история — с завязки до панчлайна.
# Текст ТЗ теперь только на лице → титульный план эпизода с плашкой клиента («a money bag went missing…») можно брать:
# он и даёт контекст. Границы — по вшитым субтитрам (листы eps/*.jpg) и ASR, не посреди слова.
BEATS = {
    # аудитор: «4 billion more than yesterday! Who did this??» → ананас «It was me. I held the upgrade button all night.»
    "B1a": ("EP1_TheAudit", [(9.0, 14.0), (14.9, 19.1)], [2, 1, 0, 3], []),
    # то же + лимон падает в обморок → голубь «…Iconic.»
    "B1b": ("EP1_TheAudit", [(9.0, 14.0), (14.9, 20.3), (21.8, 23.4)], [1, 4, 0], []),
    # титул «she gave this bank 10 years…» + «The new branch manager is…» → клубника ждёт → «Grape. He started Tuesday.» → слёзы
    "B2a": ("EP2_ThePromotion", [(0.0, 5.0), (6.0, 11.6)], [2, 3, 0], []),
    # «Grape. He started Tuesday.» → слёзы → «Fine. I'll open my own bank.» → 30 days later → «…are you hiring?»
    "B2b": ("EP2_ThePromotion", [(6.0, 11.0), (13.5, 17.8), (18.0, 19.4), (21.0, 24.5)], [3, 1, 2], []),
    # титул «a money bag went missing and everyone is a suspect» → три алиби → голубь «psst… marketing…» → «Oh!»
    "B3a": ("EP3_TheMissingBag", [(0.0, 3.0), (5.5, 7.3), (7.7, 9.6), (10.0, 12.3), (12.5, 13.8), (15.0, 16.6),
                                  (17.0, 18.4)], [3, 4, 1], []),
    # титул → клубника «I was counting coins!» → «Oh!» → ананас «Best money I ever lost.»
    "B3b": ("EP3_TheMissingBag", [(0.0, 3.0), (7.7, 9.6), (17.0, 18.4), (21.5, 25.2)], [5], []),
    # титул → банан в страхе → «I was… couriering.» → «Oh!» → банан с мешком
    "B3c": ("EP3_TheMissingBag", [(0.0, 3.0), (3.0, 5.0), (10.0, 12.2), (17.0, 18.4), (19.4, 21.4)], [6], []),
    # титул «his cousin showed up and demanded half the bank» + «I'm family. I want half.» → «Half? Fine.» → UPGRADE, монеты
    "B4a": ("EP4_TheCousin", [(0.0, 5.0), (5.9, 8.6), (12.4, 15.0)], [1, 3, 2], []),
    # титул + «I'm family.» → «Half? Fine.» → UPGRADE → «Is the coin counter job still open?» → «You start Monday.»
    "B4b": ("EP4_TheCousin", [(0.0, 2.9), (5.9, 8.6), (12.4, 20.2)], [3, 4, 0], []),
    "P1": ("Pigeon01_Auditor", [(0.0, 8.5)], [4, 1, 0], []),                             # auditor is coming, hide the vault, no way → игра
    "P2": ("Pigeon02_BroVault", [(0.0, 8.5)], [0, 2, 4], []),                            # did you check your vault today? → игра
    "P3": ("Pigeon03_3am", [(0.0, 8.5)], [0, 1], []),                                    # sis it's 3am, one more upgrade, no way
}
BEAT_TEXT_Y: dict = {}                            # текст только на лице — плашки клиента в драме не мешают
# GS без реакции в начале: продолжение после истории / предыстория там, где её нет в BEATS → ~11 с
GS_POST = {"B4a": [(12.3, 14.5)], "B2a": [(13.6, 15.8)], "P1": [(8.5, 10.7)], "P2": [(8.5, 9.6)], "P3": [(8.5, 10.9)]}
GS_PRE = {"B3c": [(5.6, 7.6)]}
TEXT_W = [17, 17, 17, 17, 16, 8, 8]                # «клубника»/«банан» — у каждого одна своя история
DRAMA_EQ = "eq=saturation=0.88:contrast=0.95"      # юзер 26.11: «слишком насыщенно / контраст дикий»


def text_seq() -> list[int]:
    seq = []
    for ti, w in enumerate(TEXT_W):
        seq += [ti] * w
    random.Random(1797).shuffle(seq)
    return seq


def story_chunk(ep: str, rng: random.Random, ti: int) -> tuple[int, int]:
    V = I.var_drama(ep)
    ch = I.chunks_of(ep)
    if not ep.startswith("Pigeon"):                # титр эпизода со своей плашкой сверху — под наш текст ТЗ не берём
        ch = [c for c in ch if V["kinds"][c[0]] != "title"] or ch
    if ti == 5:                               # «strawberry» — кусок с клубникой
        ch = [c for c in ch if any(V["shots"][c[0]][0] < b and V["shots"][c[1]][1] > a for a, b in I.STRAWBERRY)] or ch
    i, j = rng.choice(ch)
    return V["shots"][i][0], V["shots"][j][1]


def tail(ep: str) -> list[tuple[int, int]]:
    V = I.var_drama(ep)
    g = [s for s, k in zip(V["shots"], V["kinds"]) if k == "game"]
    e = [s for s, k in zip(V["shots"], V["kinds"]) if k == "end"]
    if not g or not e:
        return []
    return [(g[0][0], min(g[0][1], g[0][0] + 60)), e[0]]


def game_block(ep: str, nmax: int = 75) -> list[tuple[int, int]]:
    """27.11 (юзер: «обязательно 3 блока — лицо, ИИ и потом игра»): игровые планы эпизода подряд, до 2,5 с."""
    V = I.var_drama(ep)
    out, n = [], 0
    for (a, b), k in zip(V["shots"], V["kinds"]):
        if k == "game" and n < nmax:
            take = min(b - a, nmax - n)
            out.append((a, take))
            n += take
        elif out:
            break
    return out


def zoom_rect(rng: random.Random) -> tuple[int, int, int, int]:
    z = rng.uniform(1.0, 1.12)
    w, h = int(W / z) // 2 * 2, int(H / z) // 2 * 2
    x0 = int(rng.uniform(0, W - w)) // 2 * 2
    lo, hi = max(0, SUB_BOT + 10 - h), min(H - h, 110)     # плашка клиента на титуле (y≈180) не режется
    y0 = int(rng.uniform(lo, max(lo, hi))) // 2 * 2
    return x0, y0, w, h


def face_crop(name: str, k0: int, ww: int, wh: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = I.face_box(name, k0 / FPS)
    cw = int(min(W, max(560, (x1 - x0) * W * 2.3))) // 2 * 2
    ch = int(cw * wh / ww) // 2 * 2
    if ch > H:
        ch = H // 2 * 2
        cw = int(ch * ww / wh) // 2 * 2
    cx, cy = (x0 + x1) / 2 * W, ((y0 + y1) / 2 + 0.04) * H
    x = int(min(max(cx - cw / 2, 0), W - cw)) // 2 * 2
    y = int(min(max(cy - ch / 2, 0), H - ch)) // 2 * 2
    return x, y, cw, ch


# 27.11: реакции «3 часа ночи» по рефу (Flow-фото → Veo, свет родной, без ночной подсветки — юзер), заготовки
# output/_work/1797/prep_3am.py → proxy/r_n_<имя>.mp4. Окна (с) — по листам 0,5 с: реакция начинается через ~0,6 с.
NEW_REACT = {
    "guilty": [("n_F7_guilty", 0.3), ("n_F7_guilty", 3.0), ("n_F2_smile", 3.3), ("n_F8_smile", 2.7), ("n_F8_smile2", 1.8)],
    "shock": [("n_F2_waitwhat", 0.4), ("n_F2_plottwist", 0.4)],
    "stunned": [("n_F8_speechless", 0.4), ("n_F8_speechless", 3.0), ("n_F2_waitwhat", 1.2)],
    "confused": [("n_F5_confused", 0.5)],
    "suspicious": [],
    "smitten": [("n_F7_banana_full", 0.5), ("n_F7_banana_full", 3.5)],
}


FACE_USE: dict = {}


def pick_react(rng: random.Random, ti: int, n: int, avoid: str | None = None) -> tuple[str, int]:
    """Реакции «3am» (NEW_REACT); окна — по настроению текста, при нехватке — близкие по смыслу."""
    opts = [r for m in I.MOODS_OF[ti] for r in NEW_REACT[m] if r[0] != avoid]
    opts = opts or [r for m in NEW_REACT.values() for r in m if r[0] != avoid]
    face = lambda r: r[0].split("_")[1]                    # noqa: E731  (F2/F5/F7/F8 — одна девушка)
    low = min(FACE_USE.get(face(r), 0) for r in opts)      # девушки — поровну, а не одна и та же
    name, t0 = rng.choice([r for r in opts if FACE_USE.get(face(r), 0) == low])
    FACE_USE[face((name, t0))] = FACE_USE.get(face((name, t0)), 0) + 1
    tot = I.nframes(PX / f"r_{name}.mp4")
    return name, min(round(t0 * FPS), max(0, tot - n - 2))


def variant(rng: random.Random, ti: int, mode: str, beat: str | None = None) -> dict:
    beat = beat or rng.choice([b for b, (_, _, tis, _) in BEATS.items() if ti in tis])
    ep, parts, _, pre = BEATS[beat]
    if mode == "GS":
        parts = GS_PRE.get(beat, []) + pre + parts + GS_POST.get(beat, [])
    segs = [(round(a * FPS), round(b * FPS) - round(a * FPS)) for a, b in parts]
    if not ep.startswith("Pigeon"):                # у голубей игра уже в конце истории (P1–P3: последние 2,5–3,9 с)
        segs += game_block(ep)
    v = dict(mode=mode, ti=ti, beat=beat, ep=ep, segs=segs, tail=[], px=rng.choice([60, 64, 68]), rect=zoom_rect(rng),
             music=str(rng.choice(MUSIC)), m_frac=round(rng.random(), 3), mirror=rng.random() < 0.5)
    _, tw, th = text_png(ti, v["px"])
    nd = sum(n for _, n in segs)
    if mode == "TZ":
        v["react"], v["rk"] = pick_react(rng, ti, NR)
        v["pre"] = NR
    else:                                          # GS: вырезанная девушка без фона поверх драмы (как skinive2000)
        name, k0 = pick_react(rng, ti, 120)
        tot = I.nframes(PX / f"r_{name}.mp4")
        k0 = min(k0, max(0, tot - 150))
        # слева (справа — кнопки TikTok), низ выреза = низ кадра; драма ×0,86 сверху → субтитры до ~1240.
        # Размер — под лицо: макушка ниже субтитров, подбородок выше подписи/ника (1540)
        fx0, fy0, fx1, fy1 = I.face_box(name, k0 / FPS)
        head = max(0.0, fy0 - 0.45 * (fy1 - fy0))
        hi_ = (H - GS_SUB - 30) / max(0.3, 1 - head) / H
        lo_ = (H - 1530) / max(0.3, 1 - fy1) / H
        sc = rng.uniform(lo_, hi_) if lo_ < hi_ else hi_
        cw, chh = round(W * sc / 2) * 2, round(H * sc / 2) * 2
        fcx = (fx0 + fx1) / 2
        if v["mirror"]:
            fcx = 1 - fcx
        x = int(min(max(rng.randint(210, 270) - fcx * cw, -cw * 0.3), W - cw)) // 2 * 2
        y = H - chh
        v.update(pre=0, react=name, rk=k0, gd=tot - k0, cw=cw, chh=chh, gx=x, gy=y)
    v["nf"] = v["pre"] + nd
    return v


def drama_segs(v: dict) -> list[tuple[int, int]]:
    return list(v["segs"])


def pieces(v: dict) -> list[tuple[int, int, str]]:
    """Драма по планам: (начало, кадров, вид); игровые планы — по одному (своя раскладка игры)."""
    S = I.var_drama(v["ep"])
    out = []
    for f0, nf in drama_segs(v):
        f1 = f0 + nf
        for (a, b), k in zip(S["shots"], S["kinds"]):
            lo, hi = max(a, f0), min(b, f1)
            if hi > lo:
                kind = "game" if k == "game" else "d"
                if out and kind == "d" and out[-1][2] == kind and out[-1][0] + out[-1][1] == lo:
                    out[-1] = (out[-1][0], out[-1][1] + hi - lo, kind)
                else:
                    out.append((lo, hi - lo, kind))
    return out


def game_band(ep: str, f0: int) -> tuple[int, int]:
    S = I.var_drama(ep)
    a = next(a for (a, b), k in zip(S["shots"], S["kinds"]) if a <= f0 < b)
    return (0, H) if (ep, a) in GAME_FULL else GAME_BAND


# ---------------- звук ----------------
def build_audio(v: dict, dest: Path) -> None:
    n = v["nf"] * SR // FPS
    pre = v["pre"] * SR // FPS
    parts = []
    for f0, nf in drama_segs(v):
        dr = I.load_audio(PX / f"d_{v['ep']}.wav", f0 / FPS, nf / FPS)[:nf * SR // FPS]
        fd = min(int(0.03 * SR), len(dr) // 4)
        if fd and parts:
            dr[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
            parts[-1][-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
        parts.append(dr)
    voice = np.zeros((n, 2), np.float32)
    dv = np.concatenate(parts)[:n - pre]
    dl = I.loud_db(dv)
    if dl > -60:
        dv *= 10 ** ((-16.0 - dl) / 20)
    fi = min(int(0.08 * SR), len(dv) // 4)
    dv[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    voice[pre:pre + len(dv)] = dv
    mu_all = I.load_audio(Path(v["music"]))
    dur = n / SR
    span = max(0.0, len(mu_all) / SR - dur - 1.0)
    ss = 0.5 + span * v["m_frac"] if span > 0 else 0.0
    mu = I.load_audio(Path(v["music"]), ss, dur)[:n]
    while len(mu) < n:
        mu = np.concatenate([mu, I.load_audio(Path(v["music"]), 0.5, dur)])[:n]
    mu *= 10 ** ((-29.0 - I.loud_db(mu)) / 20)
    g = np.ones(n, np.float32)
    if pre:                                        # реакция ТЗ: подложка громче, под драмой — тихо
        g[:pre] = 10 ** (11 / 20)
        r = min(int(0.3 * SR), pre)
        g[pre - r:pre] = np.linspace(10 ** (11 / 20), 1.0, r)
    fin = int(0.25 * SR)
    g[:fin] *= np.linspace(0, 1, fin)
    mix = voice + mu * g[:, None]
    fo = int(1.0 * SR)
    mix[-fo:] *= np.linspace(1, 0.2, fo, dtype=np.float32)[:, None]
    mix *= 10 ** ((-15.0 - I.loud_db(mix)) / 20)
    mix = (0.86 * np.tanh(mix / 0.86)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- окно реакции ----------------
def window_pngs(ww: int, wh: int) -> tuple[Path, Path]:
    d = WORK / "masks"
    d.mkdir(parents=True, exist_ok=True)
    m, b = d / f"m_{ww}x{wh}.png", d / f"b_{ww}x{wh}.png"
    if not m.exists() or not b.exists():
        r = ww // 11
        mi = Image.new("L", (ww, wh), 0)
        ImageDraw.Draw(mi).rounded_rectangle((0, 0, ww - 1, wh - 1), radius=r, fill=255)
        mi.save(m)
        bi = Image.new("RGBA", (ww + 40, wh + 46), (0, 0, 0, 0))
        sh = Image.new("RGBA", bi.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((20, 26, 20 + ww, 26 + wh), radius=r, fill=(0, 0, 0, 110))
        bi = Image.alpha_composite(bi, sh.filter(ImageFilter.GaussianBlur(10)))
        ImageDraw.Draw(bi).rounded_rectangle((20, 20, 20 + ww - 1, 20 + wh - 1), radius=r,
                                             outline=(255, 255, 255, 255), width=BORDER)
        bi.save(b)
    return m, b


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    keep = WORK / "tmp" / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    tpng, tw, th = text_png(v["ti"], v["px"])
    ins, fc, labels = [], [], []
    flip = ",hflip" if v["mirror"] else ""
    if v["mode"] == "TZ":
        ins += ["-ss", f"{max(0.0, (v['rk'] - 0.5) / FPS):.4f}", "-t", f"{(NR + 6) / FPS:.4f}",
                *G.gpu_input(PX / f"r_{v['react']}.mp4")]
        fc.append(f"[0:v]setpts=PTS-STARTPTS,setsar=1{flip},tpad=stop_mode=clone:stop=6,trim=end_frame={NR},"
                  f"setpts=PTS-STARTPTS,format=yuv420p[s0]")
        labels.append("[s0]")
    x, y, w, h = v["rect"]
    for f0, nf, kind in pieces(v):
        i = len(ins) // 1
        idx = sum(1 for a in ins if a == "-i")
        if kind == "game" and game_band(v["ep"], f0)[1] < H:
            by, bh = game_band(v["ep"], f0)
            ins += ["-ss", f"{max(0.0, (f0 - 0.5) / FPS):.4f}", "-t", f"{(nf + 6) / FPS:.4f}",
                    *G.gpu_input(PX / f"d_{v['ep']}.mp4")]
            cw, sh = int(W / 1.33) // 2 * 2, int(bh * 1.33) // 2 * 2
            pre = (f",crop={cw}:{bh}:{(W - cw) // 2 // 2 * 2}:{by},scale={W}:{sh}:flags=bicubic,"
                   f"pad={W}:{H}:0:{(H - sh) // 2 // 2 * 2}:black,setsar=1")
        else:
            ins += ["-ss", f"{max(0.0, (f0 - 0.5) / FPS):.4f}", "-t", f"{(nf + 6) / FPS:.4f}",
                    *G.gpu_input(PX / f"d_{v['ep']}.mp4", crop=(x, y, w, h), resize=(W, H))]
            pre = ""
        fc.append(f"[{idx}:v]setpts=PTS-STARTPTS,setsar=1{pre},{DRAMA_EQ},tpad=stop_mode=clone:stop=6,trim=end_frame={nf},"
                  f"setpts=PTS-STARTPTS,format=yuv420p[s{len(labels)}]")
        labels.append(f"[s{len(labels)}]")
    fc.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0,setpts=N/{FPS}/TB[base]")
    cur = "[base]"
    if v["mode"] == "GS":
        fc.append(f"{cur}scale={GS_DW}:{GS_DH}:flags=bicubic,pad={W}:{H}:{(W - GS_DW) // 2 // 2 * 2}:0:black,setsar=1[gsb]")
        cur = "[gsb]"
        gi = sum(1 for a in ins if a == "-i")
        n_end0 = v["nf"] - (v["tail"][-1][1] - v["tail"][-1][0] if v["tail"] else 0)
        gd = min(v["gd"], n_end0)
        ins += ["-ss", f"{max(0.0, (v['rk'] - 0.5) / FPS):.4f}", "-t", f"{(gd + 6) / FPS:.4f}",
                *G.gpu_input(MATTE / f"r_{v['react']}_stack.mp4", resize=(v["cw"], 2 * v["chh"]))]
        fc.append(f"[{gi}:v]setpts=PTS-STARTPTS,setsar=1,tpad=stop_mode=clone:stop=6,trim=end_frame={gd},"
                  f"setpts=PTS-STARTPTS{flip},split=2[gx][gy]")
        fc.append(f"[gx]crop={v['cw']}:{v['chh']}:0:0,format=yuv420p[gf]")
        fc.append(f"[gy]crop={v['cw']}:{v['chh']}:0:{v['chh']},format=gray[ga]")
        fc.append("[gf][ga]alphamerge[gc]")
        fc.append(f"{cur}[gc]overlay={v['gx']}:{v['gy']}:eof_action=pass:format=yuv420:enable='lt(n,{gd})'[gso]")
        cur = "[gso]"
    ti_ = sum(1 for a in ins if a == "-i")
    ins += ["-i", str(tpng), "-i", str(keep / "a.wav")]
    n_end = v["pre"]                                  # 27.11 юзер: тайтл только на 1-м блоке (лицо)
    ty = BEAT_TEXT_Y.get(v["beat"], TEXT_Y)
    fc.append(f"[{ti_}:v]format=rgba[tx];{cur}[tx]overlay={(W - tw) // 2}:{ty}:enable='lt(n,{n_end})',"
              f"format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    nf = v["nf"]
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{ti_ + 1}:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(nf):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf}")
    tmp.replace(dest)


# ---------------- тест / партия ----------------
def test() -> int:
    out = WORK / "test7"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1797_27)
    jobs = [(b, "TZ") for b in BEATS]                                     # каждая история — по тесту, реакции «3am»

    def one(a):
        beat, mode = a
        ti = rng.choice(BEATS[beat][2])
        v = variant(rng, ti, mode, beat)
        dest = out / f"1797_{beat}_{mode}_t{ti}.mp4"
        render(v, dest)
        return dest, v
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, jobs))
    for dest, v in res:
        print(f"{dest.name}: {v['ep']} {v['react']}, {Path(v['music']).stem}, {v['nf'] / FPS:.1f} с", flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    from core.farm_node import Claims, Progress
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims_3am")
    for ti in range(len(I.TEXTS)):                        # тексты заранее — без гонки потоков/машин
        for px in (60, 64, 68):
            text_png(ti, px)
    prog = Progress("build_1797_mix.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"1797_kolibri_{plat.lower()}_{i + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 17972)) & 0xFFFFFFFF)
        seq = text_seq()
        ti = seq[(i + (37 if plat == "YT" else 0)) % len(seq)]
        mode = "TZ" if rng.random() < TZ_SHARE else "GS"
        for _ in range(6):
            try:
                render(variant(rng, ti, mode), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-160:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog("1797: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=8)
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
