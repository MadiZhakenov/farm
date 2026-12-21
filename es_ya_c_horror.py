"""Яндекс «ES YA», концепция 11 «Хоррор» (не страшно по-настоящему: «скример» — дружелюбный ответ).

До основы (~4 с): чёрный кадр «Основано на реальном запросе» → тёмный стоп-кадр Егора с медленным наездом и мерцающим
«Он боялся нейросетей…» → «…и <страшная бытовая ситуация>.» на чёрном, удар.
Основа: тёмный холодный цвет, виньетка, зерно и «моргание света» на Егоре; фон вокруг телефона притемнён, сам экран
не трогаем. Над телефоном — титры напряжения («Он открыл ya.ru…», «Он начал печатать…», «Пути назад нет»),
под набор — сердцебиение и красная пульсация по краям; на «Найти» гул обрывается, на ответе — вспышка, тряска,
«АААА!» → «…а, это просто ответ». На «Поздравляю» свет возвращается (тёплый, мажорный аккорд), «Было совсем не страшно».
После (~2 с): «Он вернётся… с новым вопросом».
Звук — синтез (гул, удары, сердце, кластер-«скример», мажорный аккорд), без музыки.

Переменные: «страшная» ситуация (из вопроса), вступительная фраза, стоп-кадр, оттенок (зелёный/синий), крик и
подпись после него, финальная фраза-«сиквел».
"""
from __future__ import annotations

import zlib

import numpy as np
import torch

import es_ya_kit_genre as K
from es_ya_kit_genre import RED, WHITE, W, H, FPS, DEV, Tex, comp, font, text_img

FEARS = {  # вопрос → «страшная» ситуация (переносы по смыслу)
    "Как пережить неловкую паузу в разговоре": ["…и неловких пауз."],
    "Как найти потерянный телефон дома": ["…и потерять телефон", "в собственной квартире."],
    "Как избавиться от мошек в цветочном горшке": ["…и мошек", "в цветочном горшке."],
    "Как удалить пятно от фломастера с обоев": ["…и фломастера", "в руках у ребёнка."],
}
TINTS = [(0.86, 1.0, 1.04), (0.84, 0.94, 1.1)]
STILLS = [7.6, 16.2, 4.2]
SEQUELS = [("Он вернётся…", "…с новым вопросом"), ("Это ещё не конец…", "…вопросов много")]


class Hooks:
    def __init__(self, a: dict, var: int | None = None):
        self.a = a
        seed = zlib.crc32(a["q"].encode()) if var is None else var
        self.rnd = np.random.default_rng(seed)
        self.fear = FEARS.get(a["q"], ["…и сложных вопросов."])
        self.tint_v = TINTS[seed % len(TINTS)]
        self.still_t = STILLS[seed % len(STILLS)]
        self.sequel = SEQUELS[seed % len(SEQUELS)]
        fl = np.random.default_rng(seed + 1)
        self.flicker = sorted(fl.uniform(3.2, 10.8, 3).tolist() + fl.uniform(15.5, 20.0, 1).tolist())
        self._ready = False  # видеопамять — только внутри render (под gpu_slot), не в очереди

    def _ensure(self):
        if not self._ready:
            self.tint = K.tv(*self.tint_v)
            self.vig = K.vignette(0.7, 1.8)
            self.vig_soft = K.vignette(0.45, 2.4)
            self._build()
            self._ready = True

    def _build(self):
        self.t_based = Tex(text_img(["Основано на реальном запросе"], font("text-medium", 44), fill=(190, 190, 196), track=4, shadow=0))
        self.t_feared = Tex(text_img(["Он боялся", "нейросетей…"], font("display-bold", 104), fill=(236, 236, 240), shadow=200, blur=14))
        self.t_fear = Tex(text_img(self.fear, font("display-bold", 92), fill=(236, 236, 240), shadow=200, blur=14))
        top = lambda s, c=(230, 230, 234), sz=56: Tex(text_img([s], font("display-bold", sz), fill=c, shadow=220, blur=10))
        self.t_open, self.t_type, self.t_nort = top("Он открыл ya.ru…"), top("Он начал печатать…"), top("Пути назад нет")
        self.t_scream = Tex(text_img(["АААА!"], font("display-heavy", 120), fill=RED, shadow=220, blur=12))
        self.t_relief = top("…а, это просто ответ", WHITE)
        self.t_notscary = Tex(text_img(["Было совсем", "не страшно"], font("display-bold", 92), fill=WHITE, shadow=170))
        self.t_seq1 = Tex(text_img([self.sequel[0]], font("display-bold", 96), fill=(236, 236, 240), shadow=0))
        self.t_seq2 = Tex(text_img([self.sequel[1]], font("text-medium", 56), fill=(170, 170, 176), shadow=0))
        g = K.src_frame(self.still_t)
        self.still = self._dark(g, 1.0) * 0.8
        for nm, tex, cx, cy in [("based", self.t_based, 540, 900), ("feared", self.t_feared, 540, 1250), ("fear", self.t_fear, 540, 900),
                                ("open", self.t_open, 540, 262), ("scream", self.t_scream, 540, 270), ("relief", self.t_relief, 540, 262),
                                ("notscary", self.t_notscary, 540, 1240), ("seq1", self.t_seq1, 540, 860), ("seq2", self.t_seq2, 540, 990)]:
            K.safe(nm, tex, cx, cy, pad=26)

    def plan_kw(self):
        self._ensure()
        return dict(scale=0.86, top=330)

    def _dark(self, fr, k):
        x = fr / 255
        l = K.lum(x)
        y = (l * 0.72 + x * 0.28) * self.tint
        y = (y.clamp(0, 1) ** 1.5) * 0.8 * 255
        y = y * self.vig + K.grain(7)
        return fr * (1 - k) + y * k if k < 1 else y

    def _flick(self, text_t, u):
        """Мерцание появления (как лампа): 0/1 по кадрам первые 0.4 с."""
        if u < 0:
            return 0.0
        f = int(u * FPS)
        return [0, 0.8, 0, 0, 1, 0.3, 1, 0, 1][f] if f < 9 else 1.0

    # ---------- до основы ----------
    def pre_s(self, P):
        return 4.0

    def pre_frames(self, P):
        black = torch.zeros(H, W, 3, device=DEV, dtype=torch.half)
        for i in range(int(4.0 * FPS)):
            t = i / FPS
            if t < 1.3:
                fr = black + K.grain(4).abs()
                a = min(1, max(0, (t - 0.15) / 0.3)) * min(1, max(0, (1.25 - t) / 0.25))
                comp(fr, self.t_based, 540, 900, alpha=a)
            elif t < 2.7:
                u = t - 1.3
                fr = K.zoom(self.still, 1 + 0.06 * u / 1.4, 600, 700) * min(1, u / 0.2) + K.grain(7)
                comp(fr, self.t_feared, 540, 1250, alpha=self._flick(0, u - 0.25))
            else:
                u = t - 2.7
                fr = black + K.grain(4).abs()
                comp(fr, self.t_fear, 540 + (np.sin(u * 60) * 3 if u < 0.2 else 0), 900, alpha=self._flick(0, u) * min(1, (1.3 - u) / 0.15))
            yield fr

    # ---------- поверх основы ----------
    def _phone_full(self, t, P):
        return 12.1 <= t < 14.88 or P.t_type <= t < P.t_out

    def overlay(self, t, fr, P):
        if t < P.t_out:
            if self._phone_full(t, P):  # тёмный фон, экран телефона не трогаем
                x0 = int((W - K.C.DW * P.scale) / 2) + 6
                keep = fr[int(P.top) + 6:, x0:W - x0].clone()
                fr = self._dark(fr, 1.0)
                fr[int(P.top) + 6:, x0:W - x0] = keep
            else:
                fr = self._dark(fr, 1.0)
            if any(0 <= t - f < 2 / FPS for f in self.flicker):
                fr = fr * 0.45
        else:  # свет возвращается
            k = K.ease_out((t - P.t_out) / 0.6)
            fr = self._dark(fr, 1 - k)
            fr = fr * (1 + 0.06 * k) + K.tv(10, 6, 0) * k
            if t >= P.t_out + 0.8:
                comp(fr, self.t_notscary, 540, 1240, scale=max(0.01, K.ease_out_back((t - P.t_out - 0.8) / 0.3)))
        # напряжение по краям под набор (пульс с сердцем)
        if P.t_type <= t < P.t_find + 0.95:
            beat = 60 / 100
            ph = ((t - P.t_type) % beat) / beat
            p = np.exp(-ph * 6) * 0.55
            edge = (1 - self.vig_soft)  # 0 в центре
            fr = fr + edge * K.tv(150, 10, 6) * float(p)
        # титры над телефоном
        if 12.1 <= t < 14.85:
            comp(fr, self.t_open, 540, 262, alpha=self._flick(0, t - 12.1))
        elif P.t_type <= t < P.t_find:
            comp(fr, self.t_type, 540, 262, alpha=self._flick(0, t - P.t_type))
        elif P.t_find <= t < P.t_ans:
            comp(fr, self.t_nort, 540, 262, alpha=self._flick(0, t - P.t_find))
        elif P.t_ans <= t < P.t_ans + 0.7:
            u = t - P.t_ans
            comp(fr, self.t_scream, 540 + float(np.sin(u * 80)) * 8, 270, scale=1 + 0.25 * (1 - K.ease_out(u / 0.15)))
        elif P.t_ans + 0.7 <= t < P.t_out:
            comp(fr, self.t_relief, 540, 262, alpha=min(1, (t - P.t_ans - 0.7) / 0.2))
        # «скример»: вспышка + тряска
        if P.t_ans <= t < P.t_ans + 0.3:
            u = t - P.t_ans
            fr = torch.roll(fr, shifts=(int(np.sin(u * 90) * 12), int(np.cos(u * 70) * 8)), dims=(0, 1))
            fr = fr + 255 * max(0.0, 0.75 - u / 0.2)
        return fr

    # ---------- после ----------
    def post_s(self, P):
        return 2.0

    def post_frames(self, P):
        black = torch.zeros(H, W, 3, device=DEV, dtype=torch.half)
        for i in range(int(2.0 * FPS)):
            u = i / FPS
            fr = black + K.grain(4).abs() + 255 * max(0.0, 0.5 - u / 0.15)  # из тёплого кадра — короткая засветка
            comp(fr, self.t_seq1, 540, 860, alpha=self._flick(0, u - 0.2))
            comp(fr, self.t_seq2, 540, 990, alpha=min(1, max(0, (u - 0.9) / 0.3)))
            yield fr

    # ---------- звук ----------
    def extra_sfx(self, P):
        r, o = self.rnd, P.off
        d1 = o + P.t_find + 0.95
        typing = P.t_find + 0.95 - P.t_type
        return [(0.0, "boom"), (0.0, K.drone(d1, r)), (2.7, "boom"), (o, "whoosh"),
                (o + P.t_type, K.heartbeat(100, max(2, int(typing / 0.6)))), (o + P.t_find - 0.6, "riser"),
                (o + P.t_ans, K.stinger(r)), (o + P.t_ans + 0.6, K.drone(P.t_out - P.t_ans - 0.6, r, amp=0.12)),
                (o + P.t_out, K.swell_major(2.4)), (o + P.t_end + 0.2, "boom"), (o + P.t_end + 0.2, K.drone(1.8, r, 0.15))]
