"""Концепция 2 «Экстренный выпуск новостей» — пародия на ТВ-графику поверх основы es_ya_core.

  до основы 1.5 с: заставка «СРОЧНО / ЭКСТРЕННЫЙ ВЫПУСК» (красная и чёрная полосы, удар + новостной аккорд, вжух в Егора)
  Егор (0–11.75):  LIVE + «ПРЯМОЙ ЭФИР» слева сверху, часы справа; плашка «ЕГОР СВИРСКИЙ · корреспондент» только после
                   ухода своей плашки исходника (0.2–2.78 с), потом плашка темы; бегущая строка внизу (текст x 330–940)
  телефон на весь экран: плашка сверху (y 200–322) «ПРЯМОЕ ВКЛЮЧЕНИЕ · рубрика» + тема из вопроса; на ответе — «ОТВЕТ ПОЛУЧЕН»
  Егор сверху + телефон снизу: бегущая строка прилипает к верху телефона (между лицом и телефоном)
  финал: LIVE, бегущая строка и плашка «ИТОГИ ВЫПУСКА»
Переменные ролика (ES_YA_NEWS_V или a["variant"], по умолчанию crc32 вопроса): заголовок и подзаголовок заставки, подпись под
именем, плашка темы, строки бегущей строки (+ «Вопрос дня: …»), ярлык строки, надпись при ответе, итоговая плашка, цветовая
схема (красная / чёрная / жёлтая), скорость строки, часы, музыка. Тема вверху — a["topic"] или сокращённый вопрос.
"""
from __future__ import annotations

import math
import os
import random
import re
import zlib
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as core
from core.safe_zones import check_box

ROOT = Path(__file__).resolve().parent
FONTS = ROOT / "fonts/ys_yandex"
DEV, W, H, FPS, SR = core.DEV, core.W, core.H, core.FPS, core.SR
RED, YEL, BLK, WHT, INK = (252, 63, 29), (255, 204, 0), (0, 0, 0), (255, 255, 255), (16, 16, 18)
MUSIC = [ROOT / "downloads/yt_music_fix_1119/noCID/drama_491632.mp3", ROOT / "downloads/yt_music_fix_1119/noCID/trap_512482.mp3"]

# ---------- переменные ----------
PRE_HEAD = ["СРОЧНО", "МОЛНИЯ", "ВНИМАНИЕ", "СРОЧНО"]
PRE_SUB = ["ЭКСТРЕННЫЙ ВЫПУСК", "СПЕЦИАЛЬНЫЙ ВЫПУСК", "ВЫПУСК НОВОСТЕЙ ИИ", "ЭКСТРЕННЫЙ ВЫПУСК"]
ROLE = ["специальный корреспондент", "наш корреспондент", "ведущий выпуска", "ведущий курса по ИИ"]
RUBRIC = [("ТЕМА ВЫПУСКА", "ИИ — это проще, чем кажется"), ("ГЛАВНОЕ", "Курс по ИИ стартует прямо сейчас"),
          ("В ЦЕНТРЕ ВНИМАНИЯ", "Как пользоваться ИИ"), ("ТЕМА ДНЯ", "ИИ для всех")]
TICK_LABEL = ["СРОЧНО", "МОЛНИЯ", "НОВОСТИ"]
TICKER = ["Пользоваться ИИ можно научиться за один вопрос", "Курс длится меньше минуты",
          "Ответ появляется прямо под строкой поиска", "Вопрос можно задать своими словами",
          "Домашнее задание: задать свой вопрос", "ИИ — это не сложно, уверяет ведущий",
          "Курс по ИИ в эфире прямо сейчас", "Прогноз на сегодня: ясно, ответ найден",
          "Повторить курс можно в любой момент"]
TICK_END = ["Подробности — в строке поиска", "Следите за развитием событий в строке поиска"]
LIVE_SUB = ["ПРЯМОЙ ЭФИР", "В ЭФИРЕ"]
BAND_LABEL = ["ПРЯМОЕ ВКЛЮЧЕНИЕ", "С МЕСТА СОБЫТИЙ", "ПРЯМО СЕЙЧАС"]
ANS_LABEL = ["ОТВЕТ ПОЛУЧЕН", "ЕСТЬ ОТВЕТ", "ОТВЕТ НАЙДЕН"]
END_PLATE = [("ИТОГИ ВЫПУСКА", "Курс по ИИ пройден"), ("ИТОГИ ВЫПУСКА", "Вопрос задан — ответ получен"),
             ("ГЛАВНОЕ ЗА МИНУТУ", "ИИ освоен за один вопрос")]
SCHEMES = [  # плашка-ярлык, подпись, ярлык бегущей строки, акцент
    dict(lab=(RED, WHT), sub=(WHT, BLK), tick=(YEL, BLK), acc=YEL, ans=(YEL, BLK)),
    dict(lab=(INK, WHT), sub=(WHT, BLK), tick=(RED, WHT), acc=RED, ans=(RED, WHT)),
    dict(lab=(YEL, BLK), sub=(INK, WHT), tick=(RED, WHT), acc=RED, ans=(RED, WHT)),
]

QW = {"как", "что", "где", "почему", "зачем", "какой", "какие", "какая", "какое", "каким", "чем", "куда", "когда", "сколько",
      "можно", "ли", "придумай", "напиши", "посоветуй", "подскажи", "объясни", "расскажи"}
ADV = {"быстро", "вежливо", "необычно", "правильно", "легко", "просто", "красиво", "сразу", "бесплатно", "самому", "самой"}
PREP = {"на", "в", "во", "с", "со", "к", "ко", "по", "о", "об", "от", "для", "из", "за", "у", "про", "и", "а", "но", "без", "до",
        "если", "чтобы", "или", "при", "под", "над", "через"}


def short_topic(q: str) -> list[str]:
    """Тема из вопроса: без вопросительных слов, наречий и (если дальше не дательный) первого глагола. Список слов."""
    w = q.split(",")[0].strip(" ?!.").split()
    w = [x for x in w if x.lower() not in ADV]
    i = 0
    while i < len(w) - 1 and w[i].lower() in QW:
        i += 1
    w = w[i:]
    if len(w) > 2 and re.search(r"(ть|ти|чь|ться|тись)$", w[0].lower()) and w[1].lower() not in PREP \
            and not w[1].lower().endswith(("у", "ю", "е", "ам", "ям")):
        w = w[1:]
    while w and w[0].lower() in PREP:
        w = w[1:]
    return w or q.split()


# ---------- графика ----------
_FC: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    k = (name, size)
    if k not in _FC:
        _FC[k] = ImageFont.truetype(str(FONTS / f"4_{name}.woff2"), size)
    return _FC[k]


def tw(f, s, track=0):
    return f.getlength(s) if not track else sum(f.getlength(c) for c in s) + track * (len(s) - 1)


def cap(f):
    return -f.getbbox("Н", anchor="ls")[1]


def draw_t(d, x, yb, s, f, fill, track=0):
    if not track:
        d.text((x, yb), s, font=f, fill=fill, anchor="ls")
        return
    for c in s:
        d.text((x, yb), c, font=f, fill=fill, anchor="ls")
        x += f.getlength(c) + track


def fit(name, s, max_w, size, min_size, track=0):
    while size > min_size and tw(font(name, size), s, track) > max_w:
        size -= 1
    return font(name, size)


class L:
    """Слой: (h, w, 4) half cuda, rgb домножен на альфу (0..255), альфа 0..1; pad — поля под тень."""

    def __init__(self, im: Image.Image, pad: int = 0):
        a = np.asarray(im.convert("RGBA")).astype(np.float32)
        al = a[..., 3:] / 255
        self.t = torch.from_numpy(np.concatenate([a[..., :3] * al, al], 2)).to(DEV).half()
        self.h, self.w, self.pad = self.t.shape[0], self.t.shape[1], pad
        self.iw, self.ih = self.w - 2 * pad, self.h - 2 * pad  # размер без тени


def put(fr, lay, x, y, k=1.0, x0=0, x1=W, y0=0, y1=H, t=None):
    """Наложить слой (левый верх плашки без тени в (x, y)); k — прозрачность; x0..x1/y0..y1 — обрезка (шторки)."""
    if k <= 0.003:
        return fr
    t = lay.t if t is None else t
    x, y = int(round(x)) - lay.pad, int(round(y)) - lay.pad
    h, w = t.shape[:2]
    X0, X1 = max(x, int(x0), 0), min(x + w, int(round(x1)), W)
    Y0, Y1 = max(y, int(y0), 0), min(y + h, int(round(y1)), H)
    if X0 >= X1 or Y0 >= Y1:
        return fr
    s = t[Y0 - y:Y1 - y, X0 - x:X1 - x]
    if k < 1:
        s = s * k
    fr[Y0:Y1, X0:X1] = fr[Y0:Y1, X0:X1] * (1 - s[..., 3:]) + s[..., :3]
    return fr


def scaled(lay, s):
    if abs(s - 1) < 1e-3:
        return lay.t
    x = F.interpolate(lay.t.permute(2, 0, 1)[None].float(), scale_factor=s, mode="bilinear", align_corners=False)
    return x[0].permute(1, 2, 0).half()


def shadow_canvas(w, h, pad=18, a=120, blur=9, dy=5, shape=None):
    im = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    if a:
        m = Image.new("L", im.size, 0)
        dm = ImageDraw.Draw(m)
        if shape is None:
            dm.rectangle([pad, pad + dy, pad + w - 1, pad + h - 1 + dy], fill=a)
        else:
            dm.polygon([(px + pad, py + pad + dy) for px, py in shape], fill=a)
        im.putalpha(m.filter(ImageFilter.GaussianBlur(blur)))
    return im


def plate(text, f, fg, bg, h, pad_x=26, w=None, track=0, align="l", slant=0, accent=None, acc_w=0, sh=120, dot=None):
    """Плашка с текстом по центру по высоте заглавных; slant — скос правого края; accent — полоска слева."""
    t_w = tw(f, text, track)
    dot_w = int(h * 0.42) + 10 if dot else 0
    w = w or int(t_w + 2 * pad_x + acc_w + slant + dot_w)
    shape = [(0, 0), (w, 0), (w - slant, h), (0, h)]
    P = 18
    im = shadow_canvas(w, h, P, sh, shape=shape)
    d = ImageDraw.Draw(im)
    d.polygon([(x + P, y + P) for x, y in shape], fill=bg)
    if accent:
        d.rectangle([P, P, P + acc_w - 1, P + h - 1], fill=accent)
    yb = P + (h + cap(f)) / 2
    if align == "l":
        x = P + acc_w + pad_x + dot_w
    elif align == "r":
        x = P + w - pad_x - slant - t_w
    else:
        x = P + (w - slant - t_w) / 2
    draw_t(d, x, yb, text, f, fg, track)
    return L(im, P), (int(x - P), int(t_w))


class Hooks:
    def __init__(self, a: dict):
        self.a = a
        v = int(os.environ.get("ES_YA_NEWS_V", a.get("variant", zlib.crc32(a["q"].encode("utf-8")))))
        rnd = random.Random(v)
        self.v = v
        self.sc = SCHEMES[v % len(SCHEMES)]
        self.head = PRE_HEAD[v % len(PRE_HEAD)] if v >= 0 else PRE_HEAD[0]
        self.sub = rnd.choice(PRE_SUB)
        self.role = rnd.choice(ROLE)
        self.rubric = rnd.choice(RUBRIC)
        self.tick_label = rnd.choice(TICK_LABEL)
        lines = rnd.sample(TICKER, 3)
        qq = a["q"].strip().rstrip("?")
        lines.insert(1, "Вопрос дня: " + qq[:1].lower() + qq[1:])
        self.lines = lines + [rnd.choice(TICK_END)]
        self.live_sub = rnd.choice(LIVE_SUB)
        self.band_label = rnd.choice(BAND_LABEL)
        self.ans_label = rnd.choice(ANS_LABEL)
        self.end_plate = rnd.choice(END_PLATE)
        self.speed = rnd.choice([140, 155, 170])
        self.clock = rnd.random() < 0.7
        self.music = MUSIC[rnd.randrange(len(MUSIC))]
        self.music_db = -23
        self.topic = a.get("topic") or " ".join(short_topic(a["q"]))
        self.theme = (a.get("theme") or "").upper()
        self._sfx_rnd = np.random.default_rng(v & 0xFFFF)
        self.g = None

    def plan_kw(self):
        return dict(scale=0.86, top=330)

    # ---------- сборка слоёв (один раз) ----------
    def _build(self):
        g, sc, boxes = {}, self.sc, []
        # LIVE (слева сверху) + подпись
        f = font("display-heavy", 38)
        g["live"], _ = plate("LIVE", f, WHT, RED, 56, pad_x=18, dot=True)
        g["live_xy"] = (150, 214)
        dot = Image.new("RGBA", (24, 24), (0, 0, 0, 0)); ImageDraw.Draw(dot).ellipse([2, 2, 21, 21], fill=WHT)
        g["dot"] = L(dot)
        dot2 = Image.new("RGBA", (24, 24), (0, 0, 0, 0)); ImageDraw.Draw(dot2).ellipse([2, 2, 21, 21], fill=BLK)
        g["dot_blk"] = L(dot2)
        g["live_dot_xy"] = (150 + 18 - 2, 214 + 16)
        fs = font("text-medium", 22)
        g["live_sub"], _ = plate(self.live_sub, fs, WHT, (0, 0, 0, 170), 36, pad_x=12, track=2, sh=0)
        g["live_sub_xy"] = (150, 276)
        boxes += [(150, 214, 150 + g["live"].iw, 270), (150, 276, 150 + g["live_sub"].iw, 312)]
        if self.clock:
            fc = font("display-bold", 32)
            g["clock"], _ = plate("09:41", fc, WHT, (0, 0, 0, 170), 50, pad_x=16, sh=0, accent=sc["acc"], acc_w=6)
            g["clock_xy"] = (930 - g["clock"].iw, 214)
            boxes.append((930 - g["clock"].iw, 214, 930, 264))
        # нижняя плашка: имя / подпись, тема, итоги
        def lower(top, bottom):
            ft = fit("display-heavy", top, 640, 52, 36)
            fb = fit("text-medium", bottom, 640, 32, 24)
            a_, _ = plate(top, ft, sc["lab"][1], sc["lab"][0], 84, pad_x=26, accent=sc["acc"], acc_w=12)
            b_, _ = plate(bottom, fb, sc["sub"][1], sc["sub"][0], 54, pad_x=26, accent=sc["acc"], acc_w=12)
            boxes.extend([(140, 1300, 140 + a_.iw, 1384), (140, 1384, 140 + b_.iw, 1438)])
            return a_, b_
        g["lt_name"] = lower("ЕГОР СВИРСКИЙ", self.role)
        g["lt_rub"] = lower(self.rubric[0], self.rubric[1])
        g["lt_end"] = lower(*self.end_plate)
        # бегущая строка: полоса во всю ширину (графика), ярлык и текст — в рамке 140–940
        band = Image.new("RGBA", (W, 70), (14, 14, 16, 235))
        ImageDraw.Draw(band).rectangle([0, 0, W, 3], fill=sc["acc"] if sc["acc"] != YEL else RED)
        g["band"] = L(band)
        fl = fit("display-heavy", self.tick_label, 200, 32, 24)
        g["tick_lab"], _ = plate(self.tick_label, fl, sc["tick"][1], sc["tick"][0], 70, pad_x=18, slant=16, sh=0)
        g["crawl_x0"], g["crawl_x1"] = 140 + g["tick_lab"].iw + 12, 940
        ft = font("display-medium", 34)
        items = self.lines
        gap = 64
        sw = int(sum(tw(ft, s) for s in items) + gap * len(items))
        im = Image.new("RGBA", (sw, 70), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        x, yb = 0, (70 + cap(ft)) / 2 + 2
        for s in items:
            draw_t(d, x, yb, s, ft, WHT)
            x += tw(ft, s)
            cx = x + gap / 2
            d.rectangle([cx - 6, 35 - 6 + 2, cx + 6, 35 + 6 + 2], fill=sc["acc"] if sc["acc"] != YEL else YEL)
            x += gap
        strip = L(im).t
        g["strip"] = torch.cat([strip, strip, strip[:, :W]], 1)
        g["strip_w"] = sw
        n = g["crawl_x1"] - g["crawl_x0"]
        fade = torch.ones(n, device=DEV)
        r = torch.linspace(0, 1, 28, device=DEV)
        fade[:28], fade[-28:] = r, r.flip(0)
        g["fade"] = fade.half()[None, :, None]
        boxes.append((140, 1462, 940, 1532))
        # верхняя плашка в частях «телефон на весь экран»: ярлык + рубрика / тема
        t1 = shadow_canvas(800, 54)
        d = ImageDraw.Draw(t1)
        d.rectangle([18, 18, 18 + 799, 18 + 53], fill=INK)
        fl = font("display-heavy", 32)
        g["bl_old"], _ = plate(self.band_label, fl, sc["lab"][1], sc["lab"][0], 54, pad_x=18, slant=14, sh=0, dot=True)
        g["bl_new"], _ = plate(self.ans_label, fl, sc["ans"][1], sc["ans"][0], 54, pad_x=18, slant=14, sh=0, dot=True)
        lab_w = max(g["bl_old"].iw, g["bl_new"].iw)
        if self.theme:
            fth = fit("display-bold", self.theme, 800 - lab_w - 40, 26, 20, track=1)
            if tw(fth, self.theme, 1) <= 800 - lab_w - 40:
                draw_t(d, 18 + 800 - 20 - tw(fth, self.theme, 1), 18 + (54 + cap(fth)) / 2, self.theme, fth, (220, 220, 224), 1)
        g["tier1"] = L(t1, 18)
        words = self.topic.upper().split()
        while True:
            s = " ".join(words)
            ftp = fit("display-heavy", s, 800 - 22 - 40, 42, 32)
            if tw(ftp, s) <= 800 - 62 or len(words) <= 2:
                break
            words = words[:-1]
            while len(words) > 2 and words[-1].lower() in PREP:
                words = words[:-1]
        self.topic_shown = s
        g["tier2"], _ = plate(s, ftp, BLK, WHT, 68, pad_x=20, w=800, accent=RED if sc["acc"] == YEL else sc["acc"], acc_w=10)
        boxes += [(140, 200, 940, 254), (140, 254, 940, 322)]
        fl_ = Image.new("RGBA", (800, 122), (255, 255, 255, 255))
        g["flash"] = L(fl_)
        # заставка
        self._build_pre(g, boxes)
        for b in boxes:
            v = check_box(W, H, b)
            assert not v, (b, v)
        self.g = g

    def _build_pre(self, g, boxes):
        sc = self.sc
        # красная полоса со скосом (во всю ширину — графика), под ней чёрная с подзаголовком
        def slab(h, color, sk=60, a=255):
            w = W + 260
            shape = [(sk, 0), (w, 0), (w - sk, h), (0, h)]
            im = shadow_canvas(w, h, 18, 140, blur=14, dy=8, shape=shape)
            ImageDraw.Draw(im).polygon([(x + 18, y + 18) for x, y in shape], fill=color + (a,))
            return L(im, 18)
        g["slab_r"] = slab(230, RED)
        g["slab_b"] = slab(84, INK)
        g["slab_y"] = slab(12, YEL, sk=6)
        fh = fit("display-heavy", self.head, 640, 168, 100)
        im = Image.new("RGBA", (int(tw(fh, self.head)) + 40, int(cap(fh)) + 40), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((20, 20 + cap(fh)), self.head, font=fh, fill=WHT, anchor="ls")
        g["head"] = L(im, 20)
        fsb = fit("display-bold", self.sub, 640, 50, 36)
        im = Image.new("RGBA", (int(tw(fsb, self.sub, 2)) + 4, 84), (0, 0, 0, 0))
        draw_t(ImageDraw.Draw(im), 2, (84 + cap(fsb)) / 2, self.sub, fsb, WHT, 2)
        g["sub"] = L(im)
        fr_ = font("text-medium", 28)
        txt = "ПРЯМОЙ ЭФИР"
        im = Image.new("RGBA", (int(tw(fr_, txt, 4)) + 44, 44), (0, 0, 0, 0))
        dd = ImageDraw.Draw(im)
        dd.ellipse([4, 12, 24, 32], fill=RED)
        draw_t(dd, 40, (44 + cap(fr_)) / 2, txt, fr_, WHT, 4)
        g["pre_live"] = L(im)
        sh = Image.new("RGBA", (220, 230), (0, 0, 0, 0))
        a = np.zeros((230, 220), np.float32)
        xx = np.arange(220)[None] - np.arange(230)[:, None] * 0.35 - 30
        a = np.exp(-((xx - 80) / 34) ** 2) * 0.32
        sh = np.zeros((230, 220, 4), np.uint8); sh[..., :3] = 255; sh[..., 3] = (a * 255).astype(np.uint8)
        g["shine"] = L(Image.fromarray(sh, "RGBA"))
        hx = (W - g["head"].iw) / 2
        sx = (W - g["sub"].iw) / 2
        lx = (W - g["pre_live"].iw) / 2
        g["pre_pos"] = dict(head=(hx, 875 - g["head"].ih / 2), sub=(sx, 990), live=(lx, 684))
        boxes += [(int(hx), int(875 - g["head"].ih / 2), int(hx + g["head"].iw), int(875 + g["head"].ih / 2)),
                  (int(sx), 990, int(sx + g["sub"].iw), 1074), (int(lx), 684, int(lx + g["pre_live"].iw), 728)]

    # ---------- вставка до основы ----------
    def pre_s(self, P):
        return 1.5

    def pre_frames(self, P):
        if self.g is None:
            self._build()
        g = self.g
        rd = core.Reader(0.0, 0.3)
        src = rd.at(0.0).half()
        rd.close()
        bl = core.blur(src)
        yy = torch.arange(H, device=DEV).float()[:, None]
        xx = torch.arange(W, device=DEV).float()[None]
        glow = (torch.exp(-((yy - 900) / 420) ** 2) * 0.35).half()[..., None]
        red = torch.tensor(RED, device=DEV, dtype=torch.half)
        rs = random.Random(self.v)
        n = int(round(self.pre_s(P) * FPS))
        for f in range(n):
            u = f / FPS
            out = core.ease((u - 1.1) / 0.4)
            b = 1 - out
            fr = (src * (1 - b) + bl * b) * (0.38 + 0.62 * out)
            if b > 0:
                lines = ((((xx + yy * 0.6 + f * 5) % 56) < 3).half() * 0.06 * b)[..., None]
                fr = fr * (1 - lines) + 255 * lines
                fr = fr * (1 - glow * b) + red * glow * b
            gx = -1500 * (max(0.0, (u - 1.12) / 0.3) ** 2)
            jx = jy = 0
            if 5 <= f <= 10:
                amp = 14 * (1 - (f - 5) / 6)
                jx, jy = rs.uniform(-amp, amp), rs.uniform(-amp, amp)
            ox, oy = gx + jx, jy
            # полосы
            ky = 1 - (1 - min(1, max(0.0, (u - 0.04) / 0.2))) ** 3
            put(fr, g["slab_y"], -130 + 1500 * (1 - ky) + ox, 744 + oy)
            kr = 1 - (1 - min(1, max(0.0, u / 0.2))) ** 3
            put(fr, g["slab_r"], -130 - 1500 * (1 - kr) + ox, 760 + oy)
            kb = 1 - (1 - min(1, max(0.0, (u - 0.1) / 0.2))) ** 3
            put(fr, g["slab_b"], -130 + 1500 * (1 - kb) + ox, 990 + oy)
            if 0.5 <= u <= 1.0:
                put(fr, g["shine"], -220 + 1500 * (u - 0.5) / 0.5 + ox, 760 + oy, y0=760 + oy, y1=990 + oy)
            # заголовок: удар с увеличением
            p = (u - 0.14) / 0.2
            if p > 0:
                p = min(1.0, p)
                c1, c3 = 1.70158, 2.70158
                eb = 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2
                s = 1.22 - 0.22 * eb
                t = scaled(g["head"], s)
                hx, hy = g["pre_pos"]["head"]
                cx, cy = hx + g["head"].iw / 2, hy + g["head"].ih / 2
                L_ = g["head"]
                put(fr, L_, cx - (t.shape[1] / 2 - L_.pad) + ox, cy - (t.shape[0] / 2 - L_.pad) + oy, k=min(1, p * 3), t=t)
            put(fr, g["sub"], g["pre_pos"]["sub"][0] + 1500 * (1 - kb) + ox, g["pre_pos"]["sub"][1] + oy)
            kl = core.ease((u - 0.32) / 0.18)
            put(fr, g["pre_live"], g["pre_pos"]["live"][0] + ox, g["pre_pos"]["live"][1] + 16 * (1 - kl) + oy,
                k=kl * (0.75 + 0.25 * math.cos(u * 9)))
            if 5 <= f <= 7:
                fr = fr + 70 * (1 - (f - 5) / 3)
            yield fr.clamp(0, 255)

    # ---------- поверх основы ----------
    @staticmethod
    def _win(t, a, b, din=0.25, dout=0.2):
        return min(core.ease((t - a) / din), core.ease((b - t) / dout))

    def _phone_top(self, t, P):
        class St(dict):
            def __missing__(self, k):
                return [None]
        s = core.frame_spec(t, P, St())
        return s.get("top", H)

    def overlay(self, t, fr, P):
        if self.g is None:
            self._build()
        g = self.g
        end = P.t_end + 1
        pulse = 0.35 + 0.65 * (0.5 + 0.5 * math.cos(2 * math.pi * t / 1.1))
        # LIVE + часы
        k = max(self._win(t, 0.05, 11.75), self._win(t, 14.95, 20.65), self._win(t, P.t_out + 0.15, end))
        if k > 0:
            dx = -24 * (1 - k)
            x, y = g["live_xy"]
            put(fr, g["live"], x + dx, y, k)
            put(fr, g["dot"], g["live_dot_xy"][0] + dx, g["live_dot_xy"][1], k * pulse)
            put(fr, g["live_sub"], g["live_sub_xy"][0] + dx, g["live_sub_xy"][1], k)
            if self.clock:
                put(fr, g["clock"], g["clock_xy"][0] - dx, g["clock_xy"][1], k)
        # нижние плашки (шторка слева)
        for key, a, b in (("lt_name", 2.95, 6.75), ("lt_rub", 6.85, 10.95), ("lt_end", P.t_out + 0.45, end)):
            if a - 0.01 <= t <= b:
                top_, bot_ = g[key]
                r1 = min(core.ease((t - a) / 0.3), core.ease((b - t) / 0.2))
                r2 = min(core.ease((t - a - 0.08) / 0.3), core.ease((b - t) / 0.16))
                put(fr, top_, 140, 1300, x1=140 + 12 + (top_.iw + 18 - 12) * r1, x0=140 if r1 > 0 else W)
                put(fr, bot_, 140, 1384, x1=140 + 12 + (bot_.iw + 18 - 12) * r2, x0=140 if r2 > 0 else W)
        # бегущая строка: внизу (Егор) или над телефоном (Егор сверху + телефон снизу)
        kb = max(self._win(t, 2.8, 11.7), self._win(t, P.t_out + 0.2, end))
        ks = self._win(t, 15.2, 20.6, din=0.2, dout=0.15)
        if kb > 0:
            self._ticker(fr, t, 1462 + 70 * (1 - kb), kb)
        elif ks > 0:
            self._ticker(fr, t, self._phone_top(t, P) - 76 + 20 * (1 - ks), ks)
        # верхняя плашка в частях «телефон на весь экран»
        for a, b in ((11.85, 14.9), (20.85, P.t_out + 0.12)):
            if a <= t <= b:
                r1 = min(core.ease((t - a) / 0.28), core.ease((b - t) / 0.18))
                r2 = min(core.ease((t - a - 0.08) / 0.28), core.ease((b - t) / 0.14))
                xa = 140 + 800 * r1
                put(fr, g["tier1"], 140, 200, x1=xa)
                ta = P.t_ans + 0.1
                q = core.ease((t - ta) / 0.22)
                if q <= 0:
                    put(fr, g["bl_old"], 140, 200, x1=xa)
                elif q >= 1:
                    put(fr, g["bl_new"], 140, 200, x1=xa)
                else:
                    put(fr, g["bl_old"], 140, 200 - 54 * q, x1=xa, y0=200, y1=254)
                    put(fr, g["bl_new"], 140, 254 - 54 * q, x1=xa, y0=200, y1=254)
                dfg = (self.sc["ans"] if q >= 1 else self.sc["lab"])[1]
                if q <= 0 or q >= 1:
                    put(fr, g["dot_blk"] if dfg == BLK else g["dot"], 140 + 18 - 3, 200 + 15, pulse * r1, x1=xa)
                put(fr, g["tier2"], 140, 254, x1=140 + 800 * r2)
                if ta <= t <= ta + 0.25:
                    put(fr, g["flash"], 140, 200, 0.55 * (1 - (t - ta) / 0.25), x1=xa)
        return fr

    def _ticker(self, fr, t, y, k):
        g = self.g
        put(fr, g["band"], 0, y, k * 0.95)
        x0, x1 = g["crawl_x0"], g["crawl_x1"]
        off = int(self.speed * t) % g["strip_w"]
        s = g["strip"][:, off:off + (x1 - x0)] * g["fade"]
        yi = int(round(y))
        Y0, Y1 = max(0, yi), min(H, yi + 70)
        if Y1 > Y0:
            ss = s[Y0 - yi:Y1 - yi] * k
            fr[Y0:Y1, x0:x1] = fr[Y0:Y1, x0:x1] * (1 - ss[..., 3:]) + ss[..., :3]
        put(fr, g["tick_lab"], 140, y, k)

    # ---------- звук ----------
    def extra_sfx(self, P):
        r = self._sfx_rnd
        o = P.off
        ev = [(0.0, core.sfx("whoosh", r) * 0.9), (0.17, core.sfx("boom", r) * 0.8), (0.0, _news_sting()),
              (1.15, core.sfx("whoosh", r) * 0.9), (o + 0.05, core.sfx("tick", r) * 0.8), (o + 2.8, core.sfx("tick", r) * 0.6),
              (o + 2.95, core.sfx("whoosh", r) * 0.45), (o + 6.85, core.sfx("whoosh", r) * 0.45),
              (o + 11.85, core.sfx("pop", r) * 0.5), (o + 20.85, core.sfx("pop", r) * 0.5),
              (o + P.t_ans + 0.1, _flip_sting()), (o + P.t_out + 0.45, core.sfx("whoosh", r) * 0.45)]
        return ev


def _tone(freqs, dur, decay, gain, harm=9):
    t = np.arange(int(dur * SR)) / SR
    x = np.zeros_like(t)
    for f in freqs:
        for k in range(1, harm + 1):
            if f * k > 11000:
                break
            x += np.sin(2 * np.pi * f * k * t + k * 0.7) / k
    env = np.minimum(1, t / 0.004) * np.exp(-t * decay)
    return x * env / max(1, len(freqs)) * gain


def _news_sting():
    """Новостной «та-да-ДАМ»: два коротких удара сверху и аккорд ре минор на ударе заставки."""
    n = int(1.9 * SR)
    x = np.zeros(n)
    for t0, fr, dur, dec, g in ((0.0, [587.3, 880.0], 0.14, 26, 0.32), (0.085, [587.3, 880.0], 0.14, 26, 0.32),
                                (0.17, [146.8, 220.0, 293.7, 349.2, 440.0], 1.7, 2.6, 0.55)):
        y = _tone(fr, dur, dec, g)
        i = int(t0 * SR)
        x[i:i + len(y)] += y[:n - i]
    t = np.arange(n) / SR
    x += np.sin(2 * np.pi * 73.4 * t) * np.exp(-np.maximum(0, t - 0.17) * 3) * (t > 0.17) * 0.25
    return np.stack([x, x], 1).astype(np.float32)


def _flip_sting():
    n = int(0.5 * SR)
    x = np.zeros(n)
    for t0, fr in ((0.0, [880.0, 1318.5]), (0.07, [1174.7, 1760.0])):
        y = _tone(fr, 0.35, 14, 0.22)
        i = int(t0 * SR)
        x[i:i + len(y)] += y[:n - i]
    return np.stack([x, x], 1).astype(np.float32)
