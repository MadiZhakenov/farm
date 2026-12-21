"""ES YA #7 «Инструкция по сборке»: обложка инструкции (линейная графика, «1 человек», «инструменты не нужны») → лист «Детали» —
буквы вопроса как детали с количеством → шаги-панели 1 «Открой ya.ru» · 2 «Напиши вопрос» (детали расходуются по мере набора) ·
3 «Найти» (пунктирная выноска на кнопку) → «Готово! Лишних деталей: 0» → финальная страница: буквы влетают в строку телефона.
Свой нейтральный стиль: чёрная линия на бумаге, номера в квадратах, YS Display. Переменные: вопрос (детали считаются сами),
«модель» инструкции (номер/название), цвет бумаги, музыка.
  python es_ya_core.py output/_work/es_ya/tests/ans_manual.json 0 output/_work/es_ya/tests/07_manual.mp4 --concept manual
"""
from __future__ import annotations

from collections import Counter

import numpy as np
from PIL import Image, ImageDraw

import es_ya_kit68 as K
from es_ya_core import FPS, H, W
from es_ya_kit68 import RED, BLK, WHT, SS, Tex, blit, e_back, e_io, e_out, font, put_text, scr2frame, shadowed, text_img, win

PAPER = (246, 244, 238)
INK = (24, 24, 26)
LW = 5


def letters(q: str):
    ch = [c.upper() for c in q if c.isalpha()]
    cnt = Counter(ch)
    order = list(dict.fromkeys(ch))
    return order, cnt, ch


def tile(c: str, n: int | None, s: int = 92, dim: bool = False) -> Image.Image:
    """Деталь-буква: квадрат с толстой линией, буква, «×n» снизу."""
    h = s + (40 if n is not None else 0)
    ss = SS(s + 8, h + 8)
    col = (170, 170, 170) if dim else INK
    with ss as (im, d, k):
        d.rounded_rectangle((4 * k, 4 * k, (s + 4) * k, (s + 4) * k), radius=12 * k, fill=(255, 255, 255, 255), outline=col, width=4 * k)
        d.text(((s / 2 + 4) * k, (s / 2 + 6) * k), c, font=font("heavy", int(s * 0.62 * k)), fill=col, anchor="mm")
        if n is not None:
            d.text(((s / 2 + 4) * k, (s + 26) * k), f"×{n}", font=font("bold", int(30 * k)), fill=RED if not dim else col, anchor="mm")
    return ss.out


def picto(kind: str, s: int = 110) -> Image.Image:
    """Линейные пиктограммы в своём стиле."""
    ss = SS(s, s)
    with ss as (im, d, k):
        S = s * k; lw = int(0.05 * S)
        if kind == "tap":   # телефон + касание
            d.rounded_rectangle((0.25 * S, 0.05 * S, 0.68 * S, 0.95 * S), radius=0.09 * S, outline=INK, width=lw)
            d.rounded_rectangle((0.33 * S, 0.32 * S, 0.6 * S, 0.42 * S), radius=0.05 * S, outline=RED, width=int(lw * 0.8))
            for r in (0.08, 0.15):
                d.arc((0.62 * S - r * S, 0.37 * S - r * S, 0.62 * S + r * S, 0.37 * S + r * S), -60, 60, fill=INK, width=int(lw * 0.8))
        elif kind == "pen":
            d.line([(0.2 * S, 0.8 * S), (0.75 * S, 0.25 * S)], fill=INK, width=int(0.14 * S))
            d.line([(0.22 * S, 0.78 * S), (0.73 * S, 0.27 * S)], fill=(255, 255, 255), width=int(0.06 * S))
            d.polygon([(0.12 * S, 0.88 * S), (0.16 * S, 0.72 * S), (0.28 * S, 0.84 * S)], fill=INK)
            d.line([(0.12 * S, 0.94 * S), (0.85 * S, 0.94 * S)], fill=RED, width=lw)
        elif kind == "find":
            d.ellipse((0.12 * S, 0.12 * S, 0.62 * S, 0.62 * S), outline=INK, width=int(lw * 1.3))
            d.line([(0.55 * S, 0.55 * S), (0.88 * S, 0.88 * S)], fill=INK, width=int(0.1 * S))
        elif kind == "man":   # человечек (свой: голова-круг, корпус-капсула)
            d.ellipse((0.38 * S, 0.04 * S, 0.62 * S, 0.28 * S), outline=INK, width=lw)
            d.rounded_rectangle((0.33 * S, 0.33 * S, 0.67 * S, 0.68 * S), radius=0.1 * S, outline=INK, width=lw)
            d.line([(0.42 * S, 0.68 * S), (0.4 * S, 0.95 * S)], fill=INK, width=lw)
            d.line([(0.58 * S, 0.68 * S), (0.6 * S, 0.95 * S)], fill=INK, width=lw)
        elif kind == "happy":
            d.ellipse((0.38 * S, 0.12 * S, 0.62 * S, 0.36 * S), outline=INK, width=lw)
            d.arc((0.44 * S, 0.2 * S, 0.56 * S, 0.3 * S), 20, 160, fill=INK, width=int(lw * 0.7))
            d.rounded_rectangle((0.35 * S, 0.4 * S, 0.65 * S, 0.72 * S), radius=0.09 * S, outline=INK, width=lw)
            d.line([(0.36 * S, 0.45 * S), (0.16 * S, 0.12 * S)], fill=INK, width=lw)
            d.line([(0.64 * S, 0.45 * S), (0.84 * S, 0.12 * S)], fill=INK, width=lw)
            d.line([(0.44 * S, 0.72 * S), (0.42 * S, 0.96 * S)], fill=INK, width=lw)
            d.line([(0.56 * S, 0.72 * S), (0.58 * S, 0.96 * S)], fill=INK, width=lw)
        elif kind == "notools":
            d.line([(0.25 * S, 0.75 * S), (0.62 * S, 0.38 * S)], fill=INK, width=int(0.07 * S))
            d.rounded_rectangle((0.56 * S, 0.14 * S, 0.86 * S, 0.44 * S), radius=0.06 * S, outline=INK, width=lw)
            d.ellipse((0.06 * S, 0.06 * S, 0.94 * S, 0.94 * S), outline=RED, width=int(lw * 1.2))
            d.line([(0.2 * S, 0.8 * S), (0.8 * S, 0.2 * S)], fill=RED, width=int(lw * 1.2))
        elif kind == "check":
            d.line([(0.15 * S, 0.52 * S), (0.4 * S, 0.77 * S), (0.86 * S, 0.24 * S)], fill=RED, width=int(0.12 * S), joint="curve")
    return ss.out


def panel(num: str | None, text: str, pic: str | None, w: int = 800, h: int = 140) -> Image.Image:
    """Панель шага: бумага, чёрная рамка, номер в чёрном квадрате, пиктограмма, подпись."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w - 1, h - 1), fill=(*PAPER, 255), outline=INK, width=LW)
    x = 0
    if num:
        d.rectangle((0, 0, h - 1, h - 1), fill=INK)
        put_text(im, (h // 2, h // 2 + 4), num, font("heavy", 96), WHT, anchor="mm")
        x = h
    if pic:
        im.alpha_composite(picto(pic, 104), (x + 18, (h - 104) // 2))
        x += 140
    f = font("heavy", 54)
    while K.tsize(text, f, 2)[0] > w - x - 40:
        f = font("heavy", f.size - 2)
    put_text(im, (x + 18, h // 2), text, f, INK, anchor="lm", spacing=2)
    return shadowed(im, r=12, off=(0, 6), op=0.35, pad=24)


class Hooks:
    music = K.MUSIC / "lofi_568156.mp3"
    music_db = -24

    def __init__(self, a: dict):
        self.a = a
        self.order, self.cnt, self.chars = letters(a["q"])
        self.model = f"«ВОПРОС-{a.get('i', 112):03d}»" if isinstance(a.get("i"), int) else "«ВОПРОС-112»"
        self.ready = False
        self._tray: dict = {}
        from es_ya_phone import typing_plan
        self._plan = typing_plan(a["q"])

    def _build(self, P):
        if self.ready:
            return
        self.ready = True
        self.t_paper = K.full_tex(PAPER)
        # обложка
        cov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(cov)
        d.rectangle((150, 230, 930, 1520), outline=INK, width=6)
        put_text(cov, (190, 280), "ИНСТРУКЦИЯ\nПО СБОРКЕ", font("heavy", 96), INK, spacing=0)
        put_text(cov, (194, 500), f"Модель {self.model}", font("bold", 44), RED)
        d.line((190, 580, 890, 580), fill=INK, width=4)
        self.t_cover_txt = Tex(cov)
        ss = SS(420, 640)
        with ss as (im, dd, k):
            dd.rounded_rectangle((20 * k, 10 * k, 400 * k, 630 * k), radius=60 * k, outline=INK, width=8 * k)
            dd.rounded_rectangle((150 * k, 36 * k, 270 * k, 64 * k), radius=14 * k, fill=INK)
            dd.text((210 * k, 230 * k), "Я", font=font("heavy", 120 * k), fill=RED, anchor="mm")
            dd.rounded_rectangle((60 * k, 320 * k, 360 * k, 390 * k), radius=35 * k, outline=RED, width=6 * k)
            for i in range(4):
                dd.line(((70 + i * 0) * k, (440 + i * 40) * k, (350 - i * 50) * k, (440 + i * 40) * k), fill=(150, 150, 150), width=8 * k)
        self.t_cover_phone = Tex(ss.out)
        self.t_cover_icons = [Tex(self._icon_lbl("man", "×1")), Tex(self._icon_lbl("notools", "не нужны"))]
        # детали
        self.t_parts_card = Tex(self._parts_card())
        self.t_tiles = [Tex(tile(c, self.cnt[c])) for c in self.order]
        # шаги
        self.t_p1 = Tex(panel("1", "Открой ya.ru", "tap"))
        self.t_p3 = Tex(panel("3", "Нажми «Найти»", "find"))
        self.t_done = Tex(panel(None, "Готово! Лишних деталей: 0", "check"))
        self.t_side = Tex(self._side())
        self.t_end = Tex(self._end_panel())
        # выноска на кнопку «Найти»
        ss = SS(300, 190)
        with ss as (im, dd, k):
            n = 36
            for i in range(n):
                if i % 2 == 0:
                    dd.arc((8 * k, 8 * k, 292 * k, 182 * k), i * 360 / n, (i + 1) * 360 / n, fill=(255, 204, 0), width=8 * k)
        self.t_ring = Tex(ss.out)
        bd = SS(84, 84)
        with bd as (im, dd, k):
            dd.rectangle((0, 0, 84 * k, 84 * k), fill=(255, 204, 0))
            dd.text((42 * k, 46 * k), "3", font=font("heavy", 64 * k), fill=INK, anchor="mm")
        self.t_badge3 = Tex(bd.out)
        # финал
        self.t_small = {c: Tex(tile(c, None, 58)) for c in self.order}
        self.t_fin_txt = Tex(text_img("Сборка\nзавершена", font("heavy", 100), INK, spacing=0))
        self.t_fin_sub = Tex(text_img("Инструкция: ya.ru", font("bold", 50), RED))
        self.t_check_big = Tex(picto("check", 200))

    def _icon_lbl(self, pic, lbl):
        im = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
        im.alpha_composite(picto(pic, 130), (85, 0))
        put_text(im, (150, 170), lbl, font("bold", 40), INK, anchor="mm")
        return im

    def _parts_card(self):
        n = len(self.order)
        cols = 6
        rows = (n + cols - 1) // cols
        w, h = 760, 140 + rows * 150 + 20
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, w - 1, h - 1), fill=(*PAPER, 255), outline=INK, width=LW)
        d.rectangle((0, 0, w - 1, 110), fill=INK)
        put_text(im, (34, 56), "ДЕТАЛИ", font("heavy", 64), WHT, anchor="lm")
        put_text(im, (w - 34, 56), f"{len(self.chars)} шт.", font("bold", 46), (255, 204, 0), anchor="rm")
        self.parts_geom = (w, h, cols)
        return shadowed(im, r=14, off=(0, 8), op=0.4, pad=24)

    def _side(self):
        w, h = 240, 250
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, w - 1, h - 1), fill=(*PAPER, 255), outline=INK, width=LW)
        d.rectangle((0, 0, 84, 84), fill=INK)
        put_text(im, (42, 46), "2", font("heavy", 64), WHT, anchor="mm")
        im.alpha_composite(picto("pen", 110), (110, 8))
        put_text(im, (w // 2, 180), "Напиши\nвопрос", font("heavy", 42), INK, anchor="mm", spacing=0, align="center")
        return shadowed(im, r=10, off=(0, 5), op=0.35, pad=20)

    def _end_panel(self):
        w, h = 760, 230
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, w - 1, h - 1), fill=(*PAPER, 255), outline=INK, width=LW)
        im.alpha_composite(picto("happy", 190), (30, 20))
        put_text(im, (250, 80), "Сборка завершена", font("heavy", 58), INK, anchor="lm")
        put_text(im, (250, 155), "ИИ собран и работает", font("tmed", 40), (90, 90, 90), anchor="lm")
        return shadowed(im, r=14, off=(0, 8), op=0.4, pad=24)

    def tray(self, n: int) -> Tex:
        """Верхняя полоса при наборе: панель «2», детали с остатком (n набранных символов вопроса)."""
        if n in self._tray:
            return self._tray[n]
        used = Counter(c.upper() for c in self.a["q"][:n] if c.isalpha())
        w, h = 800, 162
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, w - 1, h - 1), fill=(*PAPER, 255), outline=INK, width=LW)
        d.rectangle((0, 0, h - 1, h - 1), fill=INK)
        put_text(im, (h // 2, h // 2 + 4), "2", font("heavy", 96), WHT, anchor="mm")
        put_text(im, (h + 18, 30), "Собери вопрос из деталей", font("bold", 32), INK, anchor="lm")
        m = len(self.order)
        per = (m + 1) // 2
        s = 50
        for i, c in enumerate(self.order):
            left = self.cnt[c] - used[c]
            r, j = divmod(i, per)
            x, y = h + 18 + j * (s + 18), 50 + r * (s + 6)
            t = tile(c, None, s - 8, dim=left <= 0).resize((s, s))
            im.alpha_composite(t, (x, y))
            if left > 0 and self.cnt[c] > 1:
                d.text((x + s + 3, y + s), str(left), font=font("heavy", 22), fill=RED, anchor="lb")
        tex = Tex(shadowed(im, r=12, off=(0, 6), op=0.35, pad=24))
        self._tray[n] = tex
        return tex

    # ---------- API основы ----------
    def plan_kw(self):
        return dict(scale=0.84, top=380)

    def pre_s(self, P):
        return 2.4

    def post_s(self, P):
        return 2.4

    def pre_frames(self, P):
        self._build(P)
        for f in range(int(round(2.4 * FPS))):
            t = f / FPS
            fr = self.t_paper.prem.clone()
            blit(fr, self.t_cover_txt, 0, 30 * (1 - e_out(t / 0.4)), al=e_out(t / 0.3), name="man_cover")
            blit(fr, self.t_cover_phone, W / 2, 640 + 80 * (1 - e_back((t - 0.25) / 0.5)), al=e_out((t - 0.25) / 0.3), anchor="tc")
            for i, ic in enumerate(self.t_cover_icons):
                ta = 0.8 + i * 0.25
                blit(fr, ic, 250 + i * 340, 1300, al=e_out((t - ta) / 0.2), s=0.5 + 0.5 * e_back((t - ta) / 0.35), anchor="tc", name=f"man_ic{i}")
            if t > 2.05:   # перелистывание: страница уезжает влево
                k = e_io((t - 2.05) / 0.35)
                sh = int(W * k)
                fr2 = fr.clone() * 0 + 12
                if sh < W:
                    fr2[:, :W - sh] = fr[:, sh:]
                fr = fr2
            yield fr

    def post_frames(self, P):
        rnd = np.random.default_rng(7)
        q = self.a["q"]
        # куда летят буквы: строка внутри телефона в центре
        pos = [(c, rnd.uniform(160, 920), rnd.uniform(260, 1500)) for c in q if c.isalpha()]
        for f in range(int(round(2.4 * FPS))):
            t = f / FPS
            fr = self.t_paper.prem.clone()
            blit(fr, self.t_cover_phone, W / 2, 560, s=1.15, anchor="tc")
            n = len(pos)
            for i, (c, x0, y0) in enumerate(pos):
                u = e_io((t - i * 0.025) / 0.6)
                x1, y1 = 250 + (i % 12) * 48, 900 + (i // 12) * 58
                if u < 1:
                    blit(fr, self.t_small[c.upper()], x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, s=1 - 0.25 * u, anchor="c")
                else:
                    blit(fr, self.t_small[c.upper()], x1, y1, s=0.75, anchor="c")
            blit(fr, self.t_fin_txt, W / 2, 230, al=e_out((t - 0.9) / 0.25), anchor="tc", name="man_fin")
            blit(fr, self.t_fin_sub, W / 2, 1360, al=e_out((t - 1.2) / 0.25), anchor="tc", name="man_finsub")
            blit(fr, self.t_check_big, 820, 620, s=0.3 + 0.7 * e_back((t - 1.0) / 0.35), al=e_out((t - 1.0) / 0.15), anchor="c")
            yield fr

    def overlay(self, t, fr, P):
        self._build(P)
        # лист «Детали» поверх пиджака
        if 3.0 < t < 10.4:
            w, h, cols = self.parts_geom
            k_out = e_io((t - 9.85) / 0.4)
            x0 = 160 + 1100 * k_out
            y0 = 620 + 900 * (1 - e_out((t - 3.0) / 0.45))
            blit(fr, self.t_parts_card, x0 - 24, y0 - 24, name="man_parts" if 4 < t < 9.5 else None)
            for i, tt in enumerate(self.t_tiles):
                ta = 3.6 + i * 0.16
                if t > ta:
                    r, c = divmod(i, cols)
                    blit(fr, tt, x0 + 28 + c * 120 + 50, y0 + 130 + r * 150 + 66, s=0.3 + 0.7 * e_back((t - ta) / 0.3), al=e_out((t - ta) / 0.15),
                         anchor="c")
        top = 214
        if 11.0 < t < 14.95:
            blit(fr, self.t_p1, W / 2, top - 24 - 220 * (1 - e_back((t - 11.0) / 0.4)), al=win(t, 11.0, 14.95, 0.12, 0.2), anchor="tc",
                 name="man_p1")
        if 16.4 < t < 20.7:
            blit(fr, self.t_side, 130, 200, al=win(t, 16.4, 20.7, 0.25, 0.25), s=0.6 + 0.4 * e_back((t - 16.4) / 0.4), name="man_side")
        if 20.75 < t < P.t_find:
            f = int((t - P.t_type) * FPS)
            n = 0 if t < P.t_type else self._plan[min(f, len(self._plan) - 1)]
            blit(fr, self.tray(n), W / 2, top - 24 - 220 * (1 - e_back((t - 20.75) / 0.4)), anchor="tc", name="man_tray")
        if P.t_find <= t < P.t_ans:
            blit(fr, self.t_p3, W / 2, top - 24, s=0.9 + 0.1 * e_back((t - P.t_find) / 0.3), anchor="tc", name="man_p3")
            bx, by = scr2frame(P, 840, 226)
            k = e_back((t - P.t_find) / 0.35)
            if t < P.t_find + 1.3:
                blit(fr, self.t_ring, bx, by, s=0.84 * (0.5 + 0.5 * k), al=e_out((t - P.t_find) / 0.15), anchor="c")
                blit(fr, self.t_badge3, bx - 150, by - 70, s=0.5 + 0.5 * k, al=e_out((t - P.t_find) / 0.15), anchor="c")
        if P.t_ans <= t < P.t_out:
            blit(fr, self.t_done, W / 2, top - 24, s=0.7 + 0.3 * e_back((t - P.t_ans) / 0.35), al=win(t, P.t_ans, P.t_out, 0.1, 0.2), anchor="tc",
                 name="man_done")
        if t > P.t_out + 0.4:
            blit(fr, self.t_end, W / 2, 1010 + 600 * (1 - e_out((t - P.t_out - 0.4) / 0.4)), anchor="tc", name="man_end")
        return fr

    def extra_sfx(self, P):
        rnd = np.random.default_rng(7)
        o = P.off
        ev = [(0.05, K.paper(rnd)), (0.3, "pop"), (0.8, "tick"), (1.05, "tick"), (2.05, K.paper(rnd, 0.45))]
        ev += [(o + 3.0, K.paper(rnd)), (o + 9.85, K.paper(rnd))] + [(o + 3.6 + i * 0.16, "tick") for i in range(len(self.order))]
        ev += [(o + 11.0, K.pen(rnd)), (o + 16.4, K.pen(rnd)), (o + 20.75, K.paper(rnd, 0.3)), (o + P.t_find, K.pen(rnd, 0.35)),
               (o + P.t_ans, "ding"), (o + P.t_out + 0.4, K.paper(rnd)), (o + P.t_end, K.paper(rnd, 0.45))]
        ev += [(o + P.t_end + 0.1 + i * 0.025, "tick") for i in range(0, len(self.chars), 3)] + [(o + P.t_end + 1.0, "ding")]
        return ev
