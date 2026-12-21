"""Концепция 21 «Час до Нового года»: часы 23:00, три паники (нет подарка / салата / тоста) → три настоящих ответа.
Хук (часы + три красные паники) → основа с Егором (вопрос-паника №1, часы в углу, плашка паники над телефоном → «есть»)
→ паники №2 и №3 быстрыми настоящими ответами под бегущие минуты → 00:00, салют, «С Новым годом!».
Переменные (VAR): набор паник и вопросов, время старта часов, музыка.
Запуск: es_ya_core.py output/_work/es_ya/tests/ans_newyear.json 0 output/_work/es_ya/tests/21_newyear.mp4 --concept newyear
(в ans_newyear.json: [0] главный вопрос через основу, [1:] — быстрые ответы по порядку паник 2, 3).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch

import es_ya_core as C
from es_ya_multi import (RED, YEL, WHT, BLK, MUSIC, WORK, Sprite, Quick, Fireworks, add_white, dots_tex, e_back, e_out, e_in,
                         firework, flash, gradient, icon_img, pill_img, put, quick_states, rrect_img, shake, text_img, tock, zoom,
                         clamp01)

VAR = dict(
    panics=[("Подарка нет", "Подарок есть"), ("Салата нет", "Салат есть"), ("Тоста нет", "Тост есть")],
    short=["Подарок", "Салат", "Тост"],
    start_min=5,            # 23:05 в начале основы
    music="funk_503900.mp3",
)
PRE, Q_DUR, FIN = 3.4, 2.6, 1.75


class Hooks:
    music_db = -19

    def __init__(self, a):
        self.a = a
        ans = json.loads((WORK / "tests/ans_newyear.json").read_text(encoding="utf-8"))
        self.extra = quick_states(ans[1:3])
        self.music = MUSIC / VAR["music"]
        self.rnd = np.random.default_rng(21)
        self._g = None

    # ---------- графика (один раз) ----------
    def g(self):
        if self._g:
            return self._g
        g = {}
        g["base"] = gradient((8, 9, 14), (26, 10, 9), glow=[(540, 2100, 700, RED, 0.45), (900, 150, 420, YEL, 0.10), (120, 700, 380, RED, 0.12)])
        g["snow1"], g["snow2"] = dots_tex(260, 1.2, 2.6, 1, 1.2), dots_tex(55, 3, 6, 2, 3)
        g["date"] = Sprite(text_img("31 декабря", "medium", 56, fill=YEL))
        g["left"] = Sprite(text_img("До Нового года — *1 час*", "bold", 62))
        g["calm"] = Sprite(text_img("Без паники.", "heavy", 84, fill=YEL))
        g["pan"] = [Sprite(pill_img(p[0], "bold", 58, bg=RED + (255,), icon="cross", icon_bg=WHT, icon_fg=RED, h=112, padx=40)) for p in VAR["panics"]]
        g["pan_s"] = [Sprite(pill_img(p[0], "bold", 44, bg=RED + (255,), icon="cross", icon_bg=WHT, icon_fg=RED, h=84)) for p in VAR["panics"]]
        g["ok_s"] = [Sprite(pill_img(p[1], "bold", 44, bg=YEL + (255,), fg=BLK, icon="check", icon_bg=BLK, icon_fg=YEL, h=84)) for p in VAR["panics"]]
        g["ok_row"] = Sprite(self._row())
        g["hny"] = Sprite(text_img("С Новым\nгодом!", "heavy", 132, lh=1.0))
        self._clk = {}
        self._g = g
        return g

    def _row(self):
        ims = [pill_img(s, "bold", 40, bg=YEL + (255,), fg=BLK, icon="check", icon_bg=BLK, icon_fg=YEL, h=76) for s in VAR["short"]]
        from PIL import Image
        w = sum(i.width for i in ims) + 16 * (len(ims) - 1)
        out = Image.new("RGBA", (w, ims[0].height), (0, 0, 0, 0)); x = 0
        for i in ims:
            out.alpha_composite(i, (x, 0)); x += i.width + 16
        return out

    def clock(self, mins: int, big=True):
        """Часы «23:MM» (или 00:00) — панель; кэш по строке."""
        s = "00:00" if mins >= 60 else f"23:{mins:02d}"
        key = (s, big)
        if key not in self._clk:
            if big:
                t = text_img(s, "heavy", 230, shadow=0, pad=0)
                p = rrect_img(t.width + 90, 300, 56, (18, 18, 22, 235), outline=(70, 70, 78, 255), width=3)
                p.alpha_composite(t, (45, (300 - t.height) // 2 + 10))
                from es_ya_multi import soft_shadow
                self._clk[key] = Sprite(soft_shadow(p))
            else:
                self._clk[key] = Sprite(pill_img(s, "bold", 46, bg=(0, 0, 0, 165), icon="clock", h=88))
        return self._clk[key]

    def bg(self, t):
        g = self.g()
        fr = g["base"].clone()
        fr = add_white(fr, torch.roll(g["snow1"], int(t * 70) % C.H, 0), 0.5)
        return add_white(fr, torch.roll(g["snow2"], int(t * 150) % C.H, 0), 0.75)

    def plan_kw(self):
        return dict(scale=0.86, top=330, hold=1.0)

    def pre_s(self, P): return PRE
    def post_s(self, P): return 2 * Q_DUR + FIN

    # ---------- хук ----------
    def pre_frames(self, P):
        g = self.g()
        for f in range(int(round(PRE * C.FPS))):
            t = f / C.FPS
            fr = self.bg(t)
            put(fr, g["date"], 540, 470, alpha=e_out(t / 0.3))
            k = t / 0.35
            put(fr, self.clock(0), 540, 690, alpha=clamp01(k * 2), scale=0.6 + 0.4 * e_back(k))
            k = (t - 0.3) / 0.3
            put(fr, g["left"], 540, 905 + 40 * (1 - e_out(k)), alpha=e_out(k))
            for i, t0 in enumerate((0.95, 1.45, 1.95)):
                k = (t - t0) / 0.25
                if k > 0:
                    put(fr, g["pan"][i], 540 + (8 if 0 < k < 0.6 and f % 2 else 0), 1065 + 130 * i, alpha=clamp01(k * 3), scale=0.6 + 0.4 * e_back(k))
            k = (t - 2.55) / 0.25
            put(fr, g["calm"], 540, 1470, alpha=e_out(k), scale=0.8 + 0.2 * e_back(k))
            if t > 3.1:
                k = (t - 3.1) / 0.3
                fr = flash(zoom(fr, 1 + 0.35 * e_in(k)), e_in(k) * 0.85)
            yield fr

    # ---------- поверх основы ----------
    def overlay(self, t, fr, P):
        g = self.g()
        if t < 0.12:
            fr = flash(fr, 0.85 * (1 - t / 0.12))
        mins = VAR["start_min"] + int(t * 1.15)
        # фаза «телефон на весь экран»: 11.75–14.88 и 20.6–t_out
        def win(a, b, fi=0.25, fo=0.2):
            return clamp01((t - a) / fi) * clamp01((b - t) / fo)
        band = max(win(11.8, 14.88), win(20.7, P.t_out))
        k = (t - 0.25) / 0.25
        put(fr, self.clock(mins, big=False), 0, 252, alpha=clamp01(k * 2), scale=0.8 + 0.2 * e_back(k), left=150)
        if band > 0:
            done = t >= P.t_full
            sp = g["ok_s"][0] if done else g["pan_s"][0]
            kk = (t - P.t_full) / 0.25 if done else 1.0
            put(fr, sp, 930 - sp.w / 2, 252, alpha=band, scale=(0.75 + 0.25 * e_back(kk)) if done else 1.0)
        return fr

    # ---------- паники 2, 3 и полночь ----------
    def post_frames(self, P):
        g = self.g()
        dev = C.Device()
        qs = [Quick(st, dev, scale=0.72, top=520, dur=Q_DUR) for st in self.extra]
        fw = Fireworks([(2 * Q_DUR + 0.75, 300, 640, RED), (2 * Q_DUR + 0.98, 800, 520, YEL), (2 * Q_DUR + 1.2, 540, 330, WHT)], seed=3)
        m0 = 50
        for f in range(int(round(self.post_s(P) * C.FPS))):
            t = f / C.FPS
            fr = self.bg(P.t_end + t)
            i = min(1, int(t // Q_DUR))
            lt = t - i * Q_DUR
            if t < 2 * Q_DUR:
                q = qs[i]
                mins = m0 + int(t * 1.55)
                put(fr, self.clock(mins), 540, 300, scale=0.5)
                done = lt >= q.t_full
                sp = g["ok_s"][i + 1] if done else g["pan_s"][i + 1]
                kk = (lt - q.t_full) / 0.25 if done else lt / 0.25
                put(fr, sp, 540, 446, scale=0.7 + 0.3 * e_back(kk), alpha=clamp01(kk * 3))
                fr = q.paste(fr, lt)
                if t < 0.1:
                    fr = flash(fr, 0.8 * (1 - t / 0.1))
                if lt > Q_DUR - 0.05 and i == 0:
                    dev.cache.clear()
            else:
                ft = t - 2 * Q_DUR
                if ft < 0.02:
                    dev.cache.clear(); torch.cuda.empty_cache()
                k = e_out(ft / 0.35)
                mins = 59 if ft < 0.75 else 60
                put(fr, self.clock(mins), 540, 300 + (760 - 300) * k, scale=0.5 + 0.55 * k)
                fw.step(ft + 2 * Q_DUR)
                fr = fw.draw(fr)
                if ft >= 0.75:
                    kk = (ft - 0.85) / 0.3
                    put(fr, g["hny"], 540, 1150, alpha=clamp01(kk * 3), scale=0.6 + 0.4 * e_back(kk))
                    kk = (ft - 1.05) / 0.25
                    put(fr, g["ok_row"], 540, 1380, alpha=clamp01(kk * 3), scale=0.8 + 0.2 * e_back(kk))
                    fr = flash(fr, 0.9 * clamp01(1 - (ft - 0.75) / 0.15))
                    if ft < 1.0:
                        fr = shake(fr, int(10 * (1 - (ft - 0.75) / 0.25)) * (1 if f % 2 else -1), 0)
            yield fr
        dev.cache.clear(); torch.cuda.empty_cache()

    # ---------- звук ----------
    def extra_sfx(self, P):
        r = self.rnd
        ev = [(i * 0.5, tock(r, 1700 if i % 2 == 0 else 1250)) for i in range(7)]
        ev += [(0.02, "pop"), (0.3, "whoosh")] + [(t0, "pop") for t0 in (0.95, 1.45, 1.95)] + [(t0 + 0.02, "boom") for t0 in (0.95,)]
        ev += [(1.7, "riser"), (2.55, "pop"), (3.1, "whoosh")]
        ev += [(P.off + 0.25, "pop"), (P.off + P.t_full + 0.05, "pop")]
        t0 = P.off + P.t_end
        for i in range(2):
            q = Quick(self.extra[i], None, dur=Q_DUR)
            ev += q.sfx(t0 + i * Q_DUR) + [(t0 + i * Q_DUR + q.t_full + 0.03, "pop")]
        f0 = t0 + 2 * Q_DUR
        ev += [(f0 + 0.05, "whoosh"), (f0 - 0.6, "riser")] + [(f0 + j * 0.15, tock(r, 1900, 0.4)) for j in range(5)]
        ev += [(f0 + 0.75, "boom")] + [(f0 + bt - 0.45, firework(r)) for bt in (0.75, 0.98, 1.2)]
        return ev
