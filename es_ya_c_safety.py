"""ES YA #8 «Инструктаж безопасности в самолёте»: табло салона загорается под «динь-дон» → карточка безопасности: 1 «Если над вами
нависла проблема…» (туча «ГОСТИ ЧЕРЕЗ ЧАС» опускается с потолка, как маска), 2 «Сохраняйте спокойствие и откройте ya.ru» (с потолка
выпадает телефон) → спокойные текстовые объявления салона по шагам → «Ответ расположен под строкой поиска» (указатели, как на выходы)
→ табло гаснет: «Можно отстегнуть ремни» → итоговая карточка. Звук: сигналы салона, ровный гул, тихая музыка.
Переменные: «чрезвычайная ситуация» (из вопроса), цвет карточки, тексты объявлений, музыка.
  python es_ya_core.py output/_work/es_ya/tests/ans_safety.json 0 output/_work/es_ya/tests/08_safety.mp4 --concept safety
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

import es_ya_kit68 as K
from es_ya_core import FPS, H, W
from es_ya_kit68 import RED, YEL, BLK, WHT, SS, Tex, blit, e_back, e_io, e_out, font, put_text, scr2frame, shadowed, text_img, win

INK = (26, 28, 32)
CARD = (250, 248, 242)
NAVY = (18, 22, 30)
EMERG = {  # вопрос → «чрезвычайная ситуация» в туче (переменная)
    "Как быстро навести порядок в квартире перед приходом гостей": "ГОСТИ\nЧЕРЕЗ ЧАС",
    "Что подарить маме на Новый год, если она говорит, что ей ничего не нужно": "НЕТ\nПОДАРКА",
    "Что делать, если запотевают стёкла в машине": "ЗАПОТЕЛИ\nСТЁКЛА",
}


def figure(d, k, x, y, s, reach=False):
    """Сидящий человечек в кресле (вид сбоку), линия INK."""
    lw = int(0.06 * s * k)
    X = lambda v: (x + v * s) * k
    Y = lambda v: (y + v * s) * k
    d.rounded_rectangle((X(0.05), Y(0.15), X(0.22), Y(0.95)), radius=0.06 * s * k, fill=(200, 205, 214))      # спинка
    d.rounded_rectangle((X(0.05), Y(0.72), X(0.72), Y(0.9)), radius=0.05 * s * k, fill=(200, 205, 214))       # сиденье
    d.ellipse((X(0.28), Y(0.0), X(0.5), Y(0.22)), fill=INK)                                                   # голова
    d.line([(X(0.36), Y(0.25)), (X(0.32), Y(0.68))], fill=INK, width=lw)                                      # корпус
    d.line([(X(0.32), Y(0.68)), (X(0.66), Y(0.68)), (X(0.68), Y(1.0))], fill=INK, width=lw, joint="curve")     # ноги
    if reach:
        d.line([(X(0.35), Y(0.33)), (X(0.52), Y(0.12)), (X(0.6), Y(-0.06))], fill=INK, width=lw, joint="curve")
    else:
        d.line([(X(0.35), Y(0.33)), (X(0.5), Y(0.5)), (X(0.62), Y(0.56))], fill=INK, width=lw, joint="curve")
    d.line([(X(0.24), Y(0.62)), (X(0.46), Y(0.66))], fill=RED, width=int(lw * 0.8))                           # ремень


def cloud(label: str, w: int = 380, h: int = 230) -> Image.Image:
    ss = SS(w, h)
    with ss as (im, d, k):
        for cx, cy, r in [(0.25, 0.6, 0.22), (0.45, 0.42, 0.3), (0.7, 0.5, 0.25), (0.55, 0.68, 0.24), (0.32, 0.7, 0.2)]:
            d.ellipse(((cx - r * 0.75) * w * k, (cy - r) * h * k, (cx + r * 0.75) * w * k, (cy + r) * h * k), fill=(70, 74, 84))
        d.text((w * 0.48 * k, h * 0.58 * k), label, font=font("heavy", int(40 * k)), fill=WHT, anchor="mm", align="center", spacing=0)
    return ss.out


def phone_ic(s: int = 120) -> Image.Image:
    ss = SS(s, int(s * 1.7))
    with ss as (im, d, k):
        S = s * k
        d.rounded_rectangle((0.05 * S, 0.02 * S, 0.95 * S, 1.66 * S), radius=0.16 * S, fill=INK)
        d.rounded_rectangle((0.13 * S, 0.14 * S, 0.87 * S, 1.54 * S), radius=0.08 * S, fill=(40, 40, 46))
        d.ellipse((0.28 * S, 0.45 * S, 0.72 * S, 0.89 * S), fill=RED)
        d.text((0.5 * S, 0.68 * S), "Я", font=font("heavy", int(0.34 * s * k)), fill=WHT, anchor="mm")
        d.text((0.5 * S, 1.12 * S), "ya.ru", font=font("bold", int(0.2 * s * k)), fill=WHT, anchor="mm")
    return ss.out


def speaker(s: int = 56, col=YEL) -> Image.Image:
    ss = SS(s, s)
    with ss as (im, d, k):
        S = s * k
        d.polygon([(0.08 * S, 0.36 * S), (0.3 * S, 0.36 * S), (0.55 * S, 0.12 * S), (0.55 * S, 0.88 * S), (0.3 * S, 0.64 * S), (0.08 * S, 0.64 * S)], fill=col)
        for r in (0.18, 0.32):
            d.arc((0.55 * S - r * S, 0.5 * S - r * S, 0.55 * S + r * S, 0.5 * S + r * S), -50, 50, fill=col, width=int(0.07 * S))
    return ss.out


def announce(text: str, w: int = 800, sub: str = "Объявление на борту") -> Tex:
    """Спокойная карточка объявления салона: тёмная, белый текст, жёлтый динамик."""
    f = font("bold", 50)
    while K.tsize(text, f, 4)[0] > w - 150:
        f = font("bold", f.size - 2)
    th = K.tsize(text, f, 4)[1]
    h = max(130, th + 84)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), 28, fill=(*NAVY, 236))
    im.alpha_composite(speaker(58), (30, 26))
    put_text(im, (110, 34), sub.upper(), font("tmed", 24), (180, 186, 198), anchor="lm")
    put_text(im, (110, 56 + (h - 56) // 2 - 4), text, f, WHT, anchor="lm", spacing=4)
    return Tex(shadowed(im, r=14, off=(0, 8), op=0.4, pad=24))


def sign(lit: bool, s: int = 150) -> Image.Image:
    """Табло над креслом: значок человека с ремнём + телефон; горит/погашено."""
    w, h = int(s * 2.3), s
    ss = SS(w, h)
    with ss as (im, d, k):
        d.rounded_rectangle((0, 0, w * k, h * k), radius=24 * k, fill=(46, 50, 58), outline=(90, 94, 104), width=4 * k)
        col = (255, 214, 90) if lit else (88, 90, 96)
        for i in range(2):
            cx = (w * (0.27 + 0.46 * i)) * k
            d.rounded_rectangle((cx - 0.38 * s * k, 0.14 * s * k, cx + 0.38 * s * k, 0.86 * s * k), radius=16 * k,
                                fill=(70, 60, 30) if lit else (54, 56, 62))
            if i == 0:
                d.ellipse((cx - 0.08 * s * k, 0.2 * s * k, cx + 0.08 * s * k, 0.36 * s * k), fill=col)
                d.line([(cx, 0.38 * s * k), (cx, 0.62 * s * k)], fill=col, width=int(0.07 * s * k))
                d.line([(cx - 0.18 * s * k, 0.5 * s * k), (cx + 0.18 * s * k, 0.5 * s * k)], fill=col, width=int(0.05 * s * k))
                d.line([(cx, 0.62 * s * k), (cx - 0.1 * s * k, 0.8 * s * k)], fill=col, width=int(0.06 * s * k))
                d.line([(cx, 0.62 * s * k), (cx + 0.1 * s * k, 0.8 * s * k)], fill=col, width=int(0.06 * s * k))
            else:
                d.rounded_rectangle((cx - 0.14 * s * k, 0.22 * s * k, cx + 0.14 * s * k, 0.78 * s * k), radius=8 * k, outline=col, width=int(0.05 * s * k))
                d.text((cx, 0.5 * s * k), "Я", font=font("heavy", int(0.22 * s * k)), fill=col, anchor="mm")
    out = ss.out
    return shadowed(out, r=24, off=(0, 0), op=0.0, pad=30) if not lit else _glow(out)


def _glow(im: Image.Image) -> Image.Image:
    from PIL import ImageFilter
    pad = 30
    g = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    a = im.getchannel("A").point(lambda v: int(v * 0.5))
    halo = Image.new("RGBA", g.size, (255, 200, 80, 0))
    m = Image.new("L", g.size, 0); m.paste(a, (pad, pad)); m = m.filter(ImageFilter.GaussianBlur(18))
    halo.putalpha(m)
    g.alpha_composite(halo); g.alpha_composite(im, (pad, pad))
    return g


class Hooks:
    music = K.MUSIC / "lofi_573883.mp3"
    music_db = -27

    def __init__(self, a: dict):
        self.a = a
        self.emerg = EMERG.get(a["q"], "ПРОБЛЕМА")
        self.ready = False

    def _panel(self, n: str, title: str, w: int = 760, h: int = 600) -> Image.Image:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 26, fill=(*CARD, 255), outline=(210, 205, 190), width=3)
        d.rounded_rectangle((0, 0, w - 1, 128), 26, fill=YEL); d.rectangle((0, 100, w - 1, 128), fill=YEL)
        d.ellipse((24, 22, 108, 106), fill=INK)
        put_text(im, (66, 66), n, font("heavy", 56), YEL, anchor="mm")
        f = font("heavy", 44)
        while K.tsize(title, f, 0)[0] > w - 160:
            f = font("heavy", f.size - 2)
        put_text(im, (130, 66), title, f, INK, anchor="lm", spacing=0)
        d.line((40, 190, w - 40, 190), fill=(150, 150, 150), width=6)   # «потолок»
        return im

    def _build(self, P):
        if self.ready:
            return
        self.ready = True
        # панель 1: туча на «тросах» опускается к человечку
        p1 = self._panel("1", "Если над вами нависла\nпроблема…")
        s1 = SS(760, 600)
        with s1 as (im, d, k):
            figure(d, k, 250, 330, 250)
        p1.alpha_composite(s1.out)
        self.t_p1 = Tex(shadowed(p1, r=16, off=(0, 10), op=0.45, pad=24))
        self.t_cloud = Tex(cloud(self.emerg))
        # панель 2: телефон выпадает, человек тянется
        p2 = self._panel("2", "Сохраняйте спокойствие\nи откройте ya.ru")
        s2 = SS(760, 600)
        with s2 as (im, d, k):
            figure(d, k, 230, 330, 250, reach=True)
        p2.alpha_composite(s2.out)
        self.t_p2 = Tex(shadowed(p2, r=16, off=(0, 10), op=0.45, pad=24))
        self.t_phone = Tex(phone_ic(96))
        cord = SS(40, 400)
        with cord as (im, d, k):
            pts = [(20 * k + 12 * k * np.sin(j * 0.9), j * 4 * k) for j in range(100)]
            d.line(pts, fill=(120, 120, 128), width=4 * k)
        self.t_cord = Tex(cord.out)
        # объявления
        self.t_an0 = announce("Говорит ваш инструктор", w=640, sub="Командир корабля")
        self.t_an = {
            "open": announce("Откройте ya.ru"),
            "type": announce("Наберите вопрос.\nБез резких движений"),
            "find": announce("Нажмите «Найти»"),
            "auto": announce("Ответ появится\nавтоматически"),
            "ans": announce("Ответ расположен\nпод строкой поиска"),
        }
        side = Image.new("RGBA", (236, 230), (0, 0, 0, 0))
        ImageDraw.Draw(side).rounded_rectangle((0, 0, 235, 229), 26, fill=(*NAVY, 236))
        side.alpha_composite(speaker(64), (86, 18))
        put_text(side, (118, 150), "Пишем\nвопрос\nспокойно", font("bold", 36), WHT, anchor="mm", align="center", spacing=2)
        self.t_side = Tex(shadowed(side, r=10, off=(0, 5), op=0.4, pad=20))
        arr = SS(90, 120)
        with arr as (im, d, k):
            d.polygon([(30 * k, 0), (60 * k, 0), (60 * k, 70 * k), (88 * k, 70 * k), (45 * k, 118 * k), (2 * k, 70 * k), (30 * k, 70 * k)], fill=RED)
        self.t_arrow = Tex(arr.out)
        self.t_sign_on, self.t_sign_off = Tex(sign(True)), Tex(sign(False))
        self.t_belt = Tex(text_img("Можно отстегнуть ремни.\nКурс окончен", font("heavy", 60), WHT, spacing=4, shadow=0.6))
        # заставка
        self.t_navy = K.full_tex(NAVY)
        self.t_title = Tex(text_img("ИНСТРУКТАЖ\nПО БЕЗОПАСНОСТИ", font("heavy", 92), WHT, spacing=0, shadow=0.5))
        self.t_flight = Tex(text_img("Рейс: курс по ИИ", font("bold", 50), YEL))
        # итоговая карточка
        self.t_card = Tex(self._final())
        self.t_bg = K.full_tex((230, 226, 214))

    def _final(self) -> Image.Image:
        w, h = 800, 1300
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 30, fill=(*CARD, 255))
        d.rounded_rectangle((0, 0, w - 1, 170), 30, fill=YEL); d.rectangle((0, 140, w - 1, 170), fill=YEL)
        put_text(im, (w // 2, 88), "КАРТОЧКА\nБЕЗОПАСНОСТИ", font("heavy", 58), INK, anchor="mm", align="center", spacing=0)
        rows = [("1", "Проблема"), ("2", "ya.ru"), ("3", "«Найти»")]
        for i, (n, s) in enumerate(rows):
            y = 220 + i * 320
            d.rounded_rectangle((40, y, w - 40, y + 270), 22, outline=(200, 195, 180), width=4)
            d.ellipse((70, y + 30, 150, y + 110), fill=INK)
            put_text(im, (110, y + 70), n, font("heavy", 52), YEL, anchor="mm")
            if i == 0:
                im.alpha_composite(cloud(self.emerg.replace("\n", " ") if len(self.emerg) < 12 else self.emerg, 340, 200), (360, y + 36))
            elif i == 1:
                im.alpha_composite(phone_ic(120), (470, y + 32))
            else:
                ss = SS(200, 200)
                with ss as (ic, dd, k):
                    dd.ellipse((20 * k, 20 * k, 130 * k, 130 * k), outline=INK, width=16 * k)
                    dd.line([(115 * k, 115 * k), (180 * k, 180 * k)], fill=INK, width=24 * k)
                im.alpha_composite(ss.out, (460, y + 36))
            put_text(im, (180, y + 70), s, font("heavy", 52), INK, anchor="lm")
            if i < 2:
                d.polygon([(w // 2 - 22, y + 278), (w // 2 + 22, y + 278), (w // 2, y + 312)], fill=RED)
        put_text(im, (w // 2, h - 70), "Всегда под рукой: ya.ru", font("bold", 44), RED, anchor="mm")
        return shadowed(im, r=20, off=(0, 12), op=0.45)

    # ---------- API основы ----------
    def plan_kw(self):
        return dict(scale=0.84, top=380)

    def pre_s(self, P):
        return 2.6

    def post_s(self, P):
        return 2.4

    def pre_frames(self, P):
        self._build(P)
        for f in range(int(round(2.6 * FPS))):
            t = f / FPS
            fr = self.t_navy.prem.clone()
            lit = t > 0.25
            blit(fr, self.t_sign_on if lit else self.t_sign_off, W / 2, 470, anchor="tc")
            blit(fr, self.t_title, W / 2, 900 + 50 * (1 - e_out((t - 0.7) / 0.45)), al=e_out((t - 0.7) / 0.35), anchor="tc", name="saf_title")
            blit(fr, self.t_flight, W / 2, 1180, al=e_out((t - 1.1) / 0.3), anchor="tc", name="saf_flight")
            if t > 2.3:
                fr = fr * (1 - e_io((t - 2.3) / 0.3))
            yield fr

    def post_frames(self, P):
        for f in range(int(round(2.4 * FPS))):
            t = f / FPS
            fr = self.t_bg.prem.clone()
            blit(fr, self.t_card, W / 2, 196 + 1500 * (1 - e_out(t / 0.5)), anchor="tc", name="saf_card" if t > 0.6 else None)
            yield fr

    def overlay(self, t, fr, P):
        self._build(P)
        if 0.3 < t < 2.75:   # табличка «ЕГОР СВИРСКИЙ» ниже — не задеваем
            blit(fr, self.t_an0, W / 2, 640, al=win(t, 0.3, 2.75, 0.3, 0.3), anchor="tc", name="saf_an0")
        y0 = 620
        if 3.0 < t < 6.55:
            k_in, k_out = e_back((t - 3.0) / 0.45), e_io((t - 6.3) / 0.25)
            x = 160 - 1100 * (1 - k_in) - 1100 * k_out
            blit(fr, self.t_p1, x - 24, y0 - 24, name="saf_p1" if 3.6 < t < 6.2 else None)
            u = e_back((t - 3.6) / 0.6, 1.2)
            cx, cy = x + 352, y0 + 20 + 155 * u
            ya, yb = y0 + 190, int(cy + 30)
            if t > 3.6 and cx - 80 >= 0 and cx + 80 < W and yb > ya:
                fr[ya:yb, int(cx - 82):int(cx - 78)] = 150
                fr[ya:yb, int(cx + 78):int(cx + 82)] = 150
            if t > 3.6:
                blit(fr, self.t_cloud, cx, cy + 5 * np.sin((t - 3.6) * 4), s=0.7, al=e_out((t - 3.6) / 0.2), anchor="tc")
        if 6.4 < t < 10.4:
            k_in, k_out = e_back((t - 6.4) / 0.45), e_io((t - 9.85) / 0.4)
            x = 160 + 1100 * (1 - k_in) + 1100 * k_out
            blit(fr, self.t_p2, x - 24, y0 - 24, name="saf_p2" if 7.0 < t < 9.6 else None)
            u = e_back((t - 7.0) / 0.5, 1.6)
            px, py = x + 420, y0 + 132 + 50 * u
            if t > 7.0:
                yb = int(py + 4)
                if 0 <= px - 2 and px + 2 < W and yb > y0 + 190:
                    fr[y0 + 190:yb, int(px - 2):int(px + 2)] = 120
                blit(fr, self.t_phone, px, py + 5 * np.sin((t - 7) * 5), al=e_out((t - 7.0) / 0.15), anchor="tc")
        top = 214
        an = None
        if 11.0 < t < 14.95:
            an, ta, tb = "open", 11.0, 14.95
        elif 20.75 < t < P.t_find:
            an, ta, tb = "type", 20.75, P.t_find
        elif P.t_find <= t < P.t_find + 1.25:
            an, ta, tb = "find", P.t_find, P.t_find + 1.25
        elif P.t_find + 1.25 <= t < P.t_ans:
            an, ta, tb = "auto", P.t_find + 1.25, P.t_ans
        elif P.t_ans <= t < P.t_out:
            an, ta, tb = "ans", P.t_ans, P.t_out
        if an:
            tex = self.t_an[an]
            blit(fr, tex, W / 2, top - 24 + 30 * (1 - e_out((t - ta) / 0.35)), al=win(t, ta, tb, 0.3, 0.15), anchor="tc", name=f"saf_{an}")
        if an == "find" and t < P.t_find + 1.2:   # указатель на кнопку «Найти»
            bx, by = scr2frame(P, 840, 150)
            blit(fr, self.t_arrow, bx, by - 70 - 14 * abs(np.sin((t - P.t_find) * 7)), s=0.8, anchor="tc")
        if an == "ans":   # указатели, как на выходы
            for i, xx in enumerate((260, 820)):
                u = (t - P.t_ans - 0.3) * 2.2
                if u > 0:
                    blit(fr, self.t_arrow, xx, 400 + 16 * abs(np.sin(u * 2.4)), s=0.55, al=min(1, u) * win(t, P.t_ans, P.t_out, 0.3, 0.2), anchor="tc")
        if 16.4 < t < 20.7:
            blit(fr, self.t_side, 130, 200, al=win(t, 16.4, 20.7, 0.25, 0.25), s=0.6 + 0.4 * e_back((t - 16.4) / 0.4), name="saf_side")
        if t > P.t_out + 0.3:
            u = t - P.t_out - 0.3
            blit(fr, self.t_sign_on if u < 0.5 else self.t_sign_off, W / 2, 700, al=e_out(u / 0.2), s=0.8, anchor="tc")
            if u > 0.55:
                blit(fr, self.t_belt, W / 2, 900, al=e_out((u - 0.55) / 0.3), anchor="tc", name="saf_belt")
        return fr

    def extra_sfx(self, P):
        rnd = np.random.default_rng(8)
        o = P.off
        total = o + P.t_end + 2.4
        ev = [(0.0, K.hum(total, rnd, 0.06)), (0.25, K.chime2()), (o + 3.0, "whoosh"), (o + 3.6, "tick"), (o + 6.4, "whoosh"),
              (o + 7.0, "pop"), (o + 9.85, "whoosh"), (o + 11.0, K.bell(1046.5, 1.6, 2.2, 0.22)),
              (o + 20.75, K.bell(1046.5, 1.6, 2.2, 0.18)), (o + P.t_find, K.bell(1046.5, 1.4, 2.4, 0.16)),
              (o + P.t_ans, K.chime2(amp=0.22)), (o + P.t_out + 0.8, K.bell(880, 1.4, 2.6, 0.24)), (o + P.t_end + 0.05, "whoosh")]
        return ev
