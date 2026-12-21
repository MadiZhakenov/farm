"""Концепция 13 «Лекция на большой сцене»: зал, LED-экран со слайдами, прожекторы, силуэты зрителей, аплодисменты.
Вставка до: сцена + слайд «Курс по ИИ / Лекция 1 из 1» → наезд камеры в экран-трансляцию → Егор. Поверх основы:
плашка курса, титр лектора, шаги-слайды над телефоном, слайд-вопрос на большом экране. После: отъезд из Егора в зал,
слайд «Спасибо за внимание!», овации.
Переменные ролика: вопрос (= тема лекции), номер/подпись лекции (LECTURE_TAGS), цвет света в зале (TINTS), музыка.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter

import es_ya_core as C
from es_ya_fxkit import (DEV, FPS, H, RED, W, WHT, YEL, applause, blit, ease, ease_back, ease_out, font, soft_shadow, tex,
                         text_img, tw, vignette, window)

ROOT = Path(__file__).resolve().parent
MUSIC = ROOT / "downloads/yt_music_fix_1119/noCID/funk_503900.mp3"
LED = (60, 400, 1020, 940)                    # экран на сцене (960×540)
LW, LH = LED[2] - LED[0], LED[3] - LED[1]
PW, PH = 292, 520                             # окно трансляции с Егором внутри экрана (9:16)
PCX, PCY = 540, (LED[1] + LED[3]) // 2
S_END = H / PH                                # масштаб, при котором окно трансляции = весь кадр
TINTS = [(255, 236, 210), (210, 225, 255), (255, 214, 190)]


def wrap2(words: list[str], f, maxw: int) -> list[str]:
    """Перенос по смыслу: делим на строки, длинное — по балансу ширины."""
    lines, cur = [], ""
    for w_ in words:
        nxt = (cur + " " + w_).strip()
        if tw(nxt, f) <= maxw:
            cur = nxt
        else:
            lines.append(cur); cur = w_
    lines.append(cur)
    return lines


class Hooks:
    music = MUSIC
    music_db = -26

    def __init__(self, a: dict, seed: int = 0):
        self.a, self.seed = a, seed
        self.q = a["q"].strip().rstrip("?") + "?"
        self.tint = torch.tensor(TINTS[seed % len(TINTS)], device=DEV, dtype=torch.half)
        self.last = None
        self._built = False

    # ---------- подготовка графики (один раз) ----------
    def build(self):
        if self._built:
            return
        self._built = True
        self.stage = self._stage_bg()
        self.aud = tex(self._audience())
        self.vig = vignette(0.38)
        # прожекторы: поле углов на 1/4 разрешения
        ys = torch.arange(H // 4, device=DEV).float()[:, None] * 4
        xs = torch.arange(W // 4, device=DEV).float()[None] * 4
        self.spot_src = [(200.0, 150.0), (880.0, 150.0)]
        self.spot_ang = [torch.atan2(xs - sx, ys - sy + 1e-3) for sx, sy in self.spot_src]
        self.spot_fall = [torch.clamp((ys - sy) / 1300, 0, 1) ** 0.6 * torch.clamp(1.25 - (ys - sy) / 1500, 0, 1) for sx, sy in self.spot_src]
        # слайды
        self.led_bg = self._led_bg()
        g = lambda im: tex(im)
        self.sA = [g(text_img("ЛЕКЦИЯ 1 ИЗ 1", font("text-bold", 32), YEL)),
                   g(text_img("Курс по ИИ", font("display-heavy", 132))),
                   g(text_img("Лектор — Егор Свирский", font("text-medium", 32), (200, 200, 205)))]
        fq = font("display-bold", 70)
        self.q_lines = [g(text_img(s, fq, align="l")) for s in wrap2(self.q.split(), fq, 740)]
        pill = Image.new("RGBA", (300, 58), (0, 0, 0, 0))
        d = ImageDraw.Draw(pill); d.rounded_rectangle((0, 0, 299, 57), 14, fill=RED + (255,))
        d.text((150, 29), "ВОПРОС ЛЕКЦИИ", font=font("text-bold", 28), fill=WHT, anchor="mm")
        self.q_pill = g(pill)
        self.sC = [g(text_img(["Спасибо", "за внимание!"], font("display-heavy", 98), spacing=1.02)),
                   g(text_img("Лекция 1 из 1 · пройдена", font("text-bold", 34), YEL))]
        # плашка курса, титр лектора, шаги
        self.bug = g(self._bug())
        self.lower = g(self._lower())
        self.steps = [g(self._step("1", "ШАГ 1 ИЗ 3", "Открываем ya.ru")), g(self._step("2", "ШАГ 2 ИЗ 3", "Пишем вопрос")),
                      g(self._step("3", "ШАГ 3 ИЗ 3", "Нажимаем «Найти»")), g(self._step("✓", "ИТОГ ЛЕКЦИИ", "Ответ — под строкой"))]
        rd = C.Reader(0.0, 0.2)
        self.egor0 = rd.at(0.0).half().clone(); rd.close()
        self.egor0 = self.egor0 * self.vig
        torch.cuda.empty_cache()

    def _stage_bg(self) -> torch.Tensor:
        y = np.linspace(0, 1, H)[:, None, None]
        a = np.array([16, 18, 34]) * (1 - y) + np.array([3, 3, 6]) * y
        a = np.broadcast_to(a, (H, W, 3)).astype(np.float32).copy()
        im = Image.fromarray(a.astype(np.uint8))
        d = ImageDraw.Draw(im)
        for yy in (128, 168):                                   # ферма с приборами
            d.line((0, yy, W, yy), fill=(52, 54, 66), width=5)
        for x in range(0, W, 40):
            d.line((x, 128, x + 40, 168), fill=(40, 42, 52), width=3)
        for x in (200, 540, 880):
            d.ellipse((x - 20, 160, x + 20, 200), fill=(90, 90, 100))
        d.rounded_rectangle((LED[0] - 12, LED[1] - 12, LED[2] + 12, LED[3] + 12), 10, fill=(24, 24, 30))
        for yy in range(960, 1160):                             # пол сцены
            k = (yy - 960) / 200
            d.line((0, yy, W, yy), fill=(int(20 - 8 * k), int(20 - 8 * k), int(28 - 10 * k)))
        d.rectangle((0, 1160, W, 1300), fill=(6, 6, 9))
        glow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(glow).rectangle((0, 1156, W, 1163), fill=255)
        glow = glow.filter(ImageFilter.GaussianBlur(10))
        im.paste(RED, (0, 0), glow.point(lambda v: int(v * 0.8)))
        d.rectangle((0, 1157, W, 1161), fill=RED)
        d.polygon([(800, 1000), (936, 1000), (920, 1240), (816, 1240)], fill=(30, 30, 37))   # трибуна
        d.rectangle((800, 996, 936, 1004), fill=(70, 70, 80))
        d.rectangle((812, 1060, 924, 1070), fill=RED)
        d.line((850, 1000, 826, 930), fill=(80, 80, 88), width=5)
        d.ellipse((816, 918, 834, 936), fill=(40, 40, 46))
        return torch.from_numpy(np.asarray(im)).to(DEV).half()

    def _audience(self) -> Image.Image:
        m = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(m)
        rows = [(1330, 30, 84, 10), (1470, 44, 122, 70), (1680, 66, 186, 30), (1910, 96, 270, 150)]
        for y, r, sp, off in rows:
            for x in range(-off, W + sp, sp):
                d.ellipse((x - r * 0.8, y - r, x + r * 0.8, y + r), fill=255)
                d.ellipse((x - 2.1 * r, y + 0.75 * r, x + 2.1 * r, y + 3.4 * r), fill=255)
        phones = [(300, 1360), (770, 1420)]
        for x, y in phones:                                     # зрители снимают на телефон
            d.line((x + 40, y + 140, x, y + 30), fill=255, width=16)
        rim = Image.fromarray(np.clip(np.asarray(m, np.int16) - np.roll(np.asarray(m, np.int16), 5, 0), 0, 255).astype(np.uint8))
        rim = rim.filter(ImageFilter.GaussianBlur(1.5))
        out = Image.new("RGBA", (W, H), (3, 3, 5, 0))
        out.putalpha(m)
        col = Image.new("RGBA", (W, H), (150, 165, 215, 0)); col.putalpha(rim.point(lambda v: int(v * 0.7)))
        out.alpha_composite(col)
        for x, y in phones:
            g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            gd = ImageDraw.Draw(g)
            gd.rounded_rectangle((x - 22, y - 34, x + 22, y + 34), 8, fill=(205, 215, 255, 255))
            gl = g.filter(ImageFilter.GaussianBlur(14))
            out.alpha_composite(gl); out.alpha_composite(g)
        return out

    def _led_bg(self) -> torch.Tensor:
        y = np.linspace(0, 1, LH)[:, None]
        x = np.linspace(0, 1, LW)[None]
        base = np.zeros((LH, LW, 3), np.float32) + np.array([14, 14, 19])
        blob = np.exp(-(((x - 0.08) / 0.35) ** 2 + ((y - 0.95) / 0.45) ** 2))[..., None]
        base += blob * np.array([150, 40, 20]) * 0.55
        blob2 = np.exp(-(((x - 0.95) / 0.3) ** 2 + ((y - 0.05) / 0.4) ** 2))[..., None]
        base += blob2 * np.array([120, 95, 0]) * 0.25
        return torch.from_numpy(np.clip(base, 0, 255)).to(DEV).half()

    def _bug(self) -> Image.Image:
        im = Image.new("RGBA", (250, 84), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, 249, 83), 16, fill=(0, 0, 0, 120))
        d.ellipse((16, 20, 32, 36), fill=RED + (255,))
        d.text((42, 12), "КУРС ПО ИИ", font=font("text-bold", 27), fill=WHT)
        d.text((18, 46), "Лекция 1 из 1", font=font("text-medium", 24), fill=(225, 225, 230))
        return im

    def _lower(self) -> Image.Image:
        f1, f2 = font("display-bold", 54), font("text-medium", 28)
        t1, t2 = "Егор Свирский", "Тема: " + self.q[0].lower() + self.q[1:]
        w = min(800, max(tw(t1, f1), tw(t2, f2)) + 70)
        im = Image.new("RGBA", (w, 150), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, w - 1, 90), fill=WHT + (255,))
        d.rectangle((0, 0, 12, 90), fill=RED + (255,))
        d.text((34, 45), t1, font=f1, fill=(10, 10, 12), anchor="lm")
        d.rectangle((0, 90, w - 1, 146), fill=(16, 16, 20, 235))
        d.text((34, 118), t2, font=f2, fill=WHT, anchor="lm")
        return soft_shadow(im, 16, 8, 0.45)

    def _step(self, num: str, cap: str, title: str) -> Image.Image:
        f1, f2 = font("text-bold", 26), font("display-bold", 54)
        tw_ = max(tw(cap, f1), tw(title, f2))
        w = 92 + 24 + tw_ + 8
        im = Image.new("RGBA", (w, 96), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 2, 91, 93), 22, fill=RED + (255,))
        if num == "✓":
            d.line((24, 50, 41, 67, 70, 30), fill=WHT, width=10, joint="curve")
        else:
            d.text((46, 48), num, font=font("display-heavy", 60), fill=WHT, anchor="mm")
        d.text((116, 4), cap, font=f1, fill=YEL)
        d.text((116, 30), title, font=f2, fill=WHT)
        return soft_shadow(im, 14, 6, 0.55)

    # ---------- сцена ----------
    def led_slide(self, kind: str, u: float, egor: torch.Tensor | None = None) -> torch.Tensor:
        """Содержимое экрана (LH×LW×3) по слайду и времени u от начала слайда."""
        led = self.led_bg.clone()
        cx = LW / 2
        if kind == "A":
            blit(led, self.sA[0], cx, 120 + 20 * (1 - ease_out(u / 0.3)), ease_out(u / 0.3))
            k = ease_out((u - 0.12) / 0.35)
            blit(led, self.sA[1], cx, 245 + 40 * (1 - k), k)
            bw = int(240 * ease_out((u - 0.35) / 0.3))
            if bw > 2:
                led[318:330, int(cx - bw / 2):int(cx + bw / 2)] = torch.tensor(RED, device=DEV, dtype=torch.half)
            blit(led, self.sA[2], cx, 395, ease_out((u - 0.5) / 0.3))
        elif kind == "Q":
            blit(led, self.q_pill, 90, 64, ease_out(u / 0.2), anchor="tl")
            y = 160
            for i, ln in enumerate(self.q_lines):
                k = ease_out((u - 0.15 - 0.14 * i) / 0.35)
                blit(led, ln, 90 - 24 + 30 * (1 - k), y - 24, k, anchor="tl")
                y += 88
        elif kind == "C":
            k = ease_back((u - 0.05) / 0.45)
            blit(led, self.sC[0], cx, 200, min(1, max(0, (u - 0.05) / 0.2)), sc=0.85 + 0.15 * k)
            blit(led, self.sC[1], cx, 395, ease_out((u - 0.4) / 0.3))
        elif kind == "P" and egor is not None:
            led *= 0.6
            e = F.interpolate(egor.permute(2, 0, 1)[None].float(), size=(PH, PW), mode="area")[0].permute(1, 2, 0).half()
            y0, x0 = (LH - PH) // 2, int(cx - PW / 2)
            led[y0:y0 + PH, x0:x0 + PW] = e
        return led

    def stage_frame(self, led: torch.Tensor, tt: float, s: float = 1.0, cy: float = 960.0) -> torch.Tensor:
        fr = self.stage.clone()
        fr[LED[1]:LED[3], LED[0]:LED[2]] = led
        # отражение экрана на полу
        refl = torch.flip(led[-200:], [0])[::2]
        fr[962:1062, LED[0]:LED[2]] += refl * 0.16
        # свечение экрана
        small = F.avg_pool2d(fr.permute(2, 0, 1)[None].float(), 8)
        for _ in range(2):
            small = F.avg_pool2d(F.pad(small, (6, 6, 6, 6), mode="replicate"), 13, stride=1)
        fr += F.interpolate(small, size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half() * 0.45
        # прожекторы
        spot = torch.zeros_like(self.spot_ang[0])
        for i, (ang, fall) in enumerate(zip(self.spot_ang, self.spot_fall)):
            th = (0.42 if i == 0 else -0.42) + 0.12 * math.sin(1.9 * tt + 1.3 * i)
            spot += torch.exp(-((ang - th) / 0.11) ** 2) * fall
        spot = F.interpolate(spot[None, None], size=(H, W), mode="bilinear", align_corners=False)[0, 0].half()
        fr += spot[..., None] * self.tint * 0.30
        blit(fr, self.aud, 0, 0, anchor="tl")
        fr = fr.clamp(0, 255)
        if abs(s - 1) > 1e-3 or abs(cy - 960) > 0.5:
            th = torch.tensor([[1 / s, 0, 0], [0, 1 / s, (cy - 960) / 960]], device=DEV, dtype=torch.float)[None]
            grid = F.affine_grid(th, (1, 3, H, W), align_corners=False)
            fr = F.grid_sample(fr.permute(2, 0, 1)[None].float(), grid, mode="bilinear", padding_mode="border",
                               align_corners=False)[0].permute(1, 2, 0).half()
        return fr

    def zoom_to_panel(self, led_fn, tt: float, u: float, egor: torch.Tensor) -> torch.Tensor:
        """u 0 → общий план (1.06), u 1 → окно трансляции во весь кадр (Егор)."""
        if u >= 0.999:
            return egor.clone()
        s = math.exp(math.log(1.06) + (math.log(S_END) - math.log(1.06)) * u)
        k = (1 / 1.06 - 1 / s) / (1 / 1.06 - 1 / S_END)
        cy = 960 + (PCY - 960) * k
        fr = self.stage_frame(led_fn(), tt, s, cy)
        pw, ph = PW * s, PH * s
        x0, y0 = W / 2 + (PCX - PW / 2 - 540) * s, H / 2 + (PCY - PH / 2 - cy) * s
        hh, ww = int(round(ph)), int(round(pw))
        e = F.interpolate(egor.permute(2, 0, 1)[None].float(), size=(hh, ww), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
        X0, Y0 = int(round(x0)), int(round(y0))
        ya, yb, xa, xb = max(0, Y0), min(H, Y0 + hh), max(0, X0), min(W, X0 + ww)
        if ya < yb and xa < xb:
            fr[ya:yb, xa:xb] = e[ya - Y0:yb - Y0, xa - X0:xb - X0]
        return fr

    # ---------- хуки ----------
    def plan_kw(self):
        return dict(scale=0.86, top=360)

    def pre_s(self, P):
        return 2.0

    def pre_frames(self, P):
        self.build()
        for f in range(int(2.0 * FPS)):
            tt = f / FPS
            if tt < 1.3:
                s = 1.0 + 0.06 * ease(tt / 1.3)
                led = self.led_slide("A", tt)
                if tt > 1.12:
                    k = ease((tt - 1.12) / 0.18)
                    led = led * (1 - k) + self.led_slide("P", 0, self.egor0) * k
                fr = self.stage_frame(led, tt, s, 960)
                if tt < 0.12:
                    fr = fr * (tt / 0.12)
                yield fr
            else:
                u = ease((tt - 1.3) / 0.66) ** 1.6
                yield self.zoom_to_panel(lambda: self.led_slide("P", 0, self.egor0), tt, u, self.egor0)

    def post_s(self, P):
        return 2.2

    def post_frames(self, P):
        self.build()
        last = self.last if self.last is not None else self.egor0
        for f in range(int(2.2 * FPS)):
            tt = f / FPS
            if tt < 0.6:
                u = 1 - ease_out(tt / 0.6)
                yield self.zoom_to_panel(lambda: self.led_slide("P", 0, last), 20 + tt, u, last)
            else:
                led = self.led_slide("C", tt - 0.75)
                if tt < 0.85:
                    k = ease((tt - 0.6) / 0.25)
                    led = self.led_slide("P", 0, last) * (1 - k) + led * k
                fr = self.stage_frame(led, 20 + tt, 1.06 + 0.03 * ease((tt - 0.6) / 1.6), 960)
                if tt > 2.0:
                    fr = fr * (1 - (tt - 2.0) / 0.2)
                yield fr

    def overlay(self, t, fr, P):
        self.build()
        if t >= P.t_end - 1.5 / FPS:
            self.last = fr.clone()
        egor_full = t < 11.75 or t >= P.t_out + 0.3
        if egor_full:
            fr = fr * self.vig
        # слайд-вопрос на большом экране
        if 17.9 <= t < 20.72:
            u = t - 17.9
            s = 1.12 - 0.08 * ease_out(u / 0.35) + 0.03 * ease(u / 2.8)
            if t > 20.45:
                s += 0.5 * ease((t - 20.45) / 0.27)
            st = self.stage_frame(self.led_slide("Q", u), 10 + u, s, 960 + (PCY - 960) * 0.25)
            k = ease(u / 0.22) * (1 - ease((t - 20.48) / 0.24))
            fr = fr * (1 - k) + st * k
        # плашка курса
        vis = (0.4 <= t < 11.7) or (14.95 <= t < 17.95) or t >= P.t_out + 0.3
        if vis:
            a0 = [0.4, 14.95, P.t_out + 0.3][0 if t < 11.75 else (1 if t < 18 else 2)]
            k = ease_out((t - a0) / 0.3)
            blit(fr, self.bug, 140 - 30 * (1 - k), 200, k, anchor="tl")
        # титр лектора
        if 3.3 <= t < 9.75:
            p = ease_out((t - 3.3) / 0.45) * (1 - ease((t - 9.45) / 0.3))
            lw = self.lower.shape[1]
            cut = int(lw * p)
            if cut > 4:
                blit(fr, self.lower[:, :cut], 140 - 32, 1325 - 26, 1.0, anchor="tl")
        # шаги над телефоном
        for i, (a, b) in enumerate([(11.9, 14.8), (20.75, 24.35), (24.4, 26.55), (26.6, P.t_out - 0.05)]):
            fi, fo = window(t, a, b, 0.3, 0.18)
            if fi > 0:
                blit(fr, self.steps[i], 540, 272 + 26 * (1 - fi), fi * fo, sc=0.92 + 0.08 * ease_back((t - a) / 0.35))
        return fr

    def extra_sfx(self, P):
        o = P.off
        return [(0.0, applause(3.0, self.seed, peak=0.42, att=0.45, rel=1.3)), (0.05, "boom"), (1.3, "whoosh"),
                (o + 9.95, applause(1.7, self.seed + 1, peak=0.28, att=0.25, rel=1.0)),
                (o + 17.85, "whoosh"), (o + 30.3, applause(1.4, self.seed + 2, peak=0.3, att=0.3, rel=0.8)),
                (o + P.t_end - 0.2, applause(2.6, self.seed + 3, peak=0.5, att=0.35, rel=1.1)), (o + P.t_end + 0.05, "whoosh")]
