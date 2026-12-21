"""ES YA #4 «Спортивная трансляция»: заставка матча «ЧЕЛОВЕК — СЛОЖНОСТЬ», табло со счётом и часами матча, строка
комментария по шагам, свисток на «Погнали!», «УДАР!» на «Найти», «ГОЛ!» на ответе (счёт 1:0), повтор с вайпом и
телестратором вокруг кнопки «Найти», финальный свисток на «Поздравляю» → «МАТЧ ОКОНЧЕН». Гул стадиона — синтез.
Переменные: вопрос (спорт/движение), строки комментария, трек, цвета команд.
Запуск: python es_ya_c_sport.py output/_work/es_ya/tests/ans_sport.json 0 output/_work/es_ya/tests/04_sport.mp4
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_tvkit as K
from es_ya_tvkit import DEV, FPS, H, RED, W, YEL, Spr, eo, eob, font, over, overc, text_im, win

ROOT = Path(__file__).resolve().parent
NAVY = (14, 18, 34, 235)
SC, TOP = 0.78, 470
LEFT = (W - K.C.DW * SC) / 2
FIND_XY = (LEFT + 874 * SC, TOP + 270 * SC)  # кнопка «Найти» на экране набора


def bug_im(score_h: int, score_c: int, clock: str) -> Image.Image:
    w = 350
    im = Image.new("RGBA", (w, 190), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, 118, 40], 8, fill=RED + (255,))
    d.ellipse([12, 13, 26, 27], fill=(255, 255, 255, 255))
    d.text((34, 6), "ЭФИР", font=font("t_bold", 26), fill=(255, 255, 255, 255))
    d.rounded_rectangle([126, 0, 250, 40], 8, fill=NAVY)
    d.text((140, 5), clock, font=font("t_bold", 28), fill=(255, 255, 255, 255))
    for i, (name, sc, col) in enumerate((("ЧЕЛОВЕК", score_h, RED), ("СЛОЖНОСТЬ", score_c, (150, 150, 165)))):
        y = 48 + i * 68
        d.rounded_rectangle([0, y, w, y + 62], 8, fill=NAVY)
        d.rectangle([0, y, 12, y + 62], fill=col + (255,))
        d.text((28, y + 12), name, font=font("bold", 34), fill=(255, 255, 255, 255))
        d.rounded_rectangle([w - 70, y + 6, w - 6, y + 56], 8, fill=YEL + (255,))
        f = font("heavy", 40)
        d.text((w - 38 - f.getlength(str(sc)) / 2, y + 4), str(sc), font=f, fill=(0, 0, 0, 255))
    return K.soft_shadow(im, 12, 0.5, (0, 6), pad=20)


def ticker_im(text: str, tag: str = "МАТЧ") -> Image.Image:
    f, ft = font("bold", 36), font("heavy", 30)
    tw = int(ft.getlength(tag)) + 36
    w = min(800, tw + int(f.getlength(text)) + 50)
    im = Image.new("RGBA", (800, 72), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x0 = (800 - w) // 2
    d.rounded_rectangle([x0, 0, x0 + w, 72], 10, fill=NAVY)
    d.rounded_rectangle([x0, 0, x0 + tw, 72], 10, fill=YEL + (255,))
    d.text((x0 + 18, 17), tag, font=ft, fill=(0, 0, 0, 255))
    d.text((x0 + tw + 22, 12), text, font=f, fill=(255, 255, 255, 255))
    return K.soft_shadow(im, 10, 0.5, (0, 5), pad=16)


class Hooks:
    music = ROOT / "downloads/yt_music_fix_1119/noCID/house_618587.mp3"
    music_db = -25

    def __init__(self, a):
        self.a = a
        self.bugs = {}
        T = lambda s, tag="МАТЧ": Spr(ticker_im(s, tag))
        self.tk = dict(t1=T("Тренер объясняет тактику"), t2=T("Свисток! Матч начался"), t3=T("Выход на позицию: ya.ru"),
                       t4=T("Пас в поисковую строку"), t5=T("Атака! Вопрос в работе"), t6=T("Удар по кнопке «Найти»!"),
                       t7=T("Мяч летит…"), t8=T("ГОЛ! Человек открывает счёт", "ГОЛ"), t9=T("Сложность не успела ничего", "ИТОГ"),
                       t10=T("Это было красиво", "ПОВТОР"))
        self.goal = Spr(text_im("ГОЛ!", font("heavy", 150), fill=YEL + (255,), stroke=5, stroke_fill=(0, 0, 0, 255), extrude=10,
                                extrude_fill=RED + (255,), skew=-0.12, shadow=0.5))
        self.udar = Spr(text_im("УДАР!", font("heavy", 96), fill=(255, 255, 255, 255), stroke=4, stroke_fill=(0, 0, 0, 255), extrude=7,
                                extrude_fill=RED + (255,), skew=-0.12, shadow=0.5))
        self.rep = Spr(K.soft_shadow(self._badge("ПОВТОР"), 8, 0.5, (0, 4), pad=12))
        self.rep_big = Spr(text_im("ПОВТОР", font("heavy", 120), fill=(255, 255, 255, 255), skew=-0.12, shadow=0.4))
        ft = Image.new("RGBA", (800, 420), (0, 0, 0, 0))
        d = ImageDraw.Draw(ft)
        d.rounded_rectangle([0, 60, 800, 420], 26, fill=NAVY)
        d.rounded_rectangle([230, 0, 570, 92], 18, fill=YEL + (255,))
        fm = font("heavy", 46)
        d.text((400 - fm.getlength("МАТЧ ОКОНЧЕН") / 2, 18), "МАТЧ ОКОНЧЕН", font=fm, fill=(0, 0, 0, 255))
        fb, fs = font("bold", 50), font("heavy", 150)
        for x, name, sc, col in ((205, "ЧЕЛОВЕК", "1", RED), (595, "СЛОЖНОСТЬ", "0", (170, 170, 185))):
            d.text((x - fs.getlength(sc) / 2, 120), sc, font=fs, fill=(255, 255, 255, 255))
            d.text((x - fb.getlength(name) / 2, 320), name, font=fb, fill=col + (255,))
        d.text((400 - fs.getlength(":") / 2, 108), ":", font=fs, fill=YEL + (255,))
        self.ft = Spr(K.soft_shadow(ft, 24, 0.6, (0, 12)))
        self.vs = [Spr(text_im(s, font("heavy", 120), fill=c + (255,), skew=-0.1, shadow=0.5)) for s, c in
                   (("ЧЕЛОВЕК", (255, 255, 255)), ("СЛОЖНОСТЬ", YEL))]
        self.vs_mid = Spr(text_im("—", font("heavy", 120), fill=RED + (255,), shadow=0.5))
        self.live = Spr(text_im("ПРЯМАЯ ТРАНСЛЯЦИЯ", font("t_bold", 40), fill=(255, 255, 255, 255), shadow=0.5))
        self.course = Spr(text_im("Курс по ИИ · матч за 20 секунд", font("t_med", 38), fill=(220, 225, 240, 255), shadow=0.5))
        yy, xx = torch.meshgrid(torch.arange(H, device=DEV, dtype=torch.float32), torch.arange(W, device=DEV, dtype=torch.float32), indexing="ij")
        self.u = (xx + 0.55 * yy).half()
        ring = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
        ImageDraw.Draw(ring).ellipse([10, 10, 290, 190], outline=YEL + (255,), width=9)
        self.ring = Spr(K.soft_shadow(ring, 6, 0.6, (0, 3), pad=12))

    @staticmethod
    def _badge(s):
        f = font("heavy", 40)
        w = int(f.getlength(s)) + 80
        im = Image.new("RGBA", (w, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, w, 64], 10, fill=RED + (255,))
        d.ellipse([18, 23, 36, 41], fill=(255, 255, 255, 255))
        d.text((52, 8), s, font=f, fill=(255, 255, 255, 255))
        return im

    def plan_kw(self):
        return dict(scale=SC, top=TOP)

    def segments(self, P):
        self.R0 = P.t_ans + 3.8
        self.rep_rng = (P.t_find + 0.6, P.t_find + 1.65)
        return [("gen", 2.2, "open"), ("base", 0.0, self.R0), ("replay", *self.rep_rng, 0.42, "replay"), ("base", self.R0, P.t_end),
                ("hold", P.t_end - 1 / FPS, 2.8, "ft")]

    def cache(self, P):
        return [self.rep_rng]

    def bug(self, h, c, clock):
        k = (h, c, clock)
        if k not in self.bugs:
            self.bugs[k] = Spr(bug_im(h, c, clock))
        return self.bugs[k]

    def _wipe(self, fr, k):
        """Вайп повтора: красная, жёлтая и тёмная полосы по диагонали; k 0..1, на 0.5 кадр закрыт целиком."""
        front = -100 + k * (2136 + 2600)
        u = self.u
        red = (u > front - 220) & (u <= front)
        yel = (u > front - 420) & (u <= front - 220)
        dark = (u > front - 2600) & (u <= front - 420)
        fr = torch.where(red[..., None], torch.tensor(RED, device=DEV, dtype=fr.dtype), fr)
        fr = torch.where(yel[..., None], torch.tensor(YEL, device=DEV, dtype=fr.dtype), fr)
        fr = torch.where(dark[..., None], torch.tensor((14, 18, 34), device=DEV, dtype=fr.dtype), fr)
        if 0.3 < k < 0.7:
            fr = overc(fr, self.rep_big, 540, 960, 1.0)
        return fr

    def overlay(self, fr, c, P):
        T, t = c.T, c.t
        tm = self.tm
        if c.kind == "gen":
            return fr
        # часы матча и счёт
        tb = t if c.kind == "base" else (P.t_end if c.kind == "hold" else self.R0)
        sec = max(0, int(tb - 10.4)) if tb >= 10.4 else 0
        goal_t = P.t_ans + 0.2
        h = 1 if (tb >= goal_t or c.kind != "base") else 0
        if c.kind == "replay":
            z, cx, cy = 1.22, 700.0, 880.0
            x0, y0 = min(max(cx - W / z / 2, 0), W - W / z - 1), min(max(cy - H / z / 2, 0), H - H / z - 1)
            crop = fr[int(y0):int(y0 + H / z), int(x0):int(x0 + W / z)]
            fr = torch.nn.functional.interpolate(crop.permute(2, 0, 1)[None].float(), size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
            m = fr.mean(2, keepdim=True)
            fr = fr * 0.8 + m * 0.2
            fx, fy = (FIND_XY[0] - x0) * z, (FIND_XY[1] - y0) * z
            s = c.i / FPS
            if s > 0.5:
                fr = overc(fr, self.ring, fx, fy, min(1, (s - 0.5) / 0.15), scale=1.5 - 0.5 * eo((s - 0.5) / 0.3))
            fr = over(fr, self.rep, 940 - self.rep.w + 12, 190, 0.6 + 0.4 * (int(s * 2) % 2))
            fr = over(fr, self.tk["t10"], 540 - 416, 1440)
        fr = over(fr, self.bug(h, 0, f"{sec // 60:02d}:{sec % 60:02d}"), 140 - 20, 205 - 20)
        if c.kind == "base":
            def tick(key, a, b, y):
                nonlocal fr
                g = win(t, a, b, 0.15, 0.12)
                if g > 0:
                    fr = over(fr, self.tk[key], 540 - 416 + 60 * (1 - eo((t - a) / 0.25)), y - 16, g)
            tick("t1", 3.2, 9.9, 1400)
            tick("t2", 10.0, 11.7, 1400)
            tick("t3", 11.95, 14.8, 395)
            tick("t4", 15.3, 20.45, 600)
            tick("t5", 21.0, P.t_find + 0.9, 395)
            tick("t6", P.t_find + 0.95, P.t_find + 1.3, 395)
            tick("t7", P.t_find + 1.3, P.t_ans + 0.15, 395)
            tick("t8", P.t_ans + 0.2, P.t_out, 395)
            tick("t9", P.t_out + 0.35, P.t_end + 1, 1400)
            if P.t_find + 0.95 < t < P.t_find + 1.7:
                k = (t - P.t_find - 0.95) / 0.75
                fr = overc(fr, self.udar, 740, 300, min(1, (1 - k) * 4), scale=0.6 + 0.5 * eob(k * 2.5), rot=-6)
            if goal_t < t < goal_t + 2.6:
                k = (t - goal_t)
                fr = overc(fr, self.goal, 735, 300, min(1, (2.6 - k) * 3), scale=0.5 + 0.55 * eob(k / 0.35) + 0.03 * np.sin(k * 14), rot=-5)
                if k < 0.5:
                    fr = fr + 90 * (1 - k / 0.5)
        if c.kind == "hold":
            s = c.i / FPS
            fr = fr * (1 - 0.45 * min(1, s / 0.4))
            fr = overc(fr, self.ft, 540, 1130 + 80 * (1 - eo(s / 0.4)), min(1, s / 0.3), scale=0.9 + 0.1 * eob(s / 0.4))
        # вайпы вокруг повтора
        Ts, Te = tm.start("replay"), tm.start("replay") + 0.42 ** -1 * (self.rep_rng[1] - self.rep_rng[0])
        for Tc in (Ts, Te):
            if abs(T - Tc) < 0.25:
                fr = self._wipe(fr, (T - Tc + 0.25) / 0.5)
        return fr

    def gen(self, name, i, n, P):
        s = i / FPS
        fr = torch.zeros(H, W, 3, device=DEV, dtype=torch.half)
        g = torch.linspace(0, 1, H, device=DEV, dtype=torch.half)[:, None, None]
        fr[:] = torch.tensor((14, 18, 34), device=DEV, dtype=torch.half) * (1 - g) + torch.tensor((40, 10, 10), device=DEV, dtype=torch.half) * g
        u = self.u
        for off, col in ((0, RED), (260, YEL)):
            ph = (u - s * 900 + off) % 900
            m = (ph < 120)[..., None] & (u > -10)[..., None]
            fr = torch.where(m, fr * 0.55 + torch.tensor(col, device=DEV, dtype=torch.half) * 0.45, fr)
        fr = overc(fr, self.live, 540, 560, min(1, s / 0.3))
        fr = overc(fr, self.vs[0], 540 - 900 * (1 - eo((s - 0.15) / 0.35)), 820, 1.0 if s > 0.15 else 0)
        fr = overc(fr, self.vs_mid, 540, 960, min(1, max(0, (s - 0.45) / 0.15)), scale=0.5 + 0.5 * eob((s - 0.45) / 0.3))
        fr = overc(fr, self.vs[1], 540 + 900 * (1 - eo((s - 0.3) / 0.35)), 1100, 1.0 if s > 0.3 else 0)
        fr = overc(fr, self.course, 540, 1320, min(1, max(0, (s - 0.8) / 0.3)))
        if s > 1.9:
            fr = self._wipe(fr, (s - 1.9) / 0.6)
        return fr

    def sfx_out(self, P, tm):
        Tb = tm.T
        Te = tm.start("ft")
        return [(0.0, "whoosh", 1.0), (0.15, "whoosh", 0.7), (0.45, "kick", 0.8), (0.9, "horn", 0.8), (1.9, "whoosh", 0.8),
                (Tb(10.38), "whistle", 1.0), (Tb(P.t_find + 0.95), "kick", 1.0), (Tb(P.t_ans + 0.2), "horn", 1.0),
                (Tb(P.t_ans + 0.25), "boom", 0.5),
                (tm.start("replay") - 0.25, "whoosh", 1.0), (tm.start("replay") + 0.42 ** -1 * (self.rep_rng[1] - self.rep_rng[0]) - 0.25, "whoosh", 1.0),
                (Te + 0.02, K.snd("whistle", np.random.default_rng(1), 0.22), 1.0),
                (Te + 0.32, K.snd("whistle", np.random.default_rng(2), 0.22), 1.0),
                (Te + 0.62, K.snd("whistle", np.random.default_rng(3), 0.8), 1.0), (Te + 0.7, "horn", 0.6)]

    def bed(self, total, P, tm):
        rnd = np.random.default_rng(5)
        x = K.snd("crowd", rnd, total / K.SR)
        env = np.full(total, 0.16, np.float32)
        for T0, d, g in ((0.0, 2.2, 0.5), (tm.T(P.t_ans + 0.2), 3.0, 0.75), (tm.start("ft"), 2.8, 0.7)):
            i = int(T0 * K.SR); n = int(d * K.SR)
            sh = np.minimum(1, np.arange(n) / (0.15 * K.SR)) * np.minimum(1, (n - np.arange(n)) / (0.8 * K.SR))
            env[i:i + n] = np.maximum(env[i:i + n], (0.16 + g * sh)[:max(0, min(n, total - i))])
        return x * env[:, None]


if __name__ == "__main__":
    K.main(Hooks, sys.argv)
