"""ES YA #6 «Кулинарное шоу»: заставка шоу (скатерть в клетку, тарелка с клошем) → карточка «Нам понадобится» → шаги рецепта
→ клош накрывает телефон на «Готовлю ответ…» и поднимается на ответе («подача блюда», звонок на раздаче) → «Приятного аппетита!»
→ финальная карточка рецепта.  Переменные: блюдо (вопрос из темы «Ужин из того, что есть»), цвет скатерти, музыка, подписи-количества.
  python es_ya_core.py output/_work/es_ya/tests/ans_cooking.json 0 output/_work/es_ya/tests/06_cooking.mp4 --concept cooking
"""
from __future__ import annotations

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_kit68 as K
from es_ya_core import FPS, H, W
from es_ya_kit68 import RED, YEL, BLK, WHT, SS, Tex, blit, e_back, e_io, e_out, font, put_text, scr2frame, shadowed, text_img, win

CREAM = (255, 247, 232)
DISH = {  # вопрос → название блюда на титрах (переменная концепции)
    "Что приготовить на ужин, если в холодильнике только картошка и лук": "Ужин из картошки и лука",
    "Как приготовить сырники, чтобы не разваливались": "Сырники, которые не разваливаются",
    "Как пожарить картошку с хрустящей корочкой": "Картошка с корочкой",
}
QTY = [("Телефон", "1 шт."), ("ya.ru", "1 вкладка"), ("Вопрос", "по вкусу")]


def gingham(w: int, h: int, cell: int = 64, col=RED, base=CREAM) -> Image.Image:
    a = np.zeros((h, w, 3), np.float32) + np.array(base, np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    sy, sx = (yy // cell) % 2 == 0, (xx // cell) % 2 == 0
    c = np.array(col, np.float32)
    a[sy] = a[sy] * 0.55 + c * 0.45
    a[sx] = a[sx] * 0.55 + c * 0.45
    return Image.fromarray(a.clip(0, 255).astype(np.uint8)).convert("RGBA")


class Hooks:
    music = K.MUSIC / "funk_527077.mp3"
    music_db = -23

    def __init__(self, a: dict):
        self.a = a
        self.dish = DISH.get(a["q"], "Блюдо дня")
        self.ready = False

    # ---------- графика (один раз) ----------
    def _build(self, P):
        if self.ready:
            return
        self.ready = True
        # клош
        w = 820; h = int(w * 0.66)
        ss = SS(w, h + 40)
        with ss as (im, d, k):
            cx, base_y = w * k / 2, (h - 10) * k
            R = w * k * 0.46
            dome = Image.new("L", im.size, 0)
            ImageDraw.Draw(dome).pieslice((cx - R, base_y - R * 1.05, cx + R, base_y + R * 1.05), 180, 360, fill=255)
            g = np.linspace(0, 1, im.size[1])[:, None, None]
            top, bot = np.array([248, 249, 252], np.float32), np.array([140, 143, 152], np.float32)
            col = top * (1 - g) + bot * g
            xs = np.linspace(-1, 1, im.size[0])[None, :, None]
            col = col * (1.06 - 0.28 * xs ** 2)
            layer = Image.fromarray(col.clip(0, 255).astype(np.uint8)).convert("RGBA")
            layer.putalpha(dome)
            im.alpha_composite(layer)
            d.arc((cx - R * 0.8, base_y - R * 0.92, cx + R * 0.55, base_y + R * 0.7), 205, 255, fill=(255, 255, 255, 235), width=int(16 * k))
            d.rounded_rectangle((cx - R * 1.07, base_y - 6 * k, cx + R * 1.07, base_y + 24 * k), radius=14 * k, fill=(196, 198, 204, 255),
                                outline=(118, 120, 128, 255), width=2 * k)
            d.ellipse((cx - 36 * k, base_y - R * 1.05 - 52 * k, cx + 36 * k, base_y - R * 1.05 + 14 * k), fill=(214, 216, 222, 255),
                      outline=(128, 130, 138, 255), width=3 * k)
        self.cloche_img = shadowed(ss.out, r=18, off=(0, 14), op=0.45)
        self.t_cloche = Tex(self.cloche_img)
        # пар
        self.t_steam = []
        for i in range(3):
            s2 = SS(70, 220)
            with s2 as (im, d, k):
                pts = [(35 * k + 18 * k * np.sin(j / 7 + i * 1.7), (210 - j * 3) * k) for j in range(68)]
                d.line(pts, fill=(255, 255, 255, 200), width=10 * k, joint="curve")
            self.t_steam.append(Tex(s2.out))
        # искры
        s3 = SS(90, 90)
        with s3 as (im, d, k):
            c = 45 * k
            d.polygon([(c, 0), (c + 10 * k, c - 10 * k), (90 * k, c), (c + 10 * k, c + 10 * k), (c, 90 * k), (c - 10 * k, c + 10 * k), (0, c),
                       (c - 10 * k, c - 10 * k)], fill=(*YEL, 255))
        self.t_spark = Tex(s3.out)
        # плашка шоу (угол)
        bug = Image.new("RGBA", (300, 104), (0, 0, 0, 0))
        dd = ImageDraw.Draw(bug)
        dd.rounded_rectangle((0, 0, 299, 103), 22, fill=(*CREAM, 245))
        g = gingham(300, 26, 13)
        m = Image.new("L", (300, 104), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, 299, 103), 22, fill=255)
        bug.paste(g, (0, 0), m.crop((0, 0, 300, 26)))
        self._hat(bug, 16, 34, 56)
        put_text(bug, (82, 38), "КУЛИНАРНОЕ", font("heavy", 29), RED)
        put_text(bug, (82, 68), "ШОУ · выпуск 1", font("tmed", 24), BLK)
        self.t_bug = Tex(shadowed(bug, r=10, off=(0, 5), op=0.35, pad=20))
        # карточка «Нам понадобится»
        self.t_ing = self._ingredients()
        # шаги (верхняя полоса)
        self.t_steps = [self._step(n, s) for n, s in [(1, "Берём телефон,\nоткрываем ya.ru"), (2, "Пишем вопрос —\nэто наш рецепт"),
                                                      (3, "Жмём «Найти»\nи накрываем крышкой")]]
        self.t_cook = self._banner("ГОТОВИТСЯ…", "ИИ уже у плиты", YEL, BLK)
        self.t_serve = self._banner("ПОДАЧА БЛЮДА", self.dish, RED, WHT)
        self.t_side = self._side()
        self.t_bon = Tex(self._ribbon("Приятного аппетита!"))
        # заставка/финал
        self.t_ging = Tex(gingham(W, H, 72))
        self.t_plate = Tex(self._plate(760))
        self.t_title = Tex(text_img("КУЛИНАРНОЕ\nШОУ", font("heavy", 132), WHT, spacing=0, shadow=0.55))
        self.t_today = Tex(self._today())
        self.t_recipe = Tex(self._recipe(False)); self.t_recipe_ok = Tex(self._recipe(True))

    def _hat(self, im, x, y, s):
        ss = SS(s, s)
        with ss as (h, d, k):
            S = s * k
            for cx, cy, r in [(0.3, 0.38, 0.2), (0.5, 0.28, 0.24), (0.7, 0.38, 0.2)]:
                d.ellipse(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S), fill=WHT, outline=BLK, width=int(0.05 * S))
            d.rounded_rectangle((0.22 * S, 0.42 * S, 0.78 * S, 0.9 * S), radius=0.06 * S, fill=WHT, outline=BLK, width=int(0.05 * S))
            d.line((0.22 * S, 0.72 * S, 0.78 * S, 0.72 * S), fill=BLK, width=int(0.04 * S))
        im.alpha_composite(ss.out, (x, y))

    def _icon(self, kind: str, s: int = 76) -> Image.Image:
        ss = SS(s, s)
        with ss as (im, d, k):
            S = s * k; lw = int(0.07 * S)
            if kind == "phone":
                d.rounded_rectangle((0.28 * S, 0.06 * S, 0.72 * S, 0.94 * S), radius=0.1 * S, outline=BLK, width=lw)
                d.rounded_rectangle((0.42 * S, 0.13 * S, 0.58 * S, 0.19 * S), radius=0.03 * S, fill=BLK)
            elif kind == "ya":
                d.ellipse((0.06 * S, 0.06 * S, 0.94 * S, 0.94 * S), fill=RED)
                f = font("heavy", int(0.62 * s * k))
                d.text((0.5 * S, 0.53 * S), "Я", font=f, fill=WHT, anchor="mm")
            else:
                d.rounded_rectangle((0.06 * S, 0.1 * S, 0.94 * S, 0.74 * S), radius=0.18 * S, outline=BLK, width=lw)
                d.polygon([(0.26 * S, 0.7 * S), (0.24 * S, 0.94 * S), (0.46 * S, 0.72 * S)], fill=BLK)
                d.text((0.5 * S, 0.43 * S), "?", font=font("heavy", int(0.5 * s * k)), fill=RED, anchor="mm")
        return ss.out

    def _ingredients(self):
        w, h = 720, 470
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 34, fill=(*CREAM, 255))
        m = Image.new("L", (w, h), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), 34, fill=255)
        im.paste(gingham(w, 34, 17), (0, 0), m.crop((0, 0, w, 34)))
        put_text(im, (44, 62), "Нам понадобится:", font("heavy", 58), RED)
        base = shadowed(im, r=16, off=(0, 10), op=0.4)
        rows = []
        for i, (name, q) in enumerate(QTY):
            r = Image.new("RGBA", (640, 100), (0, 0, 0, 0))
            r.alpha_composite(self._icon(["phone", "ya", "q"][i]), (0, 12))
            put_text(r, (100, 50), name, font("bold", 52), BLK, anchor="lm")
            put_text(r, (636, 50), q, font("tmed", 40), (120, 110, 100), anchor="rm")
            dr = ImageDraw.Draw(r)
            nw = K.tsize(name, font("bold", 52))[0]
            x0, x1 = 100 + nw + 18, 636 - K.tsize(q, font("tmed", 40))[0] - 18
            for x in range(int(x0), int(x1), 14):
                dr.ellipse((x, 62, x + 5, 67), fill=(190, 180, 168))
            rows.append(Tex(r))
        chk = SS(64, 64)
        with chk as (ci, d2, k):
            d2.ellipse((0, 0, 64 * k - 1, 64 * k - 1), fill=RED)
            d2.line([(16 * k, 33 * k), (28 * k, 45 * k), (49 * k, 21 * k)], fill=WHT, width=8 * k, joint="curve")
        return dict(base=Tex(base), rows=rows, chk=Tex(chk.out))

    def _step(self, n: int, s: str) -> Tex:
        w, h = 780, 136
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 30, fill=(*CREAM, 250))
        d.rounded_rectangle((0, 0, 150, h - 1), 30, fill=RED)
        d.rectangle((120, 0, 150, h - 1), fill=RED)
        put_text(im, (75, 42), "ШАГ", font("bold", 28), WHT, anchor="mm")
        put_text(im, (75, 88), str(n), font("heavy", 64), WHT, anchor="mm")
        put_text(im, (180, h // 2), s, font("bold", 44), BLK, anchor="lm", spacing=4)
        return Tex(shadowed(im, r=12, off=(0, 6), op=0.4, pad=24))

    def _banner(self, top: str, big: str, bg, fg) -> Tex:
        w, h = 780, 136
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 30, fill=(*bg, 255))
        put_text(im, (w // 2, 40), top, font("heavy", 34), fg, anchor="mm")
        fs = 58
        while K.tsize(big, font("heavy", fs))[0] > w - 60:
            fs -= 2
        put_text(im, (w // 2, 92), big, font("heavy", fs), fg, anchor="mm")
        return Tex(shadowed(im, r=12, off=(0, 6), op=0.4, pad=24))

    def _side(self) -> Tex:
        w, h = 236, 200
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 28, fill=(*CREAM, 248))
        d.ellipse((w // 2 - 38, 14, w // 2 + 38, 90), fill=RED)
        put_text(im, (w // 2, 53), "2", font("heavy", 54), WHT, anchor="mm")
        put_text(im, (w // 2, 146), "ШАГ 2\nпишем вопрос", font("bold", 32), BLK, anchor="mm", spacing=2, align="center")
        return Tex(shadowed(im, r=10, off=(0, 5), op=0.4, pad=20))

    def _ribbon(self, s: str) -> Image.Image:
        f = font("heavy", 74)
        tw, th = K.tsize(s, f)
        w, h = tw + 120, 150
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.polygon([(0, 20), (40, 20), (40, 130), (0, 130), (24, 75)], fill=(190, 40, 14))
        d.polygon([(w, 20), (w - 40, 20), (w - 40, 130), (w, 130), (w - 24, 75)], fill=(190, 40, 14))
        d.rounded_rectangle((26, 0, w - 26, 150 - 1), 22, fill=RED)
        put_text(im, (w // 2, 75), s, f, WHT, anchor="mm")
        return shadowed(im, r=14, off=(0, 8), op=0.45)

    def _plate(self, s: int) -> Image.Image:
        ss = SS(s, s)
        with ss as (im, d, k):
            S = s * k
            d.ellipse((0, 0, S - 1, S - 1), fill=(236, 236, 240))
            d.ellipse((0.1 * S, 0.1 * S, 0.9 * S, 0.9 * S), fill=(252, 252, 252), outline=(220, 220, 226), width=int(0.008 * S))
        return shadowed(ss.out, r=20, off=(0, 16), op=0.4)

    def _today(self) -> Image.Image:
        f1, f2 = font("bold", 44), font("heavy", 66)
        s2 = self.dish
        while K.tsize(s2, f2)[0] > 740:
            f2 = font("heavy", f2.size - 2)
        w = max(K.tsize(s2, f2)[0], 500) + 90
        im = Image.new("RGBA", (w, 190), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, 189), 34, fill=(*CREAM, 252))
        put_text(im, (w // 2, 54), "Сегодня в меню:", f1, RED, anchor="mm")
        put_text(im, (w // 2, 128), s2, f2, BLK, anchor="mm")
        return shadowed(im, r=16, off=(0, 10), op=0.45)

    def _recipe(self, ok: bool) -> Image.Image:
        w, h = 760, 820
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 40, fill=(*CREAM, 255))
        m = Image.new("L", (w, h), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), 40, fill=255)
        im.paste(gingham(w, 40, 20), (0, 0), m.crop((0, 0, w, 40)))
        put_text(im, (w // 2, 120), "РЕЦЕПТ", font("heavy", 84), RED, anchor="mm")
        put_text(im, (w // 2, 196), self.dish, font("bold", 40), BLK, anchor="mm")
        for i, (name, q) in enumerate(QTY):
            y = 300 + i * 120
            im.alpha_composite(self._icon(["phone", "ya", "q"][i], 80), (70, y - 40))
            put_text(im, (180, y), name, font("bold", 56), BLK, anchor="lm")
            if ok:
                d.ellipse((610, y - 34, 678, y + 34), fill=RED)
                d.line([(627, y + 1), (640, y + 14), (662, y - 12)], fill=WHT, width=9, joint="curve")
        put_text(im, (w // 2, 690), "Готовим в", font("bold", 44), (120, 110, 100), anchor="mm")
        put_text(im, (w // 2, 755), "ya.ru", font("heavy", 76), BLK, anchor="mm")
        return shadowed(im, r=22, off=(0, 14), op=0.45)

    # ---------- API основы ----------
    def plan_kw(self):
        return dict(scale=0.84, top=372)

    def pre_s(self, P):
        return 2.2

    def post_s(self, P):
        return 2.3

    def pre_frames(self, P):
        self._build(P)
        n = int(round(2.2 * FPS))
        for f in range(n):
            t = f / FPS
            fr = self.t_ging.prem.clone()
            fr = fr * 0.92
            blit(fr, self.t_plate, W / 2, 1000, s=0.4 + 0.6 * e_back(t / 0.45))
            cy = 760 + (-700 - 760) * (1 - e_out((t - 0.15) / 0.4))
            blit(fr, self.t_cloche, W / 2, cy, s=0.95, anchor="tc")
            blit(fr, self.t_title, W / 2, 330 - 40 * (1 - e_out((t - 0.35) / 0.4)), al=e_out((t - 0.35) / 0.3), anchor="tc", name="cook_title")
            blit(fr, self.t_today, W / 2, 1290 + 60 * (1 - e_back((t - 0.75) / 0.45)), al=e_out((t - 0.75) / 0.25), anchor="tc",
                 name="cook_today")
            if t > 1.95:  # уход: шторка-клетка уезжает вверх
                k = e_io((t - 1.95) / 0.25)
                fr = fr * (1 - k) + 0 * k
            yield fr

    def post_frames(self, P):
        n = int(round(2.3 * FPS))
        for f in range(n):
            t = f / FPS
            fr = self.t_ging.prem.clone() * 0.92
            ok = t > 0.9
            tex = self.t_recipe_ok if ok else self.t_recipe
            blit(fr, tex, W / 2, 300 + 900 * (1 - e_out(t / 0.45)), anchor="tc", name="cook_recipe" if ok else None)
            if ok:
                for i in range(6):
                    ph = (t - 0.9) * 2.2 + i * 0.37
                    blit(fr, self.t_spark, 200 + i * 135, 250 + 40 * np.sin(ph * 3), al=max(0, np.sin(ph * 3.1)), s=0.5 + 0.3 * np.sin(ph * 2),
                         anchor="c")
            yield fr

    def overlay(self, t, fr, P):
        self._build(P)
        # плашка шоу в углу (части с Егором)
        a = max(win(t, 0.2, 10.6, 0.3, 0.3), win(t, P.t_out + 0.35, P.t_end + 1, 0.3, 0.1))
        blit(fr, self.t_bug, 128, 192, al=a, name="cook_bug")
        # «Нам понадобится» поверх пиджака (табличка «ЕГОР СВИРСКИЙ» до 2.8 с — ниже, не задеваем)
        if 3.0 < t < 10.4:
            k_in, k_out = e_back((t - 3.0) / 0.5), e_io((t - 9.85) / 0.4)
            x = 160 - 1100 * (1 - k_in) - 1100 * k_out
            y0 = 620
            blit(fr, self.t_ing["base"], x, y0, name="cook_ing" if 4 < t < 9.5 else None)
            for i, rt in enumerate(self.t_ing["rows"]):
                ta = 4.3 + i * 1.25
                if t > ta:
                    blit(fr, rt, x + 40 + 40 + 40 * (1 - e_out((t - ta) / 0.3)), y0 + 40 + 150 + i * 108, al=e_out((t - ta) / 0.25),
                         name=f"cook_row{i}" if t > ta + 0.5 and t < 9.5 else None)
                    if t > ta + 0.45:
                        blit(fr, self.t_ing["chk"], x + 40 + 680 - 40, y0 + 40 + 150 + i * 108 + 50, s=0.3 + 0.7 * e_back((t - ta - 0.45) / 0.3),
                             anchor="c")
        # шаги в верхней полосе (полноэкранный телефон)
        top = 206
        if 11.0 < t < 14.95:
            k = e_back((t - 11.0) / 0.45)
            blit(fr, self.t_steps[0], W / 2, top - 200 * (1 - k), al=min(1, (t - 11.0) / 0.15) * win(t, 11.0, 14.95, 0.01, 0.2),
                 anchor="tc", name="cook_step1")
        if 16.4 < t < 20.7:  # Егор сверху: шаг 2 сбоку, у стены
            blit(fr, self.t_side, 136, 210, al=win(t, 16.4, 20.7, 0.25, 0.25), s=0.6 + 0.4 * e_back((t - 16.4) / 0.4), name="cook_side")
        if 20.75 < t < P.t_find + 0.1:
            blit(fr, self.t_steps[1], W / 2, top - 200 * (1 - e_back((t - 20.75) / 0.45)), anchor="tc", name="cook_step2")
        if P.t_find - 0.05 < t < P.t_find + 1.3:
            blit(fr, self.t_steps[2], W / 2, top - 200 * (1 - e_back((t - P.t_find + 0.05) / 0.45)), anchor="tc", name="cook_step3")
        if P.t_find + 1.3 <= t < P.t_ans:
            blit(fr, self.t_cook, W / 2, top, s=1 + 0.03 * np.sin(t * 18), anchor="tc", name="cook_cook")
        if P.t_ans <= t < P.t_out:
            blit(fr, self.t_serve, W / 2, top, s=0.6 + 0.4 * e_back((t - P.t_ans) / 0.4), al=win(t, P.t_ans, P.t_out, 0.12, 0.2),
                 anchor="tc", name="cook_serve")
            for i in range(5):  # искры вокруг плашки
                ph = (t - P.t_ans) * 2.6 + i * 0.41
                if t - P.t_ans < 2.2:
                    xs = [150, 300, 540, 780, 930][i]
                    blit(fr, self.t_spark, xs, 205 + (i % 2) * 140, al=max(0, np.sin(ph * 3.0)) * (1 - (t - P.t_ans) / 2.2), s=0.35 + 0.25 * np.sin(ph),
                         anchor="c")
        # клош: опускается на «Готовлю ответ…», поднимается на ответе («подача»)
        cx, cy_base = scr2frame(P, 482, 1120)
        hc = self.t_cloche.h
        t_dn, t_up = P.t_find + 1.15, P.t_ans - 0.05
        if t_dn - 0.01 < t < t_up + 0.7:
            if t < t_up:
                yy = (cy_base - hc) - 1500 * (1 - e_back((t - t_dn) / 0.4, 1.2))
                al = 1.0
            else:
                u = (t - t_up) / 0.6
                yy = (cy_base - hc) - 1300 * e_in_(u)
                al = 1 - e_io((u - 0.5) / 0.5)
            blit(fr, self.t_cloche, cx, yy, al=al, anchor="tc")
            if t > t_up:  # пар из-под крышки
                for i, st in enumerate(self.t_steam):
                    u = (t - t_up - i * 0.08) / 0.7
                    if 0 < u < 1:
                        blit(fr, st, cx - 160 + i * 160, cy_base - 260 - 360 * u, al=0.8 * np.sin(np.pi * u), anchor="c")
        # «Приятного аппетита!» на поздравлении (поверх пиджака, ниже лица)
        if t > P.t_out + 0.4:
            blit(fr, self.t_bon, W / 2, 1060, s=0.4 + 0.6 * e_back((t - P.t_out - 0.4) / 0.45), al=e_out((t - P.t_out - 0.4) / 0.2),
                 anchor="tc", name="cook_bon")
        return fr

    def extra_sfx(self, P):
        rnd = np.random.default_rng(6)
        o = P.off
        ev = [(0.12, K.service_bell()), (0.15, "whoosh"), (0.35, "pop"), (0.75, "pop"), (2.0, "whoosh"),
              (o + 3.0, "whoosh")]
        ev += [(o + 4.3 + i * 1.25, "pop") for i in range(3)] + [(o + 4.75 + i * 1.25, "tick") for i in range(3)]
        ev += [(o + 9.85, "whoosh"), (o + 11.0, "pop"), (o + 20.75, "pop"), (o + P.t_find - 0.05, "pop"),
               (o + P.t_find + 1.2, K.clank(rnd)), (o + P.t_find + 1.3, K.tick_seq(rnd, P.t_ans - P.t_find - 1.35)),
               (o + P.t_ans - 0.05, "whoosh"), (o + P.t_ans, K.service_bell(0.34)), (o + P.t_ans + 0.1, K.sparkle(rnd)),
               (o + P.t_out + 0.4, "pop"), (o + P.t_end + 0.05, "whoosh"), (o + P.t_end + 0.9, K.service_bell(0.3))]
        ev += [(o + P.t_end + 0.95 + i * 0.12, "tick") for i in range(3)]
        return ev


def e_in_(x):
    x = max(0.0, min(1.0, x)); return x * x
