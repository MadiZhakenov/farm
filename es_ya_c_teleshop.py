"""ES YA #5 «Магазин на диване»: заставка «Устали думать, что ИИ — это сложно?» на вращающихся лучах, звёзды-наклейки,
качающийся ценник «Курс по ИИ — бесплатно, 20 секунд», «ЗВОНИТЕ ПРЯМО СЕЙЧАС!» зачёркивается → «ПРОСТО ОТКРОЙТЕ YA.RU»,
«ТОВАР ДНЯ» на наборе, «НО И ЭТО ЕЩЁ НЕ ВСЁ!» на ответе, финальная карточка с ценником. Фанк + «та-да», блёстки, маркер.
Переменные: товар дня (вопрос + подпись), тексты звёзд, цвет лучей, трек.
Запуск: python es_ya_c_teleshop.py output/_work/es_ya/tests/ans_teleshop.json 0 output/_work/es_ya/tests/05_teleshop.mp4
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_tvkit as K
from es_ya_tvkit import DEV, FPS, H, RED, W, YEL, Spr, eo, eob, font, over, overc, text_im, win

ROOT = Path(__file__).resolve().parent
PRODUCT = "чистая микроволновка"
BLK = (0, 0, 0, 255)


def tv(s, size=96, fill=(255, 255, 255), ex=RED, skew=-0.12):
    return text_im(s, font("heavy", size), fill=fill + (255,), stroke=5, stroke_fill=BLK, extrude=max(4, size // 12),
                   extrude_fill=ex + (255,), skew=skew, shadow=0.45, lh=1.02)


def tag_im(k=1.0) -> Image.Image:
    w, h = int(640 * k), int(360 * k)
    ss = 2
    im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    n = int(110 * k) * ss
    poly = [(n, 0), (w * ss, 0), (w * ss, h * ss), (n, h * ss), (0, h * ss // 2)]
    d.polygon(poly, fill=YEL + (255,))
    d.line(poly + [poly[0]], fill=RED + (255,), width=int(10 * k) * ss, joint="curve")
    r = int(22 * k) * ss
    d.ellipse([n // 2 + 10 * ss - r // 2 + 10, h * ss // 2 - r // 2, n // 2 + 10 * ss + r // 2 + 10, h * ss // 2 + r // 2], fill=(60, 30, 20, 255))
    im = im.resize((w, h), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    cx = n // ss + (w - n // ss) / 2
    for txt, f, col, y in (("КУРС ПО ИИ", font("heavy", int(48 * k)), BLK, 0.13), ("БЕСПЛАТНО", font("heavy", int(92 * k)), RED + (255,), 0.33),
                           ("20 СЕКУНД", font("heavy", int(54 * k)), BLK, 0.70)):
        d.text((cx - f.getlength(txt) / 2, h * y), txt, font=f, fill=col)
    return K.soft_shadow(im, 16, 0.5, (6, 12))


def burst_im(lines, r=170, fs=44) -> Image.Image:
    im = K.star_im(r, r * 0.78, 18, YEL + (255,), outline=RED + (255,), width=6)
    t = text_im(lines, font("heavy", fs), fill=RED + (255,), shadow=0, pad=4, lh=1.0, skew=-0.08)
    K.paste_c(im, t, im.width / 2, im.height / 2)
    return K.soft_shadow(im, 12, 0.45, (0, 8), pad=24)


def banner_im(lines, bg, fg, fs=(52, 44), w=800) -> Image.Image:
    h = 70 + int(sum(fs) * 1.15)
    im = K.rrect_im(w, h, 26, bg + (255,), outline=(255, 255, 255, 255), width=5)
    d = ImageDraw.Draw(im)
    y = 30
    for (s, col), sz in zip(lines, fs):
        f = font("heavy", sz)
        d.text((w / 2 - f.getlength(s) / 2, y), s, font=f, fill=col + (255,))
        y += int(sz * 1.18)
    return K.soft_shadow(im, 14, 0.5, (0, 8), pad=24)


class Hooks:
    music = ROOT / "downloads/yt_music_fix_1119/noCID/funk_503900.mp3"
    music_db = -17

    def __init__(self, a, product: str = PRODUCT):
        self.a = a
        self.open = [Spr(tv(s, 104)) for s in ("УСТАЛИ ДУМАТЬ,", "ЧТО ИИ —", "ЭТО СЛОЖНО?")]
        self.tag_s, self.tag_b = Spr(tag_im(0.72)), Spr(tag_im(1.0))
        self.b_easy = Spr(burst_im(["ЭТО", "ЛЕГКО!"], 150, 50))
        self.b_one = Spr(burst_im(["ВСЕГО", "ОДИН", "ВОПРОС!"], 140, 38))
        self.b_skill = Spr(burst_im(["НАВЫК", "В КОМПЛЕКТЕ!"], 175, 38))
        self.call = Spr(banner_im([("ЗВОНИТЕ ПРЯМО СЕЙЧАС!", (255, 255, 255)), ("8 ••• ••• •• ••", YEL)], RED, None))
        self.open_ya = Spr(banner_im([("ПРОСТО ОТКРОЙТЕ", (0, 0, 0)), ("YA.RU", RED)], YEL, None, fs=(52, 80)))
        strike = Image.new("RGBA", (820, 40), (0, 0, 0, 0))
        ImageDraw.Draw(strike).line([(10, 28), (810, 10)], fill=(20, 20, 20, 255), width=16)
        self.strike = Spr(strike)
        self.prod = Spr(banner_im([("ТОВАР ДНЯ:", RED), (product, (0, 0, 0))], (255, 255, 255), None, fs=(40, 52)))
        self.more = Spr(tv("НО И ЭТО\nЕЩЁ НЕ ВСЁ!", 82, fill=YEL))
        self.call_small = Spr(text_im("звоните прямо сейчас", font("bold", 52), fill=(255, 255, 255, 255), shadow=0.6))
        yy, xx = torch.meshgrid(torch.arange(H, device=DEV, dtype=torch.float32), torch.arange(W, device=DEV, dtype=torch.float32), indexing="ij")
        self.ang = torch.atan2(yy - 760, xx - 540)
        self.rad = torch.sqrt((yy - 760) ** 2 + (xx - 540) ** 2)

    def plan_kw(self):
        return dict(scale=0.8, top=450)

    def segments(self, P):
        return [("gen", 2.5, "open"), ("base", 0.0, P.t_end), ("gen", 3.4, "end")]

    def rays(self, s):
        k = ((self.ang / (2 * math.pi) * 16 + s * 0.6) % 1.0) < 0.5
        fr = torch.where(k[..., None], torch.tensor(RED, device=DEV, dtype=torch.float32), torch.tensor((255, 120, 20), device=DEV, dtype=torch.float32))
        glow = torch.clamp(1 - self.rad / 700, 0, 1)[..., None] ** 1.5
        fr = fr * (1 - glow) + torch.tensor((255, 220, 80), device=DEV, dtype=torch.float32) * glow
        return fr.half()

    def _swing(self, fr, s, x, y, t0, amp=9):
        k = t0
        rot = amp * math.exp(-k * 2.2) * math.sin(k * 7) - 4
        return overc(fr, s, x, y, min(1, k * 5), scale=0.6 + 0.4 * eob(k / 0.35), rot=rot)

    def overlay(self, fr, c, P):
        if c.kind != "base":
            return fr
        t = c.t
        if 3.1 < t < 10.0:
            k = t - 3.1
            fr = overc(fr, self.b_easy, 805, 800, win(t, 3.1, 10.0, 0.05, 0.15), scale=(0.3 + 0.7 * eob(k / 0.3)) * (1 + 0.04 * math.sin(k * 9)), rot=k * 12)
        if 5.4 < t < 10.0:
            fr = self._swing(fr, self.tag_s, 365, 1250, t - 5.4)
        if 10.0 < t < 14.85:
            k = t - 10.0
            y = 1330 if t < 11.75 else 1330 + (300 - 1330) * eo((t - 11.75) / 0.35)
            s = self.call if t < 12.2 else self.open_ya
            pop = 0.5 + 0.5 * eob(k / 0.3) if t < 12.2 else 0.85 + 0.15 * eob((t - 12.2) / 0.3)
            fr = overc(fr, s, 540, y, win(t, 10.0, 14.85, 0.05, 0.2), scale=pop)
            if 11.15 < t < 12.2:
                g = min(1.0, (t - 11.15) / 0.3)
                part = Spr.__new__(Spr)
                wv = max(2, int(self.strike.w * g))
                part.a, part.pm, part.h, part.w = self.strike.a[:, :wv], self.strike.pm[:, :wv], self.strike.h, wv
                fr = over(fr, part, 540 - 410, y - 20)
        if 15.3 < t < 20.5:
            k = t - 15.3
            fr = overc(fr, self.b_one, 800, 700, win(t, 15.3, 20.5, 0.05, 0.15), scale=(0.3 + 0.7 * eob(k / 0.3)) * (1 + 0.04 * math.sin(k * 9)), rot=-k * 10)
        if 21.0 < t < P.t_ans:
            k = t - 21.0
            fr = overc(fr, self.prod, 540, 318, win(t, 21.0, P.t_ans, 0.05, 0.2), scale=0.6 + 0.4 * eob(k / 0.3))
        if P.t_full - 0.1 < t < P.t_out:
            k = t - P.t_full + 0.1
            fr = overc(fr, self.more, 540, 320, win(t, P.t_full - 0.1, P.t_out, 0.05, 0.1), scale=0.4 + 0.6 * eob(k / 0.3) + 0.03 * math.sin(k * 12), rot=-3)
        if P.t_out + 0.3 < t:
            k = t - P.t_out - 0.3
            fr = overc(fr, self.b_skill, 740, 1250, min(1, k * 8), scale=(0.3 + 0.7 * eob(k / 0.3)) * (1 + 0.04 * math.sin(k * 9)), rot=k * 10)
        return fr

    def gen(self, name, i, n, P):
        s = i / FPS
        fr = self.rays(s)
        if name == "open":
            for j, sp in enumerate(self.open):
                a = 0.12 + 0.42 * j
                if s > a:
                    fr = overc(fr, sp, 540, 620 + 190 * j, 1.0, scale=0.2 + 0.8 * eob((s - a) / 0.3), rot=-4)
            if s > 2.25:
                fr = fr * (1 - (s - 2.25) / 0.25) + 255 * ((s - 2.25) / 0.25) * 0.8
            return fr
        fr = self._swing(fr, self.tag_b, 540, 720, s - 0.1)
        if s > 0.9:
            fr = overc(fr, self.call_small, 540, 1140, min(1, (s - 0.9) / 0.2))
            if s > 1.25:
                g = min(1.0, (s - 1.25) / 0.3)
                part = Spr.__new__(Spr)
                wv = max(2, int(560 * g))
                part.a, part.pm, part.h, part.w = self.strike.a[:, 130:130 + wv], self.strike.pm[:, 130:130 + wv], self.strike.h, wv
                fr = over(fr, part, 540 - 280, 1120)
        if s > 1.7:
            fr = overc(fr, self.open_ya, 540, 1330, 1.0, scale=0.3 + 0.7 * eob((s - 1.7) / 0.35))
        return fr

    def sfx_out(self, P, tm):
        Tb, e = tm.T, tm.start("end")
        return [(0.12, "pop", 1.0), (0.54, "pop", 1.0), (0.96, "boing", 1.0), (1.3, "tada", 1.0), (2.3, "whoosh", 0.8),
                (Tb(3.1), "boing", 0.8), (Tb(5.4), "pop", 1.0), (Tb(10.0), "tada", 0.8), (Tb(11.15), "scribble", 1.0),
                (Tb(12.2), "sparkle", 1.0), (Tb(15.3), "boing", 0.8), (Tb(21.0), "pop", 1.0), (Tb(P.t_full - 0.1), "tada", 1.0),
                (Tb(P.t_full), "sparkle", 0.8), (Tb(P.t_out + 0.3), "boing", 0.8),
                (e + 0.1, "whoosh", 0.8), (e + 0.15, "pop", 1.0), (e + 1.25, "scribble", 1.0), (e + 1.7, "tada", 1.0), (e + 1.8, "sparkle", 1.0)]


if __name__ == "__main__":
    K.main(Hooks, sys.argv)
