"""ES YA, концепция 24 «Вопрос из комментариев»: своя карточка комментария (не интерфейс площадки: аватар-инициалы,
нейтральное имя, без счётчиков) «А как спросить у ИИ про …?» → маркер по сути вопроса → «Отвечаем в этом видео» →
карточка ужимается в стикер над Егором → курс с этим вопросом (сверху строка «Ответ для …») → в конце штамп «ОТВЕЧЕНО»
и «Ваш вопрос — следующий».
Переменные: комментарий (COMMENT: имя, инициалы, строки, выделенная строка), цвет аватара, музыка, вопрос.
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe es_ya_core.py output/_work/es_ya/tests/ans_comment.json 0 \
      output/_work/es_ya/tests/24_comment.mp4 --concept comment
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw

from es_ya_w2_gfx import (BLK, MUSIC, RED, WHT, YEL, back, e_in, e_io, e_out, font, pill, rrect_img, seg, spr, src_frame,
                          stamp, text_img, drop_shadow, zoom)

COMMENT = dict(name="Аня К.", ini="АК", av=YEL, lines=["А как спросить у ИИ", "про вечное:", "«Ну что, когда свадьба?»"], hl=2,
               short="«Ну что, когда свадьба?»", to="Ане К.")
CW = 800
CX, CY = 540, 800          # карточка в начале
SX, SY, SS = 540, 1190, 0.6  # стикер над Егором (ниже лица, выше плашки «ЕГОР СВИРСКИЙ»)
GREY = (138, 138, 142)


def avatar(ini: str, d: int, bg) -> Image.Image:
    im = Image.new("RGBA", (d * 3, d * 3), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse((0, 0, d * 3 - 1, d * 3 - 1), fill=bg + (255,))
    dr.text((d * 1.5, d * 1.55), ini, font=font("display-bold", int(d * 1.2)), fill=BLK + (255,), anchor="mm")
    return im.resize((d, d), Image.LANCZOS)


class Hooks:
    music = MUSIC / "lofi_573883.mp3"
    music_db = -21

    def __init__(self, a, **kw):
        self.a, self._kw, self._ok = a, kw, False  # видеокарта — только внутри gpu_slot

    def _ensure(self):
        if not self._ok:
            self._ok = True
            self._build(**self._kw)

    def _build(self):
        C = COMMENT
        f = font("text-medium", 52)
        asc, desc = f.getmetrics()
        lh = 66
        top = 176
        h = top + lh * len(C["lines"]) + 96
        card = rrect_img(CW, h, 44, WHT)
        d = ImageDraw.Draw(card)
        card.alpha_composite(avatar(C["ini"], 92, C["av"]), (40, 40))
        d.text((156, 82), C["name"], font=font("text-bold", 40), fill=BLK, anchor="ls")
        d.text((156, 124), "комментарий", font=font("text-regular", 30), fill=GREY, anchor="ls")
        self.hl_box = None
        for i, s in enumerate(C["lines"]):
            y = top + lh * i + asc
            if i == C["hl"]:
                wl = f.getlength(s)
                self.hl_box = (40 - 10, top + lh * i - 2, 40 + wl + 10, top + lh * i + lh + 2)
                self.hl_text = (s, y)
                continue
            d.text((40, y), s, font=f, fill=BLK, anchor="ls")
        d.text((40, h - 40), "Ответить", font=font("text-medium", 32), fill=GREY, anchor="ls")
        self.ch, self.cw = h, CW
        self.card = spr(drop_shadow(card, pad=60))
        x0, y0, x1, y1 = self.hl_box
        self.hl = spr(rrect_img(int(x1 - x0), int(y1 - y0), 10, YEL))
        t = Image.new("RGBA", (int(x1 - x0), int(y1 - y0)), (0, 0, 0, 0))
        ImageDraw.Draw(t).text((10, self.hl_text[1] - y0), self.hl_text[0], font=f, fill=BLK, anchor="ls")
        self.hl_t = spr(t)
        self.rub = spr(pill("ВОПРОС ИЗ КОММЕНТАРИЕВ", font("display-bold", 40), RED, WHT, padx=36, pady=16))
        self.chip = spr(drop_shadow(pill("Отвечаем в этом видео", font("display-bold", 44), YEL, BLK, padx=40, pady=20), blur=16,
                                    alpha=0.35, dy=8, pad=30))
        # строка над телефоном: аватар + «Ане К.: «…»»
        av = avatar(C["ini"], 58, C["av"])
        tx = text_img(f"{C['to']}: {C['short']}", font("text-medium", 36), fill=BLK, shadow=0, pad=0)
        bar = rrect_img(av.size[0] + tx.size[0] + 64, 82, 41, WHT)
        bar.alpha_composite(av, (12, 12))
        bar.alpha_composite(tx, (12 + av.size[0] + 18, (82 - tx.size[1]) // 2))
        self.bar = spr(drop_shadow(bar, blur=14, alpha=0.4, dy=6, pad=24))
        st = Image.new("RGBA", (620, 190), (0, 0, 0, 0))
        sd = ImageDraw.Draw(st)
        sd.rounded_rectangle((8, 8, 611, 181), 24, outline=RED + (255,), width=12)
        sd.text((310, 100), "ОТВЕЧЕНО", font=font("display-heavy", 104), fill=RED + (255,), anchor="mm")
        self.stampi = spr(st)
        self.next = spr(text_img(["Ваш вопрос —", "следующий"], font("display-heavy", 76), fill=WHT, shadow=0.6))
        self.bg0 = self.bg1 = None

    def _card(self, fr, cx, cy, s, a, hl):
        """Карточка с маркером (hl 0..1 — доля протяжки маркера) в масштабе s с центром (cx, cy)."""
        stamp(fr, self.card, cx, cy, sx=s, alpha=a)
        x0, y0, x1, y1 = self.hl_box
        ox, oy = cx - self.cw / 2 * s, cy - self.ch / 2 * s
        if hl > 0:
            w = (x1 - x0) * hl
            stamp(fr, self.hl, ox + (x0 + w / 2) * s, oy + (y0 + y1) / 2 * s, sx=s * hl, sy=s, alpha=a)
        stamp(fr, self.hl_t, ox + (x0 + x1) / 2 * s, oy + (y0 + y1) / 2 * s, sx=s, alpha=a)

    def plan_kw(self):
        self._ensure()
        return dict(scale=0.86, top=330)

    def pre_s(self, P):
        return 2.5

    def post_s(self, P):
        return 2.0

    def pre_frames(self, P):
        self._ensure()
        from es_ya_core import blur
        e0 = src_frame(0.0)
        b0 = blur(e0) * 0.5
        for f in range(int(round(self.pre_s(P) * 30))):
            t = f / 30
            m = e_io(seg(t, 2.05, 2.45))  # уход в стикер, фон резкий
            fr = (b0 * (1 - m) + e0 * m)
            if m < 1:
                fr = zoom(fr, 1.08 - 0.05 * t / 2.5 - 0.03 * m)
            ra = e_out(seg(t, 0.0, 0.3)) * (1 - seg(t, 1.95, 2.15))
            stamp(fr, self.rub, CX, 330 - 60 * (1 - e_out(seg(t, 0, 0.3))), alpha=ra)
            k = seg(t, 0.12, 0.5)
            s = (0.65 + 0.35 * back(k)) * (1 - m) + SS * m
            cx, cy = CX + (SX - CX) * m, CY + (SY - CY) * m
            self._card(fr, cx, cy, s, min(1, k * 3), e_io(seg(t, 0.75, 1.15)))
            ck = seg(t, 1.3, 1.55)
            stamp(fr, self.chip, CX, CY + self.ch / 2 + 90, sx=back(ck) * (1 - m), alpha=min(1, ck * 3) * (1 - m))
            yield fr

    def post_frames(self, P):
        self._ensure()
        from es_ya_core import blur
        e1 = src_frame(35.4)
        b1 = blur(e1) * 0.5
        for f in range(int(round(self.post_s(P) * 30))):
            t = f / 30
            m = e_io(seg(t, 0, 0.3))
            fr = e1 * (1 - m) + b1 * m
            k = seg(t, 0.0, 0.35)
            self._card(fr, CX, CY - 60, 0.7 + 0.3 * back(k), min(1, k * 3), 1.0)
            sk = seg(t, 0.45, 0.62)
            shake = 10 * math.exp(-(t - 0.62) * 9) * math.sin(t * 70) if t > 0.62 else 0
            stamp(fr, self.stampi, CX + 60 + shake, CY - 60 + self.ch / 2 - 30, sx=2.2 - 1.2 * e_out(sk), ang=-9, alpha=e_out(sk * 1.5))
            nk = seg(t, 0.95, 1.3)
            stamp(fr, self.next, CX, 1330 + 40 * (1 - e_out(nk)), alpha=e_out(nk))
            yield fr

    def overlay(self, t, fr, P):
        self._ensure()
        if t < 10.45:  # стикер над Егором (ниже лица), уходит перед телефоном
            k = seg(t, 10.15, 10.45)
            self._card(fr, SX, SY - 40 * e_in(k), SS * (1 - 0.4 * e_in(k)), 1 - k, 1.0)
        elif P.t_type - 0.25 <= t < P.t_out:
            a = seg(t, P.t_type - 0.25, P.t_type + 0.05) * (1 - seg(t, P.t_out - 0.15, P.t_out))
            stamp(fr, self.bar, 540, 262, sx=0.7 + 0.3 * back(a), alpha=min(1, a * 2))
        return fr

    def extra_sfx(self, P):
        o, e = P.off, P.off + P.t_end
        return [(0.02, "whoosh"), (0.15, "pop"), (0.8, "tick"), (1.3, "tap"), (2.05, "whoosh"),
                (o + 10.15, "pop"), (o + P.t_type - 0.25, "pop"),
                (e, "whoosh"), (e + 0.05, "pop"), (e + 0.47, "boom"), (e + 0.95, "ding")]
