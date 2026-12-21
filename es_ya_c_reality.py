"""Концепция 16 «Исповедь реалити-шоу»: холодное начало — стоп-кадры Егора (ч/б, вспышка, наезд) с подписями-исповедью
«Я думал, что не справлюсь…», драматические удары «дан-дан-ДАН», титр шоу. Дальше основа в «реалити»-цвете (зерно,
виньетка), плашка шоу и имени, стоп-кадр после «Погнали!» («Он ещё не знает, что его ждёт…»), «Решающий вопрос»,
сердцебиение на «Готовлю ответ…» и раскрытие ответа как «ТВИСТ СЕЗОНА» (вспышка, глитч, удар). В конце стоп-кадр-исповедь.
Переменные ролика: вопрос, подписи-исповеди (CONFESS), номер серии/день, музыка.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw

import es_ya_core as C
from es_ya_fxkit import (DEV, FPS, H, RED, W, WHT, YEL, blit, ease, ease_back, ease_out, font, heartbeat, hit, reverse_swell,
                         shutter, soft_shadow, tex, text_img, tw, vignette, window)

ROOT = Path(__file__).resolve().parent
MUSIC = ROOT / "downloads/yt_music_fix_1119/noCID/drama_491632.mp3"
CONFESS = ["Я думал, что не справлюсь…", "ИИ казался мне чем-то сложным", "Он ещё не знает, что его ждёт…",
           "А оказалось — просто спросить"]
FREEZE_SRC = [10.8, 6.0]       # кадры исходника для холодного начала (взгляд вниз / в камеру)


class Hooks:
    music = MUSIC
    music_db = -25

    def __init__(self, a: dict, seed: int = 0, episode: int = 1):
        self.a, self.seed, self.ep = a, seed, episode
        self.frz = None
        self.last = None
        self._built = False

    def build(self):
        if self._built:
            return
        self._built = True
        self.vig = vignette(0.5, 2.0)
        g = torch.Generator(device=DEV).manual_seed(self.seed)
        self.grain = [F.interpolate(torch.randn(1, 1, H // 2, W // 2, device=DEV, generator=g), size=(H, W), mode="bilinear",
                                    align_corners=False)[0, 0, :, :, None].half() * 7 for _ in range(4)]
        fs = font("text-medium", 50)
        self.subs = [tex(text_img(s, fs)) for s in CONFESS]
        self.bug = tex(self._bug())
        self.name = tex(self._name())
        self.cap_q = tex(self._cap("Решающий вопрос", 58))
        self.cap_w = tex(self._cap("Что ответит ИИ?", 58))
        self.twist = tex(self._twist())
        self.title = tex(self._title())
        rd = C.Reader(min(FREEZE_SRC), max(FREEZE_SRC) + 0.1)
        fr = {}
        for t in sorted(FREEZE_SRC):
            fr[t] = rd.at(t).half().clone()
        rd.close()
        self.cold = [fr[t] for t in FREEZE_SRC]
        rd = C.Reader(0.0, 0.2)
        self.egor0 = rd.at(0.0).half().clone()
        rd.close()
        torch.cuda.empty_cache()

    # ---------- графика ----------
    def _bug(self) -> Image.Image:
        im = Image.new("RGBA", (250, 108), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 132, 36), fill=RED + (255,))
        d.text((66, 18), "РЕАЛИТИ", font=font("text-bold", 24), fill=WHT, anchor="mm")
        d.text((0, 40), "КУРС ПО ИИ", font=font("display-heavy", 36), fill=WHT)
        d.text((2, 80), f"серия {self.ep}", font=font("text-medium", 22), fill=(220, 220, 220))
        return soft_shadow(im, 10, 4, 0.6)

    def _name(self) -> Image.Image:
        f1, f2 = font("display-heavy", 66), font("text-bold", 28)
        t2 = f"участник шоу · день {self.ep}"
        w = max(tw("ЕГОР", f1) + 60, tw(t2, f2) + 40)
        im = Image.new("RGBA", (w, 140), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, tw("ЕГОР", f1) + 60, 84), fill=YEL + (255,))
        d.text((30, 42), "ЕГОР", font=f1, fill=(12, 12, 12), anchor="lm")
        d.rectangle((0, 84, w - 1, 136), fill=(10, 10, 10, 235))
        d.text((20, 110), t2, font=f2, fill=WHT, anchor="lm")
        return soft_shadow(im, 14, 8, 0.5)

    def _cap(self, s: str, size: int) -> Image.Image:
        f = font("display-bold", size)
        im = text_img(s, f)
        d = ImageDraw.Draw(im)
        w = tw(s, f)
        x0 = (im.width - w) // 2
        d.rectangle((x0, im.height - 30, x0 + w, im.height - 24), fill=RED + (255,))
        return im

    def _twist(self) -> Image.Image:
        f = font("display-heavy", 92)
        w = tw("ТВИСТ СЕЗОНА", f) + 60
        im = Image.new("RGBA", (w, 124), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, w - 1, 123), fill=RED + (255,))
        d.text((w // 2, 64), "ТВИСТ СЕЗОНА", font=f, fill=WHT, anchor="mm")
        return soft_shadow(im, 16, 8, 0.6)

    def _title(self) -> Image.Image:
        im = Image.new("RGBA", (780, 330), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle((250, 0, 530, 56), fill=RED + (255,))
        d.text((390, 29), "РЕАЛИТИ-ШОУ", font=font("text-bold", 32), fill=WHT, anchor="mm")
        d.text((390, 150), "КУРС ПО ИИ", font=font("display-heavy", 110), fill=WHT, anchor="mm")
        d.text((390, 262), f"серия {self.ep}", font=font("text-medium", 40), fill=YEL, anchor="mm")
        return soft_shadow(im, 16, 8, 0.6)

    # ---------- эффекты ----------
    def grade(self, fr: torch.Tensor, f_idx: int, y1: int = H) -> torch.Tensor:
        """Реалити-цвет: чуть меньше цвета, холодные тени / тёплые света, зерно, виньетка (до строки y1)."""
        x = fr[:y1]
        lum = (x[..., :1] * 0.299 + x[..., 1:2] * 0.587 + x[..., 2:] * 0.114)
        x = lum + (x - lum) * 0.72
        k = (lum / 255)
        x = x + (1 - k) * torch.tensor([-6, 2, 10], device=DEV, dtype=torch.half) + k * torch.tensor([10, 3, -8], device=DEV, dtype=torch.half)
        x = (x - 128) * 1.08 + 128
        x = x * self.vig[:y1] + self.grain[f_idx % 4][:y1]
        fr[:y1] = x.clamp(0, 255)
        return fr

    def freeze(self, img: torch.Tensor, u: float, f_idx: int, cx=600, cy=420, z0=1.0, z1=1.07) -> torch.Tensor:
        """Стоп-кадр: ч/б с контрастом, наезд (≤ 1.35), вспышка в начале, зерно."""
        s = z0 + (z1 - z0) * ease(u)
        th = torch.tensor([[1 / s, 0, (cx - 540) / 540 * (1 - 1 / s)], [0, 1 / s, (cy - 960) / 960 * (1 - 1 / s)]],
                          device=DEV, dtype=torch.float)[None]
        grid = F.affine_grid(th, (1, 3, H, W), align_corners=False)
        x = F.grid_sample(img.permute(2, 0, 1)[None].float(), grid, align_corners=False)[0].permute(1, 2, 0).half()
        lum = x[..., :1] * 0.299 + x[..., 1:2] * 0.587 + x[..., 2:] * 0.114
        lum = ((lum - 128) * 1.25 + 120).clamp(0, 255)
        x = lum.expand(-1, -1, 3) * self.vig + self.grain[f_idx % 4] * 1.4
        fl = max(0.0, 1 - u * 10)
        return (x * (1 - fl) + 255 * fl).clamp(0, 255)

    def sub(self, fr, i: int, u: float):
        k = ease_out(u / 0.25)
        blit(fr, self.subs[i], 540, 1400 + 20 * (1 - k), k)

    # ---------- хуки ----------
    def plan_kw(self):
        return dict(scale=0.86, top=360)

    def pre_s(self, P):
        return 2.5

    def pre_frames(self, P):
        self.build()
        for f in range(int(2.5 * FPS)):
            tt = f / FPS
            if tt < 1.2:
                fr = self.freeze(self.cold[0], tt / 1.2, f, 600, 430, 1.0, 1.08)
                self.sub(fr, 0, tt - 0.15)
            elif tt < 1.95:
                fr = self.freeze(self.cold[1], (tt - 1.2) / 1.2, f, 640, 400, 1.04, 1.1)
                self.sub(fr, 1, tt - 1.32)
            else:
                u = tt - 1.95
                fr = self.freeze(self.egor0, 0.12 + u, f, 640, 400, 1.0, 1.0) * 0.35
                k = ease_back(u / 0.25)
                gl = 1 if u < 0.12 else 0
                blit(fr, self.title, 540 + (14 if gl and f % 2 else 0), 760, min(1, u / 0.1), sc=1.25 - 0.25 * k)
                if u > 0.42:
                    fr = fr * (1 - (u - 0.42) / 0.13) + self.grade(self.egor0.clone(), f) * ((u - 0.42) / 0.13)
            yield fr

    def post_s(self, P):
        return 2.0

    def post_frames(self, P):
        self.build()
        last = self.last if self.last is not None else self.egor0
        for f in range(int(2.0 * FPS)):
            tt = f / FPS
            fr = self.freeze(last, tt / 2.0, f, 640, 420, 1.0, 1.07)
            self.sub(fr, 3, tt - 0.12)
            blit(fr, self.bug, 140 - 20, 200 - 20, 1.0, anchor="tl")
            if tt > 1.75:
                fr = fr * (1 - (tt - 1.75) / 0.25)
            yield fr

    def overlay(self, t, fr, P):
        self.build()
        f = int(round(t * FPS))
        if t >= P.t_end - 1.5 / FPS:
            self.last = fr.clone()
        # реалити-цвет на кадрах с Егором (выше телефона)
        if t < 11.75 or t >= P.t_out + 0.3:
            fr = self.grade(fr, f)
        elif 15.2 <= t < 20.6:
            fr = self.grade(fr, f, int(C.src_track(t)) - 10)
        # стоп-кадр после «Погнали!» (Егор молчит)
        if 10.36 <= t < 11.04:
            if self.frz is None:
                self.frz = fr.clone()
            u = (t - 10.36) / 0.68
            fr = self.freeze(self.frz, u, f, 640, 400, 1.0, 1.1)
            self.sub(fr, 2, t - 10.45)
        # плашка шоу
        bug_on = (0.2 <= t < 10.36) or (14.95 <= t < 20.55) or t >= P.t_out + 0.3
        if bug_on:
            a0 = 0.2 if t < 11 else (14.95 if t < 21 else P.t_out + 0.3)
            blit(fr, self.bug, 140 - 20, 200 - 20, ease_out((t - a0) / 0.3), anchor="tl")
        # имя участника (после плашки исходника)
        if 3.2 <= t < 9.7:
            p = ease_out((t - 3.2) / 0.4) * (1 - ease((t - 9.4) / 0.3))
            cut = int(self.name.shape[1] * p)
            if cut > 4:
                blit(fr, self.name[:, :cut], 140 - 28, 1330 - 20, 1.0, anchor="tl")
        # подписи над телефоном
        fi, fo = window(t, 20.75, 24.35, 0.3, 0.2)
        if fi > 0:
            blit(fr, self.cap_q, 540, 280 + 20 * (1 - fi), fi * fo)
        fi, fo = window(t, P.t_find + 1.2, P.t_ans, 0.25, 0.08)
        if fi > 0:
            pulse = 0.5 + 0.5 * math.sin((t - P.t_find) * 2 * math.pi / 0.48)
            fr = fr * (1 - 0.18 * pulse * (1 - self.vig))
            blit(fr, self.cap_w, 540, 280, fi * fo)
        # ТВИСТ СЕЗОНА
        if P.t_ans <= t < P.t_out:
            u = t - P.t_ans
            if u < 0.1:
                fl = 1 - u / 0.1
                fr = fr * (1 - fl) + 255 * fl
            k = ease_back(u / 0.3, 2.2)
            op = min(1.0, u / 0.08) * (1 - ease((t - P.t_out + 0.2) / 0.2))
            if u < 0.25:                                   # глитч: сдвиг каналов
                d = 10 if f % 2 else -10
                tw_ = self.twist
                blit(fr, tw_, 540 + d, 278, op * 0.5, sc=1.15 - 0.15 * k)
            blit(fr, self.twist, 540, 278, op, sc=1.15 - 0.15 * k)
            if 0.05 < u < 0.2:
                fr = torch.roll(fr, shifts=(8 if f % 2 else -8, 0), dims=(0, 1))
        return fr

    def extra_sfx(self, P):
        o = P.off
        return [(0.0, hit(1.0, 1.3, self.seed, 0.55, 3.0)), (0.0, shutter(0.4, self.seed)),
                (1.2, hit(0.94, 1.0, self.seed + 1, 0.5, 3.2)), (1.2, shutter(0.4, self.seed + 1)),
                (1.95, hit(0.84, 2.4, self.seed + 2, 0.6, 1.6)),
                (o + 10.36, shutter(0.4, 3)), (o + 10.36, hit(1.06, 1.1, self.seed + 3, 0.4, 3.0)),
                (o + P.t_find + 1.2, heartbeat(2, 0.48, 0.6)), (o + P.t_ans - 0.62, reverse_swell(0.62, self.seed, 0.3)),
                (o + P.t_ans, hit(0.8, 2.6, self.seed + 4, 0.65, 1.4)),
                (o + P.t_end - 0.5, reverse_swell(0.5, self.seed + 1, 0.25)), (o + P.t_end, shutter(0.4, 5)),
                (o + P.t_end, hit(0.9, 2.0, self.seed + 5, 0.5, 2.0))]
