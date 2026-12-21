"""ES YA, концепция #31 «Объясни как пятилетнему»: детский рисунок мелками вокруг курса.

Ход ролика:
  вставка 2.4 с — альбомный лист: мелками рисуется небо-штриховка, солнце, облако, рамка-ярлык «ОБЪЯСНИ КАК ПЯТИЛЕТНЕМУ»
  и пишется вопрос; лист «уезжает» в Егора;
  основа — на «ИИ это сложно» мелком «сложно?» → зачёркнуто → «просто!»; в полноэкранных частях фон вокруг телефона —
  тот же лист с рисунками и заголовком; на ответе — «пятёрка» мелом; вставка 2 с — «Сложное — простыми словами» + ya.ru.
Мелок процедурный: штрих с дрожью по точкам × зерно бумаги; анимация «рисования» — карта времени (время каждой точки штриха).
Переменные (VAR): тема/вопрос, набор рисунков (солнце/облако/снежинка/дом…), цвет листа, подписи, музыка.
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe es_ya_core.py output/_work/es_ya/tests/ans_eli5.json 0 \
      output/_work/es_ya/tests/31_eli5.mp4 --concept eli5
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from es_ya_core import BEZ, DH, DW, FPS, Reader, _rrect, ease

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
DEV = torch.device("cuda")
W, H = 1080, 1920

VAR = dict(
    tag="ОБЪЯСНИ\nКАК ПЯТИЛЕТНЕМУ",
    question=None,                       # None → вопрос из ответа + «?»
    hard="сложно?", easy="просто!",
    end="Сложное —\nпростыми словами", end2="спроси на ya.ru",
    paper=(250, 246, 236), doodles=("sun", "cloud", "sky"),
    music="downloads/yt_music_fix_1119/noCID/warm_acoustic_232912.mp3", music_db=-20,
)
BLUE, SUN, ORANGE, RED, GREEN, DARK = (60, 120, 220), (255, 200, 30), (255, 140, 30), (230, 60, 40), (70, 170, 80), (40, 44, 60)
SCALE, TOP = 0.76, 560


def font(name, size):
    return ImageFont.truetype(str(FD / f"4_{name}.woff2"), size)


class Crayon:
    """Слои мелком на весь кадр: маска (0..1), цвет, карта времени появления (сек от начала рисунка)."""

    def __init__(self, seed=0):
        self.rnd = np.random.default_rng(seed)
        n = self.rnd.random((H, W)).astype(np.float32)
        n = np.asarray(Image.fromarray((n * 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(1)), np.float32) / 255
        streak = np.asarray(Image.fromarray((n * 255).astype(np.uint8)).resize((W // 3, H)).resize((W, H), Image.BILINEAR), np.float32) / 255
        g = 0.55 * n + 0.45 * streak
        self.grain = np.clip((g - 0.32) * 4.0, 0, 1)
        self.acc: dict = {}

    def _push(self, mask_img, tm_img, color):
        """Слои одного цвета сливаются сразу (маска — максимум, время — минимум): мало памяти и мало наложений на кадр."""
        m = np.asarray(mask_img, np.float32) / 255 * self.grain
        tm = np.asarray(tm_img, np.float32)
        if color in self.acc:
            m0, t0 = self.acc[color]
            m, tm = np.maximum(m0, m), np.minimum(t0, tm)
        self.acc[color] = (m, tm)

    def stroke(self, pts, color, width, t0, dur, jitter=2.5):
        """Ломаная мелком; рисуется за dur секунд начиная с t0."""
        pts = np.asarray(pts, np.float32)
        seg = []
        for a, b in zip(pts, pts[1:]):
            L = np.hypot(*(b - a)); k = max(1, int(L / 6))
            for i in range(k):
                seg.append(a + (b - a) * i / k)
        seg.append(pts[-1])
        seg = np.asarray(seg) + self.rnd.normal(0, jitter, (len(seg), 2))
        mask = Image.new("L", (W, H), 0); tm = Image.new("F", (W, H), 1e6)
        dm, dt = ImageDraw.Draw(mask), ImageDraw.Draw(tm)
        n = len(seg)
        for i in range(n - 2, -1, -1):
            wdt = int(width * (0.85 + 0.3 * self.rnd.random()))
            p = [tuple(seg[i]), tuple(seg[i + 1])]
            dm.line(p, fill=255, width=wdt, joint="curve")
            dt.line(p, fill=t0 + dur * i / n, width=wdt + 2)
            r = wdt / 2
            dm.ellipse([seg[i][0] - r, seg[i][1] - r, seg[i][0] + r, seg[i][1] + r], fill=255)
            dt.ellipse([seg[i][0] - r - 1, seg[i][1] - r - 1, seg[i][0] + r + 1, seg[i][1] + r + 1], fill=t0 + dur * i / n)
        self._push(mask, tm, color)

    def text(self, txt, cx, cy, size, color, t0, dur, fname="display-bold", rot=-2.0):
        """Надпись «мелком»: шрифт бренда, рваный край, зерно; пишется слева направо."""
        f = font(fname, size)
        lines = txt.split("\n")
        asc, desc = f.getmetrics(); lh = int((asc + desc) * 1.02)
        tw = int(max(f.getlength(s) for s in lines)) + 40
        th = lh * len(lines) + 40
        im = Image.new("L", (tw, th), 0); d = ImageDraw.Draw(im)
        for i, s in enumerate(lines):
            d.text(((tw - f.getlength(s)) / 2, 20 + i * lh), s, font=f, fill=255)
        im = im.rotate(rot, resample=Image.BICUBIC, expand=True)
        # рваный край: размыть и порог по шуму
        a = np.asarray(im.filter(ImageFilter.GaussianBlur(1.6)), np.float32) / 255
        nz = self.rnd.random(a.shape).astype(np.float32)
        a = np.clip((a - 0.25 - 0.35 * nz) * 3.2, 0, 1)
        mask = Image.new("L", (W, H), 0)
        x0, y0 = int(cx - a.shape[1] / 2), int(cy - a.shape[0] / 2)
        mask.paste(Image.fromarray((a * 255).astype(np.uint8)), (x0, y0))
        tm = np.full((H, W), 1e6, np.float32)
        nl = len(lines)
        yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
        li = np.clip((yy / a.shape[0] * nl).astype(int), 0, nl - 1)
        local = t0 + dur * (li + xx / a.shape[1]) / nl
        ys, xs = slice(max(0, y0), min(H, y0 + a.shape[0])), slice(max(0, x0), min(W, x0 + a.shape[1]))
        tm[ys, xs] = local[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0]
        self._push(mask, Image.fromarray(tm), color)

    def to_gpu(self):
        """Склеить в тензоры: маски half, время half (секунды), цвета."""
        cols = list(self.acc)
        self.m = torch.stack([torch.from_numpy(self.acc[c][0]).to(DEV).half() for c in cols])
        self.tm = torch.stack([torch.from_numpy(np.minimum(self.acc[c][1], 999)).to(DEV).half() for c in cols])
        self.c = torch.tensor(cols, device=DEV, dtype=torch.half)
        self.acc = {}
        return self

    def draw(self, fr, t, alpha=1.0, only=None):
        idx = range(len(self.c)) if only is None else only
        for i in idx:
            a = self.m[i] * (self.tm[i] <= t) * alpha
            if a.max() == 0:
                continue
            fr = fr * (1 - a[..., None] * 0.92) + self.c[i] * (a[..., None] * 0.92)
        return fr


def sun(cv, cx, cy, r, t0):
    pts = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi * 1.08, 40)]
    cv.stroke(pts, SUN, 16, t0, 0.35)
    for k in range(9):  # штриховка внутри
        y = cy - r * 0.7 + k * r * 0.17
        dx = math.sqrt(max(0, r * r - (y - cy) ** 2)) * 0.8
        cv.stroke([(cx - dx, y), (cx + dx, y + 8)], SUN, 12, t0 + 0.35 + k * 0.02, 0.05, jitter=2)
    for k in range(9):
        a = k * 2 * math.pi / 9 + 0.2
        cv.stroke([(cx + (r + 18) * math.cos(a), cy + (r + 18) * math.sin(a)), (cx + (r + 60) * math.cos(a), cy + (r + 60) * math.sin(a))],
                  ORANGE, 12, t0 + 0.55 + k * 0.03, 0.06, jitter=1.5)


def cloud(cv, cx, cy, s, t0):
    pts = []
    for (ox, oy, r, a0, a1) in [(-70, 10, 45, 100, 260), (-20, -25, 55, 170, 360), (50, 0, 48, 230, 420)]:
        for a in np.linspace(math.radians(a0), math.radians(a1), 12):
            pts.append((cx + s * (ox + r * math.cos(a)), cy + s * (oy + r * math.sin(a))))
    pts += [(cx + s * 98, cy + s * 50), (cx - s * 115, cy + s * 50), pts[0]]
    cv.stroke(pts, (120, 150, 200), 9, t0, 0.4, jitter=1.5)


def sky(cv, x0, x1, y0, y1, t0, dur):
    """Детская штриховка зигзагом."""
    pts, y, k = [], y0, 0
    while y < y1:
        pts.append((x0 if k % 2 == 0 else x1, y)); y += 22; k += 1
    cv.stroke(pts, (110, 170, 240), 26, t0, dur, jitter=5)


def box(cv, x0, y0, x1, y1, color, t0, dur):
    cv.stroke([(x0, y0), (x1, y0 + 6), (x1 - 4, y1), (x0 + 3, y1 - 4), (x0 - 2, y0 + 10)], color, 9, t0, dur, jitter=2)


class Hooks:
    def __init__(self, a: dict, var: dict | None = None):
        self.a = a
        self.v = dict(VAR, **(var or {}))
        self.q = self.v["question"] or a["q"].rstrip("?") + "?"
        self.music = ROOT / self.v["music"]
        self.music_db = self.v["music_db"]
        self._ready = False

    def plan_kw(self):
        return dict(scale=SCALE, top=TOP)

    def pre_s(self, P):
        return 2.4

    def post_s(self, P):
        return 2.0

    def _prep(self):
        if self._ready:
            return
        v = self.v
        pap = np.zeros((H, W, 3), np.float32) + np.array(v["paper"], np.float32)
        rnd = np.random.default_rng(1)
        n = np.asarray(Image.fromarray((rnd.random((H // 4, W // 4)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), np.float32) / 255
        pap *= (0.965 + 0.05 * n)[..., None]
        self.paper = torch.from_numpy(pap).to(DEV).half()
        # заставка: рисунок + вопрос
        cv = Crayon(2)
        sky(cv, 150, 930, 230, 470, 0.0, 0.6)
        sun(cv, 820, 330, 70, 0.25)
        cloud(cv, 330, 360, 1.0, 0.5)
        box(cv, 190, 640, 890, 900, RED, 0.75, 0.3)
        cv.text(v["tag"], 540, 770, 74, RED, 0.8, 0.45, "display-heavy", rot=-1.5)
        cv.text(self._wrap(self.q, 16), 540, 1190, 104, DARK, 1.25, 0.75, "display-bold", rot=1.2)
        cv.stroke([(220, 1400), (520, 1392), (860, 1404)], BLUE, 12, 1.9, 0.25, jitter=3)
        self.pre = cv.to_gpu()
        # основа: «сложно?» → зачёркнуто → «просто!»
        cv = Crayon(3)
        cv.text(v["hard"], 540, 860, 110, (255, 255, 255), 0.0, 0.4, "display-bold", rot=-3)
        cv.stroke([(330, 830), (760, 880), (340, 900), (750, 845), (360, 870), (740, 875)], RED, 22, 1.0, 0.35, jitter=4)
        cv.text(v["easy"], 540, 1060, 120, SUN, 1.45, 0.45, "display-heavy", rot=2)
        self.hard = cv.to_gpu()
        # полноэкранные части: шапка над телефоном
        cv = Crayon(4)
        sun(cv, 860, 300, 46, 0.0)
        cloud(cv, 230, 300, 0.7, 0.2)
        cv.text(v["tag"].replace("\n", " ").lower().capitalize().replace("пятилетнему", "пятилетнему"), 540, 430, 58, RED, 0.3, 0.5,
                "display-heavy", rot=-1)
        cv.stroke([(230, 480), (540, 474), (850, 486)], BLUE, 10, 0.75, 0.25, jitter=2)
        self.head = cv.to_gpu()
        # оценка «5» на ответе (на поле справа от телефона нет места — ставим в шапку слева)
        cv = Crayon(5)
        cv.stroke([(540 + 66 * math.cos(a), 300 + 60 * math.sin(a)) for a in np.linspace(-0.5, 2 * math.pi * 1.05, 34)], RED, 10, 0.0, 0.35)
        cv.text("5", 543, 304, 96, RED, 0.3, 0.2, "display-heavy", rot=-6)
        self.five = cv.to_gpu()
        # конец
        cv = Crayon(6)
        sun(cv, 540, 470, 95, 0.0)
        cv.stroke([(500, 470 - 15), (500, 470 - 14)], DARK, 14, 0.75, 0.05, jitter=0)
        cv.stroke([(580, 470 - 15), (580, 470 - 14)], DARK, 14, 0.78, 0.05, jitter=0)
        cv.stroke([(495, 495), (540, 520), (585, 495)], DARK, 9, 0.82, 0.15, jitter=1)
        cv.text(v["end"], 540, 900, 100, DARK, 0.35, 0.6, "display-bold", rot=-1.5)
        cv.text(v["end2"], 540, 1180, 84, RED, 1.0, 0.4, "display-heavy", rot=1.5)
        cv.stroke([(260, 1270), (540, 1262), (820, 1276)], BLUE, 12, 1.4, 0.25, jitter=3)
        self.end = cv.to_gpu()
        # маска телефона в полноэкранных частях
        ph = _rrect(int(round(DH * SCALE)), int(round(DW * SCALE)), 170 * SCALE).half()
        self.ph_mask = torch.zeros(H, W, device=DEV, dtype=torch.half)
        x0 = int(round((W - ph.shape[1]) / 2))
        y1 = min(H, TOP + ph.shape[0])
        self.ph_mask[TOP:y1, x0:x0 + ph.shape[1]] = ph[:y1 - TOP]
        # «обводка» телефона мелком
        cv = Crayon(7)
        pw, x1 = ph.shape[1], x0 + ph.shape[1]
        cv.stroke([(x0 - 14, H + 20), (x0 - 16, TOP + 90), (x0 + 40, TOP - 14), (x1 - 40, TOP - 16), (x1 + 14, TOP + 90), (x1 + 16, H + 20)],
                  DARK, 8, 0.0, 0.5, jitter=2.5)
        self.outline = cv.to_gpu()
        self._ready = True

    @staticmethod
    def _wrap(s, n):
        out, line = [], ""
        for w in s.split():
            if line and len(line) + 1 + len(w) > n:
                out.append(line); line = w
            else:
                line = (line + " " + w).strip()
        return "\n".join(out + [line])

    # ----- основа -----
    def overlay(self, t, fr, P):
        self._prep()
        if 1.9 <= t < 4.6:      # «…что ИИ это сложно» → «просто!»
            a = min(1.0, (4.6 - t) / 0.25)
            fr = self.hard.draw(fr, t - 1.9, a)
        # лист вокруг телефона: телефон на месте (P.top/P.scale) — 12.1…14.88 и набор…уход
        k = 0.0
        if 12.1 <= t < 14.88:
            k = min(ease((t - 12.1) / 0.3), 1 - ease((t - 14.6) / 0.28))
        elif P.t_type <= t < P.t_out:
            k = min(ease((t - P.t_type) / 0.3), 1 - ease((t - P.t_out + 0.2) / 0.2))
        if k > 0:
            m = (1 - self.ph_mask)[..., None] * k
            fr = fr * (1 - m) + self.paper * m
            lt = t - (12.1 if t < 14.88 else P.t_type)
            fr = self.outline.draw(fr, lt, k)
            fr = self.head.draw(fr, lt, k)
            if t >= P.t_full:
                fr = self.five.draw(fr, t - P.t_full, k)
        return fr

    # ----- вставки -----
    def pre_frames(self, P):
        self._prep()
        rd = Reader(0.0, 0.3); src = rd.at(0.0).half(); rd.close()
        n = int(round(self.pre_s(P) * FPS))
        for f in range(n):
            t = f / FPS
            fr = self.pre.draw(self.paper.clone(), t)
            k = ease((t - 2.1) / 0.3)       # лист уезжает вверх, под ним Егор
            if k > 0:
                sh = int(k * H)
                out = src.clone()
                out[:H - sh] = fr[sh:]
                fr = out
            yield fr.clamp(0, 255).byte().cpu().numpy()

    def post_frames(self, P):
        self._prep()
        rd = Reader(35.2, 35.6); src = rd.at(35.5).half(); rd.close()
        n = int(round(self.post_s(P) * FPS))
        for f in range(n):
            t = f / FPS
            pg = self.end.draw(self.paper.clone(), t - 0.25)
            k = ease(t / 0.28)              # лист въезжает снизу
            sh = int((1 - k) * H)
            fr = src.clone()
            fr[sh:] = pg[:H - sh]
            yield fr.clamp(0, 255).byte().cpu().numpy()
        torch.cuda.empty_cache()

    # ----- звук: шорох мелка под рисование -----
    @staticmethod
    def scribble(dur, rate=9.0, seed=0, amp=0.22):
        from es_ya_core import SR
        r = np.random.default_rng(seed)
        n = int(dur * SR); t = np.arange(n) / SR
        x = r.standard_normal(n)
        x = x - np.convolve(x, np.ones(4) / 4, "same")          # верха
        x = np.convolve(x, np.ones(3) / 3, "same")
        env = (0.55 + 0.45 * np.abs(np.sin(np.pi * rate * t + r.random()))) * np.minimum(1, t / 0.02) * np.minimum(1, (dur - t) / 0.05)
        y = x * env * amp
        return np.stack([y, y], 1).astype(np.float32)

    def extra_sfx(self, P):
        s = self.scribble
        o = P.off
        ev = [(0.0, s(0.6, 11, 1)), (0.25, s(0.9, 8, 2, 0.15)), (0.75, s(0.5, 10, 3)), (0.8, s(0.45, 13, 4)), (1.25, s(0.75, 12, 5)),
              (1.9, s(0.25, 9, 6)), (2.1, "whoosh")]
        ev += [(o + 1.9, s(0.4, 12, 7)), (o + 2.9, s(0.35, 16, 8, 0.3)), (o + 3.35, s(0.45, 12, 9)), (o + 3.35, "pop")]
        ev += [(o + 12.1, s(0.8, 9, 10, 0.14)), (o + P.t_type, s(0.8, 9, 11, 0.12)),
               (o + P.t_full, s(0.4, 10, 12, 0.25)), (o + P.t_full + 0.3, "pop")]
        e = o + P.t_end
        ev += [(e, "whoosh"), (e + 0.25, s(0.9, 9, 13, 0.15)), (e + 0.6, s(0.6, 12, 14)), (e + 1.25, s(0.4, 12, 15)), (e + 1.65, "ding")]
        return ev
