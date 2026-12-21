"""ES YA #35 «Миф против ИИ»: карточка «МИФ» → зачёркивание маркером → бытовой вопрос и настоящий ответ → «ФАКТ» с галочкой.

Переменные (v): миф, факт, цветовая схема, музыка; вопрос — из ответа (бытовой).
"""
from __future__ import annotations

import hashlib
import os

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_kit_cms as K
from es_ya_kit_cms import W, H, FPS, RED, YEL, WHT, BLK, Spr, put

MYTHS = [["ИИ нужен только", "программистам"], ["ИИ — это сложно"], ["С нейросетью надо", "говорить на особом языке"],
         ["Нейросети —", "это для молодёжи"], ["ИИ — это только", "для работы"]]
FACTS = [["Спросить можно", "о чём угодно —", "прямо в поиске"], ["Достаточно написать", "вопрос обычными", "словами"],
         ["Ответ появляется", "прямо под", "поисковой строкой"]]
NOCODE = ["Ни строчки кода", "Без всякого кода", "Просто вопрос"]
THEMES = [dict(tint=0.30, strike=RED, myth=RED, myth_t=WHT, fact=YEL, fact_t=BLK, word=WHT),
          dict(tint=0.22, strike=YEL, myth=RED, myth_t=WHT, fact=YEL, fact_t=BLK, word=WHT),
          dict(tint=0.30, strike=RED, myth=(40, 40, 44), myth_t=WHT, fact=RED, fact_t=WHT, word=WHT)]
MUSIC = ["funk_527077", "funk_614901", "hiphop_525029", "house_538759"]
PRE_S, POST_S = 3.0, 3.3


class Hooks:
    def __init__(self, a: dict, v: int | None = None):
        self.a = a
        env = os.environ.get("ES_YA_VAR")
        v = v if v is not None else (int(env) if env else int(hashlib.md5(a["q"].encode()).hexdigest(), 16) % 45)
        self.v = v
        self.myth = MYTHS[v % 5] if v else MYTHS[0]
        self.fact = FACTS[v % 3] if v else FACTS[0]
        self.nocode = NOCODE[v % 3] if v else NOCODE[0]
        self.T = THEMES[v % 3] if v else THEMES[0]
        self.music = K.MUSIC_DIR / f"{MUSIC[v % 4]}.mp3"
        self.music_db = -21.0
        self.boxes = []
        self._b = False

    def plan_kw(self):
        return dict(scale=0.86, top=336, hold=1.3)

    def _pill(self, text, bg, fg, size=54):
        t, _, bb = K.text_block([text], "display-heavy", size, color=fg, shadow=False, track=0)
        w, h = bb[2] - bb[0] + 2 * int(size * 0.55), int(size * 1.45)
        img = K.rrect_img(w, h, h // 2 - 4, bg)
        img.alpha_composite(t, (int(size * 0.55) - bb[0], (h - (bb[3] - bb[1])) // 2 - bb[1]))
        img, pad = K.with_shadow(img, 12, 0.45, (0, 6), 26)
        return Spr(img), pad

    def _words(self, lines, size, y0, color, accent=None, fname="display-heavy", lh=1.1):
        """Слова по отдельности (для появления по очереди) + полосы строк (для зачёркивания)."""
        f = K.font(fname, size)
        L = int(size * lh)
        sprs, rows = [], []
        for li, ln in enumerate(lines):
            words = ln.split(" ")
            ws = [f.getlength(wd) for wd in words]
            sp = f.getlength(" ")
            tot = sum(ws) + sp * (len(words) - 1)
            x = (W - tot) / 2
            y = y0 + li * L
            for wd, ww in zip(words, ws):
                img, pad, bb = K.text_block([wd], fname, size, color=(accent or {}).get(wd.strip("—,.?"), color))
                sprs.append(Spr(img, x - pad - 4 + 0, y - pad - 4))
                x += ww + sp
            rows.append(((W - tot) / 2, y, (W + tot) / 2, y + size))
            self.boxes.append((ln, (int((W - tot) / 2), int(y), int((W + tot) / 2), int(y + size * 1.05))))
        return sprs, rows

    def _strike(self, x0, x1, yc, color):
        w = int(x1 - x0 + 60)
        n = w * K.SS
        img = Image.new("RGBA", (n, 60 * K.SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        pts = [(i, 30 * K.SS + (np.sin(i / n * 7.0) * 3 + (i / n - 0.5) * -12) * K.SS) for i in range(0, n, 8)]
        d.line(pts, fill=color, width=17 * K.SS, joint="curve")
        d.ellipse([pts[0][0] - 8 * K.SS, pts[0][1] - 8.5 * K.SS, pts[0][0] + 8 * K.SS, pts[0][1] + 8.5 * K.SS], fill=color)
        d.ellipse([pts[-1][0] - 8 * K.SS, pts[-1][1] - 8.5 * K.SS, pts[-1][0] + 8 * K.SS, pts[-1][1] + 8.5 * K.SS], fill=color)
        return Spr(K.down(img), x0 - 30, yc - 30)

    def _fit(self, lines, fname, size, maxw=780):
        f = K.font(fname, size)
        while max(f.getlength(ln) for ln in lines) > maxw and size > 40:
            size -= 4
            f = K.font(fname, size)
        return size

    def _build(self):
        if self._b:
            return
        T = self.T
        # до: МИФ + текст
        sz = self._fit(self.myth, "display-heavy", 100)
        self.m_pill, pp = self._pill("МИФ", T["myth"], T["myth_t"])
        y_text = 820 - (len(self.myth) - 1) * sz * 0.55
        self.m_pill.at(W / 2 - self.m_pill.w / 2, y_text - 175)
        self.boxes.append(("МИФ", (int(self.m_pill.x + pp), int(self.m_pill.y + pp), int(self.m_pill.x + self.m_pill.w - pp),
                                    int(self.m_pill.y + self.m_pill.h - pp))))
        self.m_words, rows = self._words(self.myth, sz, y_text, T["word"], accent={"ИИ": YEL})
        self.m_strikes = [self._strike(r[0], r[2], r[1] + sz * 0.56, T["strike"]) for r in rows]
        y_after = rows[-1][3] + 90
        img, pad, bb = K.text_block(["Проверим?"], "display-bold", 66, color=YEL)
        self.check_q = Spr(img, W / 2 - img.width / 2, y_after - pad)
        self.boxes.append(("Проверим", (int(W / 2 - (bb[2] - bb[0]) / 2), int(y_after), int(W / 2 + (bb[2] - bb[0]) / 2),
                                         int(y_after + bb[3] - bb[1]))))
        # «код» — бледный декор
        dec, _, _ = K.text_block(["</>"], "display-heavy", 420, color=(255, 255, 255, 20), shadow=False)
        self.deco = Spr(dec, W / 2 - dec.width / 2, 760 - dec.height / 2)
        # после: миф мелко (зачёркнут) + ФАКТ
        msz = self._fit(self.myth, "display-bold", 46)
        self.r_words, rrows = self._words(self.myth, msz, 430, (190, 190, 196), fname="display-bold")
        self.r_strikes = [self._strike(r[0], r[2], r[1] + msz * 0.56, T["strike"]) for r in rrows]
        self.r_pill, _ = self._pill("МИФ", (70, 70, 76), WHT, 34)
        self.r_pill.at(W / 2 - self.r_pill.w / 2, 430 - 82)
        fsz = self._fit(self.fact, "display-heavy", 92)
        y_f = 760
        self.f_pill, pp = self._pill("ФАКТ", T["fact"], T["fact_t"])
        self.f_pill.at(W / 2 - self.f_pill.w / 2, y_f - 30)
        self.f_words, frows = self._words(self.fact, fsz, y_f + 130, WHT, accent={"поиске": YEL, "словами": YEL, "строкой": YEL})
        yc = frows[-1][3] + 70
        self.ck_y = yc
        self.ring = Spr(K.circle_img(150, fill=T["fact"]), W / 2 - 75, yc)
        self.ck = [Spr(K.check_img(150, k / 10, color=T["fact_t"]), W / 2 - 75, yc) for k in range(11)]
        # плашка сверху на телефоне
        dot = K.circle_img(22, fill=RED)
        t1, _, b1 = K.text_block(["ПРОВЕРКА МИФА"], "display-bold", 40, color=WHT, shadow=False)
        w1 = b1[2] - b1[0] + 100
        c1 = K.rrect_img(w1, 92, 46, (20, 20, 24, 230))
        c1.alpha_composite(dot, (34, 35))
        c1.alpha_composite(t1, (72 - b1[0], 46 - (b1[1] + b1[3]) // 2))
        self.chip1 = Spr(c1, W / 2 - w1 / 2, 214)
        self.dot = Spr(dot, W / 2 - w1 / 2 + 34, 214 + 35)
        self.chip_dot_bg = Spr(K.circle_img(22, fill=(20, 20, 24)), W / 2 - w1 / 2 + 34, 214 + 35)
        t2, _, b2 = K.text_block([self.nocode], "display-bold", 42, color=T["fact_t"], shadow=False)
        w2 = b2[2] - b2[0] + 110
        c2 = K.rrect_img(w2, 92, 46, T["fact"])
        ck = K.check_img(56, 1.0, color=T["fact_t"])
        c2.alpha_composite(ck, (26, 18))
        c2.alpha_composite(t2, (84 - b2[0], 46 - (b2[1] + b2[3]) // 2))
        self.chip2 = Spr(c2, W / 2 - w2 / 2, 214)
        self.boxes += [("плашка 1", self.chip1.box), ("плашка 2", self.chip2.box)]
        self._b = True
        bad = K.check_safe(self.boxes)
        if bad:
            print("SAFE ZONE:", bad)

    # ---------- до ----------
    def pre_s(self, P):
        return PRE_S

    def pre_frames(self, P):
        self._build()
        f0 = K.first_frame().half()
        bgb = K.core.blur(f0)
        T = self.T
        n = int(round(PRE_S * FPS))
        T_STR, T_OUT = 1.3, 2.5
        for i in range(n):
            t = i / FPS
            ko = K.ease_in_out((t - T_OUT) / (PRE_S - T_OUT - 1 / FPS))
            bl = 1 - ko
            fr = f0 * (1 - bl) + bgb * bl * T["tint"] if ko > 0 else bgb * T["tint"]
            if ko > 0:
                fr = f0 * ko + bgb * T["tint"] * (1 - ko)
            al = 1 - ko
            dy = -140 * K.ease_in((t - T_OUT) / 0.4)
            put(fr, self.deco, alpha=al * min(1, t / 0.3), y=self.deco.y - 30 * t + dy)
            put(fr, self.m_pill, y=self.m_pill.y + dy, scale=K.pop(t, 0.3, 0.4, 0.1), alpha=al, anchor=(0.5, 0.5))
            struck = 0
            for j, s in enumerate(self.m_words):
                dt = t - 0.1 - j * 0.07
                if dt <= 0:
                    continue
                e = K.ease_out(dt / 0.22)
                dim = 1 - 0.45 * K.clamp01((t - T_STR - 0.3) / 0.2)
                put(fr, s, y=s.y + 40 * (1 - e) + dy, alpha=min(1, dt / 0.12) * al * dim)
            for j, s in enumerate(self.m_strikes):
                p = K.ease_out((t - T_STR - j * 0.2) / 0.28)
                if p > 0:
                    put(fr, s, y=s.y + dy, crop_w=p, alpha=al)
            if t >= 1.95:
                put(fr, self.check_q, y=self.check_q.y + dy, scale=K.pop(t - 1.95, 0.28, 0.5, 0.08), alpha=al)
            if i == n - 1:
                fr = f0.clone()
            yield fr

    # ---------- поверх ----------
    def overlay(self, t, fr, P):
        for a, b in ((11.9, 14.75), (P.t_type - 0.2, P.t_out - 0.05)):
            if a <= t < b:
                k = K.ease_out((t - a) / 0.25) * (1 - K.ease_in((t - (b - 0.2)) / 0.2))
                if t < P.t_full:
                    put(fr, self.chip1, y=self.chip1.y - 40 * (1 - k), alpha=k)
                    if int(t * 2.5) % 2:
                        put(fr, self.chip_dot_bg, y=self.chip_dot_bg.y - 40 * (1 - k), alpha=k * 0.7)
                else:
                    put(fr, self.chip2, y=self.chip2.y - 40 * (1 - k), scale=K.pop(t - P.t_full, 0.28, 0.6, 0.08), alpha=k)
        return fr

    # ---------- после ----------
    def post_s(self, P):
        return POST_S

    def post_frames(self, P):
        self._build()
        fl = K.last_frame(P).half()
        bgb = K.core.blur(fl)
        T = self.T
        for i in range(int(round(POST_S * FPS))):
            t = i / FPS
            k = K.ease_out(t / 0.3)
            fr = fl * (1 - k) + bgb * T["tint"] * k
            a1 = K.clamp01((t - 0.1) / 0.2)
            put(fr, self.r_pill, y=self.r_pill.y + 20 * (1 - a1), alpha=a1)
            for s in self.r_words:
                put(fr, s, y=s.y + 20 * (1 - a1), alpha=a1 * 0.8)
            for s in self.r_strikes:
                put(fr, s, y=s.y + 20 * (1 - a1), alpha=a1 * 0.9)
            if t >= 0.45:
                put(fr, self.f_pill, scale=K.pop(t - 0.45, 0.3, 0.4, 0.1))
            for j, s in enumerate(self.f_words):
                dt = t - 0.6 - j * 0.07
                if dt > 0:
                    e = K.ease_out(dt / 0.22)
                    put(fr, s, y=s.y + 40 * (1 - e), alpha=min(1, dt / 0.12))
            tc = 0.6 + len(self.f_words) * 0.07 + 0.2
            if t >= tc:
                put(fr, self.ring, scale=K.pop(t - tc, 0.28, 0.3, 0.1))
                put(fr, self.ck[min(10, int((t - tc - 0.12) / 0.25 * 10)) if t > tc + 0.12 else 0])
            yield fr

    def extra_sfx(self, P):
        o = P.off + P.t_end
        self._build()
        tc = 0.6 + len(self.f_words) * 0.07 + 0.2
        ev = [(0.0, K.snd("stamp")), (1.3, K.snd("scribble", 1))]
        if len(self.myth) > 1:
            ev.append((1.5, K.snd("scribble", 2)))
        ev += [(1.95, "pop"), (2.5, "whoosh"), (P.off + P.t_full, "pop"),
               (o, "whoosh"), (o + 0.45, K.snd("stamp")), (o + tc, "ding"), (o + tc + 0.1, K.snd("sparkle"))]
        return ev
