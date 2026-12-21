"""Концепция 4 «Выпускной / диплом» для es_ya_core (hooks).

Основа: Егор «курс по работе с ИИ» → телефон → вопрос → ответ → «Поздравляю…».
- Полноэкранный телефон (scale 0.86, top 330): сверху полоса курса «ЛЕКЦИЯ 1 ИЗ 1» с тонкой шкалой прогресса,
  шкала доходит до 100 % ровно в P.t_full (ответ целиком) → «ПРОЙДЕНА» + жёлтая галочка.
- После «Поздравляю…» — 3,5 с: размытый стоп-кадр Егора, лучи, диплом влетает (бумага/сертификат из градиентов, гильош,
  рамка с штриховкой, медаль), тема дипломной работы = вопрос (переносы по смыслу), печать «ОТЛИЧНО» с ударом,
  конфетти (физика в numpy, отрисовка на видеокарте, слои за и перед дипломом), блик по бумаге; звуки pop/ding/фанфара/удар.
Переменные (VARIANT 0…59, по умолчанию — от вопроса; ES_YA_VAR=<n> задаёт явно): цветовая схема (4), формулировки (5),
конфетти (3), влёт (3), подпись полосы (4), музыка (4), лучи.
  Превью диплома всех схем без рендера: python es_ya_c_diploma.py preview <out.jpg>
"""
from __future__ import annotations

import hashlib
import math
import os
from itertools import combinations
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from core.safe_zones import check_box

ROOT = Path(__file__).resolve().parent
FONTS = ROOT / "fonts/ys_yandex"
NOCID = ROOT / "downloads/yt_music_fix_1119/noCID"
W, H, FPS = 1080, 1920, 30
DEV = torch.device("cuda")
RED, YEL, WHITE, BLACK = (252, 63, 29), (255, 204, 0), (255, 255, 255), (0, 0, 0)

# мажорные/бодрые (librosa: мажор, темп) — первая самая «праздничная»
MUSIC = ["warm_acoustic_232912.mp3", "house_618587.mp3", "house_538759.mp3", "funk_527077.mp3"]

SCHEMES = [
    dict(name="classic", top=(255, 252, 244), bot=(242, 232, 210), ink=(34, 29, 23), muted=(128, 100, 58),
         title=((252, 63, 29), (205, 38, 12)), gold=((170, 122, 38), (246, 214, 122)), pat=(176, 132, 46), pat_a=0.10,
         stamp=RED, medal=(RED, (255, 255, 255)), dark=False),
    dict(name="red", top=(236, 58, 28), bot=(170, 28, 10), ink=(255, 248, 236), muted=(255, 214, 168),
         title=((255, 230, 130), (255, 192, 0)), gold=((196, 140, 30), (255, 226, 130)), pat=(110, 10, 0), pat_a=0.16,
         stamp=YEL, medal=((255, 246, 228), RED), dark=True),
    dict(name="night", top=(44, 42, 50), bot=(20, 19, 23), ink=(255, 255, 255), muted=(176, 172, 184),
         title=((255, 220, 70), (255, 186, 0)), gold=((178, 128, 30), (255, 216, 110)), pat=(255, 204, 0), pat_a=0.06,
         stamp=RED, medal=(RED, (255, 255, 255)), dark=True),
    dict(name="sun", top=(255, 224, 92), bot=(255, 196, 0), ink=(22, 18, 14), muted=(110, 70, 10),
         title=((252, 63, 29), (200, 36, 10)), gold=((40, 32, 24), (92, 74, 50)), pat=(150, 96, 0), pat_a=0.12,
         stamp=RED, medal=(RED, (255, 255, 255)), dark=False),
]

WORDS = [
    dict(title="ДИПЛОМ", ribbon=None, sub="Выпускник курса по работе с ИИ", label="Тема дипломной работы",
         rows=[("Срок обучения:", "20 секунд"), ("Оценка:", "отлично")], stamp="ОТЛИЧНО"),
    dict(title="ДИПЛОМ", ribbon=None, sub="Настоящим подтверждается, что вы окончили курс по работе с ИИ",
         label="Дипломная работа", rows=[("Срок обучения:", "20 секунд"), ("Итоговая оценка:", "отлично")], stamp="ЗАЧТЕНО"),
    dict(title="ДИПЛОМ", ribbon="С ОТЛИЧИЕМ", sub="Выпускник курса по работе с ИИ", label="Тема выпускной работы",
         rows=[("Продолжительность курса:", "20 секунд"), ("Оценка:", "отлично")], stamp="ОТЛИЧНО"),
    dict(title="ДИПЛОМ", ribbon=None, sub="Выдан выпускнику курса по работе с ИИ", label="Тема дипломной работы",
         rows=[("На всё обучение:", "20 секунд"), ("Защита:", "на отлично")], stamp="СДАНО"),
    dict(title="ДИПЛОМ", ribbon=None, sub="Курс по работе с ИИ пройден", label="Тема диплома",
         rows=[("Срок обучения:", "20 секунд"), ("Оценка:", "отлично"), ("Дата выдачи:", "сегодня")], stamp="ОТЛИЧНО"),
]

BAND = [("ЛЕКЦИЯ 1 ИЗ 1", "ЛЕКЦИЯ ПРОЙДЕНА"), ("УРОК 1 ИЗ 1", "УРОК ПРОЙДЕН"), ("ЗАНЯТИЕ 1 ИЗ 1", "ЗАНЯТИЕ ПРОЙДЕНО"),
        ("МОДУЛЬ 1 ИЗ 1", "МОДУЛЬ ПРОЙДЕН")]
CONFETTI = ["cannons", "burst", "rain"]
ENTRY = ["rise", "drop", "spin"]

WEAK = {"в", "во", "на", "с", "со", "к", "ко", "о", "об", "от", "до", "из", "за", "по", "для", "без", "у", "и", "а", "но",
        "или", "не", "как", "что", "при", "про", "над", "под", "через", "чтобы", "если", "когда", "где", "куда"}

POST_S = 3.5
CW, CH = 780, 1120             # диплом
CX, CY = 540, 900              # центр диплома на экране (текст x 150+…, y 340+…)
PAD = 70                       # поле под тень
ST_X, ST_Y = CW - 232, CH - 128  # центр печати на дипломе
TW, TH = CW + 2 * PAD, CH + 2 * PAD


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def back_out(x: float, s: float = 1.5) -> float:
    x = min(1.0, max(0.0, x)) - 1
    return 1 + x * x * ((s + 1) * x + s)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"4_{name}.woff2"), size)


def tw(txt: str, f, track: float = 0) -> float:
    return f.getlength(txt) + track * max(0, len(txt) - 1)


def wrap(text: str, f, maxw: float, maxlines: int = 3) -> list[str] | None:
    """Переносы по смыслу: строки ровные, предлог/союз не висит в конце строки, лучше ломать перед предлогом."""
    words = text.split()
    n, best = len(words), None
    for L in range(1, min(maxlines, n) + 1):
        for cuts in combinations(range(1, n), L - 1):
            idx = (0,) + cuts + (n,)
            lines = [" ".join(words[a:b]) for a, b in zip(idx, idx[1:])]
            ws = [f.getlength(s) for s in lines]
            if max(ws) > maxw:
                continue
            cost = 0.45 * (L - 1) + ((max(ws) - min(ws)) / maxw if L > 1 else 0)
            for a, b in zip(idx, idx[1:]):
                last = words[b - 1].strip("«»,.:!?").lower()
                if b < n and last in WEAK:
                    cost += 3
                if a > 0 and words[a].strip("«»").lower() in WEAK - {"и", "а", "но", "или", "не"}:
                    cost -= 0.12
                if b - a == 1 and len(words[a]) < 5 and L > 1:
                    cost += 0.6
            if best is None or cost < best[0]:
                best = (cost, lines)
    return best[1] if best else None


# ---------- рисование (numpy, один раз) ----------
class Canvas:
    """RGB float32 + альфа; слои — маски L, цвет — кортеж или массив (градиент)."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.rgb = np.zeros((h, w, 3), np.float32)
        self.a = np.zeros((h, w), np.float32)
        self.text_boxes: list[tuple[int, int, int, int]] = []

    def mask(self) -> tuple[Image.Image, ImageDraw.ImageDraw]:
        m = Image.new("L", (self.w, self.h), 0)
        return m, ImageDraw.Draw(m)

    def put(self, m, color, alpha: float = 1.0):
        k = (np.asarray(m, np.float32) / 255 if not isinstance(m, np.ndarray) else m) * alpha
        col = np.asarray(color, np.float32)
        self.rgb = self.rgb * (1 - k[..., None]) + col * k[..., None]
        self.a = self.a + k * (1 - self.a)

    def text(self, cx: float, base: float, txt: str, f, color, track: float = 0, shadow: float = 0, align: str = "m",
             box: bool = True, grad=None):
        """Строка по базовой линии; align m — по центру cx, l — слева от cx. grad=(верх, низ) — заливка градиентом."""
        m, d = self.mask()
        x = cx - tw(txt, f, track) / 2 if align == "m" else cx
        if track:
            for ch in txt:
                d.text((x, base), ch, font=f, fill=255, anchor="ls")
                x += f.getlength(ch) + track
        else:
            d.text((x, base), txt, font=f, fill=255, anchor="ls")
        if shadow:
            sh = m.filter(ImageFilter.GaussianBlur(5))
            sh = Image.fromarray(np.roll(np.asarray(sh), 3, 0))
            self.put(sh, BLACK, shadow)
        if grad is not None:
            bb = m.getbbox() or (0, 0, 1, 1)
            yy = np.clip((np.arange(self.h) - bb[1]) / max(1, bb[3] - bb[1]), 0, 1)[:, None, None]
            color = np.asarray(grad[0], np.float32) * (1 - yy) + np.asarray(grad[1], np.float32) * yy
            color = np.broadcast_to(color, (self.h, self.w, 3))
        self.put(m, color)
        if box:
            bb = m.getbbox()
            if bb:
                self.text_boxes.append(bb)

    def rich(self, cx: float, base: float, parts: list, shadow: float = 0):
        """Строка из кусков [(текст, шрифт, цвет)] по центру."""
        total = sum(f.getlength(t) for t, f, c in parts)
        x = cx - total / 2
        for t, f, c in parts:
            self.text(x, base, t, f, c, align="l", shadow=shadow)
            x += f.getlength(t)


def gold_grad(h: int, w: int, g) -> np.ndarray:
    """Металл: диагональ + синусоидальные блики."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    k = 0.5 + 0.5 * np.sin((x + y) / 95.0) * np.cos((x - y) / 210.0)
    a, b = np.asarray(g[0], np.float32), np.asarray(g[1], np.float32)
    return a * (1 - k[..., None]) + b * k[..., None]


def rrect_mask(w: int, h: int, box, r: int, width: int = 0) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    if width:
        d.rounded_rectangle(box, r, outline=255, width=width)
    else:
        d.rounded_rectangle(box, r, fill=255)
    return m


def build_card(q: str, sc: dict, wd: dict, seed: int = 0):
    """Диплом CW×CH (без печати): (rgb, alpha, рамки текста в координатах диплома)."""
    rng = np.random.default_rng(seed)
    c = Canvas(CW, CH)
    # бумага: градиент, виньетка, волокна, зерно
    yy, xx = np.mgrid[0:CH, 0:CW].astype(np.float32)
    k = (yy / CH)[..., None]
    paper = np.asarray(sc["top"], np.float32) * (1 - k) + np.asarray(sc["bot"], np.float32) * k
    vig = ((xx - CW / 2) / (CW / 2)) ** 2 + ((yy - CH / 2) / (CH / 2)) ** 2
    paper *= (1 - 0.08 * np.clip(vig, 0, 2))[..., None]
    fib = Image.fromarray((rng.random((CH // 4, CW // 4)) * 255).astype(np.uint8)).resize((CW, CH), Image.BICUBIC)
    fib = np.asarray(fib.filter(ImageFilter.GaussianBlur(3)), np.float32) / 255 - 0.5
    paper += (fib * 10 + rng.normal(0, 2.2, (CH, CW)))[..., None]
    c.rgb[:] = np.clip(paper, 0, 255)
    c.a[:] = np.asarray(rrect_mask(CW, CH, (0, 0, CW - 1, CH - 1), 18), np.float32) / 255
    # гильош в центре (как на бланках)
    gx, gy = CW / 2, 640
    r = np.hypot(xx - gx, yy - gy) + 1e-3
    th = np.arctan2(yy - gy, xx - gx)
    f1 = (r + 11 * np.sin(12 * th) + 6 * np.sin(7 * th + r / 37)) / 15
    f2 = (r + 11 * np.sin(12 * th + np.pi / 12) - 6 * np.sin(5 * th - r / 53)) / 15
    lines = np.maximum(np.exp(-((f1 - np.round(f1)) * 15 / 1.0) ** 2), np.exp(-((f2 - np.round(f2)) * 15 / 1.0) ** 2))
    c.put(lines * np.clip(1 - r / 420, 0, 1) ** 1.3, sc["pat"], sc["pat_a"])
    # рамка: внешняя линия, полоса со штриховкой, внутренняя линия, ромбы в углах
    gold = gold_grad(CH, CW, sc["gold"])
    c.put(rrect_mask(CW, CH, (22, 22, CW - 23, CH - 23), 10, 6), gold)
    band = np.asarray(rrect_mask(CW, CH, (31, 31, CW - 32, CH - 32), 6), np.float32) / 255 - \
        np.asarray(rrect_mask(CW, CH, (55, 55, CW - 56, CH - 56), 4), np.float32) / 255
    hatch = np.maximum(((xx + yy) % 9 < 1.6), ((xx - yy) % 9 < 1.6)).astype(np.float32)
    c.put(band * (0.18 + 0.5 * hatch), gold)
    c.put(rrect_mask(CW, CH, (60, 60, CW - 61, CH - 61), 4, 2), gold)
    m, d = c.mask()
    for (x0, y0) in [(60, 60), (CW - 61, 60), (60, CH - 61), (CW - 61, CH - 61)]:
        d.polygon([(x0, y0 - 13), (x0 + 13, y0), (x0, y0 + 13), (x0 - 13, y0)], fill=255)
    c.put(m, RED if sc["name"] != "red" else YEL)
    dark = sc["dark"]
    shadow = 0.45 if dark else 0
    # шапочка выпускника
    m, d = c.mask()
    cx0, cy0 = CW / 2, 128
    d.polygon([(cx0, cy0 - 26), (cx0 + 70, cy0), (cx0, cy0 + 26), (cx0 - 70, cy0)], fill=255)
    m2, d2 = c.mask()
    d2.polygon([(cx0 - 40, cy0 + 8), (cx0 + 40, cy0 + 8), (cx0 + 36, cy0 + 44), (cx0, cy0 + 52), (cx0 - 36, cy0 + 44)], fill=255)
    c.put(m2, np.asarray(sc["gold"][0]) * 0.8)
    c.put(m, gold)
    m3, d3 = c.mask()
    d3.line([(cx0, cy0), (cx0 + 58, cy0 + 8), (cx0 + 58, cy0 + 46)], fill=255, width=4)
    d3.rounded_rectangle((cx0 + 52, cy0 + 42, cx0 + 64, cy0 + 66), 4, fill=255)
    c.put(m3, RED if sc["name"] != "red" else YEL)
    # вёрстка: заголовок, лента, подпись, тема, строки, низ (медаль + место печати)
    sub_f = font("text-medium", 38)
    sub = wrap(wd["sub"], sub_f, CW - 200, 3)
    lab_f = font("text-bold", 25)
    rows_f, rows_b = font("text-regular", 34), font("text-bold", 34)
    qq = f"«{q}»"
    for qs in (58, 54, 50, 46, 42, 38):
        q_f = font("display-bold", qs)
        ql = wrap(qq, q_f, CW - 190, 3)
        if not ql:
            continue
        y = 300 + (78 if wd["ribbon"] else 0) + 48 * len(sub) + 58 + 62 + int(qs * 1.18) * len(ql) + 40 + 50 * len(wd["rows"])
        if y <= 880:
            break
    if not ql:
        q_f = font("display-bold", 36)
        ql = wrap(qq, q_f, CW - 190, 4) or [qq]
    gap = max(0, 880 - y) / 3  # свободное место делим между блоками
    tf = font("display-heavy", 116)
    c.text(CW / 2, 300, wd["title"], tf, None, track=8, grad=sc["title"], shadow=shadow)
    y = 300
    if wd["ribbon"]:
        y += 22
        rf = font("display-bold", 30)
        rw = tw(wd["ribbon"], rf, 4) + 70
        m, d = c.mask()
        x0, x1 = CW / 2 - rw / 2, CW / 2 + rw / 2
        d.polygon([(x0 - 34, y + 10), (x0 + 6, y + 10), (x0 + 6, y + 56), (x0 - 34, y + 56), (x0 - 18, y + 33)], fill=255)
        d.polygon([(x1 + 34, y + 10), (x1 - 6, y + 10), (x1 - 6, y + 56), (x1 + 34, y + 56), (x1 + 18, y + 33)], fill=255)
        c.put(m, np.asarray(sc["stamp"] if sc["name"] == "red" else RED, np.float32) * 0.72)
        m, d = c.mask()
        d.rectangle((x0, y, x1, y + 50), fill=255)
        c.put(m, YEL if sc["name"] == "red" else RED)
        c.text(CW / 2, y + 37, wd["ribbon"], rf, BLACK if sc["name"] == "red" else WHITE, track=4)
        y += 56
    y += 8
    for s in sub:
        y += 48
        c.text(CW / 2, y, s, sub_f, sc["ink"], shadow=shadow)
    # разделитель с ромбом
    y += 34 + gap * 0.6
    m, d = c.mask()
    d.line([(CW / 2 - 150, y), (CW / 2 - 16, y)], fill=255, width=2)
    d.line([(CW / 2 + 16, y), (CW / 2 + 150, y)], fill=255, width=2)
    d.polygon([(CW / 2, y - 9), (CW / 2 + 9, y), (CW / 2, y + 9), (CW / 2 - 9, y)], fill=255)
    c.put(m, gold)
    y += 24 + 38 + gap * 0.7
    c.text(CW / 2, y, wd["label"].upper() + ":", lab_f, sc["muted"], track=3, shadow=shadow)
    lh = int(q_f.size * 1.18)
    y += 14
    for s in ql:
        y += lh
        c.text(CW / 2, y, s, q_f, sc["ink"], shadow=shadow)
    y += 26 + gap * 0.7
    m, d = c.mask()
    d.line([(CW / 2 - 60, y), (CW / 2 + 60, y)], fill=255, width=2)
    c.put(m, gold)
    acc = sc["title"][1] if not dark else sc["title"][0]
    for a_, b_ in wd["rows"]:
        y += 50
        c.rich(CW / 2, y, [(a_ + " ", rows_f, sc["muted"] if not dark else sc["ink"]), (b_, rows_b, acc)], shadow=shadow)
    # медаль слева внизу
    mx, my = 150, CH - 140
    m, d = c.mask()
    d.polygon([(mx - 30, my + 20), (mx - 6, my + 30), (mx - 40, my + 112), (mx - 52, my + 92), (mx - 70, my + 100)], fill=255)
    d.polygon([(mx + 30, my + 20), (mx + 6, my + 30), (mx + 40, my + 112), (mx + 52, my + 92), (mx + 70, my + 100)], fill=255)
    c.put(m, np.asarray(sc["medal"][0], np.float32) * 0.8)
    m, d = c.mask()
    pts = []
    for i in range(48):
        rr = 66 if i % 2 == 0 else 58
        a = i / 48 * 2 * math.pi
        pts.append((mx + rr * math.cos(a), my + rr * math.sin(a)))
    d.polygon(pts, fill=255)
    c.put(m.filter(ImageFilter.GaussianBlur(0.6)), gold)
    m, d = c.mask()
    d.ellipse((mx - 50, my - 50, mx + 50, my + 50), fill=255)
    c.put(m, sc["medal"][0])
    m, d = c.mask()
    d.ellipse((mx - 43, my - 43, mx + 43, my + 43), outline=255, width=2)
    c.put(m, gold)
    c.text(mx, my + 17, "ИИ", font("display-heavy", 46), sc["medal"][1], box=False)
    return c


def build_stamp(txt: str, color) -> np.ndarray:
    """Печать: двойная рамка + слово, «чернила» с пропусками; RGBA float premultiplied (h, w, 4), повёрнута."""
    f = font("display-heavy", 52)
    w = int(tw(txt, f, 5)) + 80
    h = 112
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, w - 5, h - 5), 16, outline=255, width=7)
    d.rounded_rectangle((17, 17, w - 18, h - 18), 10, outline=255, width=2)
    x = (w - tw(txt, f, 5)) / 2
    for ch in txt:
        d.text((x, h / 2 + 19), ch, font=f, fill=255, anchor="ls")
        x += f.getlength(ch) + 5
    rng = np.random.default_rng(7)
    a = np.asarray(im, np.float32) / 255
    speck = np.asarray(Image.fromarray((rng.random((h // 3, w // 3)) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC),
                       np.float32) / 255
    a = a * np.clip(0.55 + speck * 0.75, 0, 1) * (rng.random((h, w)) > 0.06)
    im = Image.fromarray((a * 255).astype(np.uint8)).rotate(13, resample=Image.BICUBIC, expand=True)
    a = np.asarray(im, np.float32) / 255 * 0.9
    rgb = np.asarray(color, np.float32)[None, None] * a[..., None]
    return np.concatenate([rgb, a[..., None]], 2)


def to_dev(rgba: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(np.ascontiguousarray(rgba)).to(DEV)


# ---------- конфетти ----------
def simulate_confetti(style: str, f_land: int, n_frames: int, seed: int):
    """Частицы: позиции по кадрам и параметры. Физика: тяжесть + сопротивление (выход на медленное падение), покачивание."""
    rng = np.random.default_rng(seed)
    parts = []

    def add(n, x, y, vx, vy, spawn, g=760.0, drag=2.9):
        parts.append(dict(x=x, y=y, vx=vx, vy=vy, spawn=spawn, g=np.full(n, g), drag=np.full(n, drag)))

    if style == "cannons":
        for side in (-1, 1):
            n = 160
            ang = np.radians(rng.uniform(52, 84, n))
            sp = rng.uniform(2300, 4300, n)
            x0 = np.full(n, -20.0 if side < 0 else W + 20.0) + rng.normal(0, 10, n)
            add(n, x0, np.full(n, 1720.0) + rng.normal(0, 14, n), -side * np.cos(ang) * sp, -np.sin(ang) * sp,
                f_land + rng.integers(0, 4, n))
        n = 60
        add(n, rng.uniform(-40, W + 40, n), -40 - rng.uniform(0, 500, n), rng.normal(0, 40, n), rng.uniform(120, 260, n),
            f_land + 12 + rng.integers(0, 30, n), g=900.0)
    elif style == "burst":
        n = 230
        ang = rng.uniform(0, 2 * np.pi, n)
        sp = rng.uniform(1700, 3600, n)
        add(n, CX + rng.normal(0, 30, n), CY - 120 + rng.normal(0, 30, n), np.cos(ang) * sp, np.sin(ang) * sp - 900,
            f_land + rng.integers(0, 3, n))
        n = 60
        add(n, rng.uniform(-40, W + 40, n), -40 - rng.uniform(0, 500, n), rng.normal(0, 40, n), rng.uniform(120, 260, n),
            f_land + 10 + rng.integers(0, 30, n), g=900.0)
    else:  # rain
        n = 300
        add(n, rng.uniform(-60, W + 60, n), -30 - rng.uniform(0, 1500, n), rng.normal(0, 60, n), rng.uniform(250, 520, n),
            np.full(n, f_land - 2), g=1000.0, drag=2.6)
    x = np.concatenate([p["x"] for p in parts]); y = np.concatenate([p["y"] for p in parts])
    vx = np.concatenate([p["vx"] for p in parts]); vy = np.concatenate([p["vy"] for p in parts])
    spawn = np.concatenate([p["spawn"] for p in parts]); g = np.concatenate([p["g"] for p in parts])
    drag = np.concatenate([p["drag"] for p in parts])
    n = len(x)
    shape = rng.choice(3, n, p=[0.62, 0.23, 0.15])  # полоска / квадрат / кружок
    front = rng.random(n) < 0.10  # перед дипломом мало — текст диплома читается
    size = np.where(shape == 0, 1.0, 0.85) * rng.uniform(1.05, 1.5, n) * np.where(front, 1.3, 1.0)
    hw = np.where(shape == 0, 5.5, np.where(shape == 1, 7.5, 6.5)) * size
    hh = np.where(shape == 0, 13.0, np.where(shape == 1, 7.5, 6.5)) * size
    pal = np.array([RED, YEL, WHITE, (255, 182, 40), RED, YEL], np.float32)
    col = pal[rng.integers(0, len(pal), n)]
    th0, wth = rng.uniform(0, 2 * np.pi, n), rng.uniform(-9, 9, n)
    ph0, wph = rng.uniform(0, 2 * np.pi, n), rng.uniform(7, 17, n) * rng.choice([-1, 1], n)
    sw_a, sw_w, sw_p = rng.uniform(15, 45, n), rng.uniform(2, 4.5, n), rng.uniform(0, 2 * np.pi, n)
    pos = np.full((n_frames, n, 2), -9999.0, np.float32)
    th = np.zeros((n_frames, n), np.float32); ph = np.zeros((n_frames, n), np.float32)
    dt = 1 / FPS / 2
    for f in range(n_frames):
        live = f >= spawn
        for _ in range(2):
            vy = np.where(live, vy + g * dt, vy)
            dec = np.exp(-drag * dt)
            vx = np.where(live, vx * dec, vx); vy = np.where(live, vy * dec, vy)
            x = np.where(live, x + vx * dt, x); y = np.where(live, y + vy * dt, y)
        age = np.maximum(0, f - spawn) / FPS
        sway = sw_a * np.sin(sw_w * age + sw_p) * (1 - np.exp(-age * 1.5))
        pos[f, :, 0] = np.where(live, x + sway, -9999); pos[f, :, 1] = np.where(live, y, -9999)
        th[f] = th0 + wth * age; ph[f] = ph0 + wph * age
    return dict(pos=torch.from_numpy(pos).to(DEV), th=torch.from_numpy(th).to(DEV), ph=torch.from_numpy(ph).to(DEV),
                hw=torch.from_numpy(hw.astype(np.float32)).to(DEV), hh=torch.from_numpy(hh.astype(np.float32)).to(DEV),
                shape=torch.from_numpy(shape).to(DEV), col=torch.from_numpy(col).to(DEV),
                front=torch.from_numpy(front).to(DEV))


def draw_confetti(fr: torch.Tensor, C: dict, f: int, front: bool, S: int = 44) -> torch.Tensor:
    """Растеризация повёрнутых полосок/квадратов/кружков с «переворотом» (ширина × |cos φ|, свет) на видеокарте."""
    sel = (C["front"] == front) & (C["pos"][f, :, 0] > -500)
    if not bool(sel.any()):
        return fr
    p = C["pos"][f][sel]; th = C["th"][f][sel]; ph = C["ph"][f][sel]
    hw, hh, shp, col = C["hw"][sel], C["hh"][sel], C["shape"][sel], C["col"][sel]
    n = p.shape[0]
    ox = torch.floor(p[:, 0]).long() - S // 2; oy = torch.floor(p[:, 1]).long() - S // 2
    j = torch.arange(S, device=DEV, dtype=torch.float32)
    lx = (ox[:, None].float() + j[None] + 0.5 - p[:, 0:1])[:, None, :]        # n×1×S
    ly = (oy[:, None].float() + j[None] + 0.5 - p[:, 1:2])[:, :, None]        # n×S×1
    c, s = torch.cos(th)[:, None, None], torch.sin(th)[:, None, None]
    u = lx * c + ly * s
    v = -lx * s + ly * c
    flip = torch.cos(ph).abs()[:, None, None]
    a = (hw[:, None, None] * flip).clamp(min=0.7)
    b = hh[:, None, None]
    rect = ((a - u.abs() + 0.5).clamp(0, 1)) * ((b - v.abs() + 0.5).clamp(0, 1))
    d = torch.sqrt((u / a) ** 2 + (v / b) ** 2)
    circ = ((1 - d) * torch.minimum(a, b) + 0.5).clamp(0, 1)
    cov = torch.where((shp == 2)[:, None, None], circ, rect)
    shade = (0.5 + 0.5 * flip + 0.25 * (flip > 0.93).float())[:, :, :, None]
    cc = (col[:, None, None, :] * shade).clamp(0, 255)
    X = ox[:, None, None] + torch.arange(S, device=DEV)[None, None, :]
    Y = oy[:, None, None] + torch.arange(S, device=DEV)[None, :, None]
    X, Y = X.expand(n, S, S), Y.expand(n, S, S)
    ok = (X >= 0) & (X < W) & (Y >= 0) & (Y < H) & (cov > 0.003)
    idx = (Y * W + X)[ok]
    av = cov[ok] * 0.97
    acc_a = torch.zeros(H * W, device=DEV).index_add_(0, idx, av)
    acc_c = torch.zeros(H * W, 3, device=DEV).index_add_(0, idx, av[:, None] * cc.expand(n, S, S, 3)[ok])
    al = acc_a.clamp(0, 1)
    colr = acc_c / acc_a.clamp(min=1e-4)[:, None]
    al, colr = al.view(H, W, 1), colr.view(H, W, 3)
    return (fr.float() * (1 - al) + colr * al).half()


# ---------- звук ----------
SR = 48000


def fanfare(rng) -> np.ndarray:
    """«Та-да»: колокольчики до-ми-соль-до + аккорд."""
    notes = [523.25, 659.25, 783.99, 1046.5]
    n = int(1.6 * SR)
    out = np.zeros((n, 2), np.float32)
    for i, fq in enumerate(notes):
        t0 = int(i * 0.075 * SR)
        t = np.arange(n - t0) / SR
        env = np.minimum(1, t / 0.006) * np.exp(-t * (3.2 if i == 3 else 6))
        x = (np.sin(2 * np.pi * fq * t) + 0.35 * np.sin(2 * np.pi * 2 * fq * t) + 0.12 * np.sin(2 * np.pi * 3.01 * fq * t)) * env
        pan = 0.5 + 0.25 * (i - 1.5) / 1.5
        out[t0:, 0] += x * (1 - pan) * 0.22
        out[t0:, 1] += x * pan * 0.22
    return out


def thud(rng) -> np.ndarray:
    """Удар печати: низ + шлепок бумаги."""
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    x = np.sin(2 * np.pi * (60 + 80 * np.exp(-t * 30)) * t) * np.exp(-t * 16) * 0.8
    nz = rng.standard_normal(n)
    nz = np.convolve(nz, np.ones(6) / 6, "same")
    x += nz * np.exp(-t * 70) * 0.5
    return np.stack([x, x], 1).astype(np.float32)


# ---------- hooks ----------
class Hooks:
    def __init__(self, a: dict, variant: int | None = None):
        self.a = a
        q = a["q"].strip().rstrip("?")
        if variant is None:
            variant = int(os.environ["ES_YA_VAR"]) if os.environ.get("ES_YA_VAR") else \
                int(hashlib.md5(q.encode()).hexdigest(), 16) % 60
        v = self.v = variant
        self.sc, self.wd = SCHEMES[v % 4], WORDS[v % 5]
        self.conf, self.entry = CONFETTI[v % 3], ENTRY[(v // 3) % 3]
        self.band_txt = BAND[(v // 4) % 4]
        self.music = NOCID / MUSIC[(v // 5) % len(MUSIC)]
        self.music_db = -21
        self.rays = 12 + 4 * (v % 3)
        self.last = None
        self._band_build()
        self.card = build_card(q, self.sc, self.wd, seed=v)
        self.check()

    # ----- полоса курса -----
    def _band_build(self):
        bw, bh = 800, 104
        self.band_xy = (140, 206)
        pan = Canvas(bw, bh)
        pan.put(rrect_mask(bw, bh, (0, 0, bw - 1, bh - 1), 30), (14, 14, 17), 0.66)
        pan.put(rrect_mask(bw, bh, (0, 0, bw - 1, bh - 1), 30, 2), WHITE, 0.10)
        # шапочка
        m, d = pan.mask()
        cx, cy = 52, 40
        d.polygon([(cx, cy - 15), (cx + 33, cy), (cx, cy + 15), (cx - 33, cy)], fill=255)
        d.polygon([(cx - 19, cy + 5), (cx + 19, cy + 5), (cx + 17, cy + 24), (cx, cy + 28), (cx - 17, cy + 24)], fill=255)
        pan.put(m, YEL)
        m, d = pan.mask()
        d.line([(cx, cy), (cx + 27, cy + 5), (cx + 27, cy + 24)], fill=255, width=3)
        pan.put(m, RED)
        # дорожка шкалы
        self.bar = (96, 76, 776, 84)  # x0 y0 x1 y1 в полосе
        x0, y0, x1, y1 = self.bar
        pan.put(rrect_mask(bw, bh, (x0, y0, x1, y1), 4), WHITE, 0.2)
        self.band_boxes = []
        labs = []
        f = font("display-bold", 38)
        for txt in self.band_txt:
            c = Canvas(bw, bh)
            c.text(96, 56, txt, f, WHITE, track=2, shadow=0.5, align="l")
            labs.append(self._t(c))
            self.band_boxes += c.text_boxes
        self.band_pan = self._t(pan)
        self.band_lab = labs
        # заливка шкалы с мягким свечением: красная и жёлтая (100 %)
        fills = []
        for col in (RED, YEL):
            c = Canvas(bw, bh)
            m = rrect_mask(bw, bh, (x0, y0, x1, y1), 4)
            c.put(m.filter(ImageFilter.GaussianBlur(7)), col, 0.9)
            c.put(m, col)
            fills.append(self._t(c))
        self.band_fill = fills
        # проценты 0…100
        pf = font("text-bold", 34)
        self.pct = []
        for p in range(101):
            s = f"{p} %"
            c = Canvas(150, 60)
            c.text(150 - 6 - tw(s, pf), 44, s, pf, WHITE, align="l", shadow=0.5)
            self.pct.append(self._t(c))
        # галочка 100 %
        c = Canvas(64, 64)
        m, d = c.mask()
        d.ellipse((6, 6, 58, 58), fill=255)
        c.put(m, YEL)
        m, d = c.mask()
        d.line([(19, 33), (28, 42), (45, 23)], fill=255, width=6, joint="curve")
        c.put(m, (20, 18, 14))
        self.check_ic = self._t(c)

    @staticmethod
    def _t(c: Canvas) -> torch.Tensor:
        """Canvas → premultiplied RGBA half на видеокарте."""
        return to_dev(np.concatenate([c.rgb * c.a[..., None], c.a[..., None]], 2)).half()

    def plan_kw(self):
        return dict(scale=0.86, top=330)

    def _progress(self, t: float, P) -> float:
        k = [(11.75, 0.0), (14.88, 0.24), (P.t_type, 0.32), (P.t_find, 0.6), (P.t_find + 0.95, 0.7), (P.t_ans, 0.76),
             (P.t_full, 1.0)]
        if t <= k[0][0]:
            return 0.0
        for (a, pa), (b, pb) in zip(k, k[1:]):
            if t <= b:
                return pa + (pb - pa) * (t - a) / max(1e-3, b - a)
        return 1.0

    def _vis(self, t: float, P) -> float:
        def win(a0, a1, b0, b1):
            if t < a0 or t > b1:
                return 0.0
            if t < a1:
                return ease((t - a0) / (a1 - a0))
            if t > b0:
                return 1 - ease((t - b0) / (b1 - b0))
            return 1.0
        return max(win(11.95, 12.25, 14.7, 14.86), win(P.t_type - 0.08, P.t_type + 0.2, P.t_out - 0.06, P.t_out + 0.12))

    @staticmethod
    def _over(fr: torch.Tensor, layer: torch.Tensor, x: int, y: int, k: float = 1.0, cols: int | None = None):
        h, w = layer.shape[:2]
        if cols is not None:
            w = max(0, min(w, cols))
            layer = layer[:, :w]
        y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
        if y0 >= y1 or x0 >= x1:
            return
        L = layer[y0 - y:y1 - y, x0 - x:x1 - x]
        a = L[..., 3:4] * k
        fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - a) + L[..., :3] * k

    def overlay(self, t: float, fr: torch.Tensor, P) -> torch.Tensor:
        vis = self._vis(t, P)
        if vis > 0.004:
            bx, by = self.band_xy
            by += int(round(-26 * (1 - vis)))
            p = self._progress(t, P)
            done = ease((t - P.t_full) / 0.25) if t >= P.t_full else 0.0
            self._over(fr, self.band_pan, bx, by, vis)
            x0, y0, x1, y1 = self.bar
            cols = int(x0 + (x1 - x0) * p + 12)
            self._over(fr, self.band_fill[0], bx, by, vis * (1 - done), cols=cols)
            if done > 0:
                self._over(fr, self.band_fill[1], bx, by, vis * done, cols=cols)
            self._over(fr, self.band_lab[0], bx, by, vis * (1 - done))
            if done > 0:
                self._over(fr, self.band_lab[1], bx, by, vis * done)
                # галочка вместо процентов: выскакивает с перелётом
                s = back_out((t - P.t_full) / 0.3, 2.2)
                if s > 0.05:
                    sz = max(4, int(56 * s))
                    ic = F.interpolate(self.check_ic.permute(2, 0, 1)[None].float(), size=(sz, sz), mode="bilinear",
                                       align_corners=False)[0].permute(1, 2, 0).half()
                    self._over(fr, ic, bx + 776 - 28 - sz // 2, by + 38 - sz // 2, vis)
            if done < 1:
                self._over(fr, self.pct[int(round(p * 100))], bx + 776 - 150, by + 4, vis * (1 - done))
        if t + 2.5 / FPS >= P.t_end:
            self.last = fr.clone()
        return fr

    # ----- финал: диплом -----
    def post_s(self, P):
        return POST_S

    def _card_tex(self):
        c = self.card
        a = c.a
        tex = np.zeros((TH, TW, 4), np.float32)
        sh = Image.fromarray((a * 255).astype(np.uint8))
        shp = Image.new("L", (TW, TH), 0)
        shp.paste(sh, (PAD, PAD + 26))
        sha = np.asarray(shp.filter(ImageFilter.GaussianBlur(22)), np.float32) / 255 * 0.55
        tex[..., 3] = sha
        ca = np.zeros((TH, TW), np.float32)
        ca[PAD:PAD + CH, PAD:PAD + CW] = a
        tex[PAD:PAD + CH, PAD:PAD + CW, :3] = c.rgb * a[..., None]
        tex[..., 3] = ca + sha * (1 - ca)
        return to_dev(tex).permute(2, 0, 1).contiguous(), to_dev(ca)

    def _pose(self, tt: float, t_land: float, t_stamp: float):
        """Центр, масштаб, поворот диплома в момент tt (сек финала)."""
        t0 = 0.1
        k = (tt - t0) / (t_land - t0)
        e = back_out(k, 1.25)
        if self.entry == "rise":
            cx, cy, s, r = CX, CY + 1500 * (1 - e), 0.72 + 0.28 * e, math.radians(9 * (1 - e))
        elif self.entry == "drop":
            cx, cy, s, r = CX, CY - 1500 * (1 - e), 0.8 + 0.2 * e, math.radians(-10 * (1 - e))
        else:
            e2 = back_out(k, 1.7)
            cx, cy, s, r = CX, CY, 0.04 + 0.96 * e2, math.radians(-200 * (1 - ease(k)))
        if tt > t_land:
            u = tt - t_land
            cy += 5 * math.sin(2 * math.pi * u / 2.4)
            r += math.radians(0.5 * math.sin(2 * math.pi * u / 3.1))
        if tt > t_stamp:
            u = tt - t_stamp
            dec = math.exp(-u * 13)
            cy += 9 * dec * math.cos(u * 40)
            s *= 1 - 0.012 * dec
        return cx, cy, max(0.02, s), r

    def post_frames(self, P):
        from es_ya_core import blur
        n = int(round(POST_S * FPS))
        f_land, f_stamp = 16, 38
        t_land, t_stamp = f_land / FPS, f_stamp / FPS
        last = self.last if self.last is not None else torch.zeros(H, W, 3, device=DEV, dtype=torch.half)
        bl = blur(last.float().clamp(0, 255)).half()
        warm = torch.tensor([1.0, 0.93, 0.82], device=DEV, dtype=torch.half)
        bl = (bl * 0.5 * warm).half()
        yy = torch.arange(H, device=DEV, dtype=torch.float32)[:, None] + 0.5
        xx = torch.arange(W, device=DEV, dtype=torch.float32)[None] + 0.5
        rad = torch.hypot(xx - CX, yy - (CY - 60))
        ang = torch.atan2(yy - (CY - 60), xx - CX)
        glow = (torch.exp(-(rad / 520) ** 2) * 0.32)[..., None]
        fall = torch.exp(-rad / 900)
        ray_col = torch.tensor(YEL, device=DEV, dtype=torch.float32)
        tex, ca = self._card_tex()
        stamp = to_dev(build_stamp(self.wd["stamp"], self.sc["stamp"])).permute(2, 0, 1).contiguous()
        st_c = (PAD + ST_X, PAD + ST_Y)
        C = simulate_confetti(self.conf, f_land, n, seed=self.v)
        for f in range(n):
            tt = f / FPS
            k = ease(f / 8)
            fr = last.float() * (1 - k) + bl.float() * k
            # свет и лучи за дипломом
            lk = ease((f - 4) / 14)
            if lk > 0:
                rays = ((torch.cos(self.rays * (ang + 0.18 * tt)) + 1) / 2)
                rays = ((rays - 0.55) / 0.25).clamp(0, 1) * fall * 0.16 * lk
                fr = fr * (1 - rays[..., None]) + ray_col * rays[..., None]
                fr = fr + (ray_col - fr * 0.4) * glow * lk
            fr = draw_confetti(fr.half(), C, f, front=False).float()
            # диплом: текстура (+ блик, + печать) → поворот/масштаб на кадр
            cx, cy, s, r = self._pose(tt, t_land, t_stamp)
            if cy - TH / 2 * s < H and cy + TH / 2 * s > 0:
                tx = tex.clone()
                sw = (tt - 1.75) / 0.9
                if 0 < sw < 1:
                    yy_c = torch.arange(TH, device=DEV, dtype=torch.float32)[:, None]
                    xx_c = torch.arange(TW, device=DEV, dtype=torch.float32)[None]
                    pos = -300 + sw * (TW + TH * 0.45 + 600)
                    hl = torch.exp(-((xx_c + yy_c * 0.45 - pos) / 60) ** 2) * 0.32 * ca
                    tx[:3] = tx[:3] + (255 * ca - tx[:3]) * hl
                if tt >= t_stamp - 4 / FPS:
                    u = (tt - (t_stamp - 4 / FPS)) / (4 / FPS)
                    ss = 2.3 - 1.3 * ease(u)
                    al = min(1.0, u * 1.4)
                    hs, ws = int(stamp.shape[1] * ss), int(stamp.shape[2] * ss)
                    sp = F.interpolate(stamp[None], size=(hs, ws), mode="bilinear", align_corners=False)[0] * al
                    y0, x0 = st_c[1] - hs // 2, st_c[0] - ws // 2
                    ya, yb, xa, xb = max(0, y0), min(TH, y0 + hs), max(0, x0), min(TW, x0 + ws)
                    spc = sp[:, ya - y0:yb - y0, xa - x0:xb - x0] * ca[ya:yb, xa:xb]
                    tx[:3, ya:yb, xa:xb] = tx[:3, ya:yb, xa:xb] * (1 - spc[3:4]) + spc[:3]
                cr, sr = math.cos(r), math.sin(r)
                dx, dy = xx - cx, yy - cy
                u_ = (dx * cr + dy * sr) / s + TW / 2
                v_ = (-dx * sr + dy * cr) / s + TH / 2
                grid = torch.stack([u_ / TW * 2 - 1, v_ / TH * 2 - 1], -1)[None]
                out = F.grid_sample(tx[None], grid, mode="bilinear", padding_mode="zeros", align_corners=False)[0]
                fr = fr * (1 - out[3][..., None]) + out[:3].permute(1, 2, 0)
            fr = draw_confetti(fr.half(), C, f, front=True)
            yield fr
        del C, tex, ca, stamp
        torch.cuda.empty_cache()

    def extra_sfx(self, P):
        rng = np.random.default_rng(self.v)
        t0 = P.off + P.t_end
        return [(P.off + 11.97, "tick"), (P.off + P.t_type - 0.05, "tick"), (P.off + P.t_full + 0.06, "pop"),
                (t0 + 0.1, "whoosh"), (t0 + 16 / FPS - 0.02, "pop"), (t0 + 16 / FPS + 0.05, "pop"),
                (t0 + 16 / FPS, fanfare(rng)), (t0 + 38 / FPS - 0.02, thud(rng)), (t0 + 38 / FPS + 0.02, "ding")]

    # ----- проверка безопасной зоны -----
    def check(self):
        bad = []
        ox, oy = CX - CW // 2, CY - CH // 2
        for b in self.card.text_boxes:
            bad += check_box(W, H, (b[0] + ox, b[1] + oy, b[2] + ox, b[3] + oy))
        bx, by = self.band_xy
        for b in self.band_boxes:
            bad += check_box(W, H, (b[0] + bx, b[1] + by, b[2] + bx, b[3] + by))
        # печать (текст): центр на дипломе, примерные габариты
        st = build_stamp(self.wd["stamp"], self.sc["stamp"])
        sh, sw = st.shape[:2]
        sx, sy = ox + ST_X, oy + ST_Y
        bad += check_box(W, H, (sx - sw // 2, sy - sh // 2, sx + sw // 2, sy + sh // 2))
        if bad:
            print("[diploma] вне безопасной зоны:", bad)
        return bad


if __name__ == "__main__":
    import sys
    if sys.argv[1] == "preview":
        tiles = []
        q = sys.argv[3] if len(sys.argv) > 3 else "Как научиться играть на гитаре с нуля"
        for v in range(int(sys.argv[4]) if len(sys.argv) > 4 else 5):
            hk = Hooks(dict(q=q), variant=v)
            c = hk.card
            im = Image.fromarray(np.clip(c.rgb * c.a[..., None] + 60 * (1 - c.a[..., None]), 0, 255).astype(np.uint8))
            st = build_stamp(hk.wd["stamp"], hk.sc["stamp"])
            sa = Image.fromarray((st[..., 3] * 255).astype(np.uint8))
            srgb = Image.fromarray(np.clip(st[..., :3] / np.maximum(st[..., 3:], 1e-3), 0, 255).astype(np.uint8))
            im.paste(srgb, (ST_X - sa.width // 2, ST_Y - sa.height // 2), sa)
            tiles.append(im.resize((CW // 2, CH // 2)))
        sheet = Image.new("RGB", (CW // 2 * len(tiles), CH // 2), (40, 40, 40))
        for i, t in enumerate(tiles):
            sheet.paste(t, (i * CW // 2, 0))
        sheet.save(sys.argv[2], quality=88)
