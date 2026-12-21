"""Яндекс «ES YA», концепция 43 «Домашнее задание» (es_ya_core.py … --concept homework).

После «Поздравляю, теперь вы умеете пользоваться ИИ» (вставка после основы, 5.6 с): на застывший кадр Егора снизу
выезжает тетрадный лист (клетка, красные поля), пишется «Домашнее задание» + красное подчёркивание, «Тема: <вопрос>»,
«попробуйте сегодня:» и по очереди въезжают три карточки-задания (номер, задание, пример запроса, пустой чекбокс,
маркер-выделение), в конце — красный штамп «ya.ru». Задания выводятся из ТИПА вопроса (личный вопрос / переформулировать /
следующий шаг) — без фактов, только что спросить в строке поиска.

Переменные ролика (v): тема → набор заданий (из вопроса), формулировка шапки (3), цвет чернил (3), цвет карточек (2),
наклоны карточек/штампа (seed), музыка (3).
"""
from __future__ import annotations

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter

import es_ya_core as core
from es_ya_c_notes import (MUSIC_DIR, RED, YEL, W, H, FPS, DEV, Spr, put, font, ease, ease_back, pick_var, stroke, hand, bez,
                           squeak, slap, rot)

POST = 5.6
NAVY = [(31, 42, 72), (20, 20, 22), (24, 52, 120)]
HEADS = [("Домашнее", "задание"), ("Домашка", "на сегодня"), ("Домашнее", "задание")]
SUBS = ["попробуйте сегодня:", "попробуйте сегодня:", "задание на вечер:"]
MUSIC = ["warm_acoustic_232912", "lofi_568164", "funk_527077"]

# задание 1 (свой вопрос) и 3 (следующий шаг) — по теме вопроса; без фактов, только что спросить
THEME = {
    "Планы и привычки": (("Спросите про свою неделю", "добавьте свои дела и дни"), "«как не бросить план к середине недели?»"),
    "Работа и письма": (("Спросите про своё письмо", "добавьте, кому и о чём пишете"), "«сделай текст короче и теплее»"),
    "Ужин из того, что есть": (("Спросите про свой холодильник", "перечислите, что есть дома"), "«а что из этого на завтрак?»"),
    "Новый год": (("Спросите про свой праздник", "кто придёт и сколько времени"), "«а если гости через час?»"),
    "Дети и учёба": (("Спросите про своего ребёнка", "добавьте возраст и что не получается"), "«объясни это как игру»"),
    "Дом и уборка": (("Спросите про свою квартиру", "что именно хочется отмыть"), "«составь план уборки на 15 минут»"),
}
GENERIC = (("Задайте свой вопрос", "своими словами, как другу"), "«а что сделать первым делом?»")


def kind_task(q: str):
    ql = q.lower()
    if ql.startswith(("почему", "объясни", "что такое", "что значит", "откуда")):
        return ("Попросите проще", "«объясни, как пятилетнему»")
    if ql.startswith(("придумай", "напиши")):
        return ("Попросите другой вариант", "«а теперь смешнее»")
    if ql.startswith(("что ", "чем ", "какие ", "какую ", "какой ", "куда ")):
        return ("Попросите ещё идей", "«дай ещё три варианта»")
    return ("Попросите короче", "«сделай из этого список на завтра»")


def tasks(a: dict):
    (t1, s1), q3 = THEME.get(a.get("theme", ""), GENERIC)
    t2, q2 = kind_task(a["q"])
    return [(t1, s1), (t2, q2), ("Задайте следующий вопрос", q3)]


def wrap(text, fnt, maxw):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        nx = (cur + " " + w_).strip()
        if fnt.getlength(nx) <= maxw or not cur:
            cur = nx
        else:
            lines.append(cur)
            cur = w_
    return lines + [cur]


def page_img() -> Image.Image:
    img = Image.new("RGB", (W, H), (250, 249, 244))
    d = ImageDraw.Draw(img)
    for x in range(-12, W, 48):
        d.line([(x, 0), (x, H)], fill=(196, 217, 236), width=2)
    for y in range(20, H, 48):
        d.line([(0, y), (W, y)], fill=(196, 217, 236), width=2)
    d.line([(964, 0), (964, H)], fill=(232, 96, 90), width=4)
    return img


def card_img(i: int, title: str, sub: str, fill, ink, hl, rnd) -> Image.Image:
    cw, pad = 800, 40
    ft, fs = font("text-bold", 44), font("text-regular", 36)
    tl = wrap(title, ft, 520)
    sl = wrap(sub, fs, 520)
    ch = max(200, 52 + 56 * len(tl) + 46 * len(sl) + 40)
    img = Image.new("RGBA", (cw + 2 * pad, ch + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("L", img.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle([pad + 4, pad + 12, pad + cw + 4, pad + ch + 12], 26, fill=120)
    img.putalpha(sh.filter(ImageFilter.GaussianBlur(12)))
    img = Image.composite(Image.new("RGBA", img.size, (0, 0, 0, 255)), Image.new("RGBA", img.size, (0, 0, 0, 0)), img.split()[3])
    c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)
    d.rounded_rectangle([0, 0, cw - 1, ch - 1], 26, fill=fill + (255,))
    d.ellipse([30, ch / 2 - 42, 114, ch / 2 + 42], fill=RED + (255,))
    fn = font("display-bold", 58)
    d.text((72 - fn.getlength(str(i + 1)) / 2, ch / 2 - 37), str(i + 1), font=fn, fill=(255, 255, 255))
    y = (ch - (56 * len(tl) + 46 * len(sl) + 8)) / 2
    for k, l in enumerate(tl):  # маркер-выделение под заданием
        lw = ft.getlength(l)
        d.rounded_rectangle([140, y + 14 + 56 * k, 150 + lw, y + 52 + 56 * k], 8, fill=hl + (150,))
    for k, l in enumerate(tl):
        d.text((146, y + 56 * k), l, font=ft, fill=ink)
    y += 56 * len(tl) + 8
    for k, l in enumerate(sl):
        d.text((146, y + 46 * k), l, font=fs, fill=(92, 94, 102))
    d.rounded_rectangle([cw - 92, ch / 2 - 28, cw - 36, ch / 2 + 28], 10, outline=(120, 122, 130), width=5)
    img.alpha_composite(c, (pad, pad))
    return img


class Hooks:
    music_db = -22

    def __init__(self, a: dict, v=None):
        self.a = a
        self.v = pick_var(a, v)
        v = self.v
        self.rnd = np.random.default_rng(v + 3)
        self.ink = NAVY[v % 3]
        self.head = HEADS[v % 3]
        self.sub = SUBS[(v // 3) % 3]
        self.card_fill = [(255, 255, 255), (255, 246, 214)][(v // 9) % 2]
        self.music = MUSIC_DIR / f"{MUSIC[v % 3]}.mp3"
        self.last = None
        self._built = False

    def post_s(self, P):
        return POST

    def overlay(self, t, fr, P):
        if t >= P.t_end - 1.5 / FPS:
            self.last = fr.clone()
        return fr

    def _build(self):
        r = self.rnd
        self.page = torch.from_numpy(np.asarray(page_img())).to(DEV).half()
        fh = font("display-heavy", 112)
        img = Image.new("RGBA", (820, 270), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for k, l in enumerate(self.head):
            d.text((0, k * 124), l, font=fh, fill=self.ink)
        sm = np.tile((np.clip(np.arange(820) / 700, 0, 1) * 0.5)[None], (270, 1))
        sm[124:] += 0.5
        self.s_head = Spr(img, 150, 215, sm)
        w2 = font("display-heavy", 112).getlength(self.head[1])
        self.s_ul = stroke([hand(bez((150, 488), (150 + w2 + 20, 478), 0.04), r, 2.5)], 11, RED, shadow=False)
        q = self.a["q"].rstrip("?.!")
        fq = font("text-regular", 38)
        ql = wrap("Тема: " + q[0].lower() + q[1:], fq, 760)[:2]
        img = Image.new("RGBA", (800, 52 * len(ql) + 10), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for k, l in enumerate(ql):
            d.text((0, k * 52), l, font=fq, fill=(110, 112, 120))
        self.s_topic = Spr(img, 152, 525)
        fs = font("display-bold", 60)
        img = Image.new("RGBA", (800, 80), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((0, 0), self.sub, font=fs, fill=RED)
        self.s_sub = Spr(img, 150, 530 + 52 * len(ql) + 22, np.tile((np.arange(800) / max(1, fs.getlength(self.sub)))[None], (80, 1)))
        y = self.s_sub.y + 100
        self.cards = []
        for i, (tt, ss) in enumerate(tasks(self.a)):
            ci = card_img(i, tt, ss, self.card_fill, self.ink, YEL, r)
            deg = float(r.uniform(-1.6, 1.6))
            ci, _ = rot(ci, None, deg)
            s = Spr(ci, 540 - ci.width / 2, y - 40)
            self.cards.append(s)
            y += ci.height - 80 + 26
        assert y < 1560, y
        st = Image.new("RGBA", (380, 170), (0, 0, 0, 0))
        d = ImageDraw.Draw(st)
        d.rounded_rectangle([8, 8, 372, 162], 30, outline=RED + (235,), width=9)
        f = font("display-heavy", 92)
        d.text(((380 - f.getlength("ya.ru")) / 2, 22), "ya.ru", font=f, fill=RED + (235,))
        a_ = np.asarray(st).astype(np.float32)
        a_[..., 3] *= (0.75 + 0.25 * r.random(a_.shape[:2]))  # «краска» штампа неровная
        st = Image.fromarray(a_.astype(np.uint8), "RGBA").rotate(-11, expand=True, resample=Image.BICUBIC)
        self.s_stamp = Spr(st, 905 - st.width, min(1530, y + 10) - st.height)
        self._built = True

    # тайминги вставки (сек от начала вставки)
    T_PAGE, T_HEAD, T_UL, T_TOPIC, T_SUB, T_CARDS, T_STAMP = 0.0, 0.42, 1.0, 1.05, 1.25, (1.65, 2.15, 2.65), 3.45

    def post_frames(self, P):
        if not self._built:
            self._build()
        base = self.last if self.last is not None else torch.zeros(H, W, 3, device=DEV, dtype=torch.half)
        bl = core.blur(base.clamp(0, 255).byte()) * 0.55
        n = int(round(POST * FPS))
        for f in range(n):
            t = f / FPS
            k = ease(t / 0.45)
            bg = base * (1 - k) + bl * k
            fr = bg.clone()
            top = int(round(H * (1 - k)))
            zoom = 1.0 + 0.025 * max(0.0, t - 3.4) / 2.2
            if top < H:
                pg = self.page
                fr[top:] = pg[:H - top]
                if top > 0:  # тень у кромки листа
                    sh = torch.linspace(0.55, 1, min(40, top), device=DEV, dtype=torch.half)[:, None, None]
                    fr[top - sh.shape[0]:top] *= sh
            sheet = torch.zeros_like(fr)
            sheet[:] = 0
            layer = fr
            put(layer, self.s_head, (t - self.T_HEAD) / 0.55, dy=top, soft=0.06)
            put(layer, self.s_ul, ease((t - self.T_UL) / 0.3), dy=top)
            put(layer, self.s_topic, 1.0, alpha=min(1.0, max(0.0, (t - self.T_TOPIC) / 0.3)), dy=top)
            put(layer, self.s_sub, (t - self.T_SUB) / 0.4, dy=top)
            for i, s in enumerate(self.cards):
                kk = (t - self.T_CARDS[i]) / 0.42
                if kk > 0:
                    put(layer, s, 1.0, alpha=min(1.0, kk * 3), dx=(1 - ease_back(kk, 1.3)) * 900, dy=top)
            ks = (t - self.T_STAMP) / 0.14
            if ks > 0:
                put(layer, self.s_stamp, 1.0, alpha=min(1.0, ks * 2), scale=1.6 - 0.6 * min(1.0, ks), dy=top)
            if zoom > 1.0005:
                hh, ww = int(H / zoom) // 2 * 2, int(W / zoom) // 2 * 2
                y0, x0 = (H - hh) // 2, (W - ww) // 2
                layer = torch.nn.functional.interpolate(layer[y0:y0 + hh, x0:x0 + ww].permute(2, 0, 1)[None].float(), size=(H, W),
                                                        mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
            yield layer

    def extra_sfx(self, P):
        rnd = np.random.default_rng(self.v)
        t0 = P.off + P.t_end
        out = [(t0, "whoosh"), (t0 + self.T_HEAD, squeak(0.55, rnd)), (t0 + self.T_UL, squeak(0.3, rnd)),
               (t0 + self.T_SUB, squeak(0.4, rnd))]
        for tc in self.T_CARDS:
            out += [(t0 + tc, "whoosh"), (t0 + tc + 0.3, slap(rnd, 0.35))]
        out += [(t0 + self.T_STAMP + 0.12, slap(rnd, 0.9)), (t0 + self.T_STAMP + 0.12, "tap"), (t0 + self.T_STAMP + 0.3, "ding")]
        return out
