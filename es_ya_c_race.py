"""ES YA, концепция #27 «Гонка двух полос»: «Самоучитель: 3 месяца» против «Этот курс: 20 секунд».

Ход ролика:
  вставка 1.3 с — заставка-противостояние: две карточки въезжают навстречу, жёлтый «VS» с ударом;
  основа — панель гонки (стартовые огни, секундомер, две полосы загрузки): во время вступления Егора огни загораются
  по одному, на «Погнали!» — старт; полоса курса растёт по шагам (ya.ru → вопрос → «Найти» → ответ), полоса самоучителя
  ползёт десятыми процента; на ответе — финиш, секундомер замирает, плашка «ПОБЕДА»; на «Поздравляю» — итог;
  вставка 2 с — итоговая таблица и «Попробуй сам: ya.ru».
Панель сверху над телефоном (полноэкранные части), на груди Егора — когда в кадре Егор (лицо не закрываем).
Переменные (VAR): соперник и его срок, подписи итога, цветовая схема полосы курса, музыка.
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe es_ya_core.py output/_work/es_ya/tests/ans_race.json 0 \
      output/_work/es_ya/tests/27_race.mp4 --concept race
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from es_ya_core import FPS, SR, Reader, _rrect, blur, ease

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
DEV = torch.device("cuda")
W, H = 1080, 1920
RED, YEL = (252, 63, 29), (255, 204, 0)

# ---------- переменные концепции ----------
VAR = dict(
    rival="Самоучитель", rival_time="3 месяца", rival_left="ещё 89 дней",     # видеокурс / 40 уроков; «спросить у соседа» / «сосед не ответил»
    course="Этот курс", course_time="20 секунд",
    title="КТО БЫСТРЕЕ НАУЧИТ\nПОЛЬЗОВАТЬСЯ ИИ?",
    cta="Попробуй сам:\nya.ru",
    fill=(RED, YEL),                                                       # схема полосы курса: (RED, YEL) / (YEL, (255,255,255))
    music="downloads/yt_music_fix_1119/noCID/house_618587.mp3", music_db=-21,
)


# ---------- графика: общие мелочи ----------
_fc: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    if (name, size) not in _fc:
        _fc[name, size] = ImageFont.truetype(str(FD / f"4_{name}.woff2"), size)
    return _fc[name, size]


def text_rgba(txt: str, fnt, fill=(255, 255, 255, 255), shadow: float = 0.55, pad: int = 18, spacing: float = 0.08,
              align: str = "center") -> np.ndarray:
    fill = tuple(fill) + ((255,) if len(fill) == 3 else ())
    lines = txt.split("\n")
    asc, desc = fnt.getmetrics()
    lh = int((asc + desc) * (1 + spacing))
    ws = [fnt.getlength(s) for s in lines]
    w, h = int(max(ws)) + 2 * pad, lh * len(lines) + 2 * pad - int((asc + desc) * spacing)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, s in enumerate(lines):
        x = pad + {"center": (w - 2 * pad - ws[i]) / 2, "left": 0, "right": w - 2 * pad - ws[i]}[align]
        d.text((x, pad + i * lh), s, font=fnt, fill=fill)
    if shadow:
        a = im.split()[3].filter(ImageFilter.GaussianBlur(max(2, pad // 3)))
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sh.putalpha(a.point(lambda v: int(v * shadow)))
        im = Image.alpha_composite(ImageChops.offset(sh, 0, 3), im)
    return np.asarray(im)


def rrect_rgba(w: int, h: int, r: int, fill, outline=None, ow: int = 0, shadow: int = 0, ss: int = 3) -> np.ndarray:
    m = shadow
    im = Image.new("RGBA", ((w + 2 * m) * ss, (h + 2 * m) * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if shadow:
        sd = Image.new("L", im.size, 0)
        ImageDraw.Draw(sd).rounded_rectangle([m * ss, (m + 6) * ss, (m + w) * ss, (m + h + 6) * ss], r * ss, fill=150)
        sd = sd.filter(ImageFilter.GaussianBlur(m * ss / 2.5))
        im.putalpha(sd)
        im = Image.composite(im, im, sd)
        black = Image.new("RGBA", im.size, (0, 0, 0, 0)); black.putalpha(sd)
        im = black
        d = ImageDraw.Draw(im)
    d.rounded_rectangle([m * ss, m * ss, (m + w) * ss - 1, (m + h) * ss - 1], r * ss, fill=tuple(fill), outline=outline, width=ow * ss)
    return np.asarray(im.resize((w + 2 * m, h + 2 * m), Image.LANCZOS))


def T(rgba: np.ndarray) -> torch.Tensor:
    x = torch.from_numpy(np.ascontiguousarray(rgba)).to(DEV).half()
    x[..., 3] /= 255
    return x


def scaled(L: torch.Tensor, s: float) -> torch.Tensor:
    if abs(s - 1) < 1e-3:
        return L
    x = L.float().permute(2, 0, 1)[None]
    x = torch.cat([x[:, :3] * x[:, 3:4], x[:, 3:4]], 1)
    h, w = max(1, int(round(L.shape[0] * s))), max(1, int(round(L.shape[1] * s)))
    y = F.interpolate(x, size=(h, w), mode="bilinear", align_corners=False, antialias=s < 1)[0]
    a = y[3:4].clamp(0, 1)
    return torch.cat([y[:3] / a.clamp(min=1e-3), a], 0).permute(1, 2, 0).half()


def blend(fr: torch.Tensor, L: torch.Tensor, x: float, y: float, a: float = 1.0) -> torch.Tensor:
    """Наложить RGBA-слой на RGB-кадр (или RGBA-кадр: тогда «поверх» с альфой)."""
    if a <= 0.003:
        return fr
    h, w = L.shape[:2]
    x, y = int(round(x)), int(round(y))
    y0, y1, x0, x1 = max(0, y), min(fr.shape[0], y + h), max(0, x), min(fr.shape[1], x + w)
    if y0 >= y1 or x0 >= x1:
        return fr
    s = L[y0 - y:y1 - y, x0 - x:x1 - x]
    sa = s[..., 3:4] * a
    d = fr[y0:y1, x0:x1]
    if fr.shape[2] == 4:
        da = d[..., 3:4]
        oa = sa + da * (1 - sa)
        d[..., :3] = (s[..., :3] * sa + d[..., :3] * da * (1 - sa)) / oa.clamp(min=1e-3)
        d[..., 3:4] = oa
    else:
        fr[y0:y1, x0:x1] = d * (1 - sa) + s[..., :3] * sa
    return fr


def blend_c(fr, L, cx, cy, s=1.0, a=1.0):
    L = scaled(L, s)
    return blend(fr, L, cx - L.shape[1] / 2, cy - L.shape[0] / 2, a)


def back(x: float, k: float = 1.70158) -> float:
    x = min(1.0, max(0.0, x)) - 1
    return 1 + x * x * ((k + 1) * x + k)


def out3(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


class Glyphs:
    """Цифры/знаки заранее (одинаковая ширина цифр — секундомер не дрожит)."""

    def __init__(self, fnt, fill=(255, 255, 255, 255), chars="0123456789,:% "):
        adv = max(fnt.getlength(c) for c in "0123456789")
        asc, desc = fnt.getmetrics()
        self.g = {}
        for c in chars:
            w = int(math.ceil(adv if c.isdigit() else fnt.getlength(c))) + 1
            im = Image.new("RGBA", (w, asc + desc + 4), (0, 0, 0, 0))
            ImageDraw.Draw(im).text(((w - fnt.getlength(c)) / 2, 2), c, font=fnt, fill=fill)
            self.g[c] = T(np.asarray(im))

    def render(self, s: str) -> torch.Tensor:
        return torch.cat([self.g[c] for c in s], 1)


# ---------- звуки ----------
def tone(freqs, dur, decay=6.0, amp=0.25, attack=0.004):
    t = np.arange(int(dur * SR)) / SR
    x = sum(np.sin(2 * np.pi * f * t) * (0.6 ** i) for i, f in enumerate(freqs))
    env = np.minimum(1, t / attack) * np.exp(-t * decay)
    return np.stack([x * env * amp] * 2, 1).astype(np.float32)


def fanfare():
    """Финишный звон: короткое восходящее арпеджио + звонкая «тарелка»."""
    out = np.zeros((int(1.4 * SR), 2), np.float32)
    for i, f in enumerate([784, 988, 1175, 1568]):
        x = tone([f, f * 2, f * 3], 0.9, decay=4.5, amp=0.16)
        j = int(i * 0.075 * SR)
        out[j:j + len(x)] += x[:len(out) - j]
    rnd = np.random.default_rng(3)
    n = int(1.2 * SR)
    noise = rnd.standard_normal(n)
    hp = noise - np.convolve(noise, np.ones(6) / 6, "same")
    out[:n] += np.stack([hp * np.exp(-np.arange(n) / SR * 3.5) * 0.08] * 2, 1)
    return out


# ---------- концепция ----------
PW, PH = 800, 262            # панель гонки
TRK_X, TRK_W = 28, PW - 56
TA_Y, TA_H = 122, 18         # полоса соперника
TB_Y, TB_H = 204, 34         # полоса курса
M = 34                       # поле под тень панели


class Hooks:
    def __init__(self, a: dict, var: dict | None = None):
        self.a = a
        self.v = dict(VAR, **(var or {}))
        self.music = ROOT / self.v["music"]
        self.music_db = self.v["music_db"]
        self._ready = False

    # ----- раскладка -----
    def plan_kw(self):
        return dict(scale=0.8, top=505)

    def pre_s(self, P):
        return 1.3

    def post_s(self, P):
        return 2.1

    # ----- подготовка графики (один раз) -----
    def _prep(self):
        if self._ready:
            return
        v = self.v
        self.panel = T(rrect_rgba(PW, PH, 34, (14, 14, 16, 214), outline=(255, 255, 255, 34), ow=2, shadow=M))
        lab_a = text_rgba(f"{v['rival']} · {v['rival_time']}", font("text-medium", 30), (255, 255, 255, 200), shadow=0, pad=0)
        lab_b = text_rgba(f"{v['course']} · {v['course_time']}", font("text-bold", 34), shadow=0, pad=0)
        self.lab_a, self.lab_b = T(lab_a), T(lab_b)
        self.lab_b_w = lab_b.shape[1]
        self.states = {k: T(text_rgba(k, font("display-bold", 30), c, shadow=0, pad=0)) for k, c in
                       [("НА СТАРТ", (255, 255, 255, 230)), ("ВНИМАНИЕ", (255, 255, 255, 230)), ("МАРШ!", YEL + (255,)),
                        ("ГОНКА", (255, 255, 255, 230)), ("ФИНИШ!", YEL + (255,))]}
        self.dig_w = Glyphs(font("display-bold", 34))
        self.dig_y = Glyphs(font("display-bold", 34), YEL + (255,))
        self.pct = Glyphs(font("text-medium", 30), (255, 255, 255, 200))
        self.pct_b = Glyphs(font("text-bold", 34))
        self.left_txt = T(text_rgba(v["rival_left"], font("text-medium", 30), (255, 255, 255, 200), shadow=0, pad=0))
        self.badge = T(self._pill("ПОБЕДА", YEL, (0, 0, 0), 26, 44))
        # огни
        def dot(c, glow=False):
            ss = 4; r = 13; S = 64
            im = Image.new("RGBA", (S * ss, S * ss), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            if glow:
                g = Image.new("L", im.size, 0)
                ImageDraw.Draw(g).ellipse([(S / 2 - 22) * ss, (S / 2 - 22) * ss, (S / 2 + 22) * ss, (S / 2 + 22) * ss], fill=170)
                g = g.filter(ImageFilter.GaussianBlur(9 * ss))
                im = Image.new("RGBA", im.size, tuple(c) + (0,)); im.putalpha(g)
                d = ImageDraw.Draw(im)
            d.ellipse([(S / 2 - r) * ss, (S / 2 - r) * ss, (S / 2 + r) * ss, (S / 2 + r) * ss], fill=tuple(c) + (255,))
            return T(np.asarray(im.resize((S, S), Image.LANCZOS)))
        self.dot_off, self.dot_red, self.dot_go = dot((58, 58, 62)), dot(RED, True), dot(YEL, True)
        # полосы: дорожки, заливки, полосатая текстура, финишная клетка
        self.trk_a = T(rrect_rgba(TRK_W, TA_H, TA_H // 2, (44, 44, 48, 255)))
        self.trk_b = T(rrect_rgba(TRK_W, TB_H, TB_H // 2, (44, 44, 48, 255)))
        xs = torch.linspace(0, 1, TRK_W, device=DEV)[None, :, None]
        c0, c1 = (torch.tensor(c, device=DEV, dtype=torch.float32) for c in v["fill"])
        self.grad_b = (c0 * (1 - xs) + c1 * xs).expand(TB_H, TRK_W, 3).half()
        self.grad_a = torch.tensor([150, 150, 156], device=DEV, dtype=torch.half).expand(TA_H, TRK_W, 3)
        yy = torch.arange(TB_H, device=DEV)[:, None].float()
        xx = torch.arange(TRK_W + 64, device=DEV)[None, :].float()
        self.stripes = (((xx + yy) % 32) < 14).half() * 0.22   # диагональные полосы, период 32
        fl = np.zeros((TB_Y + TB_H - TA_Y + 8, 16, 4), np.uint8)
        for r in range(fl.shape[0]):
            for c in range(16):
                on = ((r // 8) + (c // 8)) % 2 == 0
                fl[r, c] = (255, 255, 255, 235) if on else (20, 20, 22, 235)
        self.flag = T(fl)
        glow = np.zeros((90, 90, 4), np.uint8)
        yy2, xx2 = np.mgrid[:90, :90]
        rr = np.sqrt((yy2 - 45) ** 2 + (xx2 - 45) ** 2) / 45
        glow[..., :3] = (255, 236, 160)
        glow[..., 3] = (np.clip(1 - rr, 0, 1) ** 2 * 200).astype(np.uint8)
        self.glow = T(glow)
        # заставка и итог
        self.title = T(text_rgba(v["title"], font("display-heavy", 70), shadow=0.6, pad=24))
        self.card_a = self._card(v["rival"].upper(), v["rival_time"], (34, 34, 38, 240), (255, 255, 255, 215), (170, 170, 176, 255))
        self.card_b = self._card(v["course"].upper(), v["course_time"], RED + (250,), (255, 255, 255, 255), YEL + (255,))
        vs = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
        d = ImageDraw.Draw(vs)
        d.ellipse([20, 20, 220, 220], fill=YEL + (255,))
        f = font("display-heavy", 96)
        d.text((120 - f.getlength("VS") / 2, 66), "VS", font=f, fill=(0, 0, 0, 255))
        self.vs = T(np.asarray(vs))
        self.res_pill = T(self._pill("ИТОГ ГОНКИ", YEL, (0, 0, 0), 34, 62))
        self.cta = T(text_rgba(v["cta"], font("display-bold", 76), shadow=0.6, pad=24))
        self._ready = True

    @staticmethod
    def _pill(txt, bg, fg, size, h):
        f = font("display-bold", size)
        w = int(f.getlength(txt)) + h
        im = Image.fromarray(rrect_rgba(w, h, h // 2, tuple(bg) + (255,)))
        asc, desc = f.getmetrics()
        ImageDraw.Draw(im).text((h / 2, (h - asc - desc) / 2 + 1), txt, font=f, fill=tuple(fg) + (255,))
        return np.asarray(im)

    def _card(self, big, small, bg, c_big, c_small):
        im = Image.fromarray(rrect_rgba(800, 290, 48, bg, shadow=30))
        d = ImageDraw.Draw(im)
        fb, fs = font("display-heavy", 88), font("display-medium", 60)
        d.text((30 + 400 - fb.getlength(big) / 2, 30 + 52), big, font=fb, fill=c_big)
        d.text((30 + 400 - fs.getlength(small) / 2, 30 + 162), small, font=fs, fill=c_small)
        return T(np.asarray(im))

    # ----- ход гонки -----
    def _course(self, t, P):
        """Доля полосы курса по шагам основы."""
        keys = [(10.0, 0.0), (11.75, 0.04), (12.35, 0.24), (17.3, 0.27), (17.6, 0.32), (P.t_type, 0.34),
                (P.t_find, 0.70), (P.t_find + 0.95, 0.72), (P.t_find + 1.25, 0.82), (P.t_ans, 0.86), (P.t_full, 1.0)]
        if t <= keys[0][0]:
            return 0.0
        for (a, pa), (b, pb) in zip(keys, keys[1:]):
            if t <= b:
                k = (t - a) / max(1e-3, b - a)
                return pa + (pb - pa) * (ease(k) if b - a < 1.0 else k)
        return 1.0

    def _rival(self, t):
        return 0.0 if t < 10.0 else min(0.004, (t - 10.0) * 0.00018)

    def _pos(self, t, P):
        """(центр x, верх y, масштаб) панели: сверху над телефоном или на груди Егора."""
        TOP, MID, MID2 = (205, 1.0), (680, 1.0), (622, 0.8)
        def mix(p, q, k):
            k = ease(k)
            return p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k
        if t < 11.75:
            y, s = MID
        elif t < 14.88:
            y, s = mix(MID, TOP, (t - 11.75) / 0.35)
        elif t < 20.6:
            y, s = mix(TOP, MID2, (t - 14.88) / 0.32)
        elif t < P.t_out:
            y, s = mix(MID2, TOP, (t - 20.6) / max(0.2, P.t_type - 20.6))
        else:
            y, s = mix(TOP, MID, (t - P.t_out) / 0.3)
        return W / 2, y, s

    def _panel(self, t, P):
        pn = self.panel.clone()
        o = M
        # огни + состояние
        n_red = sum(t >= x for x in (1.2, 4.4, 7.6))
        go = 10.0 <= t
        for i in range(3):
            d = self.dot_go if go else (self.dot_red if i < n_red else self.dot_off)
            if go and t > 10.9:
                d = self.dot_off if t < P.t_full else self.dot_go
            blend(pn, d, o + 28 + i * 34 - 32 + 13, o + 38 - 32)
        st = ("НА СТАРТ" if t < 4.4 else "ВНИМАНИЕ") if t < 10.0 else ("МАРШ!" if t < 11.2 else ("ГОНКА" if t < P.t_full else "ФИНИШ!"))
        blend(pn, self.states[st], o + 136, o + 22)
        # секундомер
        el = 0.0 if t < 10.0 else min(t, P.t_full) - 10.0
        sw = f"{int(el // 60)}:{int(el % 60):02d},{int(el * 10) % 10}"
        fin = t >= P.t_full
        blink = fin and int((t - P.t_full) / 0.18) % 2 == 0 and t < P.t_full + 1.1
        g = (self.dig_y if (fin and not blink) or (go and t < 10.5) else self.dig_w).render(sw)
        blend(pn, g, o + PW - 28 - g.shape[1], o + 18)
        # полоса соперника
        pa = self._rival(t)
        blend(pn, self.lab_a, o + TRK_X, o + 74)
        if t >= P.t_out + 0.15:
            blend(pn, self.left_txt, o + PW - 28 - self.left_txt.shape[1], o + 74)
        else:
            s = f"{pa * 100:.1f}".replace(".", ",") + " %"
            g = self.pct.render(s)
            blend(pn, g, o + PW - 28 - g.shape[1], o + 72)
        blend(pn, self.trk_a, o + TRK_X, o + TA_Y)
        wa = max(TA_H, int(TRK_W * pa)) if t >= 10.0 else 0
        if wa:
            m = _rrect(TA_H, wa, TA_H / 2).half()[..., None]
            sh = int(t * 40) % 32
            rgb = self.grad_a[:, :wa] + self.stripes[:TA_H, sh:sh + wa, None] * 255
            blend(pn, torch.cat([rgb, m], 2), o + TRK_X, o + TA_Y)
        # полоса курса
        pb = self._course(t, P)
        blend(pn, self.lab_b, o + TRK_X, o + 152)
        g = self.pct_b.render(f"{int(round(pb * 100))} %")
        blend(pn, g, o + PW - 28 - g.shape[1], o + 150)
        blend(pn, self.trk_b, o + TRK_X, o + TB_Y)
        wb = int(TRK_W * pb)
        if wb >= TB_H:
            m = _rrect(TB_H, wb, TB_H / 2).half()[..., None]
            sh = int(t * 90) % 32
            rgb = self.grad_b[:, :wb] + self.stripes[:, 32 - sh:32 - sh + wb, None] * 255
            if fin:   # вспышка на финише
                k = max(0.0, 1 - (t - P.t_full) / 0.5)
                rgb = rgb + (255 - rgb) * k
            blend(pn, torch.cat([rgb.clamp(0, 255), m], 2), o + TRK_X, o + TB_Y)
            if 10.0 < t < P.t_full + 0.3:
                blend(pn, self.glow, o + TRK_X + wb - 50, o + TB_Y + TB_H / 2 - 45, 0.85)
        # финишная клетка у конца дорожек
        blend(pn, self.flag, o + TRK_X + TRK_W - 16, o + TA_Y - 4, 0.95)
        # «ПОБЕДА»
        if fin:
            k = back((t - P.t_full - 0.1) / 0.35, 3.0)
            if k > 0:
                b = scaled(self.badge, max(0.05, k))
                blend(pn, b, o + TRK_X + self.lab_b_w + 18 + (self.badge.shape[1] - b.shape[1]) / 2,
                      o + 150 + (self.badge.shape[0] - b.shape[0]) / 2)
        return pn

    # ----- основа: поверх кадра -----
    def overlay(self, t, fr, P):
        self._prep()
        if t < 0.0:
            return fr
        cx, y, s = self._pos(t, P)
        a = ease(t / 0.25)
        pn = self._panel(t, P)
        L = scaled(pn, s)
        return blend(fr, L, cx - L.shape[1] / 2, y - M * s, a)

    # ----- вставка ДО: противостояние -----
    def pre_frames(self, P):
        self._prep()
        rd = Reader(0.0, 0.3)
        src = rd.at(0.0).half()
        rd.close()
        bg = blur(src) * 0.42
        n = int(round(self.pre_s(P) * FPS))
        for f in range(n):
            t = f / FPS
            k_out = ease((t - 1.02) / 0.28)
            fr = bg * (1 - k_out) + src * k_out
            fade = 1 - k_out
            ty = 300 + 40 * (1 - out3(t / 0.3))
            blend_c(fr, self.title, W / 2, ty, 1.0, min(1.0, t / 0.2) * fade)
            ka = back((t - 0.06) / 0.34)
            kb = back((t - 0.2) / 0.34)
            s = 1 - 0.25 * k_out
            blend_c(fr, self.card_a, W / 2 - (1 - ka) * 1100, 760 + 120 * k_out, s, fade)
            blend_c(fr, self.card_b, W / 2 + (1 - kb) * 1100, 1180 - 120 * k_out, s, fade)
            kv = (t - 0.42) / 0.22
            if kv > 0:
                sv = 2.2 - 1.2 * back(kv, 2.4)
                shake = math.sin(t * 90) * 10 * max(0.0, 1 - (t - 0.5) / 0.25) if t > 0.5 else 0
                blend_c(fr, self.vs, W / 2 + shake, 970, sv * s, min(1.0, kv * 3) * fade)
            yield fr.clamp(0, 255).byte().cpu().numpy()
        torch.cuda.empty_cache()

    # ----- вставка ПОСЛЕ: итог -----
    def post_frames(self, P):
        self._prep()
        rd = Reader(35.2, 35.6)
        src = rd.at(35.5).half()
        rd.close()
        bg = blur(src) * 0.4
        v = self.v
        el = P.t_full - 10.0
        rows = []
        for i, (num, name, val, bgc, numc) in enumerate([
                ("1", v["course"], f"{int(el // 60)}:{int(el % 60):02d},{int(el * 10) % 10}", RED + (250,), YEL),
                ("2", v["rival"], v["rival_left"], (40, 40, 44, 240), (150, 150, 156))]):
            im = Image.fromarray(rrect_rgba(800, 150, 40, bgc, shadow=26))
            d = ImageDraw.Draw(im)
            d.ellipse([26 + 26, 26 + 31, 26 + 114, 26 + 119], fill=tuple(numc) + (255,))
            fn = font("display-heavy", 60)
            d.text((26 + 70 - fn.getlength(num) / 2, 26 + 38), num, font=fn, fill=(0, 0, 0, 255))
            ft = font("display-bold", 54)
            d.text((26 + 140, 26 + 42), name, font=ft, fill=(255, 255, 255, 255))
            fv = font("display-medium", 44)
            d.text((26 + 800 - 34 - fv.getlength(val), 26 + 50), val, font=fv, fill=(255, 255, 255, 235) if i == 0 else (190, 190, 196, 255))
            rows.append(T(np.asarray(im)))
        n = int(round(self.post_s(P) * FPS))
        for f in range(n):
            t = f / FPS
            k_in = ease(t / 0.3)
            fr = src * (1 - k_in) + bg * k_in
            kp = back(t / 0.3, 2.5)
            blend_c(fr, self.res_pill, W / 2, 520, max(0.05, kp), min(1.0, t / 0.15))
            for i, r in enumerate(rows):
                k = out3((t - 0.18 - 0.22 * i) / 0.35)
                blend_c(fr, r, W / 2 + (1 - k) * (700 if i == 0 else -700), 700 + 190 * i, 1.0, k)
            kc = back((t - 0.75) / 0.35, 2.0)
            if kc > 0:
                blend_c(fr, self.cta, W / 2, 1180, 0.6 + 0.4 * kc, min(1.0, (t - 0.75) / 0.15))
            yield fr.clamp(0, 255).byte().cpu().numpy()
        torch.cuda.empty_cache()

    # ----- звук -----
    def extra_sfx(self, P):
        o = P.off
        beep = tone([660, 1320], 0.16, decay=14, amp=0.30)
        go = tone([1320, 2640], 0.45, decay=5, amp=0.34)
        ev = [(0.04, "whoosh"), (0.2, "whoosh"), (0.44, "boom"), (1.0, "whoosh")]
        ev += [(o + x, beep) for x in (1.2, 4.4, 7.6)] + [(o + 10.0, go), (o + 10.05, "riser")]
        ev += [(o + 12.35, "pop"), (o + 17.6, "pop"), (o + P.t_find + 1.25, "pop")]
        ev += [(o + x, tone([2400], 0.03, decay=200, amp=0.12)) for x in np.arange(11.0, P.t_full, 1.0)]
        ev += [(o + P.t_full, fanfare()), (o + P.t_full + 0.08, "boom"), (o + P.t_full + 0.12, "pop")]
        e = o + P.t_end
        ev += [(e + 0.0, "whoosh"), (e + 0.1, "pop"), (e + 0.2, "whoosh"), (e + 0.42, "whoosh"), (e + 0.78, "ding")]
        return ev
