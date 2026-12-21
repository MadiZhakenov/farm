"""Яндекс «ES YA», концепция 6 «Спидран-рекорд» — пародия на оверлей спидраннера (общий вид, не копия программы).

- HUD-панель: категория «КУРС ПО ИИ · ЛЮБОЙ %», «ПОПЫТКА 1», сплиты 2×2 и большой таймер. Цифры таймера отрисованы один
  раз глифами одной ширины (YS Display Heavy) и собираются на кадр на видеокарте; PIL на кадр не вызывается.
- 0–9 с HUD ждёт старта (0:00.00 серым), 9–10 — отсчёт «-0:01.00 → 0:00», на «Погнали!» (10.0 по голосу: тишина 9.7–10.0)
  зелёная вспышка, таймер бежит; дроп трека ровно на старте.
- Сплиты по настоящим таймингам основы: ya.ru (14.6 — главная открыта, телефон ещё на весь экран), вопрос (P.t_find),
  «Найти» (P.t_find + 0.95), ответ (P.t_full). Клетка вспыхивает зелёным («золотой сплит»), время зелёным, следующая обведена.
- P.t_out — таймер стоп (золотой), золотая вспышка + бум + фанфара, лента «НОВЫЙ РЕКОРД» с бликом и искрами.
- После основы 1.6 с: карточка «КУРС ПО ИИ» / время 0:xx.x (досчитывает) / «ya.ru» на размытом Егоре.
Где HUD: телефон на весь экран (масштаб 0.86, верх 340) → полоса y 200–328 над телефоном; в кадре Егор → на груди
(y 652–780, ниже подбородка), лицо не закрываем; HUD переезжает вместе с телефоном (с размытием в движении).
Переменные (a["variant"], 0 — базовый набор; иначе случайно от номера): категория, стиль HUD и цвета, подписи сплитов,
надпись рекорда, трек (дроп на старт), вопрос/ответ.
"""
from __future__ import annotations

import math
import os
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
W, H, FPS, SR = C.W, C.H, C.FPS, C.SR
DEV = torch.device(os.environ.get("ES_YA_DEV", "cuda"))
DT = torch.half if DEV.type == "cuda" else torch.float32
FONTS = ROOT / "fonts/ys_yandex"
MUSIC_DIR = ROOT / "downloads/yt_music_fix_1119/noCID"
CACHE = ROOT / "output/_work/es_ya/cache/speedrun"
RED, YELLOW, WHITE, BLACK, GREY = (252, 63, 29), (255, 204, 0), (255, 255, 255), (0, 0, 0), (142, 142, 147)
GREEN = (46, 214, 104)
GOLD_FLASH = (255, 228, 120)

T_CD, T_GO, T_YA = 9.0, 10.0, 14.6       # отсчёт, «Погнали!», ya.ru открыт
PHONE_SCALE, PHONE_TOP = 0.86, 340
HX, HW, HH, M = 140, 800, 128, 18         # панель x 140–940, 800×128; M — поля холста под тень
Y_TOP, Y_CHEST = 200, 652                 # верх панели: над телефоном / на груди Егора
BANNER_CY = 905
POST_S = 1.6

# ---------- переменные ----------
CATEGORIES = ["КУРС ПО ИИ · ЛЮБОЙ %", "КУРС ПО ИИ · 100 %", "КУРС ПО ИИ · С НУЛЯ", "КУРС ПО ИИ · ОДНОЙ РУКОЙ",
              "КУРС ПО ИИ · БЕЗ ПОДГОТОВКИ", "ИИ С НУЛЯ · ЛЮБОЙ %"]
SPLITS = [("ya.ru", "Вопрос", "Найти", "Ответ"), ("ya.ru", "Пишем", "Найти", "Готово"),
          ("Открыть", "Спросить", "Найти", "Ответ ИИ"), ("ya.ru", "Запрос", "Жмём", "Ответ")]
RECORDS = ["НОВЫЙ РЕКОРД", "ЛИЧНЫЙ РЕКОРД", "РЕКОРД КУРСА", "С ПЕРВОЙ ПОПЫТКИ"]
STYLES = [  # панель, шапка, цвета текста, бегущий таймер, рамка
    dict(name="dark", panel=(10, 10, 12), panel_a=0.76, head=None, title=YELLOW, attempt=GREY, run=WHITE,
         border=(255, 255, 255), border_a=0.16),
    dict(name="red", panel=(14, 12, 12), panel_a=0.8, head=RED, title=WHITE, attempt=(255, 214, 204), run=GREEN,
         border=RED, border_a=0.9),
    dict(name="yellow", panel=(12, 12, 12), panel_a=0.8, head=YELLOW, title=BLACK, attempt=(90, 72, 0), run=WHITE,
         border=YELLOW, border_a=0.9),
    dict(name="line", panel=(28, 27, 31), panel_a=0.86, head=None, title=WHITE, attempt=GREY, run=GREEN,
         border=YELLOW, border_a=0.95),
]
MUSIC = [("phonk_633169", 12.0), ("house_614889", 16.0), ("hiphop_525029", 10.55), ("drill_438398", 13.72),
         ("house_538759", 31.35)]  # (трек, секунда дропа) — дроп ставим на «Погнали!»


# ---------- рисование ----------
def _font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"4_{kind}.woff2"), size)


def _shadowed(txt: Image.Image, r: float = 4, off=(0, 2), k: float = 0.6) -> Image.Image:
    """Мягкая тень под текстом (белый текст без обводки)."""
    a = txt.getchannel("A").filter(ImageFilter.GaussianBlur(r)).point(lambda p: int(p * k))
    out = Image.new("RGBA", txt.size, (0, 0, 0, 0))
    out.paste(Image.new("RGBA", txt.size, (0, 0, 0, 255)), off, a)
    out.alpha_composite(txt)
    return out


def _t(img: Image.Image) -> torch.Tensor:
    """PIL RGBA → тензор (h, w, 4) с премультипликацией: rgb 0..255 × a, a 0..1."""
    x = torch.from_numpy(np.asarray(img.convert("RGBA"), dtype=np.float32)).to(DEV)
    a = x[..., 3:4] / 255
    return torch.cat([x[..., :3] * a, a], -1).to(DT)


def _m(img: Image.Image) -> torch.Tensor:
    """PIL L → маска (h, w) 0..1."""
    return (torch.from_numpy(np.asarray(img.convert("L"), dtype=np.float32)).to(DEV) / 255).to(DT)


_COL: dict = {}


def _c(rgb) -> torch.Tensor:
    if rgb not in _COL:
        _COL[rgb] = torch.tensor(rgb, device=DEV, dtype=DT)
    return _COL[rgb]


def _clip(dst, h, w, y, x):
    y0, y1, x0, x1 = max(0, y), min(dst.shape[0], y + h), max(0, x), min(dst.shape[1], x + w)
    return (y0, y1, x0, x1) if y0 < y1 and x0 < x1 else None


def over(dst: torch.Tensor, src: torch.Tensor, y: int, x: int, k: float = 1.0):
    """Премультипл. RGBA src поверх dst (RGBA-холст или RGB-кадр), на месте."""
    c = _clip(dst, src.shape[0], src.shape[1], int(y), int(x))
    if not c or k <= 0:
        return
    y0, y1, x0, x1 = c
    s = src[y0 - int(y):y1 - int(y), x0 - int(x):x1 - int(x)]
    if k != 1:
        s = s * k
    d = dst[y0:y1, x0:x1]
    d.mul_(1 - s[..., 3:4]).add_(s if dst.shape[2] == 4 else s[..., :3])


def over_mask(dst: torch.Tensor, m: torch.Tensor, rgb, y: int, x: int, k: float = 1.0):
    """Маска m (h, w) цветом rgb поверх dst, на месте."""
    c = _clip(dst, m.shape[0], m.shape[1], int(y), int(x))
    if not c or k <= 0:
        return
    y0, y1, x0, x1 = c
    mm = m[y0 - int(y):y1 - int(y), x0 - int(x):x1 - int(x), None] * k
    d = dst[y0:y1, x0:x1]
    if dst.shape[2] == 4:
        d[..., :3].mul_(1 - mm).add_(_c(rgb) * mm)
        d[..., 3:].mul_(1 - mm).add_(mm)
    else:
        d.mul_(1 - mm).add_(_c(rgb) * mm)


def scaled(x: torch.Tensor, s: float) -> torch.Tensor:
    h, w = max(1, int(round(x.shape[0] * s))), max(1, int(round(x.shape[1] * s)))
    return F.interpolate(x.permute(2, 0, 1)[None].float(), size=(h, w), mode="bilinear",
                         align_corners=False)[0].permute(1, 2, 0).to(DT)


def ease_out_back(k: float) -> float:
    k = min(1.0, max(0.0, k))
    c = 1.9
    return 1 + (c + 1) * (k - 1) ** 3 + c * (k - 1) ** 2


def fmt_split(v: float) -> str:
    v = max(0.0, v)
    d = int(v * 10 + 1e-6)
    return f"{d // 600}:{(d // 10) % 60:02d}.{d % 10}"


def fmt_timer(v: float) -> tuple[str, str]:
    neg, v = v < 0, abs(v)
    cs = int(v * 100 + 1e-6)
    return ("-" if neg else "") + f"{cs // 6000}:{(cs // 100) % 60:02d}", f".{cs % 100:02d}"


class Atlas:
    """Глифы цифр одной ширины (табличные) — маски на видеокарте, строка собирается срезами."""

    def __init__(self, font: ImageFont.FreeTypeFont, pad: int = 10, blur: float = 5):
        asc, desc = font.getmetrics()
        self.pad, self.h, self.base = pad, asc + desc + 2 * pad, asc + pad
        dw = max(font.getlength(c) for c in "0123456789")
        self.g = {}
        for c in "0123456789:.-":
            adv = dw if c.isdigit() else font.getlength(c) + (6 if c == ":" else 2)
            w = int(math.ceil(adv)) + 2 * pad
            im = Image.new("L", (w, self.h), 0)
            ImageDraw.Draw(im).text((w / 2, self.base), c, font=font, fill=255, anchor="ms")
            self.g[c] = (adv, _m(im), _m(im.filter(ImageFilter.GaussianBlur(blur))))

    def width(self, s: str) -> float:
        return sum(self.g[c][0] for c in s)

    def mask(self, s: str):
        """(альфа, тень) строки; начало пера — x = pad, линия шрифта — y = base."""
        a = torch.zeros(self.h, int(math.ceil(self.width(s))) + 2 * self.pad + 2, device=DEV, dtype=DT)
        sh = torch.zeros_like(a)
        x = 0.0
        for c in s:
            adv, ga, gs = self.g[c]
            xi, w = int(round(x)), ga.shape[1]
            a[:, xi:xi + w] = torch.maximum(a[:, xi:xi + w], ga)
            sh[:, xi:xi + w] = torch.maximum(sh[:, xi:xi + w], gs)
            x += adv
        return a, sh

    def draw(self, dst, s: str, rgb, x_left: float, y_base: float, k: float = 1.0, shadow: float = 0.6):
        a, sh = self.mask(s)
        x, y = int(round(x_left - self.pad)), int(round(y_base - self.base))
        if shadow > 0:
            over_mask(dst, sh, BLACK, y + 3, x, k * shadow)
        over_mask(dst, a, rgb, y, x, k)


def _blur_frame(img: torch.Tensor, k: int = 5) -> torch.Tensor:
    x = img.permute(2, 0, 1)[None].float()
    s = F.interpolate(x, size=(H // 8, W // 8), mode="area")
    for _ in range(3):
        s = F.avg_pool2d(F.pad(s, (k, k, k, k), mode="replicate"), 2 * k + 1, stride=1)
    return F.interpolate(s, size=(H, W), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).to(DT)


# ---------- звук ----------
def _tone(freqs, dur: float, decay: float, amp: float, attack: float = 0.004) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
    env = np.exp(-t * decay) * np.clip(t / attack, 0, 1)
    x = (x * env * amp).astype(np.float32)
    return np.stack([x, x], 1)


def _chime() -> np.ndarray:           # «золотой сплит»: два коротких тона вверх
    a, b = _tone([1568, 3136], 0.22, 18, 0.22), _tone([2093, 4186], 0.3, 14, 0.24)
    out = np.zeros((int(0.38 * SR), 2), np.float32)
    out[:len(a)] += a
    out[int(0.07 * SR):int(0.07 * SR) + len(b)] += b
    return out


def _fanfare() -> np.ndarray:         # рекорд: арпеджио до-мажор
    out = np.zeros((int(1.4 * SR), 2), np.float32)
    for i, f in enumerate([523.25, 659.25, 783.99, 1046.5]):
        x = _tone([f, f * 2, f * 3], 0.9 if i == 3 else 0.35, 4 if i == 3 else 9, 0.2)
        j = int(i * 0.075 * SR)
        out[j:j + len(x)] += x
    return out


# ---------- концепция ----------
class Hooks:
    def __init__(self, a: dict):
        self.a = a
        v = int(a.get("variant", os.environ.get("ES_YA_VARIANT", 0)))
        rng = np.random.default_rng(v)
        pick = (lambda lst: lst[0]) if v == 0 else (lambda lst: lst[int(rng.integers(len(lst)))])
        self.v = v
        self.category = pick(CATEGORIES)
        self.style = pick(STYLES)
        self.labels = pick(SPLITS)
        self.record = pick(RECORDS)
        track, drop = pick(MUSIC)
        self.music = self._music(track, drop)
        self.music_db = -20
        self.ready = False
        self.last = None

    # --- музыка: трек с такого места, чтобы дроп пришёлся на «Погнали!» ---
    @staticmethod
    def _music(track: str, drop: float) -> Path:
        off = max(0.0, drop - T_GO)
        out = CACHE / f"{track}_{off:.2f}.wav"
        if not out.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.stem + f"_{os.getpid()}.wav")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{off:.3f}", "-t", "75", "-i", str(MUSIC_DIR / f"{track}.mp3"),
                            "-ac", "2", "-ar", str(SR), str(tmp)], check=True)
            os.replace(tmp, out)
        return out

    # --- API основы ---
    def plan_kw(self):
        return dict(scale=PHONE_SCALE, top=PHONE_TOP)

    def post_s(self, P):
        return POST_S

    def extra_sfx(self, P):
        self._setup(P)
        o = P.off
        ev = [(o + T_CD, _tone([1760], 0.05, 60, 0.12)), (o + T_CD + 0.5, _tone([1760], 0.05, 60, 0.12)),
              (o + T_GO, _tone([1320, 2640], 0.25, 12, 0.3)), (o + T_GO, "click")]
        for i, ts in enumerate(self.ts):
            ev.append((o + ts, _chime() * (0.6 if i == 3 else 1.0)))   # на ответе у основы свой «динь»
        ev += [(o + P.t_out - 1.5, "riser"), (o + P.t_out, "boom"), (o + P.t_out + 0.04, _fanfare()),
               (o + P.t_end, "whoosh"), (o + P.t_end + 0.05, "pop")]
        for k in range(9):
            ev.append((o + P.t_end + 0.18 + k * 0.05, _tone([2600], 0.03, 120, 0.1)))
        ev.append((o + P.t_end + 0.64, "ding"))
        return ev

    # --- подготовка графики (один раз) ---
    def _setup(self, P):
        if self.ready:
            return
        self.ready = True
        st = self.style
        self.ts = [T_YA, P.t_find, P.t_find + 0.95, P.t_full]
        self.final = P.t_out - T_GO
        print(f"[speedrun] v={self.v} style={st['name']} cat={self.category!r} rec={self.record!r} music={self.music.name} "
              f"t_type={P.t_type:.2f} t_find={P.t_find:.2f} t_ans={P.t_ans:.2f} t_full={P.t_full:.2f} t_out={P.t_out:.2f} "
              f"t_end={P.t_end:.2f} final={self.final:.2f}", flush=True)
        CW, CH = HW + 2 * M, HH + 2 * M
        # панель
        pm = Image.new("L", (CW, CH), 0)
        ImageDraw.Draw(pm).rounded_rectangle((M, M, M + HW - 1, M + HH - 1), 22, fill=255)
        base = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
        shadow = pm.filter(ImageFilter.GaussianBlur(10)).point(lambda p: int(p * 0.55))
        base.paste(Image.new("RGBA", (CW, CH), (0, 0, 0, 255)), (0, 6), shadow)
        body = Image.new("RGBA", (CW, CH), st["panel"] + (int(255 * st["panel_a"]),))
        layer = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
        layer.paste(body, (0, 0), pm)
        if st["head"]:
            hm = Image.new("L", (CW, CH), 0)
            hm.paste(pm.crop((0, 0, CW, M + 40)), (0, 0))
            layer.paste(Image.new("RGBA", (CW, CH), st["head"] + (255,)), (0, 0), hm)
        d = ImageDraw.Draw(layer)
        if not st["head"]:
            d.line((M + 16, M + 40, M + HW - 16, M + 40), fill=(255, 255, 255, 28), width=2)
        if st["border_a"] > 0:
            d.rounded_rectangle((M, M, M + HW - 1, M + HH - 1), 22, outline=st["border"] + (int(255 * st["border_a"]),), width=2)
        base.alpha_composite(layer)
        txt = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
        d = ImageDraw.Draw(txt)
        f_title = _font("text-bold", 27)
        while f_title.getlength(self.category) > 560 and f_title.size > 20:
            f_title = _font("text-bold", f_title.size - 1)
        d.text((M + 20, M + 21), self.category, font=f_title, fill=st["title"], anchor="lm")
        d.text((M + HW - 18, M + 21), "ПОПЫТКА 1", font=_font("text-medium", 20), fill=st["attempt"], anchor="rm")
        base.alpha_composite(_shadowed(txt, 3, (0, 2), 0.5) if st["title"] != BLACK else txt)
        self.hud_base = _t(base)
        self.panel_mask = _m(pm)
        ring = Image.new("L", (CW, CH), 0)
        ImageDraw.Draw(ring).rounded_rectangle((M, M, M + HW - 1, M + HH - 1), 22, outline=255, width=4)
        self.panel_ring = _m(ring)
        # клетки сплитов: ожидание / пройден; подложка и обводка следующей
        cw, ch, cm = 230, 34, 8
        f_lab, f_time = _font("text-medium", 23), _font("text-bold", 23)
        self.cells = []
        for i, lab in enumerate(self.labels):
            x0, y0 = M + 12 + (i % 2) * 238, M + 50 + (i // 2) * 38
            f_lab = _font("text-medium", 23)
            while f_lab.getlength(lab) + f_time.getlength("0:00.0") + 37 + 18 > cw and f_lab.size > 17:
                f_lab = _font("text-medium", f_lab.size - 1)
            cy = cm + ch // 2
            pend = Image.new("RGBA", (cw + 2 * cm, ch + 2 * cm), (0, 0, 0, 0))
            d = ImageDraw.Draw(pend)
            d.rounded_rectangle((cm, cm, cm + cw - 1, cm + ch - 1), 10, fill=(255, 255, 255, 20))
            d.ellipse((cm + 9, cy - 9, cm + 27, cy + 9), outline=GREY + (255,), width=2)
            d.text((cm + 37, cy), lab, font=f_lab, fill=GREY + (255,), anchor="lm")
            d.text((cm + cw - 10, cy), "—", font=f_time, fill=GREY + (255,), anchor="rm")
            done = Image.new("RGBA", pend.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(done)
            d.text((cm + 37, cy), lab, font=f_lab, fill=WHITE + (255,), anchor="lm")
            d.text((cm + cw - 10, cy), fmt_split(self.ts[i] - T_GO), font=f_time, fill=GREEN + (255,), anchor="rm")
            done = _shadowed(done, 2.5, (0, 2), 0.55)
            d = ImageDraw.Draw(done)
            d.ellipse((cm + 8, cy - 10, cm + 28, cy + 10), fill=GREEN + (255,))
            d.line((cm + 12.5, cy + 0.5, cm + 16.5, cy + 4.5, cm + 23.5, cy - 4), fill=WHITE + (255,), width=3, joint="curve")
            bgm = Image.new("L", pend.size, 0)
            ImageDraw.Draw(bgm).rounded_rectangle((cm, cm, cm + cw - 1, cm + ch - 1), 10, fill=255)
            rgm = Image.new("L", pend.size, 0)
            ImageDraw.Draw(rgm).rounded_rectangle((cm, cm, cm + cw - 1, cm + ch - 1), 10, outline=255, width=2)
            self.cells.append(dict(x=x0 - cm, y=y0 - cm, pend=_t(pend), done=_t(done), bg=_m(bgm), ring=_m(rgm)))
        # таймер
        self.big = Atlas(_font("display-heavy", 86))
        self.small = Atlas(_font("display-heavy", 50), blur=4)
        self.timer_r, self.timer_base = M + HW - 18, M + 113
        # лента «НОВЫЙ РЕКОРД», свечение, искры
        self.ribbon, self.ribbon_a = self._ribbon(self.record, 760, 84)
        self.ribbon_sm, _ = self._ribbon(self.record, 600, 60)
        glow = Image.new("L", (1080, 520), 0)
        ImageDraw.Draw(glow).ellipse((90, 130, 990, 390), fill=255)
        glow = glow.filter(ImageFilter.GaussianBlur(70))
        gi = Image.new("RGBA", glow.size, YELLOW + (255,))
        gi.putalpha(glow.point(lambda p: int(p * 0.6)))
        self.glow = _t(gi)
        sp = Image.new("L", (72, 72), 0)
        d = ImageDraw.Draw(sp)
        d.polygon([(36, 0), (41, 31), (72, 36), (41, 41), (36, 72), (31, 41), (0, 36), (31, 31)], fill=255)
        spi = Image.new("RGBA", sp.size, (255, 236, 160, 255))
        glow_sp = np.asarray(sp.filter(ImageFilter.GaussianBlur(5)), dtype=np.int32) * 2
        spi.putalpha(Image.fromarray(np.maximum(np.asarray(sp, dtype=np.int32), glow_sp).clip(0, 255).astype(np.uint8)))
        self.spark = _t(spi)
        # карточка после основы
        f = _font("display-heavy", 92)
        title = Image.new("RGBA", (int(f.getlength("КУРС ПО ИИ")) + 40, 140), (0, 0, 0, 0))
        ImageDraw.Draw(title).text((title.width / 2, 70), "КУРС ПО ИИ", font=f, fill=WHITE + (255,), anchor="mm")
        self.card_title = _t(_shadowed(title, 8, (0, 5), 0.7))
        fp = _font("display-bold", 66)
        pw = int(fp.getlength("ya.ru")) + 110
        pill = Image.new("RGBA", (pw + 40, 150), (0, 0, 0, 0))
        pm2 = Image.new("L", pill.size, 0)
        ImageDraw.Draw(pm2).rounded_rectangle((20, 20, 20 + pw, 130), 55, fill=255)
        pill.paste(Image.new("RGBA", pill.size, (0, 0, 0, 255)), (0, 8), pm2.filter(ImageFilter.GaussianBlur(10)).point(lambda p: int(p * 0.5)))
        body = Image.new("RGBA", pill.size, RED + (255,))
        tmp = Image.new("RGBA", pill.size, (0, 0, 0, 0))
        tmp.paste(body, (0, 0), pm2)
        pill.alpha_composite(tmp)
        ImageDraw.Draw(pill).text((20 + pw / 2, 75), "ya.ru", font=fp, fill=WHITE + (255,), anchor="mm")
        self.card_pill = _t(pill)
        self.card_atlas = Atlas(_font("display-heavy", 200), pad=16, blur=9)
        self._check_zones()

    def _ribbon(self, text: str, max_w: int, size: int):
        f = _font("display-heavy", size)
        while f.getlength(text) > max_w - 170 and f.size > 40:
            f = _font("display-heavy", f.size - 2)
        tw = int(f.getlength(text))
        rh = int(f.size * 1.32)
        rw = tw + 150
        pad = 30
        img = Image.new("RGBA", (rw + 2 * pad, rh + 2 * pad), (0, 0, 0, 0))
        rm = Image.new("L", img.size, 0)
        ImageDraw.Draw(rm).rounded_rectangle((pad, pad, pad + rw, pad + rh), 18, fill=255)
        img.paste(Image.new("RGBA", img.size, (0, 0, 0, 255)), (0, 10), rm.filter(ImageFilter.GaussianBlur(12)).point(lambda p: int(p * 0.55)))
        rib = Image.new("RGBA", img.size, (0, 0, 0, 0))
        rib.paste(Image.new("RGBA", img.size, YELLOW + (255,)), (0, 0), rm)
        d = ImageDraw.Draw(rib)
        cy = pad + rh / 2
        d.text((pad + rw / 2, cy), text, font=f, fill=BLACK + (255,), anchor="mm")
        for cx in (pad + 40, pad + rw - 40):   # звёздочки по краям
            r1, r2 = rh * 0.22, rh * 0.09
            pts = [(cx + (r1 if j % 2 == 0 else r2) * math.sin(j * math.pi / 5), cy - (r1 if j % 2 == 0 else r2) * math.cos(j * math.pi / 5))
                   for j in range(10)]
            d.polygon(pts, fill=BLACK + (255,))
        img.alpha_composite(rib)
        img = img.rotate(2.5, resample=Image.BICUBIC, expand=True)
        rm = rm.rotate(2.5, resample=Image.BICUBIC, expand=True)
        return _t(img), _m(rm)

    def _check_zones(self):
        bad = []
        for y in (Y_TOP, Y_CHEST):
            bad += check_box(W, H, (HX, y, HX + HW, y + HH))
        rh, rw = self.ribbon.shape[:2]
        bad += check_box(W, H, (540 - rw // 2 + 30, BANNER_CY - rh // 2 + 30, 540 + rw // 2 - 30, BANNER_CY + rh // 2 - 30))
        cw = self.card_atlas.width(fmt_split(self.final))
        bad += check_box(W, H, (int(540 - cw / 2), 760, int(540 + cw / 2), 1180))
        if bad:
            print("[speedrun] безопасная зона:", bad, flush=True)

    # --- HUD ---
    def _hud_y(self, t: float, P) -> float:
        y = Y_CHEST
        for t0, d, a, b in ((11.75, 0.35, Y_CHEST, Y_TOP), (14.88, 0.32, Y_TOP, Y_CHEST),
                            (20.6, max(0.1, P.t_type - 20.6), Y_CHEST, Y_TOP), (P.t_out, 0.35, Y_TOP, Y_CHEST)):
            if t >= t0:
                y = a + (b - a) * C.ease((t - t0) / d)
        return y

    def _hud(self, t: float, P) -> torch.Tensor:
        st = self.style
        hud = self.hud_base.clone()
        if T_GO <= t < T_GO + 0.6:
            over_mask(hud, self.panel_mask, GREEN, 0, 0, 0.5 * math.exp(-(t - T_GO) / 0.14))
        if t >= P.t_out:
            over_mask(hud, self.panel_mask, GOLD_FLASH, 0, 0, 0.65 * math.exp(-(t - P.t_out) / 0.16))
            over_mask(hud, self.panel_ring, YELLOW, 0, 0, 1.0)
        nxt = next((i for i, ts in enumerate(self.ts) if t < ts), None)
        for i, c in enumerate(self.cells):
            ts = self.ts[i]
            if t >= ts:
                k = t - ts
                over_mask(hud, c["bg"], GREEN, c["y"], c["x"], 0.24 + 0.66 * math.exp(-k / 0.22))
                if k < 0.3:
                    s = 1 + 0.32 * (1 - ease_out_back(k / 0.3))
                    lay = scaled(c["done"], s)
                    over(hud, lay, c["y"] + (c["done"].shape[0] - lay.shape[0]) // 2, c["x"] + (c["done"].shape[1] - lay.shape[1]) // 2)
                else:
                    over(hud, c["done"], c["y"], c["x"])
            else:
                over(hud, c["pend"], c["y"], c["x"])
                if i == nxt and T_GO <= t < P.t_out:
                    over_mask(hud, c["ring"], st["border"] if st["border_a"] > 0.5 else YELLOW, c["y"], c["x"],
                              0.55 + 0.4 * math.sin(2 * math.pi * 1.6 * (t - T_GO)))
        # таймер
        if t < T_CD:
            v, col = 0.0, GREY
        elif t < T_GO:
            v, col = t - T_GO, GREY
        elif t < P.t_out:
            v, col = t - T_GO, st["run"]
            last = max((ts for ts in self.ts if ts <= t), default=None)
            if last is not None and t - last < 0.35 and col == WHITE:
                col = GREEN
            if t - T_GO < 0.2:
                col = GREEN
        else:
            v, col = self.final, YELLOW
        s1, s2 = fmt_timer(v)
        wtot = self.big.width(s1) + self.small.width(s2)
        x0 = self.timer_r - wtot
        self.big.draw(hud, s1, col, x0, self.timer_base)
        self.small.draw(hud, s2, col, x0 + self.big.width(s1), self.timer_base)
        return hud

    def _put_hud(self, fr: torch.Tensor, t: float, P):
        k_in = C.ease(t / 0.22)
        if k_in <= 0:
            return
        hud = self._hud(t, P)
        y = self._hud_y(t, P) + 26 * (1 - k_in)
        vy = self._hud_y(t + 1 / FPS, P) - self._hud_y(t, P)
        if abs(vy) > 8:     # размытие в движении, как у телефона
            n = min(10, int(abs(vy) / 6) + 2)
            offs = [vy * (j / (n - 1) - 0.5) for j in range(n)]
            lo = int(math.floor(min(offs)))
            acc = torch.zeros(hud.shape[0] + int(math.ceil(abs(vy))) + 2, hud.shape[1], 4, device=DEV, dtype=DT)
            for o in offs:
                oy = int(round(o)) - lo
                acc[oy:oy + hud.shape[0]] += hud / n
            over(fr, acc, round(y - M + lo), HX - M, k_in)
        else:
            over(fr, hud, round(y - M), HX - M, k_in)

    # --- кадр основы ---
    def overlay(self, t: float, fr: torch.Tensor, P) -> torch.Tensor:
        self._setup(P)
        if t >= P.t_end - 1.5 / FPS:
            self.last = fr.clone()          # фон карточки после основы
        if P.t_out <= t < P.t_out + 0.45:   # золотая вспышка
            a = 0.5 * math.exp(-(t - P.t_out) / 0.09)
            fr.mul_(1 - a).add_(_c(GOLD_FLASH) * a)
        tb = t - (P.t_out + 0.1)
        if tb >= 0:
            over(fr, self.glow, BANNER_CY - self.glow.shape[0] // 2, 0, min(1.0, tb / 0.2) * (0.75 + 0.25 * math.sin(tb * 5)))
        self._put_hud(fr, t, P)
        if tb >= 0:
            self._banner(fr, tb, 540, BANNER_CY, self.ribbon, self.ribbon_a, True)
        return fr

    def _banner(self, fr, tb: float, cx: int, cy: int, rib, rib_a, sparks: bool):
        s = 1 + 0.55 * (1 - ease_out_back(tb / 0.26))
        lay = rib if abs(s - 1) < 1e-3 else scaled(rib, s)
        y, x = cy - lay.shape[0] // 2, cx - lay.shape[1] // 2
        over(fr, lay, y, x, min(1.0, tb / 0.07))
        if 0.3 <= tb < 0.95 and rib_a is not None:     # блик по ленте
            h, w = rib_a.shape
            p = -0.25 + 1.5 * (tb - 0.3) / 0.65
            xs = torch.linspace(0, 1, w, device=DEV, dtype=DT)[None]
            ys = torch.linspace(0, 1, h, device=DEV, dtype=DT)[:, None]
            band = (1 - (xs - p + 0.3 * (ys - 0.5)).abs() / 0.06).clamp(0, 1)
            over_mask(fr, band * rib_a, WHITE, y, x, 0.7)
        if sparks:
            for i, (dx, dy) in enumerate(((-410, -78), (400, -66), (-340, 86), (360, 92), (-70, -104), (190, 108))):
                u = ((tb - 0.12 - i * 0.13) % 0.95) / 0.6
                if tb < 0.12 + i * 0.13 or u > 1:
                    continue
                sz = math.sin(math.pi * u) * (0.55 + 0.45 * ((i * 37) % 5) / 4)
                if sz < 0.08:
                    continue
                sp = scaled(self.spark, sz)
                over(fr, sp, cy + dy - sp.shape[0] // 2, cx + dx - sp.shape[1] // 2)

    # --- карточка после основы ---
    def post_frames(self, P):
        self._setup(P)
        src = self.last if self.last is not None else torch.zeros(H, W, 3, device=DEV, dtype=DT)
        bg = _blur_frame(src) * 0.4
        final = fmt_split(self.final)
        n = int(round(POST_S * FPS))
        for f in range(n):
            t = f / FPS
            fr = bg.clone()
            over(fr, self.glow, 905 - self.glow.shape[0] // 2, 0, 0.55 + 0.1 * math.sin(t * 6))
            # лента
            if t >= 0:
                self._banner(fr, t + 0.0, 540, 575, self.ribbon_sm, None, False)
            k = C.ease((t - 0.06) / 0.2)
            over(fr, self.card_title, 718 - self.card_title.shape[0] // 2 + 40 * (1 - k), 540 - self.card_title.shape[1] // 2, k)
            # время досчитывает до финального
            k2 = C.ease((t - 0.12) / 0.18)
            if k2 > 0:
                cnt = C.ease(min(1.0, (t - 0.15) / 0.45)) if t > 0.15 else 0.0
                s = final if cnt >= 1 else fmt_split(self.final * cnt)
                aw = self.card_atlas.width(s)
                self.card_atlas.draw(fr, s, YELLOW, 540 - aw / 2, 958 + 40 * (1 - k2), k2, shadow=0.75)
            k3 = C.ease((t - 0.3) / 0.22)
            over(fr, self.card_pill, 1100 - self.card_pill.shape[0] // 2 + 50 * (1 - k3), 540 - self.card_pill.shape[1] // 2, k3)
            yield fr
        if DEV.type == "cuda":
            torch.cuda.empty_cache()
