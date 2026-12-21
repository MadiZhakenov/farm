"""Яндекс «ES YA», концепция 10 «Ситком» — «Егор и ИИ».

До основы (~4.2 с): заставка ситкома на тёплом «солнечном» фоне — карточка «ЕГОР» (стоп-кадр улыбки из исходника),
карточка «ИИ» (строка поиска), логотип «Егор и ИИ» с объёмом; потом титр эпизода «СЕРИЯ N / <ситуация из вопроса>».
Основа: тёплый ретро-цвет, виньетка, зерно на частях с Егором; табличка студии «СМЕХ В ЗАЛЕ» после «Погнали!»
(«ба-дум-тсс» вместо закадрового смеха), чип «Серия N» над телефоном, «АПЛОДИСМЕНТЫ» на «Поздравляю» (синтез хлопков).
После основы (~2 с): стоп-кадр Егора, логотип и «Конец серии».
Звук — только синтез (тарелка, свисток, «та-да», хлопки) + funk из noCID.

Переменные: номер серии, название серии (из вопроса), цвет заставки, стоп-кадр Егора для карточки, табличка, трек.
"""
from __future__ import annotations

import math
import zlib

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter

import es_ya_kit_genre as K
from es_ya_kit_genre import RED, YELLOW, WHITE, W, H, FPS, DEV, Tex, comp, font, text_img

EPISODES = {  # вопрос → название серии (переносы по смыслу)
    "Как ответить на вопрос «Ну что, когда свадьба?»": ["Родня спрашивает", "про свадьбу"],
    "Как отвечать на неудобные вопросы родственников за столом": ["Родственники", "за столом"],
    "Как объяснить маме, что я уже поел": ["Мама уверена,", "что я голодный"],
    "Как вежливо отказаться от приглашения": ["Позвали туда,", "куда не хочется"],
}
SCHEMES = [  # лучи заставки
    ((255, 204, 0), (255, 178, 0)),
    ((252, 63, 29), (232, 48, 20)),
    ((255, 214, 64), (252, 120, 40)),
]
STILLS = [35.3, 34.6, 33.2]
SIGNS = [("СМЕХ В ЗАЛЕ", "АПЛОДИСМЕНТЫ")]


def sign_img(text: str, lit: bool) -> Image.Image:
    f = font("display-heavy", 58)
    tw = int(f.getlength(text) + 8 * (len(text) - 1))
    w, h = tw + 110, 130
    im = Image.new("RGBA", (w + 80, h + 80), (0, 0, 0, 0))
    box = K.rrect(w, h, 26, (70, 14, 8, 255) if not lit else (196, 30, 12, 255), outline=(40, 8, 4, 255), width=8)
    if lit:  # свечение
        g = Image.new("RGBA", im.size, (0, 0, 0, 0))
        g.alpha_composite(K.rrect(w, h, 26, (255, 90, 40, 255)), (40, 40))
        g = g.filter(ImageFilter.GaussianBlur(26))
        im.alpha_composite(g)
    im.alpha_composite(box, (40, 40))
    t = text_img([text], f, fill=(255, 236, 200) if lit else (130, 60, 50), shadow=0 if not lit else 90, blur=6, off=(0, 0), track=8, pad=10)
    im.alpha_composite(t, ((im.width - t.width) // 2, (im.height - t.height) // 2))
    return im


class Hooks:
    def __init__(self, a: dict, var: int | None = None):
        self.a = a
        seed = zlib.crc32(a["q"].encode()) if var is None else var
        self.rnd = np.random.default_rng(seed)
        self.ep = 3 + seed % 38
        self.title = EPISODES.get(a["q"], [a["q"]])
        self.scheme = SCHEMES[seed % len(SCHEMES)]
        self.still = STILLS[seed % len(STILLS)]
        self.music = K.NOCID / ["funk_527077.mp3", "funk_503900.mp3", "funk_614901.mp3"][seed % 3]
        self.music_db = -19
        self.last = None
        self._ready = False  # видеопамять — только внутри render (под gpu_slot), не в очереди

    def _ensure(self):
        if not self._ready:
            self.vig = K.vignette(0.45)
            self._build()
            self._ready = True

    # ---------- графика (один раз) ----------
    def _build(self):
        # карточка «Егор»: стоп-кадр улыбки
        fr = K.src_frame(self.still).clamp(0, 255).byte().cpu().numpy()
        ph = Image.fromarray(fr[40:960, 200:900]).resize((520, 684), Image.LANCZOS)
        ph = Image.fromarray(np.clip(np.asarray(ph).astype(np.float32) * [1.06, 1.0, 0.88] + [10, 6, 0], 0, 255).astype(np.uint8))
        card = K.rrect(560, 724, 22, (255, 255, 255, 255))
        m = Image.new("L", ph.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, ph.width - 1, ph.height - 1), 14, fill=255)
        card.paste(ph, (20, 20), m)
        self.t_egor = Tex(K.drop_shadow(card.rotate(-4, expand=True, resample=Image.BICUBIC)))
        # карточка «ИИ»: строка поиска
        ai = K.rrect(600, 420, 36, (24, 23, 27, 255), outline=(255, 255, 255, 255), width=12)
        sb = K.search_bar(500)
        ai.alpha_composite(sb, ((600 - sb.width) // 2, (420 - sb.height) // 2))
        self.t_ai = Tex(K.drop_shadow(ai.rotate(4, expand=True, resample=Image.BICUBIC)))
        lab = lambda s, c: Tex(text_img([s], font("display-heavy", 110), fill=c, extrude=((150, 25, 8), 10), shadow=120))
        self.t_lab_egor, self.t_lab_ai = lab("Егор", WHITE), lab("ИИ", YELLOW)
        # логотип
        self.t_logo1 = Tex(text_img(["Егор"], font("display-heavy", 200), fill=WHITE, extrude=((168, 28, 8), 16), shadow=140))
        self.t_logo2 = Tex(text_img(["и ИИ"], font("display-heavy", 170), fill=YELLOW, extrude=((168, 28, 8), 14), shadow=140))
        self.t_logo_s1 = Tex(text_img(["Егор и ИИ"], font("display-heavy", 104), fill=WHITE, extrude=((168, 28, 8), 8), shadow=150))
        # титр серии
        self.t_ep_n = Tex(text_img([f"СЕРИЯ {self.ep}"], font("display-bold", 62), fill=RED, track=10, shadow=0))
        self.t_ep_title = Tex(text_img(self.title, font("display-heavy", 92), fill=(28, 22, 20), shadow=0, lh=1.05))
        self.t_chip = Tex(K.drop_shadow(self._chip(f"Егор и ИИ · Серия {self.ep}"), blur=8, alpha=120, off=(0, 4)))
        self.t_sign = [Tex(sign_img(s, False)) for s in SIGNS[0]], [Tex(sign_img(s, True)) for s in SIGNS[0]]
        self.t_end = Tex(text_img(["Конец серии"], font("display-bold", 66), fill=WHITE, shadow=170, track=3))
        # фон заставки: лучи
        y = torch.arange(H, device=DEV).float()[:, None] - 840
        x = torch.arange(W, device=DEV).float()[None] - 540
        self.theta = torch.atan2(y, x)
        self.rad = (torch.sqrt(x * x + y * y) / 1100).clamp(0, 1)
        self.cream = torch.tensor([246, 236, 218], device=DEV, dtype=torch.half)
        for nm, tex, cx, cy in [("logo1", self.t_logo1, 540, 760), ("logo2", self.t_logo2, 560, 960), ("ep_n", self.t_ep_n, 540, 720),
                                ("ep_title", self.t_ep_title, 540, 880), ("chip", self.t_chip, 540, 262), ("sign", self.t_sign[1][0], 540, 1260),
                                ("sign2", self.t_sign[1][1], 540, 1260), ("end", self.t_end, 540, 1420), ("logo_s", self.t_logo_s1, 540, 1250),
                                ("lab_egor", self.t_lab_egor, 540, 1290), ("lab_ai", self.t_lab_ai, 540, 1170)]:
            K.safe(nm, tex, cx, cy, pad=30)

    def _chip(self, s):
        f = font("display-bold", 46)
        t = text_img([s], f, fill=(30, 20, 18), shadow=0, pad=6)
        im = K.rrect(t.width + 70, 86, 43, YELLOW + (255,))
        im.alpha_composite(t, (35, (86 - t.height) // 2))
        return im

    def plan_kw(self):
        self._ensure()
        return dict(scale=0.86, top=330)

    # ---------- до основы ----------
    def pre_s(self, P):
        return 4.2

    def _rays(self, t):
        c1, c2 = (torch.tensor(c, device=DEV, dtype=torch.half) for c in self.scheme)
        m = (((self.theta + t * 0.35) * 16 / (2 * math.pi)) % 1.0 < 0.5).half()[..., None]
        fr = c1 * m + c2 * (1 - m)
        glow = (1 - self.rad).half()[..., None] ** 2
        fr = fr * (0.82 + 0.18 * glow) + 40 * glow
        return fr * self.vig + K.grain(5)

    def pre_frames(self, P):
        for i in range(int(4.2 * FPS)):
            t = i / FPS
            if t < 2.7:
                fr = self._rays(t)
                if t < 1.0:  # Егор
                    k = K.ease_out_back((t - 0.05) / 0.35)
                    x = 540 if t < 0.85 else 540 - 900 * K.ease_out((t - 0.85) / 0.15) ** 2
                    comp(fr, self.t_egor, x, 800, scale=max(0.01, k))
                    comp(fr, self.t_lab_egor, x, 1290, scale=max(0.01, K.ease_out_back((t - 0.3) / 0.25)))
                elif t < 1.8:  # ИИ
                    k = K.ease_out_back((t - 1.0) / 0.32)
                    x = 540 if t < 1.65 else 540 + 900 * K.ease_out((t - 1.65) / 0.15) ** 2
                    comp(fr, self.t_ai, x, 860, scale=max(0.01, k))
                    comp(fr, self.t_lab_ai, x, 1170, scale=max(0.01, K.ease_out_back((t - 1.2) / 0.25)))
                else:  # логотип
                    k1, k2 = K.ease_out_back((t - 1.8) / 0.3, 2.2), K.ease_out_back((t - 1.98) / 0.3, 2.2)
                    wob = 1 + 0.02 * math.sin((t - 1.8) * 9)
                    comp(fr, self.t_logo1, 540, 760, scale=max(0.01, k1 * wob))
                    comp(fr, self.t_logo2, 560, 960, scale=max(0.01, k2 * wob))
            else:  # титр серии на «бумаге»
                u = t - 2.7
                fr = self.cream.expand(H, W, 3).clone() * K.vignette(0.25) + K.grain(4)
                if u < 0.2:  # шторка из логотипа
                    prev = self._rays(t)
                    cut = int(H * K.ease_out(u / 0.2))
                    fr[cut:] = prev[cut:]
                comp(fr, self.t_ep_n, 540, 720, alpha=min(1, max(0, (u - 0.1) / 0.2)))
                comp(fr, self.t_ep_title, 540, 880 + 30 * (1 - K.ease_out((u - 0.25) / 0.4)), alpha=min(1, max(0, (u - 0.25) / 0.3)))
                bw = int(420 * K.ease_out((u - 0.45) / 0.5))
                if bw > 2:
                    fr[1020:1032, 540 - bw // 2:540 + bw // 2] = torch.tensor(RED, device=DEV, dtype=torch.half)
            yield fr

    # ---------- поверх основы ----------
    def _warm(self, fr, k=1.0, rows=None):
        x = fr if rows is None else fr[:rows]
        y = x * K.tv(1.06, 1.0, 0.86) + K.tv(12, 6, 0)
        y = y.clamp(0, 255) / 255
        y = (y * y * (3 - 2 * y) * 0.3 + y * 0.7) * 255
        vg = self.vig if rows is None else self.vig[:rows]
        y = y * vg + K.grain(5)[:x.shape[0]]
        out = x * (1 - k) + y * k
        if rows is None:
            return out
        fr[:rows] = out
        return fr

    def overlay(self, t, fr, P):
        if t < 11.75:
            fr = self._warm(fr, 1.0 - K.ease_out((t - 11.6) / 0.15) if t > 11.6 else 1.0)
        elif 14.88 <= t < 20.6:
            rows = int(min(K.C.src_track(t), 1060)) if t >= 15.2 else 0
            if rows > 0:
                fr = self._warm(fr, min(1.0, (t - 15.2) / 0.3), rows=rows)
        elif t >= P.t_out + 0.15:
            fr = self._warm(fr, min(1.0, (t - P.t_out - 0.15) / 0.2))
        # чип серии над телефоном
        if 12.1 <= t < 14.85 or P.t_type <= t < P.t_out:
            a0 = 12.1 if t < 14.85 else P.t_type
            comp(fr, self.t_chip, 540, 262, scale=max(0.01, K.ease_out_back((t - a0) / 0.3)))
        # табличка студии после «Погнали!»
        if 10.45 <= t < 11.7:
            u = t - 10.45
            lit = not (u < 0.25 and int(u * 30) % 3 == 1)
            comp(fr, self.t_sign[1 if lit else 0][0], 540, 1260, alpha=min(1, u / 0.06))
        if P.t_out + 0.9 <= t:
            u = t - P.t_out - 0.9
            lit = not (u < 0.25 and int(u * 30) % 3 == 1)
            comp(fr, self.t_sign[1 if lit else 0][1], 540, 1260, alpha=min(1, u / 0.06))
        if t >= P.t_end - 3 / FPS:
            self.last = fr.clone()
        return fr

    # ---------- после ----------
    def post_s(self, P):
        return 2.0

    def post_frames(self, P):
        base = self.last if self.last is not None else torch.zeros(H, W, 3, device=DEV, dtype=torch.half)
        for i in range(int(2.0 * FPS)):
            u = i / FPS
            fr = K.zoom(base, 1 + 0.06 * K.ease_out(u / 2.0), 540, 600)
            fr = fr * (1 - 0.35 * min(1, u / 0.3))  # притемнение «стоп-кадра»
            comp(fr, self.t_logo_s1, 540, 1250, scale=max(0.01, K.ease_out_back((u - 0.05) / 0.35, 2.0)))
            comp(fr, self.t_end, 540, 1420, alpha=min(1, max(0, (u - 0.4) / 0.25)))
            yield fr

    # ---------- звук ----------
    def extra_sfx(self, P):
        r, o = self.rnd, P.off
        return [(0.0, "whoosh"), (0.05, K.slide_whistle(True)), (0.3, "pop"), (0.95, "whoosh"), (1.0, K.boing()), (1.25, "pop"),
                (1.8, K.tada()), (2.7, "whoosh"), (2.95, "ding"),
                (o + 10.45, K.rimshot(r)), (o + P.t_find + 0.95, K.slide_whistle(True, 0.4)),
                (o + P.t_out + 0.9, K.applause(r, P.t_end - P.t_out + 1.2)), (o + P.t_end + 0.05, K.tada())]
