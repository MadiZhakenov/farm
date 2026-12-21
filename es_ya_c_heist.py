"""Яндекс «ES YA», концепция 12 «Ограбление» — план операции.

До основы (~3.6 с): доска-«чертёж» с планом, быстрые склейки камерой по доске: «ПЛАН ОПЕРАЦИИ» → карточка «ЦЕЛЬ: <цель из
вопроса>» (крупно) → «КОМАНДА:» и три полароида по очереди (Егор — стоп-кадр, телефон, строка поиска) → красные нити →
штамп «СОВЕРШЕННО СЕКРЕТНО». Штампы с глухим ударом, вжухи на склейках.
Основа: холодно-тёплый «киношный» цвет и полосы кино на Егоре, две вспышки-вставки доски, наезд на «Погнали!» + штамп
«ОПЕРАЦИЯ НАЧАЛАСЬ»; над телефоном — этапы («ЭТАП 1 · ВХОД», «ЭТАП 2 · ВОПРОС», «ЭТАП 3 · «НАЙТИ»», «ДОСТУП ПОЛУЧЕН»),
тиканье под набор, щелчок сейфа на ответе; на «Поздравляю» — штамп «МИССИЯ ВЫПОЛНЕНА».
После (~2 с): доска, карточка цели перечёркнута штампом «ВЫПОЛНЕНО».
Музыка — hiphop90s из noCID.

Переменные: цель (из вопроса), название операции, полароид Егора, порядок/подписи команды, цвет доски, трек.
"""
from __future__ import annotations

import math
import zlib

import numpy as np
import torch
from PIL import Image, ImageDraw

import es_ya_kit_genre as K
from es_ya_kit_genre import RED, YELLOW, WHITE, W, H, FPS, DEV, Tex, comp, font, text_img

GOALS = {  # вопрос → цель операции
    "Как устроить вечеринку-сюрприз": ["вечеринка-сюрприз"],
    "Как организовать Тайного Санту в офисе": ["Тайный Санта", "в офисе"],
    "Придумай короткий тост на Новый год для коллег": ["идеальный тост", "для коллег"],
}
BOARDS = [(14, 26, 43), (18, 22, 30), (24, 20, 18)]
STILLS = [3.2, 6.8, 9.0]
TRACKS = ["hiphop90s_617537.mp3", "hiphop_525029.mp3", "trap_623043.mp3"]


def stamp_img(lines, size=74, color=RED, angle=-10) -> Image.Image:
    t = text_img(lines, font("display-heavy", size), fill=color + (255,), shadow=0, track=6, pad=10, lh=1.0)
    w, h = t.width + 60, t.height + 40
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, w - 5, h - 5), 14, outline=color + (255,), width=9)
    im.alpha_composite(t, (30, 20))
    # «потёртость» штампа
    a = np.asarray(im).copy()
    rnd = np.random.default_rng(7)
    a[..., 3] = (a[..., 3] * (rnd.uniform(0, 1, a.shape[:2]) > 0.12) * 0.92).astype(np.uint8)
    return Image.fromarray(a).rotate(angle, expand=True, resample=Image.BICUBIC)


class Hooks:
    def __init__(self, a: dict, var: int | None = None):
        self.a = a
        seed = zlib.crc32(a["q"].encode()) if var is None else var
        self.rnd = np.random.default_rng(seed)
        self.goal = GOALS.get(a["q"], [a["q"]])
        self.board_c = BOARDS[seed % len(BOARDS)]
        self.still = STILLS[seed % len(STILLS)]
        self.music = K.NOCID / TRACKS[seed % len(TRACKS)]
        self.music_db = -19
        self.last = None
        self._ready = False  # видеопамять — только внутри render (под gpu_slot), не в очереди

    def _ensure(self):
        if not self._ready:
            self._build()
            self._ready = True

    # ---------- графика ----------
    def _polaroid(self, inner: Image.Image, label: str, angle: float) -> Tex:
        pw, ph = 230, 290
        p = K.rrect(pw, ph, 6, (245, 243, 236, 255))
        inner = inner.resize((pw - 24, pw - 24), Image.LANCZOS)
        p.paste(inner.convert("RGB"), (12, 12))
        lab = text_img([label], font("display-bold", 30 if len(label) > 8 else 36), fill=(30, 30, 34), shadow=0, pad=4)
        p.alpha_composite(lab, ((pw - lab.width) // 2, pw - 12 + (ph - pw + 12 - lab.height) // 2))
        d = ImageDraw.Draw(p)
        d.ellipse((pw // 2 - 11, 2, pw // 2 + 11, 24), fill=RED + (255,))  # кнопка-булавка
        return Tex(K.drop_shadow(p.rotate(angle, expand=True, resample=Image.BICUBIC), blur=10, alpha=150, off=(0, 8)))

    def _build(self):
        bc = torch.tensor(self.board_c, device=DEV, dtype=torch.half)
        bg = bc.expand(H, W, 3).clone()
        g = torch.zeros(H, W, device=DEV, dtype=torch.half)
        g[::60, :] = 1; g[:, ::60] = 1
        g[1::60, :] = 0.5; g[:, 1::60] = 0.5
        bg = bg + g[..., None] * K.tv(60, 90, 130) * 0.35
        self.board_bg = bg * K.vignette(0.5)
        self.t_title = Tex(text_img(["ПЛАН ОПЕРАЦИИ"], font("display-heavy", 76), fill=WHITE, track=10, shadow=160))
        # карточка цели
        f_goal = font("display-heavy", 64 if max(len(s) for s in self.goal) <= 18 else 52)
        gl = text_img(self.goal, f_goal, fill=(20, 20, 24), shadow=0, pad=6, lh=1.02)
        cw, ch = 640, 120 + gl.height + 40
        card = K.rrect(cw, ch, 10, (250, 248, 240, 255))
        hd = text_img(["ЦЕЛЬ:"], font("display-heavy", 54), fill=RED, shadow=0, pad=4, track=6)
        card.alpha_composite(hd, (40, 34))
        card.alpha_composite(gl, ((cw - gl.width) // 2, 34 + hd.height + 18))
        self.card_h = ch
        self.t_card = Tex(K.drop_shadow(card.rotate(-2, expand=True, resample=Image.BICUBIC)))
        self.t_team = Tex(text_img(["КОМАНДА:"], font("display-heavy", 56), fill=YELLOW, track=8, shadow=160))
        eg = K.src_frame(self.still).clamp(0, 255).byte().cpu().numpy()[60:760, 190:890]
        ph = Image.new("RGBA", (400, 400), (12, 12, 14, 255))
        dd = ImageDraw.Draw(ph)
        dd.rounded_rectangle((110, 30, 290, 370), 34, fill=(5, 5, 6, 255), outline=(80, 80, 86, 255), width=6)
        dd.text((200, 200), "Я", font=font("display-bold", 92), fill=RED, anchor="mm")
        sb = Image.new("RGBA", (400, 400), (30, 32, 40, 255))
        bar = K.search_bar(360)
        sb.alpha_composite(bar, (20, (400 - bar.height) // 2))
        self.t_pol = [self._polaroid(Image.fromarray(eg), "Егор", -6), self._polaroid(ph, "телефон", 3),
                      self._polaroid(sb, "строка поиска", -3)]
        self.pol_x = [270, 540, 810]
        # нити
        st = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(st)
        for x in self.pol_x:
            d.line((540, 560 + ch // 2 - 10, x, 950), fill=(220, 30, 20, 230), width=5)
        d.line((270, 950, 810, 950), fill=(220, 30, 20, 200), width=4)
        self.t_strings = Tex(st.crop((200, 500, 880, 1000)))
        self.t_secret = Tex(stamp_img(["СОВЕРШЕННО", "СЕКРЕТНО"], 66, angle=-11))
        self.t_go = Tex(stamp_img(["ОПЕРАЦИЯ", "НАЧАЛАСЬ"], 70, angle=-8))
        self.t_done = Tex(stamp_img(["МИССИЯ", "ВЫПОЛНЕНА"], 86, angle=-9))
        self.t_done_s = Tex(stamp_img(["ВЫПОЛНЕНО"], 78, angle=-12))
        chip = lambda s: Tex(K.drop_shadow(self._chip(s), blur=8, alpha=130, off=(0, 4)))
        self.t_st = [chip("ЭТАП 1 · ВХОД"), chip("ЭТАП 2 · ВОПРОС"), chip("ЭТАП 3 · «НАЙТИ»"), chip("ДОСТУП ПОЛУЧЕН")]
        for nm, tex, cx, cy in [("title", self.t_title, 540, 330), ("card", self.t_card, 540, 560), ("team", self.t_team, 540, 820),
                                ("secret", self.t_secret, 540, 1380), ("go", self.t_go, 540, 1250), ("done", self.t_done, 540, 1250),
                                ("st2", self.t_st[2], 540, 262), ("pol3", self.t_pol[2], 810, 1080)]:
            K.safe(nm, tex, cx, cy, pad=20)

    def _chip(self, s):
        t = text_img([s], font("display-bold", 46), fill=WHITE, shadow=0, pad=6, track=3)
        im = K.rrect(t.width + 70, 86, 12, (18, 20, 26, 235), outline=RED + (255,), width=4)
        im.alpha_composite(t, (35, (86 - t.height) // 2))
        return im

    def board(self, t: float, upto: float = 99.0) -> torch.Tensor:
        """Доска в момент t своей анимации (upto — после этого всё уже стоит)."""
        t = min(t, upto)
        fr = self.board_bg.clone()
        comp(fr, self.t_title, 540, 330, alpha=min(1, t / 0.15))
        if t >= 0.3:
            comp(fr, self.t_card, 540, 560, scale=1 + 0.5 * (1 - K.ease_out((t - 0.3) / 0.12)))
        if t >= 2.05:
            comp(fr, self.t_strings, 540, 750, alpha=min(1, (t - 2.05) / 0.3))
        if t >= 1.0:
            comp(fr, self.t_team, 540, 820, alpha=min(1, (t - 1.0) / 0.1))
        for i, x in enumerate(self.pol_x):
            t0 = 1.2 + 0.3 * i
            if t >= t0:
                comp(fr, self.t_pol[i], x, 1080, scale=1 + 0.6 * (1 - K.ease_out((t - t0) / 0.1)))
        return fr

    def plan_kw(self):
        self._ensure()
        return dict(scale=0.86, top=330)

    # ---------- до основы ----------
    SHOTS = [(0.0, 1.0, 540, 700), (0.55, 1.22, 540, 600), (1.15, 1.6, 270, 1080), (1.45, 1.6, 540, 1080),
             (1.75, 1.6, 810, 1080), (2.05, 1.0, 540, 960)]

    def pre_s(self, P):
        return 3.6

    def pre_frames(self, P):
        for i in range(int(3.6 * FPS)):
            t = i / FPS
            sh = [s for s in self.SHOTS if s[0] <= t][-1]
            fr = self.board(t)
            if t >= 2.7:
                u = t - 2.7
                comp(fr, self.t_secret, 540, 1380, scale=1 + 0.8 * (1 - K.ease_out(u / 0.1)))
            z = sh[1] * (1 + 0.04 * (t - sh[0]))
            if t >= 2.7:
                z = 1.0 + 0.05 * (t - 2.7)
            fr = K.zoom(fr, z, sh[2], sh[3])
            if 2.7 <= t < 2.85:
                fr = torch.roll(fr, shifts=(int(math.sin(t * 120) * 10), 0), dims=(0, 1))
            yield fr

    # ---------- поверх основы ----------
    def _grade(self, fr, k=1.0):
        x = fr / 255
        l = K.lum(x)
        y = x + K.tv(-0.02, 0.05, 0.08) * (1 - l) ** 2 + K.tv(0.07, 0.025, -0.05) * l ** 2
        y = y.clamp(0, 1)
        y = (y * y * (3 - 2 * y) * 0.4 + y * 0.6) * 255
        return fr * (1 - k) + y * k

    def _bars(self, fr, h):
        h = int(h)
        if h > 0:
            fr[:h] = 0
            fr[H - h:] = 0
        return fr

    def overlay(self, t, fr, P):
        egor = t < 11.75 or t >= P.t_out + 0.15
        if egor:
            if 9.9 <= t < 10.7:  # наезд на «Погнали!»
                fr = K.zoom(fr, 1 + 0.2 * K.ease_out((t - 9.9) / 0.12), 600, 520)
            fr = self._grade(fr)
            for f0, cx, cy, z in ((4.6, 540, 600, 1.3), (7.4, 540, 1080, 1.15)):  # вспышки-вставки доски
                if f0 <= t < f0 + 5 / FPS:
                    fr = K.zoom(self.board(9), z, cx, cy)
            hb = 140 if t < 11.75 else 140 * min(1, (t - P.t_out - 0.15) / 0.25)
            if t >= 11.4 and t < 11.75:
                hb = 140 * (1 - (t - 11.4) / 0.35)
            fr = self._bars(fr, hb)
        elif 14.88 <= t < 20.6:
            fr = self._grade(fr, 0.7)
        # штампы на Егоре
        if 10.0 <= t < 11.6:
            u = t - 10.0
            comp(fr, self.t_go, 540, 1250, scale=1 + 0.8 * (1 - K.ease_out(u / 0.1)), alpha=min(1, (11.6 - t) / 0.15))
        if t >= P.t_out + 0.45:
            u = t - P.t_out - 0.45
            comp(fr, self.t_done, 540, 1250, scale=1 + 0.9 * (1 - K.ease_out(u / 0.1)))
            if u < 0.12:
                fr = torch.roll(fr, shifts=(int(math.sin(u * 140) * 10), 0), dims=(0, 1))
        # этапы над телефоном
        for i, (a, b) in enumerate([(12.1, 14.85), (P.t_type, P.t_find), (P.t_find, P.t_ans), (P.t_ans, P.t_out)]):
            if a <= t < b:
                comp(fr, self.t_st[i], 540, 262, scale=1 + 0.4 * (1 - K.ease_out((t - a) / 0.1)))
        if t >= P.t_end - 3 / FPS:
            self.last = fr.clone()
        return fr

    # ---------- после ----------
    def post_s(self, P):
        return 2.0

    def post_frames(self, P):
        for i in range(int(2.0 * FPS)):
            u = i / FPS
            fr = self.board(9)
            if u >= 0.3:
                comp(fr, self.t_done_s, 540, 580, scale=1 + 0.8 * (1 - K.ease_out((u - 0.3) / 0.1)))
            fr = K.zoom(fr, 1.0 + 0.04 * u, 540, 800)
            if u < 0.15:  # склейка из последнего кадра основы
                fr = self.last * (1 - u / 0.15) + fr * (u / 0.15) if self.last is not None else fr
            yield fr

    # ---------- звук ----------
    def extra_sfx(self, P):
        r, o = self.rnd, P.off
        ev = [(0.0, "whoosh"), (0.3, K.thud(r)), (0.55, "whoosh"), (1.0, "tick"), (1.15, "whoosh"), (1.2, K.thud(r, 0.6)),
              (1.45, "whoosh"), (1.5, K.thud(r, 0.6)), (1.75, "whoosh"), (1.8, K.thud(r, 0.6)), (2.05, "whoosh"),
              (2.7, K.thud(r)), (2.7, "boom"),
              (o + 4.6, "whoosh"), (o + 7.4, "whoosh"), (o + 10.0, K.thud(r)),
              (o + 12.1, K.thud(r, 0.5)), (o + P.t_type, K.thud(r, 0.5)), (o + P.t_find, K.thud(r, 0.5)),
              (o + P.t_find - 1.4, "riser"), (o + P.t_ans, K.clunk(r)), (o + P.t_out + 0.45, K.thud(r)), (o + P.t_out + 0.45, "boom"),
              (o + P.t_end + 0.3, K.thud(r))]
        k = P.t_type
        while k < P.t_find:  # тиканье под набор
            ev.append((o + k, "tick"))
            k += 0.5
        return ev
