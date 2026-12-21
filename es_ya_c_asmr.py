"""#17 ASMR: тёплая мягкая картинка, медленное «дыхание» камеры, шёпот-субтитры строчными, тихий звук (мягкие касания,
воздух, тихие тона). Музыки нет. Переменные: вопрос (сон/чай/вечер/выходные), текст интро, цвет тёплой коррекции, тон пэда."""
from __future__ import annotations

import numpy as np
import torch
import torch.nn.functional as F

import es_ya_core as C
from es_ya_core import DEV, FPS, H, W, SR
from es_ya_kit_17_18_45 import bandpass, blend, ease_io, font, lowpass, pan, st2, text_img, to_t, vignette
from es_ya_phone import typing_plan

SUB_Y_EGOR, SUB_Y_TOP, SUB_Y_MID = 1190, 212, 790  # плашка исходника «ЕГОР СВИРСКИЙ» — y 1410–1590, 0–2.8 с


class Hooks:
    music = None
    music_db = -60

    def __init__(self, a):
        self.a = a
        self.vig = vignette(0.38)
        self.warm = torch.tensor([1.05, 1.0, 0.9], device=DEV, dtype=torch.half)
        f = font("4_text-regular", 40)
        self.subs_raw = None
        self.f = f
        self.cache = {}

    def plan_kw(self):
        return dict(scale=0.88, top=300, hold=1.8)

    # ---------- субтитры-шёпот ----------
    def subs(self, P):
        if self.subs_raw is None:
            self.subs_raw = [
                (0.25, 3.55, "ребята… для тех, кто думает,\nчто ИИ — это сложно…"),
                (3.65, 8.9, "мы вместе с Яндекс Поиском подготовили\nкурс по работе с искусственным интеллектом…"),
                (9.6, 10.9, "погнали…"),
                (11.05, 13.7, "берём телефон… открываем я.ру…"),
                (13.75, 16.2, "попадаем на главную страницу Яндекс Поиска…"),
                (16.35, 20.55, "теперь в поисковой строке пишем вопрос…\nна который хотим получить ответ… например…"),
                (P.t_type + 0.1, P.t_find - 0.05, "[ мягкие касания клавиш ]"),
                (P.t_find, P.t_find + 2.1, "нажимаем кнопку «Найти»…"),
                (P.t_ans, P.t_ans + 3.75, "всё… нейросеть выдаёт готовый ответ\nпрямо под поисковой строкой…"),
                (P.t_out + 0.1, P.t_end, "поздравляю…\nтеперь вы умеете пользоваться ИИ…"),
            ]
        return self.subs_raw

    def sub_img(self, text):
        if text not in self.cache:
            self.cache[text] = to_t(text_img(text, self.f, fill=(255, 250, 242), track=1, gap=1.3, shadow=0.7)[0])
        return self.cache[text]

    def sub_y(self, t0, P, h):
        if t0 < 11.75 or t0 >= P.t_out:
            return SUB_Y_EGOR + 110 - h          # низ блока ~1540 − поля
        if 14.88 <= t0 < 20.6:
            return SUB_Y_MID - h // 2
        return SUB_Y_TOP - 24 if h < 130 else SUB_Y_TOP - 30

    # ---------- интро ----------
    def pre_s(self, P):
        return 1.8

    def pre_frames(self, P):
        rd = C.Reader(0.0, 0.2)
        src = rd.at(0.0).half(); rd.close()
        bg = C.blur(src, 6) * 0.42 * self.warm * self.vig
        t1 = to_t(text_img("A S M R", font("4_display-medium", 104), fill=(255, 246, 232), track=6, shadow=0.6)[0])
        t2 = to_t(text_img("тихий курс по ИИ", font("4_text-regular", 50), fill=(255, 246, 232), shadow=0.6)[0])
        t3 = to_t(text_img("лучше в наушниках", font("4_text-regular", 36), fill=(230, 220, 205), shadow=0.6)[0])
        n = int(round(self.pre_s(P) * FPS))
        for i in range(n):
            t = i / FPS
            fr = bg * min(1.0, 0.25 + t / 0.6)
            k1, k2, k3 = ease_io((t - 0.1) / 0.6), ease_io((t - 0.45) / 0.6), ease_io((t - 0.8) / 0.6)
            out = min(1.0, max(0.0, (self.pre_s(P) - t) / 0.35))
            fr = blend(fr, t1, (W - t1.shape[1]) // 2, 740 + 18 * (1 - k1), k1 * out)
            fr = blend(fr, t2, (W - t2.shape[1]) // 2, 880 + 14 * (1 - k2), k2 * out)
            fr = blend(fr, t3, (W - t3.shape[1]) // 2, 960 + 10 * (1 - k3), k3 * 0.8 * out)
            yield fr.clamp(0, 255).byte().cpu().numpy()

    # ---------- кадр ----------
    def overlay(self, t, fr, P):
        # медленная «дышащая» камера: зум 1.02–1.05 и дрейф (≤ 1.35)
        z = 1.035 + 0.015 * np.sin(2 * np.pi * t / 9.0)
        dx = 10 * np.sin(2 * np.pi * t / 13.0)
        dy = 14 * np.sin(2 * np.pi * t / 11.0 + 1.0)
        theta = torch.tensor([[[1 / z, 0, dx / (W / 2)], [0, 1 / z, dy / (H / 2)]]], device=DEV, dtype=torch.float32)
        g = F.affine_grid(theta, (1, 3, H, W), align_corners=False)
        x = F.grid_sample(fr.permute(2, 0, 1)[None].float(), g, mode="bilinear", padding_mode="border", align_corners=False)
        fr = x[0].permute(1, 2, 0).half()
        # тёплая мягкая коррекция: приподнятые тени, чуть меньше контраста, виньетка
        fr = (fr * 0.9 + 14) * self.warm * self.vig
        for t0, t1, s in self.subs(P):
            if t0 - 0.05 <= t <= t1 + 0.45:
                im = self.sub_img(s)
                op = min(ease_io((t - t0) / 0.45), 1 - ease_io((t - t1) / 0.45)) * 0.92
                y = self.sub_y(t0, P, im.shape[0])
                fr = blend(fr, im, (W - im.shape[1]) // 2, y + 6 * (1 - op), op)
        return fr

    # ---------- звук ----------
    def extra_sfx(self, P):
        rnd = np.random.default_rng(7)
        off = P.off
        total = off + P.t_end + 0.5
        n = int(total * SR)
        out = []
        # воздух + тихий пэд (ля мажор, медленные волны)
        t = np.arange(n) / SR
        air = lowpass(np.cumsum(rnd.standard_normal(n)) * 0.002, 500)
        air = air - lowpass(air, 30)
        pad = sum(np.sin(2 * np.pi * f * t + rnd.uniform(0, 6)) * (0.5 + 0.5 * np.sin(2 * np.pi * t / p))
                  for f, p in [(110, 11), (164.8, 13), (220, 9), (277.2, 15), (329.6, 7)]) / 5
        fade = np.minimum(1, np.minimum(t / 2.0, (total - t) / 1.5))
        bed = (air * 0.9 + pad * 0.022) * fade
        out.append((0.0, st2(bed)))
        # мягкий колокольчик в интро
        out.append((0.25, self.chime(rnd, 660, 0.05)))
        # мягкие касания клавиш (по плану набора основы)
        plan = typing_plan(self.a["q"], 3.2)
        for f in range(1, len(plan)):
            if plan[f] > plan[f - 1]:
                out.append((off + P.t_type + f / FPS, self.tap(rnd)))
        for tt in (11.75, 14.88, 20.6, P.t_out):
            out.append((off + tt - 0.1, self.swish(rnd)))
        out.append((off + P.t_find + 0.95, self.tock(rnd)))
        for k in range(14):  # тихие искры при появлении ответа
            out.append((off + P.t_ans + 0.15 + k * 2.15 / 14, self.chime(rnd, rnd.choice([1318, 1480, 1760, 1976, 2217]), 0.012, 0.6)))
        out.append((off + P.t_full, self.chime(rnd, 880, 0.04, 2.5)))
        out.append((off + P.t_end - 0.4, self.chime(rnd, 660, 0.03, 2.0)))
        return out

    @staticmethod
    def tap(rnd):
        n = int(0.05 * SR); t = np.arange(n) / SR
        click = bandpass(rnd.standard_normal(n), 2500, 6500) * np.exp(-t * 320) * 0.5
        body = np.sin(2 * np.pi * rnd.uniform(230, 300) * t) * np.exp(-t * 140) * 0.25
        return pan((click + body) * rnd.uniform(0.7, 1.0), rnd.uniform(-0.35, 0.35))

    @staticmethod
    def tock(rnd):
        n = int(0.12 * SR); t = np.arange(n) / SR
        return st2(np.sin(2 * np.pi * 420 * t) * np.exp(-t * 45) * 0.35 + bandpass(rnd.standard_normal(n), 1500, 4000) * np.exp(-t * 200) * 0.2)

    @staticmethod
    def swish(rnd):
        n = int(0.7 * SR); t = np.arange(n) / SR
        e = np.sin(np.pi * t / t[-1]) ** 3
        return pan(lowpass(rnd.standard_normal(n), 1800) * e * 0.22, rnd.uniform(-0.4, 0.4))

    @staticmethod
    def chime(rnd, f, amp, dur=1.2):
        n = int(dur * SR); t = np.arange(n) / SR
        e = (1 - np.exp(-t * 60)) * np.exp(-t * 3.2 / dur)
        x = (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * f * 2.01 * t)) * e * amp
        return st2(x)
