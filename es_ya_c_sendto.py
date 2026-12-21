"""ES YA #44 «Отправь тому, кто…»: крючок-подача «Перешли тому, кто до сих пор боится ИИ» со стрелкой «переслать» поверх
вступления Егора → плашка над телефоном → концовка «Кому отправим?» (контакты, выбор, «Отправить» → «Отправлено»).

Переменные (v): адресат и текст крючка, кто выбран на концовке, цвет акцента, музыка; вопрос — из ответа.
"""
from __future__ import annotations

import hashlib
import os

import numpy as np
import torch

import es_ya_kit_cms as K
from es_ya_kit_cms import W, H, FPS, RED, YEL, WHT, BLK, Spr, put

HOOKS = [(["Перешли тому,"], ["кто до сих пор", "боится ИИ"], 0),
         (["Отправь маме,"], ["если она всё ещё", "боится нейросетей"], 0),
         (["Скинь папе:"], ["это проще,", "чем кажется"], 1),
         (["Перешли бабушке —"], ["она тоже", "справится"], 2),
         (["Отправь коллеге,"], ["который боится ИИ"], 3)]
CONTACTS = [("Мама", "М", ((252, 120, 60), RED)), ("Папа", "П", ((90, 140, 255), (40, 80, 200))),
            ("Бабушка", "Б", ((255, 224, 90), (255, 170, 0))), ("Коллега", "К", ((70, 200, 150), (20, 140, 100)))]
ACC = [RED, YEL]
MUSIC = ["house_614889", "funk_503900", "house_618587", "funk_527077"]
POST_S = 3.6
HOOK_END = 10.0


class Hooks:
    def __init__(self, a: dict, v: int | None = None):
        self.a = a
        env = os.environ.get("ES_YA_VAR")
        v = v if v is not None else (int(env) if env else int(hashlib.md5(a["q"].encode()).hexdigest(), 16) % 40)
        self.v = v
        self.hook = HOOKS[v % 5] if v else HOOKS[0]
        self.pick = self.hook[2]
        self.acc = ACC[v % 2] if v else RED
        self.music = K.MUSIC_DIR / f"{MUSIC[v % 4]}.mp3"
        self.music_db = -21.0
        self.boxes = []
        self._b = False

    def plan_kw(self):
        return dict(scale=0.86, top=336, hold=1.3)

    def _words(self, lines, size, y0, color, fname="display-heavy", lh=1.08, accent=None):
        f = K.font(fname, size)
        out = []
        for li, ln in enumerate(lines):
            words = ln.split(" ")
            ws = [f.getlength(w) for w in words]
            sp = f.getlength(" ")
            tot = sum(ws) + sp * (len(words) - 1)
            x, y = (W - tot) / 2, y0 + li * size * lh
            for wd, ww in zip(words, ws):
                img, pad, _ = K.text_block([wd], fname, size, color=(accent or {}).get(wd.strip("?,.:—"), color))
                out.append(Spr(img, x - pad - 4, y - pad - 4))
                x += ww + sp
            self.boxes.append((ln, (int((W - tot) / 2), int(y), int((W + tot) / 2), int(y + size * 1.05))))
        return out

    def _build(self):
        if self._b:
            return
        acc = self.acc
        fg = WHT if acc == RED else BLK
        # крючок: плашка со стрелкой + крупные слова
        t1, _, b1 = K.text_block(self.hook[0], "display-bold", 54, color=fg, shadow=False)
        tw = b1[2] - b1[0]
        pw, ph = tw + 150, 96
        pill = K.rrect_img(pw, ph, 48, acc)
        pill.alpha_composite(K.share_icon(58, color=fg), (34, 16))
        pill.alpha_composite(t1, (110 - b1[0], ph // 2 - (b1[1] + b1[3]) // 2))
        pill, pad = K.with_shadow(pill, 12, 0.45, (0, 6), 26)
        y_pill = 1000
        self.h_pill = Spr(pill, W / 2 - pill.width / 2, y_pill - pad)
        self.boxes.append(("плашка крючка", (int(W / 2 - pw / 2), y_pill, int(W / 2 + pw / 2), y_pill + ph)))
        size = 84
        f = K.font("display-heavy", size)
        while max(f.getlength(l) for l in self.hook[1]) > 780:
            size -= 4; f = K.font("display-heavy", size)
        self.h_words = self._words(self.hook[1], size, y_pill + ph + 26, WHT, accent={"ИИ": YEL, "нейросетей": YEL})
        # плашки над телефоном
        def chip(text, bg, col, icon=True):
            t, _, b = K.text_block([text], "display-bold", 40, color=col, shadow=False)
            w = b[2] - b[0] + (108 if icon else 70)
            img = K.rrect_img(w, 92, 46, bg)
            if icon:
                img.alpha_composite(K.share_icon(44, color=col if bg != (20, 20, 24, 230) else acc), (30, 22))
            img.alpha_composite(t, ((84 if icon else 35) - b[0], 46 - (b[1] + b[3]) // 2))
            s = Spr(img, W / 2 - w / 2, 214)
            self.boxes.append((text, s.box))
            return s
        self.chip1 = chip("Для тех, кто боится ИИ", (20, 20, 24, 230), WHT)
        self.chip2 = chip("Не страшно же?", YEL, BLK, icon=False)
        # концовка
        from PIL import Image
        PX0, PY0, PW, PH = 110, 560, 860, 900
        self.panel = (PX0, PY0, PW, PH)
        pan = K.rrect_img(PW, PH, 54, (24, 24, 28, 245))
        self.pan = Spr(pan, PX0, PY0)
        tt, pad, bb = K.text_block(["Кому отправим?"], "display-bold", 62, color=WHT, shadow=False)
        self.title = Spr(tt, W / 2 - tt.width / 2, PY0 + 70 - bb[1])
        self.boxes.append(("Кому отправим", (int(W / 2 - (bb[2] - bb[0]) / 2), PY0 + 70, int(W / 2 + (bb[2] - bb[0]) / 2), PY0 + 140)))
        self.cts = []
        cx0 = [235, 412, 589, 766]
        for (name, ini, grad), cx in zip(CONTACTS, cx0):
            c = K.circle_img(140, grad=grad)
            it, _, ib = K.text_block([ini], "display-heavy", 64, color=WHT, shadow=False)
            c.alpha_composite(it, (70 - (ib[0] + ib[2]) // 2, 70 - (ib[1] + ib[3]) // 2))
            lt, _, lb = K.text_block([name], "text-medium", 34, color=(220, 220, 225), shadow=False)
            cy = PY0 + 220
            self.cts.append((Spr(c, cx - 70, cy), Spr(lt, cx - lt.width / 2, cy + 160 - lb[1])))
            self.boxes.append((name, (int(cx - (lb[2] - lb[0]) / 2), cy + 160, int(cx + (lb[2] - lb[0]) / 2), cy + 200)))
        self.ring = Spr(K.circle_img(168, outline=acc, width=7), 0, 0)
        badge = K.circle_img(56, fill=acc)
        badge.alpha_composite(K.check_img(56, 1.0, color=fg), (0, 0))
        self.badge = Spr(badge)
        # кнопка
        BW, BH = 600, 124
        by = PY0 + 520
        b1i = K.rrect_img(BW, BH, 62, acc)
        bt, _, bb1 = K.text_block(["Отправить"], "display-bold", 54, color=fg, shadow=False)
        b1i.alpha_composite(K.share_icon(60, color=fg), (150, 32))
        b1i.alpha_composite(bt, (230 - bb1[0], BH // 2 - (bb1[1] + bb1[3]) // 2))
        self.btn = Spr(b1i, W / 2 - BW / 2, by)
        b2i = K.rrect_img(BW, BH, 62, (52, 52, 58))
        bt2, _, bb2 = K.text_block(["Отправлено"], "display-bold", 54, color=WHT, shadow=False)
        b2i.alpha_composite(K.check_img(70, 1.0, color=YEL if acc == RED else RED), (128, 27))
        b2i.alpha_composite(bt2, (214 - bb2[0], BH // 2 - (bb2[1] + bb2[3]) // 2))
        self.btn2 = Spr(b2i, W / 2 - BW / 2, by)
        self.boxes.append(("кнопка", self.btn.box))
        self.fly = Spr(K.share_icon(60, color=fg))
        nt, pad, nb = K.text_block(["Пусть тоже попробует"], "text-medium", 44, color=(230, 230, 235))
        self.note = Spr(nt, W / 2 - nt.width / 2, by + BH + 70 - nb[1])
        self.boxes.append(("подпись", (int(W / 2 - (nb[2] - nb[0]) / 2), by + BH + 70, int(W / 2 + (nb[2] - nb[0]) / 2), by + BH + 120)))
        self._b = True
        bad = K.check_safe(self.boxes)
        if bad:
            print("SAFE ZONE:", bad)

    # ---------- поверх ----------
    def overlay(self, t, fr, P):
        self._build()
        if t < HOOK_END + 0.35:
            out = K.ease_in((t - HOOK_END) / 0.35)
            al = 1 - out
            sc_out = 1 - 0.15 * out
            put(fr, self.h_pill, scale=K.pop(t - 0.05, 0.3, 0.4, 0.1) * sc_out, alpha=al * K.clamp01((t - 0.05) / 0.08),
                anchor=(0.5, 0.5))
            for j, s in enumerate(self.h_words):
                dt = t - 0.3 - j * 0.08
                if dt > 0:
                    e = K.ease_out(dt / 0.22)
                    put(fr, s, y=s.y + 36 * (1 - e) - 60 * out, alpha=min(1, dt / 0.1) * al)
        for a, b in ((11.9, 14.75), (P.t_type - 0.2, P.t_out - 0.05)):
            if a <= t < b:
                k = K.ease_out((t - a) / 0.25) * (1 - K.ease_in((t - (b - 0.2)) / 0.2))
                if t < P.t_full:
                    put(fr, self.chip1, y=self.chip1.y - 40 * (1 - k), alpha=k)
                else:
                    put(fr, self.chip2, y=self.chip2.y - 40 * (1 - k), scale=K.pop(t - P.t_full, 0.28, 0.6, 0.08), alpha=k)
        return fr

    # ---------- концовка ----------
    def post_s(self, P):
        return POST_S

    def post_frames(self, P):
        self._build()
        fl = K.last_frame(P).half()
        bgb = K.core.blur(fl) * 0.45
        PX0, PY0, PW, PH = self.panel
        T_PICK, T_BTN, T_PRESS, T_SENT = 1.0, 0.65, 1.5, 1.68
        for i in range(int(round(POST_S * FPS))):
            t = i / FPS
            k = K.ease_out(t / 0.3)
            fr = fl * (1 - k) + bgb * k
            dy = 260 * (1 - K.ease_out(t / 0.4))
            pa = K.clamp01(t / 0.15)
            K.soft_shadow_rect(fr, PX0, PY0 + dy, PW, PH, 54, op=0.5 * pa)
            put(fr, self.pan, y=PY0 + dy, alpha=pa)
            put(fr, self.title, y=self.title.y + dy, alpha=pa)
            for j, (c, lab) in enumerate(self.cts):
                dt = t - 0.3 - j * 0.08
                if dt > 0:
                    put(fr, c, y=c.y + dy, scale=K.pop(dt, 0.28, 0.3, 0.1))
                    put(fr, lab, y=lab.y + dy, alpha=min(1, dt / 0.15))
                if j == self.pick and t >= T_PICK:
                    put(fr, self.ring, c.x - 14, c.y - 14 + dy, scale=K.pop(t - T_PICK, 0.25, 1.25, 0.04))
                    put(fr, self.badge, c.x + 96, c.y + 96 + dy, scale=K.pop(t - T_PICK - 0.08, 0.28, 0.2, 0.15))
            if t >= T_BTN:
                if t < T_SENT:
                    sc = K.pop(t - T_BTN, 0.28, 0.6, 0.06)
                    if T_PRESS <= t:
                        sc = 0.94
                    put(fr, self.btn, y=self.btn.y + dy, scale=sc)
                else:
                    put(fr, self.btn2, y=self.btn2.y + dy, scale=K.pop(t - T_SENT, 0.25, 0.9, 0.05))
            if T_PRESS + 0.05 <= t < T_PRESS + 0.5:  # стрелка улетает к адресату
                q = K.ease_in((t - T_PRESS - 0.05) / 0.45)
                c = self.cts[self.pick][0]
                x0, y0 = self.btn.x + 150, self.btn.y + 32
                x1, y1 = c.x + 40, c.y + 40
                for s in range(4):
                    qq = max(0.0, q - s * 0.05)
                    put(fr, self.fly, x0 + (x1 - x0) * qq, y0 + (y1 - y0) * qq - 120 * np.sin(np.pi * qq), alpha=(1 - s * 0.25) * (1 - q * 0.6))
            if t >= 2.05:
                put(fr, self.note, alpha=K.clamp01((t - 2.05) / 0.25), y=self.note.y + 20 * (1 - K.ease_out((t - 2.05) / 0.3)))
            yield fr

    def extra_sfx(self, P):
        o = P.off + P.t_end
        ev = [(0.05, "pop"), (0.3, "whoosh"), (HOOK_END, "whoosh"), (P.t_full, "pop"),
              (o, "whoosh")] + [(o + 0.3 + j * 0.08, "tick") for j in range(4)] + \
             [(o + 1.0, "tap"), (o + 1.05, "tick"), (o + 0.65, "pop"), (o + 1.5, "tap"), (o + 1.55, "whoosh"), (o + 1.68, "ding"),
              (o + 1.7, K.snd("sparkle"))]
        return ev
