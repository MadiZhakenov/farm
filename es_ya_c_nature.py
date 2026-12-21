"""ES YA #3 «Документалка о природе»: рассказчик — только текстом. Стоп-кадры Егора с полевой карточкой «вид / ареал / рацион»,
подписи натуралиста по шагам курса, кинорамка, виньетка, оркестр + ветер и птицы, затвор камеры на стоп-кадрах.
Переменные: SPECIES (вид, латынь, ареал, рацион) + вопрос под вид, подписи шагов, трек.
Запуск: python es_ya_c_nature.py output/_work/es_ya/tests/ans_nature.json 0 output/_work/es_ya/tests/03_nature.mp4
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_tvkit as K
from es_ya_tvkit import FPS, H, RED, W, YEL, Spr, eo, eob, font, over, overc, text_im, win

ROOT = Path(__file__).resolve().parent
SPECIES = dict(latin="Homo dachnicus", view=["дачник, уверенный,", "что ИИ — это сложно"], areal=["грядки, теплица,", "дачный посёлок"],
               diet=["рассада, советы соседей,", "прогноз погоды"], new=["умеет пользоваться ИИ"])
PAPER, INK, GREY = (243, 238, 226, 255), (28, 26, 24, 255), (120, 112, 100, 255)


def card_im(sp: dict, st: int) -> Image.Image:
    """st: 0 — карточка, 1 — вид зачёркнут, 2 — зачёркнут + новый вид."""
    w, pad = 780, 44
    lab, val, lat, nv = font("t_bold", 26), font("t_reg", 38), font("medium", 54), font("bold", 40)
    rows = [("ВИД", sp["view"] + [""]), ("АРЕАЛ", sp["areal"]), ("РАЦИОН", sp["diet"])]
    h = 200 + sum(52 + 48 * len(v) for _, v in rows)
    im = K.rrect_im(w, h, 22, PAPER)
    d = ImageDraw.Draw(im)
    d.text((pad, 34), "ПОЛЕВОЙ ОПРЕДЕЛИТЕЛЬ", font=lab, fill=GREY)
    d.text((pad, 74), sp["latin"], font=lat, fill=INK)
    y = 170
    for k, v in rows:
        d.line([(pad, y), (w - pad, y)], fill=(200, 192, 178, 255), width=2)
        d.text((pad, y + 16), k, font=lab, fill=RED + (255,))
        for i, line in enumerate(v):
            d.text((pad + 150, y + 10 + 48 * i), line, font=val, fill=INK)
            if k == "ВИД" and st >= 1 and line:
                lw = val.getlength(line)
                d.line([(pad + 146, y + 10 + 48 * i + 26), (pad + 154 + lw, y + 10 + 48 * i + 22)], fill=RED + (255,), width=6)
        if k == "ВИД" and st >= 2:
            d.text((pad + 150, y + 10 + 48 * (len(v) - 1) - 2), sp["new"][0], font=nv, fill=(22, 140, 60, 255))
        y += 52 + 48 * len(v)
    return K.soft_shadow(im, 22, 0.55, (0, 14))


def stamp_im(lines, color=RED) -> Image.Image:
    f = font("heavy", 52)
    t = text_im(lines, f, fill=color + (255,), shadow=0, pad=8, lh=1.0)
    w, h = t.width + 50, t.height + 34
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([3, 3, w - 4, h - 4], 14, outline=color + (255,), width=7)
    im.alpha_composite(t, (25, 17))
    a = np.asarray(im).copy()
    rnd = np.random.default_rng(3)
    a[..., 3] = (a[..., 3] * (rnd.random(a.shape[:2]) > 0.16) * 0.9).astype(np.uint8)  # «чернила» штампа
    return Image.fromarray(a)


def brackets_im(w, h, L=70, th=7) -> Image.Image:
    im = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = 20, 20, w + 20, h + 20
    for (x, y, sx, sy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        d.line([(x, y), (x + sx * L, y)], fill=(255, 255, 255, 235), width=th)
        d.line([(x, y), (x, y + sy * L)], fill=(255, 255, 255, 235), width=th)
    return K.soft_shadow(im, 6, 0.5, (0, 3), pad=10)


class Hooks:
    music = ROOT / "downloads/yt_music_fix_1119/noCID/drama_491632.mp3"
    music_db = -20

    def __init__(self, a, sp: dict = SPECIES):
        self.a, self.sp = a, sp
        cap = lambda s, sz=50: Spr(text_im(s, font("t_med", sz), shadow=0.7, sblur=10))
        self.cards = [Spr(card_im(sp, k)) for k in range(3)]
        self.stamp1, self.stamp2 = Spr(stamp_im(["РЕДКИЙ ВИД"])), Spr(stamp_im(["БОЛЬШЕ", "НЕ РЕДКИЙ"], (22, 140, 60)))
        self.br_face = self.br_down = Spr(brackets_im(400, 420))
        self.tag = Spr(text_im("НАБЛЮДЕНИЕ", font("t_bold", 26), fill=YEL + (255,), shadow=0.6, sblur=5, pad=8))
        self.caps = {k: cap(v) for k, v in dict(
            intro="Перед нами — редкий вид.", c1="Особь выходит к сородичам\nи подаёт сигнал",
            c2="Невероятно: она обещает\nнаучить их ИИ", fz="Замрите.\nОсобь почуяла телефон.",
            ph1="Осторожно приближается\nк ya.ru", ph2="Обычно здесь особь пугается.\nНо не сегодня.",
            ty="Тише… Она печатает вопрос.", fd="Решающий бросок —\nкнопка «Найти»", ans="Добыча получена:\nготовый ответ",
            evo="Эволюция прошла успешно", end="Вид больше не редкий.").items()}
        yy = torch.linspace(-1, 1, H, device=K.DEV)[:, None]
        xx = torch.linspace(-1, 1, W, device=K.DEV)[None]
        self.vig = (1 - 0.28 * ((xx ** 2 * 0.9 + yy ** 2 * 0.7).clamp(0, 1.4) / 1.4) ** 1.6)[..., None].half()

    def plan_kw(self):
        return dict(scale=0.8, top=450)

    def segments(self, P):
        return [("hold", 0.0, 4.3, "intro"), ("base", 0.0, 10.45), ("hold", 10.45, 2.5, "freeze"), ("base", 10.45, P.t_end),
                ("hold", P.t_end - 1 / FPS, 3.6, "outro")]

    # ---------- кадр ----------
    def _cap(self, fr, key, cy, a):
        s = self.caps[key]
        return overc(fr, s, 540, cy + 14 * (1 - eo(min(1, a * 1.5))), a)

    def overlay(self, fr, c, P):
        fr = fr * self.vig
        T, t = c.T, c.t
        if c.kind == "hold":
            g = 0.78 + 0.22 * max(0.0, 1 - c.i / 6)                      # стоп-кадр: вспышка затвора → чуть темнее и мягче цвет
            m = fr.mean(2, keepdim=True)
            fr = (fr * 0.75 + m * 0.25) * g + (255 * max(0.0, 1 - c.i / 4) * 0.5)
            s = c.i / FPS
            if c.name == "intro":
                fr = fr * min(1.0, s / 0.5)
                fr = overc(fr, self.br_face, 645, 345, min(1, s / 0.3), scale=1.25 - 0.25 * eo(s / 0.4))
                fr = over(fr, self.tag, 445 - 8, 555 + 8, min(1, s / 0.3))
                fr = self._cap(fr, "intro", 1440, win(s, 0.4, 4.3, 0.3, 0.2))
                fr = over(fr, self.cards[0], 150 - 40 + 900 * (1 - eo((s - 1.2) / 0.5)), 600, 1.0 if s > 1.2 else 0)
                if s > 2.6:
                    k = (s - 2.6) / 0.18
                    fr = overc(fr, self.stamp1, 690, 1240, min(1, k * 2), scale=1 + 0.8 * (1 - eo(k)), rot=-11)
            elif c.name == "freeze":
                fr = overc(fr, self.br_down, 560, 330, min(1, s / 0.25), scale=1.25 - 0.25 * eo(s / 0.35))
                fr = over(fr, self.tag, 360 - 8, 540 + 8, min(1, s / 0.3))
                fr = self._cap(fr, "fz", 1330, win(s, 0.25, 2.5, 0.25, 0.15))
            else:  # outro
                fr = over(fr, self.cards[0 if s < 1.3 else (1 if s < 1.7 else 2)], 150 - 40 + 900 * (1 - eo((s - 0.2) / 0.5)), 600,
                          1.0 if s > 0.2 else 0)
                if s > 2.2:
                    k = (s - 2.2) / 0.18
                    fr = overc(fr, self.stamp2, 700, 1270, min(1, k * 2), scale=1 + 0.8 * (1 - eo(k)), rot=-9)
                fr = self._cap(fr, "end", 1440, win(s, 2.4, 3.6, 0.3, 0.3))
        else:
            if 3.2 < t < 6.6:
                fr = self._cap(fr, "c1", 1360, win(t, 3.2, 6.6))
            elif 6.8 < t < 10.4:
                fr = self._cap(fr, "c2", 1360, win(t, 6.8, 10.4))
            elif 11.85 < t < 14.8:
                fr = self._cap(fr, "ph1", 320, win(t, 11.85, 14.8))
            elif 15.35 < t < 20.45:
                fr = self._cap(fr, "ph2", 700, win(t, 15.35, 20.45))
            elif 21.1 < t < P.t_find:
                fr = self._cap(fr, "ty", 330, win(t, 21.1, P.t_find))
            elif P.t_find + 0.1 < t < P.t_ans:
                fr = self._cap(fr, "fd", 320, win(t, P.t_find + 0.1, P.t_ans))
            elif P.t_full - 0.2 < t < P.t_out:
                fr = self._cap(fr, "ans", 320, win(t, P.t_full - 0.2, P.t_out, 0.2, 0.1))
            elif P.t_out + 0.4 < t:
                fr = self._cap(fr, "evo", 1360, win(t, P.t_out + 0.4, P.t_end + 1, 0.25, 0.2))
        # кинорамка
        fr[:104] *= 0.0
        fr[H - 104:] *= 0.0
        return fr

    # ---------- звук ----------
    def sfx_out(self, P, tm):
        i0, fz, out = tm.start("intro"), tm.start("freeze"), tm.start("outro")
        return [(i0 + 0.02, "shutter", 1.0), (i0 + 1.2, "paper", 1.0), (i0 + 2.6, "stamp", 0.9),
                (fz, "shutter", 1.0), (fz + 0.05, "whoosh", 0.4),
                (out, "shutter", 1.0), (out + 0.2, "paper", 1.0), (out + 1.3, "scribble", 0.8), (out + 2.2, "stamp", 0.9),
                (tm.T(P.t_full), "ding", 0.6)]

    def bed(self, total, P, tm):
        rnd = np.random.default_rng(11)
        x = K.snd("wind", rnd, total / K.SR) * 0.35
        for T0, d in ((0.0, 4.3), (tm.start("outro"), 3.6)):
            b = K.snd("birds", rnd, d)
            i = int(T0 * K.SR)
            x[i:i + len(b)] += b[:max(0, len(x) - i)] * 0.9
        return x


if __name__ == "__main__":
    K.main(Hooks, sys.argv)
