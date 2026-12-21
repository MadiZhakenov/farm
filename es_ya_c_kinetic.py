"""Яндекс «ES YA», концепция 26 «Кинетическая типографика» (es_ya_core.py … --concept kinetic).

Вся речь Егора — крупные слова, которые выскакивают ровно на его голос (тайминги по словам: es_ya_words.WORDS):
  - Егор в кадре: блок слов на груди (лицо и плашка «ЕГОР СВИРСКИЙ» свободны), ключевые слова — на плашках цветов бренда;
    фон под словами слегка притемнён;
  - «Погнали!» — полноэкранная карточка цвета бренда с огромным словом (бум), уходит вверх с размытием;
  - телефон на весь экран (масштаб 0.8, верх 440): слова в полосе над телефоном, мимо ответа;
  - Егор сверху + телефон снизу: слова между лицом и телефоном;
  - набор вопроса: вопрос печатается НА ВЕСЬ ЭКРАН (крупно, переносы по смыслу, каретка) синхронно с клавиатурой основы,
    затем карточка «влетает» в строку поиска телефона;
  - «Поздравляю…» — снова слова на груди, финальное «ИИ!» — гигантская плашка; в конце карточка «ya.ru».

Переменные ролика (v = ES_YA_VAR / a["var"] / хэш вопроса): вопрос+ответ · цветовая схема (3) · анимация появления слов (3:
  выскок с перелётом / подъём снизу / падение сверху) · музыка (3) · финальная карточка (3).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter

import es_ya_core as core
from es_ya_phone import typing_plan
from es_ya_words import (BLK, RED, WHT, YEL, WORDS, base_t, blend, blend_c, ease_in, ease_out, ease_out_back, font, pick_var,
                         text_w, to_t, word_sprite)

ROOT = Path(__file__).resolve().parent
W, H, FPS = core.W, core.H, core.FPS
DEV = core.DEV
MUSIC_DIR = ROOT / "downloads/yt_music_fix_1119/noCID"
MUSICS = ["funk_527077", "house_614889", "hiphop_525029"]
DARK = (20, 20, 22)

SCHEMES = [  # h1 — главная плашка, h2 — вторая; card — карточки на весь экран
    dict(name="red", h1=(RED, WHT), h2=(YEL, BLK), type_bg=YEL, type_fg=BLK, caret=RED, tag=(RED, WHT),
         go_bg=RED, go_fg=WHT, go_acc=YEL, end_bg=RED, end_fg=WHT, end_acc=YEL),
    dict(name="yellow", h1=(YEL, BLK), h2=(WHT, RED), type_bg=RED, type_fg=WHT, caret=YEL, tag=(WHT, RED),
         go_bg=YEL, go_fg=BLK, go_acc=RED, end_bg=YEL, end_fg=BLK, end_acc=RED),
    dict(name="black", h1=(WHT, BLK), h2=(RED, WHT), type_bg=DARK, type_fg=WHT, caret=RED, tag=(RED, WHT),
         go_bg=DARK, go_fg=WHT, go_acc=RED, end_bg=DARK, end_fg=WHT, end_acc=RED),
]
ANIMS = ["pop", "rise", "drop"]
ENDS = [("Теперь вы умеете", "ya.ru"), ("Спросите сами", "ya.ru"), ("Курс пройден", "ya.ru")]

# области: chest — на груди Егора (лицо до y≈560, плашка «ЕГОР СВИРСКИЙ» y 1410–1610 до 2.8 с), band — над телефоном (верх 440),
# split — между лицом и телефоном (14.88–20.6)
REG = dict(chest=(640, 1360, 104), band=(205, 425, 92), split=(585, 850, 88))
SPLIT_END = 20.58

# карточки слов: (область, [строки: [(слово-ключ из WORDS, стиль)]]); стиль: w — белое, h1/h2 — плашки
# слово-ключ: "X:3" — индекс в WORDS["X"]; несколько слов в одном токене — "X:12+X:13"
CARDS = [
    ("chest", [[("X:0", "w")], [("X:1", "w"), ("X:2", "w"), ("X:3", "w")], [("X:4", "w")]]),
    ("chest", [[("X:5", "w"), ("X:6", "h1")], [("X:7", "w")], [("X:8", "h2")]]),
    ("chest", [[("X:9", "w"), ("X:10", "w")], [("X:11", "w")], [("X:12+X:13", "h1")]]),
    ("chest", [[("X:14", "w")], [("X:15", "h2")]]),
    ("chest", [[("X:16", "w"), ("X:17", "w"), ("X:18", "w")], [("X:19", "w")], [("X:20", "h1")]]),
    ("go", None),                                                  # «Погнали!» — карточка на весь экран
    ("band", [[("O:0", "w"), ("O:1", "w")]]),
    ("band", [[("O:2", "w")], [("O:3", "h1")]]),
    ("band", [[("O:4", "w")], [("O:5", "w"), ("O:6", "w")]]),
    ("split", [[("O:7", "w")], [("O:8+O:9", "h1")]]),
    ("split", [[("P:0", "w"), ("P:1", "w"), ("P:2", "w")], [("P:3", "w"), ("P:4", "w")]]),
    ("split", [[("P:5", "h2")]]),
    ("split", [[("P:6", "w"), ("P:7", "w"), ("P:8", "w")], [("P:9", "w"), ("P:10", "w")]]),
    ("split", [[("P:11", "h1")]]),
    ("type", None),                                                # вопрос на весь экран
    ("band", [[("N:0", "w")], [("N:1", "w"), ("N:2", "h1")]]),
    ("band", [[("G:0", "h2")]]),
    ("band", [[("G:1", "w"), ("G:2", "w")], [("G:3", "w"), ("G:4", "h1")]]),
    ("band", [[("G:5", "w"), ("G:6", "w")], [("G:7", "w"), ("G:8", "w")]]),
    ("chest", [[("F:0", "h2")]]),
    ("chest", [[("F:1", "w"), ("F:2", "w")], [("F:3", "w")], [("F:4", "w")]]),
    ("giant", [[("F:5", "h1")]]),
]


def clean(s: str) -> str:
    """Слово для экрана: заглавные, без запятых и точек на концах (кроме «!»)."""
    s = s.upper()
    while s and s[-1] in ",.":
        s = s[:-1]
    return s


def meaning_lines(q: str, f, max_w: int) -> list[str]:
    """Перенос по смыслу: жадно по ширине, предлог/союз в конце строки уезжает на следующую."""
    small = {"в", "на", "с", "к", "по", "для", "и", "а", "о", "у", "из", "от", "до", "за", "без", "что", "как", "не", "во", "со"}
    words, lines, cur = q.split(), [], []
    for w in words:
        if cur and text_w(" ".join(cur + [w]), f) > max_w:
            carry = []
            while len(cur) > 1 and cur[-1].lower().strip("«»") in small:
                carry.insert(0, cur.pop())
            lines.append(" ".join(cur))
            cur = carry
        cur.append(w)
    lines.append(" ".join(cur))
    return lines


class Hooks:
    def __init__(self, a: dict, v: int | None = None):
        self.a = a
        self.v = pick_var(a) if v is None else v
        self.sc = SCHEMES[self.v % 3]
        self.anim = ANIMS[(self.v // 3) % 3]
        self.end = ENDS[(self.v // 9) % 3]
        self.music = MUSIC_DIR / f"{MUSICS[(self.v // 27 + self.v) % 3]}.mp3"
        self.music_db = -21
        self.P = None

    def plan_kw(self):
        return dict(scale=0.8, top=440, hold=1.4)

    # ---------- подготовка (один раз) ----------
    def _prep(self, P):
        if self.P is P:
            return
        self.P = P
        tok_t = lambda key: base_t(WORDS[key.split(":")[0]][int(key.split(":")[1])][1], P)
        tok_s = lambda key: " ".join(clean(WORDS[k.split(":")[0]][int(k.split(":")[1])][0]) for k in key.split("+"))
        self.cards = []
        for i, (reg, lines) in enumerate(CARDS):
            if lines is None:
                self.cards.append(dict(kind=reg))
                continue
            if reg == "giant":
                y0, y1, size = 760, 1300, 300
            else:
                y0, y1, size = REG[reg]
            rows = []
            for ln in lines:
                toks = []
                for key, style in ln:
                    s = tok_s(key)
                    toks.append(dict(s=s, t0=tok_t(key.split("+")[0]), style=style))
                rows.append(toks)
            self.cards.append(dict(kind="words", reg=reg, rows=rows, y0=y0, y1=y1, size=size))
        # время входа/выхода карточек
        for c in self.cards:
            if c["kind"] == "words":
                c["t_in"] = min(t["t0"] for r in c["rows"] for t in r)
        go_t = base_t(WORDS["X"][21][1], P)
        for i, c in enumerate(self.cards):
            if c["kind"] == "go":
                c["t_in"], c["t_out"] = go_t - 0.03, go_t + 0.80
            elif c["kind"] == "type":
                c["t_in"], c["t_out"] = SPLIT_END + 0.04, P.t_find - 0.12
        for i, c in enumerate(self.cards):
            if c["kind"] != "words":
                continue
            nxt = self.cards[i + 1] if i + 1 < len(self.cards) else None
            c["t_out"] = nxt["t_in"] - 0.02 if nxt else P.t_end + 5
            if c["reg"] == "band" and c["t_in"] < 14.88 <= c["t_out"] + 0.2:
                c["t_out"] = 14.70                      # полоса над телефоном пустеет до появления лица
            if c["reg"] == "split":
                c["t_out"] = min(c["t_out"], SPLIT_END - 0.2)
            if c["reg"] == "band" and c["t_in"] > P.t_find:
                c["t_out"] = min(c["t_out"], P.t_out - 0.12)
            if c["reg"] == "band" and c["t_in"] < 11.75:
                c["t_in"] = 11.80                       # «Берём телефон» — вместе с прилётом телефона
                for r in c["rows"]:
                    for k, t in enumerate(r):
                        t["t0"] = max(t["t0"], 11.80 + 0.08 * k)
        # спрайты и раскладка
        for c in self.cards:
            if c["kind"] == "words":
                self._layout(c)
        self.dim = self._dim_tensor()
        self._type_prep(P)
        self._go_prep()

    def _sprite(self, s, style, size):
        if style == "w":
            return word_sprite(s, size, fill=WHT)
        box, fg = self.sc[style]
        return word_sprite(s, size, fill=fg, box=box, pad_x=int(size * 0.2), pad_y=int(size * 0.06), radius=int(size * 0.2))

    def _layout(self, c):
        y0, y1, size = c["y0"], c["y1"], c["size"]
        max_w = 790
        while True:
            imgs = [[self._sprite(t["s"], t["style"], size) for t in r] for r in c["rows"]]
            gap = int(size * 0.22)
            widths = [sum(im.width - 60 for im in r) + gap * (len(r) - 1) for r in imgs]
            line_h = int(size * 1.18)
            if max(widths) <= max_w and line_h * len(imgs) <= (y1 - y0) + 20:
                break
            size = int(size * 0.92)
        total = line_h * len(imgs)
        cy0 = (y0 + y1) / 2 - total / 2
        for r, (row, ims) in enumerate(zip(c["rows"], imgs)):
            x = 540 - widths[r] / 2
            cy = cy0 + line_h * (r + 0.5)
            for t, im in zip(row, ims):
                t["spr"] = to_t(im)
                t["cx"] = x + (im.width - 60) / 2
                t["cy"] = cy
                x += im.width - 60 + gap
        c["size_fit"] = size

    def _dim_tensor(self):
        """Притемнение полосы под словами на груди (плавное сверху/снизу), H×1×1 множитель."""
        y = torch.arange(H, device=DEV).float()
        a, b = 600, 1400
        k = torch.clamp(torch.minimum((y - a) / 120, (b - y) / 120), 0, 1)
        return (1 - 0.32 * k).half()[:, None, None]

    # ---------- «Погнали!» ----------
    def _go_prep(self):
        sc = self.sc
        img = Image.new("RGB", (W, H), sc["go_bg"])
        d = ImageDraw.Draw(img)
        # фирменная «полоса» под словом и шум точек для фактуры
        rnd = np.random.default_rng(3)
        for _ in range(26):
            x, y, r = rnd.integers(0, W), rnd.integers(0, H), int(rnd.integers(6, 22))
            col = tuple(int(c * 0.88 + (255 if sum(sc["go_bg"]) < 200 else 0) * 0.12) for c in sc["go_bg"])
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)
        self.go_bg = torch.from_numpy(np.asarray(img)).to(DEV).half()
        f = font("display-heavy", 210)
        word = "ПОГНАЛИ!"
        size = 210
        while text_w(word, font("display-heavy", size)) > 790:
            size -= 6
        self.go_word = to_t(word_sprite(word, size, fill=sc["go_fg"], shadow=sum(sc["go_bg"]) < 400))
        bar = Image.new("RGBA", (700, 34), (0, 0, 0, 0))
        ImageDraw.Draw(bar).rounded_rectangle([0, 0, 699, 33], 17, fill=tuple(sc["go_acc"]) + (255,))
        self.go_bar = to_t(bar)

    def _go(self, t, fr, c):
        p = t - c["t_in"]
        out = max(0.0, (t - c["t_out"]) / 0.24)
        if out >= 1:
            return fr
        ent = ease_out(p / 0.12)
        card = self.go_bg.clone()
        k = 1.35 - 0.35 * ease_out_back(p / 0.3, 1.2)
        card = blend_c(card, self.go_word, 540, 900, k)
        bw = ease_out((p - 0.12) / 0.3)
        if bw > 0:
            bar = self.go_bar[:, : max(2, int(self.go_bar.shape[1] * bw))]
            card = blend(card, bar, 190, 1060)
        dy = int(-H * ease_in(out))
        if dy == 0 and ent >= 1:
            return card
        res = fr.clone()
        top = dy
        y0, y1 = max(0, top), min(H, top + H)
        if y1 > y0:
            res[y0:y1] = card[y0 - top:y1 - top] * ent + res[y0:y1] * (1 - ent)
        return res

    # ---------- вопрос на весь экран ----------
    def _type_prep(self, P):
        q = self.a["q"]
        self.plan = typing_plan(q, 3.2, seed=0)
        size = 124
        while True:
            f = font("display-bold", size)
            lines = meaning_lines(q, f, 780)
            lh = int(size * 1.16)
            if len(lines) * lh <= 880 and all(text_w(l, f) <= 800 for l in lines):
                break
            size -= 6
        self.t_font, self.t_lines, self.t_lh = f, lines, lh
        total = len(lines) * lh
        y0 = 980 - total / 2
        self.t_pos = []
        for i, l in enumerate(lines):
            self.t_pos.append((540 - text_w(l, f) / 2, y0 + i * lh))
        sc = self.sc
        bg = Image.new("RGBA", (W, H), tuple(sc["type_bg"]) + (255,))
        d = ImageDraw.Draw(bg)
        # метка «ВОПРОС» и тонкие линии строки поиска
        tf = font("display-heavy", 46)
        lab = "ПИШЕМ ВОПРОС"
        tw = text_w(lab, tf)
        tb, tfg = sc["tag"]
        d.rounded_rectangle([540 - tw / 2 - 30, y0 - 150, 540 + tw / 2 + 30, y0 - 70], 40, fill=tuple(tb) + (255,))
        d.text((540 - tw / 2, y0 - 142), lab, font=tf, fill=tuple(tfg) + (255,))
        line_col = tuple(int(c * 0.8 + (128 if sum(sc["type_bg"]) < 200 else 0) * 0.2) for c in sc["type_fg"])
        d.rounded_rectangle([140, y0 + total + 50, 940, y0 + total + 58], 4, fill=tuple(sc["caret"]) + (255,))
        self.t_bg = bg
        self.t_cache = (None, None)
        self.t_field = (540, 440 + 0.8 * (44 + 150 + 60))  # строка поиска телефона в полноэкранной части

    def _type_img(self, n: int, caret: bool):
        key = (n, caret)
        if self.t_cache[0] == key:
            return self.t_cache[1]
        img = self.t_bg.copy()
        d = ImageDraw.Draw(img)
        left = n
        cx, cy = self.t_pos[0]
        for (x, y), l in zip(self.t_pos, self.t_lines):
            part = l[:max(0, left)]
            if part:
                d.text((x, y), part, font=self.t_font, fill=tuple(self.sc["type_fg"]) + (255,))
            if left <= len(l):
                cx, cy = x + text_w(part, self.t_font), y
                left = -1
                break
            left -= len(l) + 1
            cx, cy = x + text_w(l, self.t_font), y
        if caret:
            asc, desc = self.t_font.getmetrics()
            d.rectangle([cx + 6, cy + 10, cx + 16, cy + asc + desc - 6], fill=tuple(self.sc["caret"]) + (255,))
        t = torch.from_numpy(np.asarray(img.convert("RGB"))).to(DEV).half()
        self.t_cache = (key, t)
        return t

    def _type(self, t, fr, c, P):
        p_in = (t - c["t_in"]) / 0.26
        p_out = (t - c["t_out"]) / 0.3
        if p_out >= 1:
            return fr
        f = int((t - P.t_type) * FPS)
        n = 0 if f < 0 else self.plan[min(f, len(self.plan) - 1)]
        caret = (n < len(self.a["q"]) and f >= 0) or int(t * 2.6) % 2 == 0
        card = self._type_img(n, caret)
        if p_out <= 0:
            k = ease_out(p_in)
            if k >= 1:
                return card
            top = int(H * (1 - k))
            res = fr.clone()
            res[top:] = card[:H - top]
            return res
        # уход: карточка сжимается в строку поиска телефона
        e = ease_in(p_out) if p_out < 1 else 1
        s = 1 - 0.8 * ease_out(p_out)
        fx, fy = self.t_field
        cx, cy = 540 + (fx - 540) * ease_out(p_out), 960 + (fy - 960) * ease_out(p_out)
        spr = torch.cat([card / 255, torch.ones_like(card[..., :1])], -1)
        return blend_c(fr, spr, cx, cy, s, alpha=1 - e)

    # ---------- кадр ----------
    def _word_state(self, t, tok, c):
        lead = 0.05
        p = (t - tok["t0"] + lead) / 0.24
        if p < 0:
            return None
        a = min(1.0, p * 3)
        if self.anim == "pop":
            k, dy = 0.35 + 0.65 * ease_out_back(p, 2.0), 0
        elif self.anim == "rise":
            k, dy = 1.0, 70 * (1 - ease_out(p))
        else:
            k, dy = 1.0 + 0.5 * (1 - ease_out(p)), -60 * (1 - ease_out(p))
        if tok["style"] != "w" and self.anim != "pop":
            k *= 1 + 0.12 * math.sin(min(1.0, p) * math.pi)
        q = (t - c["t_out"]) / 0.18
        if q > 0:
            e = ease_in(q)
            dy -= 90 * e
            a *= max(0.0, 1 - q)
        return k, dy, a

    def overlay(self, t, fr, P):
        self._prep(P)
        for c in self.cards:
            if c["kind"] == "go":
                if c["t_in"] <= t < c["t_out"] + 0.3:
                    fr = self._go(t, fr, c)
                continue
            if c["kind"] == "type":
                if c["t_in"] <= t < c["t_out"] + 0.32:
                    fr = self._type(t, fr, c, P)
                continue
            if not (c["t_in"] - 0.06 <= t < c["t_out"] + 0.2):
                continue
            if c["reg"] in ("chest", "giant"):
                w = min(1.0, (t - c["t_in"] + 0.06) / 0.2) * max(0.0, min(1.0, 1 - (t - c["t_out"]) / 0.2))
                fr = fr * (1 - w + w * self.dim)
            for row in c["rows"]:
                for tok in row:
                    stt = self._word_state(t, tok, c)
                    if stt is None:
                        continue
                    k, dy, a = stt
                    if a <= 0.01:
                        continue
                    fr = blend_c(fr, tok["spr"], tok["cx"], tok["cy"] + dy, k, a)
        return fr

    # ---------- звук ----------
    def extra_sfx(self, P):
        self._prep(P)
        ev = []
        for c in self.cards:
            if c["kind"] == "go":
                ev += [(P.off + c["t_in"], "boom"), (P.off + c["t_out"], "whoosh")]
            elif c["kind"] == "type":
                ev += [(P.off + c["t_in"], "whoosh"), (P.off + c["t_out"], "whoosh")]
            else:
                for row in c["rows"]:
                    for tok in row:
                        if tok["style"] != "w":
                            ev.append((P.off + tok["t0"] - 0.03, "pop"))
        ev.append((P.off + P.t_end + 0.05, "whoosh"))
        ev.append((P.off + P.t_end + 0.3, "ding"))
        return ev

    # ---------- финальная карточка ----------
    def post_s(self, P):
        return 1.5

    def post_frames(self, P):
        sc = self.sc
        top, big = self.end
        bg = Image.new("RGB", (W, H), sc["end_bg"])
        f1 = font("display-bold", 74)
        size = 250
        b = to_t(word_sprite(big, size, fill=sc["end_fg"], fname="display-heavy", shadow=sum(sc["end_bg"]) < 400))
        s1 = to_t(word_sprite(top, 74, fill=sc["end_fg"], fname="display-bold", shadow=sum(sc["end_bg"]) < 400))
        bar = Image.new("RGBA", (560, 26), (0, 0, 0, 0))
        ImageDraw.Draw(bar).rounded_rectangle([0, 0, 559, 25], 13, fill=tuple(sc["end_acc"]) + (255,))
        bar = to_t(bar)
        bgt = torch.from_numpy(np.asarray(bg)).to(DEV).half()
        n = int(round(self.post_s(P) * FPS))
        for i in range(n):
            t = i / FPS
            fr = bgt.clone()
            fr = blend_c(fr, s1, 540, 760 - 40 * (1 - ease_out(t / 0.3)), 1.0, min(1.0, t / 0.2))
            fr = blend_c(fr, b, 540, 930, 0.4 + 0.6 * ease_out_back((t - 0.08) / 0.35, 1.8), min(1.0, max(0.0, (t - 0.08) / 0.12)))
            bw = ease_out((t - 0.3) / 0.35)
            if bw > 0:
                fr = blend(fr, bar[:, :max(2, int(bar.shape[1] * bw))], 260, 1080)
            yield fr.clamp(0, 255).byte().cpu().numpy()
