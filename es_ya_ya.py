"""Яндекс «ES YA» v2: оформление в стиле рекламы Яндекса (Поиск с Алисой AI / Новая Алиса AI) + 20 концепций.

Стиль взят из ТВ и промо Яндекса 2024–2026 («Реально помогает», «В любой ситуации», «Когда интересно», «Новая Алиса AI»):
белая строка Поиска с красным «Я» и печатью вопроса, белая карточка ответа, капс-панчлайн YS Display Heavy,
коралловый мир Поиска или сиреневый мир Алисы, «0+», финальная карточка с коротким слоганом.

  python es_ya_ya.py <концепция> <номер ответа | часть вопроса | city:N> <out.mp4> [--var N]
  python es_ya_ya.py preview <концепция> <ответ> <out.jpg> [--var N]
  python es_ya_ya.py tests [концепции через запятую]   — по одному тесту на концепцию (4 сборки сразу через gpu_slot)
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_kit as K
from es_ya_kit import (C, COL, DEV, FPS, H, SS, W, Block, Recipe, Spr, T, _shadow, anim, back, core, ease, font, put,
                       text_img, wrap_meaning)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output/_work/es_ya/tests2"
CITY = ROOT / "output/_work/es_ya/city_answers.json"

COL.update({"coral": (255, 104, 68), "alice": (124, 77, 255), "lav": (234, 231, 248), "soft": (243, 243, 246),
            "violet": (92, 52, 214), "lilac": (178, 156, 255)})


# ---------- знаки ----------
def ya_logo(d: int, circle="red", letter="white") -> Image.Image:
    s = d * SS
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse([0, 0, s - 1, s - 1], fill=C(circle))
    dr.text((s / 2 + s * 0.01, s / 2 + s * 0.035), "Я", font=font("bold", int(s * 0.64)), fill=C(letter), anchor="mm")
    return im.resize((d, d), Image.LANCZOS)


def alice_logo(d: int, square=True) -> Image.Image:
    """Белый скруглённый квадрат с фиолетовым скруглённым треугольником (знак Алисы AI)."""
    s = d * SS
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    if square:
        dr.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.27), fill=C("white"))
    c = s / 2
    k = 0.58 if square else 0.92
    pts = [(c, c - 0.30 * s * k), (c - 0.31 * s * k, c + 0.24 * s * k), (c + 0.31 * s * k, c + 0.24 * s * k)]
    dr.polygon(pts, fill=C("alice"))
    dr.line(pts + [pts[0]], fill=C("alice"), width=int(0.13 * s * k), joint="curve")
    for p in pts:
        r = 0.065 * s * k
        dr.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=C("alice"))
    return im.resize((d, d), Image.LANCZOS)


def check_logo(d: int) -> Image.Image:
    s = d * SS
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse([0, 0, s - 1, s - 1], fill=C("coral"))
    dr.line([(0.28 * s, 0.52 * s), (0.44 * s, 0.67 * s), (0.73 * s, 0.36 * s)], fill=C("white"), width=int(0.09 * s), joint="curve")
    return im.resize((d, d), Image.LANCZOS)


def logo(kind: str, d: int) -> Image.Image:
    if kind == "ya":
        return ya_logo(d)
    if kind == "ya_inv":
        return ya_logo(d, "white", "red")
    if kind == "alice":
        return alice_logo(d)
    if kind == "alice_flat":
        return alice_logo(d, square=False)
    if kind == "check":
        return check_logo(d)
    raise ValueError(kind)


# ---------- строка Поиска ----------
def pill_img(text: str, w=860, size=44, chars=None, cursor=False, kind="ya", ph="Найдётся всё", max_lines=3,
             bg="white", fg="ink", press=0.0) -> Image.Image:
    s = SS
    f = font("text", size * s)
    h0 = int(size * 2.35)
    d = int(h0 * 0.64)
    padx = int(h0 * 0.18)
    tx = padx + d + int(size * 0.42)
    tw = w - tx - int(size * 0.8)
    words = text.split()
    if words:
        idx = wrap_meaning(words, lambda q: f.getlength(q), tw * s, max_lines)
        lines = [" ".join(words[i] for i in ln) for ln in idx]
    else:
        lines = [""]
    LH = int(size * 1.3)
    n = len(lines)
    h = max(h0, LH * n + int(size * 1.15))
    im = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    rad = h0 // 2 if n == 1 else int(h0 * 0.42)
    dr.rounded_rectangle([0, 0, w * s - 1, h * s - 1], radius=rad * s, fill=C(bg))
    top = (h - LH * n) / 2
    ly = h / 2 if n == 1 else top + LH * 0.5
    lg = logo(kind if kind != "none" else "ya", d)
    if kind != "none":
        im.alpha_composite(lg.resize((d * s, d * s), Image.LANCZOS), (padx * s, int((ly - d / 2) * s)))
    left = len(text) if chars is None else chars
    cx, cy = tx * s, ly * s
    if left <= 0 and ph:
        dr.text((tx * s, ly * s), ph, font=f, fill=C("gray"), anchor="lm")
    for i, ln in enumerate(lines):
        y = (top + LH * (i + 0.5)) * s
        seg = ln + (" " if i < n - 1 else "")
        vis = seg[:max(0, left)]
        left -= len(seg)
        if vis.strip():
            dr.text((tx * s, y), vis.rstrip(), font=f, fill=C(fg), anchor="lm")
            cx, cy = tx * s + f.getlength(vis.rstrip()), y
        elif i == 0:
            cx, cy = tx * s, y
        if left <= 0:
            break
    if cursor:
        dr.rectangle([cx + 4 * s, cy - size * 0.55 * s, cx + 7 * s, cy + size * 0.55 * s], fill=C("red"))
    m = 30 * s
    big = Image.new("RGBA", (im.width + 2 * m, im.height + 2 * m), (0, 0, 0, 0))
    big.alpha_composite(im, (m, m))
    big = _shadow(big, 14 * s, 0.22, (0, 6 * s))
    return big.resize((big.width // s, big.height // s), Image.LANCZOS)


# ---------- ответ ----------
def _plain(h: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(h or ""))).strip()


def _short(s: str, n: int) -> str:
    if len(s) <= n:
        return s
    cut = s[:n]
    for p in (". ", "; ", ", ", " — ", " "):
        k = cut.rfind(p)
        if k > n * 0.5:
            return cut[:k].rstrip(" ,;—") + "…"
    return cut.rstrip() + "…"


def ans_items(a: dict, n=3) -> tuple[str, list[str]]:
    intro, items, paras = None, [], []
    for b in a.get("blocks") or []:
        hh = b.get("h", "")
        bold = re.findall(r"<b>(.*?)</b>", hh)
        pl = _plain(hh)
        if not pl:
            continue
        if b.get("t") == "li":
            if len(items) < n:
                t0 = _plain(bold[0]).rstrip(".:") if bold and len(_plain(bold[0])) > 3 and pl.startswith(_plain(bold[0])[:3]) else ""
                items.append(t0 if t0 else _short(re.split(r"(?<=[.!?])\s", pl)[0], 64))
        elif intro is None:
            intro = pl
        else:
            paras.append(pl)
    intro = _short(intro or "", 120)
    if not items:
        items = [_short(re.split(r"(?<=[.!?])\s", p)[0], 90) for p in paras[:2]]
    return intro, items


def ans_img(intro: str, items: list[str], w=880, size=34, header="Алиса AI", kind="ya", nwords=None) -> Image.Image:
    s = SS
    fb, fr_, fh = font("tbold", size * s), font("text", size * s), font("tbold", int(size * 1.0) * s)
    pad = 46
    tw = (w - 2 * pad) * s
    LH = int(size * 1.34) * s

    def wrap(txt, f, width):
        out, cur = [], ""
        for wd in txt.split():
            t2 = (cur + " " + wd).strip()
            if f.getlength(t2) <= width or not cur:
                cur = t2
            else:
                out.append(cur)
                cur = wd
        if cur:
            out.append(cur)
        return out
    rows = []  # (x, text, font, gap_before)
    if intro:
        for i, ln in enumerate(wrap(intro, fb, tw)):
            rows.append((0, ln, fb, 0))
    bx = int(size * 0.9) * s
    for it in items:
        for i, ln in enumerate(wrap(it, fr_, tw - bx)):
            rows.append((bx, ln, fr_, (int(size * 0.35) * s if i == 0 else 0), i == 0))
    d = int(size * 1.55)
    hh = (pad + d + 26) * s
    h = hh + sum(LH + r[3] for r in rows) + pad * s
    im = Image.new("RGBA", (w * s, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, w * s - 1, h - 1], radius=40 * s, fill=C("white"))
    im.alpha_composite(logo(kind, d).resize((d * s, d * s), Image.LANCZOS), (pad * s, pad * s))
    dr.text(((pad + d + 18) * s, (pad + d / 2) * s), header, font=fh, fill=C("ink"), anchor="lm")
    y = hh
    left = 10 ** 6 if nwords is None else nwords
    for r in rows:
        x, ln, f, gap = r[:4]
        y += gap
        ws = ln.split()
        vis = " ".join(ws[:max(0, left)])
        left -= len(ws)
        if len(r) > 4 and r[4] and vis:
            dr.ellipse([(pad * s + bx * 0.25), y + LH * 0.5 - 6 * s, (pad * s + bx * 0.25) + 12 * s, y + LH * 0.5 + 6 * s], fill=C("ink"))
        if vis:
            dr.text((pad * s + x, y + LH * 0.5), vis, font=f, fill=C("ink"), anchor="lm")
        y += LH
    m = 34 * s
    big = Image.new("RGBA", (im.width + 2 * m, im.height + 2 * m), (0, 0, 0, 0))
    big.alpha_composite(im, (m, m))
    big = _shadow(big, 16 * s, 0.25, (0, 8 * s))
    return big.resize((big.width // s, big.height // s), Image.LANCZOS)


def n_words(intro, items):
    return len((intro or "").split()) + sum(len(i.split()) for i in items)


# ---------- блоки ----------
class Pill(Block):
    """Строка Поиска: text, typ [задержка, длительность] (печать), cursor, press (время нажатия от начала), w, size, kind.
    draw/sfx — ниже (_pill_draw_impl, _pill_sfx)."""


class Ans(Block):
    """Карточка ответа: q (ответ), stream (секунды появления по словам), w, size, header, kind."""

    def draw(self, fr, t, P):
        st = self.a(t, 0.35, 0.22)
        if not st:
            return
        al, sc, dx, dy = st
        d = self.d
        intro, items = d["intro"], d["items"]
        nw = n_words(intro, items)
        k = None
        if d.get("stream"):
            k = int(nw * min(1.0, max(0.0, (t - self.span[0] - 0.2) / d["stream"])))
            k = None if k >= nw else k
        s = self.spr(k, lambda: ans_img(intro, items, d.get("w", 880), d.get("size", 34), d.get("header", "Алиса AI"),
                                         d.get("kind", "ya"), k))
        y = d.get("y", 1080)
        if d.get("anchor") == "top":
            y = y + s.h / 2
        put(fr, s, d.get("x", 540) + dx, y + dy, sc, al)


class Big(Block):
    """Крупный текст: YS Display Heavy, капс по умолчанию, italic — наклон как в «НОВАЯ АЛИСА AI»."""

    def draw(self, fr, t, P):
        st = self.a(t, 0.3, 0.2)
        if not st:
            return
        al, sc, dx, dy = st
        d = self.d

        def make():
            size, maxw = d.get("size", 130), d.get("w", 800)
            for _ in range(6):
                im = text_img(d["text"], d.get("font", "heavy"), size, d.get("color", "white"), d.get("acc", "coral"),
                              maxw, d.get("align", "center"), d.get("lh", 0.92), d.get("shadow", False), upper=d.get("upper", True))
                if im.width - 80 <= maxw:
                    break
                size = int(size * maxw / (im.width - 80) * 0.98)
            if d.get("italic"):
                k = 0.2
                im = im.transform((im.width + int(k * im.height), im.height), Image.AFFINE, (1, k, -k * im.height, 0, 1, 0),
                                  resample=Image.BICUBIC)
            return im
        s = self.spr("b", make)
        x = d.get("x", 540)
        if d.get("align") == "left":
            x = d.get("x", 150) + s.w / 2
        put(fr, s, x + dx, d.get("y", 900) + dy, sc, al)


class Logo(Block):
    def draw(self, fr, t, P):
        st = self.a(t, 0.32, 0.2)
        if not st:
            return
        al, sc, dx, dy = st
        d = self.d
        s = self.spr("l", lambda: logo(d.get("kind", "ya"), d.get("d", 160)))
        put(fr, s, d.get("x", 540) + dx, d.get("y", 800) + dy, sc, al)


class ZP(Block):
    """«0+» в правом верхнем углу (внутри безопасной рамки)."""

    def draw(self, fr, t, P):
        st = self.a(t, 0.01, 0.01)
        if not st:
            return
        d = self.d
        s = self.spr("z", lambda: text_img("0+", "medium", 30, d.get("color", "white"), shadow=d.get("shadow", True), max_w=200))
        put(fr, s, d.get("x", 905), d.get("y", 228), 1, st[0] * d.get("opacity", 0.85))

    def a(self, t, din=0.01, dout=0.01):
        t0, t1 = self.span
        return anim(t, t0, t1, "fade", "none", 0.01, 0.01)


class Panel(Block):
    """Плашка-подложка: box [x0, y0, x1, y1], color, radius."""

    def draw(self, fr, t, P):
        st = self.a(t, 0.38, 0.25)
        if not st:
            return
        al, sc, dx, dy = st
        d = self.d
        x0, y0, x1, y1 = d.get("box", [0, 0, W, H])

        def make():
            s = SS
            im = Image.new("RGBA", ((x1 - x0) * s, (y1 - y0) * s), (0, 0, 0, 0))
            r = d.get("radius", 0) * s
            ImageDraw.Draw(im).rounded_rectangle([0, 0, im.width - 1, im.height - 1 + (r if d.get("flat_bottom") else 0)], radius=r,
                                                 fill=C(d.get("color", "lav")))
            return im.resize((x1 - x0, y1 - y0), Image.LANCZOS)
        s = self.spr("p", make)
        put(fr, s, (x0 + x1) / 2 + dx, (y0 + y1) / 2 + dy, 1, al)


class Bubble(Block):
    """Сообщение: text, side left/right, bg, fg, name (подпись над пузырём)."""

    def draw(self, fr, t, P):
        st = self.a(t, 0.28, 0.2)
        if not st:
            return
        al, sc, dx, dy = st
        d = self.d

        def make():
            b = text_img(d["text"], "medium", d.get("size", 40), d.get("fg", "ink"), max_w=d.get("w", 600), align="left", lh=1.2,
                         plate=d.get("bg", "white"), pad=(34, 24), radius=40, shadow=True)
            if not d.get("name"):
                return b
            nm = text_img(d["name"], "medium", 34, "gray", max_w=600, shadow=False)
            im = Image.new("RGBA", (max(b.width, nm.width), b.height + nm.height - 6), (0, 0, 0, 0))
            xn = 30 if d.get("side") != "right" else im.width - nm.width - 30
            im.alpha_composite(nm, (xn, 0))
            im.alpha_composite(b, (0 if d.get("side") != "right" else im.width - b.width, nm.height - 6))
            return im
        s = self.spr("b", make)
        cx = (150 + s.w / 2) if d.get("side", "left") == "left" else (930 - s.w / 2)
        put(fr, s, cx + dx, d.get("y", 900) + dy, sc, al)


class Dots(Block):
    def draw(self, fr, t, P):
        st = self.a(t, 0.2, 0.15)
        if not st:
            return
        k = int((t - self.span[0]) * 5) % 3
        s = self.spr(k, lambda: K._dots(k))
        put(fr, s, 150 + s.w * 0.9, self.d.get("y", 1100), 1.8, st[0])


class Sticker(Block):
    def draw(self, fr, t, P):
        st = self.a(t, 0.26, 0.2)
        if not st:
            return
        al, sc, dx, dy = st
        d = self.d

        def make():
            im = text_img(d["text"], "tbold", d.get("size", 34), "ink", max_w=d.get("w", 300), lh=1.12, plate="white", pad=(26, 18),
                          radius=24, shadow=True)
            return im.rotate(d.get("rot", 0), resample=Image.BICUBIC, expand=True)
        s = self.spr("s", make)
        put(fr, s, d.get("x", 540) + dx, d.get("y", 900) + dy, sc, al)


class Pixels(Block):
    """Фиолетовые «пиксельные» блоки по краям кадра — мир Алисы AI."""

    def draw(self, fr, t, P):
        st = self.a(t, 0.3, 0.2)
        if not st:
            return

        def make():
            rnd = np.random.default_rng(self.d.get("seed", 3))
            im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)
            pal = [C("alice"), C("violet"), C("lilac"), C("alice")]
            for zone in ([0, 0, W, 330], [0, 1600, W, H]):
                for _ in range(16):
                    w_, h_ = int(rnd.integers(60, 360)), int(rnd.integers(24, 120))
                    x = int(rnd.integers(zone[0] - 40, zone[2] - w_ + 40))
                    y = int(rnd.integers(zone[1], zone[3] - h_))
                    c = pal[int(rnd.integers(0, 4))]
                    dr.rectangle([x, y, x + w_, y + h_], fill=c)
                    if rnd.random() < 0.5:
                        for yy in range(y, y + h_, 6):
                            dr.line([(x, yy), (x + w_, yy)], fill=(255, 255, 255, 60), width=2)
            return im
        s = self.spr("px", make)
        dxs = 8 * math.sin(t * 2.1) if self.d.get("move", True) else 0
        put(fr, s, W / 2 + dxs, H / 2, 1, st[0])


class Snow(Block):
    def draw(self, fr, t, P):
        st = self.a(t, 0.3, 0.3)
        if not st:
            return
        if "pts" not in self.cache:
            rnd = np.random.default_rng(7)
            self.cache["pts"] = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(40, 120), rnd.choice([6, 9, 12]),
                                  rnd.uniform(0, 6.28)) for _ in range(70)]
        for x, y, v, r, ph in self.cache["pts"]:
            s = self.spr(("d", r), lambda r=r: _dot(r))
            yy = (y + v * t) % H
            put(fr, s, x + 14 * math.sin(t + ph), yy, 1, st[0] * 0.85)


def _dot(r):
    im = Image.new("RGBA", (r * 2 * SS, r * 2 * SS), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([0, 0, im.width - 1, im.height - 1], fill=(255, 255, 255, 230))
    return im.resize((r * 2, r * 2), Image.LANCZOS)


class CleanBG(Block):
    """Чистый фон вокруг телефона в полноэкранных частях (подача «как в рекламе техники»)."""

    def draw(self, fr, t, P):
        if P is None:
            return
        on = (12.15 <= t < 14.88) or (P.t_type <= t < P.t_out)
        if not on:
            return
        if "m" not in self.cache:
            sc = P.scale
            h, w = int(round(core.DH * sc)), int(round(core.DW * sc))
            x0, y0 = (W - w) // 2, int(round(P.top))
            m = torch.ones(H, W, device=DEV)
            ph = core._rrect(h, w, 170 * sc)
            y1, x1 = min(H, y0 + h), x0 + w
            m[y0:y1, x0:x1] = 1 - ph[:y1 - y0]
            c = torch.tensor(C(self.d.get("color", "coral"))[:3], device=DEV, dtype=torch.half)
            self.cache["m"] = (m.half()[..., None], c)
        m, c = self.cache["m"]
        fr.mul_(1 - m).add_(c * m)


# ---------- подписи речи Егора ----------
_WORDS = None


def egor_words() -> list[dict]:
    global _WORDS
    if _WORDS is None:
        raw = json.loads((ROOT / "output/_work/es_ya/asr_words.json").read_text(encoding="utf-8"))
        by = {}
        for w in raw:
            by[round(w["t0"], 1)] = w
        ws = [dict(w) for _, w in sorted(by.items())]
        out = []
        for w in ws:
            tx = w["w"]
            if tx.startswith(".") and out:
                if out[-1]["w"].lower() == "я":
                    out[-1]["w"] = "ya" + tx.replace(".ру", ".ru")
                    out[-1]["t1"] = w["t1"]
                    continue
                tx = tx[1:]
            out.append({"w": tx, "t0": w["t0"], "t1": w["t1"]})
        _WORDS = out
    return _WORDS


def speech_chunks(P) -> list[tuple[float, float, str]]:
    """Фразы по 1–3 слова во времени ролика (с учётом вырезанного вопроса Егора)."""
    def tm(t):
        if t < 20.55:
            return t
        if 26.0 <= t < 31.95:
            return P.t_find + (t - 26.0)
        if t >= 32.4:
            return P.t_out + (t - 32.4)
        return None
    ws = [(tm(w["t0"]), tm(w["t1"]) or tm(w["t0"]), w["w"]) for w in egor_words()]
    ws = [w for w in ws if w[0] is not None]
    chunks, cur = [], []
    for w in ws:
        cur.append(w)
        txt = " ".join(x[2] for x in cur)
        if len(cur) >= 3 or len(txt) > 16 or re.search(r"[.,!?»:]$", w[2]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    out = []
    for i, c in enumerate(chunks):
        t0 = c[0][0] - 0.05
        t1 = min(c[-1][1] + 0.6, chunks[i + 1][0][0] - 0.05) if i + 1 < len(chunks) else c[-1][1] + 0.8
        txt = " ".join(x[2] for x in c).replace("«", "").replace("»", "")
        out.append((t0, t1, txt))
    return out


class Subs(Block):
    """Подписи речи Егора: белый YS Text Bold с мягкой тенью; style pill — каждая фраза печатается в строке Поиска."""

    def draw(self, fr, t, P):
        if P is None:
            return
        d = self.d
        if "ch" not in self.cache:
            self.cache["ch"] = speech_chunks(P)
        for a_, b_ in d.get("hide", []):
            if T(a_, self.R.names) <= t < T(b_, self.R.names):
                return
        cur = None
        for c in self.cache["ch"]:
            if c[0] <= t < c[1]:
                cur = c
                break
        if not cur:
            return
        t0, t1, txt = cur
        if t < 11.75 or t >= P.t_out + 0.25:
            y, size = d.get("y", 1330), d.get("size", 52)
        elif 15.0 <= t < 20.6:
            y, size = d.get("y_track", 790), d.get("size", 52)
        elif P.scale < 0.95 and not d.get("no_band"):
            y, size = d.get("y_band", 262), 40
        else:
            return
        k = min(1.0, (t - t0) / 0.14)
        sc = 0.9 + 0.1 * back(k)
        if d.get("style") == "pill" and size > 41:
            chars = int(len(txt) * min(1.0, (t - t0) / 0.3))
            s = self.spr(("p", txt, chars), lambda: pill_img(txt, 760, 40, chars, chars < len(txt), "ya", "", 2))
            put(fr, s, 540, y, 1.0, min(1.0, k * 2))
            return
        s = self.spr((txt, size), lambda: text_img(txt, "tbold", size, "white", max_w=780, lh=1.05, shadow=True))
        put(fr, s, 540, y, sc, min(1.0, k * 2))


K.BLOCKS.update({"pill": Pill, "ans": Ans, "big": Big, "logo": Logo, "zp": ZP, "panel": Panel, "bubble": Bubble, "dots": Dots,
                 "sticker": Sticker, "pixels": Pixels, "snow": Snow, "clean": CleanBG, "subs": Subs})


# ---------- общие части ----------
PH = {"scale": 0.86, "top": 336}
MUSIC = ["house_618587", "funk_503900", "lofi_568156", "warm_acoustic", "house_614889", "funk_527077", "lofi_573883"]
SLOGANS = ["Найдётся всё.", "Реально помогает.", "Спросите — найдётся.", "Когда интересно."]


def end_ya(rnd, dur=2.3, slogan=None, at=0.0, bg_panel=False):
    sl = slogan or rnd.choice(SLOGANS)
    b = []
    if bg_panel:
        b.append({"type": "panel", "color": "coral", "at": at, "in": "up"})
    b += [{"type": "logo", "kind": "ya_inv", "d": 180, "x": 540, "y": 790, "at": at + 0.12, "in": "pop", "sfx": "pop"},
          {"type": "big", "text": "Поиск\nс Алисой AI", "upper": False, "font": "bold", "size": 96, "lh": 1.0, "y": 1010, "at": at + 0.25},
          {"type": "plate", "text": sl, "font": "medium", "size": 46, "y": 1185, "at": at + 0.45, "in": "fade", "shadow": False},
          {"type": "plate", "text": "ya.ru", "font": "medium", "size": 34, "y": 1470, "at": at + 0.45, "in": "fade", "shadow": False,
           "opacity": 0.8},
          {"type": "zp", "at": at}]
    return {"dur": dur, "bg": "coral", "in": "up", "blocks": b} if not bg_panel else b


def end_alice(rnd, dur=2.5, at=0.0, bg_panel=False):
    b = []
    if bg_panel:
        b.append({"type": "panel", "color": "lav", "at": at, "in": "up"})
    b += [{"type": "pixels", "at": at, "in": "fade", "seed": rnd.randint(0, 99)},
          {"type": "big", "text": "Новая\nАлиса AI", "color": "ink", "size": 150, "italic": True, "y": 860, "at": at + 0.15, "in": "up",
           "sfx": "whoosh"},
          {"type": "logo", "kind": "alice", "d": 190, "x": 540, "y": 1170, "at": at + 0.4, "in": "pop", "sfx": "pop"},
          {"type": "plate", "text": "в Поиске на ya.ru", "font": "medium", "size": 42, "color": "ink", "y": 1340, "at": at + 0.55,
           "in": "fade", "shadow": False},
          {"type": "zp", "at": at, "color": "gray", "shadow": False}]
    return {"dur": dur, "bg": "lav", "in": "up", "blocks": b} if not bg_panel else b


def base_blocks(extra=None, subs=None):
    return [{"type": "subs", **(subs or {})}] + (extra or []) + [{"type": "zp"}]


def lowq(q: str) -> str:
    return q[:1].lower() + q[1:]


def pill(text, y=960, at=0.0, until="end", typ=(0.25, 1.2), size=46, w=880, kind="ya", press=None, **kw):
    """Строка Поиска; typ = (задержка, длительность) печати от начала блока (ключ «type» занят типом блока)."""
    d = {"type": "pill", "text": text, "y": y, "at": at, "until": until, "size": size, "w": w, "kind": kind, "in": kw.pop("in_", "up")}
    d.update(kw)
    if typ:
        d["typ"] = list(typ)
    if press is not None:
        d["press"] = press
    return d


def _pill_draw_impl(self, fr, t, P):
    st = self.a(t, 0.3, 0.22)
    if not st:
        return
    al, sc, dx, dy = st
    d = self.d
    txt = d.get("text", "")
    t0 = self.span[0]
    chars = None
    if d.get("typ"):
        dl, du = d["typ"]
        chars = int(round(len(txt) * min(1.0, max(0.0, (t - t0 - dl) / du))))
    typing = chars is not None and chars < len(txt)
    cur = d.get("cursor", True) and (typing or (int(t * 2.2) % 2 == 0))
    if d.get("press") is not None:
        k = t - t0 - d["press"]
        if 0 <= k < 0.25:
            sc *= 1 - 0.05 * math.sin(k / 0.25 * math.pi)
    s = self.spr((chars, cur), lambda: pill_img(txt, d.get("w", 860), d.get("size", 44), chars, cur, d.get("kind", "ya"),
                                                 d.get("ph", "Найдётся всё"), d.get("lines", 3), d.get("bg", "white"), d.get("fg", "ink")))
    put(fr, s, d.get("x", 540) + dx, d.get("y", 960) + dy, sc, al)


def _pill_sfx(self, names):
    out = Block.sfx(self, names)
    d = self.d
    if d.get("typ") and d.get("clicks", True):
        dl, du = d["typ"]
        n = len(d.get("text", ""))
        step = max(1, int(round(n / max(1.0, du * 13))))
        out += [(self.span[0] + dl + du * i / max(1, n), "type") for i in range(0, n, step)]
    if d.get("press") is not None:
        out.append((self.span[0] + d["press"], "tap"))
    return out


Pill.draw = _pill_draw_impl
Pill.sfx = _pill_sfx


def ans_block(a, y=1080, at=0.0, until="end", n=2, w=860, size=32, kind="ya", stream=0.9, **kw):
    intro, items = ans_items(a, n)
    return {"type": "ans", "intro": intro, "items": items, "y": y, "at": at, "until": until, "w": w, "size": size, "kind": kind,
            "stream": stream, **kw}


# ---------- банк ответов ----------
_ANS = None


def bank() -> list[dict]:
    global _ANS
    if _ANS is None:
        _ANS = [a for a in json.loads(K.ANS.read_text(encoding="utf-8")) if a.get("status") == "ok"]
    return _ANS


def load(sel: str) -> dict:
    if sel.startswith("city:"):
        return json.loads(CITY.read_text(encoding="utf-8"))[int(sel[5:])]
    b = bank()
    if sel.isdigit():
        return b[int(sel)]
    m = [a for a in b if sel.lower() in a["q"].lower()]
    if not m:
        raise SystemExit(f"нет вопроса с «{sel}»")
    return m[0]


def same_theme(a, k, rnd):
    c = [x for x in bank() if x.get("theme") == a.get("theme") and x["q"] != a["q"]]
    rnd.shuffle(c)
    return c[:k]


PUN = {"гречку": "РЕАЛЬНО\nРАССЫПЧАТАЯ", "микроволновку": "РЕАЛЬНО\nЧИСТАЯ", "катышки": "РЕАЛЬНО\nКАК НОВЫЙ",
       "чемодан": "РЕАЛЬНО\nВСЁ ВЛЕЗЛО"}
THEME_PUN = {"Ужин из того, что есть": "РЕАЛЬНО\nВКУСНО", "Дом и уборка": "РЕАЛЬНО\nЧИСТО", "Новый год": "РЕАЛЬНО\nПРАЗДНИЧНО",
             "Питомцы": "РЕАЛЬНО\nПУШИСТО", "Машина": "РЕАЛЬНО\nЗАВЕЛАСЬ", "Растения и дача": "РЕАЛЬНО\nРАСТЁТ",
             "Путешествия и поездки": "РЕАЛЬНО\nВ ОТПУСКЕ", "Спорт и форма": "РЕАЛЬНО\nВ ФОРМЕ", "Дети и учёба": "РЕАЛЬНО\nПОНЯТНО",
             "Работа и письма": "РЕАЛЬНО\nВЕЖЛИВО", "Общение и отношения": "РЕАЛЬНО\nПО-ДОБРОМУ", "Хобби и творчество": "РЕАЛЬНО\nПОЛУЧИЛОСЬ",
             "Наука простыми словами": "РЕАЛЬНО\nПРОСТО", "Просто спросить": "РЕАЛЬНО\nСМЕШНО", "Стиль и уход": "РЕАЛЬНО\nКРАСИВО",
             "Слова и языки": "РЕАЛЬНО\nГРАМОТНО", "Планы и привычки": "РЕАЛЬНО\nУСПЕВАЮ", "Праздники и поздравления": "РЕАЛЬНО\nТЕПЛО",
             "Телефон и техника": "РЕАЛЬНО\nРАБОТАЕТ", "Кино, книги, досуг": "РЕАЛЬНО\nИНТЕРЕСНО"}
ROLE = {"Растения и дача": "дачник", "Машина": "водитель", "Питомцы": "кошатник", "Дети и учёба": "родитель", "Работа и письма": "в офисе",
        "Ужин из того, что есть": "готовите", "Путешествия и поездки": "в дороге", "Спорт и форма": "за спорт", "Хобби и творчество": "творите",
        "Дом и уборка": "за чистоту", "Планы и привычки": "всё планируете", "Стиль и уход": "за стиль"}
MOM = [("Мама", "Мам, смотри — это проще, чем кажется", "Получилось! Спасибо, сынок"),
       ("Папа", "Пап, глянь — тут без сложностей", "О, работает. Беру на вооружение"),
       ("Бабушка", "Бабуль, смотри — справишься за минуту", "Ну надо же! И правда просто")]


def pun(a):
    for k, v in PUN.items():
        if k in a["q"].lower():
            return v
    return THEME_PUN.get(a.get("theme"), "РЕАЛЬНО\nПОМОГАЕТ")


def city_name(q):
    m = re.search(r"в ([А-ЯЁ][\w-]+)", q)
    w = m.group(1) if m else ""
    for a_, b_ in (("Санкт-Петербурге", "Санкт-\nПетербург"), ("Калининграде", "Калининград"), ("Нижнем", "Нижний\nНовгород"),
                   ("Казани", "Казань"), ("Москве", "Москва")):
        if w.startswith(a_[:6]):
            return b_
    return w


# ---------- 20 концепций ----------
def r_real(a, rnd):
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.6, "bg": "coral", "out": "up", "blocks": [
                {"type": "big", "text": pun(a), "size": 140, "y": 820, "at": 0.08, "in": "pop", "sfx": "thud"},
                pill(lowq(a["q"]), y=1230, at=0.55, typ=(0.15, 1.2), size=40, w=860), {"type": "zp"}]},
            "blocks": base_blocks(),
            "post": {"dur": 2.8, "bg": "coral", "in": "up", "blocks": [
                pill("Поиск с Алисой AI", y=640, at=0.05, typ=None, size=40, w=560, cursor=False),
                {"type": "big", "text": "РЕАЛЬНО\nПОМОГАЕТ", "size": 150, "y": 900, "at": 0.2, "in": "up", "sfx": "thud"},
                {"type": "plate", "text": "ya.ru", "font": "medium", "size": 44, "y": 1140, "at": 0.5, "in": "fade", "shadow": False},
                {"type": "zp"}]}}


def r_three(a, rnd):
    ex = same_theme(a, 2, rnd)
    blocks = []
    t = 0.0
    for e in ex:
        blocks += [pill(lowq(e["q"]), y=560, at=t, until=t + 2.3, typ=(0.1, 0.8), size=38, w=860, press=0.95),
                   ans_block(e, y=1080, at=t + 1.05, until=t + 2.3, n=2, size=30, stream=0.8),
                   {"type": "big", "text": "РЕАЛЬНО\nПОМОГАЕТ", "size": 140, "y": 900, "at": t + 2.3, "until": t + 3.0, "in": "pop",
                    "sfx": "thud", "out": "none"}]
        t += 3.0
    blocks += end_ya(rnd, at=t, bg_panel=True)
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.2, "bg": "coral", "out": "up", "blocks": [
                pill(lowq(a["q"]), y=900, at=0.05, typ=(0.15, 1.3), size=44, w=900), {"type": "zp"}]},
            "blocks": base_blocks(),
            "post": {"dur": t + 2.3, "bg": "coral", "in": "up", "blocks": blocks}}


def r_when(a, rnd):
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.7, "bg": "lav", "out": "up", "blocks": [
                {"type": "pixels", "at": 0, "in": "fade", "seed": rnd.randint(0, 99)},
                {"type": "plate", "text": "Когда нужно", "font": "medium", "size": 52, "color": "alice", "y": 700, "at": 0.1, "in": "up",
                 "shadow": False},
                {"type": "big", "text": K.q_core(a["q"]), "upper": False, "font": "bold", "size": 78, "color": "ink", "lh": 1.02,
                 "y": 930, "at": 0.3, "in": "up", "w": 820},
                {"type": "logo", "kind": "alice", "d": 120, "y": 1250, "at": 1.1, "in": "pop", "sfx": "pop"},
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks(),
            "post": end_alice(rnd)}


def r_life(a, rnd):
    return {"music": MUSIC, "music_db": -22,
            "pre": {"dur": 2.9, "bg": "soft", "out": "up", "blocks": [
                pill(lowq(a["q"]), y=930, at=0.0, typ=(0.3, 1.8), size=50, w=920, press=2.45, in_="fade"),
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks(),
            "post": end_ya(rnd, slogan="Спросите — найдётся.")}


def r_stickers(a, rnd):
    others = [x["q"] for x in rnd.sample(bank(), 12) if x["q"] != a["q"] and len(x["q"]) < 46][:5]
    pos = [(335, 760, -6), (745, 830, 5), (335, 1010, 4), (745, 1080, -5), (540, 1230, -2)]
    st = [{"type": "sticker", "text": q + "?", "x": x, "y": y, "rot": r, "at": 0.15 + 0.45 * i, "until": 3.3, "in": "pop", "out": "fade",
           "sfx": "pop", "size": 38, "w": 360} for i, ((x, y, r), q) in enumerate(zip(pos, others))]
    return {"music": MUSIC, "music_db": -21,
            "blocks": base_blocks(st + [pill(lowq(a["q"]), y=1340, at=3.3, until=9.9, typ=(0.1, 1.1), size=40, w=860)],
                                  subs={"hide": [[0, 9.9]]}),
            "post": end_ya(rnd)}


def r_split(a, rnd):
    q = a["q"]
    b = [{"type": "panel", "box": [0, 1040, W, H], "color": "lav", "radius": 56, "at": 0.2, "until": 11.7, "in": "up", "out": "fade"},
         {"type": "bubble", "text": q, "side": "right", "bg": "alice", "fg": "white", "y": 1170, "at": 0.9, "until": 11.7, "size": 42,
          "w": 640, "sfx": "pop"},
         {"type": "dots", "y": 1340, "at": 1.6, "until": 2.6},
         ans_block(a, y=1270, at=2.6, until=11.7, n=2, size=33, w=900, kind="alice", stream=1.6, anchor="top"),
         {"type": "panel", "box": [0, 1040, W, H], "color": "lav", "radius": 56, "at": "egor+0.1", "until": "end", "in": "up"},
         {"type": "logo", "kind": "alice", "d": 130, "y": 1250, "at": "egor+0.3", "in": "pop", "sfx": "pop"},
         {"type": "plate", "text": "Новая Алиса AI", "font": "bold", "size": 56, "color": "ink", "y": 1420, "at": "egor+0.45",
          "shadow": False}]
    return {"music": MUSIC, "music_db": -21, "blocks": base_blocks(b, subs={"y": 930}), "post": end_alice(rnd)}


def r_lesson(a, rnd):
    post = [{"type": "logo", "kind": "check", "d": 150, "y": 720, "at": 0.1, "in": "pop", "sfx": "chime"},
            {"type": "big", "text": "Курс\nпройден.", "upper": False, "color": "ink", "size": 130, "y": 950, "at": 0.25, "in": "up"},
            {"type": "plate", "text": "Урок 1 из 1 · 100%", "font": "medium", "size": 42, "color": "gray", "y": 1160, "at": 0.45,
             "shadow": False},
            {"type": "zp", "color": "gray", "shadow": False, "until": 1.9}]
    post += end_ya(rnd, at=1.9, bg_panel=True)
    return {"music": MUSIC, "music_db": -22,
            "pre": {"dur": 2.6, "bg": "white", "out": "up", "blocks": [
                {"type": "plate", "text": "Курс по работе с ИИ", "font": "medium", "size": 44, "color": "gray", "y": 700, "at": 0.05,
                 "shadow": False},
                {"type": "big", "text": "Урок 1 из 1", "upper": False, "color": "ink", "size": 140, "y": 870, "at": 0.2, "in": "up",
                 "sfx": "pop"},
                {"type": "plate", "text": "Длительность — 20 секунд", "font": "medium", "size": 44, "color": "coral", "y": 1040,
                 "at": 0.6, "shadow": False},
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks(),
            "post": {"dur": 4.2, "bg": "white", "in": "up", "blocks": post}}


def r_mom(a, rnd):
    who, msg, rep = rnd.choice(MOM)
    post = [{"type": "bubble", "text": msg, "side": "right", "bg": "coral", "fg": "white", "y": 760, "at": 0.0, "size": 50, "w": 740},
            {"type": "bubble", "text": rep, "side": "left", "name": who, "y": 960, "at": 0.5, "size": 50, "w": 740, "sfx": "pop"},
            {"type": "zp", "color": "gray", "shadow": False, "until": 1.9}]
    post += end_ya(rnd, at=1.9, bg_panel=True)
    return {"music": MUSIC, "music_db": -22,
            "pre": {"dur": 2.8, "bg": "soft", "out": "up", "blocks": [
                {"type": "bubble", "text": msg, "side": "right", "bg": "coral", "fg": "white", "y": 780, "at": 0.15, "size": 50, "w": 740,
                 "sfx": "pop"},
                {"type": "dots", "y": 960, "at": 0.8, "until": 1.5},
                {"type": "bubble", "text": "Это нейросеть? Я не разберусь…", "side": "left", "name": who, "y": 990, "at": 1.5, "size": 50,
                 "w": 740, "sfx": "pop"},
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks(),
            "post": {"dur": 4.2, "bg": "soft", "in": "up", "blocks": post}}


def r_fingers(a, rnd):
    q = a["q"].rstrip("?") + "?"
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.5, "bg": "coral", "out": "up", "blocks": [
                {"type": "plate", "text": "Объясняем на пальцах", "font": "medium", "size": 46, "y": 660, "at": 0.05, "shadow": False},
                {"type": "big", "text": q, "size": 120 if len(q) < 24 else 96, "y": 920, "at": 0.2, "in": "pop", "sfx": "thud", "w": 860},
                {"type": "zp"}]},
            "blocks": base_blocks(),
            "post": end_ya(rnd, slogan="Найдётся всё.")}


def r_naive(a, rnd):
    return {"music": MUSIC, "music_db": -22,
            "pre": {"dur": 3.0, "bg": "soft", "out": "up", "blocks": [
                {"type": "big", "text": "Неловко\nспрашивать?", "upper": False, "color": "ink", "size": 112, "y": 740, "at": 0.05,
                 "in": "up"},
                {"type": "plate", "text": "У Поиска — можно.", "font": "bold", "size": 64, "color": "coral", "y": 960, "at": 0.8,
                 "shadow": False, "in": "up"},
                pill(lowq(a["q"]), y=1210, at=1.3, typ=(0.1, 1.2), size=40, w=880),
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks(),
            "post": end_ya(rnd)}


def r_city(a, rnd):
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.6, "bg": "coral", "out": "up", "blocks": [
                {"type": "big", "text": city_name(a["q"]), "size": 132, "y": 800, "at": 0.05, "in": "pop", "sfx": "thud", "w": 900},
                pill(lowq(a["q"]), y=1130, at=0.6, typ=(0.15, 1.2), size=42, w=880),
                {"type": "zp"}]},
            "blocks": base_blocks(),
            "post": end_ya(rnd)}


def r_role(a, rnd):
    role = ROLE.get(a.get("theme"), "любопытный")
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.6, "bg": "white", "out": "up", "blocks": [
                {"type": "plate", "text": "Если вы", "font": "bold", "size": 66, "color": "coral", "y": 690, "at": 0.05, "shadow": False},
                {"type": "big", "text": role, "color": "ink", "size": 150, "y": 850, "at": 0.2, "in": "up", "sfx": "thud", "w": 900},
                pill(lowq(a["q"]), y=1140, at=0.8, typ=(0.1, 1.2), size=42, w=880, bg="soft"),
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks(),
            "post": end_ya(rnd)}


def r_daily(a, rnd):
    import datetime as dt
    months = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
    d = dt.date.today() + dt.timedelta(days=rnd.randint(0, 40))
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.6, "bg": "coral", "out": "up", "blocks": [
                {"type": "plate", "text": "Вопрос дня", "font": "tbold", "size": 50, "color": "coral", "plate": "white", "pad": (34, 16),
                 "radius": 40, "y": 640, "at": 0.05, "in": "pop", "sfx": "pop", "shadow": False},
                {"type": "plate", "text": f"{d.day} {months[d.month - 1]}", "font": "medium", "size": 44, "y": 750, "at": 0.25,
                 "shadow": False},
                pill(lowq(a["q"]), y=960, at=0.5, typ=(0.15, 1.3), size=46, w=900),
                {"type": "zp"}]},
            "blocks": base_blocks(),
            "post": end_ya(rnd, slogan="Завтра — новый вопрос.")}


def r_guess(a, rnd):
    return {"music": MUSIC, "music_db": -22, "phone": PH,
            "pre": {"dur": 3.0, "bg": "soft", "out": "up", "blocks": [
                pill(lowq(a["q"]), y=760, at=0.0, typ=(0.2, 1.1), size=44, w=900, in_="fade"),
                {"type": "big", "text": "А вы бы что\nпосоветовали?", "upper": False, "font": "bold", "color": "ink", "size": 80,
                 "y": 1060, "at": 1.3, "in": "up", "lh": 1.02},
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks([{"type": "plate", "text": "Сейчас узнаем…", "font": "bold", "size": 46, "y": 262, "at": "t_find+0.3",
                                    "until": "t_ans", "in": "fade"},
                                   {"type": "plate", "text": "Совпало с вашим?", "font": "bold", "size": 46, "y": 262, "at": "t_full",
                                    "until": "t_out", "in": "fade"}],
                                  subs={"hide": [["t_find", "t_out"]]}),
            "post": end_ya(rnd)}


class RingRecipe(Recipe):
    """«Кольцо»: старт с «Поздравляю…» (кадры и голос исходника 32.4–35.55) → «Подождите… а как?» → курс сначала."""
    SRC0, SRC1, CARD = 32.4, 35.55, 1.1

    def pre_s(self, P):
        return (self.SRC1 - self.SRC0) + self.CARD

    def pre_frames(self, P):
        self._ready(P)
        rd = core.Reader(self.SRC0, self.SRC1 + 0.1)
        sub = Spr(text_img("Поздравляю! Теперь вы умеете пользоваться ИИ", "tbold", 52, "white", max_w=780, shadow=True))
        zp = Spr(text_img("0+", "medium", 30, "white", max_w=200))
        n = int(round((self.SRC1 - self.SRC0) * FPS))
        for f in range(n):
            fr = rd.at(self.SRC0 + f / FPS).half().clone()
            put(fr, sub, 540, 1330, 1, min(1.0, f / 4))
            put(fr, zp, 905, 228, 1, 0.85)
            yield fr
        rd.close()
        bg = torch.tensor(C("white")[:3], device=DEV, dtype=torch.half).expand(H, W, 3).clone()
        card = Spr(text_img("Подождите…\nа как?", "heavy", 112, "ink", lh=0.95, shadow=False))
        last = fr
        m = int(round(self.CARD * FPS))
        for f in range(m):
            k = ease(min(1, f / 6))
            fr2 = last * (1 - k) + bg * k
            put(fr2, card, 540, 930, 0.9 + 0.1 * back(min(1, f / 8)), k)
            yield fr2

    def extra_sfx(self, P):
        out = super().extra_sfx(P)
        v = core._wav(core.VOC, self.SRC0, self.SRC1 - self.SRC0)
        n = int(0.04 * K.SR)
        v[-n:] *= np.linspace(1, 0, n)[:, None]
        out.append((0.0, v * 1.0))
        out.append((self.SRC1 - self.SRC0 + 0.02, K.sfx2("thud", np.random.default_rng(1))))
        return out


def r_ring(a, rnd):
    return {"music": MUSIC, "music_db": -22, "_cls": "ring", "blocks": base_blocks(), "post": end_ya(rnd)}


def r_newyear(a, rnd):
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.6, "bg": "coral", "out": "up", "blocks": [
                {"type": "snow", "at": 0},
                {"type": "plate", "text": "Новый год с Алисой AI", "font": "bold", "size": 58, "y": 700, "at": 0.05, "shadow": False,
                 "in": "up"},
                pill(lowq(a["q"]), y=920, at=0.4, typ=(0.15, 1.2), size=46, w=900),
                {"type": "zp"}]},
            "blocks": base_blocks(),
            "post": {"dur": 2.3, "bg": "coral", "in": "up", "blocks": [{"type": "snow", "at": 0}] + end_ya(rnd, slogan="С наступающим!")[
                "blocks"]}}


def r_screen(a, rnd):
    return {"music": MUSIC, "music_db": -21, "phone": PH,
            "blocks": [{"type": "clean", "color": "coral"},
                       pill("Поиск с Алисой AI", y=262, at=12.2, until=14.88, typ=None, size=34, w=560, cursor=False, in_="fade"),
                       pill("Поиск с Алисой AI", y=262, at="t_type", until="t_out", typ=None, size=34, w=560, cursor=False, in_="fade")]
                      + base_blocks(subs={"no_band": True}),
            "post": end_ya(rnd)}


def r_alice_chat(a, rnd):
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.8, "bg": "lav", "out": "up", "blocks": [
                {"type": "pixels", "at": 0, "in": "fade", "seed": rnd.randint(0, 99)},
                {"type": "logo", "kind": "alice", "d": 110, "y": 560, "at": 0.0, "in": "pop"},
                {"type": "plate", "text": "Чат с Алисой AI", "font": "bold", "size": 50, "color": "ink", "y": 680, "at": 0.1,
                 "shadow": False},
                {"type": "bubble", "text": a["q"], "side": "right", "bg": "alice", "fg": "white", "y": 900, "at": 0.4, "size": 50,
                 "w": 740, "sfx": "pop"},
                {"type": "dots", "y": 1110, "at": 1.2, "until": 2.8},
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks(),
            "post": end_alice(rnd)}


def r_sowas(a, rnd):
    post = [{"type": "big", "text": "Так можно\nбыло?", "upper": False, "size": 140, "y": 900, "at": 0.05, "until": 1.9, "in": "pop",
             "sfx": "thud", "out": "fade"},
            {"type": "zp"}]
    post += end_ya(rnd, at=1.9, bg_panel=True)
    return {"music": MUSIC, "music_db": -21,
            "pre": {"dur": 2.5, "bg": "soft", "out": "up", "blocks": [
                pill(lowq(a["q"]), y=940, at=0.0, typ=(0.2, 1.5), size=50, w=920, press=2.1, in_="fade"),
                {"type": "zp", "color": "gray", "shadow": False}]},
            "blocks": base_blocks(),
            "post": {"dur": 4.2, "bg": "coral", "in": "up", "blocks": post}}


def r_pillsubs(a, rnd):
    return {"music": MUSIC, "music_db": -21, "blocks": base_blocks(subs={"style": "pill", "y": 1330, "y_track": 790}),
            "post": end_ya(rnd)}


CONCEPTS = {  # имя: (функция, тестовый вопрос, название)
    "real": (r_real, "32", "Реально помогает"),
    "three": (r_three, "107", "Три ситуации — один рефрен"),
    "when": (r_when, "233", "Когда нужно…"),
    "life": (r_life, "405", "Вопрос как в жизни"),
    "stickers": (r_stickers, "311", "Вопросы в голове"),
    "split": (r_split, "230", "Сплит: Егор | Алиса"),
    "lesson": (r_lesson, "304", "Урок 1 из 1"),
    "mom": (r_mom, "26", "Перешли маме"),
    "fingers": (r_fingers, "362", "Объясняем на пальцах"),
    "naive": (r_naive, "296", "Наивный вопрос — нормально"),
    "city": (r_city, "city:0", "Город"),
    "role": (r_role, "грядки", "Если вы…"),
    "daily": (r_daily, "318", "Вопрос дня"),
    "guess": (r_guess, "431", "А вы бы что посоветовали?"),
    "ring": (r_ring, "312", "Кольцо"),
    "newyear": (r_newyear, "410", "Новый год с Алисой"),
    "screen": (r_screen, "194", "Экран крупно"),
    "alice_chat": (r_alice_chat, "416", "Чат с Алисой AI"),
    "sowas": (r_sowas, "103", "Так можно было?"),
    "pillsubs": (r_pillsubs, "186", "Каждая фраза — запрос"),
}


def make_recipe(name: str, a: dict, var: int = 0) -> Recipe:
    rnd = random.Random(int(hashlib.sha1(f"{name}|{a['q']}|{var}".encode()).hexdigest()[:8], 16))
    r = CONCEPTS[name][0](a, rnd)
    cls = RingRecipe if r.pop("_cls", None) == "ring" else Recipe
    return cls(r, a, var)


# ---------- запуск ----------
def render_one(name: str, sel: str, out: Path, var: int = 0):
    import es_ya_cache
    a = load(sel)
    st = es_ya_cache.states(a)
    R = make_recipe(name, a, var)
    from core.gpu_slots import gpu_slot
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with gpu_slot():
        t1 = time.time()
        core.render(a, st, out, hooks=R, seed=var)
    print(f"{name}: «{a['q']}» очередь {t1 - t0:.0f} с, сборка {time.time() - t1:.0f} с → {out}", flush=True)


def preview(name: str, sel: str, out: Path, var: int = 0, times=None) -> Path:
    import es_ya_cache
    from PIL import Image as I
    a = load(sel)
    st = es_ya_cache.states(a)
    R = make_recipe(name, a, var)
    P = core.Plan(typing_s=len(st["plan"]) / FPS, **R.plan_kw())
    pre, post = R.pre_s(P), R.post_s(P)
    P.off = pre
    R._ready(P)
    if times is None:
        times = [pre * 0.3, pre * 0.85, pre + 1.2, pre + 6, pre + 13, pre + 17, pre + P.t_type + 1.5, pre + P.t_find + 1.6,
                 pre + P.t_full + 0.5, pre + P.t_out + 1.2, pre + P.t_end + post * 0.35, pre + P.t_end + post * 0.92]
    dev = core.Device()
    tiles = []
    for T_ in times:
        if T_ < pre:
            fr = K._nth(R.pre_frames(P), int(T_ * FPS))
        elif T_ >= pre + P.t_end:
            fr = K._nth(R.post_frames(P), min(int((T_ - pre - P.t_end) * FPS), int(post * FPS) - 1))
        else:
            t = T_ - pre
            s = core.frame_spec(t, P, st)
            rd = core.Reader(s["bg"], s["bg"] + 0.1)
            src = rd.at(s["bg"]).clone()
            rd.close()
            fr = src.half()
            if s.get("blur", 0) > 0:
                fr = fr * (1 - s["blur"]) + core.blur(src) * 0.62 * s["blur"]
            if s.get("phone") is not None:
                fr = dev.paste(fr, s["phone"], s["top"], 0, scale=s.get("scale", 1.0))
            fr = R.overlay(t, fr, P)
        im = I.fromarray(fr.clamp(0, 255).byte().cpu().numpy()).resize((360, 640), I.BILINEAR)
        dr = ImageDraw.Draw(im)
        dr.rectangle([140 / 3, 200 / 3, 940 / 3, 1540 / 3], outline=(0, 255, 0))
        dr.text((6, 4), f"{T_:.1f}", fill=(255, 255, 0))
        tiles.append(im)
    cols = 6
    sh = I.new("RGB", (360 * cols, 640 * math.ceil(len(tiles) / cols)))
    for i, im in enumerate(tiles):
        sh.paste(im, ((i % cols) * 360, (i // cols) * 640))
    out.parent.mkdir(parents=True, exist_ok=True)
    sh.save(out, quality=86)
    return out


def progress(done: int, total: int, stage: str):
    p = ROOT / "output/_work/_qa_progress"
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{os.getpid()}.json").write_text(json.dumps({"name": "ES YA v2 — тесты 20 концепций", "stage": stage, "done": done,
                                                       "total": total, "ts": time.time()}, ensure_ascii=False), encoding="utf-8")


def tests(names=None, par=4):
    names = names or list(CONCEPTS)
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = []
    for i, n in enumerate(names):
        k = list(CONCEPTS).index(n) + 1
        out = OUT / f"{k:02d}_{n}.mp4"
        if out.exists():
            continue
        jobs.append((n, CONCEPTS[n][1], out))
    total = len(jobs)
    running, done, fails = [], 0, []
    progress(0, total, "сборка тестов")
    while jobs or running:
        while jobs and len(running) < par:
            n, sel, out = jobs.pop(0)
            log = open(OUT / f"{out.stem}.log", "w", encoding="utf-8")
            p = subprocess.Popen([sys.executable, "-X", "utf8", __file__, n, sel, str(out)], stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
            running.append((p, n, out, log))
            time.sleep(1.5)
        for it in list(running):
            p, n, out, log = it
            if p.poll() is not None:
                running.remove(it)
                log.close()
                done += 1
                if p.returncode != 0 or not out.exists():
                    fails.append(n)
                print(f"[{done}/{total}] {n} {'ok' if p.returncode == 0 else 'ОШИБКА'}", flush=True)
                progress(done, total, "сборка тестов")
        time.sleep(1)
    progress(total, total, "готово")
    print("ошибки:", fails or "нет", flush=True)


def main():
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    var = int(sys.argv[sys.argv.index("--var") + 1]) if "--var" in sys.argv else 0
    if args and args[0] == "tests":
        tests(args[1].split(",") if len(args) > 1 else None)
        return
    if args and args[0] == "preview":
        t0 = time.time()
        preview(args[1], args[2], Path(args[3]), var)
        print(f"лист {args[3]} за {time.time() - t0:.1f} с")
        return
    render_one(args[0], args[1], Path(args[2]), var)


if __name__ == "__main__":
    main()
