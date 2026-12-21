"""#39 «Города»: открытка «Привет из Петербурга» (большие объёмные буквы, силуэт города на закате, марка и штемпель —
всё нарисовано, без фото) → открытка «наезжает» в камеру и открывает Егора → нижняя плашка «Курс по ИИ · Петербург» →
над телефоном плашка с меткой города, на ответе — галочка → концовка: оборот открытки «Привет из Петербурга!» с маркой.
Переменные ролика: город (по тексту вопроса или `a["city"]`; силуэт, буквы, падеж), местный вопрос, цвет заката.
"""
from __future__ import annotations

import math

import torch
from PIL import Image, ImageDraw, ImageFilter

from es_ya_c_jobs import (BLK, DEV, FPS, H, MUS, RED, W, WHT, YEL, FrameTrack, T, blit, blit_mb, chip_alpha, check_mark,
                          e_back, e_in, e_out, first_src_frame, fit_font, font, paste_c, rrect, seg, snd, solid, text_img,
                          with_shadow)

CITIES = {
    "Санкт-Петербург": dict(keys=("Петербург",), big="ПЕТЕРБУРГ", gen="Петербурга", sky="spb", short="Петербург"),
    "Казань": dict(keys=("Казан",), big="КАЗАНЬ", gen="Казани", sky="kzn", short="Казань"),
    "Калининград": dict(keys=("Калининград",), big="КАЛИНИНГРАД", gen="Калининграда", sky="kgd", short="Калининград"),
    "Нижний Новгород": dict(keys=("Нижн", "Новгород"), big="НИЖНИЙ", gen="Нижнего", sky="nn", short="Нижний Новгород"),
}
CREAM = (250, 244, 230)
CW, CH = 900, 1210


def skyline(kind: str, w: int, h: int) -> Image.Image:
    """Силуэт города (чёрный) по низу картинки w×h; сглаживание ×3."""
    k = 3
    im = Image.new("L", (w * k, h * k), 0)
    d = ImageDraw.Draw(im)
    Y = h * k  # линия земли

    def R(x0, y0, x1, y1):
        d.rectangle((x0 * k, Y - y1 * k, x1 * k, Y - y0 * k), fill=255)

    def tri(xc, yb, wd, ht):
        d.polygon([((xc - wd / 2) * k, Y - yb * k), ((xc + wd / 2) * k, Y - yb * k), (xc * k, Y - (yb + ht) * k)], fill=255)

    def dome(xc, yb, r):
        d.pieslice(((xc - r) * k, Y - (yb + r) * k, (xc + r) * k, Y - (yb - r) * k), 180, 360, fill=255)

    R(0, 0, w, 70)  # набережная/кварталы
    if kind == "spb":
        for x in range(0, w, 120):
            R(x + 6, 60, x + 110, 120 + (x * 37 % 50))
        R(90, 100, 230, 250); tri(160, 250, 40, 40); R(150, 290, 170, 330); tri(160, 330, 18, 270)  # шпиль
        R(420, 100, 640, 260); R(470, 260, 590, 330); dome(530, 330, 72); R(522, 400, 538, 440); tri(530, 440, 14, 40)  # купол
        for x in (440, 500, 560, 620):
            R(x - 6, 260, x + 6, 300)
        R(700, 100, 800, 230); dome(750, 230, 42); tri(750, 270, 10, 60)
        R(0, 0, w, 40)
        d.rectangle((0, Y - 40 * k, w * k, Y), fill=0)
        for x0 in range(-60, w, 260):  # мост с арками над водой
            d.pieslice((x0 * k, Y - 110 * k, (x0 + 240) * k, Y + 60 * k), 180, 360, fill=255)
            d.pieslice(((x0 + 30) * k, Y - 70 * k, (x0 + 210) * k, Y + 90 * k), 180, 360, fill=0)
        R(0, 40, w, 52)
    elif kind == "kzn":
        R(60, 60, 260, 180); R(110, 180, 210, 260); R(130, 260, 190, 330); R(145, 330, 175, 390); tri(160, 390, 30, 90)  # башня
        R(380, 60, 680, 210); dome(530, 210, 95)
        for x in (360, 430, 630, 700):
            R(x - 12, 60, x + 12, 470 if x in (430, 630) else 400); tri(x, 470 if x in (430, 630) else 400, 24, 70)
        R(760, 60, 880, 200); tri(820, 200, 120, 60)
    elif kind == "kgd":
        R(300, 60, 560, 220); tri(430, 220, 260, 110); R(480, 60, 560, 430); tri(520, 430, 80, 150)  # собор
        for i, x in enumerate(range(40, 280, 60)):
            R(x, 60, x + 54, 180 + 20 * (i % 2)); tri(x + 27, 180 + 20 * (i % 2), 54, 60)
        for i, x in enumerate(range(600, w, 64)):
            R(x, 60, x + 58, 170 + 25 * (i % 3)); tri(x + 29, 170 + 25 * (i % 3), 58, 64)
    else:  # nn — кремлёвская стена с башнями
        R(0, 60, w, 180)
        for x in range(0, w, 34):
            R(x, 180, x + 20, 205)
        for x in (110, 400, 700):
            R(x - 55, 60, x + 55, 330); tri(x, 330, 130, 150); R(x - 4, 480, x + 4, 520)
        for x in range(150, 380, 46):
            R(x, 60, x + 18, 120)
    im = im.resize((w, h), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), BLK + (255,))
    out.putalpha(im)
    return out


def big_letters(txt: str, max_w: int) -> Image.Image:
    """Объёмные буквы открытки: заливка жёлтый→красный, белая кромка, чёрная «экструзия»."""
    f = fit_font(txt, "display-heavy", 190, max_w)
    pad, depth = 40, 16
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    bb = d0.textbbox((0, 0), txt, font=f)
    w, h = int(bb[2] - bb[0]) + 2 * pad + depth, int(bb[3] - bb[1]) + 2 * pad + depth
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).text((pad - bb[0], pad - bb[1]), txt, font=f, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ext = Image.new("RGBA", (w, h), BLK + (255,))
    for i in range(depth, 0, -1):
        mm = Image.new("L", (w, h), 0)
        mm.paste(m, (i, i))
        e = ext.copy(); e.putalpha(mm)
        out = Image.alpha_composite(out, e)
    edge = m.filter(ImageFilter.MaxFilter(7))
    wl = Image.new("RGBA", (w, h), WHT + (255,)); wl.putalpha(edge)
    out = Image.alpha_composite(out, wl)
    grad = Image.new("RGBA", (w, h))
    gd = ImageDraw.Draw(grad)
    for y in range(h):
        k = min(1, max(0, (y - pad) / max(1, h - 2 * pad - depth)))
        gd.line([(0, y), (w, y)], fill=tuple(int(YEL[i] + (RED[i] - YEL[i]) * k) for i in range(3)) + (255,))
    for x in range(-h, w, 26):  # лёгкая штриховка
        gd.line([(x, h), (x + h, 0)], fill=(255, 255, 255, 40), width=6)
    grad.putalpha(m)
    return Image.alpha_composite(out, grad)


def stamp_img(S: int = 190) -> Image.Image:
    im = Image.new("RGBA", (S, int(S * 1.18)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.rectangle((8, 8, w - 8, h - 8), fill=WHT)
    for x in range(8, w - 4, 16):  # перфорация
        for y in (8, h - 8):
            d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=(0, 0, 0, 0))
    for y in range(8, h - 4, 16):
        for x in (8, w - 8):
            d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=(0, 0, 0, 0))
    d.rectangle((24, 24, w - 24, h - 24), fill=RED)
    d.ellipse((w / 2 - 40, h * 0.30, w / 2 + 40, h * 0.30 + 80), fill=YEL)
    d.polygon([(24, h - 24), (w * 0.45, h * 0.55), (w - 24, h - 24)], fill=BLK)
    return im


def postmark(city: str, S: int = 230) -> Image.Image:
    k = 3
    Z = S * k
    im = Image.new("RGBA", (Z, Z), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = (40, 40, 60, 200)
    d.ellipse((6 * k, 6 * k, Z - 6 * k, Z - 6 * k), outline=col, width=7 * k)
    d.ellipse((40 * k, 40 * k, Z - 40 * k, Z - 40 * k), outline=col, width=4 * k)
    f = font("display-bold", int(Z * 0.1))
    txt = city.upper()[:12]
    bb = d.textbbox((0, 0), txt, font=f)
    d.text((Z / 2 - (bb[0] + bb[2]) / 2, Z / 2 - (bb[1] + bb[3]) / 2), txt, font=f, fill=col)
    return im.resize((S, S), Image.LANCZOS)


def pin(S: int = 60, col=RED) -> Image.Image:
    k = 3
    Z = S * k
    im = Image.new("RGBA", (Z, Z), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0.2 * Z, 0.04 * Z, 0.8 * Z, 0.64 * Z), fill=col)
    d.polygon([(0.24 * Z, 0.46 * Z), (0.76 * Z, 0.46 * Z), (0.5 * Z, 0.96 * Z)], fill=col)
    d.ellipse((0.38 * Z, 0.22 * Z, 0.62 * Z, 0.46 * Z), fill=WHT)
    return im.resize((S, S), Image.LANCZOS)


class Hooks:
    music = MUS / "warm_acoustic_232912.mp3"
    music_db = -20
    PRE, POST = 2.9, 1.7

    def __init__(self, a: dict):
        self.a = a
        name = a.get("city") or next((n for n, c in CITIES.items() if any(k in a["q"] for k in c["keys"])), "Санкт-Петербург")
        self.c = dict(CITIES[name], name=name)
        self.last = None
        c = self.c
        # лицо открытки
        card = rrect(CW, CH, 28, CREAM)
        d = ImageDraw.Draw(card)
        d.rounded_rectangle((26, 26, CW - 26, CH - 26), 18, outline=(226, 214, 190), width=4)
        sky = Image.new("RGBA", (CW - 80, 560))
        sd = ImageDraw.Draw(sky)
        for y in range(560):
            k = y / 559
            sd.line([(0, y), (CW, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip((255, 226, 120), (252, 110, 60))) + (255,))
        sd.ellipse(((CW - 80) / 2 - 150, 160, (CW - 80) / 2 + 150, 460), fill=(255, 236, 170))
        sky.alpha_composite(skyline(c["sky"], CW - 80, 560))
        mask = rrect(CW - 80, 560, 18, (255, 255, 255)).getchannel("A")
        sky.putalpha(mask)
        card.alpha_composite(sky, (40, CH - 40 - 560))
        self.card_base = card
        self.L_card = T(with_shadow(card, 30, (0, 24), 0.35))
        self.L_hello = T(text_img("Привет из", font("display-medium", 72), fill=RED))
        self.L_big = T(big_letters(c["big"], 740))
        self.L_stamp = T(with_shadow(stamp_img(150), 8, (0, 4), 0.3))
        self.L_pm = T(postmark(c["short"], 200))
        # оборот открытки
        back = rrect(CW, CH, 28, CREAM)
        bd = ImageDraw.Draw(back)
        bd.line([(CW / 2, 330), (CW / 2, CH - 120)], fill=(200, 188, 165), width=4)
        for y in range(560, CH - 140, 110):
            bd.line([(CW / 2 + 40, y), (CW - 70, y)], fill=(200, 188, 165), width=4)
        back.alpha_composite(stamp_img(150), (CW - 210, 70))
        back.alpha_composite(postmark(c["short"], 200), (CW - 360, 140))
        t1 = text_img(f"Привет\nиз {c['gen']}!", font("display-heavy", 70), fill=BLK, spacing=8, align="left")
        back.alpha_composite(t1, (60, 360))
        t2 = text_img("Спросил у ИИ —\nуже знаю,\nкуда идти", font("display-medium", 50), fill=(90, 84, 74), spacing=10, align="left")
        back.alpha_composite(t2, (60, 640))
        self.L_back = T(with_shadow(back, 30, (0, 24), 0.35))
        # плашки
        lt = text_img(f"Курс по ИИ · {c['short']}", font("display-bold", 46), fill=BLK)
        bar = rrect(lt.width + 170, 120, 60, WHT)
        paste_c(bar, pin(70), 64, 60)
        paste_c(bar, lt, 112 + lt.width / 2, 62)
        self.L_lower = T(with_shadow(bar, 18, (0, 10), 0.3))
        ct = text_img(c["short"], font("display-bold", 50), fill=BLK)
        chip = rrect(ct.width + 190, 104, 52, WHT)
        paste_c(chip, pin(66), 60, 52)
        paste_c(chip, ct, 108 + ct.width / 2, 54)
        self.chip_w = chip.width
        self.L_chip = T(with_shadow(chip, 16, (0, 8), 0.35))
        self.L_check = T(check_mark(74))
        yy, xx = torch.meshgrid(torch.arange(H, device=DEV, dtype=torch.float32), torch.arange(W, device=DEV, dtype=torch.float32), indexing="ij")
        g = torch.clamp(1 - torch.sqrt(((xx - 300) / W) ** 2 + ((yy - 500) / H) ** 2) * 1.3, 0, 1)
        self.bg = (torch.tensor(RED, device=DEV).float() * (0.78 + 0.3 * g[..., None])).clamp(0, 255).half()
        del xx, yy, g
        self.src0 = first_src_frame()

    def card(self, t: float) -> torch.Tensor:
        fr = self.bg.clone()
        k = seg(t, 0.0, 0.45)
        cx, cy = 540 + 500 * (1 - e_out(k)), 900 + 1100 * (1 - e_back(k, 1.3))
        rot = -3 + 16 * (1 - e_out(k)) + 0.6 * math.sin(t * 1.7)
        blit(fr, self.L_card, cx, cy, rot=rot)
        # элементы открытки — в её системе координат (поворот вокруг центра карты)
        r = math.radians(rot)

        def at(x, y):  # координаты на открытке (от её центра) → кадр
            return cx + x * math.cos(r) - y * math.sin(r), cy + x * math.sin(r) + y * math.cos(r)

        kh = seg(t, 0.3, 0.5)
        blit(fr, self.L_hello, *at(-120, -CH / 2 + 150), rot=rot, a=e_out(kh))
        kb = seg(t, 0.4, 0.75)
        blit(fr, self.L_big, *at(0, -CH / 2 + 330), rot=rot, s=0.4 + 0.6 * e_back(kb, 2.0), a=e_out(seg(t, 0.4, 0.5)))
        ks = seg(t, 0.85, 1.05)
        if ks > 0:
            blit(fr, self.L_stamp, *at(CW / 2 - 120, -CH / 2 + 130), rot=rot + 6, s=1 + 0.9 * (1 - e_out(ks)), a=e_out(seg(t, 0.85, 0.92)))
        kp = seg(t, 1.05, 1.2)
        if kp > 0:
            blit(fr, self.L_pm, *at(CW / 2 - 250, -CH / 2 + 190), rot=rot - 12, s=1.15 - 0.15 * e_out(kp), a=kp)
        return fr

    def plan_kw(self):
        return dict(scale=0.86, top=330)

    def pre_s(self, P):
        return self.PRE

    def pre_frames(self, P):
        n = int(round(self.PRE * FPS))
        te = self.PRE - 0.45
        for f in range(n):
            t = f / FPS
            fr = self.card(t)
            if t < te:
                yield fr
                continue
            # наезд в открытку и растворение в Егора
            k = seg(t, te, self.PRE - 1 / FPS)
            L4 = torch.cat([fr.permute(2, 0, 1), torch.ones(1, H, W, device=DEV, dtype=torch.half)], 0)
            yield blit(self.src0.clone(), L4, 540, 960 + 60 * e_in(k, 2), s=1 + 1.6 * e_in(k, 2), a=1 - e_in(k, 1.6))

    def overlay(self, t, fr, P):
        if 2.9 <= t < 10.45:
            kin, kout = e_out(seg(t, 2.9, 3.3)), e_in(seg(t, 10.05, 10.4))
            blit(fr, self.L_lower, -500 + 1040 * kin + 1100 * kout, 1335)
        top, sc = FrameTrack.phone(t, P)
        a = chip_alpha(t, P, top)
        if a > 0:
            cy = top - 72
            blit(fr, self.L_chip, 540, cy, a=a)
            if t >= P.t_full - 0.05:
                k = seg(t, P.t_full - 0.05, P.t_full + 0.25)
                blit(fr, self.L_check, 540 + self.chip_w / 2 - 2, cy - 36, s=e_back(k, 2.6), a=a * seg(t, P.t_full - 0.05, P.t_full))
        if t >= P.t_end - 2.5 / FPS:
            self.last = fr.clone()
        return fr

    def post_s(self, P):
        return self.POST

    def post_frames(self, P):
        last = self.last if self.last is not None else solid(BLK)
        n = int(round(self.POST * FPS))
        for f in range(n):
            t = f / FPS
            fr = last.clone() * (1 - 0.55 * e_out(seg(t, 0, 0.3)))
            k = seg(t, 0.0, 0.42)
            p = lambda tt: (540 - 700 * (1 - e_out(seg(tt, 0, 0.42))), 930, 3 - 14 * (1 - e_out(seg(tt, 0, 0.42))))
            if k < 1:
                yield blit_mb(fr, self.L_back, p(t), p(t + 1 / FPS), n=6)
            else:
                yield blit(fr, self.L_back, 540, 930, rot=3 + 0.4 * math.sin(t * 2))

    def extra_sfx(self, P):
        end = P.off + P.t_end
        return [(0.0, snd("whoosh", 1)), (0.05, snd("paper", 2)), (0.3, snd("pop", 3, 0.7)), (0.42, snd("boom", 4, 0.4)),
                (0.85, snd("stamp", 5)), (1.05, snd("stamp", 6, 0.6)), (self.PRE - 0.45, snd("riser", 7, 0.5)),
                (self.PRE - 0.35, snd("whoosh", 8)), (P.off + 2.9, snd("whoosh", 9, 0.5)), (P.off + P.t_full, snd("pop", 10)),
                (end, snd("whoosh", 11)), (end + 0.05, snd("paper", 12)), (end + 0.5, snd("ding", 13, 0.7))]
