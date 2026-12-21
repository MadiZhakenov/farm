"""Яндекс «ES YA», концепция 1 «Трейлер блокбастера».

До основы (~5.6 с): чёрный экран, титры YS Display капсом с широкой разрядкой («В МИРЕ, ГДЕ ИИ КАЗАЛСЯ СЛОЖНЫМ…»),
2–3 тёмных стоп-кадра Егора из исходника (широкий экран, медленный наезд ≤ 1.1, цветокор), «ОДИН ЧЕЛОВЕК. ОДИН ВОПРОС.»,
сам вопрос в кавычках, нарастание в основу. Бум на каждой карточке, «брааам» на первой и последней.
Основа: телефон не трогаем; на частях с Егором — лёгкий цветокор как у «фильма», вспышка на входе, наезд 1.06 на «Погнали!».
После основы (~2.2 с): «КУРС ПО ИИ» / «СКОРО. В СТРОКЕ ПОИСКА» / Я ya.ru, бум.
Музыка — 1633_epic_hollywood_trailer: до основы — удар + гул, под основой — плотная часть тише (дальше ещё приглушение
под голосом в основе), большой удар трека ровно на финальном титре.

Переменные (seed = вопрос + var): слоган, вторая карточка, подпись финала, стоп-кадры и их крупность, цветокор,
место трека под основой (зависит от длины набора), вопрос.
"""
from __future__ import annotations

import hashlib
import itertools
import subprocess
import zlib
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as C
from core.safe_zones import check_box

ROOT = C.ROOT
W, H, FPS, SR, DEV = C.W, C.H, C.FPS, C.SR, C.DEV
FONTS = ROOT / "fonts/ys_yandex"
MUSIC = ROOT / "downloads/yt_music_fix_1119/1633_epic_hollywood_trailer.mp3"
CACHE = ROOT / "output/_work/es_ya/cache/trailer"
RED, YELLOW, WHITE = (252, 63, 29), (255, 204, 0), (255, 255, 255)
CY = 870  # центр безопасной зоны по высоте (200–1540)

# ---------- переменные ----------
TAGLINES = [
    ("В МИРЕ, ГДЕ ИИ", "КАЗАЛСЯ СЛОЖНЫМ…"),
    ("КОГДА ВСЕ ДУМАЛИ,", "ЧТО ИИ — ЭТО СЛОЖНО…"),
    ("ОНИ ГОВОРИЛИ:", "«ИИ — ЭТО СЛОЖНО»"),
    ("В МИРЕ, ГДЕ ВОПРОСОВ", "БОЛЬШЕ, ЧЕМ ОТВЕТОВ…"),
    ("ЭТО КАЗАЛОСЬ", "НЕВОЗМОЖНЫМ…"),
    ("ВСЕ БОЯЛИСЬ", "НЕЙРОСЕТЕЙ…"),
]
DUOS = [
    ("ОДИН ЧЕЛОВЕК.", "ОДИН ВОПРОС."),
    ("ОДИН КОМИК.", "ОДНА СТРОКА ПОИСКА."),
    ("ОДИН ТЕЛЕФОН.", "ОДИН ВОПРОС."),
    ("НИКАКОГО КОДА.", "ТОЛЬКО ВОПРОС."),
    ("ОН РЕШИЛСЯ", "СПРОСИТЬ."),
]
POST_LINES = ["СКОРО. В СТРОКЕ ПОИСКА", "УЖЕ В СТРОКЕ ПОИСКА", "СМОТРИТЕ В СТРОКЕ ПОИСКА", "В ГЛАВНОЙ РОЛИ — ВАШ ВОПРОС"]
STILL_TIMES = [3.0, 4.2, 6.5, 7.6, 9.0, 33.5, 34.3]  # 0.5–2.9 — плашка «ЕГОР СВИРСКИЙ», не берём
SHOTS = {  # выход (y0, высота) в кадре → источник: центр y при зуме 1 и при максимальном
    "wide": dict(oy=250, oh=1420, cy0=710, cy1=650, zmax=1.08),
    "band": dict(oy=590, oh=740, cy0=400, cy1=370, zmax=1.10),
    "strip": dict(oy=720, oh=480, cy0=360, cy1=330, zmax=1.08),
}
GRADES = ["teal", "steel", "amber", "bleach"]
MUSIC_A = [2.02, 10.04, 21.0]   # удар трека в начале вставки (атака −0.04)
HIT_C = 91.26                   # большой удар трека → ровно на финальном титре

SHORT = {"в", "во", "на", "с", "со", "и", "а", "но", "по", "из", "за", "от", "к", "ко", "у", "о", "об", "для", "не", "до",
         "при", "без", "что", "или", "мой", "моя", "мне"}


# ---------- текст ----------
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"4_{name}.woff2"), size)


def line_w(segs, fnt, track) -> float:
    s = "".join(t for t, _ in segs)
    if track:
        return sum(fnt.getlength(ch) for ch in s) + track * (len(s) - 1)
    return fnt.getlength(s)


class Layer:
    """Блок текста → (премультиплицированный RGB, альфа) half cuda; bbox букв относительно центра."""

    def __init__(self, lines, fnt, track=0, lh=None, glow=0.45, glow_col=(255, 236, 214), pad=70):
        lh = lh or int(fnt.size * 1.18)
        ws = [line_w(l, fnt, track) for l in lines]
        bw, bh = int(max(ws)) + 2, lh * len(lines)
        size = (bw + 2 * pad, bh + 2 * pad)
        mask = Image.new("L", size, 0)
        col = Image.new("RGB", size, WHITE)
        dm, dc = ImageDraw.Draw(mask), ImageDraw.Draw(col)
        asc = fnt.getmetrics()[0]
        for i, (segs, w) in enumerate(zip(lines, ws)):
            x = pad + (bw - w) / 2
            y = pad + i * lh + (lh - fnt.size) / 2 - (asc - fnt.size * 0.92)
            for txt, c in segs:
                parts = list(txt) if track else [txt]
                for p in parts:
                    dm.text((x, y), p, font=fnt, fill=255)
                    dc.text((x, y), p, font=fnt, fill=c)
                    x += fnt.getlength(p) + (track if track else 0)
        a = np.asarray(mask, np.float32) / 255
        rgb = np.asarray(col, np.float32)
        sh = np.asarray(mask.filter(ImageFilter.GaussianBlur(7)), np.float32) / 255 * 0.55
        sh = np.roll(sh, 5, axis=0)
        gl = np.asarray(mask.filter(ImageFilter.GaussianBlur(18)), np.float32) / 255 * glow
        P = np.zeros(a.shape + (3,), np.float32)
        A = np.zeros(a.shape, np.float32)
        for c, al in ((np.zeros(3, np.float32), sh), (np.array(glow_col, np.float32), gl)):
            P = c * al[..., None] + P * (1 - al[..., None]); A = al + A * (1 - al)
        P = rgb * a[..., None] + P * (1 - a[..., None]); A = a + A * (1 - a)
        t = np.concatenate([P, A[..., None] * 255], -1)
        x0, y0, x1, y1 = mask.getbbox()
        m = pad - 20  # обрезка симметрично вокруг букв: центр слоя = центр букв
        t = t[max(0, y0 - m):y1 + m, max(0, x0 - m):x1 + m]
        self.t = torch.from_numpy(np.ascontiguousarray(t)).to(DEV).half().permute(2, 0, 1).contiguous()  # 4×h×w
        self.box = (-(x1 - x0) / 2, -(y1 - y0) / 2, (x1 - x0) / 2, (y1 - y0) / 2)

    def frame_box(self, cx, cy, s=1.0):
        x0, y0, x1, y1 = self.box
        return (int(cx + x0 * s), int(cy + y0 * s), int(cx + x1 * s + 1), int(cy + y1 * s + 1))

    def blit(self, fr, cx, cy, s=1.0, o=1.0):
        if o <= 0.003:
            return fr
        t = self.t
        if abs(s - 1) > 1e-3:
            t = F.interpolate(t[None].float(), scale_factor=s, mode="bilinear", align_corners=False)[0].half()
        h, w = t.shape[1:]
        x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
        if X0 >= X1 or Y0 >= Y1:
            return fr
        sub = t[:, Y0 - y0:Y1 - y0, X0 - x0:X1 - x0].permute(1, 2, 0)
        a = sub[..., 3:] / 255 * o
        fr[Y0:Y1, X0:X1] = fr[Y0:Y1, X0:X1] * (1 - a) + sub[..., :3] * o
        return fr


def smart_wrap(words, measure, max_w, max_lines=4):
    """Переносы по смыслу → (штраф, строки) для данного шрифта: строка не кончается предлогом/союзом,
    ширины ровнее, нет одиночного слова в середине."""
    best = None
    n = len(words)
    for k in range(1, min(max_lines, n) + 1):
        for cuts in itertools.combinations(range(1, n), k - 1):
            idx = (0,) + cuts + (n,)
            lines = [" ".join(words[idx[i]:idx[i + 1]]) for i in range(k)]
            ws = [measure(l) for l in lines]
            if max(ws) > max_w:
                continue
            pen = (max(ws) - min(ws)) * 0.4 + sum(500 for i in range(k - 1) if words[idx[i + 1] - 1].lower().strip("«»,.") in SHORT)
            pen += sum(300 for i in range(1, k - 1) if idx[i + 1] - idx[i] == 1)
            pen += sum(500 for i in range(k - 1) if idx[i + 1] - 1 > 0 and words[idx[i + 1] - 1][:1].isupper())  # «Новый | год»
            sc = 8 * (k >= 3) + 8 * (k >= 4) + pen / 40
            if best is None or sc < best[0]:
                best = (sc, lines)
    return best


# ---------- картинка ----------
LUM = torch.tensor([0.299, 0.587, 0.114], device=DEV, dtype=torch.half)


def grade(x: torch.Tensor, kind: str, amt: float) -> torch.Tensor:
    """x — 0..1 half H×W×3. Тени/света с оттенком + насыщенность + S-кривая."""
    if amt <= 0:
        return x
    tv = lambda v: torch.tensor(v, device=DEV, dtype=torch.half)
    sh, hi, sat, con = {
        "teal": ([-0.05, 0.035, 0.075], [0.075, 0.03, -0.055], 0.85, 0.22),
        "steel": ([-0.03, 0.01, 0.07], [-0.01, 0.015, 0.05], 0.62, 0.25),
        "amber": ([0.02, -0.005, -0.04], [0.09, 0.045, -0.04], 0.9, 0.2),
        "bleach": ([-0.02, 0.01, 0.03], [0.02, 0.02, 0.0], 0.45, 0.35),
    }[kind]
    L = (x * LUM).sum(-1, keepdim=True)
    y = x + ((1 - L) ** 2 * tv(sh) + L ** 2 * tv(hi))
    L2 = (y * LUM).sum(-1, keepdim=True)
    y = L2 + (y - L2) * sat
    y = y + con * (y * y * (3 - 2 * y) - y)  # S-кривая
    return (x + (y - x) * amt).clamp(0, 1)


def _vignette(k=0.5):
    yy = torch.linspace(-1, 1, H, device=DEV)[:, None]
    xx = torch.linspace(-1, 1, W, device=DEV)[None] * (W / H)
    r2 = yy ** 2 + (xx / 0.75) ** 2
    return (1 - k * r2.clamp(0, 1.4) / 1.4).clamp(0, 1).half()[..., None]


def _grid(cx, cy, sw, sh, ow, oh, iw=W, ih=H):
    xs = cx + torch.linspace(-0.5, 0.5, ow, device=DEV) * sw * (ow - 1) / ow
    ys = cy + torch.linspace(-0.5, 0.5, oh, device=DEV) * sh * (oh - 1) / oh
    gx = (xs + 0.5) / iw * 2 - 1
    gy = (ys + 0.5) / ih * 2 - 1
    return torch.stack(torch.meshgrid(gy, gx, indexing="ij")[::-1], -1)[None]


def sample(img_chw, cx, cy, sw, sh, ow, oh):
    """Кусок картинки (1×3×H×W) с дробными координатами → oh×ow×3 (плавный наезд без ступенек)."""
    g = _grid(cx, cy, sw, sh, ow, oh).to(img_chw.dtype)
    return F.grid_sample(img_chw, g, mode="bilinear", padding_mode="border", align_corners=False)[0].permute(1, 2, 0)


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def ease_out(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


# ---------- звук ----------
def braam(rnd, dur=2.4, f0=55.0, gain=0.5):
    """Низкий «брааам»: пилы на квинте + октава, мягкий срез, медленное затухание + удар снизу."""
    n = int(dur * SR); t = np.arange(n) / SR
    x = np.zeros(n)
    for f, a in ((f0, 1.0), (f0 * 1.5, 0.6), (f0 * 2, 0.45), (f0 * 1.007, 0.7)):
        ph = (f * t + rnd.uniform()) % 1
        x += a * (2 * ph - 1)
    k = 60  # грубый срез верха
    x = np.convolve(x, np.ones(k) / k, "same")
    env = np.minimum(1, t / 0.03) * np.exp(-t * 1.3)
    x = x / np.abs(x).max() * env
    b = C.sfx("boom", rnd)[:, 0]
    b = b[:n] if len(b) >= n else np.pad(b, (0, n - len(b)))
    x = x + b * 0.8
    x = x / np.abs(x).max() * gain
    return np.stack([x, x], 1).astype(np.float32)


# ---------- концепция ----------
class Hooks:
    music_db = -10.0

    def __init__(self, a: dict, var: int | None = None):
        self.a = a
        seed = zlib.crc32(a["q"].encode("utf-8")) + 1000003 * (var or 0)
        r = np.random.default_rng(seed)
        self.rnd = r
        self.seed = seed
        self.tag = TAGLINES[int(r.integers(len(TAGLINES)))]
        self.duo = DUOS[int(r.integers(len(DUOS)))]
        self.post_line = POST_LINES[int(r.integers(len(POST_LINES)))]
        n_st = int(r.choice([2, 3], p=[0.35, 0.65]))
        self.stills = [float(x) for x in r.choice(STILL_TIMES, n_st, replace=False)]
        kinds = list(r.permutation(list(SHOTS)))
        self.shots = [kinds[i % 3] for i in range(n_st)]
        self.grade = str(r.choice(GRADES))
        self.music_a = float(r.choice(MUSIC_A))
        if var is None and a["q"].startswith("Как встретить Новый год"):  # тест: каноничный вариант из брифа
            self.tag, self.duo, self.post_line = TAGLINES[0], DUOS[0], POST_LINES[0]
            self.stills, self.shots, self.grade, self.music_a = [3.0, 6.5, 33.5], ["band", "strip", "wide"], "teal", MUSIC_A[0]
        self._P = None
        self._built = False

    # --- тайминг вставки (кадры) ---
    T_CARD1, T_STILL, T_DUO, T_Q = 1.4, 1.3, 1.15, 1.75

    def pre_s(self, P):
        self._P = P
        return round((self.T_CARD1 + self.T_STILL + self.T_DUO + self.T_Q) * FPS) / FPS

    def post_s(self, P):
        self._P = P
        return 2.2

    def plan_kw(self):
        return dict(hold=1.3)

    # --- графика (один раз) ---
    def _build(self):
        if self._built:
            return
        self._built = True
        heavy = lambda s: font("display-heavy", s)
        bold = lambda s: font("display-bold", s)
        med = lambda s: font("display-medium", s)

        def fit(lines, fn, size, track, max_w):
            while size > 24 and max(line_w([(l, WHITE)], fn(size), track) for l in lines) > max_w:
                size -= 2
            return size

        def caps(lines, fn, size, track, max_w=720):
            size = fit(lines, fn, size, track, max_w)
            return Layer([[(l, WHITE)] for l in lines], fn(size), track=track, lh=int(size * 1.25))

        self.L_tag = caps(self.tag, heavy, 100, 6, max_w=740)
        ds = fit(list(self.duo), heavy, 100, 6, 740)
        self.L_duo1 = caps([self.duo[0]], heavy, ds, 6, max_w=740)
        self.L_duo2 = caps([self.duo[1]], heavy, ds, 6, max_w=740)
        # вопрос: «…» жёлтые кавычки, переносы по смыслу
        q = self.a["q"].strip().rstrip("?.!")
        words = ("«" + q + "»").split()
        best = None
        for sz in range(78, 40, -2):
            fz = bold(sz)
            r = smart_wrap(words, lambda s, fz=fz: fz.getlength(s), 740, 3 if sz > 56 else 4)
            if r and (best is None or sz - r[0] > best[0]):
                best = (sz - r[0], sz, r[1])
        _, size, lines = best
        f = bold(size)
        segs = []
        for l in lines:
            s = []
            if l.startswith("«"):
                s.append(("«", YELLOW)); l = l[1:]
            tail = l.endswith("»")
            s.append((l[:-1] if tail else l, WHITE))
            if tail:
                s.append(("»", YELLOW))
            segs.append(s)
        self.L_q = Layer(segs, f, track=0, lh=int(size * 1.17), glow=0.25)
        self.q_lines = lines
        self.L_qlabel = Layer([[("ВОПРОС", RED)]], med(34), track=12, glow=0.0)
        # финал
        self.L_title = caps(["КУРС ПО ИИ"], heavy, 120, 16, max_w=700)
        self.L_post = caps([self.post_line], med, 38, 7, max_w=700)
        self.L_url = Layer([[("ya.ru", WHITE)]], bold(66), track=2, glow=0.2)
        # значок «Я»: красный круг + белая Я
        d = 92
        im = Image.new("RGBA", (d + 40, d + 40), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.ellipse((20, 20, 20 + d, 20 + d), fill=RED + (255,))
        fy = bold(64)
        bx0, by0, bx1, by1 = dr.textbbox((0, 0), "Я", font=fy)
        dr.text((20 + d / 2 - (bx0 + bx1) / 2, 20 + d / 2 - (by0 + by1) / 2), "Я", font=fy, fill=WHITE + (255,))
        arr = np.asarray(im, np.float32)
        arr[..., :3] *= arr[..., 3:] / 255
        self.badge = torch.from_numpy(arr).to(DEV).half().permute(2, 0, 1).contiguous()
        # полоса света (анаморфный блик)
        yy = torch.arange(-80, 80, device=DEV).float()[:, None]
        xx = torch.arange(W, device=DEV).float()[None] - W / 2
        prof = torch.exp(-(yy / 2.2) ** 2) + 0.32 * torch.exp(-(yy / 13) ** 2) + 0.1 * torch.exp(-(yy / 42) ** 2)
        horiz = 0.75 * torch.exp(-(xx / 330) ** 2) + 0.25 * torch.exp(-(xx / 900) ** 2)
        self.streak = (prof * horiz)[..., None] * torch.tensor([110, 185, 255], device=DEV).float()
        self.streak = self.streak.half()
        self.vig = _vignette(0.55)
        self.vig_core = _vignette(0.28)
        # стоп-кадры
        self.still_img = []
        for t in self.stills:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(C.SRC), "-frames:v", "1",
                                  "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
            x = torch.frombuffer(bytearray(raw), dtype=torch.uint8).view(H, W, 3).to(DEV).half() / 255
            x = grade(x, self.grade, 1.0)
            x = (x ** 1.15) * 0.68 * self.vig  # темнее, тяжелее
            self.still_img.append(x.permute(2, 0, 1)[None].contiguous())
        d = self.badge.shape[2] - 40
        uw = self.L_url.box[2] - self.L_url.box[0]
        gap = 20
        left = W / 2 - (d + gap + uw) / 2
        self.bx, self.ux, self.uy = left + d / 2, left + d + gap + uw / 2, 1040 - 6
        self.grain_gen = torch.Generator(device=DEV)
        self.grain_gen.manual_seed(self.seed & 0x7FFFFFFF)
        self._check_safe()

    def _check_safe(self):
        probs = []
        for name, L, cy, s in (("tag", self.L_tag, CY, 1.04), ("duo1", self.L_duo1, CY - 70, 1.04),
                               ("duo2", self.L_duo2, CY + 70, 1.04), ("q", self.L_q, CY + 30, 1.06),
                               ("qlabel", self.L_qlabel, self._qlabel_y(), 1.0), ("title", self.L_title, 780, 1.1),
                               ("post", self.L_post, 905, 1.0), ("url", self.L_url, 1040, 1.0)):
            p = check_box(W, H, L.frame_box(self.ux if name == "url" else W / 2, cy, s))
            if p:
                probs.append((name, p))
        assert not probs, probs

    def _qlabel_y(self):
        return CY + 30 + self.L_q.box[1] - 50

    def _grain(self, fr, amp=5.0):
        n = torch.randn(H // 3, W // 3, generator=self.grain_gen, device=DEV).half()
        n = n.repeat_interleave(3, 0).repeat_interleave(3, 1)[..., None]
        return fr + n * amp

    def _streak(self, fr, cy, inten):
        if inten <= 0.01:
            return fr
        y0 = int(cy) - 80
        Y0, Y1 = max(0, y0), min(H, y0 + 160)
        fr[Y0:Y1] = fr[Y0:Y1] + self.streak[Y0 - y0:Y1 - y0] * inten
        return fr

    def _black(self):
        return torch.zeros(H, W, 3, device=DEV, dtype=torch.half)

    # --- до основы ---
    def pre_frames(self, P):
        self._build()
        n1 = round(self.T_CARD1 * FPS)
        n2 = round(self.T_STILL * FPS)
        n3 = round(self.T_DUO * FPS)
        n4 = round(self.pre_s(P) * FPS) - n1 - n2 - n3
        # 1) слоган
        for i in range(n1):
            t = i / FPS
            fr = self._black()
            fi, fo = ease(t / 0.35), 1 - ease((t - (self.T_CARD1 - 0.25)) / 0.25)
            fr = self._streak(fr, CY, (0.25 + 0.75 * np.exp(-t * 3.5)) * fi * fo)
            fr = self.L_tag.blit(fr, W / 2, CY, s=1.04 - 0.04 * ease_out(t / self.T_CARD1), o=fi * fo)
            yield self._grain(fr).clamp(0, 255)
        # 2) стоп-кадры: жёсткая склейка + вспышка, медленный наезд, широкий экран
        k = len(self.stills)
        lens = [n2 // k + (1 if j < n2 % k else 0) for j in range(k)]
        for img, shot, m in zip(self.still_img, self.shots, lens):
            S = SHOTS[shot]
            for i in range(m):
                p = i / max(1, m - 1)
                z = 1 + (S["zmax"] - 1) * p
                ow, oh = W, S["oh"]
                sw, sh = ow / z, oh / z
                cy = S["cy0"] + (S["cy1"] - S["cy0"]) * p
                cy = min(max(cy, sh / 2), H - sh / 2)
                cx = W / 2 + (W - sw) / 2 * 0.5 * (1 if shot != "band" else -1)
                fr = self._black()
                fr[S["oy"]:S["oy"] + oh] = sample(img, cx, cy, sw, sh, ow, oh) * 255
                if i < 3:
                    fr = fr + 255 * (0.55, 0.22, 0.06)[i]
                yield self._grain(fr, 6.0).clamp(0, 255)
        # 3) «ОДИН ЧЕЛОВЕК. / ОДИН ВОПРОС.» — вторая строка через 0.4 с
        d2 = 0.42
        for i in range(n3):
            t = i / FPS
            fr = self._black()
            fo = 1 - ease((t - (self.T_DUO - 0.2)) / 0.2)
            o1 = ease(t / 0.2) * fo
            o2 = ease((t - d2) / 0.2) * fo
            fr = self.L_duo1.blit(fr, W / 2, CY - 70, s=1.04 - 0.04 * ease_out(t / self.T_DUO), o=o1)
            fr = self.L_duo2.blit(fr, W / 2, CY + 70, s=1.04 - 0.04 * ease_out((t - d2) / (self.T_DUO - d2)), o=o2)
            yield self._grain(fr).clamp(0, 255)
        # 4) вопрос в кавычках; в конце — рывок вперёд и затемнение (в основу — по удару)
        qy, ly = CY + 30, self._qlabel_y()
        for i in range(n4):
            t = i / FPS
            T = n4 / FPS
            fr = self._black()
            fi = ease(t / 0.3)
            fo = 1 - ease((t - (T - 0.2)) / 0.2)
            s = 1.04 - 0.04 * ease_out(t / (T - 0.2)) + 0.02 * ease((t - (T - 0.2)) / 0.2)
            fr = self.L_qlabel.blit(fr, W / 2, ly, o=fi * fo)
            fr = self.L_q.blit(fr, W / 2, qy, s=s, o=fi * fo)
            yield self._grain(fr).clamp(0, 255)
        torch.cuda.empty_cache()

    # --- поверх основы ---
    def overlay(self, t, fr, P):
        # цветокор «как в фильме» только на частях с одним Егором (телефон не трогаем)
        if t < 11.75:
            w = 1.0
        elif t < 12.05:
            w = 1 - (t - 11.75) / 0.3
        elif t >= P.t_out + 0.15:
            w = min(1.0, (t - P.t_out - 0.15) / 0.3)
        else:
            w = 0.0
        # наезд на «Погнали!» (10.03) — 1.06, держим, плавно назад до прихода телефона
        z = 1.0
        if 10.0 <= t < 11.75:
            z = 1 + 0.06 * ease((t - 10.0) / 0.1) * (1 - ease((t - 11.2) / 0.55))
        if z > 1.0005:
            img = fr.permute(2, 0, 1)[None]
            sh = H / z
            cy = min(max(640.0, sh / 2), H - sh / 2)  # к лицу, не выходя за кадр
            fr = sample(img, W / 2, cy, W / z, sh, W, H)
        if w > 0:
            x = grade(fr / 255, self.grade, 0.4 * w)
            x = x * (1 - w + w * self.vig_core)
            fr = x * 255
        if t < 0.12:
            fr = fr + 255 * 0.5 * (1 - t / 0.12)
        return fr.clamp(0, 255)

    # --- после основы ---
    def post_frames(self, P):
        self._build()
        n = round(self.post_s(P) * FPS)
        bx, ux, uy = self.bx, self.ux, self.uy
        for i in range(n):
            t = i / FPS
            fr = self._black()
            fi = ease(t / 0.15)
            fr = self._streak(fr, 780, (0.3 + 0.7 * np.exp(-t * 3)) * fi)
            fr = self.L_title.blit(fr, W / 2, 780, s=1.1 - 0.1 * ease_out(t / 2.0), o=fi)
            fr = self.L_post.blit(fr, W / 2, 905, o=ease((t - 0.3) / 0.3))
            pu = ease_out((t - 0.6) / 0.25)
            if pu > 0:
                s = 0.85 + 0.15 * pu
                b = F.interpolate(self.badge[None].float(), scale_factor=s, mode="bilinear", align_corners=False)[0].half()
                h, w = b.shape[1:]
                x0, y0 = int(round(bx - w / 2)), int(round(1040 - h / 2))
                sub = b.permute(1, 2, 0)
                a = sub[..., 3:] / 255 * pu
                fr[y0:y0 + h, x0:x0 + w] = fr[y0:y0 + h, x0:x0 + w] * (1 - a) + sub[..., :3] * pu
                fr = self.L_url.blit(fr, ux, uy, s=s, o=pu)
            yield self._grain(fr).clamp(0, 255)
        torch.cuda.empty_cache()

    # --- звук ---
    def extra_sfx(self, P):
        self._P = P
        r = np.random.default_rng(self.seed)
        boom = lambda g: C.sfx("boom", r) * g
        n1 = round(self.T_CARD1 * FPS) / FPS
        n2 = round(self.T_STILL * FPS) / FPS
        n3 = round(self.T_DUO * FPS) / FPS
        k = len(self.stills)
        m = round(self.T_STILL * FPS)
        lens = [m // k + (1 if j < m % k else 0) for j in range(k)]
        ev = [(0.0, braam(r, gain=0.55))]
        t = n1
        for L in lens:
            ev.append((t, boom(0.75)))
            ev.append((max(0.0, t - 0.2), "whoosh"))
            t += L / FPS
        t3 = n1 + n2
        ev += [(t3, boom(0.8)), (t3 + 0.42, boom(0.7)), (t3 + n3, boom(0.6))]
        ev.append((P.off - 1.5, "riser"))
        ev.append((P.off + 0.0, boom(0.45)))
        ev.append((P.off + 10.03, boom(0.5)))       # «Погнали!»
        end = P.off + P.t_end
        ev.append((end, braam(r, dur=2.2, f0=49.0, gain=0.6)))
        ev.append((end + 0.6, "pop"))
        return ev

    # --- музыка: удар+гул до основы, плотная часть тише под основой, большой удар трека на финальном титре ---
    @property
    def music(self):
        P = self._P
        if P is None:
            return MUSIC
        off, end = P.off, P.off + P.t_end
        tot = end + 2.2 + 0.5
        key = hashlib.md5(f"{self.music_a}|{off:.3f}|{P.t_end:.3f}".encode()).hexdigest()[:12]
        out = CACHE / f"music_{key}.wav"
        if out.exists():
            return out
        CACHE.mkdir(parents=True, exist_ok=True)
        m = C._wav(MUSIC)
        buf = np.zeros((int(tot * SR) + SR, 2), np.float32)

        def seg(src_t, d0, d1, gain_db, fi, fo):
            a = int(src_t * SR); nn = int((d1 - d0) * SR)
            x = m[a:a + nn].copy() * (10 ** (gain_db / 20))
            n_i, n_o = int(fi * SR), int(fo * SR)
            if n_i:
                x[:n_i] *= np.linspace(0, 1, n_i)[:, None]
            if n_o:
                x[-n_o:] *= np.linspace(1, 0, n_o)[:, None]
            i0 = int(d0 * SR)
            buf[i0:i0 + len(x)] += x

        seg(self.music_a - 0.04, 0.0, off + 0.12, 0.0, 0.0, 0.12)          # удар + гул (титры)
        b0 = HIT_C - 0.04 - P.t_end                                         # плотная часть, кончается перед ударом
        seg(b0, off, end + 0.03, -9.0, 0.03, 0.06)
        seg(HIT_C - 0.04, end, tot, 0.0, 0.0, 0.0)                           # большой удар → финальный титр
        buf /= max(1e-6, float(np.abs(buf).max()))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-", str(out)],
                       input=buf.tobytes(), check=True)
        return out


if __name__ == "__main__":  # проверка безопасной зоны и переменных без рендера
    import json, sys
    ans = json.loads((ROOT / "output/_work/es_ya/test_answers.json").read_text(encoding="utf-8"))
    for i, a in enumerate(ans):
        for v in (None, 1, 2):
            h = Hooks(a, var=v)
            h._build()
            print(i, v, h.tag, h.duo, h.post_line, h.stills, h.shots, h.grade, h.q_lines)
