"""ES YA, концепция #36 «Вопрос дня №…»: нумерованная рубрика со своей заставкой и звуковым логотипом.

Ход ролика:
  вставка 2.2 с — заставка рубрики: красный экран, «ВОПРОС ДНЯ» с ударом, жёлтый номер-счётчик крутится до №N
  (щелчки + звенящий аккорд — звуковой логотип), карточка с вопросом; красный уезжает вверх — Егор;
  основа — фирменная рамка рубрики по краю кадра + ярлык «ВОПРОС ДНЯ №N» (одинаковый во всех выпусках);
  в полноэкранных частях под ярлыком вопрос выпуска; на ответе — «ОТВЕТ ЕСТЬ»;
  вставка 2.3 с — тот же красный экран: номер докручивается до N+1, «Завтра — новый вопрос».
Переменные (VAR): номер выпуска, вопрос, цвет рубрики (красный/жёлтый/чёрный), музыка.
Общие графические функции — из es_ya_c_race.py.
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe es_ya_core.py output/_work/es_ya/tests/ans_daily.json 0 \
      output/_work/es_ya/tests/36_daily.mp4 --concept daily
"""
from __future__ import annotations

import numpy as np
import torch
from PIL import Image, ImageDraw

from es_ya_core import FPS, SR, Reader, ease
from es_ya_c_race import DEV, H, RED, W, YEL, T, back, blend, blend_c, font, out3, rrect_rgba, scaled, text_rgba, tone

ROOT = __import__("pathlib").Path(__file__).resolve().parent
VAR = dict(
    num=47, bg=RED, accent=YEL, ink=(0, 0, 0),         # схема: (RED, YEL) / (YEL, RED) / ((18,18,20), YEL)
    music="downloads/yt_music_fix_1119/noCID/funk_503900.mp3", music_db=-21,
    tomorrow="Завтра —\nновый вопрос",
)
SCALE, TOP = 0.8, 500


def wrap(s, n):
    out, line = [], ""
    for w in s.split():
        if line and len(line) + 1 + len(w) > n:
            out.append(line); line = w
        else:
            line = (line + " " + w).strip()
    return "\n".join(out + [line])


class Odometer:
    """Номер «№NN» на жёлтой плашке, цифры прокручиваются лентой."""

    def __init__(self, size=110, bg=YEL, ink=(0, 0, 0)):
        f = font("display-heavy", size)
        self.adv = int(max(f.getlength(c) for c in "0123456789")) + 4
        asc, desc = f.getmetrics()
        self.lh = asc + desc
        im = Image.new("RGBA", (self.adv, self.lh * 21), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for i in range(21):
            c = str(i % 10)
            d.text(((self.adv - f.getlength(c)) / 2, i * self.lh), c, font=f, fill=tuple(ink) + (255,))
        self.strip = T(np.asarray(im))
        self.no = T(text_rgba("№", f, tuple(ink) + (255,), shadow=0, pad=0))
        self.bg, self.ink = bg, ink
        self.pad = 34

    def render(self, vals):
        """vals — положение каждой цифры (дробное = прокрутка)."""
        n = len(vals)
        w = self.pad * 2 + self.no.shape[1] + 12 + n * self.adv
        h = self.lh + 30
        L = T(rrect_rgba(w, h, h // 2, tuple(self.bg) + (255,)))
        blend(L, self.no, self.pad, 15 + (self.lh - self.no.shape[0]) / 2)
        x = self.pad + self.no.shape[1] + 12
        for v in vals:
            y = int(round((v % 20) * self.lh))
            win = self.strip[y:y + self.lh]
            if win.shape[0] < self.lh:
                win = torch.cat([win, self.strip[:self.lh - win.shape[0]]], 0)
            blend(L, win, x, 15)
            x += self.adv
        return L


class Hooks:
    def __init__(self, a: dict, var: dict | None = None):
        self.a = a
        self.v = dict(VAR, **(var or {}))
        self.music = ROOT / self.v["music"]
        self.music_db = self.v["music_db"]
        self._ready = False

    def plan_kw(self):
        return dict(scale=SCALE, top=TOP)

    def pre_s(self, P):
        return 2.2

    def post_s(self, P):
        return 2.3

    def _prep(self):
        if self._ready:
            return
        v = self.v
        n = v["num"]
        q = self.a["q"].rstrip("?") + "?"
        self.title = T(text_rgba("ВОПРОС\nДНЯ", font("display-heavy", 170), shadow=0.35, pad=24, spacing=-0.05))
        self.odo = Odometer(110, v["accent"], v["ink"])
        self.odo_s = Odometer(60, v["accent"], v["ink"])
        card = Image.fromarray(rrect_rgba(820, 300, 44, (255, 255, 255, 255), shadow=28))
        f = font("display-bold", 62)
        qs = wrap(q, 20)
        tl = text_rgba(qs, f, (0, 0, 0, 255), shadow=0, pad=0, spacing=0.06)
        card.alpha_composite(Image.fromarray(tl), (28 + (820 - tl.shape[1]) // 2, 28 + (300 - tl.shape[0]) // 2))
        self.card = T(np.asarray(card))
        # ярлык рубрики
        fb = font("display-bold", 36)
        txt = f"ВОПРОС ДНЯ  №{n}"
        bw = int(fb.getlength(txt)) + 56
        im = Image.fromarray(rrect_rgba(bw, 62, 31, tuple(v["bg"]) + (255,), shadow=14))
        d = ImageDraw.Draw(im)
        d.ellipse([14 + 22, 14 + 23, 14 + 38, 14 + 39], fill=tuple(v["accent"]) + (255,))
        d.text((14 + 48, 14 + 10), txt, font=fb, fill=(255, 255, 255, 255))
        self.bug = T(np.asarray(im))
        self.bug_w = bw
        self.q_head = T(text_rgba(wrap(q, 26), font("display-bold", 50), shadow=0.6, pad=16, spacing=0.04))
        ok = Image.fromarray(rrect_rgba(250, 62, 31, tuple(v["accent"]) + (255,), shadow=14))
        fo = font("display-bold", 34)
        ImageDraw.Draw(ok).text((14 + 125 - fo.getlength("ОТВЕТ ЕСТЬ") / 2, 14 + 11), "ОТВЕТ ЕСТЬ", font=fo, fill=tuple(v["ink"]) + (255,))
        self.ok = T(np.asarray(ok))
        self.tomorrow = T(text_rgba(v["tomorrow"], font("display-heavy", 104), shadow=0.35, pad=24, spacing=0.0))
        # рамка рубрики по краю кадра
        fr = np.zeros((H, W), np.float32)
        b = 12
        fr[:b], fr[-b:], fr[:, :b], fr[:, -b:] = 1, 1, 1, 1
        self.frame_m = torch.from_numpy(fr).to(DEV).half()[..., None]
        self.bgc = torch.tensor(v["bg"], device=DEV, dtype=torch.half)
        # фон заставки: цвет рубрики + мягкая виньетка + крупные «?» тенью
        yy, xx = np.mgrid[0:H, 0:W]
        vig = 1 - 0.28 * (((xx - W / 2) / W) ** 2 + ((yy - H / 2) / H) ** 2) * 2.2
        bgim = (np.array(v["bg"], np.float32) * vig[..., None])
        qm = Image.new("L", (W, H), 0)
        fq = font("display-heavy", 900)
        ImageDraw.Draw(qm).text((W - 560, H - 1150), "?", font=fq, fill=255)
        qa = np.asarray(qm, np.float32)[..., None] / 255 * 0.10
        bgim = bgim * (1 - qa)
        self.bg = torch.from_numpy(bgim).to(DEV).half()
        self._ready = True

    def _digits(self, num, k, start=0):
        """Положения цифр при прокрутке start→num (k 0..1), младшие цифры крутятся дольше."""
        s, s0 = str(num), str(start).zfill(len(str(num)))
        out = []
        for i, (c, c0) in enumerate(zip(s, s0)):
            extra = 10 * (len(s) - 1 - i)  # лишние обороты
            a, b = int(c0), int(c) + 10 + extra if int(c) + 10 + extra > int(c0) else int(c) + 20
            kk = out3(k)
            out.append(a + (b - a) * kk)
        return out

    # ----- основа -----
    def overlay(self, t, fr, P):
        self._prep()
        ka = ease(t / 0.3)
        fr = fr * (1 - self.frame_m * ka) + self.bgc * (self.frame_m * ka)
        # ярлык рубрики
        kb = back(t / 0.35, 2.0)
        if kb > 0:
            blend(fr, scaled(self.bug, max(0.05, kb)), 140 - 14, 210 - 14, min(1.0, t / 0.15))
        # вопрос выпуска под ярлыком — когда телефон на месте сверху
        kq = 0.0
        if 12.1 <= t < 14.88:
            kq = min(ease((t - 12.1) / 0.3), 1 - ease((t - 14.7) / 0.18))
        elif P.t_type <= t < P.t_out:
            kq = min(ease((t - P.t_type) / 0.3), 1 - ease((t - P.t_out + 0.15) / 0.15))
        if kq > 0:
            blend(fr, self.q_head, 140 - 16, 286 - 16 + (1 - kq) * 20, kq)
        if P.t_full <= t < P.t_out:
            k = back((t - P.t_full) / 0.3, 2.6)
            a = min(1.0, (P.t_out - t) / 0.15)
            blend_c(fr, self.ok, 140 + self.bug_w + 22 + 125, 210 + 31, max(0.05, k), a)
        return fr

    # ----- заставка -----
    def pre_frames(self, P):
        self._prep()
        rd = Reader(0.0, 0.3); src = rd.at(0.0).half(); rd.close()
        n = int(round(self.pre_s(P) * FPS))
        num = self.v["num"]
        for f in range(n):
            t = f / FPS
            kin = ease(t / 0.22)                       # красный въезжает снизу
            kout = ease((t - 1.88) / 0.32)             # и уезжает вверх
            pg = self.bg.clone()
            kt = back((t - 0.12) / 0.3, 1.6)
            if kt > 0:
                blend_c(pg, self.title, W / 2, 690, 1.5 - 0.5 * kt, min(1.0, (t - 0.12) / 0.1))
            ko = (t - 0.38) / 0.55
            if ko > 0:
                L = self.odo.render(self._digits(num, min(1.0, ko)))
                blend_c(pg, L, W / 2, 1000, 0.7 + 0.3 * back(ko / 0.5), min(1.0, ko * 4))
            kc = out3((t - 0.95) / 0.3)
            if kc > 0:
                blend_c(pg, self.card, W / 2, 1330 + (1 - kc) * 160, 1.0, kc)
            fr = src.clone()
            y_top = int((1 - kin) * H) - int(kout * H)
            y0, y1 = max(0, y_top), min(H, y_top + H)
            if y1 > y0:
                fr[y0:y1] = pg[y0 - y_top:y1 - y_top]
            yield fr.clamp(0, 255).byte().cpu().numpy()

    def post_frames(self, P):
        self._prep()
        rd = Reader(35.2, 35.6); src = rd.at(35.5).half(); rd.close()
        n = int(round(self.post_s(P) * FPS))
        num = self.v["num"]
        for f in range(n):
            t = f / FPS
            kin = ease(t / 0.28)
            pg = self.bg.clone()
            blend_c(pg, self.title, W / 2, 560, 0.62, 1.0)
            kr = (t - 0.45) / 0.45
            vals = [float(c) + 10 for c in str(num)]
            if kr > 0:   # докрутка N → N+1
                nxt = [float(c) + 10 for c in str(num + 1).zfill(len(str(num)))]
                kk = back(min(1.0, kr), 2.2)
                vals = [a + (b - a if b >= a else b + 10 - a) * kk for a, b in zip(vals, nxt)]
            L = self.odo.render(vals)
            blend_c(pg, L, W / 2, 860, 1.0 + 0.08 * max(0.0, 1 - abs(kr - 0.5) * 4) if kr > 0 else 1.0)
            kt = back((t - 0.95) / 0.35, 1.8)
            if kt > 0:
                blend_c(pg, self.tomorrow, W / 2, 1190, 0.7 + 0.3 * kt, min(1.0, (t - 0.95) / 0.12))
            fr = src.clone()
            y_top = int((1 - kin) * H)
            fr[y_top:] = pg[:H - y_top]
            yield fr.clamp(0, 255).byte().cpu().numpy()
        torch.cuda.empty_cache()

    # ----- звуковой логотип рубрики -----
    @staticmethod
    def sting():
        out = np.zeros((int(1.6 * SR), 2), np.float32)
        for i, f in enumerate([1047, 1319, 1568, 2093]):
            x = tone([f, f * 2.01, f * 3], 1.1, decay=3.2, amp=0.15)
            j = int(i * 0.09 * SR)
            out[j:j + len(x)] += x[:len(out) - j]
        return out

    def extra_sfx(self, P):
        o = P.off
        tick = tone([2600, 5200], 0.025, decay=220, amp=0.22)
        ev = [(0.0, "whoosh"), (0.14, "boom"), (0.4, self.sting())]
        ev += [(0.4 + 0.035 * i * (1 + i * 0.08), tick) for i in range(12)]
        ev += [(0.95, "whoosh"), (1.88, "whoosh")]
        ev += [(o + 0.05, "pop"), (o + P.t_full + 0.05, "pop")]
        e = o + P.t_end
        ev += [(e, "whoosh"), (e + 0.45, tick), (e + 0.5, tick), (e + 0.56, tick), (e + 0.62, "pop"), (e + 0.95, self.sting())]
        return ev
