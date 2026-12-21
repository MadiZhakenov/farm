"""ES YA, концепция 20 «До / после»: экран поделён — «ДО» (хаос дел: слова-стикеры вразнобой, трясутся) и «ПОСЛЕ»
(пустой чек-лист). Потом курс Егора с вопросом про список дел. В конце те же дела слетают из «ДО» в аккуратный список
«ПОСЛЕ» и отмечаются галочками. Только графика и типографика.
Переменные: набор дел/ситуация (TASKS + подписи плашек), раскладка хаоса (seed), цвета панелей, музыка, вопрос.
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe es_ya_core.py output/_work/es_ya/tests/ans_beforeafter.json 0 \
      output/_work/es_ya/tests/20_beforeafter.mp4 --concept beforeafter
"""
from __future__ import annotations

import math
import random

import torch
from PIL import Image, ImageDraw

from es_ya_w2_gfx import (BLK, DEV, H, MUSIC, RED, W, WHT, YEL, back, e_in, e_io, e_out, font, glow, pill, rrect_img, seg,
                          spr, src_frame, stamp, text_img, vgrad)

TASKS = ["отчёт", "позвонить маме", "купить продукты", "уборка", "спортзал", "письмо коллеге", "подарки"]
TAG_Q, TAG_A = "всё горит", "есть план"
SEAM = 870
ROW0, ROWS = 1030, 70
INK = (24, 24, 28)


class Hooks:
    music = MUSIC / "house_614889.mp3"
    music_db = -22

    def __init__(self, a, **kw):
        self.a, self._kw, self._ok = a, kw, False  # видеокарта — только внутри gpu_slot

    def _ensure(self):
        if not self._ok:
            self._ok = True
            self._build(**self._kw)

    def _build(self, seed: int = 3):
        rnd = random.Random(seed)
        top = vgrad((58, 12, 8), (24, 5, 3), h=SEAM) + glow(700, 500, 260, (90, 20, 10), h=SEAM)
        bot = vgrad((247, 245, 240), (232, 229, 222), h=H - SEAM)
        self.panels = torch.cat([top, bot], 0)
        self.panels[SEAM - 3:SEAM + 3] = torch.tensor(WHT, device=DEV).half()
        self.lab_do = spr(pill("ДО", font("display-heavy", 72), RED, WHT, padx=40, pady=14, r=22))
        self.lab_po = spr(pill("ПОСЛЕ", font("display-heavy", 72), YEL, BLK, padx=40, pady=14, r=22))
        self.hint = spr(text_img("смотрите в конце", font("text-medium", 40), fill=(120, 118, 112), shadow=0, pad=10))
        self.chaos, self.lst, self.pos = [], [], []
        cells = [(330, 420), (720, 400), (290, 560), (700, 590), (420, 720), (780, 760), (520, 470)]
        rnd.shuffle(cells)
        for i, s in enumerate(TASKS):
            kind = i % 3
            size = rnd.choice([60, 70, 80])
            if kind == 0:
                im = text_img(s, font("display-heavy", size), fill=WHT, shadow=0.7, pad=18)
            else:
                t = text_img(s, font("display-bold", size - 8), fill=BLK if kind == 1 else RED, shadow=0, pad=0)
                bg = rrect_img(t.size[0] + 44, t.size[1] + 26, 10, YEL if kind == 1 else WHT)
                bg.alpha_composite(t, (22, 13))
                im = bg
            self.chaos.append(spr(im))
            self.pos.append((cells[i][0] + rnd.uniform(-30, 30), cells[i][1] + rnd.uniform(-20, 20), rnd.uniform(-22, 22)))
            self.lst.append(spr(text_img(s, font("text-medium", 50), fill=INK, shadow=0, pad=8)))
        self.badge = spr(self._badge())
        box = rrect_img(52, 52, 12, None, outline=(150, 148, 140, 255), width=4)
        self.box = spr(box)
        self.bar = spr(rrect_img(360, 22, 11, (215, 212, 204, 255)))
        self.tick = spr(self._tick())
        self.tag_q = [spr(pill("ДО", font("display-heavy", 40), RED, WHT)),
                      spr(text_img(TAG_Q, font("text-medium", 42), fill=WHT, shadow=0.6, pad=16))]
        self.tag_a = [spr(pill("ПОСЛЕ", font("display-heavy", 40), YEL, BLK)),
                      spr(text_img(TAG_A, font("text-medium", 42), fill=WHT, shadow=0.6, pad=16))]
        self.egor0 = self.egor1 = None

    @staticmethod
    def _badge():
        im = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse((0, 0, 299, 299), fill=RED + (255,))
        d.text((150, 158), "!", font=font("display-heavy", 210), fill=WHT, anchor="mm")
        return im.resize((96, 96), Image.LANCZOS)

    @staticmethod
    def _tick():
        im = rrect_img(156, 156, 36, YEL)
        d = ImageDraw.Draw(im)
        d.line([(36, 82), (66, 112), (122, 46)], fill=BLK + (255,), width=17, joint="curve")
        return im.resize((52, 52), Image.LANCZOS)

    def plan_kw(self):
        self._ensure()
        return dict(scale=0.86, top=330)

    def pre_s(self, P):
        return 2.6

    def post_s(self, P):
        return 3.4

    # --- панели ---
    def _labels(self, fr, a=1.0):
        stamp(fr, self.lab_do, 160 + self.lab_do.shape[2] / 2, 262, alpha=a)
        stamp(fr, self.lab_po, 160 + self.lab_po.shape[2] / 2, SEAM + 75, alpha=a)

    def _chaos(self, fr, t, appear=None, alpha=None):
        for i, sp in enumerate(self.chaos):
            cx, cy, ang = self.pos[i]
            a = 1.0 if appear is None else seg(t, appear + 0.15 * i, appear + 0.15 * i + 0.2)
            al = (alpha[i] if alpha is not None else 1.0) * e_out(a)
            if al <= 0:
                continue
            jx, jy = 5 * math.sin(t * 37 + i * 1.7), 4 * math.cos(t * 29 + i * 2.3)
            stamp(fr, sp, cx + jx, cy + jy, sx=1.5 - 0.5 * e_out(a), ang=ang + 2.5 * math.sin(t * 21 + i), alpha=al)

    def _badges(self, fr, t, a):
        for j, (cx, cy) in enumerate([(880, 360), (200, 820), (860, 690)]):
            stamp(fr, self.badge, cx, cy, sx=(1 + 0.08 * math.sin(t * 18 + j)) * back(a), alpha=min(1, a * 3))

    def _rows(self, fr, a):
        for i in range(len(TASKS)):
            y = ROW0 + ROWS * i
            stamp(fr, self.box, 186, y, alpha=a)
            stamp(fr, self.bar, 260 + 180 + 40 * (i % 3), y, sx=0.55 + 0.15 * (i % 3), sy=1, alpha=a * 0.9)

    def pre_frames(self, P):
        self._ensure()
        self.egor0 = src_frame(0.0)
        for f in range(int(round(self.pre_s(P) * 30))):
            t = f / 30
            fr = self.panels.clone()
            self._labels(fr, e_out(seg(t, 0, 0.2)))
            stamp(fr, self.hint, 160 + self.lab_po.shape[2] + 20 + self.hint.shape[2] / 2, SEAM + 78, alpha=e_out(seg(t, 0.5, 0.8)))
            self._rows(fr, e_out(seg(t, 0.25, 0.6)))
            self._chaos(fr, t, appear=0.15)
            self._badges(fr, t, seg(t, 1.3, 1.5))
            # шторки: панели разъезжаются, под ними Егор (кадр 0 основы)
            d = e_in(seg(t, 2.2, 2.6))
            if d > 0:
                out = self.egor0.clone()
                sh = int(d * (SEAM + 40))
                if sh < SEAM:
                    out[:SEAM - sh] = fr[sh:SEAM]
                sb = int(d * (H - SEAM + 40))
                if SEAM + sb < H:
                    out[SEAM + sb:] = fr[SEAM:H - sb]
                fr = out
            yield fr

    def post_frames(self, P):
        self._ensure()
        self.egor1 = src_frame(35.4)
        n = int(round(self.post_s(P) * 30))
        land = [0.75 + 0.16 * i for i in range(len(TASKS))]
        for f in range(n):
            t = f / 30
            fr = self.panels.clone()
            self._labels(fr)
            self._rows(fr, 1 - seg(t, 0.6, 0.9))
            gone = [1 - 0.82 * seg(t, land[i] - 0.45, land[i] - 0.3) for i in range(len(TASKS))]
            self._chaos(fr, t, alpha=gone)
            self._badges(fr, t, 1 - seg(t, 0.5, 0.8))
            for i in range(len(TASKS)):
                k = seg(t, land[i] - 0.45, land[i])
                if k <= 0:
                    continue
                e = e_io(k)
                cx0, cy0, a0 = self.pos[i]
                wl = self.lst[i].shape[2]
                cx1, cy1 = 252 + wl / 2, ROW0 + ROWS * i
                cx = cx0 + (cx1 - cx0) * e
                cy = cy0 + (cy1 - cy0) * e - 120 * math.sin(math.pi * e)
                ang = a0 * (1 - e)
                r = self.lst[i].shape[1] / self.chaos[i].shape[1]
                stamp(fr, self.chaos[i], cx, cy, sx=1 + (r * 1.25 - 1) * e, ang=ang, alpha=1 - e_io(seg(k, 0.4, 0.9)))
                stamp(fr, self.lst[i], cx, cy, sx=1 / (r * 1.25) + (1 - 1 / (r * 1.25)) * e, ang=ang, alpha=e_io(seg(k, 0.4, 0.9)))
                stamp(fr, self.box, 186, cy1, alpha=e_out(seg(t, land[i] - 0.2, land[i])))
                tk = seg(t, land[i] + 0.05, land[i] + 0.25)
                stamp(fr, self.tick, 186, cy1, sx=back(tk), alpha=min(1, tk * 3))
            # вход панелей поверх последнего кадра Егора
            d = 1 - e_out(seg(t, 0, 0.35))
            if d > 0:
                out = self.egor1.clone()
                sh = int(d * (SEAM + 40))
                if sh < SEAM:
                    out[:SEAM - sh] = fr[sh:SEAM]
                sb = int(d * (H - SEAM + 40))
                if SEAM + sb < H:
                    out[SEAM + sb:] = fr[SEAM:H - sb]
                fr = out
            yield fr

    def _tag(self, fr, parts, a):
        if a <= 0:
            return fr
        w0, w1 = parts[0].shape[2], parts[1].shape[2] - 32
        x = 540 - (w0 + 12 + w1) / 2
        sc = 0.7 + 0.3 * back(a)
        stamp(fr, parts[0], 540 + (x + w0 / 2 - 540) * sc, 262, sx=sc, alpha=min(1, a * 2))
        stamp(fr, parts[1], 540 + (x + w0 + 12 + w1 / 2 - 540) * sc, 262, sx=sc, alpha=min(1, a * 2))
        return fr

    def overlay(self, t, fr, P):
        self._ensure()
        if P.t_type - 0.25 <= t < P.t_ans + 0.3:
            fr = self._tag(fr, self.tag_q, seg(t, P.t_type - 0.25, P.t_type + 0.05))
        elif P.t_ans + 0.3 <= t < P.t_out:
            fr = self._tag(fr, self.tag_a, seg(t, P.t_ans + 0.3, P.t_ans + 0.6) * (1 - seg(t, P.t_out - 0.15, P.t_out)))
        return fr

    def extra_sfx(self, P):
        o, e = P.off, P.off + P.t_end
        out = [(0.0, "whoosh")] + [(0.15 + 0.15 * i, "pop") for i in range(len(TASKS))] + [(1.3, "boom"), (2.2, "whoosh")]
        out += [(o + P.t_type - 0.25, "pop"), (o + P.t_ans + 0.3, "pop"), (e, "whoosh")]
        out += [(e + 0.75 + 0.16 * i + 0.05, "tick") for i in range(len(TASKS))] + [(e + 0.75 + 0.16 * 6 + 0.35, "ding")]
        return out
