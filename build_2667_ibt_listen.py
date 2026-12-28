#!/usr/bin/env python3
"""POST-2667 Kolibri · Idle Bank Tycoon «колибри тест» — 500 роликов 15–30 с.

ТЗ (Google Doc): ты за столом молча слушаешь коллегу или клиента по телефону (закатываешь глаза, медленно моргаешь,
смотришь в камеру) → 1–2 с крупно телефон с игрой у клавиатуры → снова лицо. Подпись «pov: …» (тексты ТЗ дословно),
голос — реплики коллеги/клиента, субтитры для голоса.

Материалы клиента (Dropbox, downloads/2667):
  z_ready/1D_01–10 — готовые ролики: 5 девушек × 2 (лицо 4,5 с → игра 3 с → лицо 6 с), подпись «pov» вшита
      (тексты ТЗ + 4 своих клиента). Стирание подписи (clean_faces.py: LaMa/TELEA) оставляет мерцающие пятна на
      волосах → подпись клиента ОСТАЁТСЯ, к каждому исходнику — подходящие по смыслу реплики (BURN); на кадре с
      игрой — та же подпись слоем (burn_img). Лица мало (10 с на исходник) → недостающее — те же кадры задом наперёд.
  z_broll_game — съёмка телефона с игрой (это те же клипы, что downloads/2143/px R01–R19, 1080×1920 30 к/с SDR).
Голоса: 4 реплики из готовых роликов (ready02/06/07/09) + новые реплики (lines.json) клонами тех же голосов
(Chatterbox Turbo, tts_2667.py); у клиента «по телефону» — телефонная полоса 300–3400 Гц, как в готовых роликах.
Текст — белый TikTok Sans Bold с чёрной обводкой (как у клиента), без плашек. Уникализация не включена.

  python build_2667_ibt_listen.py --test            → output/_work/2667/test
  python build_2667_ibt_listen.py --batch --jobs 6 [--reverse]      (ПК + ноутбук: заявки output/_work/2667/claims)
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import core.qos  # noqa: E402,F401  — без EcoQoS (иначе 4 малых ядра, 28.12)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

ID = "2667"
W, H, FPS, SR = 1080, 1920, 30, 48000
COUNTS = {"TT": 500}
WORK = ROOT / "output" / "_work" / ID
LOCAL = Path(os.environ["FARM_LOCAL_WORK"]) / ID if os.environ.get("FARM_LOCAL_WORK") else WORK
CLEAN = WORK / "clean"
READY = ROOT / "downloads" / "2667" / "z_ready"
CAPY0, CAPY1 = 232, 512               # полоса родной подписи клиента
PX = ROOT / "downloads" / "2143" / "px"
VO = WORK / "vo"
FONT = ROOT / "fonts" / "TikTokSans-Bold.ttf"
NVENC = G.NVENC

WOMEN: dict = {}                                                      # подпись стёрта → наши подписи (не используем)
FACE_CY: dict = {}
# родная подпись клиента остаётся: исходник → подходящие по смыслу реплики
BURN = {"s01": (1, ["C1", "C3", "C5", "R02"]),        # having to listen to this at 9am
        "s02": (2, ["R02"]),                          # your coworker explaining crypto to you again
        "s03": (3, ["C0", "C2"]),                     # your coworker telling you about their weekend. it's tuesday
        "s04": (4, ["K1", "K3", "K4", "K5", "R06", "R09"]),   # the "quick call" is now 45 minutes
        "s05": (5, ["R02", "C4"]),                    # your coworker reads every slide out loud
        "s06": (6, ["K1", "K4", "K5", "R09"]),        # the 4:59 call starts with "so here's the thing"
        "s07": (7, ["R07", "K4", "K5"]),              # the customer on the phone who "doesn't do apps"
        "s08": (8, ["R06", "K2"]),                    # he's mad his card got declined. he has $3
        "s09": (9, ["R09", "K2", "K3"]),              # "i'm not mad at you, i'm mad at the company" (you are the company)
        "s10": (10, ["R07", "K3", "K4"])}             # "back in my day you talked to a real person" (i'm a real person)
WSLOTS = ["s01", "s04", "s07", "s10", "s03", "s06", "s09", "s02", "s05", "s08"]

# b-roll: клип, окно (с), центр телефона x, y (доли кадра), вид: desk — телефон у клавиатуры (крупнее приближаем),
# tap — палец по телефону у клавиатуры, hand — телефон в руках над столом
GAME = [("R09", 0.0, 17.5, .22, .72, "desk"), ("R11", 0.0, 13.5, .52, .80, "desk"), ("R12", 0.0, 15.5, .55, .66, "desk"),
        ("R13", 0.0, 4.6, .58, .62, "desk"), ("R15", 0.0, 4.6, .58, .72, "desk"), ("R17", 0.0, 4.6, .45, .80, "desk"),
        ("R16", 5.0, 7.6, .52, .70, "desk"), ("R18", 0.0, 15.8, .45, .72, "desk"), ("R14", 0.0, 9.0, .50, .55, "near"),
        ("R10", 0.0, 15.0, .50, .45, "tap"), ("R06", 0.0, 15.0, .50, .50, "hand"), ("R07", 0.0, 20.0, .50, .50, "hand"),
        ("R08", 0.0, 15.0, .50, .50, "hand"), ("R04", 0.0, 7.5, .50, .45, "hand"), ("R01", 38.0, 66.0, .50, .50, "hand")]

# подписи: ТЗ — дословно; «|» — перенос строки по смыслу
CAP = {
    "9am": "pov: having to|listen to this at 9am",
    "crypto": "pov: your coworker|explaining crypto|to you again",
    "quick": "pov: the \"quick call\"|is now 45 minutes",
    "weekend": "pov: your coworker|telling you about their|weekend. it's tuesday",
    "apps": "pov: the customer on the|phone who \"doesn't do apps\"",
    "company": "pov: \"i'm not mad at you,|i'm mad at the company\"|(you are the company)",
    "459": "pov: the 4:59 call starts|with \"so here's the thing\"",
    "realperson": "pov: \"back in my day you|talked to a real person\"|(i'm a real person)",
    "diet": "pov: your coworker's|diet update. again",
    "sourdough": "pov: 9am and it's|sourdough updates again",
    "story": "pov: the \"quick story\"|is not quick",
    "podcast": "pov: your coworker|started a podcast",
    "horoscope": "pov: your coworker's|horoscope runs the office",
    "visit": "pov: the customer wants|to visit their money",
    "1998": "pov: the customer wants|to check 1998",
    "check": "pov: depositing a check.|over the phone",
    "pin": "pov: \"can you just|tell me my PIN?\"",
}
# реплики: файл голоса, слова, «по телефону» (телефонная полоса), подходящие подписи (первая — основная)
LINES = {
    "R02": dict(wav="ready02.wav", words="asr/1D_02.json", phone=False, done=True, caps=["crypto", "9am"]),
    "R06": dict(wav="ready06.wav", words="asr/1D_06.json", phone=False, done=True, caps=["quick", "company"]),
    "R07": dict(wav="ready07.wav", words="asr/1D_07.json", phone=False, done=True, caps=["apps", "quick"]),
    "R09": dict(wav="ready09.wav", words="asr/1D_09.json", phone=False, done=True, caps=["realperson", "459"]),
    "C0": dict(caps=["weekend", "9am"]), "C1": dict(caps=["9am", "diet"]), "C2": dict(caps=["sourdough", "9am"]),
    "C3": dict(caps=["story", "9am"]), "C4": dict(caps=["podcast", "9am"]), "C5": dict(caps=["horoscope", "9am"]),
    "K1": dict(phone=True, caps=["visit", "quick"]), "K2": dict(phone=True, caps=["company", "quick"]),
    "K3": dict(phone=True, caps=["1998", "459"]), "K4": dict(phone=True, caps=["check", "quick"]),
    "K5": dict(phone=True, caps=["pin", "apps"]),
}
CAP_TOP = 250                         # верх подписи (как у клиента; безопасная зона ≥ 200)
SUB_CY = 1405                         # центр субтитров (низ безопасной зоны 1540)


# ----------------------------------------------------------------------------------------------- данные
@functools.lru_cache(maxsize=1)
def shots() -> dict:
    """Куски лица по исходникам (кадры 30 к/с, без склеек внутри) — prep/shots.json."""
    d = json.loads((WORK / "prep" / "shots.json").read_text())
    # последний кадр исходника (404) fps-фильтр теряет → кусок до 403 включительно
    return {int(k): [(a, min(b, 404)) for a, b in v] for k, v in d.items()}


@functools.lru_cache(maxsize=None)
def src_dups(src: int) -> frozenset:
    """Кадры-повторы, которые уже есть в исходнике клиента (съёмка 24/25 → 30 к/с): кадр k = кадр k−1."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(READY / f"1D_{src:02d}.mp4"), "-vf", "scale=54:96", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54).astype(np.float32)
    d = np.abs(np.diff(f[:, 20:], axis=0)).mean((1, 2))
    return frozenset(k + 1 for k in range(len(d)) if d[k] < 0.6 * max(0.5, float(np.median(d[max(0, k - 3):k + 4]))))


def _gray(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=54:96", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 96, 54)[:, 24:].astype(np.float32)   # без полосы подписи сверху


@functools.lru_cache(maxsize=None)
def src_gray(src: int) -> np.ndarray:
    return _gray(READY / f"1D_{src:02d}.mp4")


def frame_check(v: dict, path: Path) -> list[int]:
    """Покадровая сверка лица с исходником: кадр k ролика = кадр плана (не сосед ±1–3). Пусто — всё на месте."""
    o = _gray(path)
    bad, t = [], 0
    for si, sec in enumerate(v["sec"]):
        for p in sec:
            s = src_gray(p["src"])
            for k in range(p["nf"]):
                want = p["f0"] + (p["nf"] - 1 - k if p.get("rev") else k)
                lo, hi = max(0, want - 3), min(len(s), want + 4)
                d = np.abs(s[lo:hi] - o[t + k]).mean((1, 2))
                if d[want - lo] > d.min() + 0.8:
                    bad.append(t + k)
            t += p["nf"]
        if si == 0:
            t += v["g"]
    return bad


def inherent(v: dict, bad: list[int]) -> list[int]:
    """Убираем из «плохих» повторы, которые есть в самом исходнике на этом месте (в том числе в обратном куске)."""
    fm = []
    for si, sec in enumerate(v["sec"]):
        for p in sec:
            fm += [(p["src"], p["f0"] + (p["nf"] - 1 - k if p.get("rev") else k)) for k in range(p["nf"])]
        if si == 0:
            fm += [None] * v["g"]
    out = []
    for b in bad:
        m0, m1 = (fm[b - 1] if 0 < b <= len(fm) else None), (fm[b] if b < len(fm) else None)
        if m0 and m1 and m0[0] == m1[0] and abs(m0[1] - m1[1]) == 1 and max(m0[1], m1[1]) in src_dups(m1[0]):
            continue
        out.append(b)
    return out


@functools.lru_cache(maxsize=None)
def line(lid: str) -> dict:
    """Реплика: путь к голосу, слова [{t0,t1,w}], конец речи (с)."""
    L = LINES[lid]
    if L.get("done"):
        wav, words = VO / L["wav"], json.loads((WORK / L["words"]).read_text(encoding="utf-8"))["words"]
    else:
        wav, words = VO / f"{lid}.wav", json.loads((VO / f"{lid}.json").read_text(encoding="utf-8"))["words"]
    words = [w for w in words if w["w"].strip()]
    end = max(w["t1"] or w["t0"] for w in words)
    return dict(id=lid, wav=wav, words=words, end=float(end), phone=L.get("phone", False), caps=L["caps"])


def ready_lines() -> list[str]:
    return [k for k, v in LINES.items() if v.get("done") or (VO / f"{k}.json").exists()]


# ----------------------------------------------------------------------------------------------- текст
@functools.lru_cache(maxsize=8)
def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), px)


def tw(s: str, f) -> int:
    b = f.getbbox(s)
    return b[2] - b[0]


def text_img(lines: list[str], px: int, top: int | None = None, cy: int | None = None, stroke: int = 6) -> Image.Image:
    f = font(px)
    lh = round(px * 1.17)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = top if top is not None else cy - lh * len(lines) // 2
    for ln in lines:
        d.text((W // 2, y + lh // 2), ln, font=f, fill=(255, 255, 255, 255), anchor="mm", stroke_width=stroke,
               stroke_fill=(0, 0, 0, 255))
        y += lh
    return im


def cap_img(key: str) -> Image.Image:
    ls = CAP[key].split("|")
    px = 62
    while max(tw(x, font(px)) for x in ls) > 790 and px > 44:
        px -= 2
    return text_img(ls, px, top=CAP_TOP)


def burn_img(src: int) -> Image.Image:
    """Родная подпись клиента слоем (белые буквы + чёрная обводка, одинаковые на кадрах лица и игры) — для кадра с игрой."""
    import cv2
    ts = [1, 3, 5.3, 6, 7, 9, 12]
    fs = []
    for t in ts:
        a = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(READY / f"1D_{src:02d}.mp4"), "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fs.append(np.frombuffer(a, np.uint8).reshape(H, W, 3))
    fs = np.stack(fs).astype(np.int16)[:, CAPY0:CAPY1]
    lum = fs.mean(3)
    mn, mx = lum.min(0), lum.max(0)
    st = (mx - mn) < 40
    blk = (st & (mx < 75)).astype(np.uint8)
    wht = (st & (mn > 185)).astype(np.uint8)
    txt = ((wht & cv2.dilate(blk, np.ones((9, 9), np.uint8))) | blk).astype(np.uint8)
    n, lab, stt, _ = cv2.connectedComponentsWithStats(txt)
    txt = np.isin(lab, [k for k in range(1, n) if stt[k, 4] >= 25]).astype(np.uint8)
    al = cv2.GaussianBlur(cv2.dilate(txt, np.ones((3, 3), np.uint8)).astype(np.float32), (3, 3), 0)
    col = np.median(fs, 0).astype(np.uint8)
    col[blk > 0] = np.minimum(col[blk > 0], 30)
    im = np.zeros((H, W, 4), np.uint8)
    im[CAPY0:CAPY1, :, :3] = col
    im[CAPY0:CAPY1, :, 3] = (al * 255).clip(0, 255).astype(np.uint8)
    return Image.fromarray(im, "RGBA")


def sub_lines(t: str) -> list[str]:
    f = font(56)
    if tw(t, f) <= 780:
        return [t]
    ws = t.split()
    best = min(range(1, len(ws)), key=lambda k: abs(tw(" ".join(ws[:k]), f) - tw(" ".join(ws[k:]), f)))
    return [" ".join(ws[:best]), " ".join(ws[best:])]


_LAY: dict = {}


def lay(kind: str, key: str, make, check: bool = True) -> tuple[Path, int, int]:
    h = f"{kind}_{hashlib.md5(key.encode()).hexdigest()[:12]}"
    if h in _LAY:
        return _LAY[h]
    d = LOCAL / "lay"
    fp, meta = d / f"{h}.png", d / f"{h}.json"
    if fp.exists() and meta.exists():
        m = json.loads(meta.read_text())
        _LAY[h] = (fp, m["x"], m["y"])
        return _LAY[h]
    im = make()
    if check and (bad := check_overlay(im)):
        raise RuntimeError(f"текст вне безопасной зоны {bad}: {key[:50]}")
    d.mkdir(parents=True, exist_ok=True)
    x0, y0, x1, y1 = im.getbbox()
    x0, y0 = x0 // 2 * 2, y0 // 2 * 2
    tmp = d / f"{h}.{os.getpid()}.{time.time_ns()}.png"
    im.crop((x0, y0, x1, y1)).save(tmp, compress_level=1)
    try:
        tmp.replace(fp)
        meta.write_text(json.dumps(dict(x=x0, y=y0)))
    except PermissionError:
        tmp.unlink(missing_ok=True)
    _LAY[h] = (fp, x0, y0)
    return _LAY[h]


def phrases(words: list[dict], T: float) -> list[tuple[float, float, str]]:
    """Слова → куски субтитров (≤ 4 слова, ≤ 1,6 с, разрыв на знаке препинания и паузе > 0,3 с)."""
    out, cur = [], []
    for w in words:
        if cur and (len(cur) >= 4 or w["t0"] - cur[-1]["t1"] > 0.3 or w["t1"] - cur[0]["t0"] > 1.6
                    or re.search(r"[.?!,…]$", cur[-1]["w"])):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    res = []
    for p in out:
        a, b = p[0]["t0"], min(T, (p[-1]["t1"] or p[-1]["t0"] + 0.3) + 0.15)
        res.append((round(a, 3), round(b, 3), " ".join(x["w"] for x in p)))
    for k in range(len(res) - 1):
        if res[k][1] > res[k + 1][0]:
            res[k] = (res[k][0], res[k + 1][0], res[k][2])
    return [r for r in res if r[1] - r[0] >= 0.15]


# ----------------------------------------------------------------------------------------------- звук
def read_audio(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def lufs(x: np.ndarray, sr: int = SR) -> float:
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    if len(pw) < blk:
        return -70.0
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


def phone_band(x: np.ndarray) -> np.ndarray:
    from scipy.signal import butter, sosfilt
    sos = butter(4, [320, 3400], btype="band", fs=SR, output="sos")
    return sosfilt(sos, x, axis=0).astype(np.float32)


def limiter(x: np.ndarray, ceil: float = 0.93) -> np.ndarray:
    y = x.copy()
    m = np.abs(y) > 0.7
    y[m] = np.sign(y[m]) * (0.7 + (ceil - 0.7) * np.tanh((np.abs(y[m]) - 0.7) / (ceil - 0.7)))
    return y


# ----------------------------------------------------------------------------------------------- план
def even(v: float) -> int:
    return int(round(v / 2)) * 2


def srcs_of(woman: str) -> tuple[int, ...]:
    return (BURN[woman][0],) if woman in BURN else WOMEN[woman]


def face_pieces(rng: random.Random, woman: str, need: list[int]) -> list[list[dict]] | None:
    """Куски лица для секций (кадры). Сначала все куски исходника вперёд (случайный порядок, кусок ≤ 5 с),
    кончились — те же куски задом наперёд (лица на исходнике всего ~10 с). Кусок ≥ 45 кадров."""
    sh = [(src, a, b) for src in srcs_of(woman) for a, b in shots()[src]]
    res = None
    for _att in range(40):
        res = _pieces_try(rng, sh, need)
        if res and not boomerang(res):
            return res
    return res


def boomerang(secs: list[list[dict]]) -> bool:
    """Стык, где после куска тот же момент идёт обратно (видно как перемотку)."""
    for sec in secs:
        for a, b in zip(sec, sec[1:]):
            la = a["f0"] if a["rev"] else a["f0"] + a["nf"] - 1
            fb = b["f0"] + b["nf"] - 1 if b["rev"] else b["f0"]
            if a["src"] == b["src"] and abs(la - fb) <= 15 and a["rev"] != b["rev"]:
                return True
    return False


def _pieces_try(rng: random.Random, sh: list, need: list[int]) -> list[list[dict]] | None:
    f_, r_ = sh[:], sh[:]
    rng.shuffle(f_)
    rng.shuffle(r_)
    q = [[s_, a_ + rng.randint(0, 12), b_, False] for s_, a_, b_ in f_] + [[s_, a_, b_ - rng.randint(0, 12), True] for s_, a_, b_ in r_]
    out = []
    for nf in need:
        sec, left = [], nf
        while left > 0:
            if not q:
                return None
            src, a, b, rev = q[0]
            avail = b - a
            ln = min(avail, left, rng.randint(100, 150))
            if 0 < left - ln < 45:
                ln = left - 45 if left - 45 >= 45 else left
            if ln < 45 or ln > avail:
                if avail < 45 or ln > avail:
                    q.pop(0)
                    continue
            if rev:
                sec.append(dict(src=src, f0=b - ln, nf=ln, rev=True))
                q[0][2] -= ln
            else:
                sec.append(dict(src=src, f0=a, nf=ln, rev=False))
                q[0][1] += ln
            left -= ln
            if q[0][2] - q[0][1] < 45:
                q.pop(0)
        out.append(sec)
    return out


def make_row(i: int, plat: str, n: int, lid: str | None = None, woman: str | None = None, gid: str | None = None) -> dict:
    rng = random.Random(f"{ID}-{plat}-{n}")
    woman = woman or WSLOTS[(i + i // 20) % len(WSLOTS)]
    burn = woman in BURN
    lids = BURN[woman][1] if burn else ready_lines()
    lid = lid or lids[(i // len(WSLOTS)) % len(lids)]
    ln = line(lid)
    cap = None if burn else (ln["caps"][0] if rng.random() < 0.7 else rng.choice(ln["caps"][1:]))
    tail = rng.uniform(1.2, 2.0)
    T = min(30.0, max(15.0, ln["end"] + tail))
    nf = int(round(T * FPS))
    g = int(round(rng.uniform(1.5, 2.0) * FPS))
    f1 = int(round(rng.uniform(0.34, 0.48) * nf))
    f2 = nf - f1 - g
    sec = None
    for _ in range(8):
        sec = face_pieces(rng, woman, [f1, f2])
        if sec:
            break
        f1 = int(f1 * 0.95)
        f2 = nf - f1 - g
    if not sec:
        raise RuntimeError(f"{woman}: не хватает лица на {T:.1f} с")
    gm = [x for x in GAME if x[0] == gid] if gid else GAME
    wts = [3 if x[5] in ("desk", "near", "tap") else 1 for x in gm]
    gc = rng.choices(gm, wts)[0]
    clip, w0, w1, px_, py_, kind = gc
    gt = rng.uniform(w0, max(w0, w1 - g / FPS - 0.1))
    zg = rng.uniform(1.18, 1.35) if kind == "desk" else rng.uniform(1.0, 1.12)
    mirror = rng.random() < 0.5 and not burn            # родная подпись: без зеркала и приближения
    zf = [rng.uniform(1.0, 1.05), rng.uniform(1.12, 1.2)]
    if rng.random() < 0.5:
        zf = zf[::-1]
    if burn:
        zf = [1.0, 1.0]
    return dict(i=i, plat=plat, n=n, lid=lid, woman=woman, cap=cap, burn=burn, T=round(T, 3), nf=nf, g=g, sec=sec,
                gclip=clip, gt=round(gt, 3), gx=px_, gy=py_, gkind=kind, zg=round(zg, 3), mirror=mirror,
                zf=[round(z, 3) for z in zf], fcy=FACE_CY.get(woman, 860) + rng.randint(-40, 40))


def plan() -> list[dict]:
    rows, i = [], 0
    for pl, n in COUNTS.items():
        for k in range(n):
            rows.append(make_row(i, pl, k))
            i += 1
    return rows


# ----------------------------------------------------------------------------------------------- сборка
def crop_box(z: float, cx: float, cy: float) -> tuple[int, int, int, int] | None:
    if z <= 1.001:
        return None
    w, h = W / z, H / z
    x0 = min(max(0.0, cx - w / 2), W - w)
    y0 = min(max(0.0, cy - h / 2), H - h)
    return even(x0), even(y0), even(w), even(h)


def build(v: dict, dest: Path) -> None:
    ln = line(v["lid"])
    T, nf = v["T"], v["nf"]
    # --- звук
    a = read_audio(ln["wav"])
    end = int(min(len(a), (ln["end"] + 0.35) * SR))
    a = a[:end]
    if ln["phone"]:
        a = phone_band(a)
    fo = int(0.06 * SR)
    a[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    au = np.zeros((int(round(T * SR)), 2), np.float32)
    au[:min(len(a), len(au))] = a[:len(au)]
    lv = lufs(au)
    au *= 10 ** ((-14.0 - lv) / 20)
    au = limiter(au)
    wav = LOCAL / "tmp" / f"{dest.stem}.f32"
    wav.parent.mkdir(parents=True, exist_ok=True)
    au.astype(np.float32).tofile(wav)
    # --- слои
    L_ = []
    if v.get("burn"):
        src = BURN[v["woman"]][0]
        gs = sum(p["nf"] for p in v["sec"][0]) / FPS
        fp, x, y = lay("burn", f"src{src}", lambda: burn_img(src), check=False)
        L_.append((fp, x, y, gs, gs + v["g"] / FPS))
    else:
        fp, x, y = lay("cap", v["cap"], lambda: cap_img(v["cap"]))
        L_.append((fp, x, y, 0, T + 1))
    for a_, b_, t in phrases(ln["words"], T):
        ls = sub_lines(t)
        fp, x, y = lay("sub", t, lambda ls=ls: text_img(ls, 56, cy=SUB_CY, stroke=6))
        L_.append((fp, x, y, a_, b_))
    # --- входы: куски лица, b-roll, слои, звук
    ins, fc, labels, k = [], [], [], 0
    order = [("face", p) for p in v["sec"][0]] + [("game", None)] + [("face", p) for p in v["sec"][1]]
    zi = 0
    for kind, p in order:
        if kind == "face":
            z = v["zf"][zi % 2]
            zi += 1
            cb = crop_box(z, W / 2, v["fcy"])
            ins += ["-ss", f"{max(0.0, (p['f0'] - 0.5) / FPS):.4f}", "-t", f"{p['nf'] / FPS + 0.4:.3f}"]   # середина между кадрами
            fsrc = READY / f"1D_{p['src']:02d}.mp4" if v.get("burn") else CLEAN / f"f{p['src']:02d}.mp4"
            ins += G.gpu_input(fsrc, crop=cb, resize=(W, H) if cb else None)
            mir = (",hflip" if v["mirror"] else "") + (",reverse" if p.get("rev") else "")
            fc.append(f"[{k}:v]setpts=PTS-STARTPTS,fps={FPS},trim=end_frame={p['nf']},setpts=PTS-STARTPTS,setsar=1"
                      f"{mir},format=yuv420p[p{k}]")
        else:
            cb = crop_box(v["zg"], v["gx"] * W, v["gy"] * H)
            ins += ["-ss", f"{v['gt']:.3f}", "-t", f"{v['g'] / FPS + 0.4:.3f}"]
            ins += G.gpu_input(PX / f"{v['gclip']}.mp4", crop=cb, resize=(W, H) if cb else None)
            fc.append(f"[{k}:v]setpts=PTS-STARTPTS,fps={FPS},trim=end_frame={v['g']},setpts=PTS-STARTPTS,setsar=1,"
                      f"format=yuv420p[p{k}]")
        labels.append(f"[p{k}]")
        k += 1
    fc.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0,settb=1/{FPS},setpts=N[b0]")
    nin = k
    for fp, *_ in L_:
        ins += ["-i", str(fp)]
    i_au = nin + len(L_)
    ins += ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(wav)]
    cur = "b0"
    for j, (fp, x, y, a_, b_) in enumerate(L_):
        en = "" if a_ <= 0 and b_ >= T else f":enable='between(t,{a_:.3f},{b_ - 0.001:.3f})'"
        fc.append(f"[{cur}][{nin + j}:v]overlay={x}:{y}{en}[o{j}]")
        cur = f"o{j}"
    fc.append(f"[{cur}]format=yuv420p[v]")
    part = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-filter_complex_threads", "2", *ins, "-filter_complex", ";".join(fc),
           "-map", "[v]", "-map", f"{i_au}:a", "-frames:v", str(nf), "-r", str(FPS), *NVENC, "-c:a", "aac", "-b:a", "192k",
           "-ar", "48000", *G.CLEAN, str(part)]
    err = ""
    try:
        for att in range(2):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            err = r.stderr[-600:]
            if r.returncode == 0 and nframes(part) == nf:
                break
            time.sleep(1 + att)
        else:
            raise RuntimeError(f"{dest.name}: ffmpeg {err}")
    finally:
        wav.unlink(missing_ok=True)
    if bad := inherent(v, G.bad_frames(part)):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: плохие кадры {bad[:5]}")
    if bad := frame_check(v, part):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name}: кадры не по плану {bad[:5]} (всего {len(bad)})")
    part.replace(dest)


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().strip(",") or 0)
    except ValueError:
        return 0


def out_path(v: dict) -> Path:
    pl = v["plat"]
    return ROOT / "output" / f"{ID}_idlebank_{pl}_{COUNTS[pl]}" / f"{ID}_idlebank_{pl.lower()}_{v['n'] + 1:04d}.mp4"


TESTS = [("C1", "s01", "R14"), ("K4", "s07", "R11"), ("C2", "s03", "R10"), ("R06", "s08", "R09"),
         ("K1", "s04", "R13"), ("C4", "s05", "R18"), ("R07", "s10", "R12"), ("K5", "s06", "R15")]


def test() -> int:
    from concurrent.futures import ThreadPoolExecutor
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rows = [make_row(900 + j, "TT", 900 + j, lid, wm, gid) for j, (lid, wm, gid) in enumerate(TESTS)]

    def one(v):
        dest = out / f"{ID}_test_{v['i'] - 899:02d}_{v['lid']}_{v['woman']}_{v['gclip']}.mp4"
        t1 = time.time()
        try:
            build(v, dest)
        except Exception as e:  # noqa: BLE001
            return f"ОШИБКА {dest.name}: {str(e)[-400:]}"
        return f"{dest.name}: {v['T']:.1f} с, {time.time() - t1:.0f} с сборки"
    with ThreadPoolExecutor(3) as ex:
        for s in ex.map(one, rows):
            print(s, flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from concurrent.futures import ThreadPoolExecutor
    from core.farm_node import Claims, Progress
    rr = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2667_ibt_listen.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        err = ""
        for _att in range(3):
            try:
                build(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                err = str(e)[-300:]
        else:
            try:
                cl.drop(key)
            except OSError:
                pass
            print("ошибка", key, err, flush=True)
            return
        for _att in range(5):
            try:
                cl.done(key)
                break
            except OSError:
                time.sleep(3)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"POST-{ID} Kolibri · слушаю коллегу: сборка", len(list(cl.d.glob("*.done"))), len(rr))

    if reverse:
        rr = rr[::-1]
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rr))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.test:
        return test()
    if a.batch:
        return batch(a.jobs, a.reverse)
    rows = plan()
    from collections import Counter
    print("строк", len(rows), Counter(r["lid"] for r in rows), Counter(r["woman"] for r in rows),
          Counter(r["gclip"] for r in rows).most_common(6), "длина", min(r["T"] for r in rows), max(r["T"] for r in rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
