"""Яндекс «ES YA»: конструктор концепций. Концепция = рецепт (словарь из готовых блоков) → Hooks для es_ya_core.render.

Рецепт (es_ya_recipes.py):
  vars    {имя: [варианты]}          — выбор на ролик (по вопросу и номеру варианта); в текстах {имя}, {q}, {Q}, {n}, {theme}, {q_core}
  phone   {scale, top, hold}         — место под графику в полноэкранных частях
  music   [имена треков], music_db
  pre     {dur, bg, out, blocks}     — вставка до основы (время — секунды от начала вставки, "end" = её конец)
  blocks  [...]                      — поверх основы; время — числа (секунды основы) или метки:
            start t_type t_find t_ans t_full t_out egor end phone track full kb  (+/- секунды, напр. "t_full+0.4")
  post    {dur, bg, in, blocks}      — после основы
  sfx     [[время, звук]]            — звуки основы (свои: thud chime type bell sting swell whistle beep shutter marker + звуки основы)
Блоки: card plate stamp timer bars checklist chat ticker lower3 note marker badge flash grade zoom shake letterbox.
Каждый блок: at / until / in / out / sfx; у card — typewriter (печать по буквам). Текст: *слово* — цветом акцента, \\n — свой перенос, иначе перенос по смыслу.

  python es_ya_kit.py <рецепт> <номер ответа | часть вопроса> <out.mp4> [--var N] [--sheet]
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import subprocess
import sys
import time
from itertools import combinations
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as core
from es_ya_core import DEV, FPS, H, SR, W

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
MUSIC_DIRS = [ROOT / "downloads/yt_music_fix_1119/noCID", ROOT / "downloads/yt_music_fix_1119"]
ANS = ROOT / "output/_work/es_ya/es_ya_answers.json"
SAFE = (140, 200, 940, 1540)
SS = 2

COL = {"red": (252, 63, 29), "yellow": (255, 204, 0), "black": (0, 0, 0), "white": (255, 255, 255), "ink": (24, 24, 28),
       "gray": (142, 142, 147), "light": (233, 233, 236), "paper": (246, 241, 228), "green": (52, 199, 89), "blue": (10, 132, 255),
       "navy": (14, 22, 46), "dark": (28, 27, 31), "cream": (255, 248, 225), "teal": (0, 160, 150), "pink": (255, 92, 138)}


def C(c, a: int | None = None) -> tuple:
    if c is None:
        return (0, 0, 0, 0)
    if isinstance(c, (list, tuple)):
        rgb, al = tuple(c[:3]), (c[3] if len(c) > 3 else 255)
    elif c.startswith("#"):
        rgb, al = tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)), 255
    else:
        rgb, al = COL[c], 255
    return rgb + ((a if a is not None else al),)


FONTS = {"heavy": "4_display-heavy", "bold": "4_display-bold", "display": "4_display-medium", "medium": "4_text-medium",
         "text": "4_text-regular", "tbold": "4_text-bold"}
_fc: dict = {}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    k = (kind, size)
    if k not in _fc:
        _fc[k] = ImageFont.truetype(str(FD / f"{FONTS[kind]}.woff2"), size)
    return _fc[k]


# ---------- текст ----------
FUNC = set("в во на с со к ко о об обо у из от до за по про для без над под при через перед между и или а но что чтобы как "
           "если когда не ни же ли бы где куда чем".split())
ADJ_END = ("ый", "ий", "ой", "ая", "яя", "ое", "ее", "ые", "ие", "ую", "юю", "ого", "его", "ому", "ему", "ым", "ых", "их")


def wrap_meaning(words: list[str], measure, max_w: float, max_lines: int = 5) -> list[list[int]]:
    """Перенос по смыслу: строки ≤ max_w, не кончаются предлогом/союзом/прилагательным, ровнее по ширине. → индексы слов."""
    n = len(words)
    best, kmin = None, None
    for k in range(1, min(max_lines, n) + 1):
        for cuts in combinations(range(1, n), k - 1):
            idx = (0,) + cuts + (n,)
            ws = [measure(" ".join(words[a:b])) for a, b in zip(idx, idx[1:])]
            if max(ws) > max_w:
                continue
            kmin = k if kmin is None else kmin
            cost = 70.0 * (k - kmin) + ((max(ws) - min(ws)) / max_w * 100 if k > 1 else 0)
            for c in cuts:
                raw = words[c - 1]
                prev, nxt = raw.lower().strip(",.?!:;«»\"*"), words[c].lower().strip(",.?!:;«»\"*")
                cost += 300 * (prev in FUNC) + 200 * prev.isdigit() + 90 * (len(prev) > 3 and prev.endswith(ADJ_END))
                cost -= 25 * (nxt in FUNC) + 30 * raw.endswith((",", ":", "—"))
            if n > 3 and k > 1 and any(b - a == 1 for a, b in zip(idx, idx[1:])):
                cost += 60
            if best is None or cost < best[0]:
                best = (cost, [list(range(a, b)) for a, b in zip(idx, idx[1:])])
        if kmin is not None and k >= kmin + 1:
            break
    return best[1] if best else [list(range(n))]


def parse_rich(s: str) -> list[tuple[str, bool]]:
    out, acc = [], False
    for w in s.split(" "):
        if not w:
            continue
        flag = acc or w.startswith("*")
        if w.count("*") % 2 == 1:
            acc = not acc
        out.append((w.replace("*", ""), flag or (w.endswith("*") and w.count("*") >= 1)))
    return out


def _shadow(img: Image.Image, blur: int, op: float, off: tuple[int, int]) -> Image.Image:
    a = img.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh.putalpha(a)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(sh, off)
    out.alpha_composite(img)
    return out


def text_img(text: str, kind="heavy", size=80, color="white", acc="yellow", max_w=760, align="center", lh=1.08,
             shadow=True, plate=None, pad=(34, 20), radius=26, upper=False, outline=None, chars: int | None = None,
             max_lines=5) -> Image.Image:
    """Текст (с акцентами и переносом по смыслу) → RGBA 1×. chars — показать только первые N букв (печатная машинка)."""
    if upper:
        text = text.upper()
    fnt = font(kind, size * SS)
    if "\n" in text:
        lines = [parse_rich(ln) for ln in text.split("\n")]
    else:
        rich = parse_rich(text)
        idx = wrap_meaning([w for w, _ in rich], lambda s: fnt.getlength(s), max_w * SS, max_lines)
        lines = [[rich[i] for i in ln] for ln in idx]
    LH = int(fnt.size * lh)
    widths = [fnt.getlength(" ".join(w for w, _ in ln)) for ln in lines]
    m = 40 * SS
    cw, ch = int(max(widths)) + 2 * m, LH * len(lines) + 2 * m
    im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    left = chars if chars is not None else 10 ** 6
    for i, ln in enumerate(lines):
        x = m + ((max(widths) - widths[i]) / 2 if align == "center" else (max(widths) - widths[i] if align == "right" else 0))
        y = m + i * LH
        for j, (w, f) in enumerate(ln):
            s = w + (" " if j < len(ln) - 1 else "")
            vis = s[:max(0, left)]
            left -= len(s)
            if vis:
                kw = dict(font=fnt, fill=C(acc if f else color))
                if outline:
                    kw.update(stroke_width=int(outline[1] * SS), stroke_fill=C(outline[0]))
                d.text((x, y), vis, **kw)
            x += fnt.getlength(s)
    # обрезка по полной строке (а не по видимой части), чтобы при печати текст не «ездил»
    full = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    dd = ImageDraw.Draw(full)
    for i, ln in enumerate(lines):
        x = m + ((max(widths) - widths[i]) / 2 if align == "center" else (max(widths) - widths[i] if align == "right" else 0))
        dd.text((x, m + i * LH), " ".join(w for w, _ in ln), font=fnt, fill=(255, 255, 255, 255),
                **({"stroke_width": int(outline[1] * SS)} if outline else {}))
    bb = full.getbbox() or (0, 0, 2, 2)
    im = im.crop(bb)
    if plate is not None:
        px, py = pad[0] * SS, pad[1] * SS
        pl = Image.new("RGBA", (im.width + 2 * px, im.height + 2 * py), (0, 0, 0, 0))
        ImageDraw.Draw(pl).rounded_rectangle([0, 0, pl.width - 1, pl.height - 1], radius=radius * SS, fill=C(plate))
        pl.alpha_composite(im, (px, py))
        im = pl
    if shadow:
        sm = 26 * SS
        big = Image.new("RGBA", (im.width + 2 * sm, im.height + 2 * sm), (0, 0, 0, 0))
        big.alpha_composite(im, (sm, sm))
        im = _shadow(big, 9 * SS, 0.5 if plate is None else 0.35, (0, 3 * SS))
    return im.resize((max(1, im.width // SS), max(1, im.height // SS)), Image.LANCZOS)


# ---------- спрайты ----------
class Spr:
    def __init__(self, img: Image.Image):
        a = np.asarray(img.convert("RGBA"), dtype=np.float32)
        al = a[..., 3:4] / 255.0
        self.p = torch.from_numpy(a[..., :3] * al).to(DEV).half()
        self.a = torch.from_numpy(al[..., 0].copy()).to(DEV).half()
        self.h, self.w = self.a.shape


def put(fr: torch.Tensor, s: Spr, cx: float, cy: float, scale: float = 1.0, alpha: float = 1.0, xclip=None, wfrac: float = 1.0,
        left: float | None = None) -> torch.Tensor:
    """Спрайт центром в (cx, cy) (или левым краем left); масштаб вокруг центра; wfrac — показать левую долю ширины."""
    if alpha <= 0.003 or wfrac <= 0:
        return fr
    p, a = s.p, s.a
    if wfrac < 1:
        wv = max(1, int(s.w * wfrac))
        p, a = p[:, :wv], a[:, :wv]
    if abs(scale - 1) > 1e-3:
        h2, w2 = max(2, round(a.shape[0] * scale)), max(2, round(a.shape[1] * scale))
        t = torch.cat([p, a[..., None]], 2).permute(2, 0, 1)[None].float()
        t = F.interpolate(t, size=(h2, w2), mode="bilinear", align_corners=False, antialias=scale < 1)[0].permute(1, 2, 0).half()
        p, a = t[..., :3], t[..., 3]
    h, w = a.shape
    x = int(round(left)) if left is not None else int(round(cx - w / 2))
    y = int(round(cy - h / 2))
    xa, xb = xclip if xclip else (0, W)
    y0, y1, x0, x1 = max(0, y), min(H, y + h), max(xa, x), min(xb, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    aa = a[y0 - y:y1 - y, x0 - x:x1 - x, None] * alpha
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - aa) + p[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    return fr


# ---------- время и анимация ----------
def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def back(x: float) -> float:
    x = min(1.0, max(0.0, x)) - 1
    return 1 + 2.4 * x ** 3 + 1.4 * x ** 2


def anim(t, t0, t1, a_in="up", a_out="fade", din=0.28, dout=0.22):
    """→ (alpha, scale, dx, dy) или None, если блока не видно."""
    if t < t0 or t >= t1:
        return None
    al, sc, dx, dy = 1.0, 1.0, 0.0, 0.0
    if a_in == "stamp":
        k = (t - t0) / 0.13
        if k < 1:
            sc, al = 1.9 - 0.9 * k * k, min(1, k * 1.6)
        elif t - t0 < 0.3:
            dx = math.sin((t - t0) * 90) * 5 * (1 - (t - t0 - 0.13) / 0.17)
    else:
        k = (t - t0) / din
        if k < 1:
            if a_in == "pop":
                sc, al = 0.55 + 0.45 * back(k), min(1.0, k * 2.5)
            elif a_in == "fade":
                al = ease(k)
            elif a_in == "up":
                dy, al = 80 * (1 - ease(k)), ease(k)
            elif a_in == "down":
                dy, al = -80 * (1 - ease(k)), ease(k)
            elif a_in == "left":
                dx = -W * (1 - ease(k))
            elif a_in == "right":
                dx = W * (1 - ease(k))
            elif a_in == "zoom":
                sc, al = 1.45 - 0.45 * ease(k), ease(k)
    if a_out != "none":
        k = (t1 - t) / dout
        if k < 1:
            if a_out == "fade":
                al *= ease(k)
            elif a_out == "up":
                dy -= 320 * (1 - k) ** 2
                al *= ease(k * 1.4)
            elif a_out == "down":
                dy += 320 * (1 - k) ** 2
                al *= ease(k * 1.4)
            elif a_out == "pop":
                sc *= 0.8 + 0.2 * k
                al *= ease(k)
            elif a_out == "left":
                dx -= W * (1 - k) ** 2
            elif a_out == "right":
                dx += W * (1 - k) ** 2
    return al, sc, dx, dy


def names_core(P) -> dict:
    return {"start": 0.0, "t_type": P.t_type, "t_find": P.t_find, "t_ans": P.t_ans, "t_full": P.t_full, "t_out": P.t_out,
            "egor": P.t_out + 0.3, "end": P.t_end, "phone": 11.75, "track": 14.88, "full": 20.6, "kb": 17.35}


def T(expr, names: dict) -> float:
    if isinstance(expr, (int, float)):
        return float(expr)
    m = re.fullmatch(r"\s*([a-z_]+)?\s*(([+-])\s*([\d.]+))?\s*", str(expr))
    if not m:
        raise ValueError(f"время: {expr!r}")
    v = names[m.group(1)] if m.group(1) else 0.0
    if m.group(2):
        v += float(m.group(4)) * (1 if m.group(3) == "+" else -1)
    return v


def egor_rows(t: float, P) -> int:
    """Сколько строк сверху сейчас — чистый Егор (для фильтров/зума, чтобы не трогать экран телефона)."""
    if P is None or t < 11.75 or t >= P.t_out + 0.3:
        return H
    if 15.2 <= t < 20.6:
        return max(0, int(core.src_track(t)) - 8)
    return 0


# ---------- звуки ----------
TEXT_SFX = "H"             # звук появления текста (thud/pop): A — синтез как было; B–H — варианты со страницы sfx.html (выбор юзера)
_TS_FILES = {"C": ("pop/bubble06_351337.mp3", 0.7, 0.45), "D": ("pop/minimal_467466.mp3", 0.7, 0.45), "E": ("pop/sharp_328170.mp3", 0.7, 0.4),
             "F": ("click/computer_352734.mp3", 0.3, 0.45), "H": ("whoosh/simple_382724.mp3", 0.6, 0.4)}
_TS_CACHE: dict = {}


def text_sfx() -> np.ndarray | None:
    k = TEXT_SFX
    if k == "A":
        return None
    if k not in _TS_CACHE:
        if k in _TS_FILES:
            f, dur, pk = _TS_FILES[k]
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ROOT / "downloads/drops_beats/sfx" / f), "-t", str(dur), "-ac", "2",
                                  "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
            x = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
            x = x[int(np.argmax(np.abs(x).max(1) > 0.02)):]
            fl = min(len(x), int(0.06 * SR)); x[len(x) - fl:] *= np.linspace(1, 0, fl)[:, None]
        else:
            t = np.arange(int((0.16 if k == "B" else 0.18) * SR)) / SR
            if k == "B":
                y = np.sin(2 * np.pi * np.cumsum(380 + 900 * np.exp(-t * 45)) / SR) * np.exp(-t * 30); pk = 0.45
            else:
                y = np.sin(2 * np.pi * 820 * t) * np.exp(-t * 38) + 0.5 * np.sin(2 * np.pi * 1640 * t) * np.exp(-t * 60); pk = 0.35
            x = np.stack([y, y], 1)
        _TS_CACHE[k] = (x / max(1e-6, np.abs(x).max()) * pk).astype(np.float32)
    return _TS_CACHE[k]


def sfx2(kind: str, rnd: np.random.Generator) -> np.ndarray:
    if kind in ("thud", "pop", "chime", "bell", "sting", "marker", "whoosh") and text_sfx() is not None:   # юзер 16.12: свуш H везде
        return text_sfx()
    def T_(d):
        n = int(d * SR)
        return n, np.arange(n) / SR
    if kind == "thud":
        n, t = T_(0.45)
        x = np.sin(2 * np.pi * (55 + 60 * np.exp(-t * 25)) * t) * np.exp(-t * 9) * 0.9 + rnd.standard_normal(n) * np.exp(-t * 60) * 0.35
    elif kind == "chime":
        n, t = T_(1.6)
        a = (np.sin(2 * np.pi * 1046.5 * t) + 0.3 * np.sin(2 * np.pi * 2093 * t)) * np.exp(-t * 3.2)
        t2 = np.clip(t - 0.45, 0, None)
        b = (np.sin(2 * np.pi * 784 * t2) + 0.3 * np.sin(2 * np.pi * 1568 * t2)) * np.exp(-t2 * 3) * (t >= 0.45)
        x = (a + b) * 0.2
    elif kind == "type":
        n, t = T_(0.05)
        x = rnd.standard_normal(n) * np.exp(-t * 180) * 0.45 + np.sin(2 * np.pi * rnd.uniform(1500, 2100) * t) * np.exp(-t * 250) * 0.2
    elif kind == "bell":
        n, t = T_(1.0)
        x = (np.sin(2 * np.pi * 2637 * t) + 0.4 * np.sin(2 * np.pi * 3951 * t)) * np.exp(-t * 6) * 0.2
    elif kind == "sting":
        n, t = T_(1.8)
        ch = sum(np.sign(np.sin(2 * np.pi * f * t)) * 0.12 for f in (110, 164.8, 220, 261.6))
        lp = np.convolve(ch, np.ones(24) / 24, "same")
        x = lp * np.exp(-t * 1.6) * 0.8 + np.sin(2 * np.pi * (60 * np.exp(-t * 2) + 35) * t) * np.exp(-t * 2.5) * 0.7
    elif kind == "swell":
        n, t = T_(1.4)
        ch = sum(np.sin(2 * np.pi * f * t) for f in (261.6, 329.6, 392, 523.3)) * 0.07
        x = (ch + rnd.standard_normal(n) * 0.04) * (t / t[-1]) ** 2.2
    elif kind == "whistle":
        n, t = T_(0.7)
        x = np.sin(2 * np.pi * (2900 + 120 * np.sin(2 * np.pi * 32 * t)) * t) * 0.28 * np.minimum(1, t * 40) * np.minimum(1, (t[-1] - t) * 12)
    elif kind == "beep":
        n, t = T_(0.14)
        x = np.sin(2 * np.pi * 1000 * t) * 0.3 * np.minimum(1, (t[-1] - t) * 60)
    elif kind == "shutter":
        n, t = T_(0.12)
        x = rnd.standard_normal(n) * (np.exp(-t * 90) + 0.6 * np.exp(-np.clip(t - 0.06, 0, None) * 120) * (t > 0.06)) * 0.4
    elif kind == "marker":
        n, t = T_(0.38)
        nz = rnd.standard_normal(n)
        nz = nz - np.convolve(nz, np.ones(6) / 6, "same")
        x = nz * (0.5 + 0.5 * np.sin(2 * np.pi * 9 * t)) * 0.25 * np.minimum(1, t * 30) * np.minimum(1, (t[-1] - t) * 20)
    else:
        return core.sfx(kind, rnd)
    return np.stack([x, x], 1).astype(np.float32)


# ---------- блоки ----------
class Block:
    sfx_default = None

    def __init__(self, d: dict, R: "Recipe"):
        self.d, self.R = d, R
        self.cache: dict = {}
        self.span = None

    def times(self, names: dict):
        self.span = (T(self.d.get("at", "start" if "start" in names else 0), names), T(self.d.get("until", "end"), names))
        return self.span

    def sfx(self, names: dict) -> list:
        k = self.d.get("sfx", self.sfx_default)
        return [(self.span[0] + float(self.d.get("sfx_dt", 0)), k)] if k else []

    def a(self, t, din=0.28, dout=0.22):
        t0, t1 = self.span
        return anim(t, t0, t1, self.d.get("in", "up"), self.d.get("out", "fade"), din, dout)

    def spr(self, key, make):
        if key not in self.cache:
            if len(self.cache) > 600:
                self.cache.clear()
            self.cache[key] = Spr(make())
        return self.cache[key]

    def draw(self, fr, t, P):
        raise NotImplementedError


def tl_value(v, t, names):
    """Значение или шкала [[время, значение], …] → (значение, время последней смены)."""
    if isinstance(v, list) and v and isinstance(v[0], list):
        cur, tc = v[0][1], T(v[0][0], names)
        for tt, val in v:
            if T(tt, names) <= t:
                cur, tc = val, T(tt, names)
        return cur, tc
    return v, None


class Plate(Block):
    """Плашка/надпись. text может меняться по шкале; repop — «поп» на каждой смене."""

    def draw(self, fr, t, P):
        st = self.a(t)
        if not st:
            return
        al, sc, dx, dy = st
        txt, tc = tl_value(self.d["text"], t, self.R.names)
        d = self.d
        if d.get("repop") and tc is not None and tc > self.span[0] and t - tc < 0.25:
            k = (t - tc) / 0.25
            sc *= 0.7 + 0.3 * back(k)
        s = self.spr(txt, lambda: text_img(txt, d.get("font", "bold"), d.get("size", 60), d.get("color", "white"), d.get("acc", "yellow"),
                                           d.get("w", 760), d.get("align", "center"), d.get("lh", 1.08), d.get("shadow", True),
                                           d.get("plate"), tuple(d.get("pad", (34, 20))), d.get("radius", 26), d.get("upper", False),
                                           d.get("outline")))
        put(fr, s, d.get("x", 540) + dx, d.get("y", 266) + dy, sc, al * d.get("opacity", 1.0))

    def sfx(self, names):
        out = super().sfx(names)
        if self.d.get("repop") and self.d.get("sfx") and isinstance(self.d["text"], list):
            out += [(T(tt, names), self.d["sfx"]) for tt, _ in self.d["text"][1:]]
        return out


class Card(Block):
    """Титр: kicker (маленькая плашка) + title (крупно) + sub; появление лесенкой; type — печатная машинка у title."""

    def _parts(self):
        d = self.d
        if "parts" in self.cache:
            return self.cache["parts"]
        parts = []
        if d.get("kicker"):
            parts.append(("kicker", Spr(text_img(d["kicker"], "tbold", d.get("ksize", 38), d.get("kcolor", "white"), "yellow", 900,
                                                 plate=d.get("kbg", "red"), pad=(22, 12), radius=12, upper=True, shadow=d.get("shadow", True)))))
        if d.get("title"):
            parts.append(("title", Spr(text_img(d["title"], d.get("font", "heavy"), d.get("size", 96), d.get("color", "white"),
                                                d.get("acc", "yellow"), d.get("w", 780), shadow=d.get("shadow", True), upper=d.get("upper", False)))))
        if d.get("sub"):
            parts.append(("sub", Spr(text_img(d["sub"], "medium", d.get("ssize", 46), d.get("scolor", d.get("color", "white")),
                                              d.get("acc", "yellow"), d.get("w", 780), shadow=d.get("shadow", True)))))
        gap = d.get("gap", 18)
        tot = sum(s.h for _, s in parts) + gap * (len(parts) - 1)
        y = d.get("y", 860) - tot / 2
        lay = []
        for name, s in parts:
            lay.append((name, s, y + s.h / 2))
            y += s.h + gap
        self.cache["parts"] = lay
        return lay

    def draw(self, fr, t, P):
        d = self.d
        t0, t1 = self.span
        if not (t0 <= t < t1):
            return
        if d.get("panel"):
            pk = ("panel",)
            if pk not in self.cache:
                lay = self._parts()
                top = min(y - s.h / 2 for _, s, y in lay) - 40
                bot = max(y + s.h / 2 for _, s, y in lay) + 40
                im = Image.new("RGBA", (d.get("pw", 860), int(bot - top)), (0, 0, 0, 0))
                ImageDraw.Draw(im).rounded_rectangle([0, 0, im.width - 1, im.height - 1], 36, fill=C(d["panel"], d.get("palpha", 235)))
                self.cache[pk] = (Spr(im), (top + bot) / 2)
            ps, pcy = self.cache[pk]
            st = anim(t, t0, t1, d.get("in", "up"), d.get("out", "fade"))
            if st:
                put(fr, ps, 540 + st[2], pcy + st[3], st[1], st[0])
        for i, (name, s, cy) in enumerate(self._parts()):
            st = anim(t, t0 + i * d.get("stagger", 0.09), t1, d.get("in", "up"), d.get("out", "fade"))
            if not st:
                continue
            al, sc, dx, dy = st
            if name == "title" and d.get("typewriter"):
                n = len(d["title"].replace("*", ""))
                k = int(min(n, max(0, (t - t0 - i * d.get("stagger", 0.09)) / d.get("type_dur", 1.2) * n)))
                s = self.spr(("ty", k), lambda: text_img(d["title"], d.get("font", "heavy"), d.get("size", 96), d.get("color", "white"),
                                                          d.get("acc", "yellow"), d.get("w", 780), shadow=d.get("shadow", True), chars=k))
                al, sc, dx, dy = (st[0] if t - t0 > 0.05 else 1.0), 1.0, 0.0, 0.0
                al = 1.0 if al > 0 else 0
            put(fr, s, d.get("x", 540) + dx, cy + dy, sc, al)

    def sfx(self, names):
        out = super().sfx(names)
        d = self.d
        if d.get("typewriter") and d.get("title"):
            n = len(d["title"].replace("*", ""))
            st = self.span[0] + d.get("stagger", 0.09) * (1 if d.get("kicker") else 0)
            out += [(st + i / n * d.get("type_dur", 1.2), "type") for i in range(n) if d["title"].replace("*", "")[i] != " "]
        return out


class Stamp(Block):
    sfx_default = "thud"

    def draw(self, fr, t, P):
        d = self.d
        t0, t1 = self.span
        st = anim(t, t0, t1, "stamp", d.get("out", "fade"))
        if not st:
            return

        def make():
            fnt = font("heavy", d.get("size", 110) * SS)
            txt = d["text"].upper()
            lines = txt.split("\n")
            tw = max(fnt.getlength(l) for l in lines)
            lh = int(fnt.size * 1.02)
            b = 22 * SS
            im = Image.new("RGBA", (int(tw + 4 * b), int(lh * len(lines) + 3 * b)), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)
            c = C(d.get("color", "red"))
            dr.rounded_rectangle([b // 2, b // 2, im.width - b // 2, im.height - b // 2], 18 * SS, outline=c, width=9 * SS)
            dr.rounded_rectangle([b + 2 * SS, b + 2 * SS, im.width - b - 2 * SS, im.height - b - 2 * SS], 12 * SS, outline=c, width=3 * SS)
            for i, l in enumerate(lines):
                dr.text(((im.width - fnt.getlength(l)) / 2, 1.3 * b + i * lh - fnt.size * 0.12), l, font=fnt, fill=c)
            rng = np.random.default_rng(len(txt))
            a = np.asarray(im.getchannel("A")).astype(np.float32)
            nz = rng.random((im.height // 6 + 1, im.width // 6 + 1))
            nz = np.kron(nz, np.ones((6, 6)))[:im.height, :im.width]
            a *= np.where(nz < 0.13, 0.25, 1.0)
            im.putalpha(Image.fromarray(a.astype(np.uint8)))
            im = im.rotate(d.get("angle", -10), resample=Image.BICUBIC, expand=True)
            return im.resize((im.width // SS, im.height // SS), Image.LANCZOS)
        put(fr, self.spr("s", make), d.get("x", 540) + st[2], d.get("y", 300) + st[3], st[1], st[0] * d.get("opacity", 0.95))


class Timer(Block):
    """Секундомер: от at, стоп на stop; fmt «ss.cc» / «mm:ss.cc» / «mm:ss»; down — обратный отсчёт от from."""

    def draw(self, fr, t, P):
        d = self.d
        st = self.a(t)
        if not st:
            return
        stop = T(d.get("stop", "end"), self.R.names)
        el = min(t, stop) - self.span[0]
        v = max(0.0, float(d.get("from", 0)) - el) if d.get("down") else el + float(d.get("from", 0))
        fmt = d.get("fmt", "ss.cc")
        mm, ss, cc = int(v // 60), int(v % 60), int((v * 100) % 100)
        txt = {"ss.cc": f"{int(v):02d}.{cc:02d}", "mm:ss.cc": f"{mm:02d}:{ss:02d}.{cc:02d}", "mm:ss": f"{mm:02d}:{ss:02d}"}[fmt]
        size = d.get("size", 92)
        fg = d.get("color", "white") if t < stop else d.get("stop_color", d.get("color", "white"))
        if "cells" not in self.cache:
            fnt = font("bold", size * SS)
            cw = max(fnt.getlength(c) for c in "0123456789")
            self.cache["cells"] = cw / SS
        cw = self.cache["cells"]
        widths = [cw if c.isdigit() else cw * 0.45 for c in txt]
        tot = sum(widths)
        if d.get("plate"):
            pk = ("plate", len(txt))
            if pk not in self.cache:
                im = Image.new("RGBA", (int(tot + 2 * 34), int(size * 1.25)), (0, 0, 0, 0))
                ImageDraw.Draw(im).rounded_rectangle([0, 0, im.width - 1, im.height - 1], 24, fill=C(d["plate"], d.get("palpha", 235)))
                self.cache[pk] = Spr(im)
            put(fr, self.cache[pk], d.get("x", 540) + st[2], d.get("y", 266) + st[3], st[1], st[0])
        if d.get("label"):
            ls = self.spr(("lab",), lambda: text_img(d["label"], "tbold", 32, d.get("lcolor", "white"), "yellow", 600, upper=True,
                                                    plate=d.get("lplate"), pad=(16, 8), radius=10))
            put(fr, ls, d.get("x", 540) + st[2], d.get("y", 266) - size * 0.62 - ls.h / 2 + 18 + st[3], 1, st[0])
        x = d.get("x", 540) - tot / 2 + st[2]
        for c, wdt in zip(txt, widths):
            cs = self.spr(("c", c, fg), lambda: text_img(c, "bold", size, fg, fg, 400, shadow=not d.get("plate")))
            put(fr, cs, x + wdt / 2, d.get("y", 266) + st[3] + (size * 0.27 if c == "." else 0), st[1], st[0])
            x += wdt


class Bars(Block):
    """Полосы прогресса: bars=[{label, from, to, max, color, end}]; end — подпись в конце полосы."""

    def draw(self, fr, t, P):
        d = self.d
        st = self.a(t)
        if not st:
            return
        al, sc, dx, dy = st
        bw, bh = d.get("w", 760), d.get("h", 34)
        y = d.get("y", 300)
        for i, b in enumerate(d["bars"]):
            yy = y + i * d.get("step", 118) + dy
            f0, f1 = T(b.get("from", "start"), self.R.names), T(b.get("to", "end"), self.R.names)
            frac = min(float(b.get("max", 1.0)), max(0.0, (t - f0) / max(1e-3, f1 - f0)) * float(b.get("max", 1.0)))
            lab = self.spr(("l", i), lambda b=b: text_img(b["label"], "tbold", 34, d.get("color", "white"), "yellow", 600, align="left"))
            put(fr, lab, 0, yy - bh / 2 - lab.h / 2 + 10, 1, al, left=540 - bw / 2 - 26 + dx)
            pct = f"{int(round(frac * 100))}%" if not (frac >= 0.999 and b.get("end")) else b["end"]
            ps = self.spr(("p", i, pct), lambda: text_img(pct, "tbold", 34, b.get("color", "yellow"), "yellow", 600))
            put(fr, ps, 540 + bw / 2 - ps.w / 2 + 26 + dx, yy - bh / 2 - ps.h / 2 + 10, 1, al)
            tr = self.spr(("tr",), lambda: _rr(bw, bh, C("white", 60)))
            put(fr, tr, 540 + dx, yy + bh / 2, 1, al)
            fl = self.spr(("fl", i), lambda b=b: _rr(bw, bh, C(b.get("color", "yellow"))))
            put(fr, fl, 540 + dx, yy + bh / 2, 1, al, wfrac=frac, left=540 - bw / 2 + dx)


def _rr(w, h, fill, r=None) -> Image.Image:
    im = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], (r if r is not None else h / 2) * SS, fill=fill)
    return im.resize((w, h), Image.LANCZOS)


class Checklist(Block):
    """Список с галочками: items=[[текст, время галочки]], title; панель."""

    def _lay(self):
        if "lay" in self.cache:
            return self.cache["lay"]
        d = self.d
        w = d.get("w", 780)
        rows = []
        for i, (txt, _) in enumerate(d["items"]):
            for on in (0, 1):
                im = text_img(txt, "medium", d.get("size", 40), "ink" if not on else "gray", "red", w - 130, align="left", shadow=False)
                if on:
                    dr = ImageDraw.Draw(im)
                    dr.line([(0, im.height * 0.55), (im.width, im.height * 0.55)], fill=C("red"), width=4)
                rows.append(((i, on), im))
        title = text_img(d["title"], "heavy", d.get("tsize", 52), "ink", "red", w - 60, align="left", shadow=False) if d.get("title") else None
        rh = max(im.height for _, im in rows) + 26
        th = (title.height + 30) if title else 0
        ph = th + rh * len(d["items"]) + 50
        pan = Image.new("RGBA", (w, ph), (0, 0, 0, 0))
        ImageDraw.Draw(pan).rounded_rectangle([0, 0, w - 1, ph - 1], 34, fill=C(d.get("panel", "white"), d.get("palpha", 245)))
        if title:
            pan.alpha_composite(title, (40, 32))
        box0 = Image.new("RGBA", (46 * SS, 46 * SS), (0, 0, 0, 0))
        ImageDraw.Draw(box0).rounded_rectangle([3 * SS, 3 * SS, 43 * SS, 43 * SS], 10 * SS, outline=C("gray"), width=4 * SS)
        box1 = Image.new("RGBA", (46 * SS, 46 * SS), (0, 0, 0, 0))
        dr = ImageDraw.Draw(box1)
        dr.rounded_rectangle([0, 0, 46 * SS - 1, 46 * SS - 1], 12 * SS, fill=C("red"))
        dr.line([(11 * SS, 24 * SS), (20 * SS, 33 * SS), (36 * SS, 14 * SS)], fill=C("white"), width=6 * SS, joint="curve")
        lay = dict(pan=Spr(pan), ph=ph, w=w, th=th, rh=rh, rows={k: Spr(im) for k, im in rows},
                   box=[Spr(box0.resize((46, 46), Image.LANCZOS)), Spr(box1.resize((46, 46), Image.LANCZOS))])
        self.cache["lay"] = lay
        return lay

    def draw(self, fr, t, P):
        d = self.d
        st = self.a(t)
        if not st:
            return
        al, sc, dx, dy = st
        L = self._lay()
        cy = d.get("y", 600)
        top = cy - L["ph"] / 2 + dy
        put(fr, L["pan"], 540 + dx, cy + dy, 1, al * d.get("opacity", 1))
        x0 = 540 - L["w"] / 2 + 40 + dx
        for i, (txt, tt) in enumerate(d["items"]):
            ti = T(tt, self.R.names)
            on = t >= ti
            ry = top + L["th"] + 30 + i * L["rh"] + L["rh"] / 2
            k = (t - ti) / 0.22
            bsc = (0.6 + 0.4 * back(k)) if on and k < 1 else 1.0
            put(fr, L["box"][1 if on else 0], x0 + 23, ry, bsc, al)
            rs = L["rows"][(i, 1 if on else 0)]
            put(fr, rs, 0, ry, 1, al * (min(1, 0.4 + k) if on else 1), left=x0 + 70)

    def sfx(self, names):
        return super().sfx(names) + [(T(tt, names), self.d.get("tick_sfx", "pop")) for _, tt in self.d["items"]]


class Chat(Block):
    """Переписка: msgs=[{at, text, side: left|right, name}], typing — точки перед сообщениями слева."""

    def draw(self, fr, t, P):
        d = self.d
        st = self.a(t, 0.2, 0.2)
        if not st:
            return
        al = st[0]
        msgs = []
        for m in d["msgs"]:
            tm = T(m["at"], self.R.names)
            if t >= tm - (d.get("typing", 0.7) if m.get("side", "left") == "left" else 0):
                msgs.append((m, tm))
        if not msgs:
            return
        items = []
        for m, tm in msgs:
            side = m.get("side", "left")
            if t < tm:
                items.append(("dots", side, self.spr(("dots", int(t * 6) % 3), lambda k=int(t * 6) % 3: _dots(k)), tm))
            else:
                bg, fg = (d.get("lbg", "light"), "ink") if side == "left" else (d.get("rbg", "red"), "white")
                s = self.spr(("m", m["text"], side), lambda m=m, bg=bg, fg=fg: _bubble(m["text"], bg, fg, m.get("name"), d.get("size", 42)))
                items.append(("msg", side, s, tm))
        gap = 22
        ys, y = [], d.get("top", 280)
        for _, _, s, _ in items:
            ys.append(y)
            y += s.h + gap
        shift = max(0, y - gap - d.get("bottom", 1500))
        for (kind, side, s, tm), yy in zip(items, ys):
            k = min(1.0, (t - max(tm - (d.get("typing", 0.7) if kind == "dots" else 0), 0)) / 0.22) if kind == "msg" else 1.0
            sc = 0.7 + 0.3 * back(k) if kind == "msg" else 1.0
            cx = 160 + s.w / 2 if side == "left" else 920 - s.w / 2
            put(fr, s, cx, yy - shift + s.h / 2, sc, al * min(1, k * 2))

    def sfx(self, names):
        return super().sfx(names) + [(T(m["at"], names), "pop" if m.get("side", "left") == "left" else "tap") for m in self.d["msgs"]]


def _dots(k: int) -> Image.Image:
    im = Image.new("RGBA", (150 * SS, 84 * SS), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle([0, 0, im.width - 1, im.height - 1], 42 * SS, fill=C("light"))
    for i in range(3):
        y = 42 - (8 if i == k else 0)
        dr.ellipse([(36 + i * 39 - 9) * SS, (y - 9) * SS, (36 + i * 39 + 9) * SS, (y + 9) * SS], fill=C("gray"))
    return im.resize((150, 84), Image.LANCZOS)


def _bubble(text, bg, fg, name, size) -> Image.Image:
    body = text_img(text, "medium", size, fg, "yellow" if fg == "white" else "red", 560, align="left", shadow=False, lh=1.18)
    nm = text_img(name, "tbold", 28, "red" if bg != "red" else "white", "red", 560, align="left", shadow=False) if name else None
    pw, ph = 30, 22
    w = max(body.width, nm.width if nm else 0) + 2 * pw
    h = body.height + 2 * ph + ((nm.height + 10) if nm else 0)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], 34, fill=C(bg))
    y = ph
    if nm:
        im.alpha_composite(nm, (pw, y))
        y += nm.height + 10
    im.alpha_composite(body, (pw, y))
    sh = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    sh.alpha_composite(im, (20, 20))
    return _shadow(sh, 10, 0.25, (0, 4))


class Ticker(Block):
    def draw(self, fr, t, P):
        d = self.d
        st = self.a(t, 0.25, 0.2)
        if not st:
            return
        al, sc, dx, dy = st
        y = d.get("y", 1470) + dy
        bh = d.get("h", 66)
        lab = self.spr("lab", lambda: text_img(d.get("label", "НОВОСТИ"), "heavy", 36, "white", "yellow", 400, upper=True, shadow=False))
        lw = lab.w + 40
        bar = self.spr("bar", lambda: _rr(800, bh, C(d.get("bg", "white")), 8))
        put(fr, bar, 540 + dx, y, 1, al)
        lb = self.spr("lbg", lambda: _rr(lw, bh, C(d.get("lbg", "red")), 8))
        put(fr, lb, 0, y, 1, al, left=140 + dx)
        put(fr, lab, 140 + lw / 2 + dx, y, 1, al)
        txt = self.spr("txt", lambda: text_img(("   •   ".join(d["items"]) if d.get("items") else d["text"]) + "   •   ", "bold", 38,
                                              d.get("color", "ink"), "red", 100000, align="left", shadow=False, max_lines=1))
        off = (t - self.span[0]) * d.get("speed", 170)
        x = 140 + lw + 24 + 660 - off % (txt.w + 660) + dx
        put(fr, txt, 0, y, 1, al, xclip=(140 + lw + 10, 930), left=x)


class Lower3(Block):
    def draw(self, fr, t, P):
        d = self.d
        st = anim(t, *self.span, d.get("in", "left"), d.get("out", "left"), 0.35, 0.3)
        if not st:
            return
        al, sc, dx, dy = st
        a = self.spr("a", lambda: text_img(d["title"], "heavy", d.get("size", 56), "white", "yellow", 760, align="left", plate=d.get("color", "red"),
                                          pad=(26, 14), radius=10, shadow=False, upper=d.get("upper", True)))
        y = d.get("y", 1400) + dy
        put(fr, a, 0, y, 1, al, left=160 + dx)
        if d.get("sub"):
            b = self.spr("b", lambda: text_img(d["sub"], "medium", d.get("ssize", 38), "ink", "red", 760, align="left", plate="white",
                                              pad=(24, 12), radius=10, shadow=False))
            put(fr, b, 0, y + a.h / 2 + b.h / 2 + 6, 1, al, left=160 + dx * 1.15)


class Note(Block):
    sfx_default = "pop"

    def draw(self, fr, t, P):
        d = self.d
        st = anim(t, *self.span, d.get("in", "pop"), d.get("out", "fade"))
        if not st:
            return

        def make():
            body = text_img(d["text"], d.get("font", "medium"), d.get("size", 40), d.get("color", "ink"), "red", d.get("w", 300) - 50,
                            shadow=False, lh=1.15)
            w = max(d.get("w", 300), body.width + 50)
            h = max(d.get("minh", 0), body.height + 60)
            im = Image.new("RGBA", (w + 60, h + 60), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)
            dr.rectangle([30, 30, 30 + w, 30 + h], fill=C(d.get("bg", "yellow")))
            dr.polygon([(30 + w - 40, 30 + h), (30 + w, 30 + h - 40), (30 + w, 30 + h)], fill=(0, 0, 0, 40))
            if d.get("tape", True):
                dr.rectangle([30 + w / 2 - 60, 18, 30 + w / 2 + 60, 46], fill=(255, 255, 255, 150))
            im.alpha_composite(body, (30 + (w - body.width) // 2, 30 + (h - body.height) // 2))
            im = _shadow(im, 12, 0.35, (4, 8))
            return im.rotate(d.get("angle", -4), resample=Image.BICUBIC, expand=True)
        put(fr, self.spr("n", make), d.get("x", 540) + st[2], d.get("y", 300) + st[3], st[1], st[0])


class Marker(Block):
    """Маркер от руки: shape circle (box), arrow / line (pts), рисуется за draw секунд."""
    sfx_default = "marker"

    def draw(self, fr, t, P):
        d = self.d
        t0, t1 = self.span
        st = anim(t, t0, t1, "none", d.get("out", "fade"))
        if not st:
            return
        k = min(1.0, (t - t0) / d.get("draw", 0.45))
        q = int(ease(k) * 24)
        if q <= 0:
            return

        def make():
            im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)
            c, wd = C(d.get("color", "red")), d.get("width", 10)
            pts = []
            if d["shape"] == "circle":
                x0, y0, x1, y1 = d["box"]
                cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
                n = int(64 * 1.12 * q / 24)
                for i in range(n + 1):
                    a = -2.2 + i / 64 * 2 * math.pi
                    r = 1 + 0.04 * math.sin(i * 0.4)
                    pts.append((cx + rx * r * math.cos(a), cy + ry * r * math.sin(a)))
            else:
                x0, y0, x1, y1 = d["pts"]
                pts = [(x0, y0), (x0 + (x1 - x0) * q / 24, y0 + (y1 - y0) * q / 24)]
            if len(pts) > 1:
                dr.line(pts, fill=c, width=wd, joint="curve")
                for p in (pts[0], pts[-1]):
                    dr.ellipse([p[0] - wd / 2, p[1] - wd / 2, p[0] + wd / 2, p[1] + wd / 2], fill=c)
            if d["shape"] == "arrow" and q == 24:
                x0, y0, x1, y1 = d["pts"]
                a = math.atan2(y1 - y0, x1 - x0)
                for s in (2.6, -2.6):
                    dr.line([(x1, y1), (x1 + 44 * math.cos(a + s), y1 + 44 * math.sin(a + s))], fill=c, width=wd)
            bb = im.getbbox()
            self.cache[("bb", q)] = bb
            return im.crop(bb)
        s = self.spr(("m", q), make)
        bb = self.cache[("bb", q)]
        put(fr, s, (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2, 1, st[0])


class Badge(Block):
    def draw(self, fr, t, P):
        d = self.d
        st = self.a(t, 0.2, 0.2)
        if not st:
            return
        s = self.spr("b", lambda: text_img(("● " if d.get("dot", True) else "") + d["text"], "tbold", d.get("size", 34), d.get("color", "white"),
                                          "yellow", 600, plate=d.get("bg", "red"), pad=(18, 10), radius=10, shadow=False, upper=True))
        blink = 1.0 if not d.get("blink") else (0.55 + 0.45 * (math.sin(t * 6) > 0))
        put(fr, s, d.get("x", 540) + st[2], d.get("y", 240) + st[3], st[1], st[0] * blink)


class Flash(Block):
    def draw(self, fr, t, P):
        t0 = self.span[0]
        dur = self.d.get("dur", 0.3)
        if t0 <= t < t0 + dur:
            a = 0.85 * (1 - (t - t0) / dur) ** 2
            c = torch.tensor(C(self.d.get("color", "white"))[:3], device=DEV, dtype=torch.half)
            fr.mul_(1 - a).add_(c * a)


_VIG = {}


def vignette(strength: float) -> torch.Tensor:
    if strength not in _VIG:
        y = torch.linspace(-1, 1, H, device=DEV)[:, None]
        x = torch.linspace(-1, 1, W, device=DEV)[None] * (W / H)
        r = torch.sqrt(x * x + y * y * 0.8)
        _VIG[strength] = (1 - strength * torch.clamp(r - 0.35, 0, 1) ** 1.6).clamp(0, 1).half()[..., None]
    return _VIG[strength]


LUM = None


def look(X: torch.Tensor, kind: str, t: float, rows: int) -> torch.Tensor:
    global LUM
    LUM = LUM if LUM is not None else torch.tensor([0.299, 0.587, 0.114], device=DEV, dtype=torch.half)
    Y = (X * LUM).sum(-1, keepdim=True)
    if kind in ("bw", "noir"):
        if kind == "noir":
            Y = (((Y / 255 - 0.5) * 1.4 + 0.46).clamp(0, 1) * 255)
        X = Y.expand_as(X).clone()
    elif kind == "sepia":
        X = Y * torch.tensor([1.08, 0.95, 0.76], device=DEV, dtype=torch.half)
    elif kind == "horror":
        X = (X * 0.3 + Y * 0.7) * torch.tensor([0.74, 0.9, 0.88], device=DEV, dtype=torch.half) * 0.6
    elif kind == "warm":
        X = X * torch.tensor([1.08, 1.0, 0.86], device=DEV, dtype=torch.half)
    elif kind == "cold":
        X = X * torch.tensor([0.88, 0.98, 1.1], device=DEV, dtype=torch.half)
    elif kind == "vhs":
        X = X * 0.75 + Y * 0.25
        X[..., 0] = torch.roll(X[..., 0], 5, 1)
        X[..., 2] = torch.roll(X[..., 2], -5, 1)
        X[::4] *= 0.82
    if kind in ("noir", "horror", "vhs"):
        X = X * vignette(0.9 if kind == "horror" else 0.6)[:rows]
        g = torch.randn(rows // 4 + 1, W // 4 + 1, device=DEV, dtype=torch.half)
        g = F.interpolate(g[None, None].float(), scale_factor=4, mode="nearest")[0, 0, :rows, :W].half()[..., None]
        X = X + g * (10 if kind != "horror" else 6)
    return X.clamp(0, 255)


class Grade(Block):
    def draw(self, fr, t, P):
        t0, t1 = self.span
        if not (t0 <= t < t1):
            return
        rows = egor_rows(t, P) if not self.d.get("all") else H
        if rows <= 0:
            return
        k = min(1.0, (t - t0) / self.d.get("fade", 0.01), (t1 - t) / self.d.get("fade", 0.01))
        X = fr[:rows]
        G = look(X, self.d["look"], t, rows)
        fr[:rows] = X * (1 - k) + G * k


class Zoom(Block):
    def draw(self, fr, t, P):
        d = self.d
        t0, t1 = self.span
        if not (t0 <= t < t1) or egor_rows(t, P) < H:
            return
        z = float(d.get("to", 1.15))
        assert z <= 1.35, "зум ≤ 1.35"
        k = ease((t - t0) / d.get("ramp", 0.15))
        s = 1 + (z - 1) * k
        if s < 1.002:
            return
        cy = d.get("cy", 760)
        h2, w2 = int(H / s), int(W / s)
        y0 = int(min(H - h2, max(0, cy - h2 / 2)))
        x0 = (W - w2) // 2
        crop = fr[y0:y0 + h2, x0:x0 + w2].permute(2, 0, 1)[None].float()
        fr[:] = F.interpolate(crop, size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()


class Shake(Block):
    def draw(self, fr, t, P):
        t0 = self.span[0]
        dur = self.d.get("dur", 0.4)
        if not (t0 <= t < t0 + dur):
            return
        a = self.d.get("amp", 16) * (1 - (t - t0) / dur)
        dx, dy = int(math.sin(t * 97) * a), int(math.cos(t * 71) * a)
        fr[:] = torch.roll(fr, (dy, dx), (0, 1))


class Letterbox(Block):
    def draw(self, fr, t, P):
        st = anim(t, *self.span, "fade", "fade", 0.35, 0.3)
        if not st:
            return
        h = int(self.d.get("h", 170) * st[0])
        if h > 0:
            fr[:h] = 0
            fr[H - h:] = 0


BLOCKS = {"plate": Plate, "card": Card, "stamp": Stamp, "timer": Timer, "bars": Bars, "checklist": Checklist, "chat": Chat,
          "ticker": Ticker, "lower3": Lower3, "note": Note, "marker": Marker, "badge": Badge, "flash": Flash, "grade": Grade,
          "zoom": Zoom, "shake": Shake, "letterbox": Letterbox}


# ---------- вставки до/после ----------
_EDGE: dict = {}


def edge_frame(t: float) -> torch.Tensor:
    if t not in _EDGE:
        rd = core.Reader(t, t + 0.2)
        _EDGE[t] = rd.at(t).half().clone()
        rd.close()
    return _EDGE[t]


def make_bg(spec, edge: torch.Tensor) -> torch.Tensor:
    if spec in ("egor", "egor_blur", "egor_dark"):
        if spec == "egor":
            return edge.clone()
        return core.blur(edge.byte()) * (0.55 if spec == "egor_blur" else 0.3)
    if isinstance(spec, str) and spec.startswith("grad:"):
        a, b = spec[5:].split(":")
        k = torch.linspace(0, 1, H, device=DEV, dtype=torch.half)[:, None, None]
        ca = torch.tensor(C(a)[:3], device=DEV, dtype=torch.half)
        cb = torch.tensor(C(b)[:3], device=DEV, dtype=torch.half)
        return (ca * (1 - k) + cb * k).expand(H, W, 3).clone()
    return torch.tensor(C(spec)[:3], device=DEV, dtype=torch.half).expand(H, W, 3).clone()


_ANG = None


def bg_fx(fr: torch.Tensor, kind: str, t: float, color):
    global _ANG
    if kind == "rays":
        if _ANG is None:
            y = torch.arange(H, device=DEV).float()[:, None] - 760
            x = torch.arange(W, device=DEV).float()[None] - 540
            _ANG = torch.atan2(y, x)
        m = (torch.sin(_ANG * 14 + t * 0.9) > 0).half()[..., None]
        c = torch.tensor(C(color)[:3], device=DEV, dtype=torch.half)
        fr.mul_(1 - 0.22 * m).add_(c * 0.22 * m)
    elif kind == "grid":
        fr[::72] = fr[::72] * 0.85 + 255 * 0.15
        fr[:, ::72] = fr[:, ::72] * 0.85 + 255 * 0.15
    elif kind == "lines":
        fr[::6] *= 0.9


class Segment:
    def __init__(self, d: dict, R: "Recipe", kind: str):
        self.d, self.R, self.kind = d, R, kind
        self.dur = float(d["dur"])
        self.names = {"start": 0.0, "end": self.dur}
        self.blocks = [BLOCKS[b["type"]](b, R) for b in d.get("blocks", [])]
        for b in self.blocks:
            b.times(self.names)

    def frames(self, P, edge: torch.Tensor):
        d = self.d
        bg = make_bg(d.get("bg", "black"), edge)
        n = int(round(self.dur * FPS))
        tr = d.get("out" if self.kind == "pre" else "in", "up" if self.kind == "pre" else "fade")
        tdur = d.get("tdur", 0.3)
        for f in range(n):
            t = f / FPS
            fr = bg.clone()
            if d.get("fx"):
                bg_fx(fr, d["fx"], t, d.get("fx_color", "white"))
            for b in self.blocks:
                b.draw(fr, t, None)
            if self.kind == "pre":
                k = (t - (self.dur - tdur)) / tdur
                if k > 0:
                    fr = transition(fr, edge, ease(k), tr)
            else:
                k = 1 - t / tdur
                if k > 0:
                    fr = transition(fr, edge, ease(k), tr, reverse=True)
            yield fr

    def sfx(self) -> list:
        out = []
        for b in self.blocks:
            out += b.sfx(self.names)
        out += [(T(tt, self.names), k) for tt, k in self.d.get("sfx", [])]
        return out


def transition(layer, under, k, kind, reverse=False):
    """k 0→1: слой уходит (вставка до) / слой приходит обратно (reverse — вставка после, k 1→0)."""
    if kind == "cut":
        return layer
    if kind == "fade":
        return layer * (1 - k) + under * k
    if kind in ("up", "down", "left"):
        off = int((k * k if not reverse else k) * (H if kind != "left" else W)) * (-1 if kind in ("up", "left") else 1)
        if reverse:
            off = -off
        out = under.clone()
        if kind == "left":
            if abs(off) < W:
                if off < 0:
                    out[:, :W + off] = layer[:, -off:]
                else:
                    out[:, off:] = layer[:, :W - off]
        elif abs(off) < H:
            if off < 0:
                out[:H + off] = layer[-off:]
            else:
                out[off:] = layer[:H - off]
        return out
    if kind == "wipe":
        x = int(k * W)
        out = layer.clone()
        out[:, :x] = under[:, :x]
        return out
    return layer * (1 - k) + under * k


# ---------- рецепт → hooks ----------
QW = ("как ", "что ", "где ", "куда ", "почему ", "зачем ", "чем ", "сколько ", "какой ", "какие ", "какую ", "какое ", "можно ли ")


def q_core(q: str) -> str:
    s = q.rstrip("?").strip()
    low = s.lower()
    for w in QW:
        if low.startswith(w):
            s = s[len(w):]
            break
    return s[:1].lower() + s[1:]


def fill(x, ctx):
    if isinstance(x, str):
        return re.sub(r"\{(\w+)\}", lambda m: str(ctx[m.group(1)]) if m.group(1) in ctx else m.group(0), x)
    if isinstance(x, list):
        return [fill(v, ctx) for v in x]
    if isinstance(x, dict):
        return {k: (fill(v, ctx) if k != "vars" else v) for k, v in x.items()}
    return x


def find_music(name: str) -> Path | None:
    for d in MUSIC_DIRS:
        c = sorted(d.glob(f"{name}*.mp3"))
        if c:
            return c[0]
    return None


class Recipe:
    """Hooks для es_ya_core.render из рецепта."""

    def __init__(self, r: dict, a: dict, var: int = 0):
        self.a, self.var = a, var
        seed = int(hashlib.sha1(f"{a['q']}|{var}".encode()).hexdigest()[:8], 16)
        self.rnd = random.Random(seed)
        ctx = {"q": a["q"], "Q": a["q"].upper(), "theme": a.get("theme", ""), "n": self.rnd.randint(7, 99), "q_core": q_core(a["q"])}
        for k, opts in r.get("vars", {}).items():
            v = self.rnd.choice(opts) if isinstance(opts, list) else opts
            ctx[k] = fill(v, ctx) if isinstance(v, (str, list, dict)) else v
        self.ctx = ctx
        self.r = fill(r, ctx)
        mus = self.r.get("music")
        if isinstance(mus, list):
            mus = self.rnd.choice(mus)
        self.music = find_music(mus) if mus else None
        self.music_db = self.r.get("music_db", -22)
        self.pre = Segment(self.r["pre"], self, "pre") if self.r.get("pre") else None
        self.post = Segment(self.r["post"], self, "post") if self.r.get("post") else None
        self.blocks = [BLOCKS[b["type"]](b, self) for b in self.r.get("blocks", [])]
        self.names = None

    def _ready(self, P):
        if self.names is None:
            self.names = names_core(P)
            for b in self.blocks:
                b.times(self.names)

    def plan_kw(self):
        ph = self.r.get("phone", {})
        return {k: ph[k] for k in ("scale", "top", "hold") if k in ph}

    def pre_s(self, P):
        return self.pre.dur if self.pre else 0.0

    def post_s(self, P):
        return self.post.dur if self.post else 0.0

    def pre_frames(self, P):
        self._ready(P)
        return self.pre.frames(P, edge_frame(0.0))

    def post_frames(self, P):
        self._ready(P)
        return self.post.frames(P, edge_frame(35.5))

    def overlay(self, t, fr, P):
        self._ready(P)
        for b in self.blocks:
            b.draw(fr, t, P)
        return fr

    def extra_sfx(self, P):
        self._ready(P)
        out = []
        if self.pre:
            out += self.pre.sfx()
        for b in self.blocks:
            out += [(P.off + t, k) for t, k in b.sfx(self.names)]
        out += [(P.off + T(tt, self.names), k) for tt, k in self.r.get("sfx", [])]
        if self.post:
            out += [(P.off + P.t_end + t, k) for t, k in self.post.sfx()]
        rnd = np.random.default_rng(self.var)
        return [(t, sfx2(k, rnd) * float(self.r.get("sfx_gain", 1.0))) for t, k in out if t >= 0]


# ---------- запуск ----------
def load_answer(sel: str) -> dict:
    ans = [a for a in json.loads(ANS.read_text(encoding="utf-8")) if a.get("status") == "ok"]
    if sel.isdigit():
        return ans[int(sel)]
    m = [a for a in ans if sel.lower() in a["q"].lower()]
    if not m:
        raise SystemExit(f"нет вопроса с «{sel}»")
    return m[0]


def sheet(mp4: Path, out: Path, times: list[float]):
    """Лист кадров (по 1 кадру в моменты times) — для быстрой проверки глазами."""
    tiles = []
    for t in times:
        b = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", "-vf", "scale=270:480",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(b) == 270 * 480 * 3:
            im = Image.frombytes("RGB", (270, 480), b)
            ImageDraw.Draw(im).text((6, 4), f"{t:.1f}", fill=(255, 255, 0))
            tiles.append(im)
    cols = 6
    rows = math.ceil(len(tiles) / cols)
    sh = Image.new("RGB", (270 * cols, 480 * rows))
    for i, im in enumerate(tiles):
        sh.paste(im, ((i % cols) * 270, (i // cols) * 480))
    sh.save(out, quality=88)


def _nth(gen, k: int):
    for i, fr in enumerate(gen):
        if i == k:
            return fr
    return fr


def preview(name: str, sel: str, var: int, out: Path, times: list[float] | None = None) -> Path:
    """Лист кадров рецепта без сборки ролика (секунды): кадры основы по одному из исходника + экраны из кэша + блоки."""
    import es_ya_recipes as RR
    import es_ya_cache
    a = load_answer(sel)
    st = es_ya_cache.states(a)
    R = Recipe(RR.R[name], a, var)
    P = core.Plan(typing_s=len(st["plan"]) / FPS, **R.plan_kw())
    pre = R.pre.dur if R.pre else 0.0
    post = R.post.dur if R.post else 0.0
    P.off = pre
    R._ready(P)
    if times is None:
        times = [pre * 0.35, pre * 0.85, pre + 4, pre + 9, pre + 12.8, pre + 17, pre + P.t_type + 1.5, pre + P.t_find + 1.6,
                 pre + P.t_ans + 1, pre + P.t_full + 0.5, pre + P.t_out + 0.8, pre + P.t_end + post * 0.8]
    dev = core.Device()
    tiles = []
    for T_ in times:
        if T_ < pre:
            fr = _nth(R.pre.frames(P, edge_frame(0.0)), int(T_ * FPS))
        elif T_ >= pre + P.t_end:
            fr = _nth(R.post.frames(P, edge_frame(35.5)), min(int((T_ - pre - P.t_end) * FPS), int(post * FPS) - 1))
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
        im = Image.fromarray(fr.clamp(0, 255).byte().cpu().numpy()).resize((360, 640), Image.BILINEAR)
        dr = ImageDraw.Draw(im)
        x0, y0, x1, y1 = [v / 3 for v in SAFE]
        dr.rectangle([140 / 3, 200 / 3, 940 / 3, 1540 / 3], outline=(0, 255, 0))
        dr.text((6, 4), f"{T_:.1f}", fill=(255, 255, 0))
        tiles.append(im)
    cols = 6
    sh = Image.new("RGB", (360 * cols, 640 * math.ceil(len(tiles) / cols)))
    for i, im in enumerate(tiles):
        sh.paste(im, ((i % cols) * 360, (i // cols) * 640))
    sh.save(out, quality=88)
    return out


def main():
    import es_ya_recipes as RR
    import es_ya_cache
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    var = int(sys.argv[sys.argv.index("--var") + 1]) if "--var" in sys.argv else 0
    args = [x for x in args if x != str(var) or "--var" not in sys.argv]
    name, sel, out = args[0], args[1], Path(args[2])
    if "--preview" in sys.argv:
        t0 = time.time()
        preview(name, sel, var, out)
        print(f"лист {out} за {time.time() - t0:.1f} с")
        return
    a = load_answer(sel)
    t0 = time.time()
    st = es_ya_cache.states(a)
    t1 = time.time()
    R = Recipe(RR.R[name], a, var)
    from core.gpu_slots import gpu_slot
    out.parent.mkdir(parents=True, exist_ok=True)
    with gpu_slot():
        t2 = time.time()
        core.render(a, st, out, hooks=R, seed=var)
    t3 = time.time()
    print(f"{name}: «{a['q']}» экраны {t1 - t0:.1f} с, ожидание очереди {t2 - t1:.1f} с, сборка {t3 - t2:.1f} с → {out}")
    if "--sheet" in sys.argv:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                                   capture_output=True, text=True).stdout)
        pre = R.pre.dur if R.pre else 0
        P = core.Plan(typing_s=len(st["plan"]) / FPS, **R.plan_kw())
        ts = [0.3, pre * 0.5, pre + 1.0, pre + 6, pre + 12.5, pre + 17, pre + 19.5, pre + P.t_type + 1, pre + P.t_find + 1.5,
              pre + P.t_ans + 1, pre + P.t_full + 0.5, pre + P.t_out - 0.3, pre + P.t_out + 0.6, pre + P.t_end - 1, dur - 1.2, dur - 0.2]
        sheet(out, out.with_name(out.stem + "_sheet.jpg"), sorted(set(round(x, 2) for x in ts if 0 <= x < dur)))


if __name__ == "__main__":
    main()
