"""Яндекс «ES YA», концепция 32 «Караоке» (es_ya_core.py … --concept karaoke).

Фразы Егора — строки караоке: текущая строка заливается цветом слово за словом ровно по голосу (тайминги es_ya_words),
над словами прыгает мяч (приземляется на каждое слово в момент, когда Егор его произносит), ниже — следующая строка.
Под всем — бит (музыка громче обычного). Вставки: до основы — заставка караоке «Курс по работе с ИИ / исполняет Егор
Свирский» с отсчётом точками; во время набора вопроса — «проигрыш» с точками до следующей строки; после — «Вы спели курс».
Строки стоят: Егор в кадре — на груди (мимо лица и плашки «ЕГОР СВИРСКИЙ»), телефон на весь экран (масштаб 0.76, верх 490) —
в полосе над ним, Егор + телефон снизу — между лицом и телефоном.

Переменные ролика (v): вопрос+ответ · бит (3) · цвет заливки (3) · мяч/звезда-ромб (2) · подпись заставки (3).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_core as core
from es_ya_words import (BLK, RED, WHT, YEL, WORDS, base_t, blend, blend_c, ease_out, ease_out_back, font, pick_var, text_w,
                         to_t, word_sprite)

ROOT = Path(__file__).resolve().parent
W, H, FPS = core.W, core.H, core.FPS
DEV = core.DEV
MUSIC_DIR = ROOT / "downloads/yt_music_fix_1119/noCID"
BEATS = ["hiphop_525029", "funk_614901", "house_538759"]
FILLS = [(YEL, BLK), (RED, WHT), ((80, 200, 255), BLK)]   # (заливка спетого, обводка)
TITLES = ["Курс по работе с ИИ", "Хит сезона: курс по ИИ", "Поём курс по ИИ"]

# строки караоке: ключи слов WORDS
LINES = [["X:0", "X:1", "X:2"], ["X:3", "X:4"], ["X:5", "X:6", "X:7", "X:8"], ["X:9", "X:10"], ["X:11", "X:12", "X:13"],
         ["X:14", "X:15"], ["X:16", "X:17"], ["X:18", "X:19"], ["X:20"], ["X:21"],
         ["O:0", "O:1"], ["O:2", "O:3"], ["O:4", "O:5", "O:6"], ["O:7", "O:8", "O:9"],
         ["P:0", "P:1", "P:2"], ["P:3", "P:4", "P:5"], ["P:6", "P:7", "P:8"], ["P:9", "P:10"], ["P:11"],
         ["N:0", "N:1", "N:2"],
         ["G:0", "G:1"], ["G:2", "G:3", "G:4"], ["G:5", "G:6"], ["G:7", "G:8"],
         ["F:0"], ["F:1", "F:2", "F:3"], ["F:4", "F:5"]]
PRE = 2.2


def wd(key):
    k, i = key.split(":")
    return WORDS[k][int(i)]


class Hooks:
    def __init__(self, a: dict, v: int | None = None):
        self.a = a
        self.v = pick_var(a) if v is None else v
        self.music = MUSIC_DIR / f"{BEATS[self.v % 3]}.mp3"
        self.music_db = -17
        self.fill, self.stroke = FILLS[(self.v // 3) % 3]
        self.ball = ["ball", "gem"][(self.v // 9) % 2]
        self.title = TITLES[(self.v // 18) % 3]
        self.P = None

    def plan_kw(self):
        return dict(scale=0.76, top=490, hold=1.4)

    def pre_s(self, P):
        return PRE

    def post_s(self, P):
        return 1.6

    # ---------- подготовка ----------
    def _region(self, t, P):
        """(y текущей строки, y следующей) по тому, что в кадре."""
        if t < 11.75 or t >= P.t_out + 0.1:
            return 1150, 1268
        if 14.88 <= t < 20.6:
            return 690, 800
        return 330, 435

    def _prep(self, P):
        if self.P is P:
            return
        self.P = P
        self.lines = []
        for keys in LINES:
            words = [(wd(k)[0], base_t(wd(k)[1], P), base_t(wd(k)[2], P)) for k in keys]
            self.lines.append(dict(words=words, t0=words[0][1], t1=words[-1][2]))
        for i, ln in enumerate(self.lines):
            ln["show"] = ln["t0"] - 0.45
            ln["hide"] = (self.lines[i + 1]["t0"] - 0.08) if i + 1 < len(self.lines) else P.t_end + 3
            ln["hide"] = min(ln["hide"], ln["t1"] + 0.6) if i + 1 < len(self.lines) else ln["hide"]
            for size, key, stroke, fn in ((72, "big", 7, "display-heavy"), (54, "small", 5, "display-bold")):
                while True:
                    f = font(fn, size)
                    tw = text_w(" ".join(w for w, _, _ in ln["words"]), f)
                    if tw + 2 * stroke <= 800:
                        break
                    size -= 3
                sp = text_w(" ", f)
                x = 540 - tw / 2
                items = []
                for w, a, b in ln["words"]:
                    un = word_sprite(w, size, fill=WHT, fname=fn, stroke=stroke, stroke_fill=BLK)
                    su = word_sprite(w, size, fill=self.fill, fname=fn, stroke=stroke, stroke_fill=self.stroke)
                    ww = text_w(w, f)
                    items.append(dict(un=to_t(un), su=to_t(su), cx=x + ww / 2 + 0, w=ww, a=a, b=b, h=un.height))
                    x += ww + sp
                ln[key] = items
        self.ball_spr = to_t(self._ball_img())
        self.break_t = (21.2, P.t_find - 0.25)
        self.break_spr = to_t(word_sprite("— проигрыш —", 60, fill=WHT, fname="display-bold", stroke=5, stroke_fill=BLK))
        self.dot = to_t(self._dot_img())

    def _ball_img(self):
        r = 26
        img = Image.new("RGBA", (2 * r + 20, 2 * r + 20), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        c = 10 + r
        if self.ball == "ball":
            d.ellipse([c - r, c - r, c + r, c + r], fill=RED + (255,), outline=WHT + (255,), width=5)
            d.ellipse([c - r * 0.5, c - r * 0.62, c - r * 0.05, c - r * 0.2], fill=(255, 255, 255, 170))
        else:
            pts = [(c, c - r - 4), (c + r, c), (c, c + r + 4), (c - r, c)]
            d.polygon(pts, fill=YEL + (255,), outline=BLK + (255,))
            d.line(pts + [pts[0]], fill=BLK + (255,), width=4)
        return img

    def _dot_img(self):
        img = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse([6, 6, 54, 54], fill=self.fill + (255,), outline=BLK + (255,), width=5)
        return img

    # ---------- кадр ----------
    def _line(self, fr, ln, y, big: bool, t, alpha=1.0):
        items = ln["big" if big else "small"]
        for it in items:
            fr = blend_c(fr, it["un"], it["cx"], y, 1.0, alpha)
            if big and t > it["a"]:
                p = min(1.0, (t - it["a"]) / max(0.12, it["b"] - it["a"]))
                spr = it["su"]
                full_w = spr.shape[1]
                cut = int(30 + (full_w - 60) * p) if p < 1 else full_w
                if cut > 2:
                    x0 = int(round(it["cx"] - full_w / 2))
                    fr = blend(fr, spr[:, :cut], x0, int(round(y - spr.shape[0] / 2)), alpha)
        return fr

    def _ball(self, fr, ln, y, t):
        items = ln["big"]
        pts = [(it["cx"], it["a"]) for it in items]
        top_y = y - items[0]["h"] / 2 + 10
        # до первого слова мяч прилетает слева
        prev = (pts[0][0] - 160, pts[0][1] - 0.35)
        seq = [prev] + pts + [(pts[-1][0] + 60, pts[-1][1] + 0.5)]
        for (x0, t0), (x1, t1) in zip(seq, seq[1:]):
            if t0 <= t < t1:
                p = (t - t0) / (t1 - t0)
                x = x0 + (x1 - x0) * p
                hop = min(110.0, 40 + (t1 - t0) * 120)
                yy = top_y - 20 - hop * 4 * p * (1 - p)
                sq = 1.0 if p > 0.12 else 0.86 + p
                return blend_c(fr, self.ball_spr, x, yy, sq)
        return fr

    def overlay(self, t, fr, P):
        self._prep(P)
        y_cur, y_next = self._region(t, P)
        if self.break_t[0] <= t < self.break_t[1]:
            a = min(1.0, (t - self.break_t[0]) / 0.25)
            fr = blend_c(fr, self.break_spr, 540, y_cur, 1.0, a)
            # три точки гаснут к началу следующей строки
            n_left = 3 - int((t - self.break_t[0]) / ((self.break_t[1] + 0.1 - self.break_t[0]) / 3))
            for i in range(max(0, n_left)):
                fr = blend_c(fr, self.dot, 470 + 70 * i, y_next, 0.7)
        for i, ln in enumerate(self.lines):
            if not (ln["show"] <= t < ln["hide"]):
                continue
            a = min(1.0, (t - ln["show"]) / 0.15) * min(1.0, (ln["hide"] - t) / 0.1)
            k_in = ease_out((t - ln["show"]) / 0.2)
            fr = self._line(fr, ln, y_cur + 30 * (1 - k_in), True, t, a)
            fr = self._ball(fr, ln, y_cur, t)
            if i + 1 < len(self.lines):
                nx = self.lines[i + 1]
                same = self._region(nx["t0"], P) == (y_cur, y_next)
                if same:
                    fr = self._line(fr, nx, y_next, False, t, 0.72 * a)
        return fr

    def extra_sfx(self, P):
        self._prep(P)
        ev = [(0.05, "riser"), (PRE - 0.05, "boom")]
        ev += [(P.off + P.t_end + 0.1, "ding")]
        return ev

    # ---------- заставка и финал ----------
    def _card_bg(self):
        y = np.linspace(0, 1, H)[:, None, None]
        top = np.array([28, 10, 40], np.float32)
        bot = np.array([140, 22, 10], np.float32)
        img = (top * (1 - y) + bot * y) * np.ones((1, W, 1), np.float32)
        # сцена: полосы прожекторов
        xs = np.arange(W)[None, :, None]
        for cx, wdt in ((220, 140), (540, 180), (860, 140)):
            beam = np.exp(-((xs - cx) / wdt) ** 2) * (1 - y) * 38
            img = img + beam
        return torch.from_numpy(np.clip(img, 0, 255).astype(np.uint8)).to(DEV).half()

    def pre_frames(self, P):
        self._prep(P)
        bg = self._card_bg()
        tag = to_t(word_sprite("КАРАОКЕ", 64, fill=WHT, box=RED, fname="display-heavy", pad_x=30, pad_y=6, radius=40))
        size = 104
        while text_w(self.title, font("display-heavy", size)) > 790:
            size -= 4
        ttl = to_t(word_sprite(self.title, size, fill=self.fill, fname="display-heavy", stroke=7, stroke_fill=BLK))
        sub = to_t(word_sprite("исполняет Егор Свирский", 54, fill=WHT, fname="display-medium"))
        n = int(round(PRE * FPS))
        for i in range(n):
            t = i / FPS
            fr = bg.clone()
            fr = blend_c(fr, tag, 540, 640, 0.6 + 0.4 * ease_out_back(t / 0.3), min(1, t / 0.15))
            fr = blend_c(fr, ttl, 540, 820 + 40 * (1 - ease_out((t - 0.15) / 0.35)), 1.0, min(1, max(0, (t - 0.15) / 0.2)))
            fr = blend_c(fr, sub, 540, 960, 1.0, min(1, max(0, (t - 0.4) / 0.25)))
            # отсчёт: 4 точки гаснут по одной
            left = 4 - int(max(0.0, t - 0.6) / ((PRE - 0.6) / 4))
            for k in range(4):
                if k < left:
                    fr = blend_c(fr, self.dot, 435 + 70 * k, 1140, 0.8)
            # мяч прыгает по точкам
            yield fr.clamp(0, 255).byte().cpu().numpy()

    def post_frames(self, P):
        bg = self._card_bg()
        a = to_t(word_sprite("Вы спели", 96, fill=WHT, fname="display-heavy", stroke=7, stroke_fill=BLK))
        b = to_t(word_sprite("курс по ИИ!", 112, fill=self.fill, fname="display-heavy", stroke=8, stroke_fill=BLK))
        c = to_t(word_sprite("ya.ru", 150, fill=WHT, box=RED, fname="display-heavy", pad_x=40, pad_y=4, radius=50))
        n = int(round(1.6 * FPS))
        for i in range(n):
            t = i / FPS
            fr = bg.clone()
            fr = blend_c(fr, a, 540, 700, 1.0, min(1, t / 0.15))
            fr = blend_c(fr, b, 540, 830, 0.5 + 0.5 * ease_out_back((t - 0.1) / 0.3), min(1, max(0, (t - 0.1) / 0.12)))
            fr = blend_c(fr, c, 540, 1050, 0.5 + 0.5 * ease_out_back((t - 0.35) / 0.3), min(1, max(0, (t - 0.35) / 0.12)))
            yield fr.clamp(0, 255).byte().cpu().numpy()
