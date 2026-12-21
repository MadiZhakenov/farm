"""ES YA #23 «Переписка с мамой»: чат (свой нейтральный дизайн) → видео-сообщение раскрывается в ролик → чат «Мам, теперь ты умеешь».

Переменные (v): кто пишет (мама/бабушка/папа/начальник) и обращения, цветовая схема чата, музыка; вопрос — из ответа.
"""
from __future__ import annotations

import hashlib
import os

import numpy as np
import torch

import es_ya_kit_cms as K
from es_ya_kit_cms import W, H, FPS, DEV, RED, YEL, WHT, BLK, Spr, put

WHO = [
    dict(name="Мама", ini="М", q="Сынок, как этой нейросетью пользоваться?", q2="Только объясни попроще",
         a1="Смотри, мам, тут всё просто", a2="Мам, теперь ты умеешь", r="Ого, и правда просто!"),
    dict(name="Бабушка", ini="Б", q="Внучек, как этой нейросетью пользоваться?", q2="Я в этом ничего не понимаю",
         a1="Ба, смотри, это легко", a2="Ба, теперь ты умеешь", r="Ну надо же, получилось!"),
    dict(name="Папа", ini="П", q="Сын, как этой нейросетью пользоваться?", q2="Без умных слов только",
         a1="Пап, смотри, всё просто", a2="Пап, теперь ты умеешь", r="Понял. Спасибо, сын"),
    dict(name="Начальник", ini="Н", q="Как этой нейросетью пользоваться?", q2="Объясните коротко",
         a1="Вот коротко, посмотрите", a2="Теперь вы умеете", r="Отлично, спасибо!"),
]
THEMES = [
    dict(card=(20, 20, 23), head=(30, 30, 34), inc=(44, 44, 50), inc_t=WHT, out=RED, out_t=WHT, sub=(142, 142, 147), acc=RED,
         field=(38, 38, 43), tint=0.42),
    dict(card=(20, 20, 23), head=(30, 30, 34), inc=(44, 44, 50), inc_t=WHT, out=YEL, out_t=BLK, sub=(142, 142, 147), acc=YEL,
         field=(38, 38, 43), tint=0.42),
    dict(card=(244, 242, 238), head=(255, 255, 255), inc=(255, 255, 255), inc_t=BLK, out=RED, out_t=WHT, sub=(120, 120, 126),
         acc=RED, field=(232, 230, 226), tint=0.5),
]
MUSIC = ["warm_acoustic_232912", "lofi_568164", "lofi_573883", "piano_508963"]

CX0, CX1, CY0, CY1 = 108, 972, 176, 1566          # карточка чата
HEAD_B = 330                                      # низ шапки
IN_T = 1424                                       # верх строки ввода
AREA = (HEAD_B, IN_T - 8)
BX0, BX1 = 146, 934                               # края пузырей
VW, VH = 330, 586                                 # видео-пузырь
PRE_S, POST_S = 3.0, 3.4
GAP = 14


class Hooks:
    def __init__(self, a: dict, v: int | None = None):
        self.a = a
        env = os.environ.get("ES_YA_VAR")
        v = v if v is not None else (int(env) if env else int(hashlib.md5(a["q"].encode()).hexdigest(), 16) % 48)
        self.v = v
        self.who = WHO[v % 4] if v else WHO[0]
        self.T = THEMES[v % 3]
        self.music = K.MUSIC_DIR / f"{MUSIC[v % 4]}.mp3"
        self.music_db = -21.0
        self.boxes = []
        self._built = False

    def plan_kw(self):
        return dict(scale=0.86, top=336, hold=1.3)

    # ---------- графика ----------
    def _bubble(self, text: str, side: str):
        T = self.T
        col, tc = (T["inc"], T["inc_t"]) if side == "in" else (T["out"], T["out_t"])
        f = K.font("text-medium", 40)
        words, lines, cur = text.split(), [], ""
        for wd in words:
            t2 = (cur + " " + wd).strip()
            if f.getlength(t2) > 540 and cur:
                lines.append(cur); cur = wd
            else:
                cur = t2
        lines.append(cur)
        txt, _, bb = K.text_block(lines, "text-medium", 40, color=tc, lh=1.28, align="left", shadow=False)
        tm, _, _ = K.text_block(["20:14"], "text-regular", 24, color=tuple(list(tc[:3])) + (150,), shadow=False)
        tw = bb[2] - bb[0]
        bw = int(max(tw + 60, tw + 30 + tm.width - 10 if len(lines) == 1 else tw + 60, 150))
        last_w = K.font("text-medium", 40).getlength(lines[-1])
        extra = 30 if (len(lines) > 1 and last_w + tm.width + 20 > tw) or (len(lines) == 1 and False) else 0
        if len(lines) == 1:
            bw = int(tw + tm.width + 74)
        bh = int(bb[3] - bb[1] + 46 + extra)
        img = K.rrect_img(bw, bh, 34, col, small_corner="bl" if side == "in" else "br", r_small=8)
        img.alpha_composite(txt, (30 - bb[0], 22 - bb[1]))
        img.alpha_composite(tm, (bw - tm.width - 18, bh - tm.height - 8))
        return img

    def _build(self):
        if self._built:
            return
        T, who = self.T, self.who
        from PIL import Image
        # карточка: тело + шапка + строка ввода
        card = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        body = K.rrect_img(CX1 - CX0, CY1 - CY0, 54, T["card"] + (250,))
        card.alpha_composite(body, (CX0, CY0))
        head = K.rrect_img(CX1 - CX0, HEAD_B - CY0, 54, T["head"] + (255,))
        card.alpha_composite(head.crop((0, 0, head.width, head.height)), (CX0, CY0))
        sq = Image.new("RGBA", (CX1 - CX0, 40), T["head"] + (255,))
        card.alpha_composite(sq, (CX0, HEAD_B - 40))
        av = K.circle_img(92, grad=((252, 120, 60), RED) if T["acc"] == RED else ((255, 224, 90), (255, 170, 0)))
        card.alpha_composite(av, (152, 208))
        ini, p, bb = K.text_block([who["ini"]], "display-heavy", 50, color=WHT if T["acc"] == RED else BLK, shadow=False)
        card.alpha_composite(ini, (152 + 46 - (bb[0] + bb[2]) // 2, 254 - (bb[1] + bb[3]) // 2))
        nm, _, nbb = K.text_block([who["name"]], "display-bold", 44, color=T["inc_t"] if T["card"][0] > 128 else WHT, shadow=False,
                                  align="left")
        card.alpha_composite(nm, (268 - nbb[0], 212 - nbb[1]))
        self.boxes.append(("имя", (268, 212, 268 + nbb[2] - nbb[0], 212 + nbb[3] - nbb[1])))
        fld = K.rrect_img(640, 92, 46, T["field"] + (255,))
        card.alpha_composite(fld, (150, IN_T + 18))
        ph, _, pbb = K.text_block(["Сообщение"], "text-regular", 36, color=T["sub"], shadow=False, align="left")
        card.alpha_composite(ph, (190 - pbb[0], IN_T + 64 - (pbb[1] + pbb[3]) // 2))
        snd_c = K.circle_img(92, fill=T["acc"])
        card.alpha_composite(snd_c, (836, IN_T + 18))
        ar = K.share_icon(50, color=WHT if T["acc"] == RED else BLK).rotate(0)
        card.alpha_composite(ar, (836 + 21, IN_T + 18 + 20))
        self.card = Spr(card)
        st_on, _, sbb = K.text_block(["в сети"], "text-regular", 30, color=T["sub"], shadow=False, align="left")
        st_ty, _, _ = K.text_block(["печатает…"], "text-regular", 30, color=T["acc"], shadow=False, align="left")
        self.st_on, self.st_ty = Spr(st_on, 268 - sbb[0], 268 - sbb[1]), Spr(st_ty, 268 - sbb[0], 268 - sbb[1])
        # пузыри
        self.b_q = Spr(self._bubble(who["q"], "in"))
        self.b_q2 = Spr(self._bubble(who["q2"], "in"))
        self.b_a1 = Spr(self._bubble(who["a1"], "out"))
        self.b_a2 = Spr(self._bubble(who["a2"], "out"))
        self.b_r = Spr(self._bubble(who["r"], "in"))
        self.b_typ = Spr(K.rrect_img(150, 86, 34, T["inc"], small_corner="bl", r_small=8))
        dot = K.circle_img(18, fill=T["sub"])
        self.dot = Spr(dot)
        self.heart = Spr(K.circle_img(64, fill=T["head"]))
        self.heart_in = Spr(K.heart_img(40, RED))
        # видео-пузырь: оверлеи (кнопка, длительность)
        play = K.circle_img(112, fill=(0, 0, 0, 120))
        from PIL import ImageDraw
        d = ImageDraw.Draw(play)
        d.polygon([(44, 32), (44, 80), (84, 56)], fill=WHT)
        self.play = Spr(play)
        self._built = True

    def _video_bubble(self, frame: torch.Tensor) -> Spr:
        img = torch.nn.functional.interpolate(frame.permute(2, 0, 1)[None].float(), size=(VH, VW), mode="bilinear",
                                              antialias=True)[0].permute(1, 2, 0).half()
        m = K.rrect_mask(VH, VW, 30)
        return Spr(p=img * m[..., None], a=m)

    def _dur_chip(self, P):
        if not hasattr(self, "dur"):
            s = int(P.t_end + PRE_S + POST_S)
            chip, _, bb = K.text_block([f"0:{s:02d}"], "text-medium", 28, color=WHT, shadow=False)
            bg = K.rrect_img(chip.width + 20, chip.height + 6, 16, (0, 0, 0, 140))
            bg.alpha_composite(chip, (10, 3))
            self.dur = Spr(bg)
        return self.dur

    # ---------- раскладка чата ----------
    def _layout(self, msgs, t):
        """msgs: [(вид, спрайт, сторона, t_in, t_out)] → [(вид, спрайт, сторона, x, y, масштаб, альфа)], снизу вверх."""
        out, bottom = [], AREA[1]
        vis = [m for m in msgs if m[3] <= t and (m[4] is None or t < m[4])]
        for kind, s, side, t0, t1 in reversed(vis):
            dt = t - t0
            k = K.ease_out(dt / 0.2)
            h = s.h if kind != "video" else VH
            w = s.w if kind != "video" else VW
            # тип. пузырь, сменённый сообщением, → рост от его высоты
            h0 = 86 if kind == "msg" and side == "in" and any(m[0] == "typing" and abs(m[4] - t0) < 1e-6 for m in msgs) else 0
            hh = h0 + (h - h0) * k
            y = bottom - h
            x = BX0 if side == "in" else BX1 - w
            out.append((kind, s, side, x, y, K.pop(dt, 0.26, 0.6, 0.05), min(1.0, dt / 0.08), t0))
            bottom -= hh + GAP * (1 if k > 0 else 0)
        return out

    def _draw_chat(self, fr, msgs, t, vid: Spr | None, hide_video=False):
        put(fr, self.card)
        typing = False
        for kind, s, side, x, y, sc, al, t0 in self._layout(msgs, t):
            anc = (0, 1) if side == "in" else (1, 1)
            if kind == "typing":
                typing = True
                put(fr, s, x, y, scale=sc, alpha=al, anchor=anc, clip=AREA)
                for i in range(3):
                    ph = (t * 2.4 - i * 0.2) % 1.0
                    dy = -9 * max(0.0, np.sin(ph * 2 * np.pi))
                    put(fr, self.dot, x + 38 + i * 28, y + 34 + dy, alpha=al * (0.55 + 0.45 * (dy < -2)), clip=AREA)
            elif kind == "video":
                if not hide_video:
                    put(fr, vid, x, y, scale=sc, alpha=al, anchor=anc, clip=AREA)
                    put(fr, self.play, x + (VW - self.play.w) / 2, y + (VH - self.play.h) / 2, alpha=al, clip=AREA)
                    d = self.dur
                    put(fr, d, x + 14, y + VH - d.h - 14, alpha=al, clip=AREA)
                self._vid_rect = (x, y)
            else:
                put(fr, s, x, y, scale=sc, alpha=al, anchor=anc, clip=AREA)
                if s is self.b_a2 and getattr(self, "_heart_t", None) is not None and t >= self._heart_t:
                    hs = K.pop(t - self._heart_t, 0.3, 0.3, 0.2)
                    hx, hy = x - 30, y + s.h - 40
                    put(fr, self.heart, hx, hy, scale=hs, clip=AREA)
                    put(fr, self.heart_in, hx + 12, hy + 13, scale=hs, anchor=(0.5, 0.5), clip=AREA)
        put(fr, self.st_ty if typing else self.st_on)
        return fr

    def _bg(self, frame):
        T = self.T
        b = K.core.blur(frame) * T["tint"]
        return b

    # ---------- вставка ДО ----------
    def pre_s(self, P):
        return PRE_S

    def pre_frames(self, P):
        self._build()
        self._dur_chip(P)
        f0 = K.first_frame()
        bg = self._bg(f0)
        vid = self._video_bubble(f0)
        msgs = [("typing", self.b_typ, "in", 0.0, 0.42), ("msg", self.b_q, "in", 0.42, None),
                ("typing", self.b_typ, "in", 0.8, 1.2), ("msg", self.b_q2, "in", 1.2, None),
                ("msg", self.b_a1, "out", 1.6, None), ("video", vid, "out", 2.0, None)]
        T_TAP, T_EXP, D_EXP = 2.45, 2.55, 0.45
        for i in range(int(round(PRE_S * FPS))):
            t = i / FPS
            fr = bg.clone()
            sc = 0.97 + 0.03 * K.ease_out(t / 0.25)
            self._draw_chat(fr, msgs, t, vid, hide_video=t >= T_EXP)
            if t >= T_TAP and t < T_EXP:  # нажатие на «плей»
                x, y = self._vid_rect
                put(fr, self.play, x + (VW - self.play.w) / 2, y + (VH - self.play.h) / 2, scale=0.85)
            if t >= T_EXP:
                k = K.ease_in_out((t - T_EXP) / D_EXP)
                if i == int(round(PRE_S * FPS)) - 1:
                    k = 1.0
                x0, y0 = self._vid_rect
                x, y = x0 + (0 - x0) * k, y0 + (0 - y0) * k
                w, h = VW + (W - VW) * k, VH + (H - VH) * k
                fr *= (1 - 0.5 * k)
                K.blit_rect(fr, f0, x, y, w, h, 30 * (1 - k))
            yield fr

    # ---------- поверх основы ----------
    def _top_card(self):
        if not hasattr(self, "topc"):
            T, who = self.T, self.who
            from PIL import Image
            img = K.rrect_img(800, 112, 30, (24, 24, 28, 235))
            img.alpha_composite(K.rrect_img(8, 76, 4, T["acc"]), (22, 18))
            nm, _, b1 = K.text_block([who["name"]], "text-bold", 30, color=T["acc"], shadow=False, align="left")
            q, _, b2 = K.text_block([who["q"]], "text-regular", 32, color=WHT, shadow=False, align="left")
            img.alpha_composite(nm, (48 - b1[0], 18 - b1[1]))
            img.alpha_composite(q, (48 - b2[0], 60 - b2[1]))
            self.topc = Spr(img, 140, 206)
            self.boxes.append(("плашка сверху", (140, 206, 940, 318)))
            if 48 + b2[2] - b2[0] > 790:
                self.boxes.append(("вопрос мамы шире плашки", (140, 206, 1000, 318)))
        return self.topc

    def overlay(self, t, fr, P):
        c = self._top_card()
        for a, b in ((11.9, 14.75), (P.t_type - 0.2, P.t_out - 0.05)):
            if a <= t < b:
                k = K.ease_out((t - a) / 0.25) * (1 - K.ease_in((t - (b - 0.2)) / 0.2))
                put(fr, c, 140, 206 - 40 * (1 - k), alpha=k)
        return fr

    # ---------- вставка ПОСЛЕ ----------
    def post_s(self, P):
        return POST_S

    def post_frames(self, P):
        self._build()
        self._dur_chip(P)
        fl = K.last_frame(P)
        f0 = K.first_frame()
        bg = self._bg(fl)
        vid = self._video_bubble(fl)
        msgs = [("msg", self.b_q, "in", -9, None), ("msg", self.b_q2, "in", -8, None), ("msg", self.b_a1, "out", -7, None),
                ("video", vid, "out", -6, None), ("msg", self.b_a2, "out", 0.6, None),
                ("typing", self.b_typ, "in", 1.0, 1.55), ("msg", self.b_r, "in", 1.55, None)]
        self._heart_t = 2.0
        D = 0.45
        for i in range(int(round(POST_S * FPS))):
            t = i / FPS
            fr = bg.clone()
            self._draw_chat(fr, msgs, t, vid, hide_video=t < D)
            if t < D:
                k = K.ease_in_out(t / D)
                x1, y1 = self._vid_rect
                x, y = x1 * k, y1 * k
                w, h = W + (VW - W) * k, H + (VH - H) * k
                fr *= (0.5 + 0.5 * k)
                K.blit_rect(fr, fl, x, y, w, h, 30 * k)
            yield fr

    def extra_sfx(self, P):
        o = P.off + P.t_end
        ev = [(0.42, K.snd("msg_in", 1)), (1.2, K.snd("msg_in", 2)), (1.6, K.snd("msg_out")), (2.0, "pop"), (2.45, "tap"),
              (2.5, "whoosh"),
              (o + 0.0, "whoosh"), (o + 0.6, K.snd("msg_out")), (o + 1.55, K.snd("msg_in", 3)), (o + 2.0, "pop"),
              (o + 2.05, K.snd("sparkle"))]
        return ev
