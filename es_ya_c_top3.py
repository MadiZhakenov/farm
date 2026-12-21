"""Концепция 37 «Топ-3»: «3 вопроса, которые стоит задать перед праздниками», отсчёт 3 → 2 → 1.
Титр (кинетическая типографика) → «3» (удар) → быстрый настоящий ответ → «2» → ответ → «1» (нарастание + удар)
→ основа с Егором (вопрос №1, значок «№1» в углу, заголовок №1 над телефоном) → итоговый список 3-2-1.
Переменные (VAR): подборка (тема топа + 3 вопроса + короткие заголовки), цвет фона, музыка.
Запуск: python es_ya_multi.py top3 output/_work/es_ya/tests/37_top3.mp4
(ans_top3.json: [0] №1 через основу, [1] №3, [2] №2).
"""
from __future__ import annotations

import json

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_core as C
from es_ya_multi import (RED, YEL, WHT, BLK, MUSIC, WORK, Sprite, Quick, e_back, e_out, e_in, flash, gradient, put, quick_states,
                         rrect_img, shake, text_img, zoom, clamp01, font, soft_shadow)

VAR = dict(
    title="*3* вопроса,\nкоторые стоит задать\nперед праздниками",
    heads={3: "Новогоднее настроение\nза один вечер", 2: "Тайный Санта\nв офисе", 1: "Подарок коллеге,\nесли мало знакомы"},
    short={3: "Настроение за вечер", 2: "Тайный Санта", 1: "Подарок коллеге"},
    bg=((252, 63, 29), (176, 34, 14)),
    music="house_618587.mp3",
)
SL, Q_DUR, POST = 0.55, 2.6, 1.8
T3 = 1.7                       # «3»
T2 = T3 + SL + Q_DUR           # «2»
T1 = T2 + SL + Q_DUR           # «1»
PRE = T1 + 0.8


def badge_img(n: int, sz=120) -> Image.Image:
    im = Image.new("RGBA", (sz * 3, sz * 3), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([0, 0, sz * 3 - 1, sz * 3 - 1], fill=YEL + (255,))
    im = im.resize((sz, sz), Image.LANCZOS)
    ImageDraw.Draw(im).text((sz / 2, sz / 2 + 4), str(n), font=font("heavy", int(sz * 0.72)), fill=BLK + (255,), anchor="mm")
    return im


def head_img(n: int, text: str, size=46, bsz=120) -> Image.Image:
    t = text_img(text, "bold", size, align="left", pad=0, shadow=0)
    w = bsz + 26 + t.width
    h = max(bsz, t.height)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    im.alpha_composite(badge_img(n, bsz), (0, (h - bsz) // 2))
    im.alpha_composite(t, (bsz + 26, (h - t.height) // 2))
    return soft_shadow(im, op=0.5, blur=12, dy=5)


class Hooks:
    music_db = -19

    def __init__(self, a):
        self.a = a
        ans = json.loads((WORK / "tests/ans_top3.json").read_text(encoding="utf-8"))
        self.extra = quick_states(ans[1:3])   # №3, №2
        self.music = MUSIC / VAR["music"]
        self._g = None

    def plan_kw(self):
        return dict(scale=0.86, top=350, hold=1.0)

    def pre_s(self, P): return PRE
    def post_s(self, P): return POST

    def g(self):
        if self._g:
            return self._g
        g = {}
        g["bg"] = gradient(*VAR["bg"], glow=[(540, 820, 620, (255, 120, 70), 0.35)])
        lines = VAR["title"].split("\n")
        g["t"] = [Sprite(text_img(lines[0], "heavy", 150)), Sprite(text_img(lines[1], "bold", 70)), Sprite(text_img(lines[2], "heavy", 98))]
        g["bar"] = Sprite(rrect_img(760, 16, 8, YEL + (255,)))
        g["num"] = {n: Sprite(text_img(str(n), "heavy", 700, fill=YEL, shadow=0.6, sblur=26, sdy=16)) for n in (1, 2, 3)}
        g["head"] = {n: Sprite(head_img(n, VAR["heads"][n])) for n in (1, 2, 3)}
        g["row"] = {n: Sprite(head_img(n, VAR["short"][n], size=50, bsz=96)) for n in (1, 2, 3)}
        g["main"] = Sprite(text_img("главный", "heavy", 84))
        ch = rrect_img(150, 90, 24, YEL + (255,))
        ImageDraw.Draw(ch).text((75, 49), "№1", font=font("heavy", 54), fill=BLK + (255,), anchor="mm")
        g["chip"] = Sprite(soft_shadow(ch, op=0.4, blur=10, dy=4))
        g["save"] = Sprite(text_img("Сохрани на праздники", "bold", 60))
        g["ya"] = Sprite(text_img("ya.ru", "heavy", 96))
        self._g = g
        return g

    def slam(self, fr, n, lt, f, sub=None):
        g = self.g()
        k = lt / 0.18
        s = 2.3 - 1.3 * e_out(k)
        out = e_in((lt - (SL - 0.18)) / 0.18)
        put(fr, g["num"][n], 540, 860, alpha=clamp01(k * 2) * (1 - out), scale=s * (1 - 0.5 * out))
        if sub is not None and lt > 0.2:
            put(fr, sub, 540, 1330, alpha=clamp01((lt - 0.2) / 0.12) * (1 - out))
        if 0.17 < lt < 0.36:
            a = int(16 * (1 - (lt - 0.17) / 0.19))
            fr = shake(fr, a if f % 2 else -a, (a // 2) if f % 3 else -(a // 2))
        return fr

    # ---------- титр и №3, №2, «1» ----------
    def pre_frames(self, P):
        g = self.g()
        dev = C.Device()
        qs = {3: Quick(self.extra[0], dev, scale=0.72, top=500, dur=Q_DUR), 2: Quick(self.extra[1], dev, scale=0.72, top=500, dur=Q_DUR)}
        for f in range(int(round(PRE * C.FPS))):
            t = f / C.FPS
            fr = g["bg"].clone()
            if t < T3:
                out = e_in((t - (T3 - 0.22)) / 0.22)
                for i, (cy, side) in enumerate(((760, -1), (905, 1), (1030, -1))):
                    k = (t - 0.05 - 0.16 * i) / 0.32
                    put(fr, g["t"][i], 540 + side * 700 * (1 - e_out(k)) - side * 900 * out, cy, alpha=clamp01(k * 3))
                k = (t - 0.6) / 0.35
                rgb, a = g["bar"].rgb, g["bar"].a
                w = int(g["bar"].w * e_out(k))
                if w > 0:
                    aa = a[:, :w] * (1 - out)
                    y0, x0 = 1098 - 8, 160 - int(900 * out)
                    if x0 >= 0:
                        fr[y0:y0 + 16, x0:x0 + w] = fr[y0:y0 + 16, x0:x0 + w] * (1 - aa) + rgb[:, :w] * aa
            for n, ts in ((3, T3), (2, T2)):
                lt = t - ts
                if 0 <= lt < SL:
                    fr = self.slam(fr, n, lt, f)
                elif SL <= lt < SL + Q_DUR:
                    qt = lt - SL
                    k = qt / 0.25
                    put(fr, g["head"][n], 540, 330, alpha=clamp01(k * 3) * clamp01((Q_DUR - qt) / 0.12), scale=0.8 + 0.2 * e_back(k))
                    fr = qs[n].paste(fr, qt)
                    if qt > Q_DUR - 0.05:
                        dev.cache.clear()
            lt = t - T1
            if lt >= 0:
                fr = self.slam(fr, 1, min(lt, 0.4), f, sub=g["main"])
                if lt > 0.55:
                    fr = flash(zoom(fr, 1 + 0.3 * e_in((lt - 0.55) / 0.25)), e_in((lt - 0.55) / 0.25) * 0.85)
            yield fr
        dev.cache.clear(); torch.cuda.empty_cache()

    # ---------- №1: поверх основы ----------
    def overlay(self, t, fr, P):
        g = self.g()
        if t < 0.12:
            fr = flash(fr, 0.85 * (1 - t / 0.12))

        def win(a, b, fi=0.25, fo=0.2):
            return clamp01((t - a) / fi) * clamp01((b - t) / fo)
        band = max(win(11.8, 14.88), win(20.7, P.t_out))
        k = (t - 0.25) / 0.25
        put(fr, g["chip"], 0, 252, alpha=clamp01(k * 2) * (1 - band), scale=0.8 + 0.2 * e_back(k), left=140)
        if band > 0:
            put(fr, g["head"][1], 540, 270, alpha=band)
        return fr

    # ---------- итог 3-2-1 ----------
    def post_frames(self, P):
        g = self.g()
        for f in range(int(round(POST * C.FPS))):
            t = f / C.FPS
            fr = g["bg"].clone()
            k = t / 0.3
            put(fr, g["save"], 540, 560 + 30 * (1 - e_out(k)), alpha=e_out(k))
            for i, n in enumerate((3, 2, 1)):
                k = (t - 0.15 - 0.12 * i) / 0.3
                put(fr, g["row"][n], 540 + 600 * (1 - e_out(k)), 760 + 165 * i, alpha=clamp01(k * 3))
            k = (t - 0.6) / 0.3
            put(fr, g["ya"], 540, 1340, alpha=clamp01(k * 3), scale=0.7 + 0.3 * e_back(k))
            if t < 0.1:
                fr = flash(fr, 0.8 * (1 - t / 0.1))
            yield fr

    # ---------- звук ----------
    def extra_sfx(self, P):
        ev = [(0.05 + 0.16 * i, "whoosh") for i in range(3)] + [(0.6, "pop")]
        for n, ts, i in ((3, T3, 0), (2, T2, 1)):
            ev += [(ts - 0.15, "whoosh"), (ts + 0.15, "boom")]
            q = Quick(self.extra[i], None, dur=Q_DUR)
            ev += [(ts + SL, "pop")] + q.sfx(ts + SL)
        ev += [(T1 - 1.4, "riser"), (T1 + 0.15, "boom"), (T1 + 0.2, "ding"), (T1 + 0.55, "whoosh")]
        ev += [(P.off + 0.25, "pop")]
        t0 = P.off + P.t_end
        ev += [(t0, "whoosh")] + [(t0 + 0.15 + 0.12 * i, "pop") for i in range(3)] + [(t0 + 0.6, "ding")]
        return ev
