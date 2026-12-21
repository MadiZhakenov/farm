"""Концепция 22 «Один день с ИИ»: таймлайн утро → ночь, четыре настоящих вопроса за день.
08:00 завтрак (быстрый ответ) → 13:00 работа (основа с Егором, таймлайн над телефоном) → 18:00 уроки → 21:00 сказка
(быстрые ответы, небо меняется: утро → вечер → ночь со звёздами) → «Один день — четыре вопроса».
Переменные (VAR): «чей день» (мама / студент / водитель…), 4 слота «время · дело · вопрос», музыка.
Запуск: es_ya_core.py output/_work/es_ya/tests/ans_day.json 0 output/_work/es_ya/tests/22_day.mp4 --concept day
(ans_day.json: [0] вопрос основы (слот 2), [1] слот 1, [2] слот 3, [3] слот 4).
"""
from __future__ import annotations

import json

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_core as C
from es_ya_multi import (RED, YEL, WHT, BLK, MUSIC, WORK, Sprite, Quick, add_white, dots_tex, e_back, e_out, e_in, flash,
                         gradient, icon_img, pill_img, put, quick_states, rrect_img, text_img, tock, zoom, clamp01, font)

VAR = dict(
    who="мамы",
    slots=[("08:00", "Завтрак", "sun"), ("13:00", "Работа", "sun"), ("18:00", "Уроки", "sun"), ("21:00", "Сказка", "moon")],
    heads=["08:00 · Завтрак", "13:00 · Работа", "18:00 · Уроки", "21:00 · Сказка на ночь"],
    music="lofi_568156.mp3",
)
PRE, Q_DUR, END = 4.1, 2.6, 1.0
NX = [215, 415, 615, 815]  # узлы таймлайна (x в кадре)
LINE_Y = 262


class Hooks:
    music_db = -19

    def __init__(self, a):
        self.a = a
        ans = json.loads((WORK / "tests/ans_day.json").read_text(encoding="utf-8"))
        self.extra = quick_states(ans[1:4])
        self.music = MUSIC / VAR["music"]
        self.rnd = np.random.default_rng(22)
        self._g = None

    def plan_kw(self):
        return dict(scale=0.86, top=340, hold=1.0)

    def pre_s(self, P): return PRE
    def post_s(self, P): return 2 * Q_DUR + 0.1 + END + 0.1

    # ---------- графика ----------
    def _timeline(self, lit: bool) -> Image.Image:
        w, h = 800, 128
        im = rrect_img(w, h, 34, (0, 0, 0, 0 if lit else 150))
        d = ImageDraw.Draw(im)
        col = YEL if lit else (120, 120, 126)
        x0 = 140
        d.rounded_rectangle([NX[0] - x0, 60, NX[-1] - x0, 66], 3, fill=col + (255,))
        for i, (tm, lab, _) in enumerate(VAR["slots"]):
            x = NX[i] - x0
            d.ellipse([x - 13, 50, x + 13, 76], fill=col + (255,), outline=(0, 0, 0, 255) if lit else None)
            ft, fl = font("tbold", 30), font("tmedium", 28)
            c2 = (WHT if lit else (165, 165, 170)) + (255,)
            d.text((x, 30), tm, font=ft, fill=c2, anchor="mm")
            d.text((x, 100), lab, font=fl, fill=c2, anchor="mm")
        return im

    def g(self):
        if self._g:
            return self._g
        g = {}
        g["sky"] = [gradient((18, 22, 46), (120, 70, 60)),                      # рассвет
                    gradient((255, 200, 60), (255, 238, 190), glow=[(860, 120, 300, WHT, 0.5)]),   # утро
                    gradient((252, 63, 29), (70, 16, 10), glow=[(540, 1900, 600, YEL, 0.35)]),       # вечер
                    gradient((5, 6, 14), (18, 22, 44))]                          # ночь
        g["stars"] = dots_tex(170, 1.0, 2.4, 7, 0.8)
        g["tl_dim"], g["tl_lit"] = Sprite(self._timeline(False)), Sprite(self._timeline(True))
        g["mark"] = [Sprite(icon_img("sun", 64, YEL, bg=(30, 30, 34))), Sprite(icon_img("moon", 64, YEL, bg=(30, 30, 34)))]
        g["title"] = Sprite(text_img(f"Один день\n*{VAR['who']}*\nс ИИ", "heavy", 134, lh=1.02))
        g["head"] = [Sprite(pill_img(hd, "bold", 50, bg=(0, 0, 0, 175), icon=s[2], icon_fg=YEL, h=96)) for hd, s in zip(VAR["heads"], VAR["slots"])]
        g["chip"] = Sprite(pill_img(VAR["slots"][1][0], "bold", 46, bg=(0, 0, 0, 165), icon="sun", icon_fg=YEL, h=88))
        g["end"] = Sprite(text_img("Один день —\n*четыре вопроса*", "heavy", 96, lh=1.05))
        g["night"] = Sprite(text_img("Спокойной ночи", "medium", 56))
        g["moon_big"] = Sprite(icon_img("moon", 170, YEL))
        g["ok"] = Sprite(icon_img("check", 34, BLK, bg=YEL))
        self._g = g
        return g

    def sky(self, x: float, t: float):
        """x: 0 рассвет, 1 утро, 2 вечер, 3 ночь (дробные — плавный переход)."""
        g = self.g()
        i = min(2, int(x)); k = x - i
        fr = g["sky"][i] * (1 - k) + g["sky"][i + 1] * k
        if x > 2:
            st = g["stars"] * (0.75 + 0.25 * np.sin(t * 3.0))
            fr = add_white(fr, st, clamp01(x - 2))
        return fr.half()

    def timeline(self, fr, prog: float, alpha=1.0, done=0, mark=0):
        """prog — позиция в узлах (0..3), лит-часть по x, значок солнца/луны на позиции, галочки на пройденных узлах."""
        g = self.g()
        put(fr, g["tl_dim"], 540, LINE_Y, alpha=alpha)
        px = NX[0] + (NX[-1] - NX[0]) * prog / 3
        rgb, a = g["tl_lit"].rgb, g["tl_lit"].a
        w = int(min(g["tl_lit"].w, px - 140 + 14))
        if w > 0:
            y0 = LINE_Y - g["tl_lit"].h // 2
            aa = a[:, :w] * alpha
            fr[y0:y0 + g["tl_lit"].h, 140:140 + w] = fr[y0:y0 + g["tl_lit"].h, 140:140 + w] * (1 - aa) + rgb[:, :w] * aa
        for i in range(done):
            put(fr, g["ok"], NX[i], LINE_Y + 1, alpha=alpha)
        put(fr, g["mark"][mark], px, LINE_Y + 1, alpha=alpha)
        return fr

    # ---------- утро ----------
    def pre_frames(self, P):
        g = self.g()
        dev = C.Device()
        q = Quick(self.extra[0], dev, scale=0.72, top=520, dur=Q_DUR)
        for f in range(int(round(PRE * C.FPS))):
            t = f / C.FPS
            fr = self.sky(e_out(t / 1.3), t)
            prog = 0.0 if t < 3.8 else e_out((t - 3.8) / 0.3)
            self.timeline(fr, prog * 1.0 if t >= 3.8 else 0.0, alpha=e_out((t - 0.25) / 0.3), done=1 if t > 1.45 + q.t_full else 0)
            if t < 1.6:
                k = (t - 0.05) / 0.35
                out = e_in((t - 1.3) / 0.3)
                put(fr, g["title"], 540, 940 - 500 * out, alpha=clamp01(k * 3) * (1 - out), scale=0.7 + 0.3 * e_back(k))
            if t > 1.35:
                k = (t - 1.35) / 0.25
                put(fr, g["head"][0], 540, 420, alpha=clamp01(k * 3) * clamp01((PRE - t) / 0.15), scale=0.75 + 0.25 * e_back(k))
            if 1.45 <= t < 1.45 + Q_DUR:
                fr = q.paste(fr, t - 1.45)
            if t > PRE - 0.2:
                fr = flash(fr, e_in((t - PRE + 0.2) / 0.2) * 0.85)
            yield fr
        dev.cache.clear(); torch.cuda.empty_cache()

    # ---------- полдень: поверх основы ----------
    def overlay(self, t, fr, P):
        g = self.g()
        if t < 0.12:
            fr = flash(fr, 0.85 * (1 - t / 0.12))

        def win(a, b, fi=0.25, fo=0.2):
            return clamp01((t - a) / fi) * clamp01((b - t) / fo)
        band = max(win(11.8, 14.88), win(20.7, P.t_out))
        k = (t - 0.25) / 0.25
        put(fr, g["chip"], 0, 252, alpha=clamp01(k * 2) * (1 - band), scale=0.8 + 0.2 * e_back(k), left=150)
        if band > 0:
            self.timeline(fr, 1.0, alpha=band, done=2 if t >= P.t_full else 1)
        return fr

    # ---------- вечер и ночь ----------
    def post_frames(self, P):
        g = self.g()
        dev = C.Device()
        qs = [Quick(st, dev, scale=0.72, top=520, dur=Q_DUR) for st in self.extra[1:3]]
        n = int(round(self.post_s(P) * C.FPS))
        for f in range(n):
            t = f / C.FPS
            seg = 0 if t < 0.1 + Q_DUR else (1 if t < 0.1 + 2 * Q_DUR else 2)
            if seg < 2:
                t0 = 0.1 + seg * Q_DUR
                lt = t - t0
                x = 1 + e_out((t if seg == 0 else lt + 0.05) / 0.45) * (1 if seg == 0 else 0) + (1 + e_out((lt + 0.05) / 0.45) if seg == 1 else 0)
                x = 2 * e_out(t / 0.45) if seg == 0 else 2 + e_out((lt + 0.05) / 0.45)
                x = max(1.0, x) if seg == 0 else x
                fr = self.sky(x, t)
                prog = 1 + e_out(t / 0.4) if seg == 0 else 2 + e_out((lt + 0.1) / 0.4)
                self.timeline(fr, prog, done=2 + seg + (1 if lt >= qs[seg].t_full else 0), mark=1 if seg == 1 else 0)
                k = (lt + 0.05) / 0.25
                put(fr, g["head"][2 + seg], 540, 420, alpha=clamp01(k * 3) * clamp01((Q_DUR - lt) / 0.12), scale=0.75 + 0.25 * e_back(k))
                if lt >= 0:
                    fr = qs[seg].paste(fr, lt)
                if lt > Q_DUR - 0.05:
                    dev.cache.clear()
            else:
                et = t - 0.1 - 2 * Q_DUR
                fr = self.sky(3, t)
                self.timeline(fr, 3, done=4, mark=1)
                k = et / 0.3
                put(fr, g["moon_big"], 540, 640, alpha=clamp01(k * 2), scale=0.7 + 0.3 * e_back(k))
                k = (et - 0.1) / 0.3
                put(fr, g["end"], 540, 930, alpha=clamp01(k * 3), scale=0.75 + 0.25 * e_back(k))
                k = (et - 0.3) / 0.3
                put(fr, g["night"], 540, 1130 + 30 * (1 - e_out(k)), alpha=e_out(k))
            if t < 0.1:
                fr = flash(fr, 0.8 * (1 - t / 0.1))
            yield fr
        dev.cache.clear(); torch.cuda.empty_cache()

    # ---------- звук ----------
    def extra_sfx(self, P):
        ev = [(0.05, "whoosh")] + [(0.05 + 0.12 * i, "pop") for i in range(3)] + [(0.3, "riser")]
        q = Quick(self.extra[0], None, dur=Q_DUR)
        ev += [(1.3, "whoosh"), (1.37, "pop")] + q.sfx(1.45) + [(1.45 + q.t_full + 0.05, "pop"), (3.8, "whoosh")]
        ev += [(P.off + 0.25, "pop"), (P.off + P.t_full + 0.05, "pop")]
        t0 = P.off + P.t_end
        ev += [(t0 + 0.02, "whoosh")]
        for i in range(2):
            q = Quick(self.extra[1 + i], None, dur=Q_DUR)
            s = t0 + 0.1 + i * Q_DUR
            ev += q.sfx(s) + [(s + 0.02, "pop"), (s + q.t_full + 0.05, "pop")]
        e0 = t0 + 0.1 + 2 * Q_DUR
        ev += [(e0, "whoosh"), (e0 + 0.1, "pop"), (e0 + 0.3, "ding")]
        return ev
