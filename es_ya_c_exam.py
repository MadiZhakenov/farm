"""Концепция 15 «Экзамен»: «Экзамен по ИИ — тяните билет» → билет переворачивается: «Билет №N» + задание из вопроса →
билет прилетает в угол, таймер экзамена идёт; на телефоне — задание пишется в строку; ответ целиком → печать «СДАНО»
(удар печати), таймер стоп; на «Поздравляю» — оценка «5» в кружке; в конце школьный звонок.
Переменные ролика: номер билета, вопрос/задание (TASKS-формулировка), лимит таймера (45/60/90 с), музыка.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter

import es_ya_core as C
from es_ya_fxkit import (BLK, DEV, FPS, H, RED, W, WHT, YEL, bell, blit, ease, ease_back, ease_out, flip, font, paper,
                         scribble, soft_shadow, tex, text_img, thud, tick, tw, vignette)

ROOT = Path(__file__).resolve().parent
MUSIC = ROOT / "downloads/yt_music_fix_1119/noCID/piano_508963.mp3"
PAPER = (247, 244, 236)
INK = (24, 24, 28)


def task_lines(q: str) -> list[str]:
    """Задание билета из вопроса: «Как написать сочинение…» → «Написать сочинение…» (перенос по смыслу)."""
    q = q.strip().rstrip("?")
    for pre, rep in (("Как написать ", "Написать "), ("Как ", ""), ("Что ", "Что ")):
        if q.startswith(pre):
            q = rep + q[len(pre):]
            break
    q = q[0].upper() + q[1:]
    if "«" in q:
        a, b = q.split("«", 1)
        return [a.strip(), "«" + b]
    words = q.split()
    half = len(words) // 2
    return [" ".join(words[:half]), " ".join(words[half:])]


class Hooks:
    music = MUSIC
    music_db = -26

    def __init__(self, a: dict, seed: int = 0, ticket: int = 17, limit: int = 45):
        self.a, self.seed, self.no, self.limit = a, seed, ticket, limit
        self.task = task_lines(a["q"])
        self.last = None
        self._built = False

    # ---------- графика ----------
    def _card(self, front: bool, w=760, h=470) -> Image.Image:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 18, fill=PAPER + (255,))
        if not front:
            for x in range(-h, w, 34):
                d.line((x, 0, x + h, h), fill=(240, 205, 196), width=10)
            d.rounded_rectangle((60, 60, w - 61, h - 61), 14, fill=PAPER + (255,), outline=RED + (255,), width=6)
            d.text((w // 2, h // 2), "БИЛЕТ", font=font("display-heavy", 96), fill=RED, anchor="mm")
            return soft_shadow(im, 20, 12, 0.6)
        d.rounded_rectangle((16, 16, w - 17, h - 17), 12, outline=RED + (255,), width=4)
        d.text((48, 46), f"БИЛЕТ № {self.no}", font=font("display-heavy", 70), fill=RED)
        d.text((w - 48, 70), "Экзамен: курс по ИИ", font=font("text-medium", 26), fill=(110, 110, 115), anchor="rm")
        d.line((48, 150, w - 48, 150), fill=(205, 200, 190), width=3)
        d.text((48, 176), "Задание:", font=font("text-bold", 32), fill=(110, 110, 115))
        f = font("display-bold", 48)
        for i, s in enumerate(self.task):
            d.text((48, 230 + i * 62), s, font=f, fill=INK)
        for yy in (370, 410):
            d.line((48, yy, w - 48, yy), fill=(225, 220, 210), width=2)
        return soft_shadow(im, 20, 12, 0.6)

    def _mini(self, wide: bool) -> Image.Image:
        if wide:
            w, h = 500, 168
        else:
            w, h = 240, 118
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 14, fill=PAPER + (255,))
        d.rounded_rectangle((8, 8, w - 9, h - 9), 9, outline=RED + (255,), width=3)
        if wide:
            d.text((26, 18), f"БИЛЕТ № {self.no}", font=font("display-heavy", 44), fill=RED)
            f = font("text-bold", 30)
            for i, s in enumerate(self.task):
                d.text((26, 76 + i * 38), s, font=f, fill=INK)
        else:
            d.text((w // 2, 40), "БИЛЕТ", font=font("text-bold", 28), fill=(110, 110, 115), anchor="mm")
            d.text((w // 2, 80), f"№ {self.no}", font=font("display-heavy", 50), fill=RED, anchor="mm")
        return soft_shadow(im, 14, 8, 0.55)

    def _pill(self, w, h) -> Image.Image:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), h // 2 if h < 90 else 26, fill=(10, 10, 12, 200), outline=RED + (255,), width=3)
        r = h * 0.28
        cx, cy = h * 0.5, h * 0.5
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=WHT, width=4)
        d.line((cx, cy, cx, cy - r * 0.65), fill=WHT, width=4)
        d.line((cx, cy, cx + r * 0.5, cy), fill=WHT, width=4)
        return im

    def _stamp(self) -> Image.Image:
        f = font("display-heavy", 92)
        w = tw("СДАНО", f) + 70
        h = 140
        im = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((20, 20, w + 19, h + 19), 18, outline=RED + (255,), width=10)
        d.rounded_rectangle((34, 34, w + 5, h + 5), 10, outline=RED + (255,), width=3)
        d.text((20 + w // 2, 20 + h // 2 + 4), "СДАНО", font=f, fill=RED, anchor="mm")
        rnd = np.random.default_rng(self.seed + 5)
        n = rnd.random((im.height // 4, im.width // 4))
        n = np.asarray(Image.fromarray((n * 255).astype(np.uint8)).resize(im.size, Image.BILINEAR)) / 255
        a = np.asarray(im.split()[3]).astype(np.float32) * np.clip(0.55 + n * 0.7, 0, 1)
        im.putalpha(Image.fromarray(a.astype(np.uint8)))
        return im.rotate(11, resample=Image.BICUBIC, expand=True)

    def build(self):
        if self._built:
            return
        self._built = True
        self.vig = vignette(0.35)
        bg = np.zeros((H, W, 3), np.float32) + np.array([20, 21, 27])
        y = np.linspace(0, 1, H)[:, None, None]
        bg = bg * (1.15 - 0.5 * y)
        self.bg = torch.from_numpy(bg).to(DEV).half() * self.vig
        self.head = tex(text_img("ЭКЗАМЕН ПО ИИ", font("display-heavy", 88)))
        self.sub = tex(text_img("Тяните билет", font("text-bold", 40), YEL))
        self.back = tex(self._card(False))
        self.front = tex(self._card(True))
        self.mini = tex(self._mini(False))
        self.wide = tex(self._mini(True))
        self.pill_s, self.pill_w = tex(self._pill(240, 76)), tex(self._pill(270, 104))
        self.stamp = tex(self._stamp())
        self.dig = {}
        for size in (44, 56):
            f = font("display-bold", size)
            cw = max(tw(c, f) for c in "0123456789") + 2
            for c in "0123456789:":
                im = Image.new("RGBA", (cw if c != ":" else cw // 2 + 4, int(size * 1.3)), (0, 0, 0, 0))
                ImageDraw.Draw(im).text((im.width // 2, im.height // 2), c, font=f, fill=WHT, anchor="mm")
                self.dig[(size, c)] = tex(im)
        # оценка «5» в кружке: кружок рисуется по кадрам (12 стадий)
        card = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle((0, 0, 299, 299), 18, fill=PAPER + (255,))
        d.text((150, 44), "Оценка", font=font("text-bold", 34), fill=(110, 110, 115), anchor="mm")
        self.gcard = tex(soft_shadow(card, 16, 8, 0.5))
        self.five = tex(text_img("5", font("display-heavy", 170), RED, shadow=False))
        self.rings = []
        for k in range(1, 13):
            r = Image.new("RGBA", (260, 230), (0, 0, 0, 0))
            ImageDraw.Draw(r).arc((14, 10, 246, 220), -100, -100 + 370 * k / 12, fill=RED + (255,), width=8)
            self.rings.append(tex(r))
        rd = C.Reader(0.0, 0.2)
        self.egor0 = rd.at(0.0).half().clone() * self.vig
        rd.close()
        torch.cuda.empty_cache()

    # ---------- таймер ----------
    def timer(self, fr, t, P, wide: bool, op: float, cx: float, cy: float):
        stop = P.t_full
        rem = max(0.0, self.limit - min(t, stop))
        s = int(math.ceil(rem))
        txt = f"{s // 60:02d}:{s % 60:02d}"
        pill = self.pill_w if wide else self.pill_s
        blit(fr, pill, cx, cy, op)
        size = 56 if wide else 44
        x = cx - pill.shape[1] / 2 + pill.shape[0] * 0.95
        col = None
        if t >= stop:
            blink = 1.0 if (t - stop) > 0.6 else (0.4 + 0.6 * (int((t - stop) * 10) % 2))
            op_d = op * blink
        else:
            op_d = op
        for c in txt:
            d = self.dig[(size, c)]
            blit(fr, d, x, cy - d.shape[0] / 2, op_d, anchor="tl")
            x += d.shape[1]
        # полоса оставшегося времени
        bw = pill.shape[1] - 40
        frac = rem / self.limit
        y = int(cy + pill.shape[0] / 2 - 12)
        x0 = int(cx - bw / 2)
        if op > 0.05:
            fr[y:y + 5, x0:x0 + bw] = fr[y:y + 5, x0:x0 + bw] * (1 - 0.5 * op) + 60 * op
            col = torch.tensor(YEL if t >= stop else (RED if frac < 0.4 else WHT), device=DEV, dtype=torch.half)
            fr[y:y + 5, x0:x0 + int(bw * frac)] = fr[y:y + 5, x0:x0 + int(bw * frac)] * (1 - op) + col * op

    # ---------- хуки ----------
    def plan_kw(self):
        return dict(scale=0.84, top=400)

    def pre_s(self, P):
        return 2.0

    def pre_frames(self, P):
        self.build()
        offs = [(-2, -15), (-1, -7), (1, 7), (2, 15)]
        for f in range(int(2.0 * FPS)):
            tt = f / FPS
            if tt < 1.6:
                fr = self.bg.clone()
            else:
                k = ease((tt - 1.6) / 0.35)
                fr = self.bg * (1 - k) + self.egor0 * k
            ho = 1 - ease((tt - 1.35) / 0.25)
            blit(fr, self.head, 540, 330 - 30 * (1 - ease_out(tt / 0.3)), ease_out(tt / 0.3) * ho)
            blit(fr, self.sub, 540, 430, ease_out((tt - 0.15) / 0.3) * ho)
            # веер билетов
            fan_op = 1 - ease((tt - 0.9) / 0.3)
            for i, rot in offs:
                if fan_op > 0:
                    b = self._rot(self.back, rot)
                    blit(fr, b, 540 + i * 90, 1080 + abs(i) * 18, fan_op, sc=0.6)
            # центральный билет: выезжает, переворачивается, летит в угол
            if tt < 0.35:
                blit(fr, self.back, 540, 1060, 1.0, sc=0.62)
            elif tt < 1.6:
                u = ease_out((tt - 0.35) / 0.4)
                sc = 0.62 + 0.36 * u
                cy = 1060 - 120 * u
                fl = (tt - 0.7) / 0.3
                if fl < 0:
                    blit(fr, self.back, 540, cy, 1.0, sc=sc)
                elif fl < 0.5:
                    t_ = self.back if True else None
                    sx = max(0.02, math.cos(fl * math.pi))
                    blit(fr, self._squash(self.back, sx), 540, cy, 1.0, sc=sc)
                elif fl < 1:
                    sx = max(0.02, -math.cos(fl * math.pi))
                    blit(fr, self._squash(self.front, sx), 540, cy, 1.0, sc=sc)
                else:
                    blit(fr, self.front, 540, cy, 1.0, sc=sc * (1 + 0.02 * math.sin((tt - 1.0) * 6)))
            else:
                u = ease((tt - 1.6) / 0.38)
                cx = 540 + (260 - 540) * u
                cy = 940 + (259 - 940) * u
                big = self.front.shape[1]
                sc = 0.98 + (240 / big - 0.98) * u
                blit(fr, self.front, cx, cy, 1 - u, sc=sc)
                blit(fr, self.mini, cx, cy, u, sc=sc * big / 240 * 1.0 if u < 1 else 1.0)
                if u > 0.5:
                    self.timer(fr, 0.0, P, False, ease((u - 0.5) / 0.5), 260, 377)
            yield fr

    @staticmethod
    def _squash(t, sx):
        w = max(2, int(t.shape[1] * sx))
        return F.interpolate(t.permute(2, 0, 1)[None].float(), size=(t.shape[0], w), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()

    _rcache: dict = {}

    def _rot(self, t, deg):
        key = (id(t), deg)
        if key not in self._rcache:
            a = t.float().cpu().numpy()
            rgb = a[..., :3] / np.maximum(a[..., 3:], 1e-4)
            im = Image.fromarray(np.concatenate([np.clip(rgb, 0, 255), a[..., 3:] * 255], -1).astype(np.uint8), "RGBA")
            self._rcache[key] = tex(im.rotate(-deg, resample=Image.BICUBIC, expand=True))
        return self._rcache[key]

    def post_s(self, P):
        return 1.2

    def post_frames(self, P):
        last = self.last if self.last is not None else self.egor0
        for f in range(int(1.2 * FPS)):
            tt = f / FPS
            s = 1 + 0.03 * ease(tt / 1.2)
            th = torch.tensor([[1 / s, 0, 0], [0, 1 / s, 0]], device=DEV, dtype=torch.float)[None]
            g = F.affine_grid(th, (1, 3, H, W), align_corners=False)
            fr = F.grid_sample(last.permute(2, 0, 1)[None].float(), g, align_corners=False)[0].permute(1, 2, 0).half()
            if tt > 1.0:
                fr = fr * (1 - (tt - 1.0) / 0.2)
            yield fr

    def overlay(self, t, fr, P):
        self.build()
        phone = (11.75 <= t < 14.88) or (20.6 <= t < P.t_out)
        egor = t < 11.75 or t >= P.t_out + 0.3
        if egor:
            fr = fr * self.vig
        # раскладка: у Егора — компактно слева, на телефоне — широкий билет + таймер справа
        sw = [11.75, 14.88, 20.6, P.t_out]
        k = 0.0
        for a in sw:
            d = t - a
            if 0 <= d < 0.3:
                k = 1 - ease(d / 0.3)
        wide = 1.0 if phone else 0.0
        if k > 0:
            wide = (1 - k) * wide + k * (1 - wide)
        cmp_ = 1 - wide
        if cmp_ > 0.01:
            blit(fr, self.mini, 260, 259, cmp_)
            self.timer(fr, t, P, False, cmp_, 260, 377)
        if wide > 0.01:
            blit(fr, self.wide, 140 - 22 + 300 * 0 + 0, 192, wide, anchor="tl")
            self.timer(fr, t, P, True, wide, 800, 300)
        # печать «СДАНО»
        ts = P.t_full + 0.1
        if t >= ts:
            u = (t - ts) / 0.14
            sc = (2.2 - 1.2 * ease(u) ** 2 if u < 1 else 1.0) * 0.8
            op = min(1.0, u * 1.5) * 0.93
            back = ease((t - P.t_out) / 0.35) if t >= P.t_out else 0.0
            cx, cy = 420 + (260 - 420) * back, 305 + (275 - 305) * back
            sc *= 1 - 0.42 * back
            blit(fr, self.stamp, cx, cy, op, sc=sc)
            if 0.0 <= t - ts - 0.14 < 0.1:
                fr = torch.roll(fr, shifts=(6 if int(t * 30) % 2 else -6, 0), dims=(0, 1))
        # оценка «5»
        tg = P.t_out + 0.55
        if t >= tg:
            u = t - tg
            k = ease_back(u / 0.35)
            blit(fr, self.gcard, 305, 1335, min(1, u / 0.15), sc=0.6 + 0.4 * k)
            if u > 0.25:
                blit(fr, self.five, 305, 1360, min(1, (u - 0.25) / 0.12), sc=1.25 - 0.25 * ease_out((u - 0.25) / 0.2))
            if u > 0.45:
                i = min(11, int((u - 0.45) / 0.4 * 12))
                blit(fr, self.rings[i], 305, 1360)
        if t >= P.t_end - 1.5 / FPS:
            self.last = fr.clone()
        return fr

    def extra_sfx(self, P):
        o = P.off
        ev = [(0.33, paper(0.4, 0.3, self.seed)), (0.68, flip(0.4, self.seed)), (1.0, "pop"), (1.6, "whoosh")]
        for i, tt in enumerate(np.arange(11.75, 20.6, 1.0)):              # часы экзамена: тихо
            ev.append((o + tt, tick(2400 if i % 2 else 1900, 0.10, i)))
        tt, i = 20.95, 0
        while tt < P.t_ans:                                                # набор и ожидание: чаще и громче
            step = 0.5 if tt < P.t_find + 1.0 else 0.25
            ev.append((o + tt, tick(2600 if i % 2 else 2000, 0.16 + 0.1 * (tt > P.t_find + 1.0), i)))
            tt += step; i += 1
        ev += [(o + P.t_full + 0.22, thud(0.9, self.seed)), (o + P.t_full + 0.2, "boom"),
               (o + P.t_out + 0.8, scribble(0.45, 0.22, self.seed)), (o + P.t_out + 0.55, "pop"),
               (o + P.t_end + 0.02, bell(1.1, 0.2))]
        return ev
