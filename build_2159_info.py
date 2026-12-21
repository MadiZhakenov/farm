#!/usr/bin/env python3
"""POST-2159 · Harbor Gateway — новый визуал для ТЗ 2127 (10.12): инфографика во весь экран, без ведущего.

Озвучка — ElevenLabs из 2127 (downloads/2127/vo, A1–A3 × M/F, слова whisper — кэш рядом). Кадр: тема (фон + узор),
кикер, заголовок сцены, крупная инфографика сцены (расстояние 400 ft, карта DAAC, элемент Cl, 48 клеток, чек-лист,
три способа оповещения, календарь 10 дек), субтитры фразами, полоса прогресса. Всё в рамке 9:16 (x 140–940, y 200–1540).

Скорость: слои рисуются PIL один раз на ролик → тензоры на видеокарте (torch, half), кадр склеивается там же
(сдвиг/прозрачность/проявление по маске/наезд на фото/счётчик), сырые rgb24 → NVENC. Ноутбук — та же очередь
(Claims, --reverse), torch xpu/cpu, Quick Sync через core.hw.

  python build_2159_info.py --test                 → 3 теста (output/_work/2159/test)
  python build_2159_info.py --batch --jobs 4       → output/2159_harbor_gateway_TT_350
"""
from __future__ import annotations

import argparse
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2127_motion as M  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

W, H, FPS = 1080, 1920, 30
WORK = ROOT / "output" / "_work" / "2159"
EMO = WORK / "emoji"
PH = ROOT / "motion2127" / "photos"
FOLDER = "2159_harbor_gateway_TT_350"
COUNTS = {"A1": 117, "A2": 117, "A3": 116}
LEAD = 0.35
F_DIR = ROOT / "fonts"
FONT = dict(anton=F_DIR / "cand1390" / "Anton-Regular.ttf", bebas=F_DIR / "bebas" / "BebasNeue-Regular.ttf",
            barlow=F_DIR / "cand1390" / "BarlowCondensed-SemiBold.ttf", interb=F_DIR / "inter" / "Inter-Bold.ttf",
            intersb=F_DIR / "inter" / "Inter-SemiBold.ttf", interm=F_DIR / "inter" / "Inter-Medium.ttf",
            tt=F_DIR / "TikTokSans-Bold.ttf")
HEADF = ["anton", "bebas", "interb", "barlow"]
THEMES = [
    dict(bg=(246, 242, 234), ink=(22, 24, 30), acc=(232, 93, 4), acc2=(18, 94, 140), card=(255, 255, 255), mute=(112, 110, 118), on=(255, 255, 255)),
    dict(bg=(13, 24, 44), ink=(244, 246, 250), acc=(255, 196, 0), acc2=(96, 172, 255), card=(26, 42, 70), mute=(160, 174, 198), on=(13, 24, 44)),
    dict(bg=(234, 243, 240), ink=(16, 38, 33), acc=(0, 146, 108), acc2=(226, 84, 60), card=(255, 255, 255), mute=(92, 112, 106), on=(255, 255, 255)),
    dict(bg=(255, 246, 214), ink=(26, 26, 26), acc=(214, 38, 56), acc2=(40, 40, 40), card=(255, 255, 255), mute=(110, 100, 80), on=(255, 255, 255)),
    dict(bg=(18, 18, 20), ink=(250, 250, 250), acc=(176, 255, 20), acc2=(255, 96, 64), card=(36, 36, 40), mute=(150, 150, 158), on=(18, 18, 20)),
    dict(bg=(231, 237, 250), ink=(14, 24, 62), acc=(40, 92, 232), acc2=(240, 120, 30), card=(255, 255, 255), mute=(90, 100, 130), on=(255, 255, 255)),
]
PATTERNS = ["grid", "dots", "lines", "plain"]
CAPS = ["pill", "plain", "under"]
KICKERS = ["HARBOR GATEWAY · LOS ANGELES", "HARBOR GATEWAY · LA", "DEL AMO BLVD · HARBOR GATEWAY"]

SCENES = {   # (фраза начала, заголовок, варианты инфографики)
    "A1": [("what’s 400 feet", "What’s 400 feet from a kids’ club?", ["dist", "map", "club"]),
           ("a facility that", "A facility that handles chlorine.", ["element", "cl2"]),
           ("if there were", "How would families nearby find out?", ["alerts"]),
           ("that’s one question", "Bring your question.", ["cal"])],
    "A2": [("forty-eight", "48 fire code violations.", ["dots"]),
           ("that’s what local", "Found at Jones Chemicals.", ["facility", "map"]),
           ("the question now", "What’s been fixed?", ["check"]),
           ("on december 10", "Ask at the town hall.", ["cal"])],
    "A3": [("if there were", "Would you get a text?", ["alerts"]),
           ("in harbor gateway", "How would alerts work?", ["dist", "map", "sign"]),
           ("committee’s december", "Ask on December 10.", ["cal"])],
}
ALERT_CUES = {"A1": [None, None, None], "A3": [None, "siren", "neighbor"]}
CHECK_CUES = ["what’s been", "fixed"]
BOX = (140, 600, 940, 1250)
ORIGIN = {"daac_map.jpg": (0.75, 0.6), "hg_sign.jpg": (0.5, 0.45), "cl2_tankcar.jpg": (0.35, 0.6)}                     # инфографика
CAP_Y = 1300


# ---------------- PIL: шрифты, текст, эмодзи ----------------
_FC: dict = {}


def font(name: str, px: int) -> ImageFont.FreeTypeFont:
    k = (name, px)
    if k not in _FC:
        _FC[k] = ImageFont.truetype(str(FONT[name]), px)
    return _FC[k]


def emoji(key: str, px: int) -> Image.Image:
    return Image.open(EMO / f"{key}.png").convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)


def rgba(c, a=255):
    return (*c[:3], a)


def text_img(txt: str, f: ImageFont.FreeTypeFont, fill, spacing: int = 6, align: str = "center") -> Image.Image:
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    l, t, r, b = (int(round(v)) for v in d.multiline_textbbox((0, 0), txt, font=f, spacing=spacing, align=align))
    im = Image.new("RGBA", (r - l + 4, b - t + 4), (0, 0, 0, 0))
    ImageDraw.Draw(im).multiline_text((2 - l, 2 - t), txt, font=f, fill=fill, spacing=spacing, align=align)
    return im


def wrap(txt: str, f, width: int) -> str:
    words, lines, cur = txt.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if f.getlength(t) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return "\n".join(lines)


def rounded(im: Image.Image, r: int) -> Image.Image:
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), r, fill=255)
    im = im.convert("RGBA")
    im.putalpha(Image.fromarray(np.minimum(np.asarray(im.getchannel("A")), np.asarray(m))))
    return im


def card(w: int, h: int, th: dict, r: int = 28, fill=None, border=None) -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), r, fill=rgba(fill or th["card"]), outline=rgba(border) if border else None,
                        width=4 if border else 0)
    return im


def shadowed(im: Image.Image, blur: int = 18, op: int = 60, dy: int = 10) -> tuple[Image.Image, int]:
    pad = blur * 2
    out = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad + dy), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    a = Image.new("L", out.size, 0)
    a.paste(im.getchannel("A").point(lambda v: v * op // 255), (pad, pad + dy))
    sh.putalpha(a.filter(ImageFilter.GaussianBlur(blur)))
    out = Image.alpha_composite(out, sh)
    out.alpha_composite(im, (pad, pad))
    return out, pad


# ---------------- слой ----------------
class L:
    """Слой: картинка RGBA в точке (x, y), видна [t0, t1); вход anim за 0.35 с; reveal — проявление по карте порядка;
    kb — наезд на фото; seq — смена картинок (счётчик)."""

    def __init__(self, im, x, y, t0, t1, anim="up", reveal=None, kb=None, seq=None):
        self.im, self.x, self.y, self.t0, self.t1, self.anim = im, int(x), int(y), t0, t1, anim
        self.reveal, self.kb, self.seq = reveal, kb, seq


def put(layers, im, x, y, t0, t1, anim="up", shadow=False, **kw):
    if shadow:
        im, p = shadowed(im)
        x, y = x - p, y - p
    layers.append(L(im, x, y, t0, t1, anim, **kw))


# ---------------- инфографика сцен ----------------
def head_block(th, txt, fname, align):
    fx = font(fname, 10)
    px = {"anton": 98, "bebas": 120, "interb": 78, "barlow": 104}[fname]
    while True:
        f = font(fname, px)
        t = wrap(txt.upper() if fname in ("anton", "bebas", "barlow") else txt, f, 780)
        if t.count("\n") <= 1 or px < 50:
            break
        px -= 4
    del fx
    return text_img(t, f, rgba(th["ink"]), spacing=int(px * 0.12), align=align)


def v_dist(th, a, b, ly, rng):
    x0, y0, x1, y1 = BOX
    for i, (emk, name, sub) in enumerate([("1f3c0", "Boys & Girls Club", "Harbor Gateway"),
                                          ("1f3ed", "Jones Chemicals", "Handles chlorine")]):
        c = card(330, 300, th)
        d = ImageDraw.Draw(c)
        c.alpha_composite(emoji(emk, 112), (109, 34))
        d.text((165, 186), name, font=font("interb", 34), fill=rgba(th["ink"]), anchor="mm")
        d.text((165, 232), sub, font=font("interm", 28), fill=rgba(th["mute"]), anchor="mm")
        put(ly, c, x0 + 40 + i * 400, y0 + 10, a + 0.05 + i * 0.15, b, "up", shadow=True)
    # размерная линия, проявляется слева направо
    lw_, lh_ = 720, 70
    ln = Image.new("RGBA", (lw_, lh_), (0, 0, 0, 0))
    d = ImageDraw.Draw(ln)
    d.line((8, 35, lw_ - 8, 35), fill=rgba(th["acc"]), width=10)
    for xx in (8, lw_ - 8):
        d.line((xx, 8, xx, 62), fill=rgba(th["acc"]), width=10)
    order = np.tile(np.linspace(0, 1, lw_, dtype=np.float32), (lh_, 1))
    put(ly, ln, (W - lw_) // 2, y0 + 360, a + 0.45, b, "fade", reveal=(order, a + 0.45, a + 1.25))
    nums = [text_img(f"{v}", font("anton", 190), rgba(th["ink"])) for v in range(0, 401, 5)]
    put(ly, nums[-1], 0, y0 + 440, a + 0.4, b, "fade", seq=(nums, a + 0.45, a + 1.35))
    lab = text_img("FEET  ·  ≈120 METERS", font("intersb", 36), rgba(th["mute"]))
    put(ly, lab, (W - lab.width) // 2, y0 + 670, a + 0.9, b, "up")


def v_photo(th, a, b, ly, rng, img, title, credit, badge=None):
    x0, y0, x1, y1 = BOX
    src = ImageOps.exif_transpose(Image.open(PH / img)).convert("RGB")
    bw, bh = x1 - x0, 560
    k = max(bw * 1.25 / src.width, bh * 1.25 / src.height)
    src = src.resize((int(src.width * k), int(src.height * k)), Image.Resampling.LANCZOS)
    z0, z1 = (1.18, 1.0) if rng.random() < 0.5 else (1.0, 1.15)
    put(ly, src, x0, y0, a, b, "up", kb=(bw, bh, z0, z1, 34, ORIGIN.get(img, (0.5, 0.5))))
    t = text_img(title, font("interb", 40), rgba(th["on"]))
    chip = card(t.width + 48, t.height + 30, th, r=22, fill=th["acc"])
    chip.alpha_composite(t, (24, 15))
    put(ly, chip, x0 + 26, y0 + bh - chip.height - 26, a + 0.5, b, "up")
    if badge:
        bt = text_img(badge, font("interb", 54), rgba(th["acc"]))
        bc = card(bt.width + 56, bt.height + 36, th, r=24)
        bc.alpha_composite(bt, (28, 18))
        put(ly, bc, x1 - bc.width - 24, y0 + 24, a + 0.8, b, "pop", shadow=True)
    cr = text_img(credit, font("interm", 24), rgba(th["mute"]))
    put(ly, cr, x0 + 4, y0 + bh + 16, a + 0.4, b, "fade")


def v_element(th, a, b, ly, rng):
    x0, y0, x1, y1 = BOX
    s = 400
    tile = card(s, s, th, r=30, border=th["acc"])
    d = ImageDraw.Draw(tile)
    d.text((34, 26), "17", font=font("interb", 52), fill=rgba(th["mute"]))
    d.text((s // 2, s // 2 + 6), "Cl", font=font("interb", 190), fill=rgba(th["ink"]), anchor="mm")
    d.text((s // 2, s - 52), "Chlorine", font=font("intersb", 44), fill=rgba(th["acc"]), anchor="mm")
    put(ly, tile, (W - s) // 2, y0, a + 0.1, b, "pop", shadow=True)
    for i, (k, v) in enumerate([("Formula", "Cl₂ · a gas at room temperature"), ("Handled at", "Jones Chemicals · Harbor Gateway")]):
        t1 = text_img(k.upper(), font("interb", 26), rgba(th["acc"]))
        t2 = text_img(v, font("intersb", 34), rgba(th["ink"]))
        c = card(780, 108, th, r=22)
        c.alpha_composite(t1, (30, 16))
        c.alpha_composite(t2, (30, 56))
        put(ly, c, x0 + 10, y0 + 440 + i * 128, a + 0.45 + i * 0.2, b, "left", shadow=True)


def v_alerts(th, a, b, ly, rng, cues):
    x0, y0, x1, y1 = BOX
    items = [("1f4f1", "A text?"), ("1f6a8", "A siren?"), ("1f5e3-fe0f", "A neighbor?")]
    for i, (ek, t) in enumerate(items):
        c = card(800, 180, th)
        d = ImageDraw.Draw(c)
        c.alpha_composite(emoji(ek, 112), (34, 34))
        d.text((178, 90), t, font=font("interb", 64), fill=rgba(th["ink"]), anchor="lm")
        d.ellipse((800 - 150, 30, 800 - 30, 150), fill=rgba(th["acc"]))
        d.text((800 - 90, 92), "?", font=font("interb", 84), fill=rgba(th["on"]), anchor="mm")
        ta = cues[i] if cues and cues[i] is not None else a + 0.15 + i * 0.55
        put(ly, c, x0, y0 + i * 212, ta, b, "pop", shadow=True)


def v_dots(th, a, b, ly, rng):
    x0, y0, x1, y1 = BOX
    nums = [text_img(f"{v}", font("anton", 200), rgba(th["acc"])) for v in range(49)]
    put(ly, nums[-1], 0, y0 - 10, a, b, "fade", seq=(nums, a + 0.1, a + 1.2))
    lab = text_img("fire code violations · local reporting", font("interb", 40), rgba(th["ink"]))
    put(ly, lab, (W - lab.width) // 2, y0 + 240, a + 0.2, b, "up")
    cols, sz, gap = 8, 56, 12
    gw = cols * sz + (cols - 1) * gap
    gh = 6 * sz + 5 * gap
    empty = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    full = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    order = np.ones((gh, gw), np.float32)
    de, df = ImageDraw.Draw(empty), ImageDraw.Draw(full)
    for n in range(48):
        r_, c_ = divmod(n, cols)
        bx, by = c_ * (sz + gap), r_ * (sz + gap)
        de.rounded_rectangle((bx, by, bx + sz, by + sz), 14, outline=rgba(th["mute"], 120), width=4)
        df.rounded_rectangle((bx, by, bx + sz, by + sz), 14, fill=rgba(th["acc"]))
        order[by:by + sz + 1, bx:bx + sz + 1] = n / 48
    put(ly, empty, (W - gw) // 2, y0 + 310, a + 0.05, b, "fade")
    put(ly, full, (W - gw) // 2, y0 + 310, a + 0.1, b, "fade", reveal=(order, a + 0.1, a + 1.2))


def v_facility(th, a, b, ly, rng):
    x0, y0, x1, y1 = BOX
    c = card(800, 560, th)
    d = ImageDraw.Draw(c)
    c.alpha_composite(emoji("1f3ed", 170), (315, 50))
    d.text((400, 290), "Jones Chemicals", font=font("interb", 66), fill=rgba(th["ink"]), anchor="mm")
    d.text((400, 356), "Harbor Gateway · inside LA city limits", font=font("interm", 32), fill=rgba(th["mute"]), anchor="mm")
    d.rounded_rectangle((120, 420, 680, 500), 40, fill=rgba(th["acc"]))
    d.text((400, 460), "Inspected earlier this year", font=font("interb", 34), fill=rgba(th["on"]), anchor="mm")
    put(ly, c, x0, y0, a + 0.05, b, "up", shadow=True)
    s = text_img("Source: local reporting", font("interm", 26), rgba(th["mute"]))
    put(ly, s, x0 + 4, y0 + 580, a + 0.5, b, "fade")


def v_check(th, a, b, ly, rng, cues):
    x0, y0, x1, y1 = BOX
    rows = [("48 violations found", "2705", "Earlier this year"), ("Fixed since then", "2753", "?"), ("Still open", "2753", "?")]
    for i, (t, ek, s) in enumerate(rows):
        c = card(800, 170, th, border=th["acc"] if i == 0 else None)
        d = ImageDraw.Draw(c)
        c.alpha_composite(emoji(ek, 96), (36, 37))
        d.text((160, 66), t, font=font("interb", 50), fill=rgba(th["ink"]), anchor="lm")
        d.text((160, 120), s if s != "?" else "What’s been fixed?", font=font("interm", 30), fill=rgba(th["mute"]), anchor="lm")
        ta = a + 0.15 if i == 0 else (cues[i - 1] if cues and cues[i - 1] is not None else a + 0.4 + i * 0.5)
        put(ly, c, x0, y0 + i * 200, ta, b, "left", shadow=True)


def v_cal(th, a, b, ly, rng):
    x0, y0, x1, y1 = BOX
    cw, ch = 440, 420
    c = card(cw, ch, th, r=34)
    d = ImageDraw.Draw(c)
    d.rounded_rectangle((0, 0, cw - 1, 110), 34, fill=rgba(th["acc"]))
    d.rectangle((0, 70, cw - 1, 110), fill=rgba(th["acc"]))
    d.text((cw // 2, 56), "DECEMBER", font=font("interb", 50), fill=rgba(th["on"]), anchor="mm")
    d.text((cw // 2, 250), "10", font=font("anton", 220), fill=rgba(th["ink"]), anchor="mm")
    d.text((cw // 2, 376), "THURSDAY", font=font("intersb", 36), fill=rgba(th["mute"]), anchor="mm")
    put(ly, c, (W - cw) // 2, y0, a + 0.05, b, "pop", shadow=True)
    rows = [("1f5e3-fe0f", "Town hall · Del Amo Action Committee"), ("1f4cd", "The Enclave · Gardena")]
    for i, (ek, t) in enumerate(rows):
        r = card(800, 96, th, r=24)
        r.alpha_composite(emoji(ek, 60), (26, 18))
        ImageDraw.Draw(r).text((104, 48), t, font=font("intersb", 36), fill=rgba(th["ink"]), anchor="lm")
        put(ly, r, x0, y0 + ch + 30 + i * 112, a + 0.5 + i * 0.25, b, "left", shadow=True)


def visual(kind, th, a, b, ly, rng, sid, ws):
    def cue_list(phs):
        out = []
        for p in phs:
            if p is None:
                out.append(None)
                continue
            try:
                out.append(ws[M.find(ws, p, 0)][0] + LEAD)
            except KeyError:
                out.append(None)
        return out
    if kind == "dist":
        v_dist(th, a, b, ly, rng)
    elif kind == "map":
        v_photo(th, a, b, ly, rng, "daac_map.jpg", "Boys & Girls Club · Jones Chemicals",
                "Site map: Del Amo Action Committee · imagery: Esri", badge="≈400 FT")
    elif kind == "club":
        v_photo(th, a, b, ly, rng, "club.jpg", "Cheryl Green Boys & Girls Club", "Photo: Random Lengths News",
                badge="400 FT")
    elif kind == "sign":
        v_photo(th, a, b, ly, rng, "hg_sign.jpg", "Harbor Gateway · Los Angeles",
                "Photo: Jengod / Wikimedia Commons, CC BY-SA 4.0")
    elif kind == "cl2":
        v_photo(th, a, b, ly, rng, "cl2_tankcar.jpg", "Chlorine", "File photo, not at the site · NIOSH / CDC, public domain",
                badge="Cl₂")
    elif kind == "element":
        v_element(th, a, b, ly, rng)
    elif kind == "alerts":
        v_alerts(th, a, b, ly, rng, cue_list(ALERT_CUES.get(sid, [None] * 3)))
    elif kind == "dots":
        v_dots(th, a, b, ly, rng)
    elif kind == "facility":
        v_facility(th, a, b, ly, rng)
    elif kind == "check":
        v_check(th, a, b, ly, rng, cue_list(CHECK_CUES))
    elif kind == "cal":
        v_cal(th, a, b, ly, rng)


# ---------------- план ролика ----------------
def captions(ws: list) -> list:
    """Фразы ≤ 18 знаков / 3 слова, разрыв после знака препинания."""
    out, cur, t0 = [], [], None
    for i, (a, b, w) in enumerate(ws):
        if not cur:
            t0 = a
        cur.append(w)
        s = " ".join(cur)
        if w[-1] in ".,?!" or len(s) >= 14 or len(cur) >= 3 or i == len(ws) - 1:
            out.append([t0 + LEAD, b + LEAD, s])
            cur = []
    for k in range(len(out) - 1):
        out[k][1] = out[k + 1][0]
    return out


def plan(sid: str, var: int) -> dict:
    rng = random.Random(f"2159-{sid}-{var}")
    vkey = f"{sid}_{'F' if var % 2 else 'M'}"
    ws = M.aligned(vkey)
    dur = M.vo_dur(vkey) + LEAD + 0.8
    scenes, pos = [], 0
    for i, (ph, head, kinds) in enumerate(SCENES[sid]):
        j = M.find(ws, ph, pos)
        pos = j
        scenes.append(dict(t0=0.0 if i == 0 else ws[j][0] + LEAD - 0.15, head=head, kind=kinds[(var // 2) % len(kinds)]))
    for i, s in enumerate(scenes):
        s["t1"] = scenes[i + 1]["t0"] if i + 1 < len(scenes) else dur
    return dict(sid=sid, var=var, vkey=vkey, dur=dur, ws=ws, scenes=scenes, caps=captions(ws),
                th=THEMES[rng.randrange(len(THEMES))], pat=rng.choice(PATTERNS), hf=rng.choice(HEADF),
                cap=rng.choice(CAPS), kick=rng.choice(KICKERS), align=rng.choice(["left", "center"]), seed=rng.randrange(10 ** 9))


def background(p: dict) -> Image.Image:
    th = p["th"]
    im = Image.new("RGBA", (W, H), rgba(th["bg"]))
    d = ImageDraw.Draw(im)
    lc = (*th["ink"], 16)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    do = ImageDraw.Draw(ov)
    if p["pat"] == "grid":
        for x in range(0, W, 60):
            do.line((x, 0, x, H), fill=lc, width=2)
        for y in range(0, H, 60):
            do.line((0, y, W, y), fill=lc, width=2)
    elif p["pat"] == "dots":
        for x in range(30, W, 48):
            for y in range(30, H, 48):
                do.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(*th["ink"], 30))
    elif p["pat"] == "lines":
        for y in range(0, H, 36):
            do.line((0, y, W, y), fill=(*th["ink"], 12), width=2)
    im.alpha_composite(ov)
    # кикер
    k = text_img(p["kick"], font("interb", 30), rgba(th["acc"]))
    d.rectangle((150, 222, 168, 240), fill=rgba(th["acc"]))
    im.alpha_composite(k, (182, 214))
    ov2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(ov2)
    d2.line((150, 266, 930, 266), fill=rgba(th["ink"], 60), width=3)
    d2.rounded_rectangle((150, 1522, 930, 1532), 5, fill=rgba(th["ink"], 40))   # дорожка прогресса
    im.alpha_composite(ov2)
    return im


def cap_img(p: dict, txt: str) -> Image.Image:
    th = p["th"]
    f = font("tt", 64)
    t = text_img(wrap(txt, f, 760), f, rgba(th["on"] if p["cap"] == "pill" else th["ink"]), spacing=8)
    if p["cap"] == "pill":
        c = card(t.width + 56, t.height + 34, th, r=26, fill=th["acc"])
        c.alpha_composite(t, (28, 17))
        return c
    if p["cap"] == "under":
        c = Image.new("RGBA", (t.width + 10, t.height + 26), (0, 0, 0, 0))
        c.alpha_composite(t, (5, 0))
        ImageDraw.Draw(c).rounded_rectangle((5, t.height + 6, t.width + 5, t.height + 20), 7, fill=rgba(th["acc"]))
        return c
    return t


def layers(p: dict) -> list:
    th, rng = p["th"], random.Random(p["seed"])
    ly: list = []
    for s in p["scenes"]:
        a, b = s["t0"], s["t1"]
        hb = head_block(th, s["head"], p["hf"], p["align"])
        hx = 150 if p["align"] == "left" else (W - hb.width) // 2
        put(ly, hb, hx, 300 + max(0, (250 - hb.height) // 2), a, b, "up")
        visual(s["kind"], th, a, b, ly, rng, p["sid"], p["ws"])
    for a, b, txt in p["caps"]:
        ci = cap_img(p, txt)
        put(ly, ci, (W - ci.width) // 2, CAP_Y + max(0, (180 - ci.height) // 2), a, b, "cap")
    return ly


# ---------------- видеокарта: склейка кадров ----------------
def _ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def frames(p: dict, nf: int, dev):
    import torch
    import torch.nn.functional as F
    dt = torch.float16 if dev.type in ("cuda", "xpu") else torch.float32

    def T(im: Image.Image):
        a = torch.from_numpy(np.array(im.convert("RGBA"))).to(dev).permute(2, 0, 1).to(dt) / 255
        a[:3] *= a[3:4]
        return a

    bg = T(background(p))[:3].contiguous()
    acc = torch.tensor([c / 255 for c in p["th"]["acc"]], device=dev, dtype=dt).view(3, 1, 1)
    gl = []
    for l_ in layers(p):
        g = dict(L=l_)
        if l_.kb:
            bw, bh, z0, z1, r, _org = l_.kb
            g["src"] = torch.from_numpy(np.array(l_.im.convert("RGB"))).to(dev).permute(2, 0, 1).to(dt) / 255
            m = Image.new("L", (bw, bh), 0)
            ImageDraw.Draw(m).rounded_rectangle((0, 0, bw - 1, bh - 1), r, fill=255)
            g["mask"] = torch.from_numpy(np.asarray(m)).to(dev).to(dt)[None] / 255
            g["w"], g["h"] = bw, bh
        elif l_.seq:
            g["seq"] = [T(i) for i in l_.seq[0]]
        else:
            g["t"] = T(l_.im)
        if l_.reveal is not None:
            g["ord"] = torch.from_numpy(l_.reveal[0]).to(dev).to(dt)[None]
        gl.append(g)

    def blend(out, src, x, y):                       # src: 4×h×w premultiplied
        h, w = src.shape[1:]
        X0, Y0, X1, Y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
        if X0 >= X1 or Y0 >= Y1:
            return
        s = src[:, Y0 - y:Y1 - y, X0 - x:X1 - x]
        r = out[:, Y0:Y1, X0:X1]
        r.mul_(1 - s[3:4]).add_(s[:3])

    ar, ag, ab = [c / 255 for c in p["th"]["acc"]]
    bar = (round(16 + 65.481 * ar + 128.553 * ag + 24.966 * ab), round(128 - 37.797 * ar - 74.203 * ag + 112.0 * ab),
           round(128 + 112.0 * ar - 93.786 * ag - 18.214 * ab))
    YS, CS = W * H, (W // 2) * (H // 2)

    def ops_at(t):
        """Что рисуется в момент t: (слой, прозрачность, сдвиг, масштаб, доп.) — одинаковый ключ = тот же кадр."""
        ops = []
        for gi, g in enumerate(gl):
            l_ = g["L"]
            if not (l_.t0 - 0.001 <= t < l_.t1):
                continue
            kin = _ease((t - l_.t0) / (0.12 if l_.anim == "cap" else 0.35))
            kout = 1.0 if l_.anim == "cap" else 1 - _ease((t - (l_.t1 - 0.18)) / 0.18)
            al = round(min(kin, kout) * 255)
            if al <= 1:
                continue
            dx = dy = 0
            sc = 1000
            if l_.anim == "up":
                dy = int((1 - kin) * 46)
            elif l_.anim == "left":
                dx = int((1 - kin) * 60)
            elif l_.anim == "pop":
                sc = round((0.86 + 0.14 * kin) * 1000)
            elif l_.anim == "cap":
                dy = int((1 - kin) * 14)
            ex = None
            if l_.kb:
                _bw, _bh, z0, z1, _r, _o = l_.kb
                ex = round((z0 + (z1 - z0) * min(1.0, max(0.0, (t - l_.t0) / max(0.5, l_.t1 - l_.t0)))) * 10000)
            elif l_.seq:
                seq, ta, tb = l_.seq
                ex = min(len(seq) - 1, int(round(_ease((t - ta) / max(0.01, tb - ta)) * (len(seq) - 1))))
            elif "ord" in g:
                _o, ta, tb = l_.reveal
                ex = round(min(1.05, max(-0.05, (t - ta) / max(0.01, tb - ta))) * 400)
            ops.append((gi, al, dx, dy, sc, ex))
        return tuple(ops)

    def compose(ops):
        out = bg.clone()
        for gi, al8, dx, dy, sc, ex in ops:
            g = gl[gi]
            l_ = g["L"]
            al = al8 / 255
            if l_.kb:
                bw, bh, _z0, _z1, _r, (ox, oy) = l_.kb
                z = ex / 10000
                sh_, sw_ = g["src"].shape[1:]
                base = min(sw_ / bw, sh_ / bh) / z
                ch_, cw_ = bh * base, bw * base
                cy, cx = (sh_ - ch_) * oy, (sw_ - cw_) * ox
                crop = g["src"][:, int(cy):int(cy + ch_), int(cx):int(cx + cw_)]
                img = F.interpolate(crop[None].float(), size=(bh, bw), mode="bilinear", align_corners=False)[0].to(dt)
                src = torch.cat([img * g["mask"], g["mask"]], 0)
            elif l_.seq:
                src = g["seq"][ex]
                blend(out, src * al, (W - src.shape[2]) // 2, l_.y + dy)
                continue
            else:
                src = g["t"]
            if "ord" in g:
                src = src * (((ex / 400) - g["ord"]) * 40 + 1).clamp(0, 1)
            if sc != 1000:
                h0, w0 = src.shape[1:]
                h1, w1 = max(2, int(h0 * sc / 1000)), max(2, int(w0 * sc / 1000))
                src = F.interpolate(src[None].float(), size=(h1, w1), mode="bilinear", align_corners=False)[0].to(dt)
                dx += (w0 - w1) // 2
                dy += (h0 - h1) // 2
            blend(out, src * al if al8 < 255 else src, l_.x + dx, l_.y + dy)
        # RGB → YUV 4:2:0 (BT.601, ограниченный диапазон — как swscale по умолчанию) прямо на видеокарте
        o = out.clamp(0, 1).float()
        y_ = 16 + 65.481 * o[0] + 128.553 * o[1] + 24.966 * o[2]
        sm = F.avg_pool2d(o[None], 2)[0]
        u_ = 128 - 37.797 * sm[0] - 74.203 * sm[1] + 112.0 * sm[2]
        v_ = 128 + 112.0 * sm[0] - 93.786 * sm[1] - 18.214 * sm[2]
        return torch.cat([y_.flatten(), u_.flatten(), v_.flatten()]).round_().clamp_(0, 255).to(torch.uint8)

    buf, key, base_ = [], None, None
    for f in range(nf):
        t = f / FPS
        k = ops_at(t)
        if k != key:                                  # кадр поменялся — собрать заново, иначе тот же
            key, base_ = k, compose(k)
        fr = base_.clone()
        pw = int(780 * min(1.0, t / p["dur"]))
        if pw > 2:                                    # полоса прогресса — прямо в Y/U/V
            fr[:YS].view(H, W)[1522:1533, 150:150 + pw] = bar[0]
            fr[YS:YS + CS].view(H // 2, W // 2)[761:767, 75:75 + pw // 2] = bar[1]
            fr[YS + CS:].view(H // 2, W // 2)[761:767, 75:75 + pw // 2] = bar[2]
        buf.append(fr)
        if len(buf) == 24 or f == nf - 1:
            yield torch.stack(buf).cpu().numpy().tobytes()
            buf = []


def device():
    import torch
    try:
        from core import hw
        d = hw.device()
        return torch.device(d)
    except Exception:  # noqa: BLE001
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def render(p: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    nf = int(round(p["dur"] * FPS))
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{os.getpid()}.part.mp4"
    vk = p["vkey"]
    af = (f"[1:a]adelay={int(LEAD * 1000)}|{int(LEAD * 1000)},apad,atrim=0:{p['dur']:.3f},"
          f"volume={M.vo_gain(vk):.2f}dB,alimiter=limit=0.89:level=0,aresample=44100[aud]")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-framerate", str(FPS),
           "-i", "-", "-i", str(M.vo_file(vk)), "-filter_complex", "[0:v]null[v];" + af,
           "-map", "[v]", "-map", "[aud]", "-t", f"{nf / FPS:.4f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           *G.CLEAN, str(tmp)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for chunk in frames(p, nf, device()):
            ff.stdin.write(chunk)
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg {dest.name}")
    M.put(tmp, dest)


# ---------------- партия ----------------
_CL = None


def _one(job: tuple) -> str:
    global _CL
    sid, var, dest = job[:3]
    key = Path(dest).stem
    if len(job) > 3:
        from core.farm_node import Claims
        _CL = _CL or Claims(Path(job[3]))
        if Path(dest).exists() or not _CL.take(key):
            return ""
    err = None
    for att in range(3):
        try:
            render(plan(sid, var), Path(dest))
            if _CL:
                _CL.done(key)
            return dest
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(1 + att)
    if _CL:
        _CL.drop(key)
    raise RuntimeError(f"{dest}: {err}")


def run(jobs_: list, workers: int, label: str) -> None:
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from core.farm_node import Progress
    for vk in sorted({f"{j[0]}_{'F' if j[1] % 2 else 'M'}" for j in jobs_}):
        M.aligned(vk)
        M.vo_gain(vk)
    prog = Progress("build_2159_info.py")
    t0, done, made = time.time(), 0, 0
    prog(label, 0, len(jobs_))
    with ProcessPoolExecutor(workers) as ex:
        for f in as_completed([ex.submit(_one, j) for j in jobs_]):
            try:
                made += bool(f.result())
            except Exception as e:  # noqa: BLE001
                print("ошибка", str(e)[-300:], flush=True)
            done += 1
            if done % 10 == 0 or done == len(jobs_):
                print(f"{done}/{len(jobs_)} · здесь {made} · {made / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
            prog(label, done, len(jobs_))
    prog.close()


def test(workers: int) -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs_ = [(sid, v, str(out / f"2159_test_{sid}_v{v}.mp4")) for sid, v in (("A1", 0), ("A2", 3), ("A3", 4), ("A1", 5))]
    t0 = time.time()
    run(jobs_, workers, "2159 тесты")
    print(f"тесты за {time.time() - t0:.0f} с")
    return 0


def batch(workers: int, reverse: bool) -> int:
    folder = ROOT / "output" / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    jobs_, n = [], 0
    for sid, c in COUNTS.items():
        for var in range(c):
            n += 1
            dest = folder / f"2159_harbor_{n:03d}_{sid}_1.mp4"
            if not dest.exists():
                jobs_.append((sid, var, str(dest), str(WORK / "claims")))
    rng = random.Random(2159)
    rng.shuffle(jobs_)
    run(jobs_[::-1] if reverse else jobs_, workers, "2159 Harbor Gateway инфографика: сборка")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.test:
        return test(a.jobs)
    if a.batch:
        return batch(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
