"""ES YA, концепция 19 «Знакомо?»: 2.4 с бытовой проблемы графикой (тетрадь в клетку, «7 × 8 = ?», красные неверные
попытки) → «Знакомо?» → Егор с этим самым вопросом. Поверх набора/ответа — плашка «Знакомо? → Готово».
Переменные: ситуация (SCENES: подпись, пример, попытки), цвет плашки, музыка, вопрос.
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe es_ya_core.py output/_work/es_ya/tests/ans_relatable.json 0 \
      output/_work/es_ya/tests/19_relatable.mp4 --concept relatable
"""
from __future__ import annotations

import math

import torch

from es_ya_w2_gfx import (BLK, H, MUSIC, RED, W, WHT, YEL, DEV, back, e_in, e_io, e_out, font, pill, seg, spr, stamp, text_img,
                          vgrad, zoom)

SCENE = dict(cap=["Ребёнок учит таблицу умножения,", "а вы не помните, сколько 7 × 8"],
             big="7 × 8 = ?", small="6 × 9 = ?", tries=["54?", "58?", "63?"],
             tag_q="спросим у Поиска", tag_a="есть план, как помочь")
INK = (31, 42, 68)


class Hooks:
    music = MUSIC / "funk_503900.mp3"
    music_db = -22

    def __init__(self, a, **kw):
        self.a, self._kw, self._ok = a, kw, False  # видеокарта — только внутри gpu_slot

    def _ensure(self):
        if not self._ok:
            self._ok = True
            self._build(**self._kw)

    def _build(self):
        S = SCENE
        # тетрадь в клетку
        pg = vgrad((246, 244, 236), (236, 233, 223))
        y = torch.arange(H, device=DEV)[:, None]; x = torch.arange(W, device=DEV)[None]
        grid = ((y % 46) == 0) | ((x % 46) == 0)
        pg = torch.where(grid[..., None], pg * 0.86 + torch.tensor([60, 90, 140], device=DEV).half() * 0.14, pg)
        pg[:, 118:122] = torch.tensor([232, 92, 80], device=DEV).half()  # поля
        self.page = pg.contiguous()
        self.cap = spr(text_img(S["cap"], font("text-medium", 48), fill=INK, shadow=0))
        self.big = spr(text_img(S["big"], font("display-heavy", 170), fill=INK, shadow=0))
        self.small = spr(text_img(S["small"], font("display-bold", 104), fill=INK + (150,), shadow=0))
        self.tries = []
        for s in S["tries"]:
            im = text_img(s, font("display-bold", 92), fill=RED, shadow=0)
            from PIL import ImageDraw
            d = ImageDraw.Draw(im)
            w, h = im.size
            d.line((22, h * 0.58, w - 22, h * 0.48), fill=RED + (255,), width=9)  # зачёркнуто
            self.tries.append(spr(im))
        self.q = spr(text_img("?", font("display-heavy", 220), fill=RED, shadow=0))
        slab = pill("Знакомо?", font("display-heavy", 150), RED, WHT, padx=46, pady=20, r=26)
        self.slab = spr(slab)
        self.tag_q = [spr(pill("ЗНАКОМО?", font("display-heavy", 40), RED, WHT)),
                      spr(text_img(S["tag_q"], font("text-medium", 42), fill=WHT, shadow=0.6, pad=16))]
        self.tag_a = [spr(pill("ГОТОВО", font("display-heavy", 40), YEL, BLK)),
                      spr(text_img(S["tag_a"], font("text-medium", 42), fill=WHT, shadow=0.6, pad=16))]

    def plan_kw(self):
        self._ensure()
        return dict(scale=0.86, top=330)

    def pre_s(self, P):
        return 2.4

    def pre_frames(self, P):
        self._ensure()
        n = int(round(self.pre_s(P) * 30))
        for f in range(n):
            t = f / 30
            fr = self.page.clone()
            k = e_out(seg(t, 0, 0.35))
            stamp(fr, self.cap, 540, 330 - 30 * (1 - e_out(seg(t, 0.3, 0.6))), alpha=e_out(seg(t, 0.3, 0.6)))
            stamp(fr, self.big, 540, 720, sx=0.6 + 0.4 * back(seg(t, 0.05, 0.4)), alpha=k)
            stamp(fr, self.small, 500, 1150, alpha=e_out(seg(t, 0.2, 0.5)))
            for i, (sp, (cx, cy, ang)) in enumerate(zip(self.tries, [(300, 930, -9), (560, 960, 6), (800, 925, -4)])):
                a = seg(t, 0.55 + 0.2 * i, 0.72 + 0.2 * i)
                stamp(fr, sp, cx, cy, sx=1.6 - 0.6 * e_out(a), ang=ang, alpha=e_out(a))
            stamp(fr, self.q, 840, 1330, sx=back(seg(t, 1.1, 1.35)), ang=8 * math.sin(t * 9), alpha=e_out(seg(t, 1.1, 1.2)))
            # «Знакомо?»: страница темнеет, плашка с ударом
            d = e_io(seg(t, 1.3, 1.5))
            fr = fr * (1 - 0.55 * d)
            ks = seg(t, 1.35, 1.55)
            shake = 14 * math.exp(-(t - 1.55) * 9) * math.sin(t * 70) if t > 1.5 else 0
            stamp(fr, self.slab, 540 + shake, 800, sx=2.1 - 1.1 * e_out(ks), ang=-4, alpha=e_out(ks * 2))
            z = 1.0 + 0.04 * t + 0.35 * e_in(seg(t, 2.15, 2.4))
            fr = zoom(fr, z, 540, 800)
            fr = fr + (255 - fr) * (0.8 * e_in(seg(t, 2.25, 2.4)))
            yield fr

    def _tag(self, fr, parts, a):
        if a <= 0:
            return fr
        w0, w1 = parts[0].shape[2], parts[1].shape[2] - 32
        x = 540 - (w0 + 12 + w1) / 2
        sc = 0.7 + 0.3 * back(a)
        stamp(fr, parts[0], 540 + (x + w0 / 2 - 540) * sc, 262, sx=sc, alpha=min(1, a * 2))
        stamp(fr, parts[1], 540 + (x + w0 + 12 + w1 / 2 - 540) * sc, 262, sx=sc, alpha=min(1, a * 2))
        return fr

    def overlay(self, t, fr, P):
        self._ensure()
        if P.t_type - 0.25 <= t < P.t_ans + 0.3:
            a = seg(t, P.t_type - 0.25, P.t_type + 0.05)
            fr = self._tag(fr, self.tag_q, a)
        elif P.t_ans + 0.3 <= t < P.t_out:
            a = seg(t, P.t_ans + 0.3, P.t_ans + 0.6) * (1 - seg(t, P.t_out - 0.15, P.t_out))
            fr = self._tag(fr, self.tag_a, a)
        return fr

    def extra_sfx(self, P):
        o = P.off
        return [(0.05, "whoosh"), (0.1, "pop"), (0.6, "tick"), (0.8, "tick"), (1.0, "tick"), (1.12, "pop"), (1.33, "boom"),
                (2.12, "whoosh"), (o + P.t_type - 0.25, "pop"), (o + P.t_ans + 0.3, "pop")]
