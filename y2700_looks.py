"""POST-2700 Яндекс 1 · новые макеты. Егор везде вырезан из своего фона и стоит на цветной стене; телефон и текст — отдельные слои.

  studio  — цветная студия во весь кадр, огромные слова ЗА Егором, телефон выезжает снизу
  bento   — тёмная сетка плиток: Егор, экран телефона крупно, подпись
  course  — светлый «урок»: шапка курса, шаги с галочками, окно урока с полосой времени, печать «Курс пройден»
  cast    — живой градиент, окно с экраном, камера наезжает на строку поиска и кнопку; Егор в окошке
"""
from __future__ import annotations

import math

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import y2700_eng as E
from y2700_eng import DEV, H, W, back, blit, blit_c, cl, ease, eout, fill, lerp, lrect, put, seg, shadow, stroke

WHITE, BLACK, RED, YEL = (255, 255, 255), (18, 18, 20), (252, 63, 29), (255, 221, 45)
# стена за Егором: цвет, цвет к низу, цвет крупного текста на стене, акцент
WALLS = {
    "red": ((252, 63, 29), (198, 38, 10), WHITE, YEL),
    "yellow": ((255, 208, 40), (238, 160, 0), BLACK, RED),
    "violet": ((128, 96, 255), (84, 52, 212), WHITE, YEL),
    "sky": ((70, 160, 255), (28, 104, 222), WHITE, YEL),
    "cream": ((241, 234, 221), (212, 201, 184), BLACK, RED),
    "mint": ((58, 206, 158), (18, 148, 108), WHITE, YEL),
    "pink": ((255, 128, 172), (226, 72, 130), WHITE, YEL),
}


def fit_px(lines: list[str], name: str, maxw: int, maxpx: int) -> int:
    px = maxpx
    while px > 40 and max(E.fnt(name, px).getlength(s) for s in lines) > maxw:
        px -= 4
    return px


class Look:
    name = ""
    RIM = None                                            # (цвет, сила) контрового света по силуэту Егора
    EGO_SH = 0.24                                         # тень Егора на стене

    def __init__(self, cx: E.Ctx, wall: str = "red", var: int = 0):
        self.cx, self.var, self.wall = cx, var, wall
        self.c1, self.c2, self.ink, self.acc = WALLS[wall]
        self.ring = E.Sprite(E.ring_im(150, WHITE, 10))
        self.ring_d = E.Sprite(E.ring_im(150, (255, 255, 255), 10))
        self._thumb = None
        self.setup()

    def setup(self):
        pass

    def sfx(self) -> list:
        return []

    # ---- Егор ----
    def ego_tile(self, i: int, w: int, h: int, s: float, ytop: float, sh: float = 0.26) -> torch.Tensor:
        """Окно w×h: цветная стена и Егор (масштаб s, верх окна = строка ytop исходника)."""
        w, h = int(round(w)), int(round(h))
        cw = w / s
        rgb, a = self.cx.src.ego(i, (540 - cw / 2, ytop, 540 + cw / 2, ytop + h / s), (w, h), cut=self.cx.cut(i))
        return E.ego_over(E.backdrop(w, h, self.c1, self.c2), rgb, a, sh=sh)

    def ego_free(self, cv: torch.Tensor, i: int, s: float, top: float, op: float = 1.0, ycut: float = 1370, soft: int = 0, cx0: float = 540) -> None:
        """Егор прямо на кадре: масштаб s, строка 0 исходника на высоте top; ниже ycut исходника не показываем."""
        cut = self.cx.cut(i)
        y1 = min(ycut, cut if cut is not None else 1e9, (H - top) / s)
        y0 = max(0.0, -top / s)
        x0, x1 = max(0.0, 540 - cx0 / s), min(1080.0, 540 + (W - cx0) / s)
        w, h = int(round((x1 - x0) * s)), int(round((y1 - y0) * s))
        if w < 8 or h < 8:
            return
        rgb, a = self.cx.src.ego(i, (x0, y0, x1, y1), (w, h), cut=cut)
        if self.RIM is not None:
            rgb = self._rim(rgb, a, y0, y1)
        if soft:
            n = min(soft, h)
            a[h - n:] *= torch.linspace(1, 0, n, device=DEV, dtype=a.dtype)[:, None]
        x, y = int(round(cx0 + (x0 - 540) * s)), int(round(top + y0 * s))
        x, y = max(0, min(W - w, x)), max(0, min(H - h, y))
        reg = cv[y:y + h, x:x + w]
        cv[y:y + h, x:x + w] = E.ego_over(reg, rgb, a * op, sh=self.EGO_SH * op)

    def _rim(self, rgb: torch.Tensor, a: torch.Tensor, y0: float, y1: float) -> torch.Tensor:
        """Контровой свет: полоса по краю силуэта подсвечена цветом сцены (как лампа за спиной)."""
        p = F.pad(a[None, None].float(), (24, 24, 24, 24), mode="replicate")
        b = F.avg_pool2d(F.avg_pool2d(p, 8), 5, stride=1, padding=2)
        b = F.interpolate(b, size=p.shape[-2:], mode="bilinear", align_corners=False)[0, 0, 24:-24, 24:-24]
        rim = (a.float() * (1 - b) * 2.0).clamp(0, 1) ** 1.3
        rim = rim * ((900 - torch.linspace(y0, y1, a.shape[0], device=DEV)) / 300).clamp(0, 1)[:, None]
        col, gain = self.RIM
        return (rgb.float() + torch.tensor(col, device=DEV, dtype=torch.float32) * (rim * gain)[..., None]).clamp(0, 255).half()

    def thumb(self, d: int = 180) -> torch.Tensor:
        """Карточка ведущего (кадр с улыбкой) — пока в исходнике телефон во весь экран."""
        if self._thumb is None or self._thumb.shape[0] != d:
            f = E.WORK / "matte" / "thumb838.npz"
            if not f.exists():
                src = E.Src()
                rgb, a = src.ego(838, (330, 66, 750, 486), (420, 420))
                src.close()
                np.savez(f, rgb=rgb.float().cpu().numpy().astype(np.uint8), a=(a.float() * 255).cpu().numpy().astype(np.uint8))
            z = np.load(f)
            t = torch.cat([torch.from_numpy(z["rgb"]).float(), torch.from_numpy(z["a"]).float()[..., None]], -1).to(DEV)
            t = torch.nn.functional.interpolate(t.permute(2, 0, 1)[None], size=(d, d), mode="bilinear", align_corners=False, antialias=E.AA)[0]
            self._thumb = E.ego_over(E.backdrop(d, d, self.c1, self.c2), t[:3].permute(1, 2, 0).half(), (t[3] / 255).half(), sh=0.2)
        return self._thumb

    def name_tag(self) -> E.Sprite:
        a = E.pill_im("ЕГОР СВИРСКИЙ", "display-bold", 36, WHITE, (18, 18, 20), padx=24, pady=13, r=16)
        b = E.pill_im("комик", "text-medium", 26, BLACK if self.acc == YEL else WHITE, self.acc, padx=16, pady=8, r=12)
        im = Image.new("RGBA", (a.width, a.height + b.height - 6), (0, 0, 0, 0))
        im.paste(b, (14, a.height - 6), b)
        im.alpha_composite(a, (0, 0))
        return E.Sprite(im)

    def tag(self, cv: torch.Tensor, spr: E.Sprite, t: float, x: float, y: float, t0: float = 0.5, t1: float = 4.3) -> None:
        if t0 <= t < t1:
            k = eout(seg(t, t0, 0.35))
            blit(cv, spr, x - (1 - k) * 60, y, k * (1 - seg(t, t1 - 0.25, 0.25)))


# ======================= 1. СТУДИЯ =======================
class Studio(Look):
    name = "studio"
    E_S, E_TOP, DESK = 0.92, 210, 990
    PH_BIG, PH_LOW = (0.73, 372), (0.66, 962)

    def setup(self):
        cx = self.cx
        self.bg = E.bg_light(self.c1, self.c2, cy=0.42, gain=0.2)
        self.caps = E.Caps(cx, px=64, fill=WHITE, acc=YEL, sh=0.62)
        self.caps_top = E.Caps(cx, px=60, fill=self.ink, acc=self.acc, sh=0.0 if self.ink == BLACK else 0.3)
        self.tagspr = self.name_tag()
        o = cx.tOut
        self.hero = [self._hero(["ИИ — ЭТО", "СЛОЖНО?"], 0.12, 3.86, {1: self.acc}), self._hero(["КУРС", "ПО ИИ"], 3.94, 9.78, {0: self.acc}),
                     self._hero(["ПОГНАЛИ!"], 9.84, 11.45, {}), self._hero(["ПОЗДРАВЛЯЮ!"], o + 0.12, o + 1.02, {}),
                     self._hero(["КУРС", "ПРОЙДЕН"], o + 1.06, cx.tEnd + 1, {1: self.acc})]
        # стойка, за которой стоит Егор, пока в руках телефон: тот же цвет, темнее; светлая кромка сверху
        y = torch.linspace(0, 1, 1000, device=DEV)[:, None, None]
        d1 = torch.tensor([v * 0.70 for v in self.c2], device=DEV)
        d2 = torch.tensor([v * 0.46 for v in self.c2], device=DEV)
        desk = (d1 * (1 - y) + d2 * y).expand(1000, W, 3).clone()
        desk[:5] = torch.tensor([min(255.0, v * 1.05 + 26) for v in self.c1], device=DEV)
        desk[5:60] *= torch.linspace(0.80, 1.0, 55, device=DEV)[:, None, None]
        self.desk = desk.half()

    def _hero(self, lines, t0, t1, cols):
        px = fit_px(lines, "display-heavy", 776, 184)
        spr = [E.text(s, name="display-heavy", px=px, fill=cols.get(i, self.ink), sh=0.16, sh_blur=18, sh_dy=8) for i, s in enumerate(lines)]
        step = int(px * 0.94)
        base = 612 - 30 - int(px * 0.3) - step * (len(lines) - 1)       # низ последней строки ≈ 590: её чуть закрывает голова
        return t0, t1, [(s, base + i * step - px * 0.4) for i, s in enumerate(spr)]

    def paint_bg(self, t: float) -> torch.Tensor:
        return self.bg.clone()

    def paint_hero(self, cv: torch.Tensor, t: float) -> None:
        for t0, t1, rows in self.hero:                                    # крупные слова — за Егором
            if t0 <= t < t1:
                for j, (spr, cy) in enumerate(rows):
                    a = t0 + j * 0.1
                    k = back(seg(t, a, 0.32), 1.9)
                    op = seg(t, a, 0.1) * (1 - seg(t, t1 - 0.14, 0.14))
                    blit_c(cv, spr, 540, cy + (1 - k) * 46, (0.86 + 0.14 * k) * (1 + 0.025 * seg(t, a, t1 - a)), op)

    def paint_front(self, cv: torch.Tensor, t: float, kd: float) -> None:
        if kd > 0.001:                                                    # стойка перед Егором
            dy = int(round(H - (H - self.DESK) * kd))
            cv[dy:] = self.desk[:H - dy]

    def phone_back(self, cv: torch.Tensor, t: float, sc: float, top: float) -> None:
        pass

    def paint_over(self, cv: torch.Tensor, t: float) -> None:
        pass

    def frame(self, t: float) -> torch.Tensor:
        cx = self.cx
        cv = self.paint_bg(t)
        te = cx.ego_end()
        self.paint_hero(cv, t)
        i = cx.ego_i(t)
        kd = ease(seg(t, cx.tC, 0.3)) * (1 - ease(seg(t, te - 0.05, 0.5)))       # стойка поднята
        if i is not None:
            if t < cx.tB:
                self.ego_free(cv, i, 1.25, 372, 1 - seg(t, cx.tB - 0.22, 0.22))
            elif t < cx.tOut:
                if t >= cx.tC + 0.22:
                    k = eout(seg(t, cx.tC + 0.22, 0.4)) * (1 - ease(seg(t, te - 0.3, 0.3)))
                    self.ego_free(cv, i, self.E_S, self.E_TOP + (1 - k) * 170, seg(t, cx.tC + 0.22, 0.15) * (1 - seg(t, te - 0.1, 0.1)), ycut=850)
            else:
                k = eout(seg(t, cx.tOut + 0.05, 0.45))
                self.ego_free(cv, i, 1.25 * (0.95 + 0.05 * k), 474 + (1 - k) * 40, seg(t, cx.tOut + 0.05, 0.25))
        self.paint_front(cv, t, kd)
        png = cx.png(t)
        if png is not None:                                                # телефон: снизу → по центру → на стойку → по центру → вниз
            big, low = self.PH_BIG, self.PH_LOW
            if t < cx.tC:
                k = back(seg(t, cx.tB, 0.5), 1.1)
                sc, top = big[0], H + 40 + (big[1] - H - 40) * k
            elif t < cx.tOut:
                sc, top = lrect(big, low, kd)
            if t >= cx.tOut - 0.25:                                        # уходит вниз до слова «Поздравляю»
                k = seg(t, cx.tOut - 0.25, 0.32)
                sc, top = big[0], big[1] + (H + 60 - big[1]) * k * k
            if top < H:
                self.phone_back(cv, t, sc, top)
                cx.ph.device(cv, png, 540, top, sc)
                left = 540 - E.C.DW * sc / 2
                if cx.tC <= t < cx.tType:                                   # кольца нажатий на экране
                    E.tap(cv, self.ring, left + (E.BEZ + 482) * sc, top + (E.BEZ + 890) * sc, t, cx.tTap - 0.42)
                E.tap(cv, self.ring, left + (E.BEZ + 880) * sc, top + (E.BEZ + 255) * sc, t, cx.tBtn - 0.05)
        self.paint_over(cv, t)
        self.tag(cv, self.tagspr, t, 140, 1262)
        if t < cx.tB - 0.05 or t >= cx.tOut:
            self.caps.draw(cv, t, 540, 1452)
        elif cx.tC + 0.25 <= t < te - 0.1:
            self.caps.draw(cv, t, 540, 890)
        else:
            self.caps_top.draw(cv, t, 540, 280)
        return cv


# ======================= 2. БЕНТО =======================
class Bento(Look):
    name = "bento"
    R = 46
    HEAD, BIG, CAP = (54, 170, 972, 104), (54, 294, 972, 930), (54, 1244, 972, 298)
    E_TOP, CAP_M, S_BOT = (54, 294, 972, 440), (54, 754, 972, 170), (54, 944, 972, 598)

    def setup(self):
        cx = self.cx
        self.ac = YEL if self.wall == "cream" else self.c1
        m = E.Mesh((13, 13, 17), [tuple(int(v * 0.34) for v in self.c1), (40, 30, 84), (22, 22, 30)], seed=cx.seed, speed=0.6)
        self.bg = m.at(3.0)
        self.caps = E.Caps(cx, px=66, fill=WHITE, acc=self.ac, sh=0.0)
        self.caps_m = E.Caps(cx, px=56, fill=WHITE, acc=self.ac, sh=0.0, lh=1.1)
        self.caps_side = E.Caps(cx, px=50, fill=WHITE, acc=self.ac, sh=0.0, maxw=600)
        self.tagspr = self.name_tag()
        self.card = (27, 27, 33)
        self.chip = E.Sprite(E.pill_im("КУРС ПО ИИ", "display-bold", 34, WHITE, RED, padx=24, pady=12))
        self.lesson = E.text("урок 1", name="text-medium", px=32, fill=(150, 150, 162), pad=6)
        d = 46
        ink = BLACK if sum(self.ac) > 380 else WHITE
        self.s_todo = E.Sprite(E.ring_im(d, (92, 92, 104), 4))
        self.s_act = E.Sprite(E.dot_im(d, self.ac))
        self.s_done = E.Sprite(E.check_im(d, self.ac, ink))
        self.num = [(E.text(str(n + 1), name="text-bold", px=26, fill=(140, 140, 152), pad=4), E.text(str(n + 1), name="text-bold", px=26, fill=ink, pad=4))
                    for n in range(3)]
        self.t_steps = [(11.3, cx.tC), (16.48, cx.tFind), (cx.tFind, cx.tAns + 0.4)]

    def sfx(self):
        return [(b, "tick") for _, b in self.t_steps]

    def _card(self, cv, rect, op=1.0):
        x, y, w, h = rect
        shadow(cv, x, y, w, h, self.R, blur=40, a=0.45 * op, dy=16)
        fill(cv, x, y, w, h, self.R, self.card, op)
        stroke(cv, x, y, w, h, self.R, WHITE, 2, 0.1 * op)

    def _tile(self, cv, rect, img, op=1.0, sc=1.0):
        x, y, w, h = rect
        if sc != 1.0:
            cxm, cym = x + w / 2, y + h / 2
            w2, h2 = int(round(w * sc)), int(round(h * sc))
            img = torch.nn.functional.interpolate(img.permute(2, 0, 1)[None].float(), size=(h2, w2), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
            x, y, w, h = cxm - w2 / 2, cym - h2 / 2, w2, h2
        shadow(cv, x, y, w, h, self.R, blur=40, a=0.5 * op, dy=18)
        put(cv, img, x, y, E.rr(int(round(w)), int(round(h)), self.R), op)
        stroke(cv, x, y, w, h, self.R, WHITE, 2, 0.1 * op)

    def _head(self, cv, t):
        x, y, w, h = self.HEAD
        self._card(cv, self.HEAD)
        blit(cv, self.chip, 140, y + (h - self.chip.h) / 2)
        blit(cv, self.lesson, 140 + self.chip.w + 18, y + (h - self.lesson.h) / 2 + 1)
        xs = [940 - 46 - 2 * 86, 940 - 46 - 86, 940 - 46]
        fill(cv, xs[0] + 23, y + h / 2 - 2, xs[2] - xs[0], 4, 2, (70, 70, 82))
        for n, (xx, (a, b)) in enumerate(zip(xs, self.t_steps)):
            fill(cv, xx - 6, y + h / 2 - 29, 58, 58, 29, self.card)
            cy = y + h / 2
            if t >= b:
                blit_c(cv, self.s_done, xx + 23, cy, 0.6 + 0.4 * back(seg(t, b, 0.3), 2.2))
            elif t >= a:
                blit_c(cv, self.s_act, xx + 23, cy, 1 + 0.07 * math.sin((t - a) * 7))
                blit_c(cv, self.num[n][1], xx + 23, cy - 1)
            else:
                blit(cv, self.s_todo, xx, cy - 23)
                blit_c(cv, self.num[n][0], xx + 23, cy - 1)

    def frame(self, t: float) -> torch.Tensor:
        cx = self.cx
        cv = self.bg.clone()
        i, png, te = cx.ego_i(t), cx.png(t), cx.ego_end()
        self._head(cv, t)
        kc = ease(seg(t, cx.tC, 0.45)) * (1 - ease(seg(t, te - 0.15, 0.5)))       # 1 — три плитки: Егор, подпись, экран
        # --- плитка Егора ---
        if i is not None:
            x, y, w, h = self.BIG
            if t < cx.tB:
                k = 1 - seg(t, cx.tB - 0.2, 0.2)
                self._tile(cv, self.BIG, self.ego_tile(i, w, h, 1.0, 60), op=k, sc=0.97 + 0.03 * k)
            elif t < cx.tOut:
                k = back(seg(t, cx.tC + 0.1, 0.4), 1.2)
                o = seg(t, cx.tC + 0.1, 0.2) * (1 - seg(t, te - 0.2, 0.2))
                x, y, w, h = self.E_TOP
                self._tile(cv, (x, y - (1 - k) * 70, w, h), self.ego_tile(i, w, h, 0.75, 60), op=o)
            else:
                k = back(seg(t, cx.tOut + 0.05, 0.45), 1.3)
                self._tile(cv, self.BIG, self.ego_tile(i, w, h, 1.0, 20), op=seg(t, cx.tOut + 0.05, 0.2), sc=0.92 + 0.08 * k)
        # --- плитка экрана ---
        if png is not None and t < cx.tOut + 0.25:
            rect = lrect(self.BIG, self.S_BOT, kc)
            if t < cx.tC:
                k = back(seg(t, cx.tB, 0.4), 1.1)
                op, sc, bands, y0 = seg(t, cx.tB, 0.18), 0.95 + 0.05 * k, [(1040, 2088)], 1040
            else:
                op, sc = 1 - seg(t, cx.tOut, 0.25), 1.0
                y0 = 133 + 487 * kc if t < cx.tTap else 150 if t < cx.tLoad else 132
                bands = [(y0, 2088)] if t < cx.tTap else [(150, 580), (1375, 2088)] if t < cx.tLoad and kc > 0.5 else [(y0, 2088)]
            x, y, w, h = (int(round(v)) for v in rect)
            self._tile(cv, (x, y, w, h), cx.ph.bands(png, w, h, bands), op=op, sc=sc)
            kx = w / E.SW
            if cx.tC <= t < cx.tType:
                E.tap(cv, self.ring, x + 482 * kx, y + (890 - y0) * kx, t, cx.tTap - 0.42)
            E.tap(cv, self.ring, x + 880 * kx, y + (255 - 150) * kx, t, cx.tBtn - 0.05)
        # --- подпись ---
        rect = lrect(self.CAP, self.CAP_M, kc)
        self._card(cv, rect)
        x, y, w, h = rect
        o = abs(2 * kc - 1) ** 0.5 if 0 < kc < 1 else 1.0
        if kc > 0.5:
            self.caps_m.draw(cv, t, 540, y + h / 2, o)
        elif i is None and png is not None and t < cx.tOut:                 # телефон во весь экран — слева карточка Егора
            th = self.thumb(196)
            put(cv, th, x + 86, y + 51, E.rr(196, 196, 44), o)
            stroke(cv, x + 86, y + 51, 196, 196, 44, WHITE, 3, 0.9 * o)
            self.caps_side.draw(cv, t, x + 86 + 196 + 26 + 300, y + h / 2, o)
        else:
            self.caps.draw(cv, t, 540, y + h / 2, o)
        if t < cx.tB:
            self.tag(cv, self.tagspr, t, 140, 1060)
        return cv


# ======================= 3. УРОК =======================
class Course(Look):
    name = "course"
    WIN = (70, 462, 940, 790)
    R = 44
    STEPS = ["ya.ru", "вопрос", "«Найти»"]

    def setup(self):
        cx = self.cx
        paper = {"cream": (236, 240, 247)}.get(self.wall, (246, 242, 234))
        self.paper = paper
        self.bg = E.bg_light(paper, tuple(int(v * 0.94) for v in paper), cy=0.2, gain=0.5)
        self.ui = RED if self.wall in ("red", "yellow", "cream") else self.c2
        self.ink2 = (118, 114, 108)
        self.chip = E.Sprite(E.pill_im("КУРС ПО ИИ", "display-bold", 34, WHITE, self.ui, padx=24, pady=12))
        self.meta = E.text(f"1 урок · {round(cx.tEnd / cx.speed)} секунд", name="text-medium", px=32, fill=self.ink2, pad=6)
        self.title = E.text("Как пользоваться ИИ", name="display-heavy", px=fit_px(["Как пользоваться ИИ"], "display-heavy", 800, 76), fill=BLACK, pad=6)
        self.caps = E.Caps(cx, px=62, fill=BLACK, acc=self.ui, sh=0.0)
        self.tagspr = self.name_tag()
        d = 50
        self.st_todo = E.Sprite(E.ring_im(d, (176, 170, 160), 5))
        self.st_act = E.Sprite(E.ring_im(d, self.ui, 7))
        self.st_done = E.Sprite(E.check_im(d, BLACK, WHITE))
        self.lbl = [(E.text(s, name="text-medium", px=34, fill=self.ink2, pad=6), E.text(s, name="text-bold", px=34, fill=BLACK, pad=6)) for s in self.STEPS]
        self.num = [E.text(str(n + 1), name="text-bold", px=26, fill=(150, 144, 134), pad=4) for n in range(3)]
        self.times: dict = {}
        self.tot = E.text(self._mmss(cx.tEnd / cx.speed), name="text-bold", px=30, fill=self.ink2, pad=6)
        self.stamp = E.Sprite(self._stamp())
        self.t_steps = [(11.3, cx.tC), (16.48, cx.tFind), (cx.tFind, cx.tAns + 0.4)]

    @staticmethod
    def _mmss(s: float) -> str:
        return f"{int(s) // 60}:{int(s) % 60:02d}"

    def _stamp(self) -> Image.Image:
        ss = 3
        f = E.fnt("display-heavy", 58 * ss)
        f2 = E.fnt("text-bold", 24 * ss)
        w, h = 470 * ss, 190 * ss
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((6 * ss, 6 * ss, w - 6 * ss, h - 6 * ss), radius=26 * ss, fill=tuple(self.ui) + (255,))
        d.rounded_rectangle((18 * ss, 18 * ss, w - 18 * ss, h - 18 * ss), radius=16 * ss, outline=WHITE + (255,), width=3 * ss)
        t1, t2 = "КУРС ПРОЙДЕН", "теперь вы умеете пользоваться ИИ"
        d.text(((w - f.getlength(t1)) / 2, 34 * ss), t1, font=f, fill=WHITE + (255,))
        d.text(((w - f2.getlength(t2)) / 2, 118 * ss), t2, font=f2, fill=WHITE + (255,))
        return im.resize((w // ss, h // ss), Image.LANCZOS).rotate(6, expand=True, resample=Image.BICUBIC)

    def sfx(self):
        cx = self.cx
        return [(b, "tick") for _, b in self.t_steps] + [(cx.tOut + 1.12, "pop")]

    def _header(self, cv, t):
        blit(cv, self.chip, 140, 204)
        blit(cv, self.meta, 940 - self.meta.w + 6, 214)
        blit(cv, self.title, 134, 268)
        xs = [140, 406, 700]
        y = 380
        fill(cv, 140 + 25, y + 23, 800 - 50, 4, 2, (214, 208, 198))
        for n, (x, (a, b)) in enumerate(zip(xs, self.t_steps)):
            lab = self.lbl[n]
            fill(cv, x - 12, y - 6, 50 + 14 + lab[0].w + 8 + 24, 62, 20, self.paper)
            if t >= b:
                blit_c(cv, self.st_done, x + 25, y + 25, 0.6 + 0.4 * back(seg(t, b, 0.3), 2.2))
                blit(cv, lab[1], x + 50 + 8, y + 2)
            elif t >= a:
                blit_c(cv, self.st_act, x + 25, y + 25, 1 + 0.06 * math.sin((t - a) * 7))
                blit_c(cv, self.num[n], x + 25, y + 24)
                blit(cv, lab[1], x + 50 + 8, y + 2)
            else:
                blit(cv, self.st_todo, x, y)
                blit_c(cv, self.num[n], x + 25, y + 24)
                blit(cv, lab[0], x + 50 + 8, y + 2)

    def frame(self, t: float) -> torch.Tensor:
        cx = self.cx
        cv = self.bg.clone()
        self._header(cv, t)
        x, y, w, h = self.WIN
        i, png, te = cx.ego_i(t), cx.png(t), cx.ego_end()
        shadow(cv, x, y, w, h, self.R, blur=56, a=0.3, dy=26)
        split = cx.tC + 0.1 <= t < te
        HT = 430
        if i is not None and not split:
            win = self.ego_tile(i, w, h, 1.0, 40 if t < cx.tB else 4)
        elif split and i is not None:
            k = ease(seg(t, cx.tC + 0.1, 0.4)) * (1 - ease(seg(t, te - 0.3, 0.3)))
            ht = int(round(HT * k))
            bands = [(133 + 487 * k, 2088)] if t < cx.tTap else [(150, 2088)]
            if ht > 8:
                top = self.ego_tile(i, w, HT, 0.8, 70)
                win = torch.cat([top[HT - ht:], cx.ph.bands(png, w, h - ht, bands)], 0)
                win[ht - 2:ht + 2] = 16
            else:
                win = cx.ph.bands(png, w, h, bands)
        elif png is not None:
            win = cx.ph.bands(png, w, h, [(1040, 2088)] if t < cx.tC else [(133, 2088)] if t < cx.tTap else [(150 if t < cx.tLoad else 132, 2088)])
        else:
            win = E.backdrop(w, h, self.c1, self.c2)
        put(cv, win, x, y, E.rr(w, h, self.R))
        if split:
            kx = w / E.SW
            k = ease(seg(t, cx.tC + 0.1, 0.4)) * (1 - ease(seg(t, te - 0.3, 0.3)))
            ht = int(round(HT * k))
            if t < cx.tType:
                E.tap(cv, self.ring, x + 482 * kx, y + ht + (890 - 620) * kx, t, cx.tTap - 0.42)
            E.tap(cv, self.ring, x + 880 * kx, y + ht + (255 - 150) * kx, t, cx.tBtn - 0.05)
        elif png is not None:
            E.tap(cv, self.ring, x + 880 * w / E.SW, y + (255 - 150) * w / E.SW, t, cx.tBtn - 0.05)
        # полоса времени урока под окном
        by = y + h + 44
        sec = int(t / cx.speed)
        if sec not in self.times:
            self.times[sec] = E.text(self._mmss(sec), name="text-bold", px=30, fill=BLACK, pad=6)
        blit(cv, self.times[sec], 140 - 6, by - 24)
        blit(cv, self.tot, 940 - self.tot.w + 6, by - 24)
        bx, bw = 232, 616
        fill(cv, bx, by - 5, bw, 10, 5, (214, 208, 198))
        p = t / cx.tEnd
        fill(cv, bx, by - 5, max(10, bw * p), 10, 5, self.ui)
        shadow(cv, bx + bw * p - 13, by - 13, 26, 26, 13, blur=16, a=0.3, dy=4)
        fill(cv, bx + bw * p - 13, by - 13, 26, 26, 13, WHITE)
        fill(cv, bx + bw * p - 8, by - 8, 16, 16, 8, self.ui)
        if t < cx.tB:
            self.tag(cv, self.tagspr, t, 140, y + h - 150)
        self.caps.draw(cv, t, 540, 1440)
        ts = cx.tOut + 1.1
        if t >= ts:
            k = seg(t, ts, 0.22)
            blit_c(cv, self.stamp, 540, y + h - 150, 1.9 - 0.9 * eout(k), cl(k * 3))
        return cv


# ======================= 4. СКРИНКАСТ =======================
class Cast(Look):
    name = "cast"
    WIN = (60, 330, 960, 1010)
    H_C = 830                                    # высота окна, пока Егор в кадре: под окном — его карточка и подпись
    R = 54
    TRI = {"red": [(255, 96, 40), (255, 190, 60), (150, 40, 120)], "yellow": [(255, 190, 40), (255, 110, 60), (90, 60, 200)],
           "violet": [(140, 100, 255), (255, 110, 190), (50, 130, 255)], "sky": [(60, 150, 255), (120, 90, 255), (40, 210, 200)],
           "cream": [(255, 170, 120), (255, 120, 150), (120, 110, 255)], "mint": [(40, 200, 160), (60, 140, 255), (200, 230, 90)],
           "pink": [(255, 110, 170), (160, 90, 255), (255, 170, 80)]}

    def setup(self):
        cx = self.cx
        self.mesh = E.Mesh((22, 16, 44), self.TRI[self.wall], seed=cx.seed + 5, speed=1.0)
        self.caps = E.Caps(cx, px=64, fill=WHITE, acc=YEL, sh=0.6)
        self.caps_side = E.Caps(cx, px=52, fill=WHITE, acc=YEL, sh=0.6, maxw=520)
        self.tagspr = self.name_tag()
        self.pill_txt = E.text("Курс по ИИ · урок 1", name="text-bold", px=34, fill=WHITE, sh=0.45, pad=14)
        o = cx
        # камера по экрану: (время, x центра, верхняя строка, приближение, длительность перехода)
        self.cam = [(o.tB, 482, 1053, 1.0, 0.0), (o.tB + 1.0, 440, 1003, 1.12, 0.9), (o.tC, 482, 133, 1.0, 0.0), (16.75, 482, 480, 1.22, 0.6),
                    (o.tTap, 482, 130, 1.0, 0.0), (o.tLoad + 0.1, 482, 133, 1.0, 0.0), (o.tFull + 0.3, 482, 150, 1.04, 2.4)]

    def _cam(self, t):
        cur = self.cam[0][1:4]
        for tt, x, y, z, d in self.cam:
            if t < tt - d:
                break
            if d <= 0:
                if t >= tt:
                    cur = (x, y, z)
            else:
                cur = lrect(cur, (x, y, z), ease(seg(t, tt - d, d)))
        return cur

    def frame(self, t: float) -> torch.Tensor:
        cx = self.cx
        cv = self.mesh.at(t)
        x, y, w, h0 = self.WIN
        i, png, te = cx.ego_i(t), cx.png(t), cx.ego_end()
        kc = ease(seg(t, cx.tC, 0.4)) * (1 - ease(seg(t, te - 0.15, 0.45)))
        h = int(round(h0 - (h0 - self.H_C) * kc))
        pw = self.pill_txt.w
        fill(cv, 540 - pw / 2 - 6, 214, pw + 12, 74, 37, WHITE, 0.16)
        stroke(cv, 540 - pw / 2 - 6, 214, pw + 12, 74, 37, WHITE, 2, 0.4)
        blit(cv, self.pill_txt, 540 - pw / 2, 214 + 2)
        shadow(cv, x, y, w, h, self.R, blur=64, a=0.46, dy=30)
        if png is None or t >= cx.tOut - 0.05:
            if i is not None:
                if t < cx.tB:
                    put(cv, self.ego_tile(i, w, h, 1.0, 30), x, y, E.rr(w, h, self.R))
                else:
                    k = back(seg(t, cx.tOut + 0.05, 0.4), 1.2)
                    put(cv, self.ego_tile(i, w, h, 1.0, 0), x, y + (1 - k) * 50, E.rr(w, h, self.R), seg(t, cx.tOut + 0.05, 0.2))
        if png is not None and t < cx.tOut + 0.25:
            cxs, ytop, z = self._cam(t)
            kz = w / E.SW * z
            cys = ytop + h / kz / 2
            win = cx.ph.zoom(png, w, h, cxs, cys, z)
            op = seg(t, cx.tB, 0.2) if t < cx.tC else 1 - seg(t, cx.tOut - 0.05, 0.3)
            if t < cx.tB + 0.3:
                j = min(E.NFR - 1, int((cx.tB - 0.05) * E.SRC_FPS))
                put(cv, self.ego_tile(j, w, h, 1.0, 30), x, y, E.rr(w, h, self.R))
            put(cv, win, x, y, E.rr(w, h, self.R), op)
            x0 = min(max(0.0, cxs - w / kz / 2), E.SW - w / kz)
            y0 = min(max(0.0, cys - h / kz / 2), max(0.0, E.SH - h / kz))
            if cx.tC <= t < cx.tType:
                E.tap(cv, self.ring, x + (482 - x0) * kz, y + (890 - y0) * kz, t, cx.tTap - 0.42)
            E.tap(cv, self.ring, x + (880 - x0) * kz, y + (255 - y0) * kz, t, cx.tBtn - 0.05)
        stroke(cv, x, y, w, h, self.R, WHITE, 2, 0.22)
        if i is not None and cx.tC + 0.1 <= t < te:                         # Егор в своей карточке под окном, подпись — справа от него
            k = back(seg(t, cx.tC + 0.2, 0.4), 1.4) * (1 - seg(t, te - 0.2, 0.2))
            bw, bh = 280, 316
            bx, by = x, y + self.H_C + 24
            if k > 0.02:
                img = self.ego_tile(i, bw, bh, 0.56, 60)
                w2, h2 = max(8, int(bw * (0.6 + 0.4 * k))), max(8, int(bh * (0.6 + 0.4 * k)))
                if (w2, h2) != (bw, bh):
                    img = torch.nn.functional.interpolate(img.permute(2, 0, 1)[None].float(), size=(h2, w2), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
                xx, yy = bx + (bw - w2) / 2, by + (bh - h2) / 2
                o = cl(k * 1.4)
                shadow(cv, xx, yy, w2, h2, 40, blur=40, a=0.5 * o, dy=18)
                put(cv, img, xx, yy, E.rr(w2, h2, 40), o)
                stroke(cv, xx, yy, w2, h2, 40, WHITE, 5, o)
        if t < cx.tB:
            self.tag(cv, self.tagspr, t, 140, y + h - 150)
        o = abs(2 * kc - 1) ** 0.5 if 0 < kc < 1 else 1.0
        if kc > 0.5:
            self.caps_side.draw(cv, t, 660, y + self.H_C + 24 + 158, o)
        else:
            self.caps.draw(cv, t, 540, 1440, o)
        return cv


# ---------- общее для новых макетов ----------
_GL: dict = {}


def glow_add(cv: torch.Tensor, cx: float, cy: float, rx: float, ry: float, col, a: float) -> None:
    """Мягкое свечение (прибавляется к кадру): овал rx×ry вокруг (cx, cy)."""
    w, h = int(rx * 2.6), int(ry * 2.6)
    key = (w // 16, h // 16)
    m = _GL.get(key)
    if m is None:
        if len(_GL) > 40:
            _GL.clear()
        y = torch.linspace(-1.3, 1.3, max(4, h // 8), device=DEV)[:, None]
        x = torch.linspace(-1.3, 1.3, max(4, w // 8), device=DEV)[None, :]
        m = torch.exp(-(x * x + y * y) * 2.3)
        m = F.interpolate(m[None, None], size=(h, w), mode="bilinear", align_corners=False)[0, 0].half()
        _GL[key] = m
    h, w = m.shape
    x, y = int(round(cx - w / 2)), int(round(cy - h / 2))
    c = E._clip(x, y, w, h)
    if c and a > 0:
        x0, y0, x1, y1 = c
        cv[y0:y1, x0:x1] = (cv[y0:y1, x0:x1] + torch.tensor(col, device=DEV, dtype=cv.dtype) * (m[y0 - y:y1 - y, x0 - x:x1 - x] * a)[..., None]).clamp(max=255)


def blit_rot(cv: torch.Tensor, s: E.Sprite, cx: float, cy: float, ang: float, sc: float = 1.0, op: float = 1.0) -> None:
    """Спрайт по центру (cx, cy), повёрнутый на ang радиан."""
    n = int(round(max(s.w, s.h) * sc))
    if n < 4 or op <= 0:
        return
    t = torch.cat([s.rgb, s.a[..., None]], -1).permute(2, 0, 1)[None].float()
    co, si = math.cos(ang), math.sin(ang)
    g = F.affine_grid(torch.tensor([[[co, -si, 0.0], [si, co, 0.0]]], device=DEV), (1, 4, n, n), align_corners=False)
    o = F.grid_sample(t, g, mode="bilinear", padding_mode="zeros", align_corners=False)[0]
    x, y = int(round(cx - n / 2)), int(round(cy - n / 2))
    c = E._clip(x, y, n, n)
    if c:
        x0, y0, x1, y1 = c
        a = (o[3, y0 - y:y1 - y, x0 - x:x1 - x] * op)[..., None].half()
        cv[y0:y1, x0:x1] = cv[y0:y1, x0:x1] * (1 - a) + (o[:3, y0 - y:y1 - y, x0 - x:x1 - x].permute(1, 2, 0) * op).half()


def _mask(s: str, f, pad: int, sw: int = 0) -> Image.Image:
    asc, desc = f.getmetrics()
    m = Image.new("L", (int(f.getlength(s)) + 2 * pad, asc + desc + 2 * pad), 0)
    ImageDraw.Draw(m).text((pad, pad), s, font=f, fill=255, stroke_width=sw, stroke_fill=255)
    return m


def _solid(m: Image.Image, col, k: float = 1.0) -> Image.Image:
    im = Image.new("RGBA", m.size, tuple(col) + (0,))
    im.putalpha(m.point(lambda v: min(255, int(v * k))) if k != 1 else m)
    return im


def neon_im(s: str, px: int, col, glow, fill: float = 0.0) -> Image.Image:
    """Неоновая вывеска: буквы — чёткие трубки по контуру (цвет col, раскалённая светлая сердцевина), узкое и широкое свечение
    цвета glow. fill — слабая заливка букв тем же цветом (0 — только трубки)."""
    f = E.fnt("display-heavy", px)
    pad, sw = 96, max(6, round(px / 21))
    inner = _mask(s, f, pad)
    tube = ImageChops.subtract(_mask(s, f, pad, sw), inner)
    core = ImageChops.subtract(_mask(s, f, pad, max(2, round(sw * 0.70))), _mask(s, f, pad, max(1, round(sw * 0.30))))
    im = _solid(tube.filter(ImageFilter.GaussianBlur(30)), glow, 2.6)             # широкий ореол
    im = Image.alpha_composite(im, _solid(tube.filter(ImageFilter.GaussianBlur(9)), glow, 1.25))   # ближний свет
    if fill > 0:
        im = Image.alpha_composite(im, _solid(inner, col, fill))
    im = Image.alpha_composite(im, _solid(tube, col))
    hot = tuple(min(255, int(v * 0.16 + 255 * 0.84)) for v in col)
    return Image.alpha_composite(im, _solid(core.filter(ImageFilter.GaussianBlur(0.7)), hot, 1.15))


def block_im(s: str, px: int, col, dark) -> Image.Image:
    """Афишная надпись: тёмная обводка и жёсткая тень со сдвигом."""
    f = E.fnt("display-heavy", px)
    sw, off, pad = max(4, px // 26), max(6, px // 13), 40
    m0, m1 = _mask(s, f, pad), _mask(s, f, pad, sw)
    im = Image.new("RGBA", (m0.width + off, m0.height + off), (0, 0, 0, 0))
    for k in range(off, -1, -2):
        im.alpha_composite(_solid(m1, dark), (k, k))
    im.alpha_composite(_solid(m0, col), (0, 0))
    return im


def badge_im(txt: str, d: int, bg, fg, mid: str, midcol) -> Image.Image:
    """Круглая наклейка: текст по кругу и крупные буквы в центре."""
    ss = 4
    n = d * ss
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse((0, 0, n - 1, n - 1), fill=tuple(bg) + (255,))
    rad = n * 0.39
    px = int(d * 0.15 * ss)
    while px > 20 and sum(E.fnt("text-bold", px).getlength(c) for c in txt) > 2 * math.pi * rad * 0.97:
        px -= 2
    f = E.fnt("text-bold", px)
    total = sum(f.getlength(c) for c in txt)
    asc, desc = f.getmetrics()
    ang = 0.0
    for ch in txt:
        wch = f.getlength(ch)
        a = (ang + wch / 2) / total * 360
        g = Image.new("RGBA", (int(wch) + 12, asc + desc), (0, 0, 0, 0))
        ImageDraw.Draw(g).text((6, 0), ch, font=f, fill=tuple(fg) + (255,))
        g = g.rotate(-a, resample=Image.BICUBIC, expand=True)
        x, y = n / 2 + rad * math.sin(math.radians(a)), n / 2 - rad * math.cos(math.radians(a))
        im.alpha_composite(g, (int(x - g.width / 2), int(y - g.height / 2)))
        ang += wch
    if mid:
        f2 = E.fnt("display-heavy", int(d * 0.36 * ss))
        box = dr.textbbox((0, 0), mid, font=f2)
        dr.text((n / 2 - (box[0] + box[2]) / 2, n / 2 - (box[1] + box[3]) / 2), mid, font=f2, fill=tuple(midcol) + (255,))
    return im.resize((d, d), Image.LANCZOS)


# ======================= СЦЕНА (тёмная, прожектор, неон) =======================
class Spot(Studio):
    name = "spot"
    EGO_SH = 0.0

    def setup(self):
        cx = self.cx
        c1 = self.c1
        self.lite = tuple(min(255, int(v * 0.5 + 255 * 0.5)) for v in c1)
        self.hot = tuple(min(255, int(v * 0.86 + 255 * 0.14)) for v in c1)
        self.RIM = (self.lite, 0.6)
        x, y = E._grid()
        yy = y[..., None]
        base = (torch.tensor((14.0, 14.0, 19.0), device=DEV) * (1 - yy) + torch.tensor((5.0, 5.0, 8.0), device=DEV) * yy).expand(H, W, 3).clone()
        hw = 120 + y * H * 0.40                                             # луч прожектора сверху
        beam = torch.exp(-(((x * W - 540) / hw) ** 2) * 2.2) * (1 - y * 0.95).clamp(0, 1) ** 1.25 * 0.10
        base = base + torch.tensor(self.lite, device=DEV, dtype=torch.float32) * beam[..., None]
        self.GUP = 250                                                     # на столько свет поднимается за головой у стойки
        yg = (torch.arange(H + self.GUP, device=DEV, dtype=torch.float32)[:, None] + 0.5) / H
        d = torch.sqrt(((x - 0.5) * W / H / 0.56) ** 2 + ((yg - 0.475) / 0.37) ** 2)
        glow = torch.tensor(c1, device=DEV, dtype=torch.float32) * (torch.exp(-d * d * 2.5) * 0.88)[..., None]
        self.bg, self.glow = E._dither(base).half(), glow.half()
        self.caps = E.Caps(cx, px=64, fill=WHITE, acc=self.lite, sh=0.7)
        self.caps_top = E.Caps(cx, px=60, fill=WHITE, acc=self.lite, sh=0.6)
        self.tagspr = self.name_tag()
        o = cx.tOut
        self.hero = [self._hero(["ИИ — ЭТО", "СЛОЖНО?"], 0.12, 3.86, {1}), self._hero(["КУРС", "ПО ИИ"], 3.94, 9.78, {0}),
                     self._hero(["ПОГНАЛИ!"], 9.84, 11.45, {0}), self._hero(["ПОЗДРАВЛЯЮ!"], o + 0.12, o + 1.02, {0}),
                     self._hero(["КУРС", "ПРОЙДЕН"], o + 1.06, cx.tEnd + 1, {1})]
        yv = torch.linspace(0, 1, 1000, device=DEV)[:, None, None]             # край сцены: чёрный, со светящейся кромкой
        desk = (torch.tensor((17.0, 17.0, 23.0), device=DEV) * (1 - yv) + torch.tensor((5.0, 5.0, 8.0), device=DEV) * yv).expand(1000, W, 3).clone()
        desk[6:150] += torch.tensor(c1, device=DEV, dtype=torch.float32) * (torch.linspace(1, 0, 144, device=DEV) ** 2.2 * 0.34)[:, None, None]
        desk[:6] = torch.tensor(self.lite, device=DEV, dtype=torch.float32)
        self.desk = desk.half()

    def _hero(self, lines, t0, t1, solid):
        px = fit_px(lines, "display-heavy", 748, 176)
        spr = [E.Sprite(neon_im(s, px, self.acc, self.acc, 0.14) if i in solid else neon_im(s, px, self.lite, self.hot)) for i, s in enumerate(lines)]
        step = int(px * 1.0)
        base = 612 - 30 - int(px * 0.3) - step * (len(lines) - 1)
        return t0, t1, [(s, base + i * step - px * 0.4) for i, s in enumerate(spr)]

    def paint_bg(self, t):
        cx = self.cx
        kd = ease(seg(t, cx.tC, 0.3)) * (1 - ease(seg(t, cx.ego_end() - 0.05, 0.5)))
        o = int(round(self.GUP * kd))
        return self.bg + self.glow[o:o + H] * (0.93 + 0.07 * math.sin(t * 1.9))

    def paint_hero(self, cv, t):
        for t0, t1, rows in self.hero:                                    # вывеска загорается: пара коротких миганий
            if t0 <= t < t1:
                for j, (spr, cy) in enumerate(rows):
                    a = t0 + j * 0.12
                    dt = t - a
                    if dt < 0:
                        continue
                    op = 0.3 if 0.07 <= dt < 0.12 else 0.55 if 0.19 <= dt < 0.23 else 1.0
                    op *= seg(t, a, 0.05) * (1 - seg(t, t1 - 0.12, 0.12)) * (0.965 + 0.035 * math.sin(t * 7.0 + j * 2.1))
                    blit_c(cv, spr, 540, cy, 1.0, op)

    def paint_front(self, cv, t, kd):
        if kd > 0.001:
            dy = int(round(H - (H - self.DESK) * kd))
            glow_add(cv, 540, dy - 6, 560, 46, self.c1, 0.5 * kd)             # свет от кромки сцены
            cv[dy:] = self.desk[:H - dy]

    def phone_back(self, cv, t, sc, top):
        glow_add(cv, 540, top + E.SH * sc * 0.36, 430 * sc / 0.73, 640 * sc / 0.73, self.c1, 0.30)   # экран светит на сцену


# ======================= АФИША (круг, наклейка, жёсткая тень) =======================
DISC = {"red": (255, 214, 40), "yellow": (252, 63, 29), "violet": (255, 198, 62), "sky": (255, 221, 45), "cream": (252, 63, 29),
        "mint": (255, 226, 70), "pink": (255, 244, 226)}


class Poster(Studio):
    name = "poster"
    E_TOP, DESK, HILL_R = 262, 985, 3000
    DARK = (22, 20, 26)

    def setup(self):
        cx = self.cx
        self.dc = DISC[self.wall]
        self.dcol = torch.tensor(self.dc, device=DEV, dtype=torch.float32)
        self.bg = E.bg_light(self.c1, self.c2, cy=0.42, gain=0.10)
        self.caps = E.Caps(cx, px=64, fill=WHITE, acc=YEL, sh=0.62)
        self.caps_top = E.Caps(cx, px=60, fill=self.ink, acc=self.acc, sh=0.0 if self.ink == BLACK else 0.3)
        self.tagspr = self.name_tag()
        o, te = cx.tOut, cx.ego_end()
        self.hero = [self._hero(["ИИ — ЭТО", "СЛОЖНО?"], 0.12, 3.86, {1}), self._hero(["КУРС", "ПО ИИ"], 3.94, 9.78, {0}),
                     self._hero(["ПОГНАЛИ!"], 9.84, 11.45, set()), self._hero(["ПОЗДРАВЛЯЮ!"], o + 0.12, o + 1.02, set()),
                     self._hero(["КУРС", "ПРОЙДЕН"], o + 1.06, cx.tEnd + 1, {1})]
        self.gx = torch.arange(W, device=DEV, dtype=torch.float32)[None, :] + 0.5
        self.gy = torch.arange(H, device=DEV, dtype=torch.float32)[:, None] + 0.5
        # круг: за головой → за телефоном → за головой (пока телефон в руках) → за телефоном → за головой
        self.keys = [(0.0, (800.0, 455.0)), (cx.tB - 0.12, (1040.0, 545.0)), (cx.tC + 0.05, (575.0, 372.0)), (te - 0.3, (1040.0, 545.0)),
                     (o - 0.12, (905.0, 455.0))]
        self.badge = E.Sprite(badge_im("КУРС ПО ИИ • УРОК 1 • ", 216, self.DARK, WHITE, "", WHITE))
        self.badge_mid = E.text("ИИ", name="display-heavy", px=78, fill=self.dc if self.dc != (255, 244, 226) else YEL, pad=8)

    def _hero(self, lines, t0, t1, hot):
        px = fit_px(lines, "display-heavy", 750, 178)
        spr = [E.Sprite(block_im(s, px, self.dc if i in hot else WHITE, self.DARK)) for i, s in enumerate(lines)]
        step = int(px * 0.96)
        base = 612 - 30 - int(px * 0.3) - step * (len(lines) - 1)
        return t0, t1, [(s, base + i * step - px * 0.4) for i, s in enumerate(spr)]

    def _circle(self, cy, r, y0=0):
        a, b = max(y0, int(cy - r - 2)), min(H, int(cy + r + 2))
        if b <= a:
            return None
        m = (r - torch.sqrt((self.gx - 540) ** 2 + (self.gy[a:b] - cy) ** 2) + 0.5).clamp(0, 1)[..., None]
        return a, b, m

    def paint_bg(self, t):
        cv = self.bg.clone()
        cur = self.keys[0][1]
        for t0, p in self.keys[1:]:
            cur = lrect(cur, p, ease(seg(t, t0, 0.5)))
        cy, r = cur
        r *= back(seg(t, 0.0, 0.5), 1.5)
        c = self._circle(cy, r)
        if c:
            a, b, m = c
            cv[a:b] = (cv[a:b] * (1 - m) + self.dcol * m).half()
        return cv

    def paint_front(self, cv, t, kd):
        if kd > 0.001:                                                    # холм того же цвета, что круг: Егор стоит за ним
            top = H - (H - self.DESK) * kd
            c = self._circle(top + self.HILL_R, self.HILL_R, y0=max(0, int(top) - 2))
            if c:
                a, b, m = c
                sh = 1 - 0.26 * ((self.gy[a:b] - top) / (H - self.DESK)).clamp(0, 1)[..., None]
                cv[a:b] = (cv[a:b] * (1 - m) + self.dcol * sh * m).half()

    def paint_over(self, cv, t):
        cx = self.cx
        if 4.2 <= t < cx.tB - 0.1:                                         # наклейка крутится у плеча
            k = back(seg(t, 4.2, 0.4), 2.0) * (1 - seg(t, cx.tB - 0.35, 0.25))
            blit_rot(cv, self.badge, 822, 1232, t * 0.42, 0.6 + 0.4 * k, min(1.0, k * 1.5))
            blit_c(cv, self.badge_mid, 822, 1230, 0.6 + 0.4 * k, min(1.0, k * 1.5))


# ======================= КОМИКС (лучи, точки, Егор-наклейка с белым контуром) =======================
class Pop(Studio):
    name = "pop"
    DARK = (20, 18, 24)
    E_TOP, DESK = 232, 1000
    EGO_SH = 0.0
    OUT = 13                                              # белый контур вокруг Егора, пикс

    def setup(self):
        cx = self.cx
        c1 = torch.tensor(self.c1, device=DEV, dtype=torch.float32)
        self.ca = c1
        self.cb = (c1 * 0.80 + 255 * 0.20) if sum(self.c1) < 600 else c1 * 0.90          # второй тон лучей
        self.dot = torch.tensor(self.c2, device=DEV, dtype=torch.float32) * 0.82
        self.gx = torch.arange(W, device=DEV, dtype=torch.float32)[None, :] + 0.5
        self.gy = torch.arange(H, device=DEV, dtype=torch.float32)[:, None] + 0.5
        dx, dy = self.gx - 540, self.gy - 800
        self.ang = torch.atan2(dy, dx)
        self.rad = torch.sqrt(dx * dx + dy * dy)
        # точки растра: сетка под 45°, размер точки растёт к углам кадра
        u, v = (self.gx + self.gy) / 34.0, (self.gx - self.gy) / 34.0
        d = torch.sqrt((u - torch.floor(u) - 0.5) ** 2 + (v - torch.floor(v) - 0.5) ** 2)
        size = ((self.rad - 620) / 900).clamp(0, 1) * 0.46
        self.dots = ((size - d) * 34 * 0.71 + 0.5).clamp(0, 1)[..., None].half()
        self.vig = (1 - 0.16 * (self.rad / 1300) ** 2).clamp(0.7, 1)[..., None]
        self.caps = E.Caps(cx, px=64, fill=WHITE, acc=YEL, sh=0.62)
        self.caps_top = E.Caps(cx, px=60, fill=self.ink, acc=self.acc, sh=0.0 if self.ink == BLACK else 0.3)
        self.tagspr = self.name_tag()
        o = cx.tOut
        self.hero = [self._hero(["ИИ — ЭТО", "СЛОЖНО?"], 0.12, 3.86, {1}), self._hero(["КУРС", "ПО ИИ"], 3.94, 9.78, {0}),
                     self._hero(["ПОГНАЛИ!"], 9.84, 11.45, {0}), self._hero(["ПОЗДРАВЛЯЮ!"], o + 0.12, o + 1.02, {0}),
                     self._hero(["КУРС", "ПРОЙДЕН"], o + 1.06, cx.tEnd + 1, {1})]
        # нижняя «панель комикса»: чёрная линия и светлая бумага с точками
        paper = torch.tensor((250.0, 244.0, 232.0), device=DEV)
        pan = paper.expand(1000, W, 3).clone()
        uu, vv = (self.gx + self.gy[:1000]) / 26.0, (self.gx - self.gy[:1000]) / 26.0
        dd = torch.sqrt((uu - torch.floor(uu) - 0.5) ** 2 + (vv - torch.floor(vv) - 0.5) ** 2)
        sz = ((self.gy[:1000] - 120) / 800).clamp(0, 1) * 0.40
        m = ((sz - dd) * 26 * 0.71 + 0.5).clamp(0, 1)[..., None]
        pan = pan * (1 - m) + c1 * m
        pan[:10] = torch.tensor(self.DARK, device=DEV, dtype=torch.float32)
        self.desk = pan.half()

    def _hero(self, lines, t0, t1, hot):
        px = fit_px(lines, "display-heavy", 730, 176)
        spr = []
        for i, s in enumerate(lines):
            im = block_im(s, px, YEL if i in hot else WHITE, self.DARK)
            spr.append(E.Sprite(im.rotate(4.5, resample=Image.BICUBIC, expand=True)))
        step = int(px * 0.98)
        base = 612 - 36 - int(px * 0.3) - step * (len(lines) - 1)
        return t0, t1, [(s, base + i * step - px * 0.4) for i, s in enumerate(spr)]

    def paint_bg(self, t):
        k = (torch.sin((self.ang + t * 0.10) * 14) * (self.rad * 0.055 + 1.0)).clamp(-0.5, 0.5) + 0.5      # лучи из-за головы, медленно крутятся
        cv = self.ca * (1 - k[..., None]) + self.cb * k[..., None]
        cv = cv * (1 - self.dots) + self.dot * self.dots
        return (cv * self.vig).half()

    def ego_free(self, cv, i, s, top, op=1.0, ycut=1370, soft=0, cx0=540):
        """Егор-наклейка: белый контур по силуэту и жёсткая тень со сдвигом."""
        cut = self.cx.cut(i)
        y1 = min(ycut, cut if cut is not None else 1e9, (H - top) / s)
        y0 = max(0.0, -top / s)
        w, h = W, int(round((y1 - y0) * s))
        if h < 8:
            return
        x0, x1 = 540 - 540 / s, 540 + 540 / s
        if x0 < 0:                                                          # Егор уже кадра: то же окно и размер, что у остальных макетов
            cw = int(round(1080 * s))                                       # (общий готовый вырез в видеопамяти), поля по бокам — пустые
            rgb, a = self.cx.src.ego(i, (0.0, y0, 1080.0, y1), (cw, h), cut=cut)
            lf = (w - cw) // 2
            rgb, a = F.pad(rgb, (0, 0, lf, w - cw - lf)), F.pad(a, (lf, w - cw - lf))
        else:
            rgb, a = self.cx.src.ego(i, (x0, y0, x1, y1), (w, h), cut=cut)
        y = max(0, min(H - h, int(round(top + y0 * s))))
        r = self.OUT // 2                                                   # считаем в половинном размере: быстрее и край ровнее
        q = F.avg_pool2d(a[None, None].float(), 2)
        hh, ww = q.shape[-2:]
        hole = None
        if y1 > 940:                                                        # щели между рукой и телом (низ пиджака) закрываем цветом пиджака:
            c = F.avg_pool2d(q, 2)                                          # контур идёт только снаружи
            c = F.max_pool2d(F.pad(c, (12, 12, 12, 12), mode="replicate"), 25, stride=1)
            c = -F.max_pool2d(F.pad(-c, (12, 12, 12, 12), mode="replicate"), 25, stride=1)
            c = F.interpolate(c, size=(h, w), mode="bilinear", align_corners=False)[0, 0]
            low = ((torch.linspace(y0, y1, h, device=DEV) - 940) / 50).clamp(0, 1)[:, None]
            hole = ((c - a.float()).clamp(0, 1) * low)
            q = torch.maximum(q, F.avg_pool2d((a.float() + hole).clamp(0, 1)[None, None], 2))
        big = F.max_pool2d(F.pad(q, (r, r, r, r), mode="replicate"), 2 * r + 1, stride=1)        # силуэт, раздутый на OUT
        big = F.avg_pool2d(F.pad(big, (1, 1, 1, 1), mode="replicate"), 3, stride=1)
        big = F.interpolate(big, size=(h, w), mode="bilinear", align_corners=False)[0, 0].clamp(0, 1)
        sh = F.pad(big[None, None], (16, 0, 16, 0))[0, 0, :h, :w]           # тень наклейки: вправо-вниз
        reg = cv[y:y + h].float()
        reg = reg * (1 - 0.34 * op * sh[..., None])
        o = (big * op)[..., None]
        reg = reg * (1 - o) + 255.0 * o
        if hole is not None:
            hh2 = (hole * op)[..., None]
            reg = reg * (1 - hh2) + torch.tensor((23.0, 23.0, 27.0), device=DEV) * hh2
        aa = (a.float() * op)[..., None]
        reg = reg * (1 - aa) + rgb.float() * aa
        if hole is not None:                                                # светлая кайма по краю щели — тоже в цвет пиджака
            fr = (F.max_pool2d(hole[None, None], 9, stride=1, padding=4)[0, 0] * (1 - ((a.float() - 0.75) / 0.25).clamp(0, 1)) * op)[..., None]
            reg = reg * (1 - fr) + torch.tensor((23.0, 23.0, 27.0), device=DEV) * fr
        cv[y:y + h] = reg.half()


LOOKS = {c.name: c for c in (Studio, Spot, Poster, Pop, Bento, Course, Cast)}
