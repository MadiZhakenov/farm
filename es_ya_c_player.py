"""ES YA #47 «Плеер онлайн-курса»: Егор внутри окна учебного плеера (своя, общая графика — не копия платформ).

Шапка «Курс по работе с ИИ · Урок 1 из 1», шкала прогресса с метками глав и таймкодом, подсказка главы при смене,
панель управления на частях с Егором (прячется на телефоне, как у настоящих плееров). До основы — пауза и нажатие ▶,
после — экран «Курс пройден на 100 %» с кольцом прогресса и звёздами оценки (без отзывов и чисел рейтинга).
Переменные: вопрос, название курса, названия глав, цвет акцента (красный / жёлтый), тема плеера (тёмная / светлая), финальная фраза.
  python es_ya_core.py output/_work/es_ya/tests/ans_player.json 0 output/_work/es_ya/tests/47_player.mp4 --concept player
"""
from __future__ import annotations

import subprocess

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFont

from es_ya_core import ROOT, DEV, H, W, SRC, FPS, ease, blur, _rrect
from es_ya_c_syllabus import fnt, tt, blend, shadow_card, check_tile, RED, YEL

S, WX, WY = 0.86, 76, 356          # окно видео: масштаб и левый верх
WW, WH = int(round(W * S)), int(round(H * S))
BAR_Y, BAR_X0, BAR_X1 = 322, 150, 930
TITLE = "Курс по работе с ИИ"


def src_frame(t: float) -> torch.Tensor:
    b = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(SRC), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True).stdout
    return torch.frombuffer(bytearray(b[:W * H * 3]), dtype=torch.uint8).view(H, W, 3).to(DEV).half()


def tri(dr, cx, cy, r, fill):
    dr.polygon([(cx - r * .5, cy - r * .8), (cx - r * .5, cy + r * .8), (cx + r * .9, cy)], fill=fill)


class Hooks:
    music = ROOT / "downloads/yt_music_fix_1119/noCID/lofi_568164.mp3"
    music_db = -22

    def __init__(self, a):
        self.a = a
        self._ready = False

    def _init(self):  # графика — уже внутри gpu_slot (не держим видеопамять в очереди)
        if self._ready:
            return
        self._ready = True
        bg = torch.zeros(H, W, 3, device=DEV, dtype=torch.half)
        y = torch.linspace(0, 1, H, device=DEV)[:, None, None].half()
        self.bg = bg + torch.tensor([14, 14, 18], device=DEV, dtype=torch.half) * (1 - y) + torch.tensor([24, 22, 28], device=DEV, dtype=torch.half) * y
        m = _rrect(WH, WW, 44).half()
        self.wmask = m[..., None]
        # шапка
        hd = Image.new("RGBA", (W, 120), (0, 0, 0, 0))
        d = ImageDraw.Draw(hd)
        d.line([(170, 30), (150, 52), (170, 74)], fill=(255, 255, 255), width=6, joint="curve")
        d.rounded_rectangle((200, 14, 276, 90), 20, fill=RED)
        tri(d, 240, 52, 22, (255, 255, 255))
        d.text((298, 10), TITLE, font=fnt("display-bold", 44), fill=(255, 255, 255))
        d.text((298, 64), "Урок 1 из 1", font=fnt("text-medium", 30), fill=(160, 160, 168))
        self.head = tt(hd)
        self.tcache: dict = {}
        # панель управления
        cp = Image.new("RGBA", (800, 170), (0, 0, 0, 0))
        d = ImageDraw.Draw(cp)
        d.rounded_rectangle((0, 0, 800, 170), 40, fill=(10, 10, 14, 185))
        cx = 400
        d.ellipse((cx - 52, 33, cx + 52, 137), fill=(255, 255, 255))
        d.rounded_rectangle((cx - 20, 62, cx - 8, 108), 4, fill=(10, 10, 14))
        d.rounded_rectangle((cx + 8, 62, cx + 20, 108), 4, fill=(10, 10, 14))
        for sx in (-1, 1):
            x0 = cx + sx * 170
            d.arc((x0 - 34, 51, x0 + 34, 119), 200 if sx < 0 else -20, 160 if sx < 0 else 340, fill=(255, 255, 255), width=6)
            f = fnt("text-bold", 24)
            d.text((x0 - d.textlength("10", font=f) / 2, 72), "10", font=f, fill=(255, 255, 255))
        f = fnt("text-bold", 30)
        d.rounded_rectangle((40, 62, 128, 108), 14, outline=(255, 255, 255), width=3)
        d.text((84 - d.textlength("1×", font=f) / 2, 66), "1×", font=f, fill=(255, 255, 255))
        d.rounded_rectangle((672, 62, 760, 108), 14, outline=(255, 255, 255), width=3)
        d.text((716 - d.textlength("CC", font=f) / 2, 66), "CC", font=f, fill=(255, 255, 255))
        self.ctrl = tt(cp)
        # большая кнопка ▶ (заставка)
        pb = Image.new("RGBA", (220, 220), (0, 0, 0, 0))
        d = ImageDraw.Draw(pb)
        d.ellipse((0, 0, 219, 219), fill=(255, 255, 255, 235))
        tri(d, 118, 110, 62, RED)
        self.play = tt(pb)
        # финал: кольцо, звёзды, текст
        self.star0 = tt(self._star((90, 90, 98)))
        self.star1 = tt(self._star(YEL))
        cd, self.cpad = shadow_card(800, 760, 48, (24, 24, 30, 255))
        d = ImageDraw.Draw(cd)
        p = self.cpad
        s = "Курс пройден"
        f = fnt("display-heavy", 70)
        d.text((p + 400 - d.textlength(s, font=f) / 2, p + 360), s, font=f, fill=(255, 255, 255))
        s = "на 100 %"
        d.text((p + 400 - d.textlength(s, font=f) / 2, p + 440), s, font=f, fill=YEL)
        s = "Оцените урок"
        f = fnt("text-medium", 34)
        d.text((p + 400 - d.textlength(s, font=f) / 2, p + 560), s, font=f, fill=(170, 170, 178))
        self.card = tt(cd)
        self.ok = tt(check_tile(64))
        self.chapters = None

    @staticmethod
    def _star(col):
        s = 4
        im = Image.new("RGBA", (84 * s, 84 * s), (0, 0, 0, 0))
        c, R, r = 42 * s, 40 * s, 17 * s
        pts = [(c + (R if i % 2 == 0 else r) * np.sin(np.pi * i / 5), c - (R if i % 2 == 0 else r) * np.cos(np.pi * i / 5)) for i in range(10)]
        ImageDraw.Draw(im).polygon(pts, fill=col)
        return im.resize((84, 84), Image.LANCZOS)

    def text(self, s, size=30, col=(200, 200, 208), w="text-medium"):
        k = (s, size, col, w)
        if k not in self.tcache:
            f = fnt(w, size)
            im = Image.new("RGBA", (int(ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(s, font=f)) + 8, size + 16), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((2, 2), s, font=f, fill=col)
            self.tcache[k] = tt(im)
        return self.tcache[k]

    def plan_kw(self):
        self._init()
        return dict(scale=0.94, top=70)

    def chaps(self, P):
        if self.chapters is None:
            self.chapters = [(0.0, "Вступление"), (11.0, "Открываем ya.ru"), (16.3, "Пишем вопрос"), (P.t_find, "Нажимаем «Найти»"),
                             (P.t_ans, "Ответ ИИ"), (P.t_out, "Итог")]
        return self.chapters

    # --- композиция кадра ---
    def compose(self, fr, t_base, P, ctrl_a=0.0):
        out = self.bg.clone()
        sm = F.interpolate(fr.permute(2, 0, 1)[None].float(), size=(WH, WW), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()
        h = min(WH, H - WY)
        reg = out[WY:WY + h, WX:WX + WW]
        m = self.wmask[:h]
        out[WY:WY + h, WX:WX + WW] = reg * (1 - m) + sm[:h] * m
        out = blend(out, self.head, 0, 196)
        # шкала прогресса с главами
        total = P.t_end
        ch = self.chaps(P)
        bounds = [c[0] for c in ch] + [total]
        span = BAR_X1 - BAR_X0
        cur = min(max(t_base, 0), total)
        for i in range(len(ch)):
            x0 = BAR_X0 + span * bounds[i] / total + (3 if i else 0)
            x1 = BAR_X0 + span * bounds[i + 1] / total - (3 if i < len(ch) - 1 else 0)
            out[BAR_Y:BAR_Y + 8, int(x0):int(x1)] = torch.tensor([70, 70, 78], device=DEV, dtype=out.dtype)
            xf = min(x1, BAR_X0 + span * cur / total)
            if xf > x0:
                out[BAR_Y:BAR_Y + 8, int(x0):int(xf)] = torch.tensor(RED, device=DEV, dtype=out.dtype)
        xs = int(BAR_X0 + span * cur / total)
        out[BAR_Y - 7:BAR_Y + 15, xs - 4:xs + 5] = 255
        tc = f"{int(cur) // 60}:{int(cur) % 60:02d} / {int(total) // 60}:{int(total) % 60:02d}"
        tx = self.text(tc, 28, (170, 170, 178))
        out = blend(out, tx, BAR_X1 - tx.shape[1], 262)
        # подсказка главы
        for i, (t0, name) in enumerate(ch):
            if t0 <= t_base < t0 + 1.8 and t_base >= 0:
                k = min(ease((t_base - t0) / 0.25), ease((t0 + 1.8 - t_base) / 0.25))
                pill = self.pill(f"Глава {i + 1} · {name}")
                out = blend(out, pill, 150 - (1 - k) * 60, 390, a=k)
        if ctrl_a > 0:
            out = blend(out, self.ctrl, 140, 1350, a=ctrl_a)
        return out

    def pill(self, s):
        k = ("pill", s)
        if k not in self.tcache:
            f = fnt("text-bold", 32)
            w = int(ImageDraw.Draw(Image.new("RGBA", (1, 1))).textlength(s, font=f)) + 60
            im = Image.new("RGBA", (w, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, w - 1, 63), 32, fill=(10, 10, 14, 215))
            d.ellipse((22, 25, 36, 39), fill=RED)
            d.text((48, 12), s, font=f, fill=(255, 255, 255))
            self.tcache[k] = tt(im)
        return self.tcache[k]

    def ctrl_alpha(self, t, P):
        if t < 11.3:
            return min(1.0, ease((11.3 - t) / 0.3))
        if t > P.t_out + 0.5:
            return ease((t - P.t_out - 0.5) / 0.3)
        return 0.0

    def overlay(self, t, fr, P):
        return self.compose(fr, t, P, self.ctrl_alpha(t, P))

    # --- до: пауза → ▶ ---
    def pre_s(self, P):
        return 0.9

    def pre_frames(self, P):
        f0 = src_frame(0.0)
        for i in range(int(0.9 * FPS)):
            t = i / FPS
            fr = f0 * 0.62 if t < 0.55 else f0 * (0.62 + 0.38 * ease((t - 0.55) / 0.3))
            out = self.compose(fr, 0.0, P, 1.0)
            if t < 0.55:
                sc = 1.0 - 0.08 * ease((t - 0.42) / 0.13) if t > 0.42 else 1.0
                out = blend(out, self.play, 540 - 110, 900, a=1.0, scale=sc)
            else:
                k = (t - 0.55) / 0.25
                out = blend(out, self.play, 540 - 110, 900, a=max(0, 1 - k), scale=1 + 0.5 * k)
            yield out.clamp(0, 255).byte().cpu().numpy()

    # --- после: «Курс пройден на 100 %» ---
    def post_s(self, P):
        return 3.0

    def post_frames(self, P):
        last = src_frame(35.5)
        bl = blur(last.byte()) * 0.5
        n = int(3.0 * FPS)
        for i in range(n):
            t = i / FPS
            out = self.compose(bl, P.t_end, P, 0.0)
            k = ease(t / 0.35)
            cx, cy = 540, 980
            out = blend(out, self.card, 140 - self.cpad, 520 - self.cpad + (1 - k) * 120, a=k)
            # кольцо прогресса 0→100 %
            p = ease((t - 0.25) / 0.8)
            out = self.ring(out, cx, 690 + (1 - k) * 120, 120, p, k)
            pct = self.text(f"{int(round(p * 100))} %", 64, (255, 255, 255), "display-heavy")
            if p < 1:
                out = blend(out, pct, cx - pct.shape[1] / 2, 690 - 40 + (1 - k) * 120, a=k)
            else:
                q = (t - 1.05) / 0.2
                out = blend(out, self.ok, cx - 32, 690 - 32, scale=1 + 0.5 * np.sin(np.pi * min(1, q)) if q < 1 else 1.0)
            for j in range(5):
                tj = 1.35 + j * 0.13
                x = 540 - 2.5 * 104 + j * 104 + 10
                out = blend(out, self.star0, x, 1150 + (1 - k) * 120, a=k)
                if t >= tj:
                    q = (t - tj) / 0.2
                    out = blend(out, self.star1, x, 1150, scale=1 + 0.45 * np.sin(np.pi * min(1, q)) if q < 1 else 1.0)
            yield out.clamp(0, 255).byte().cpu().numpy()

    def ring(self, out, cx, cy, r, p, a):
        cy = int(cy)
        yy = torch.arange(cy - r - 12, cy + r + 12, device=DEV).float()[:, None]
        xx = torch.arange(cx - r - 12, cx + r + 12, device=DEV).float()[None]
        d = torch.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
        ring = torch.clamp(1 - torch.abs(d - r) / 9, 0, 1)
        ang = (torch.atan2(xx - cx, -(yy - cy)) / (2 * np.pi)) % 1.0
        on = (ang <= p).float()
        col = torch.tensor([70, 70, 78], device=DEV)[None, None] * (1 - on[..., None]) + torch.tensor(RED, device=DEV)[None, None] * on[..., None]
        al = (ring * a)[..., None].half()
        y0, x0 = cy - r - 12, cx - r - 12
        reg = out[y0:y0 + ring.shape[0], x0:x0 + ring.shape[1]]
        out[y0:y0 + ring.shape[0], x0:x0 + ring.shape[1]] = reg * (1 - al) + col.half() * al
        return out

    def extra_sfx(self, P):
        o = P.off
        ev = [(0.5, "tap"), (0.6, "whoosh")]
        for t0, _ in self.chaps(P)[1:]:
            ev.append((o + t0, "pop"))
        e = o + P.t_end
        ev += [(e, "whoosh"), (e + 0.25, "riser"), (e + 1.05, "ding")] + [(e + 1.35 + j * 0.13, "tick") for j in range(5)]
        return ev
