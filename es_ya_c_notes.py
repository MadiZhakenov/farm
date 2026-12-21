"""Яндекс «ES YA», концепция 42 «Комментарии на полях» (es_ya_core.py … --concept notes).

Поверх основы — «пометки маркером»: процедурные штрихи (стрелки, круги, подчёркивания, галочка, секундомер) рисуются
по ходу (маска по длине штриха), стикеры бренд-жёлтого цвета «шлёпаются» с отскоком; звук — скрип маркера, шлепок бумаги.
Телефон уменьшен (scale 0.82, top 350) — сверху полоса y 200–340 под подписи. Пометки не закрывают лицо и текст ответа.
Здесь же общий набор для 41/43: Spr/put (спрайт с маской появления), font, stroke/arrow/loop, text_spr, sticky, звуки.

Переменные ролика (v: Hooks(a, v) / окружение ES_YA_VAR / по хэшу вопроса): формулировки пометок (3 набора),
цвет маркера (жёлтый/белый/красный), цвет стикера, изгиб стрелок и дрожание руки (seed), музыка (3); вопрос — из a.
"""
from __future__ import annotations

import hashlib
import math
import os
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as core

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
W, H, FPS, SR, DEV = core.W, core.H, core.FPS, core.SR, core.DEV
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (22, 22, 24), (255, 255, 255)
MUSIC_DIR = ROOT / "downloads/yt_music_fix_1119/noCID"
_F: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    if (name, size) not in _F:
        _F[(name, size)] = ImageFont.truetype(str(FD / f"4_{name}.woff2"), size)
    return _F[(name, size)]


def ease(x):
    return core.ease(x)


def ease_back(x, s=1.7):
    x = min(1.0, max(0.0, x)) - 1
    return 1 + x * x * ((s + 1) * x + s)


def pick_var(a: dict, v) -> int:
    if v is not None:
        return int(v)
    if os.environ.get("ES_YA_VAR"):
        return int(os.environ["ES_YA_VAR"])
    return int(a.get("var", int(hashlib.md5(a["q"].encode()).hexdigest()[:6], 16)))


# ---------- спрайт с маской появления ----------
class Spr:
    """RGBA → предумноженный torch half; sm — порядок появления пикселя 0..1 (None — сразу весь)."""

    def __init__(self, img: Image.Image, x: float, y: float, sm: np.ndarray | None = None):
        a = np.asarray(img.convert("RGBA"), dtype=np.float32)
        al = a[..., 3:4] / 255.0
        self.p = torch.from_numpy(a[..., :3] * al).to(DEV).half()
        self.a = torch.from_numpy(al[..., 0].copy()).to(DEV).half()
        self.sm = torch.from_numpy(sm.astype(np.float32)).to(DEV).half() if sm is not None else None
        self.x, self.y = float(x), float(y)
        self.h, self.w = self.a.shape

    @property
    def box(self):
        return int(self.x), int(self.y), int(self.x + self.w), int(self.y + self.h)


def put(fr, s: Spr, p: float = 1.0, alpha: float = 1.0, scale: float = 1.0, dx: float = 0, dy: float = 0, soft: float = 0.04):
    if alpha <= 0.003 or p <= 0:
        return fr
    P, A = s.p, s.a
    if s.sm is not None and p < 1:
        m = ((p - s.sm) / soft + 1).clamp(0, 1)
        A, P = A * m, P * m[..., None]
    x, y = s.x + dx, s.y + dy
    if abs(scale - 1) > 1e-3:
        h2, w2 = max(2, round(s.h * scale)), max(2, round(s.w * scale))
        t = torch.cat([P, A[..., None]], 2).permute(2, 0, 1)[None].float()
        t = F.interpolate(t, size=(h2, w2), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
        P, A = t[..., :3], t[..., 3]
        x, y = x + (s.w - w2) / 2, y + (s.h - h2) / 2
    x, y = int(round(x)), int(round(y))
    h, w = A.shape
    y0, y1, x0, x1 = max(0, y), min(fr.shape[0], y + h), max(0, x), min(fr.shape[1], x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    a = A[y0 - y:y1 - y, x0 - x:x1 - x, None] * alpha
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - a) + P[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    return fr


# ---------- штрихи «от руки» ----------
def _dense(pts, step=4.0):
    out = [np.asarray(pts[0], float)]
    for a, b in zip(pts, pts[1:]):
        a, b = np.asarray(a, float), np.asarray(b, float)
        n = max(1, int(np.linalg.norm(b - a) / step))
        out += [a + (b - a) * (i / n) for i in range(1, n + 1)]
    return np.array(out)


def hand(pts, rnd, amp=2.5):
    """Дрожание руки: гладкий шум поперёк линии."""
    d = _dense(pts)
    if len(d) < 3:
        return d
    tg = np.gradient(d, axis=0)
    nrm = np.stack([-tg[:, 1], tg[:, 0]], 1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-6
    k = np.linspace(0, 1, len(d))
    noise = sum(rnd.uniform(-1, 1) * np.sin(2 * np.pi * (f * k + rnd.uniform(0, 1))) for f in (0.7, 1.6, 3.1)) / 2
    return d + nrm * (noise * amp)[:, None]


def bez(p0, p1, bend=0.25, n=40):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    d = p1 - p0
    c = (p0 + p1) / 2 + np.array([-d[1], d[0]]) * bend
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * c + t * t * p1


def arrow(p0, p1, rnd, bend=0.25, head=34):
    shaft = hand(bez(p0, p1, bend), rnd, 2.0)
    tip = shaft[-1]
    d = shaft[-1] - shaft[-6]
    ang = math.atan2(d[1], d[0])
    hs = []
    for s in (1, -1):
        a2 = ang + math.pi - s * 0.5
        hs.append(hand([tip, tip + head * np.array([math.cos(a2), math.sin(a2)])], rnd, 0.8))
    return [shaft] + hs


def loop(cx, cy, rx, ry, rnd, turns=1.12, start=None):
    start = rnd.uniform(-2.6, -1.8) if start is None else start
    n = 90
    t = np.linspace(0, turns * 2 * np.pi, n)
    dr = 1 + 0.06 * np.sin(t * 0.8 + rnd.uniform(0, 6)) + np.linspace(0, 0.08, n)
    pts = np.stack([cx + rx * dr * np.cos(start + t), cy + ry * dr * np.sin(start + t)], 1)
    return [hand(pts, rnd, 1.5)]


def stroke(polys, width=10, color=YEL, shadow=True, ss=2) -> Spr:
    allp = np.concatenate(polys)
    m = width + 18
    x0, y0 = int(allp[:, 0].min() - m), int(allp[:, 1].min() - m)
    x1, y1 = int(allp[:, 0].max() + m), int(allp[:, 1].max() + m)
    w, h = x1 - x0, y1 - y0
    al = Image.new("L", (w * ss, h * ss), 0)
    da = ImageDraw.Draw(al)
    smi = Image.new("I", (w, h), 0)
    ds = ImageDraw.Draw(smi)
    lens = [np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))] for p in polys]
    tot = sum(l[-1] for l in lens) + 1e-6
    acc, segs = 0.0, []
    for p, l in zip(polys, lens):
        for i in range(len(p) - 1):
            segs.append((p[i], p[i + 1], (acc + l[i]) / tot))
        acc += l[-1]
    r = width / 2
    for a, b, _ in segs:
        da.line([((a[0] - x0) * ss, (a[1] - y0) * ss), ((b[0] - x0) * ss, (b[1] - y0) * ss)], fill=255, width=int(width * ss))
        da.ellipse([((a[0] - x0) - r) * ss, ((a[1] - y0) - r) * ss, ((a[0] - x0) + r) * ss, ((a[1] - y0) + r) * ss], fill=255)
    for p in polys:
        e = p[-1]
        da.ellipse([((e[0] - x0) - r) * ss, ((e[1] - y0) - r) * ss, ((e[0] - x0) + r) * ss, ((e[1] - y0) + r) * ss], fill=255)
    for a, b, s in reversed(segs):  # раньше нарисованное перекрывает позднее → у пикселя наименьший s
        v = int(s * 60000) + 1
        ds.line([(a[0] - x0, a[1] - y0), (b[0] - x0, b[1] - y0)], fill=v, width=int(width + 16))
        ds.ellipse([a[0] - x0 - r - 8, a[1] - y0 - r - 8, a[0] - x0 + r + 8, a[1] - y0 + r + 8], fill=v)
    al = al.resize((w, h), Image.LANCZOS)
    sm = np.asarray(smi, dtype=np.float32)
    sm = np.where(sm > 0, (sm - 1) / 60000.0, 1.0)
    a = np.asarray(al, dtype=np.float32) / 255.0 * 0.96
    rgba = np.zeros((h, w, 4), np.float32)
    rgba[..., :3] = color
    if shadow:
        sh = np.asarray(al.filter(ImageFilter.GaussianBlur(5)), dtype=np.float32) / 255.0 * 0.6
        sh = np.roll(np.roll(sh, 3, 0), 2, 1)
        A = a + sh * (1 - a)
        rgba[..., :3] = np.asarray(color, np.float32) * (a / np.maximum(A, 1e-4))[..., None]
        rgba[..., 3] = A * 255
    else:
        rgba[..., 3] = a * 255
    return Spr(Image.fromarray(rgba.clip(0, 255).astype(np.uint8), "RGBA"), x0, y0, sm)


# ---------- текст ----------
def text_img(lines, fnt, fill, shadow=True, align="left", lh=1.12, pad=24):
    """Многострочный текст с мягкой тенью; sm — «пишется» слева направо, строка за строкой."""
    asc, desc = fnt.getmetrics()
    lhp = int((asc + desc) * lh)
    ws = [int(fnt.getlength(l)) for l in lines]
    w, h = max(ws) + 2 * pad, lhp * len(lines) + 2 * pad
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sm = np.ones((h, w), np.float32)
    d = ImageDraw.Draw(img)
    n = len(lines)
    for i, (l, lw) in enumerate(zip(lines, ws)):
        x = pad if align == "left" else pad + (max(ws) - lw) // 2
        y = pad + i * lhp
        d.text((x, y), l, font=fnt, fill=fill)
        xs = np.arange(w)
        row = (i + np.clip((xs - x) / max(1, lw), 0, 1)) / n
        sm[y:y + lhp, :] = row[None]
    if shadow:
        al = img.split()[3].filter(ImageFilter.GaussianBlur(6))
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sh.putalpha(al.point(lambda v: int(v * 0.7)))
        sh = Image.fromarray(np.roll(np.roll(np.asarray(sh), 4, 0), 2, 1))
        img = Image.alpha_composite(sh, img)
    return img, sm


def rot(img: Image.Image, sm: np.ndarray | None, deg: float):
    if abs(deg) < 0.01:
        return img, sm
    r = img.rotate(deg, resample=Image.BICUBIC, expand=True)
    if sm is not None:
        s = Image.fromarray(sm.astype(np.float32), "F").rotate(deg, resample=Image.NEAREST, expand=True, fillcolor=1.0)
        sm = np.asarray(s, dtype=np.float32)
    return r, sm


def text_spr(lines, fnt, fill, cx, cy, deg=0.0, shadow=True, align="center") -> Spr:
    img, sm = text_img(lines, fnt, fill, shadow, align)
    img, sm = rot(img, sm, deg)
    return Spr(img, cx - img.width / 2, cy - img.height / 2, sm)


def sticky(lines, cx, cy, deg, color=YEL, ink=BLK, size=58, w=560) -> Spr:
    fnt = font("display-bold", size)
    asc, desc = fnt.getmetrics()
    lhp = int((asc + desc) * 1.08)
    h = lhp * len(lines) + 110
    pad = 40
    img = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("L", img.size, 0)
    ImageDraw.Draw(sh).rectangle([pad + 6, pad + 12, pad + w + 6, pad + h + 12], fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(14))
    img.putalpha(sh)
    img = Image.composite(Image.new("RGBA", img.size, (0, 0, 0, 255)), Image.new("RGBA", img.size, (0, 0, 0, 0)), sh)
    paper = Image.new("RGBA", (w, h), color + (255,))
    g = np.asarray(paper, dtype=np.float32)
    yy = np.linspace(0, 1, h)[:, None]
    g[..., :3] *= (1.0 - 0.07 * yy)[..., None]  # лёгкий изгиб бумаги
    paper = Image.fromarray(g.clip(0, 255).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(paper)
    for i, l in enumerate(lines):
        lw = fnt.getlength(l)
        d.text(((w - lw) / 2, 55 + i * lhp), l, font=fnt, fill=ink)
    img.alpha_composite(paper, (pad, pad))
    tape = Image.new("RGBA", (170, 46), (255, 255, 255, 120))
    tape = tape.rotate(-4, expand=True, resample=Image.BICUBIC)
    img.alpha_composite(tape, (pad + w // 2 - 85, pad - 22))
    img = img.rotate(deg, resample=Image.BICUBIC, expand=True)
    return Spr(img, cx - img.width / 2, cy - img.height / 2)


# ---------- звук ----------
def _band(n, rnd, lo, hi):
    x = rnd.standard_normal(n)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    X[(f < lo) | (f > hi)] = 0
    y = np.fft.irfft(X, n)
    return y / (np.abs(y).max() + 1e-9)


def squeak(dur, rnd, vol=0.16):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = _band(n, rnd, 1800, 5200) * (0.55 + 0.45 * np.sin(2 * np.pi * rnd.uniform(16, 26) * t))
    env = np.minimum(1, t / 0.03) * np.minimum(1, (dur - t) / 0.05).clip(0, 1)
    x = x * env * vol
    return np.stack([x, x], 1).astype(np.float32)


def slap(rnd, vol=0.5):
    n = int(0.16 * SR)
    t = np.arange(n) / SR
    x = _band(n, rnd, 150, 2600) * np.exp(-t * 38) * vol + np.sin(2 * np.pi * 140 * t) * np.exp(-t * 30) * vol * 0.6
    return np.stack([x, x], 1).astype(np.float32)


# ---------- концепция 42 ----------
S, T = 0.82, 350
L = int(round((W - int(round(core.DW * S))) / 2))


def fxy(sx, sy):
    """Точка экрана телефона (964×2088) → кадр при scale S, top T."""
    return L + (core.BEZ + sx) * S, T + (core.BEZ + sy) * S


TEXTS = [
    dict(n1=("спойлер:", "это несложно"), n2="засекаем", n3="шаг 1: ya.ru", n4=("пишем вопрос", "своими словами"),
         n5=("сейчас он нажмёт", "«Найти»"), n6="а вот и ИИ", n7=("курс окончен —", "вы и не заметили")),
    dict(n1=("спойлер:", "будет просто"), n2="время пошло", n3="открываем ya.ru", n4=("вопрос — как", "другу в чат"),
         n5=("внимание:", "сейчас будет «Найти»"), n6="а это ИИ", n7=("всё, курс пройден", "вы и не заметили")),
    dict(n1=("сложно?", "сейчас проверим"), n2="поехали", n3="тут — ya.ru", n4=("просто пишем,", "что хотим узнать"),
         n5=("жмём сюда →", "«Найти»"), n6="и вот он — ИИ", n7=("курс окончен —", "вы и не заметили")),
]
INKS = [YEL, WHT, (255, 92, 60)]
STICKS = [YEL, (255, 255, 255), (255, 232, 140)]
MUSIC = ["funk_527077", "funk_614901", "warm_acoustic_232912"]


class Hooks:
    music_db = -24

    def __init__(self, a: dict, v=None):
        self.a = a
        self.v = pick_var(a, v)
        v = self.v
        self.tx = TEXTS[v % 3]
        self.ink = INKS[(v // 3) % 3]
        self.stick = STICKS[(v // 9) % 3]
        self.music = MUSIC_DIR / f"{MUSIC[v % 3]}.mp3"
        self.rnd = np.random.default_rng(v + 7)
        self.items = None

    def plan_kw(self):
        return dict(scale=S, top=T)

    def _build(self, P):
        r, tx, ink = self.rnd, self.tx, self.ink
        it = []  # (spr, t0, d_reveal, t1, kind, sound)
        fb, fm = font("display-bold", 66), font("display-bold", 56)
        # N1 «спойлер» на костюме справа + подчёркивание
        s1 = text_spr(list(tx["n1"]), fb, ink, 735, 875, deg=-4)
        u1 = stroke([hand(bez((545, 965), (925, 945), 0.03), r, 3)], 9, ink)
        it += [(s1, 2.85, 0.55, 8.5, "text", "squeak"), (u1, 3.45, 0.3, 8.5, "stroke", "squeak")]
        # N2 секундомер + «засекаем» (на «Погнали!»)
        cx, cy = 250, 1000
        sw = loop(cx, cy, 62, 62, r, turns=1.05) + [hand([(cx, cy - 64), (cx, cy - 84)], r, 0.5),
                                                     hand([(cx - 22, cy - 90), (cx + 22, cy - 90)], r, 0.5),
                                                     hand([(cx, cy), (cx + 30, cy - 34)], r, 0.5)]
        it += [(stroke(sw, 8, ink), 9.7, 0.45, 11.7, "stroke", "squeak"),
               (text_spr([tx["n2"]], fm, ink, 470, 1005, deg=-3), 9.95, 0.4, 11.7, "text", "squeak")]
        # N3 круг вокруг ya.ru в адресной строке + подпись в верхней полосе
        ux, uy = fxy(482, 240)
        it += [(text_spr([tx["n3"]], fb, ink, 540, 262, deg=-2), 12.2, 0.45, 14.75, "text", "squeak"),
               (stroke(loop(ux, uy, 125, 52, r), 8, ink), 12.55, 0.45, 14.75, "stroke", "squeak")]
        # N4 стикер «пишем вопрос…» + стрелка к полю ввода
        t4 = P.t_type + 0.35
        st4 = sticky(list(tx["n4"]), 545, 1215, -3, self.stick)
        fx0, fy0 = fxy(260, 330)
        it += [(st4, t4, 0.16, P.t_find - 0.15, "sticky", "slap"),
               (stroke(arrow((470, 1075), (fx0 + 40, fy0 + 30), r, 0.22), 9, ink), t4 + 0.3, 0.4, P.t_find - 0.15, "stroke", "squeak")]
        # N5 «сейчас он нажмёт „Найти“» → стрелка к кнопке, круг на нажатии, «брызги»
        gx, gy = fxy(829.5, 226)
        t5 = P.t_find - 0.1
        it += [(text_spr(list(tx["n5"]), font("display-bold", 54), ink, 420, 272, deg=-2), t5, 0.5, P.t_ans + 0.05, "text", "squeak"),
               (stroke(arrow((660, 300), (gx - 70, gy - 52), r, -0.25), 9, ink), t5 + 0.45, 0.32, P.t_ans + 0.05, "stroke", "squeak"),
               (stroke(loop(gx, gy, 108, 62, r), 8, ink), P.t_find + 0.8, 0.28, P.t_ans + 0.05, "stroke", "squeak"),
               (stroke([hand([(gx - 128 - 10 * i, gy - 72 + 40 * i), (gx - 152 - 14 * i, gy - 92 + 52 * i)], r, 0.4) for i in range(3)], 7, ink),
                P.t_find + 0.95, 0.12, P.t_find + 1.6, "stroke", None)]
        # N6 «а вот и ИИ» → круг вокруг «Быстрый ответ ИИ»
        tx0, ty0 = fxy(37, 480)
        tx1, ty1 = fxy(335, 524)
        ccx, ccy = (tx0 + tx1) / 2, (ty0 + ty1) / 2
        t6 = P.t_ans + 0.15
        it += [(text_spr([tx["n6"]], font("display-bold", 72), ink, 430, 262, deg=-3), t6, 0.45, P.t_out, "text", "squeak"),
               (stroke(arrow((300, 318), (ccx - 60, ccy - 52), r, 0.3), 9, ink), t6 + 0.4, 0.3, P.t_out, "stroke", "squeak"),
               (stroke(loop(ccx, ccy, (tx1 - tx0) / 2 + 26, 36, r), 8, ink), t6 + 0.65, 0.35, P.t_out, "stroke", "squeak")]
        # N7 стикер «курс окончен — вы и не заметили» + галочка
        t7 = P.t_out + 0.45
        st7 = sticky(list(tx["n7"]), 540, 1190, 2.5, self.stick, size=56, w=620)
        it += [(st7, t7, 0.16, P.t_end + 1, "sticky", "slap"),
               (stroke([hand([(735, 1048), (772, 1092), (858, 985)], r, 1.0)], 12, RED if ink != RED else WHT), t7 + 0.55, 0.3, P.t_end + 1,
                "stroke", "squeak")]
        self.items = it

    def check_safe(self):
        from core.safe_zones import check_box
        bad = []
        for s, t0, _d, _t1, kind, _snd in self.items:
            if kind in ("text", "sticky"):
                x0, y0, x1, y1 = s.box
                pb = check_box(W, H, (x0 + 22, y0 + 22, x1 - 22, y1 - 22))
                if pb:
                    bad.append((t0, pb))
        return bad

    def overlay(self, t, fr, P):
        if self.items is None:
            self._build(P)
        for s, t0, d, t1, kind, _ in self.items:
            if t < t0 or t > t1 + 0.25:
                continue
            al = min(1.0, max(0.0, (t1 + 0.25 - t) / 0.25))
            k = (t - t0) / d
            if kind == "sticky":
                put(fr, s, 1.0, al * min(1.0, k * 2.5), scale=1.25 - 0.25 * ease_back(k))
            else:
                put(fr, s, min(1.0, ease(k) * 1.02 + 0.001), al)
        return fr

    def extra_sfx(self, P):
        if self.items is None:
            self._build(P)
        rnd = np.random.default_rng(self.v)
        out = []
        for s, t0, d, t1, kind, snd in self.items:
            if snd == "squeak":
                out.append((P.off + t0, squeak(max(0.12, d), rnd)))
            elif snd == "slap":
                out.append((P.off + t0 + 0.1, slap(rnd)))
                out.append((P.off + t0 + 0.1, "pop"))
        return out
