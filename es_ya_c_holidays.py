"""#40 «Праздничный календарь»: отрывной календарь листается до праздника (27→31 декабря), на листке — список дел
«ёлка ✓ подарки ✓ меню ☐» → карточка «отрывается» как листок и открывает Егора → нижняя плашка «Задача на 31 декабря: меню»
→ над телефоном мини-календарь «31 дек · меню ☐», на ответе — галочка → концовка: листок возвращается, все пункты
отмечены, «С наступающим!».
Переменные ролика: праздник (`a["holiday"]`: ny / feb23 / mar8), задача (`a["task"]`: меню, конкурсы, тост, подарок…),
два «уже сделанных» пункта, вопрос под задачу.
"""
from __future__ import annotations

import math

import torch
from PIL import Image, ImageDraw

from es_ya_c_jobs import (BLK, DEV, FPS, H, MUS, RED, W, WHT, YEL, FrameTrack, T, blit, blit_mb, chip_alpha, check_mark, cl,
                          e_back, e_in, e_out, first_src_frame, font, paste_c, rrect, seg, snd, solid, text_img, with_shadow)

HOL = {
    "ny": dict(day="31", month="ДЕКАБРЯ", mon3="дек", wd="четверг", name="НОВЫЙ ГОД", greet="С наступающим!", prev=["27", "28", "29", "30"],
               done=["ёлка", "подарки"], lower="Задача на 31 декабря", snow=True),
    "feb23": dict(day="23", month="ФЕВРАЛЯ", mon3="фев", wd="вторник", name="23 ФЕВРАЛЯ", greet="С праздником!", prev=["19", "20", "21", "22"],
                  done=["открытка", "цветы"], lower="Задача на 23 февраля", snow=True),
    "mar8": dict(day="8", month="МАРТА", mon3="мар", wd="понедельник", name="8 МАРТА", greet="С 8 Марта!", prev=["4", "5", "6", "7"],
                 done=["цветы", "открытка"], lower="Задача на 8 марта", snow=False),
}
PW, PH_ = 760, 1150          # листок с креплением
PCX, PCY = 540, 330 + PH_ // 2  # центр листка в кадре (верх крепления — y 330)
BG = (20, 20, 24)


def page(day: str, month: str, wd: str, full: dict | None = None) -> Image.Image:
    im = Image.new("RGBA", (PW, PH_), (0, 0, 0, 0))
    paper = rrect(PW - 20, PH_ - 120, 18, (250, 248, 243))
    im.alpha_composite(paper, (10, 110))
    d = ImageDraw.Draw(im)
    d.line([(40, 122), (PW - 40, 122)], fill=(215, 212, 205), width=3)  # линия отрыва
    for x in range(40, PW - 40, 22):
        d.ellipse((x - 3, 128 - 3, x + 3, 128 + 3), fill=(225, 222, 215))
    f = font("display-heavy", 400 if len(day) == 2 else 440)
    paste_c(im, text_img(day, f, fill=RED), PW / 2, 370)
    paste_c(im, text_img(month, font("display-heavy", 84), fill=BLK), PW / 2, 600)
    paste_c(im, text_img(wd, font("text-medium", 46), fill=(120, 118, 112)), PW / 2, 668)
    if full:
        pill_t = text_img(full["name"], font("display-heavy", 52), fill=BLK)
        pill = rrect(pill_t.width + 60, 86, 43, YEL)
        paste_c(pill, pill_t, pill.width / 2, 45)
        paste_c(im, pill, PW / 2, 760)
        d.line([(70, 830), (PW - 70, 830)], fill=(225, 222, 215), width=3)
        for i, item in enumerate(full["items"]):
            y = 900 + i * 92
            d.rounded_rectangle((100, y - 30, 160, y + 30), 12, outline=BLK, width=6)
            paste_c(im, text_img(item, font("display-bold", 58), fill=BLK), 0, 0) if False else None
            t = text_img(item, font("display-bold", 58), fill=BLK)
            im.alpha_composite(t, (190, int(y - t.height / 2)))
    return im


def binding() -> Image.Image:
    k = 3
    big = Image.new("RGBA", (PW * k, 150 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((0, 0, PW * k - 1, 130 * k), 26 * k, fill=RED)
    d.rectangle((0, 100 * k, PW * k - 1, 130 * k), fill=(214, 46, 18))
    for x in (PW * 0.3, PW * 0.7):
        X = x * k
        d.ellipse((X - 30 * k, 30 * k, X + 30 * k, 90 * k), fill=(150, 30, 10))
        d.rounded_rectangle((X - 12 * k, 10 * k, X + 12 * k, 140 * k), 12 * k, fill=(205, 205, 210), outline=(120, 120, 126), width=3 * k)
    return big.resize((PW, 150), Image.LANCZOS)


def mini_cal(day: str, mon: str, S: int = 84) -> Image.Image:
    k = 3
    Z = S * k
    im = Image.new("RGBA", (Z, Z), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, Z - 1, Z - 1), int(0.2 * Z), fill=(250, 248, 243))
    d.rounded_rectangle((0, 0, Z - 1, int(0.34 * Z)), int(0.2 * Z), fill=RED)
    d.rectangle((0, int(0.18 * Z), Z - 1, int(0.34 * Z)), fill=RED)
    f1 = font("display-bold", int(0.22 * Z))
    bb = d.textbbox((0, 0), mon.upper(), font=f1)
    d.text((Z / 2 - (bb[0] + bb[2]) / 2, 0.17 * Z - (bb[1] + bb[3]) / 2), mon.upper(), font=f1, fill=WHT)
    f2 = font("display-heavy", int(0.46 * Z))
    bb = d.textbbox((0, 0), day, font=f2)
    d.text((Z / 2 - (bb[0] + bb[2]) / 2, 0.67 * Z - (bb[1] + bb[3]) / 2), day, font=f2, fill=BLK)
    return im.resize((S, S), Image.LANCZOS)


class Hooks:
    music = MUS / "house_614889.mp3"
    music_db = -21
    PRE, POST = 3.0, 1.7

    def __init__(self, a: dict):
        self.a = a
        self.h = HOL[a.get("holiday", "ny")]
        self.task = a.get("task", "меню")
        self.last = None
        h = self.h
        items = list(h["done"]) + [self.task]
        self.L_bind = T(binding())
        self.L_prev = [T(with_shadow(page(d, h["month"], self._wd(d), None), 14, (0, 6), 0.25)) for d in h["prev"]]
        self.L_page = T(with_shadow(page(h["day"], h["month"], h["wd"], dict(name=h["name"], items=items)), 14, (0, 6), 0.25))
        self.pad = (self.L_page.shape[2] - PW) // 2
        tick = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
        ImageDraw.Draw(tick).line([(8, 40), (30, 66), (76, 6)], fill=RED, width=12, joint="curve")
        self.L_tick = T(tick)
        hl = rrect(int(font("display-bold", 58).getlength(self.task)) + 40, 70, 16, (255, 204, 0, 150))
        self.L_hl = T(hl)
        self.hl_w = hl.width
        self.L_greet = T(text_img(h["greet"], font("display-heavy", 76), fill=YEL, shadow=0.5))
        self.L_task = T(text_img("задача — " + self.task.upper(), font("display-heavy", 60), fill=WHT, shadow=0.5))
        # плашки
        lt = text_img(f"{h['lower']}: {self.task}", font("display-bold", 46), fill=BLK)
        bar = rrect(lt.width + 190, 120, 60, WHT)
        paste_c(bar, mini_cal(h["day"], h["mon3"], 84), 70, 60)
        paste_c(bar, lt, 128 + lt.width / 2, 62)
        self.L_lower = T(with_shadow(bar, 18, (0, 10), 0.3))
        ct = text_img(f"{h['day']} {h['mon3']} · {self.task}", font("display-bold", 50), fill=BLK)
        chip = rrect(ct.width + 260, 104, 52, WHT)
        paste_c(chip, mini_cal(h["day"], h["mon3"], 78), 62, 52)
        paste_c(chip, ct, 120 + ct.width / 2, 54)
        bx = 120 + ct.width + 30
        ImageDraw.Draw(chip).rounded_rectangle((bx, 30, bx + 46, 76), 10, outline=BLK, width=5)
        self.box_x = bx + 23 - chip.width / 2
        self.L_chip = T(with_shadow(chip, 16, (0, 8), 0.35))
        self.L_check = T(check_mark(70))
        # снег
        dot = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        ImageDraw.Draw(dot).ellipse((4, 4, 20, 20), fill=(255, 255, 255, 255))
        from PIL import ImageFilter
        self.L_dot = T(dot.filter(ImageFilter.GaussianBlur(2.5)))
        g = torch.Generator().manual_seed(7)
        self.snow = torch.rand(46, 4, generator=g).tolist()
        yy, xx = torch.meshgrid(torch.arange(H, device=DEV, dtype=torch.float32), torch.arange(W, device=DEV, dtype=torch.float32), indexing="ij")
        r = torch.sqrt(((xx - W / 2) / W) ** 2 + ((yy - 900) / H) ** 2)
        glow = torch.clamp(1 - r * 1.6, 0, 1) ** 2
        self.bg = (torch.tensor(BG, device=DEV).float() + glow[..., None] * torch.tensor([70.0, 18, 8], device=DEV)).half()
        del xx, yy, r, glow
        self.src0 = first_src_frame()

    @staticmethod
    def _wd(day: str) -> str:
        return ""

    def _row_y(self, i: int) -> float:
        return PCY - PH_ / 2 + 900 + i * 92

    def card(self, t: float, checks: int = 2, hl: float = 1.0, task_line: bool = True) -> torch.Tensor:
        fr = self.bg.clone()
        if self.h["snow"]:
            for x, y, s, v in self.snow:
                yy = (y * (H + 100) + t * (60 + 90 * v)) % (H + 100) - 50
                xx = x * W + 30 * math.sin(t * 1.3 + y * 9)
                blit(fr, self.L_dot, xx, yy, s=0.5 + s, a=0.25 + 0.35 * v)
        drop = -1300 * (1 - e_back(seg(t, 0.0, 0.34), 1.2))
        cy = PCY + drop
        tears = [0.36, 0.55, 0.71, 0.85]
        # листок праздника снизу, поверх — ещё не оторванные
        blit(fr, self.L_page, PCX, cy)
        if checks >= 0:
            for i in range(min(checks, 3)):
                t0 = 1.3 + 0.2 * i if checks < 9 else -1
                k = seg(t, t0, t0 + 0.14) if t0 > 0 else 1
                if k > 0:
                    blit(fr, self.L_tick, PCX - PW / 2 + 130, cy - PCY + self._row_y(i) - 6, s=0.6 + 0.4 * e_back(k, 3), a=k)
        if hl > 0:
            k = seg(t, 1.75, 2.0) * hl
            if k > 0:
                y = cy - PCY + self._row_y(2)
                x0 = PCX - PW / 2 + 172
                L = self.L_hl[:, :, :max(1, int(self.hl_w * e_out(k)))]
                fr_ = blit(fr, L, x0 + L.shape[2] / 2, y + 4, a=0.9)
                fr = fr_
                # текст пункта поверх маркера
        for i, d in reversed(list(enumerate(self.L_prev))):
            t0 = tears[i]
            k = seg(t, t0, t0 + 0.42)
            if k >= 1:
                continue
            dx, dy, rot = 260 * e_in(k, 1.4), 1300 * e_in(k, 2.2), 28 * e_in(k, 1.2)
            sy = 1 - 0.12 * math.sin(math.pi * cl(k * 2))
            blit(fr, d, PCX + dx, cy + dy, rot=rot, sy=sy, a=1 - seg(k, 0.75, 1))
        blit(fr, self.L_bind, PCX, cy - PH_ / 2 + 75)
        if task_line:
            k = seg(t, 2.0, 2.3)
            blit(fr, self.L_task, 540, 255 + 30 * (1 - e_out(k)), a=e_out(k))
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
            if t < te:
                yield self.card(t)
                continue
            # весь кадр «отрывается» как листок: поворот вокруг левого верхнего угла и падение
            L = self.card(t)
            L4 = torch.cat([L.permute(2, 0, 1), torch.ones(1, H, W, device=DEV, dtype=torch.half)], 0)

            def pos(tt):
                k = e_in(seg(tt, te, self.PRE - 1 / FPS), 2.0)
                r = 32 * k
                rr = math.radians(r)
                cx = 540 * math.cos(rr) - 960 * math.sin(rr)
                cy = 540 * math.sin(rr) + 960 * math.cos(rr) + 2300 * k
                return (cx, cy, r)
            yield blit_mb(self.src0.clone(), L4, pos(t), pos(t + 1 / FPS), n=8)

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
                blit(fr, self.L_check, 540 + self.box_x + 6, cy - 4, s=e_back(k, 2.6), a=a * seg(t, P.t_full - 0.05, P.t_full))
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
            L = self.card(2.2 + t, checks=9 if t > 0.45 else 2, hl=0.0 if t > 0.45 else 1.0, task_line=False)
            if t > 0.45:  # третья галочка рисуется
                k = seg(t, 0.45, 0.6)
                blit(L, self.L_tick, PCX - PW / 2 + 130, self._row_y(2) - 6, s=0.6 + 0.4 * e_back(k, 3), a=k) if k < 1 else None
            k = seg(t, 0.7, 1.0)
            blit(L, self.L_greet, 540, 255, s=0.6 + 0.4 * e_back(k, 2.2), a=e_out(seg(t, 0.7, 0.8)))
            if t < 0.3:
                L4 = torch.cat([L.permute(2, 0, 1), torch.ones(1, H, W, device=DEV, dtype=torch.half)], 0)
                y0 = -(H + 60) * (1 - e_out(seg(t, 0, 0.3), 3))
                y1 = -(H + 60) * (1 - e_out(seg(t + 1 / FPS, 0, 0.3), 3))
                yield blit_mb(last.clone(), L4, (540, 960 + y0), (540, 960 + y1), n=8)
            else:
                yield L

    def extra_sfx(self, P):
        end = P.off + P.t_end
        ev = [(0.0, snd("whoosh", 1)), (0.3, snd("stamp", 2, 0.5))]
        ev += [(t0, snd("rip", 10 + i)) for i, t0 in enumerate([0.36, 0.55, 0.71, 0.85])]
        ev += [(0.95, snd("chime", 3, 0.9)), (1.3, snd("scribble", 4)), (1.5, snd("scribble", 5)), (1.75, snd("pop", 6)),
               (2.0, snd("whoosh", 7, 0.5)), (self.PRE - 0.45, snd("rip", 8, 1.3)), (self.PRE - 0.4, snd("whoosh", 9)),
               (P.off + 2.9, snd("whoosh", 13, 0.5)), (P.off + P.t_full, snd("scribble", 14)),
               (end, snd("whoosh", 15)), (end + 0.45, snd("scribble", 16)), (end + 0.7, snd("chime", 17))]
        return ev
