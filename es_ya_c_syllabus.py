"""ES YA #48 «Программа курса»: силлабус-графика, модули отмечаются по ходу ролика.

Крупная карточка «Программа курса» на Егоре (после «подготовили курс»), на телефонных частях — компактный степпер сверху
(ya.ru → Вопрос → Экзамен «Найти»), модули отмечаются галочкой в момент события, экзамен — штамп «СДАНО».
В финале («Поздравляю») карточка снова на Егоре, все модули отмечены, «Программа пройдена».
Переменные: вопрос, заголовок курса, цветовая схема карточки (белая / тёмная / жёлтая), подписи длительностей.
  python es_ya_core.py output/_work/es_ya/tests/ans_syllabus.json 0 output/_work/es_ya/tests/48_syllabus.mp4 --concept syllabus
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from es_ya_core import ROOT, DEV, H, W, ease, sfx

FD = ROOT / "fonts/ys_yandex"
RED, YEL = (252, 63, 29), (255, 204, 0)


def fnt(w: str, s: int):
    return ImageFont.truetype(str(FD / f"4_{w}.woff2"), s)


def tt(img: Image.Image) -> torch.Tensor:
    return torch.from_numpy(np.asarray(img.convert("RGBA"))).to(DEV).half()


def blend(fr, t, x, y, a=1.0, scale=1.0):
    if a <= 0.003:
        return fr
    if abs(scale - 1) > 1e-3:
        h, w = max(1, int(t.shape[0] * scale)), max(1, int(t.shape[1] * scale))
        x, y = x + (t.shape[1] - w) / 2, y + (t.shape[0] - h) / 2
        t = F.interpolate(t.permute(2, 0, 1)[None].float(), size=(h, w), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
    h, w = t.shape[:2]
    x, y = int(round(x)), int(round(y))
    y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    s = t[y0 - y:y1 - y, x0 - x:x1 - x]
    al = s[..., 3:4] / 255 * a
    fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - al) + s[..., :3] * al
    return fr


def shadow_card(w, h, r, fill, sh=0.45, pad=40):
    im = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((pad, pad + 12, pad + w, pad + h + 12), r, fill=int(255 * sh))
    m = m.filter(ImageFilter.GaussianBlur(18))
    im.putalpha(m)
    ImageDraw.Draw(im).rounded_rectangle((pad, pad, pad + w, pad + h), r, fill=fill)
    return im, pad


def check_tile(d=58, col=RED, mark=(255, 255, 255)):
    s = 4
    im = Image.new("RGBA", (d * s, d * s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse((0, 0, d * s - 1, d * s - 1), fill=col)
    dr.line([(d * s * .27, d * s * .52), (d * s * .44, d * s * .68), (d * s * .74, d * s * .34)], fill=mark, width=int(d * s * .11), joint="curve")
    return im.resize((d, d), Image.LANCZOS)


MODS = [("МОДУЛЬ 1", "Открыть ya.ru", "5 сек"), ("МОДУЛЬ 2", "Задать вопрос", "10 сек"), ("ИТОГОВЫЙ ЭКЗАМЕН", "«Найти»", "1 нажатие")]


class Hooks:
    music = ROOT / "downloads/yt_music_fix_1119/noCID/house_614889.mp3"
    music_db = -23

    def __init__(self, a):
        self.a = a
        self._ready = False

    def _init(self):  # графика — уже внутри gpu_slot (не держим видеопамять в очереди)
        if self._ready:
            return
        self._ready = True
        # --- большая карточка 800×500 ---
        cw, ch = 800, 520
        im, pad = shadow_card(cw, ch, 40, (255, 255, 255, 255))
        dr = ImageDraw.Draw(im)
        ox, oy = pad, pad
        dr.text((ox + 48, oy + 40), "ПРОГРАММА КУРСА", font=fnt("text-bold", 28), fill=RED)
        dr.text((ox + 48, oy + 78), "Работа с ИИ", font=fnt("display-heavy", 62), fill=(10, 10, 12))
        self.rows_y = []
        for i, (k, name, dur) in enumerate(MODS):
            y = oy + 182 + i * 106
            self.rows_y.append(y)
            dr.line((ox + 48, y - 14, ox + cw - 48, y - 14), fill=(232, 232, 236), width=2)
            dr.ellipse((ox + 48, y + 14, ox + 48 + 58, y + 14 + 58), outline=(200, 200, 206), width=4)
            num = str(i + 1) if i < 2 else "★"
            f = fnt("display-bold", 30)
            tw = dr.textlength(num, font=f)
            dr.text((ox + 48 + 29 - tw / 2, y + 26), num, font=f, fill=(150, 150, 156))
            dr.text((ox + 132, y + 6), k, font=fnt("text-bold", 24), fill=(140, 140, 146))
            dr.text((ox + 132, y + 36), name, font=fnt("display-bold", 42), fill=(10, 10, 12))
            f2 = fnt("text-medium", 30)
            dr.text((ox + cw - 48 - dr.textlength(dur, font=f2), y + 44), dur, font=f2, fill=(120, 120, 126))
        self.card = tt(im)
        self.card_pad = pad
        self.card_xy = (140 - pad, 860 - pad)
        self.chk = tt(check_tile(58))
        # штамп «СДАНО»
        st = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
        d2 = ImageDraw.Draw(st)
        d2.rounded_rectangle((6, 6, 294, 114), 18, outline=RED, width=8)
        f = fnt("display-heavy", 64)
        d2.text((150 - d2.textlength("СДАНО", font=f) / 2, 20), "СДАНО", font=f, fill=RED)
        self.stamp = tt(st.rotate(-12, expand=True, resample=Image.BICUBIC))
        # плашка «Программа пройдена»
        ft = Image.new("RGBA", (800, 90), (0, 0, 0, 0))
        d3 = ImageDraw.Draw(ft)
        d3.rounded_rectangle((0, 0, 800, 90), 30, fill=RED)
        f = fnt("display-bold", 44)
        s = "Программа пройдена"
        d3.text((400 - d3.textlength(s, font=f) / 2, 18), s, font=f, fill=(255, 255, 255))
        self.done = tt(ft)
        # --- компактный степпер 800×130 ---
        bw, bh = 800, 132
        b = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        d4 = ImageDraw.Draw(b)
        d4.rounded_rectangle((0, 0, bw, bh), 34, fill=(16, 16, 20, 215))
        self.nx = [110, 400, 690]
        d4.line((self.nx[0], 44, self.nx[2], 44), fill=(70, 70, 76), width=6)
        labels = ["ya.ru", "Вопрос", "Экзамен «Найти»"]
        for i, x in enumerate(self.nx):
            d4.ellipse((x - 24, 20, x + 24, 68), fill=(16, 16, 20), outline=(120, 120, 126), width=4)
            f = fnt("display-bold", 24)
            n = str(i + 1) if i < 2 else "★"
            d4.text((x - d4.textlength(n, font=f) / 2, 29), n, font=f, fill=(170, 170, 176))
            f = fnt("text-medium", 28)
            d4.text((x - d4.textlength(labels[i], font=f) / 2, 82), labels[i], font=f, fill=(235, 235, 240))
        self.band = tt(b)
        self.bchk = tt(check_tile(48))
        ring = Image.new("RGBA", (76, 76), (0, 0, 0, 0))
        ImageDraw.Draw(ring).ellipse((3, 3, 73, 73), outline=YEL, width=5)
        self.ring = tt(ring)
        # модуль 2 крупно на средней части (Егор сверху, телефон снизу)

    def plan_kw(self):
        self._init()
        return dict(scale=0.86, top=352)

    def times(self, P):
        return [12.6, P.t_find + 0.95, P.t_full]  # ya.ru открыт · вопрос набран/нажата «Найти» · ответ готов

    def overlay(self, t, fr, P):
        T = self.times(P)
        # большая карточка: 5.9–11.5 и финал
        show = None
        if 5.9 <= t < 11.75:
            show = (ease((t - 5.9) / 0.4), ease((11.75 - t) / 0.25))
        elif t >= P.t_out + 0.35:
            show = (ease((t - P.t_out - 0.35) / 0.4), 1.0)
        if show:
            k = min(show)
            x, y = self.card_xy
            fr = blend(fr, self.card, x, y + (1 - show[0]) * 260, a=k)
            for i in range(3):
                ti = T[i] if t < P.t_out else P.t_out + 0.6 + i * 0.22
                if t >= ti:
                    p = (t - ti) / 0.22
                    sc = 1.0 + 0.35 * np.sin(np.pi * min(1, p)) if p < 1 else 1.0
                    fr = blend(fr, self.chk, 140 + 48, self.rows_y[i] - self.card_pad + 860 + 14 + (1 - show[0]) * 260, a=k, scale=sc)
            ts = T[2] + 0.35 if t < P.t_out else P.t_out + 1.25
            if t >= ts:
                p = min(1, (t - ts) / 0.18)
                fr = blend(fr, self.stamp, 600, 860 + self.rows_y[2] - self.card_pad - 34, a=k * p, scale=1.6 - 0.6 * p)
            if t >= P.t_out + 1.6:
                p = ease((t - P.t_out - 1.6) / 0.3)
                fr = blend(fr, self.done, 140, 1400 + (1 - p) * 40, a=p)
        # степпер сверху / в середине
        band_y = None
        if 11.75 <= t < 14.88 or P.t_type - 0.25 <= t < P.t_out:
            a_in = ease((t - (11.75 if t < 14.88 else P.t_type - 0.25)) / 0.3)
            a_out = ease(((14.88 if t < 14.88 else P.t_out) - t) / 0.2)
            band_y, ba = 205, min(a_in, a_out)
        elif 15.2 <= t < 20.5:
            band_y, ba = 690, min(ease((t - 15.2) / 0.3), ease((20.5 - t) / 0.2))
        if band_y is not None:
            fr = blend(fr, self.band, 140, band_y + (1 - ba) * -30, a=ba)
            done = [t >= T[i] for i in range(3)]
            # линия прогресса между узлами
            for i in range(2):
                if t >= T[i]:
                    p = ease((t - T[i]) / 0.4)
                    x0, x1 = 140 + self.nx[i] + 24, 140 + self.nx[i] + 24 + (self.nx[i + 1] - self.nx[i] - 48) * p
                    y0 = int(band_y + (1 - ba) * -30 + 41)
                    fr[y0:y0 + 6, int(x0):int(x1)] = fr[y0:y0 + 6, int(x0):int(x1)] * (1 - ba) + torch.tensor(RED, device=DEV, dtype=fr.dtype) * ba
            cur = next((i for i in range(3) if not done[i]), None)
            if cur is not None:
                pulse = 0.55 + 0.45 * np.sin(t * 7)
                fr = blend(fr, self.ring, 140 + self.nx[cur] - 38, band_y + (1 - ba) * -30 + 44 - 38, a=ba * pulse)
            for i in range(3):
                if done[i]:
                    p = (t - T[i]) / 0.22
                    sc = 1.0 + 0.4 * np.sin(np.pi * min(1, p)) if p < 1 else 1.0
                    fr = blend(fr, self.bchk, 140 + self.nx[i] - 24, band_y + (1 - ba) * -30 + 20, a=ba, scale=sc)
        return fr

    def extra_sfx(self, P):
        o = P.off
        T = self.times(P)
        rnd = np.random.default_rng(3)
        thud = sfx("boom", rnd)[: int(0.5 * 48000)] * 0.55
        ev = [(o + 5.9, "whoosh"), (o + T[0], "pop"), (o + T[0] + 0.05, "tick"), (o + T[1], "pop"), (o + T[2] + 0.05, "pop"),
              (o + T[2] + 0.35, thud), (o + P.t_out + 0.35, "whoosh")]
        ev += [(o + P.t_out + 0.6 + i * 0.22, "pop") for i in range(3)] + [(o + P.t_out + 1.25, thud), (o + P.t_out + 1.6, "ding")]
        return ev
