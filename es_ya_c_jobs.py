"""#38 «Профессии»: «ИИ для водителя / повара / учителя / дачника…».

Титр профессии (жёлтая карточка, крупный значок профессии, «ИИ ДЛЯ» + профессия буквами по одной, кадр-ситуация) →
карточка уезжает вверх и открывает Егора → нижняя плашка «Курс по ИИ для водителей» → над телефоном плашка «ИИ для
водителя», на ответе — галочка → концовка: карточка возвращается, печать «ОСВОЕНО».
Переменная ролика: профессия (`a["prof"]`, иначе по теме вопроса), ситуация (`a["sit"]`), вопрос по профессии.
Свой звук на профессию: мотор (водитель), шкворчание (повар), школьный звонок (учитель), птицы (дачник).

В начале файла — общий набор (KIT) для концепций 38–40: слои RGBA → torch half (премультипл.), blit со сдвигом/масштабом/
поворотом, размытие в движении, текст с тенью, значки, синтез звуков.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import es_ya_core as C

# ============================== KIT (общий для 38–40) ==============================
ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
MUS = ROOT / "downloads/yt_music_fix_1119/noCID"
W, H, FPS, SR, DEV = C.W, C.H, C.FPS, C.SR, C.DEV
RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (18, 18, 20), (255, 255, 255)

_FC: dict = {}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    """kind: display-heavy / display-bold / display-medium / text-regular / text-medium / text-bold."""
    k = (kind, int(size))
    if k not in _FC:
        _FC[k] = ImageFont.truetype(str(FD / f"4_{kind}.woff2"), int(size))
    return _FC[k]


def cl(x: float) -> float:
    return min(1.0, max(0.0, x))


def seg(t: float, a: float, b: float) -> float:
    return cl((t - a) / (b - a))


def e_out(x: float, p: float = 3) -> float:
    return 1 - (1 - cl(x)) ** p


def e_in(x: float, p: float = 2) -> float:
    return cl(x) ** p


def e_io(x: float) -> float:
    x = cl(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def e_back(x: float, s: float = 1.9) -> float:
    x = cl(x) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def T(img: Image.Image) -> torch.Tensor:
    """PIL RGBA → 4×h×w half cuda, цвет умножен на альфу (0..255), альфа 0..1."""
    a = torch.from_numpy(np.asarray(img.convert("RGBA"))).to(DEV).half().permute(2, 0, 1).contiguous()
    al = a[3:4] / 255
    return torch.cat([a[:3] * al, al], 0)


def blit(fr: torch.Tensor, L: torch.Tensor, cx: float, cy: float, s: float = 1.0, rot: float = 0.0, a: float = 1.0,
         sx: float = 1.0, sy: float = 1.0) -> torch.Tensor:
    """Наложить слой L (4×h×w) центром в (cx, cy) с масштабом/поворотом (градусы, по часовой) и прозрачностью a."""
    if a <= 0.004 or s * min(sx, sy) <= 0.01:
        return fr
    h, w = L.shape[1], L.shape[2]
    kx, ky = s * sx, s * sy
    if abs(rot) < 0.01 and abs(kx - 1) < 1e-3 and abs(ky - 1) < 1e-3:
        x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
        if X0 >= X1 or Y0 >= Y1:
            return fr
        sub = L[:, Y0 - y0:Y1 - y0, X0 - x0:X1 - x0]
        al = (sub[3] * a)[..., None]
        fr[Y0:Y1, X0:X1] = fr[Y0:Y1, X0:X1] * (1 - al) + sub[:3].permute(1, 2, 0) * a
        return fr
    r = math.radians(rot)
    c, sn = math.cos(r), math.sin(r)
    pts = [(u * kx, v * ky) for u, v in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
    xs = [cx + c * u - sn * v for u, v in pts]
    ys = [cy + sn * u + c * v for u, v in pts]
    X0, X1 = max(0, int(min(xs)) - 1), min(W, int(max(xs)) + 2)
    Y0, Y1 = max(0, int(min(ys)) - 1), min(H, int(max(ys)) + 2)
    if X0 >= X1 or Y0 >= Y1:
        return fr
    dx = (torch.arange(X0, X1, device=DEV, dtype=torch.float32) + 0.5 - cx)[None, :]
    dy = (torch.arange(Y0, Y1, device=DEV, dtype=torch.float32) + 0.5 - cy)[:, None]
    u = (c * dx + sn * dy) / kx
    v = (-sn * dx + c * dy) / ky
    grid = torch.stack([u / (w / 2), v / (h / 2)], -1)[None]
    out = F.grid_sample(L[None].float(), grid, mode="bilinear", padding_mode="zeros", align_corners=False)[0].half()
    al = (out[3] * a)[..., None]
    fr[Y0:Y1, X0:X1] = fr[Y0:Y1, X0:X1] * (1 - al) + out[:3].permute(1, 2, 0) * a
    return fr


def blit_mb(fr: torch.Tensor, L: torch.Tensor, p0: tuple, p1: tuple, n: int = 7, **kw) -> torch.Tensor:
    """Размытие в движении: среднее n положений между p0 и p1 (cx, cy[, rot])."""
    dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    if dist < 10:
        return blit(fr, L, p1[0], p1[1], **kw)
    n = max(2, min(n, int(dist / 14) + 2))
    acc = torch.zeros_like(fr)
    for i in range(n):
        k = i / (n - 1)
        kw2 = dict(kw)
        if len(p0) > 2:
            kw2["rot"] = p0[2] + (p1[2] - p0[2]) * k
        acc += blit(fr.clone(), L, p0[0] + (p1[0] - p0[0]) * k, p0[1] + (p1[1] - p0[1]) * k, **kw2)
    return acc / n


def solid(col) -> torch.Tensor:
    fr = torch.empty(H, W, 3, device=DEV, dtype=torch.half)
    fr[:] = torch.tensor(col, device=DEV, dtype=torch.half)
    return fr


def text_img(txt: str, fnt, fill=WHT, shadow: float = 0.0, sblur: int = 12, soff=(0, 8), spacing: int = 10,
             align: str = "center") -> Image.Image:
    """Текст (можно в несколько строк) в RGBA по размеру + мягкая тень (shadow — её плотность)."""
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    bb = d.multiline_textbbox((0, 0), txt, font=fnt, spacing=spacing, align=align)
    pad = (sblur * 3 + max(abs(soff[0]), abs(soff[1])) + 4) if shadow else 6
    w, h = int(math.ceil(bb[2] - bb[0])) + 2 * pad, int(math.ceil(bb[3] - bb[1])) + 2 * pad
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).multiline_text((pad - bb[0], pad - bb[1]), txt, font=fnt, fill=255, spacing=spacing, align=align)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if shadow:
        sh = m.filter(ImageFilter.GaussianBlur(sblur)).point(lambda v: int(v * shadow))
        tmp = Image.new("L", (w, h), 0)
        tmp.paste(sh, soff)
        sl = Image.new("RGBA", (w, h), (0, 0, 0, 255))
        sl.putalpha(tmp)
        out = Image.alpha_composite(out, sl)
    col = Image.new("RGBA", (w, h), tuple(fill) + (255,))
    col.putalpha(m)
    return Image.alpha_composite(out, col)


def rrect(w: int, h: int, r: float, fill, outline=None, ow: int = 0, k: int = 3) -> Image.Image:
    big = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * k - 1, h * k - 1), int(r * k), fill=fill, outline=outline, width=ow * k)
    return big.resize((w, h), Image.LANCZOS)


def with_shadow(img: Image.Image, blur: int = 22, off=(0, 14), op: float = 0.35) -> Image.Image:
    pad = blur * 3 + max(abs(off[0]), abs(off[1]))
    w, h = img.size
    out = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    a = Image.new("L", out.size, 0)
    a.paste(img.getchannel("A"), (pad + off[0], pad + off[1]))
    a = a.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 255))
    sh.putalpha(a)
    out = Image.alpha_composite(out, sh)
    out.alpha_composite(img, (pad, pad))
    return out


def paste_c(dst: Image.Image, src: Image.Image, cx: float, cy: float):
    dst.alpha_composite(src, (int(round(cx - src.width / 2)), int(round(cy - src.height / 2))))


def fit_font(txt: str, kind: str, size: int, max_w: int) -> ImageFont.FreeTypeFont:
    while size > 20 and font(kind, size).getlength(txt) > max_w:
        size -= 4
    return font(kind, size)


def check_mark(S: int, col=WHT, bg=RED, k: int = 3) -> Image.Image:
    """Круг с галочкой."""
    Z = S * k
    im = Image.new("RGBA", (Z, Z), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, Z - 1, Z - 1), fill=bg)
    d.line([(0.27 * Z, 0.52 * Z), (0.43 * Z, 0.68 * Z), (0.74 * Z, 0.34 * Z)], fill=col, width=int(0.12 * Z), joint="curve")
    for p in ((0.27 * Z, 0.52 * Z), (0.74 * Z, 0.34 * Z)):
        r = 0.06 * Z
        d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=col)
    return im.resize((S, S), Image.LANCZOS)


# ---------- значки профессий (чёрные пиктограммы, сглаживание ×3) ----------
def icon(kind: str, S: int, col=BLK, bg=WHT) -> Image.Image:
    k = 3
    Z = S * k
    im = Image.new("RGBA", (Z, Z), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = Z / 2

    def circ(x, y, r, **kw):
        d.ellipse((x - r, y - r, x + r, y + r), **kw)

    def thick(p0, p1, w):
        d.line([p0, p1], fill=col, width=int(w))
        circ(*p0, w / 2, fill=col)
        circ(*p1, w / 2, fill=col)

    if kind == "wheel":  # руль
        R, rw = 0.45 * Z, 0.10 * Z
        circ(c, c, R, outline=col, width=int(rw))
        for ang in (-8, 188, 90):
            a = math.radians(ang)
            thick((c, c + 0.02 * Z), (c + math.cos(a) * (R - rw * 0.6), c + math.sin(a) * (R - rw * 0.6)), 0.095 * Z)
        circ(c, c + 0.02 * Z, 0.16 * Z, fill=col)
        circ(c, c + 0.02 * Z, 0.065 * Z, fill=bg)
        for ang in (-60, -120):  # хваты на ободе
            a = math.radians(ang)
            circ(c + math.cos(a) * R, c + math.sin(a) * R, 0.065 * Z, fill=col)
    elif kind == "chef":  # колпак
        circ(0.31 * Z, 0.42 * Z, 0.17 * Z, fill=col)
        circ(0.69 * Z, 0.42 * Z, 0.17 * Z, fill=col)
        circ(0.50 * Z, 0.31 * Z, 0.22 * Z, fill=col)
        d.rounded_rectangle((0.26 * Z, 0.42 * Z, 0.74 * Z, 0.84 * Z), 0.04 * Z, fill=col)
        d.rectangle((0.26 * Z, 0.66 * Z, 0.74 * Z, 0.695 * Z), fill=bg)
        for x in (0.39, 0.5, 0.61):
            d.line([(x * Z, 0.47 * Z), (x * Z, 0.61 * Z)], fill=bg, width=int(0.025 * Z))
    elif kind == "board":  # доска на ножках
        d.rounded_rectangle((0.06 * Z, 0.12 * Z, 0.94 * Z, 0.70 * Z), 0.05 * Z, fill=col)
        d.rounded_rectangle((0.13 * Z, 0.19 * Z, 0.87 * Z, 0.63 * Z), 0.025 * Z, fill=bg)
        thick((0.30 * Z, 0.70 * Z), (0.20 * Z, 0.93 * Z), 0.07 * Z)
        thick((0.70 * Z, 0.70 * Z), (0.80 * Z, 0.93 * Z), 0.07 * Z)
        f = font("display-heavy", int(0.21 * Z))
        bb = d.textbbox((0, 0), "АБВ", font=f)
        d.text((c - (bb[2] + bb[0]) / 2, 0.41 * Z - (bb[3] + bb[1]) / 2), "АБВ", font=f, fill=col)
    elif kind == "can":  # лейка
        d.rounded_rectangle((0.16 * Z, 0.40 * Z, 0.60 * Z, 0.86 * Z), 0.07 * Z, fill=col)
        d.arc((0.20 * Z, 0.20 * Z, 0.56 * Z, 0.60 * Z), 180, 360, fill=col, width=int(0.07 * Z))
        d.polygon([(0.55 * Z, 0.60 * Z), (0.80 * Z, 0.30 * Z), (0.86 * Z, 0.35 * Z), (0.60 * Z, 0.74 * Z)], fill=col)
        d.polygon([(0.74 * Z, 0.24 * Z), (0.92 * Z, 0.40 * Z), (0.86 * Z, 0.44 * Z), (0.70 * Z, 0.29 * Z)], fill=col)
        for x, y in ((0.93 * Z, 0.52 * Z), (0.86 * Z, 0.60 * Z), (0.95 * Z, 0.66 * Z)):
            circ(x, y, 0.028 * Z, fill=col)
    return im.resize((S, S), Image.LANCZOS)


# ---------- звуки (numpy stereo float32 48 кГц) ----------
def _st(x: np.ndarray) -> np.ndarray:
    return np.stack([x, x], 1).astype(np.float32)


def _lp(x: np.ndarray, k: int) -> np.ndarray:
    return np.convolve(x, np.ones(k) / k, "same")


def snd(kind: str, seed: int = 0, gain: float = 1.0) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    if kind == "engine":  # стартер → «врум» → холостой
        n = int(1.6 * SR); t = np.arange(n) / SR
        crank = (np.sin(2 * np.pi * 7.5 * t) > 0) * (t < 0.42)
        f = np.where(t < 0.42, 18 + 4 * np.sin(2 * np.pi * 7.5 * t), 30 + 42 * np.exp(-((t - 0.72) / 0.2) ** 2))
        ph = 2 * np.pi * np.cumsum(f) / SR
        saw = sum(np.sin(k * ph) / k for k in range(1, 10))
        env = np.where(t < 0.42, 0.45 * crank, np.minimum(1, (t - 0.42) * 10)) * np.exp(-np.maximum(0, t - 1.0) * 5)
        x = (saw * 0.3 + _lp(rnd.standard_normal(n), 24) * 0.5) * env
    elif kind == "sizzle":
        n = int(1.1 * SR); t = np.arange(n) / SR
        nz = np.diff(rnd.standard_normal(n + 1))
        pops = (rnd.random(n) < 0.002) * rnd.uniform(0.5, 1, n)
        x = (nz * 0.12 + np.convolve(pops, np.exp(-np.arange(200) / 30), "same") * 0.25) * np.minimum(1, t * 8) * np.exp(-t * 1.6)
    elif kind == "bell":  # школьный звонок
        n = int(0.9 * SR); t = np.arange(n) / SR
        trem = 0.55 + 0.45 * np.sign(np.sin(2 * np.pi * 22 * t))
        x = (np.sin(2 * np.pi * 1420 * t) + 0.5 * np.sin(2 * np.pi * 2840 * t) + 0.3 * np.sin(2 * np.pi * 3900 * t)) * trem
        x *= np.minimum(1, t * 30) * np.exp(-np.maximum(0, t - 0.6) * 12) * 0.12
    elif kind == "chirp":
        n = int(0.9 * SR); t = np.arange(n) / SR
        x = np.zeros(n)
        for t0, f0 in ((0.0, 3200), (0.13, 3800), (0.4, 3000), (0.52, 3600)):
            m = (t >= t0) & (t < t0 + 0.09)
            tt = t[m] - t0
            x[m] += np.sin(2 * np.pi * (f0 * tt + 9000 * tt ** 2)) * np.sin(np.pi * tt / 0.09) * 0.18
    elif kind == "rip":  # отрыв бумаги
        n = int(0.26 * SR); t = np.arange(n) / SR
        nz = np.diff(rnd.standard_normal(n + 1))
        gate = 0.35 + 0.65 * (_lp(rnd.standard_normal(n), 160) > 0)
        x = nz * gate * np.sin(np.pi * np.minimum(1, t / 0.26)) ** 0.6 * 0.22
    elif kind == "stamp":
        n = int(0.35 * SR); t = np.arange(n) / SR
        x = np.sin(2 * np.pi * 95 * t) * np.exp(-t * 22) * 0.9 + np.sin(2 * np.pi * 380 * t) * np.exp(-t * 55) * 0.35 \
            + rnd.standard_normal(n) * np.exp(-t * 120) * 0.3
    elif kind == "scribble":  # ручка ставит галочку
        n = int(0.2 * SR); t = np.arange(n) / SR
        x = np.diff(rnd.standard_normal(n + 1)) * (0.5 + 0.5 * np.sin(2 * np.pi * 28 * t)) * np.sin(np.pi * t / t[-1]) * 0.16
    elif kind == "chime":  # праздничные колокольчики
        n = int(1.6 * SR); t = np.arange(n) / SR
        x = np.zeros(n)
        for i, f0 in enumerate((1568, 2093, 2637, 3136)):
            tt = t - i * 0.07
            m = tt >= 0
            x[m] += (np.sin(2 * np.pi * f0 * tt[m]) + 0.35 * np.sin(2 * np.pi * f0 * 2.76 * tt[m])) * np.exp(-tt[m] * 3.2) * 0.07
    elif kind == "paper":  # шорох открытки
        n = int(0.4 * SR); t = np.arange(n) / SR
        x = _lp(np.diff(rnd.standard_normal(n + 1)), 3) * np.sin(np.pi * t / t[-1]) ** 2 * 0.2
    else:
        return C.sfx(kind, rnd) * gain
    return _st(x * gain)


class FrameTrack:
    """Где телефон в основе: frame_spec с пустыми состояниями (верх, масштаб) — плашки ездят вместе с телефоном."""
    ST = {"safari_load": 0, "safari_home": 0, "input": [0], "plan": [0], "find": 0, "loading": 0, "stream": [0], "full": 0}

    @staticmethod
    def phone(t: float, P) -> tuple[float | None, float]:
        s = C.frame_spec(t, P, FrameTrack.ST)
        if "phone" not in s:
            return None, 1.0
        return s["top"], s.get("scale", 1.0)


def chip_alpha(t: float, P, top: float | None) -> float:
    """Плашка над телефоном видна, только когда телефон наверху (полноэкранные части), и не над лицом Егора."""
    if top is None:
        return 0.0
    a = cl((520 - top) / 120) if top > 0 else 1.0
    if 14.88 <= t < 20.6:
        a *= cl(1 - (t - 14.88) / 0.1)
    return a


def first_src_frame() -> torch.Tensor:
    rd = C.Reader(0.0, 0.2)
    fr = rd.at(0.0).half().clone()
    rd.close()
    return fr


# ============================== КОНЦЕПЦИЯ 38 ==============================
PROFS = {
    "водитель": dict(gen="водителя", pl="водителей", icon="wheel", sfx="engine", sit="Мороз. Утро.\nМашина ледяная", theme="Машина"),
    "повар": dict(gen="повара", pl="поваров", icon="chef", sfx="sizzle", sit="В холодильнике пусто,\nа ужин нужен", theme="Ужин из того, что есть"),
    "учитель": dict(gen="учителя", pl="учителей", icon="board", sfx="bell", sit="Завтра урок,\nа идей нет", theme="Дети и учёба"),
    "дачник": dict(gen="дачника", pl="дачников", icon="can", sfx="chirp", sit="Весна скоро,\nа план не готов", theme="Растения и дача"),
}
# Ещё профессии → тема вопросов (значок дорисовать по тому же принципу): курьер, таксист, дальнобойщик (Машина);
# кондитер, официант (Ужин); воспитатель, репетитор (Дети и учёба); офис-менеджер, HR, бухгалтер-не-про-деньги, секретарь
# (Работа и письма); фотограф, блогер (Хобби, Телефон); тренер (Спорт); стилист, парикмахер (Стиль); кинолог, ветеринар
# (Питомцы); гид, проводник, стюардесса (Путешествия); садовник, флорист (Растения); ведущий, тамада (Праздники);
# переводчик, журналист (Слова и языки); айтишник (Телефон и техника); библиотекарь (Кино, книги).
THEME2PROF = {v["theme"]: k for k, v in PROFS.items()}


class Hooks:
    music = MUS / "funk_527077.mp3"
    music_db = -21
    PRE, POST = 2.75, 1.6

    def __init__(self, a: dict):
        self.a = a
        name = a.get("prof") or THEME2PROF.get(a.get("theme"), "водитель")
        self.p = dict(PROFS[name], name=name)
        if a.get("sit"):
            self.p["sit"] = a["sit"]
        self.last = None
        self._build()

    # ---------- графика один раз ----------
    def _build(self):
        p = self.p
        # фон: жёлтый + мягкая виньетка; полосы считаем на лету
        yy, xx = torch.meshgrid(torch.arange(H, device=DEV, dtype=torch.float32), torch.arange(W, device=DEV, dtype=torch.float32), indexing="ij")
        self.diag = xx + yy
        r = torch.sqrt(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H * 0.45) / (H * 0.7)) ** 2)
        self.vign = (1 - 0.22 * torch.clamp(r - 0.35, 0, 1)).half()[..., None]
        del xx, yy, r
        disc = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
        dd = ImageDraw.Draw(disc)
        k = 3
        big = Image.new("RGBA", (500 * k, 500 * k), (0, 0, 0, 0))
        bd = ImageDraw.Draw(big)
        bd.ellipse((0, 0, 500 * k - 1, 500 * k - 1), fill=BLK)
        bd.ellipse((16 * k, 16 * k, (500 - 16) * k, (500 - 16) * k), fill=WHT)
        bd.ellipse((34 * k, 34 * k, (500 - 34) * k, (500 - 34) * k), outline=(235, 235, 235), width=4 * k)
        disc = big.resize((500, 500), Image.LANCZOS)
        del dd
        self.L_disc = T(with_shadow(disc, 30, (0, 22), 0.3))
        self.L_icon = T(icon(p["icon"], 310))
        self.L_icon_s = T(icon(p["icon"], 62))
        self.L_head = T(text_img("КУРС ПО ИИ  ·  ПРОФЕССИИ", font("display-bold", 40), fill=BLK))
        pill_t = text_img("ИИ ДЛЯ", font("display-heavy", 66), fill=WHT)
        pill = rrect(pill_t.width + 56, 112, 56, RED)
        paste_c(pill, pill_t, pill.width / 2, pill.height / 2 + 2)
        self.L_pill = T(with_shadow(pill, 14, (0, 8), 0.25))
        word = p["gen"].upper()
        f = fit_font(word, "display-heavy", 210, 790)
        self.letters = []
        x = 540 - f.getlength(word) / 2
        for i, ch in enumerate(word):
            im = text_img(ch, f, fill=BLK)
            cx = x + f.getlength(word[:i]) + f.getlength(ch) / 2
            self.letters.append((T(im), cx))
        sit = text_img(p["sit"], font("display-medium", 54), fill=BLK, spacing=12)
        card = rrect(max(560, sit.width + 90), sit.height + 60, 40, WHT)
        paste_c(card, sit, card.width / 2, card.height / 2)
        self.L_sit = T(with_shadow(card, 18, (0, 10), 0.22))
        # нижняя плашка на Егоре
        lt = text_img(f"Курс по ИИ для {p['pl']}", font("display-bold", 46), fill=BLK)
        bar = rrect(lt.width + 200, 120, 60, WHT)
        cdisc = rrect(92, 92, 46, YEL)
        paste_c(bar, cdisc, 70, 60)
        paste_c(bar, icon(p["icon"], 64), 70, 60)
        paste_c(bar, lt, 130 + lt.width / 2, 62)
        self.L_lower = T(with_shadow(bar, 18, (0, 10), 0.3))
        # плашка над телефоном
        ct = text_img(f"ИИ для {p['gen']}", font("display-bold", 50), fill=BLK)
        chip = rrect(ct.width + 210, 104, 52, WHT)
        paste_c(chip, rrect(84, 84, 42, YEL), 62, 52)
        paste_c(chip, icon(p["icon"], 58), 62, 52)
        paste_c(chip, ct, 124 + ct.width / 2, 54)
        self.chip_w = chip.width
        self.L_chip = T(with_shadow(chip, 16, (0, 8), 0.35))
        self.L_check = T(check_mark(74))
        # печать концовки
        st = text_img("ОСВОЕНО", font("display-heavy", 92), fill=RED)
        stamp = rrect(st.width + 70, st.height + 20, 26, (0, 0, 0, 0), outline=RED, ow=10)
        paste_c(stamp, st, stamp.width / 2, stamp.height / 2)
        self.L_stamp = T(stamp)
        self.src0 = first_src_frame()

    # ---------- карточка ----------
    def card(self, t: float, sit: bool = True) -> torch.Tensor:
        fr = solid(YEL)
        m = (torch.remainder(self.diag + t * 70, 150) < 75).half()[..., None]
        fr = fr * (1 - 0.045 * m)
        fr = fr * self.vign
        hk = e_out(seg(t, 0.15, 0.5))
        blit(fr, self.L_head, 540, 330 - 30 * (1 - hk), a=hk)
        breathe = 1 + 0.012 * math.sin(t * 3.2)
        blit(fr, self.L_disc, 540, 690, s=(0.2 + 0.8 * e_back(seg(t, 0.0, 0.42))) * breathe, a=seg(t, 0, 0.08))
        spin = -160 * (1 - e_out(seg(t, 0.04, 0.8), 4)) if self.p["icon"] == "wheel" else -25 * (1 - e_back(seg(t, 0.05, 0.6)))
        blit(fr, self.L_icon, 540, 690, s=e_back(seg(t, 0.05, 0.5)) * breathe, rot=spin, a=seg(t, 0.05, 0.12))
        blit(fr, self.L_pill, 540, 1045, s=e_back(seg(t, 0.32, 0.58), 2.4), a=seg(t, 0.32, 0.38))
        for i, (L, cx) in enumerate(self.letters):
            t0 = 0.46 + 0.045 * i
            k = seg(t, t0, t0 + 0.3)
            if k <= 0:
                continue
            blit(fr, L, cx, 1180 - 110 * (1 - e_back(k, 2.2)), s=1 + 0.35 * (1 - e_out(k)), a=seg(t, t0, t0 + 0.07))
        if sit:
            k = seg(t, 1.12, 1.5)
            blit(fr, self.L_sit, 540, 1400 + 90 * (1 - e_back(k, 1.4)), a=e_out(k))
        return fr

    # ---------- API основы ----------
    def plan_kw(self):
        return dict(scale=0.86, top=330)

    def pre_s(self, P):
        return self.PRE

    def pre_frames(self, P):
        n = int(round(self.PRE * FPS))
        t_exit = self.PRE - 0.42
        for f in range(n):
            t = f / FPS
            if t < t_exit:
                yield self.card(t)
                continue
            # выезд карточки вверх с размытием в движении → Егор (кадр 0 исходника)
            L = self.card(t)
            L4 = torch.cat([L.permute(2, 0, 1), torch.ones(1, H, W, device=DEV, dtype=torch.half)], 0)
            y0 = -(H + 60) * e_in(seg(t, t_exit, self.PRE - 1 / FPS), 2.4)
            y1 = -(H + 60) * e_in(seg(t + 1 / FPS, t_exit, self.PRE - 1 / FPS), 2.4)
            yield blit_mb(self.src0.clone(), L4, (540, 960 + y0), (540, 960 + y1), n=8)

    def overlay(self, t, fr, P):
        # нижняя плашка на Егоре (после плашки «ЕГОР СВИРСКИЙ», до «Погнали»)
        if 2.9 <= t < 10.45:
            kin, kout = e_out(seg(t, 2.9, 3.3)), e_in(seg(t, 10.05, 10.4))
            x = -500 + 1040 * kin + 1100 * kout
            blit(fr, self.L_lower, x, 1335, a=1.0)
        top, sc = FrameTrack.phone(t, P)
        a = chip_alpha(t, P, top)
        if a > 0:
            cy = top - 72
            blit(fr, self.L_chip, 540, cy, a=a)
            if t >= P.t_full - 0.05:
                k = seg(t, P.t_full - 0.05, P.t_full + 0.25)
                blit(fr, self.L_check, 540 + self.chip_w / 2 - 2, cy - 36, s=e_back(k, 2.6), a=a * seg(t, P.t_full - 0.05, P.t_full))
        if t >= P.t_end - 2.5 / FPS:
            self.last = fr.clone()
        return fr

    def post_s(self, P):
        return self.POST

    def post_frames(self, P):
        last = self.last if self.last is not None else solid(BLK)
        n = int(round(self.POST * FPS))
        for f in range(n):
            t = f / FPS
            L = self.card(1.6 + t, sit=False)
            if t < 0.3:
                L4 = torch.cat([L.permute(2, 0, 1), torch.ones(1, H, W, device=DEV, dtype=torch.half)], 0)
                y0 = -(H + 60) * (1 - e_out(seg(t, 0, 0.3), 3))
                y1 = -(H + 60) * (1 - e_out(seg(t + 1 / FPS, 0, 0.3), 3))
                yield blit_mb(last.clone(), L4, (540, 960 + y0), (540, 960 + y1), n=8)
                continue
            k = seg(t, 0.42, 0.62)
            blit(L, self.L_stamp, 540, 1420, s=1 + 1.3 * (1 - e_out(k, 3)), rot=-9, a=e_out(seg(t, 0.42, 0.5)))
            yield L

    def extra_sfx(self, P):
        end = P.off + P.t_end
        ev = [(0.0, snd("whoosh", 1)), (0.06, snd(self.p["sfx"], 2, 0.9)), (0.34, snd("pop", 3))]
        ev += [(0.46 + 0.045 * i, snd("tick", 10 + i, 0.8)) for i in range(len(self.letters))]
        ev += [(0.46 + 0.045 * len(self.letters) + 0.1, snd("boom", 4, 0.45)), (1.12, snd("whoosh", 5, 0.6)),
               (self.PRE - 0.42, snd("whoosh", 6)),
               (P.off + 2.9, snd("whoosh", 7, 0.5)), (P.off + P.t_full, snd("pop", 8)),
               (end, snd("whoosh", 9)), (end + 0.42, snd("stamp", 11)), (end + 0.44, snd("boom", 12, 0.35))]
        return ev
