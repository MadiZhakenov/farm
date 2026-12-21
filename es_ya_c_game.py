"""Концепция 3 «Туториал видеоигры»: Егор = обучение, ya.ru = первый квест.

Интерфейс игры поверх основы (чистый современный HUD, не копия какой-либо игры):
  0.25–11.75  значок игрока слева сверху («1 · НОВИЧОК»), на «…подготовили курс» — карточка «НОВЫЙ КВЕСТ» + «ПРИНЯТЬ»
              (нажатие на «Погнали!»), с телефоном карточка улетает вверх и становится панелью квеста.
  телефон на весь экран — панель квеста сверху (y 200–326): название, чек-лист «Открыть ya.ru / Задать вопрос /
              Нажать „Найти“» с галочками и полосой опыта; на «Найти» — подсказка туториала (затемнение, пульсирующее
              кольцо, стрелка «Нажми „Найти“»), по нажатию — вспышка и искры; ответ целиком — «КВЕСТ ВЫПОЛНЕН».
  Егор сверху / в финале — компактный трекер слева сверху (мимо лица); на «Поздравляю» — тост
              «ДОСТИЖЕНИЕ ПОЛУЧЕНО / Пользователь ИИ / +100 XP» снизу (мимо лица) с фанфарой.
Переменные ролика: вопрос, название квеста, название достижения, цветовая схема HUD, музыка, текст подсказки.
  Hooks(a, v=…) или поля a["quest"], a["achievement"], a["scheme"], a["v"]; без них — по вопросу/теме; ES_YA_V=номер варианта.
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from core.safe_zones import check_box
from es_ya_core import BEZ, DH, DW, FPS, SR, H, W

ROOT = Path(__file__).resolve().parent
FD = ROOT / "fonts/ys_yandex"
MUS = ROOT / "downloads/yt_music_fix_1119"
DEV = torch.device("cuda")
SS = 2  # графика рисуется в 2× и уменьшается — ровные края

RED, YEL, BLK, WHT = (252, 63, 29), (255, 204, 0), (0, 0, 0), (255, 255, 255)
SCHEMES = {  # acc — главный цвет, acc2 — опыт/награда, on_* — текст на заливке
    "red": dict(panel=(20, 19, 24), pa=0.74, border=RED, ba=0.55, txt=WHT, sub=(160, 160, 170), acc=RED, on_acc=WHT, acc2=YEL,
                on_acc2=BLK, hint=YEL, star=(20, 19, 24), shadow=True),
    "yellow": dict(panel=(18, 18, 20), pa=0.76, border=YEL, ba=0.5, txt=WHT, sub=(160, 160, 170), acc=YEL, on_acc=BLK, acc2=RED,
                   on_acc2=WHT, hint=YEL, star=WHT, shadow=True),
    "mono": dict(panel=(10, 10, 12), pa=0.80, border=WHT, ba=0.32, txt=WHT, sub=(150, 150, 158), acc=WHT, on_acc=BLK, acc2=YEL,
                 on_acc2=BLK, hint=WHT, star=(10, 10, 12), shadow=True),
    "light": dict(panel=(250, 250, 252), pa=0.90, border=WHT, ba=0.0, txt=(12, 12, 14), sub=(112, 112, 120), acc=RED, on_acc=WHT,
                  acc2=RED, on_acc2=WHT, hint=YEL, star=WHT, shadow=False),
}
SCHEME_ORDER = ["red", "yellow", "mono", "light"]
ACHIEVEMENTS = ["Пользователь ИИ", "Мастер вопросов", "Первый ответ ИИ", "Ученик нейросети", "Быстрый поиск"]
HINTS = ["Нажми «Найти»", "Жми «Найти»", "Теперь — «Найти»"]
MUSIC = ["1629_hiphop_magic_628139.mp3", "noCID/funk_503900.mp3", "1629_trap_beat_579040.mp3", "noCID/house_614889.mp3",
         "noCID/hiphop_525029.mp3", "noCID/funk_614901.mp3"]
QUESTS = {
    "Как встретить Новый год вдвоём необычно": "Новый год вдвоём",
    "Как быстро убрать пятно от кофе с футболки": "Спасти футболку",
    "Что приготовить на ужин из курицы и риса за 20 минут": "Ужин за 20 минут",
    "Как научиться играть на гитаре с нуля": "Гитара с нуля",
    "Как вежливо напомнить начальнику про отпуск": "Напомнить про отпуск",
    "Как освободить память на телефоне": "Освободить память",
}
THEME_QUESTS = {
    "Новый год": "Праздник без паники", "Ужин из того, что есть": "Ужин из того, что есть", "Работа и письма": "Письмо без стресса",
    "Дети и учёба": "Домашка без слёз", "Дом и уборка": "Чисто и быстро", "Растения и дача": "Спасти растение",
    "Питомцы": "Понять питомца", "Машина": "Машина в строю", "Путешествия и поездки": "Собраться в дорогу",
    "Спорт и форма": "Первая тренировка", "Общение и отношения": "Найти слова", "Хобби и творчество": "Новое хобби",
    "Телефон и техника": "Телефон в порядке", "Слова и языки": "Объяснить просто", "Планы и привычки": "Неделя по плану",
    "Праздники и поздравления": "Тёплое поздравление", "Стиль и уход": "Идеальный образ", "Наука простыми словами": "Узнать почему",
    "Кино, книги, досуг": "Вечер без скуки", "Просто спросить": "Первый вопрос ИИ",
}
ITEMS = ["Открыть ya.ru", "Задать вопрос", "Нажать «Найти»"]
ITEMS_SHORT = ["ya.ru", "Вопрос", "«Найти»"]

# --- раскладка (кадр 1080×1920; всё текстовое внутри x 140–940, y 200–1540) ---
PHONE_SCALE, PHONE_TOP = 0.86, 340
FP = (140, 200, 800, 126)          # панель квеста (x, y, w, h) — полноэкранный телефон
CT_XY, CT_W = (140, 205), 190      # компактный трекер (Егор сверху: лицо x ≥ 345)
QC_CY, QC_W = 1250, 720            # карточка «Новый квест» (по центру, ниже лица)
TO_CY, TO_W, TO_H = 1330, 780, 210  # тост достижения
BTN_SCR = (727, 176, 933, 276, 30)  # «Найти» на экране 964×2088 (x0, y0, x1, y1, радиус)
M = 34                              # поле под тень вокруг карточек

T_TICK1 = 13.85                     # «…открываем я.ру» (пауза после слова), главная ya.ru уже на экране
T_QUEST, T_ACCEPT = 8.85, 10.15     # «…подготовили курс» / «Погнали!»


# ---------- рисование (PIL, 2×) ----------
_FC: dict = {}


def font(kind: str, px: float) -> ImageFont.FreeTypeFont:
    key = (kind, int(round(px * SS)))
    if key not in _FC:
        _FC[key] = ImageFont.truetype(str(FD / f"4_{kind}.woff2"), key[1])
    return _FC[key]


def text_w(s: str, kind: str, px: float, track: float = 0) -> float:
    f = font(kind, px)
    return f.getlength(s) / SS + track * max(0, len(s) - 1)


def fit_px(s: str, kind: str, px: float, maxw: float, track: float = 0, lo: float = 14) -> float:
    while px > lo and text_w(s, kind, px, track) > maxw:
        px -= 1
    return px


def wrap(s: str, kind: str, px: float, maxw: float, max_lines: int = 2) -> list[str]:
    """Перенос по смыслу: без висящих предлогов/чисел в конце строки, строки по ширине ровнее."""
    words = s.split()
    if text_w(s, kind, px) <= maxw or len(words) < 2:
        return [s]
    best = None
    for i in range(1, len(words)):
        prev = words[i - 1]
        if len(prev) <= 2 or prev.isdigit():
            continue
        a, b = " ".join(words[:i]), " ".join(words[i:])
        wa, wb = text_w(a, kind, px), text_w(b, kind, px)
        if max(wa, wb) > maxw and max_lines == 2:
            continue
        cost = max(wa, wb) + 0.3 * abs(wa - wb)
        if best is None or cost < best[0]:
            best = (cost, [a, b])
    return best[1] if best else [s]


class Canvas:
    """Слои: тень карточки → фигуры → тень текста → текст. Координаты в 1×."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        mk = lambda: Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
        self.bg, self.sh, self.fg = mk(), mk(), mk()
        self.dbg, self.dsh, self.dfg = ImageDraw.Draw(self.bg), ImageDraw.Draw(self.sh), ImageDraw.Draw(self.fg)
        self.drop = None

    @staticmethod
    def _b(box):
        return [v * SS for v in box]

    def rr(self, box, r, fill=None, outline=None, width=0, layer="bg"):
        d = self.dbg if layer == "bg" else self.dfg
        d.rounded_rectangle(self._b(box), radius=r * SS, fill=fill, outline=outline, width=int(round(width * SS)))

    def ellipse(self, box, fill=None, outline=None, width=0, layer="bg"):
        d = self.dbg if layer == "bg" else self.dfg
        d.ellipse(self._b(box), fill=fill, outline=outline, width=int(round(width * SS)))

    def poly(self, pts, fill, layer="fg"):
        d = self.dbg if layer == "bg" else self.dfg
        d.polygon([(x * SS, y * SS) for x, y in pts], fill=fill)

    def line(self, pts, fill, width, layer="fg"):
        d = self.dbg if layer == "bg" else self.dfg
        d.line([(x * SS, y * SS) for x, y in pts], fill=fill, width=int(round(width * SS)), joint="curve")
        r = width * SS / 2
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x * SS - r, y * SS - r, x * SS + r, y * SS + r], fill=fill)

    def text(self, x, y, s, kind, px, fill, track=0.0, anchor="lm", shadow=False):
        """x — левый край (anchor l*) / центр (m*) / правый (r*); y — середина строки."""
        f = font(kind, px)
        wt = text_w(s, kind, px, track)
        if anchor[0] == "m":
            x -= wt / 2
        elif anchor[0] == "r":
            x -= wt
        for d, col in ([(self.dsh, (0, 0, 0, 150))] if shadow else []) + [(self.dfg, fill)]:
            cx = x
            if track == 0:
                d.text((cx * SS, y * SS), s, font=f, fill=col, anchor="lm")
            else:
                for ch in s:
                    d.text((cx * SS, y * SS), ch, font=f, fill=col, anchor="lm")
                    cx += f.getlength(ch) / SS + track
        return wt

    def done(self) -> Image.Image:
        out = Image.new("RGBA", self.bg.size, (0, 0, 0, 0))
        if self.drop:
            a = self.drop
            sh = Image.new("RGBA", self.bg.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle(self._b(a["box"]), radius=a["r"] * SS, fill=(0, 0, 0, int(255 * a["alpha"])))
            sh = sh.filter(ImageFilter.GaussianBlur(a["blur"] * SS))
            out.alpha_composite(sh, (0, int(a["dy"] * SS)))
        out.alpha_composite(self.bg)
        sh = self.sh.filter(ImageFilter.GaussianBlur(4 * SS))
        out.alpha_composite(sh, (0, 2 * SS))
        out.alpha_composite(self.fg)
        return out.convert("RGBa").resize((self.w, self.h), Image.LANCZOS).convert("RGBA")


def rgba(c, a=1.0):
    return (int(c[0]), int(c[1]), int(c[2]), int(round(255 * a)))


# ---------- torch ----------
def _rrect_np(h: int, w: int, r: float) -> np.ndarray:
    y = np.arange(h, dtype=np.float32)[:, None] + 0.5
    x = np.arange(w, dtype=np.float32)[None] + 0.5
    dx = np.clip(np.maximum(r - x, x - (w - r)), 0, None)
    dy = np.clip(np.maximum(r - y, y - (h - r)), 0, None)
    return np.clip(0.5 - (np.sqrt(dx * dx + dy * dy) - r) / 1.2, 0, 1)


class Spr:
    """RGBA-картинка на видеокарте (premultiplied half); рисуется центром в (cx, cy) с масштабом и прозрачностью."""

    def __init__(self, im: Image.Image, mask: np.ndarray | None = None):
        a = torch.from_numpy(np.asarray(im.convert("RGBA"), dtype=np.uint8).copy()).to(DEV).half()
        al = a[..., 3:] / 255
        self.pm = a[..., :3] * al
        self.a = al
        self.h, self.w = al.shape[:2]
        self.mask = None if mask is None else torch.from_numpy(mask.astype(np.float32)).to(DEV).half()[..., None]
        self._sc: dict = {}

    def scaled(self, s: float):
        s = round(s, 3)
        if abs(s - 1) < 1e-3:
            return self.pm, self.a, self.mask
        if s not in self._sc:
            if len(self._sc) > 6:
                self._sc.clear()
            h, w = max(1, round(self.h * s)), max(1, round(self.w * s))
            parts = [self.pm, self.a] + ([self.mask] if self.mask is not None else [])
            x = torch.cat(parts, -1).permute(2, 0, 1)[None].float()
            y = F.interpolate(x, size=(h, w), mode="bilinear", align_corners=False, antialias=s < 1)[0].permute(1, 2, 0).half()
            self._sc[s] = (y[..., :3], y[..., 3:4].clamp(0, 1), y[..., 4:5].clamp(0, 1) if self.mask is not None else None)
        return self._sc[s]

    def draw(self, fr, cx, cy, alpha=1.0, scale=1.0, frost=0.0):
        if alpha <= 0.003 or scale <= 0.02:
            return
        pm, a, m = self.scaled(scale)
        h, w = a.shape[:2]
        x, y = int(round(cx - w / 2)), int(round(cy - h / 2))
        y0, y1, x0, x1 = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
        if y0 >= y1 or x0 >= x1:
            return
        reg = fr[y0:y1, x0:x1]
        if frost > 0 and m is not None:
            mm = m[y0 - y:y1 - y, x0 - x:x1 - x] * (alpha * frost)
            reg.copy_(reg * (1 - mm) + _blur_small(reg) * mm)
        aa = a[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
        reg.copy_(reg * (1 - aa) + pm[y0 - y:y1 - y, x0 - x:x1 - x] * alpha)

    def draw_crop(self, fr, x, y, wcrop, alpha=1.0):
        """Левая часть шириной wcrop (полоса опыта), левый верх в (x, y)."""
        wcrop = int(min(self.w, max(0, wcrop)))
        if wcrop <= 0 or alpha <= 0.003:
            return
        reg = fr[y:y + self.h, x:x + wcrop]
        aa = self.a[:, :wcrop] * alpha
        reg.copy_(reg * (1 - aa) + self.pm[:, :wcrop] * alpha)


def _blur_small(reg: torch.Tensor) -> torch.Tensor:
    h, w = reg.shape[:2]
    x = reg.permute(2, 0, 1)[None].float()
    s = F.interpolate(x, size=(max(2, h // 8), max(2, w // 8)), mode="area")
    for _ in range(2):
        s = F.avg_pool2d(F.pad(s, (2, 2, 2, 2), mode="replicate"), 5, stride=1)
    return F.interpolate(s, size=(h, w), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).half()


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def ease_out(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def back_out(x: float, s: float = 1.9) -> float:
    x = min(1.0, max(0.0, x)) - 1
    return 1 + x * x * ((s + 1) * x + s)


def ramp(t: float, a: float, b: float) -> float:
    return min(1.0, max(0.0, (t - a) / (b - a)))


def window(t: float, t0: float, t1: float, fi: float = 0.2, fo: float = 0.2) -> float:
    return min(ramp(t, t0, t0 + fi), 1 - ramp(t, t1 - fo, t1))


# ---------- звук ----------
def _note(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _tone(f: float, dur: float, kind: str, vol: float, dec: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    ph = 2 * np.pi * f * t
    if kind == "sq":
        x = np.tanh(2.5 * np.sin(ph)) * 0.75
    elif kind == "tri":
        x = 2 / np.pi * np.arcsin(np.sin(ph))
    else:
        x = np.sin(ph)
    env = np.minimum(1, t / 0.004) * np.exp(-t * dec)
    return (x * env * vol).astype(np.float32)


def _seq(notes, step, kind="tri", vol=0.25, dec=9.0, tail=0.4) -> np.ndarray:
    n = int((step * len(notes) + tail) * SR)
    out = np.zeros(n, np.float32)
    for i, m in enumerate(notes):
        x = _tone(_note(m), tail + step, kind, vol, dec)
        i0 = int(i * step * SR)
        out[i0:i0 + len(x)] += x[:n - i0]
    k = np.ones(4, np.float32) / 4  # мягче верх у квадрата
    return np.convolve(out, k, "same").astype(np.float32)


def _mix(*parts) -> np.ndarray:
    n = max(int(d * SR) + len(x) for d, x in parts)
    out = np.zeros(n, np.float32)
    for d, x in parts:
        i = int(d * SR)
        out[i:i + len(x)] += x
    return out


def _st(x: np.ndarray) -> np.ndarray:
    return np.stack([x, x], 1).astype(np.float32)


def game_sfx(kind: str) -> np.ndarray:
    if kind == "hud":
        x = _seq([84, 91], 0.05, "sine", 0.16, 14, 0.25)
    elif kind == "quest":
        x = _mix((0, _seq([76, 79, 84], 0.075, "tri", 0.30, 7, 0.45)), (0.22, _seq([88, 91], 0.06, "sine", 0.12, 5, 0.6)))
    elif kind == "accept":
        x = _mix((0, _seq([72, 79], 0.06, "sq", 0.15, 12, 0.25)), (0.0, _seq([84], 0.0, "sine", 0.10, 10, 0.3)))
    elif kind == "check":
        x = _mix((0, _seq([81, 88], 0.055, "tri", 0.26, 10, 0.3)), (0.11, _seq([96], 0.0, "sine", 0.07, 9, 0.35)))
    elif kind == "hint":
        x = _mix((0, _tone(_note(93), 0.5, "sine", 0.10, 7)), (0.12, _tone(_note(93), 0.5, "sine", 0.06, 7)))
    elif kind == "complete":
        x = _seq([72, 76, 79, 84], 0.06, "tri", 0.18, 8, 0.5)
    elif kind == "achieve":
        arp = _seq([67, 72, 76, 79, 84], 0.07, "tri", 0.24, 6, 0.3)
        chord = sum(_tone(_note(m), 1.6, "tri", 0.10, 2.6) for m in (84, 88, 91))
        t = np.arange(int(1.4 * SR)) / SR
        shim = sum(np.sin(2 * np.pi * _note(m) * t) for m in (100, 103, 107)) * np.exp(-t * 3) * 0.03 * (0.6 + 0.4 * np.sin(2 * np.pi * 9 * t))
        x = _mix((0, arp), (0.35, chord), (0.38, shim.astype(np.float32)))
    else:
        raise ValueError(kind)
    return _st(x)


# ---------- концепция ----------
class Hooks:
    music_db = -21

    def __init__(self, a: dict, v: int | None = None):
        self.a = a
        if v is None:
            v = a.get("v", os.environ.get("ES_YA_V"))
        v = int(v) if v is not None else 0
        self.v = v
        self.scheme = a.get("scheme") or SCHEME_ORDER[v % len(SCHEME_ORDER)]
        self.S = SCHEMES[self.scheme]
        self.quest = a.get("quest") or QUESTS.get(a["q"]) or THEME_QUESTS.get(a.get("theme", ""), "Первый вопрос ИИ")
        self.achievement = a.get("achievement") or ACHIEVEMENTS[(v // len(SCHEME_ORDER)) % len(ACHIEVEMENTS)]
        self.hint = a.get("hint") or HINTS[(v // 3) % len(HINTS)]
        self.music = MUS / (a.get("music") or MUSIC[v % len(MUSIC)])
        self._built = False
        self.boxes: list[tuple[str, tuple]] = []  # текстовые рамки (кадр) — для проверки безопасной зоны

    def plan_kw(self):
        return dict(scale=PHONE_SCALE, top=PHONE_TOP, hold=1.3)

    # --- координаты «Найти» в кадре (как Device.paste: телефон по центру, масштаб целиком) ---
    def _btn(self):
        sw = int(round(DW * PHONE_SCALE))
        sh = int(round(DH * PHONE_SCALE))
        left = int(round((W - sw) / 2))
        kx, ky = sw / DW, sh / DH
        x0, y0, x1, y1, r = BTN_SCR
        return (left + (BEZ + x0) * kx, PHONE_TOP + (BEZ + y0) * ky, left + (BEZ + x1) * kx, PHONE_TOP + (BEZ + y1) * ky, r * kx)

    def _box(self, name, x0, y0, x1, y1):
        self.boxes.append((name, (int(x0), int(y0), int(math.ceil(x1)), int(math.ceil(y1)))))

    # --- карточки ---
    def _card(self, w, h, r, drop=0.45, border=True):
        S = self.S
        c = Canvas(w + 2 * M, h + 2 * M)
        c.drop = dict(box=(M, M, M + w, M + h), r=r, alpha=drop if S["shadow"] else drop * 0.6, blur=14, dy=8)
        c.rr((M, M, M + w, M + h), r, fill=rgba(S["panel"], S["pa"]))
        if border and S["ba"] > 0:
            c.rr((M, M, M + w, M + h), r, outline=rgba(S["border"], S["ba"]), width=2)
        hl = (255, 255, 255, 22) if S["shadow"] else (255, 255, 255, 120)
        c.rr((M + 2, M + 2, M + w - 2, M + h - 2), r - 2, outline=hl, width=1.2)
        mask = np.zeros((h + 2 * M, w + 2 * M), np.float32)
        mask[M:M + h, M:M + w] = _rrect_np(h, w, r)
        return c, mask

    def _diamond(self, c, cx, cy, s, col, mark_col, mark=True):
        c.poly([(cx, cy - s / 2), (cx + s / 2, cy), (cx, cy + s / 2), (cx - s / 2, cy)], rgba(col))
        if mark:
            c.line([(cx, cy - s * 0.2), (cx, cy + s * 0.03)], rgba(mark_col), s * 0.11)
            c.ellipse((cx - s * 0.06, cy + s * 0.13, cx + s * 0.06, cy + s * 0.25), fill=rgba(mark_col), layer="fg")

    def _checkbox(self, s, state):
        """state: 0 пусто, 1 галочка, 2 подсветка активного."""
        S = self.S
        p = 10
        c = Canvas(s + 2 * p, s + 2 * p)
        r = s * 0.26
        if state == 0:
            c.rr((p, p, p + s, p + s), r, outline=rgba(S["sub"], 0.95), width=max(2, s * 0.1))
        elif state == 1:
            c.rr((p, p, p + s, p + s), r, fill=rgba(S["acc"]))
            c.line([(p + s * 0.25, p + s * 0.52), (p + s * 0.43, p + s * 0.7), (p + s * 0.76, p + s * 0.32)], rgba(S["on_acc"]), s * 0.13)
        else:
            g = Canvas(s + 2 * p, s + 2 * p)
            g.rr((p - 3, p - 3, p + s + 3, p + s + 3), r + 3, outline=rgba(S["acc"], 0.9), width=3)
            im = g.done()
            glow = im.filter(ImageFilter.GaussianBlur(3))
            out = Image.new("RGBA", im.size, (0, 0, 0, 0))
            out.alpha_composite(glow)
            out.alpha_composite(im)
            return out
        return c.done()

    def _build(self, P):
        S, sh = self.S, self.S["shadow"]
        fx, fy, fw, fh = FP
        # панель квеста: база «в процессе» и «выполнен»
        self.fp = {}
        name_px = fit_px(self.quest, "display-bold", 34, 520)
        for done in (0, 1):
            c, mask = self._card(fw, fh, 24)
            ox, oy = M, M
            self._diamond(c, ox + 30, oy + 36, 30, S["acc2"] if done else S["acc"], S["on_acc2"] if done else S["on_acc"])
            lab = "ВЫПОЛНЕН" if done else "КВЕСТ"
            lw = c.text(ox + 56, oy + 37, lab, "display-heavy", 21, rgba(S["acc2"] if done else S["acc"]), track=2.2)
            c.text(ox + 56 + lw + 14, oy + 36, self.quest, "display-bold", name_px, rgba(S["txt"]), shadow=sh)
            self._box("панель: название", fx + 56, fy + 36 - name_px * 0.6, fx + 56 + lw + 14 + text_w(self.quest, "display-bold", name_px), fy + 36 + name_px * 0.6)
            c.rr((ox + 20, oy + 106, ox + fw - 20, oy + 114), 4, fill=rgba(S["txt"], 0.14))
            self.fp[done] = Spr(c.done(), mask)
        # строки чек-листа: позиции, подписи тусклые и яркие
        ipx = 23
        widths = [26 + 10 + text_w(s, "text-medium", ipx) for s in ITEMS]
        gap = 30
        while sum(widths) + gap * 2 > fw - 40 and ipx > 17:
            ipx -= 1
            widths = [26 + 10 + text_w(s, "text-medium", ipx) for s in ITEMS]
        x = fx + 20 + (fw - 40 - sum(widths) - 2 * gap) / 2
        self.items = []
        for s, wv in zip(ITEMS, widths):
            lw = text_w(s, "text-medium", ipx)
            ims = []
            for col in (rgba(S["sub"]), rgba(S["txt"])):
                c = Canvas(int(lw + 16), 40)
                c.text(8, 20, s, "text-medium", ipx, col, shadow=sh and col[0] > 200)
                ims.append(Spr(c.done()))
            self.items.append(dict(bx=x + 13, lx=x + 36 + lw / 2, dim=ims[0], hi=ims[1]))
            self._box("панель: пункт", x, fy + 82 - 15, x + wv, fy + 82 + 15)
            x += wv + gap
        self.cb = [Spr(self._checkbox(26, k)) for k in range(3)]
        self.counter = {}
        for k in range(4):
            for done in (0, 1):
                c = Canvas(90, 44)
                c.text(82, 22, f"{k}/3", "display-heavy", 28, rgba(S["acc2"] if done else S["txt"]), anchor="rm", shadow=sh)
                self.counter[(k, done)] = Spr(c.done())
        self._box("панель: счёт", fx + fw - 20 - text_w("3/3", "display-heavy", 28), fy + 20, fx + fw - 18, fy + 52)
        bar = Canvas(fw - 40, 8)
        bar.rr((0, 0, fw - 40, 8), 4, fill=rgba(S["acc2"]))
        bar.rr((0, 0, fw - 40, 3), 1.5, fill=(255, 255, 255, 70), layer="fg")
        self.bar = Spr(bar.done())
        self.fp_center = (fx + fw / 2, fy + fh / 2)

        # компактный трекер (k пунктов выполнено) и значок игрока
        self.ct = {k: self._compact(k) for k in (1, 3)}
        self.pb = self._badge()
        # карточка «Новый квест» и кнопка
        self.qc, self.qc_btn, self.qc_h, self.btn_rel = self._quest_card()
        # подсказка
        self.tip, self.arrow = self._tip()
        self.spark = self._sparkle(46)
        # тост
        self.toast, self.medal, self.xp = self._toast()
        # кольца у «Найти»: расстояние до кнопки (SDF) в окне вокруг неё
        bx0, by0, bx1, by1, br = self._btn()
        self.btn = (bx0, by0, bx1, by1, br)
        pad = 110
        self.rx0, self.ry0 = int(bx0 - pad), int(by0 - pad)
        self.rx1, self.ry1 = min(W, int(bx1 + pad)), int(by1 + pad)
        yy = torch.arange(self.ry0, self.ry1, device=DEV).float()[:, None] + 0.5
        xx = torch.arange(self.rx0, self.rx1, device=DEV).float()[None] + 0.5
        cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
        hx, hy = (bx1 - bx0) / 2 - br, (by1 - by0) / 2 - br
        dx = (xx - cx).abs() - hx
        dy = (yy - cy).abs() - hy
        self.sdf = (torch.sqrt(dx.clamp(min=0) ** 2 + dy.clamp(min=0) ** 2) + torch.minimum(torch.maximum(dx, dy), torch.zeros_like(dx)) - br)
        # прожектор туториала: затемнение всего кадра, кроме кнопки
        Y = torch.arange(H, device=DEV).float()[:, None] + 0.5
        X = torch.arange(W, device=DEV).float()[None] + 0.5
        dX = (X - cx).abs() - hx
        dY = (Y - cy).abs() - hy
        d = torch.sqrt(dX.clamp(min=0) ** 2 + dY.clamp(min=0) ** 2) - br
        self.spot = ((d - 18) / 150).clamp(0, 1).half()[..., None]
        del Y, X, dX, dY, d
        self.hint_col = torch.tensor(S["hint"], device=DEV, dtype=torch.half)
        bad = [(n, b, check_box(W, H, b)) for n, b in self.boxes]
        bad = [x for x in bad if x[2]]
        if bad:
            print("[game] ТЕКСТ ВНЕ БЕЗОПАСНОЙ ЗОНЫ:", bad)
        torch.cuda.empty_cache()
        self._built = True

    def _compact(self, k):
        S, sh = self.S, self.S["shadow"]
        w = CT_W
        name_px = 25
        lines = wrap(self.quest, "display-bold", name_px, w - 28)
        while any(text_w(l, "display-bold", name_px) > w - 28 for l in lines) and name_px > 17:
            name_px -= 1
            lines = wrap(self.quest, "display-bold", name_px, w - 28)
        lh = name_px * 1.2
        h = int(14 + 32 + 6 + lh * len(lines) + 10 + 3 * 30 + 6 + 6 + 14)
        done = k >= 3
        c, mask = self._card(w, h, 20)
        ox, oy = M, M
        self._diamond(c, ox + 24, oy + 30, 22, S["acc2"] if done else S["acc"], S["on_acc2"] if done else S["on_acc"])
        c.text(ox + 42, oy + 31, "ВЫПОЛНЕН" if done else "КВЕСТ", "display-heavy", 16 if done else 17,
               rgba(S["acc2"] if done else S["acc"]), track=1.2)
        if not done:
            c.text(ox + w - 14, oy + 30, f"{k}/3", "display-heavy", 19, rgba(S["txt"]), anchor="rm", shadow=sh)
        y = oy + 14 + 32 + 6
        for ln in lines:
            c.text(ox + 14, y + lh / 2, ln, "display-bold", name_px, rgba(S["txt"]), shadow=sh)
            y += lh
        y += 10
        for i, s in enumerate(ITEMS_SHORT):
            ok = i < k
            bs = 20
            bx, by = ox + 14, y + 15 - bs / 2
            if ok:
                c.rr((bx, by, bx + bs, by + bs), 5, fill=rgba(S["acc"]), layer="fg")
                c.line([(bx + bs * .25, by + bs * .52), (bx + bs * .43, by + bs * .7), (bx + bs * .76, by + bs * .32)], rgba(S["on_acc"]), 2.6)
            else:
                c.rr((bx, by, bx + bs, by + bs), 5, outline=rgba(S["sub"]), width=2, layer="fg")
            c.text(bx + bs + 10, y + 15, s, "text-medium", 19, rgba(S["txt"] if ok else S["sub"]), shadow=sh and ok)
            y += 30
        y += 6
        c.rr((ox + 14, y, ox + w - 14, y + 6), 3, fill=rgba(S["txt"], 0.14))
        c.rr((ox + 14, y, ox + 14 + (w - 28) * k / 3, y + 6), 3, fill=rgba(S["acc2"]))
        x0, y0 = CT_XY
        self._box("трекер", x0 + 14, y0 + 14, x0 + w - 14, y0 + h - 14)
        return dict(spr=Spr(c.done(), mask), cx=x0 + w / 2, cy=y0 + h / 2, w=w, h=h)

    def _badge(self):
        S, sh = self.S, self.S["shadow"]
        w, h = CT_W, 76
        c, mask = self._card(w, h, 38)
        ox, oy = M, M
        c.ellipse((ox + 12, oy + 12, ox + 64, oy + 64), fill=rgba(S["acc"]))
        c.text(ox + 38, oy + 39, "1", "display-heavy", 30, rgba(S["on_acc"]), anchor="mm")
        c.text(ox + 78, oy + 30, "НОВИЧОК", "display-heavy", 18, rgba(S["txt"]), track=1.0, shadow=sh)
        c.rr((ox + 78, oy + 48, ox + w - 18, oy + 54), 3, fill=rgba(S["txt"], 0.16))
        c.rr((ox + 78, oy + 48, ox + 86, oy + 54), 3, fill=rgba(S["acc2"]))
        x0, y0 = CT_XY
        self._box("значок", x0 + 12, y0 + 12, x0 + w - 14, y0 + h - 12)
        return dict(spr=Spr(c.done(), mask), cx=x0 + w / 2, cy=y0 + h / 2)

    def _quest_card(self):
        S, sh = self.S, self.S["shadow"]
        w = QC_W
        npx = fit_px(self.quest, "display-bold", 58, w - 80) if len(self.quest.split()) < 2 else 58
        lines = wrap(self.quest, "display-bold", npx, w - 80)
        while any(text_w(l, "display-bold", npx) > w - 80 for l in lines):
            npx -= 2
            lines = wrap(self.quest, "display-bold", npx, w - 80)
        lh = npx * 1.14
        h = int(26 + 44 + 22 + lh * len(lines) + 14 + 34 + 26 + 68 + 30)
        c, mask = self._card(w, h, 34)
        ox, oy = M, M
        rib = "НОВЫЙ КВЕСТ"
        rw = text_w(rib, "display-heavy", 24, 3) + 64
        c.rr((ox + w / 2 - rw / 2, oy + 26, ox + w / 2 + rw / 2, oy + 70), 22, fill=rgba(S["acc"]))
        self._diamond(c, ox + w / 2 - rw / 2 + 26, oy + 48, 18, S["on_acc"], S["acc"], mark=False)
        c.text(ox + w / 2 + 12, oy + 49, rib, "display-heavy", 24, rgba(S["on_acc"]), track=3, anchor="mm")
        y = oy + 26 + 44 + 22
        for ln in lines:
            c.text(ox + w / 2, y + lh / 2, ln, "display-bold", npx, rgba(S["txt"]), anchor="mm", shadow=sh)
            y += lh
        y += 14
        a1, a2 = "Награда: ", "+100 XP"
        tw1, tw2 = text_w(a1, "text-medium", 28), text_w(a2, "display-heavy", 28)
        x = ox + w / 2 - (tw1 + tw2) / 2
        c.text(x, y + 17, a1, "text-medium", 28, rgba(S["sub"]))
        c.text(x + tw1, y + 17, a2, "display-heavy", 28, rgba(S["acc2"]), shadow=sh)
        y += 34 + 26
        btn_rel = (0, (y + 34) - (oy + h / 2))  # центр кнопки относительно центра карточки
        cy0 = QC_CY - h / 2
        self._box("карточка квеста", QC_W and 540 - (w - 80) / 2, cy0 + 26, 540 + (w - 80) / 2, cy0 + h - 30)
        # кнопка отдельно (нажатие)
        btns = []
        for pressed in (0, 1):
            b = Canvas(280 + 2 * 24, 68 + 2 * 24)
            col = S["acc"] if not pressed else tuple(min(255, int(v * 0.85 + 255 * 0.15)) for v in S["acc"])
            if pressed:
                b.rr((24 - 6, 24 - 6, 24 + 286, 24 + 74), 40, outline=rgba(S["acc"], 0.55), width=4)
            b.rr((24, 24, 24 + 280, 24 + 68), 34, fill=rgba(col))
            b.text(24 + 140, 24 + 35, "ПРИНЯТЬ", "display-heavy", 28, rgba(S["on_acc"]), track=2.5, anchor="mm")
            btns.append(Spr(b.done()))
        return Spr(c.done(), mask), btns, h, btn_rel

    def _tip(self):
        S = self.S
        tpx = 29
        tw_ = text_w(self.hint, "text-bold", tpx)
        w, h = int(tw_ + 52), 62
        c, mask = self._card(w, h, 31, drop=0.5)
        c.text(M + w / 2, M + h / 2 + 1, self.hint, "text-bold", tpx, rgba(S["txt"]), anchor="mm", shadow=S["shadow"])
        tip = Spr(c.done(), mask)
        a = Canvas(60, 70)
        col = rgba(S["hint"])
        a.poly([(30, 66), (6, 36), (20, 36), (20, 6), (40, 6), (40, 36), (54, 36)], col)
        im = a.done()
        g = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sh.paste((0, 0, 0, 150), mask=im.getchannel("A"))
        g.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4)), (0, 2))
        g.alpha_composite(im)
        return dict(spr=tip, w=w + 2 * M, h=h + 2 * M, tw=w), Spr(g)

    def _sparkle(self, s):
        c = Canvas(s, s)
        r, q = s / 2 - 1, s * 0.09
        cx = cy = s / 2
        pts = []
        for i in range(8):
            ang = math.pi / 4 * i - math.pi / 2
            rr = r if i % 2 == 0 else q
            pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
        c.poly(pts, (255, 255, 255, 255))
        im = c.done()
        out = Image.new("RGBA", im.size, (0, 0, 0, 0))
        glow = Image.new("RGBA", im.size, rgba(self.S["hint"], 1.0))
        glow.putalpha(im.getchannel("A").filter(ImageFilter.GaussianBlur(3)))
        out.alpha_composite(glow)
        out.alpha_composite(im)
        return Spr(out)

    def _toast(self):
        S, sh = self.S, self.S["shadow"]
        w, h = TO_W, TO_H
        c, mask = self._card(w, h, 36, drop=0.55)
        ox, oy = M, M
        c.rr((ox + 2, oy + 2, ox + w - 2, oy + h - 2), 34, outline=rgba(S["acc2"], 0.65), width=2.5)
        tx = ox + 214
        c.text(tx, oy + 50, "ДОСТИЖЕНИЕ ПОЛУЧЕНО", "display-heavy", 23, rgba(S["acc2"]), track=2.0, shadow=sh)
        npx = fit_px(self.achievement, "display-bold", 50, w - 214 - 30)
        c.text(tx, oy + 104, self.achievement, "display-bold", npx, rgba(S["txt"]), shadow=sh)
        x0, y0 = 540 - w / 2, TO_CY - h / 2
        self._box("тост", x0 + 214, y0 + 34, x0 + 214 + max(text_w("ДОСТИЖЕНИЕ ПОЛУЧЕНО", "display-heavy", 23, 2.0),
                                                          text_w(self.achievement, "display-bold", npx)), y0 + 186)
        toast = Spr(c.done(), mask)
        # медаль
        R = 74
        m = Canvas(2 * R + 40, 2 * R + 40)
        o = 20
        m.ellipse((o, o, o + 2 * R, o + 2 * R), fill=rgba(S["acc2"]))
        m.ellipse((o + 10, o + 10, o + 2 * R - 10, o + 2 * R - 10), outline=(0, 0, 0, 46), width=3)
        cx = cy = o + R
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + math.pi / 5 * i
            rr = 44 if i % 2 == 0 else 19
            pts.append((cx + rr * math.cos(ang), cy + 3 + rr * math.sin(ang)))
        m.poly(pts, rgba(S["star"]))
        mi = m.done()
        mo = Image.new("RGBA", mi.size, (0, 0, 0, 0))
        glow = Image.new("RGBA", mi.size, rgba(S["acc2"]))
        glow.putalpha(mi.getchannel("A").filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.7)))
        mo.alpha_composite(glow)
        mo.alpha_composite(mi)
        medal = Spr(mo)
        # +100 XP
        xs = "+100 XP"
        xw = text_w(xs, "display-heavy", 25, 1.2) + 34
        p = Canvas(int(xw) + 20, 60)
        p.rr((10, 10, 10 + xw, 50), 20, fill=rgba(S["acc2"]))
        p.text(10 + xw / 2, 31, xs, "display-heavy", 25, rgba(S["on_acc2"]), track=1.2, anchor="mm")
        xp = dict(spr=Spr(p.done()), w=xw)
        self._box("тост: XP", x0 + 214, y0 + 150, x0 + 214 + xw, y0 + 190)
        return toast, medal, xp

    # ---------- кадр ----------
    def overlay(self, t, fr, P):
        if not self._built:
            self._build(P)
        S = self.S
        t_t2, t_t3 = P.t_find, P.t_find + 0.95
        ticks = [T_TICK1, t_t2, t_t3]

        # 1) прожектор туториала на «Найти»
        h0, h1 = P.t_find - 0.15, t_t3 + 0.35
        if h0 <= t <= h1:
            k = min(ramp(t, h0, h0 + 0.25), 1 - ramp(t, t_t3 + 0.05, h1))
            fr.mul_(1 - 0.5 * k * self.spot)
            self._rings(fr, t, P, k)

        # 2) панель квеста (полноэкранный телефон)
        fa = max(window(t, 11.95, 14.98, 0.22, 0.12), window(t, 20.72, P.t_out + 0.18, 0.2, 0.18))
        if fa > 0:
            dy = -16 * (1 - fa)
            self._draw_fp(fr, t, P, ticks, fa, dy)

        # 3) подсказка: плашка + стрелка над «Найти»
        if h0 <= t <= t_t3 + 0.2:
            ka = min(ramp(t, h0, h0 + 0.2), 1 - ramp(t, t_t3, t_t3 + 0.15))
            bx0, by0, bx1, by1, _ = self.btn
            bcx = (bx0 + bx1) / 2
            bob = 9 * math.sin(2 * math.pi * 2.4 * (t - h0))
            tw = self.tip["w"]
            tcx = min(935 - self.tip["tw"] / 2, bcx) - 0 * tw
            sc = 0.85 + 0.15 * back_out(ramp(t, h0, h0 + 0.3))
            self.tip["spr"].draw(fr, tcx, by0 - 108, ka, sc, frost=0.9)
            self.arrow.draw(fr, bcx, by0 - 44 + bob * 0.6, ka, sc)

        # 4) значок игрока / компактный трекер (Егор в кадре)
        pa_ = min(back_out(ramp(t, 0.25, 0.6)), 1.0) if t < 11.9 else 0
        pa_alpha = ramp(t, 0.25, 0.45) * (1 - ramp(t, 11.7, 11.9))
        if pa_alpha > 0:
            b = self.pb
            b["spr"].draw(fr, b["cx"] - 20 * (1 - pa_), b["cy"], pa_alpha, 0.9 + 0.1 * pa_, frost=0.9)
        for k_, a_ in ((1, window(t, 15.0, 20.7, 0.28, 0.12)), (3, ramp(t, P.t_out + 0.2, P.t_out + 0.45))):
            if a_ > 0:
                c = self.ct[k_]
                c["spr"].draw(fr, c["cx"] - 26 * (1 - ease_out(a_)), c["cy"], a_, 1.0, frost=0.9)

        # 5) карточка «Новый квест»: появление, «ПРИНЯТЬ», улёт вверх в панель
        if T_QUEST <= t < 12.1:
            self._draw_qc(fr, t)

        # 6) достижение
        if t >= P.t_out + 0.3:
            self._draw_toast(fr, t - (P.t_out + 0.3))
        return fr

    def _shine(self, fr, x0, y0, w, h, mask, p, amp=0.35):
        """Блик по карточке: диагональная полоса, p 0→1."""
        y0i, x0i = int(y0), int(x0)
        y1i, x1i = min(H, y0i + h), min(W, x0i + w)
        if y0i >= y1i or x0i >= x1i or p <= 0 or p >= 1:
            return
        yy = torch.arange(y1i - y0i, device=DEV).float()[:, None]
        xx = torch.arange(x1i - x0i, device=DEV).float()[None]
        pos = -0.4 * h + p * (w + 0.8 * h)
        band = torch.exp(-((xx + 0.45 * yy - pos) / 34) ** 2) * amp
        m = mask[:y1i - y0i, :x1i - x0i, 0].float() * band
        reg = fr[y0i:y1i, x0i:x1i]
        reg.copy_(reg + (255 - reg) * m[..., None].half())

    def _draw_fp(self, fr, t, P, ticks, alpha, dy):
        S = self.S
        fx, fy, fw, fh = FP
        cx, cy = self.fp_center
        cy += dy
        done_k = ramp(t, P.t_full, P.t_full + 0.25)
        self.fp[0].draw(fr, cx, cy, alpha * (1 - done_k), 1.0, frost=0.92)
        if done_k > 0:
            self.fp[1].draw(fr, cx, cy, alpha * done_k, 1.0, frost=0.92 * (1 - (1 - done_k)))
        if P.t_full <= t <= P.t_full + 0.7:
            spr = self.fp[1]
            self._shine(fr, cx - spr.w / 2 + M, cy - spr.h / 2 + M, fw, fh, spr.mask[M:, M:], ramp(t, P.t_full, P.t_full + 0.7), 0.3 * alpha)
        # счёт
        k = sum(t >= x for x in ticks)
        pop = 0
        if k > 0:
            pop = 1 - ramp(t, ticks[k - 1], ticks[k - 1] + 0.3)
        self.counter[(k, int(done_k > 0.5))].draw(fr, fx + fw - 20 - 41, cy - fh / 2 + 36, alpha, 1 + 0.25 * math.sin(math.pi * (1 - pop)) * (pop > 0))
        # пункты
        active = [(11.95, ticks[0]), (20.95, ticks[1]), (ticks[1], ticks[2])]
        iy = cy - fh / 2 + 82
        for i, it in enumerate(self.items):
            on = t >= ticks[i]
            if on:
                q = ramp(t, ticks[i], ticks[i] + 0.32)
                sc = 1 + 0.45 * math.sin(math.pi * q) if q < 1 else 1.0
                self.cb[1].draw(fr, it["bx"], iy, alpha, sc)
                it["dim"].draw(fr, it["lx"], iy, alpha * (1 - q))
                it["hi"].draw(fr, it["lx"], iy, alpha * q)
                if q < 1:  # вспышка-кольцо вокруг галочки
                    self.spark.draw(fr, it["bx"], iy, alpha * (1 - q) * 0.9, 0.4 + 1.1 * q)
            else:
                self.cb[0].draw(fr, it["bx"], iy, alpha)
                it["dim"].draw(fr, it["lx"], iy, alpha)
                a0, a1 = active[i]
                if a0 <= t < a1:
                    self.cb[2].draw(fr, it["bx"], iy, alpha * (0.55 + 0.45 * math.sin(2 * math.pi * 1.6 * (t - a0))), 1.0)
        # полоса опыта
        fill = sum(ease_out(ramp(t, x + 0.05, x + 0.5)) for x in ticks) / 3
        if fill > 0:
            self.bar.draw_crop(fr, int(fx + 20), int(cy - fh / 2 + 106), int(self.bar.w * fill), alpha)
            if fill < 0.999:  # светящаяся «голова» полосы
                self.spark.draw(fr, fx + 20 + self.bar.w * fill, cy - fh / 2 + 110, alpha * 0.8, 0.5)

    def _draw_qc(self, fr, t):
        a_in = ramp(t, T_QUEST, T_QUEST + 0.3)
        sc = 0.6 + 0.4 * back_out(ramp(t, T_QUEST, T_QUEST + 0.38))
        alpha = a_in
        cx, cy = 540.0, float(QC_CY)
        fly = ramp(t, 11.72, 12.05)
        if fly > 0:
            k = ease(fly)
            cy = QC_CY + (self.fp_center[1] - QC_CY) * k
            sc *= 1 - 0.55 * k
            alpha *= 1 - ramp(fly, 0.55, 1.0)
        self.qc.draw(fr, cx, cy, alpha, sc, frost=0.9)
        if T_QUEST + 0.15 <= t <= T_QUEST + 0.85:
            spr = self.qc
            self._shine(fr, cx - spr.w / 2 + M, cy - spr.h / 2 + M, spr.w - 2 * M, spr.h - 2 * M, spr.mask[M:, M:],
                        ramp(t, T_QUEST + 0.15, T_QUEST + 0.85), 0.28 * alpha)
        # кнопка: дышит до нажатия, нажатие на «Погнали!»
        bx, by = cx + self.btn_rel[0] * sc, cy + self.btn_rel[1] * sc
        if t < T_ACCEPT:
            breathe = 1 + 0.035 * math.sin(2 * math.pi * 1.8 * max(0.0, t - T_QUEST - 0.4)) * (t > T_QUEST + 0.4)
            self.qc_btn[0].draw(fr, bx, by, alpha, sc * breathe)
        else:
            q = ramp(t, T_ACCEPT, T_ACCEPT + 0.22)
            bsc = 1 - 0.1 * math.sin(math.pi * q)
            self.qc_btn[1].draw(fr, bx, by, alpha, sc * bsc)
            r = ramp(t, T_ACCEPT, T_ACCEPT + 0.5)
            if r < 1:
                for i in range(6):
                    ang = math.pi / 3 * i + 0.3
                    d = 150 * ease_out(r)
                    self.spark.draw(fr, bx + math.cos(ang) * d * 1.3, by + math.sin(ang) * d * 0.55, alpha * (1 - r), 0.55 * sc)

    def _rings(self, fr, t, P, k):
        """Пульсирующие кольца вокруг «Найти» до нажатия, вспышка после."""
        t_press = P.t_find + 0.95
        sdf = self.sdf
        acc = torch.zeros_like(sdf)
        if t < t_press:
            for i in range(2):
                ph = ((t - P.t_find) * 1.5 + i * 0.5) % 1.0
                rr = 4 + 40 * ph
                acc = torch.maximum(acc, torch.clamp(1 - (sdf - rr).abs() / 3.2, 0, 1) * (1 - ph) ** 1.3)
            steady = 0.75 + 0.25 * math.sin(2 * math.pi * 2.4 * (t - P.t_find))
            acc = torch.maximum(acc, torch.clamp(1 - (sdf - 5).abs() / 2.6, 0, 1) * steady)
        else:
            q = ramp(t, t_press, t_press + 0.4)
            rr = 4 + 90 * ease_out(q)
            acc = torch.maximum(acc, torch.clamp(1 - (sdf - rr).abs() / (5 + 6 * q), 0, 1) * (1 - q))
            glow = torch.clamp(1 - sdf.clamp(min=0) / 26, 0, 1) * (1 - q) * 0.5 * (sdf > 0)
            acc = torch.maximum(acc, glow)
        a = (acc * k).half()[..., None]
        reg = fr[self.ry0:self.ry1, self.rx0:self.rx1]
        reg.copy_(reg * (1 - a) + self.hint_col * a)
        if t >= t_press:
            q = ramp(t, t_press, t_press + 0.5)
            if q < 1:
                bx0, by0, bx1, by1, _ = self.btn
                cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
                for i in range(7):
                    ang = 2 * math.pi * i / 7 + 0.4
                    d = 60 + 110 * ease_out(q)
                    self.spark.draw(fr, cx + math.cos(ang) * d, cy + math.sin(ang) * d * 0.8, (1 - q) * k, 0.65 * (1 - 0.4 * q))

    def _draw_toast(self, fr, u):
        """u — секунды от появления тоста."""
        a = ramp(u, 0, 0.22)
        sc = 0.82 + 0.18 * back_out(ramp(u, 0, 0.42))
        cx, cy = 540.0, TO_CY + 70 * (1 - ease_out(ramp(u, 0, 0.4)))
        self.toast.draw(fr, cx, cy, a, sc, frost=0.92)
        if 0.45 <= u <= 1.15:
            spr = self.toast
            self._shine(fr, cx - spr.w / 2 + M, cy - spr.h / 2 + M, TO_W, TO_H, spr.mask[M:, M:], ramp(u, 0.45, 1.15), 0.32 * a)
        # медаль: влёт с поворотом-«пружиной», потом лёгкое дыхание
        mq = ramp(u, 0.12, 0.55)
        msc = back_out(mq, 2.6) * (1 + 0.03 * math.sin(2 * math.pi * 1.2 * max(0.0, u - 0.6)))
        mx, my = cx + (-TO_W / 2 + 110) * sc, cy
        self.medal.draw(fr, mx, my, a * min(1.0, mq * 3), msc * sc)
        # искры вокруг медали
        if 0.3 <= u <= 1.9:
            for i in range(6):
                ph = (u - 0.3) * 0.9 + i / 6
                ang = 2 * math.pi * i / 6 + u * 0.8
                rr = 86 + 18 * math.sin(2 * math.pi * ph)
                tw = 0.5 + 0.5 * math.sin(2 * math.pi * (ph * 2))
                self.spark.draw(fr, mx + math.cos(ang) * rr, my + math.sin(ang) * rr, a * tw * (1 - ramp(u, 1.5, 1.9)), 0.35 + 0.25 * tw)
        # +100 XP
        xq = ramp(u, 0.5, 0.8)
        if xq > 0:
            xp = self.xp
            px = cx + (-TO_W / 2 + 214 + xp["w"] / 2) * sc
            py = cy + (-TO_H / 2 + 170) * sc
            xp["spr"].draw(fr, px - 10 * sc + 10, py, a * min(1.0, xq * 2), sc * (0.7 + 0.3 * back_out(xq, 3.0)))

    # ---------- звук ----------
    def extra_sfx(self, P):
        o = P.off
        ev = [(0.25, "hud"), (T_QUEST, "quest"), (T_ACCEPT, "accept"), (T_TICK1, "check"), (P.t_find - 0.15, "hint"),
              (P.t_find, "check"), (P.t_find + 0.95, "check"), (P.t_full + 0.05, "complete"), (P.t_out + 0.3, "achieve")]
        out = [(o + t, game_sfx(k)) for t, k in ev]
        out.append((o + P.t_out + 0.8, "pop"))
        return out


if __name__ == "__main__":  # быстрые кадры без полной сборки: python es_ya_c_game.py <out.png> <t> [v]
    import sys
    import json
    a = json.loads((ROOT / "output/_work/es_ya/test_answers.json").read_text(encoding="utf-8"))[2]
    hk = Hooks(a, v=int(sys.argv[3]) if len(sys.argv) > 3 else 0)
    from es_ya_core import Plan
    P = Plan(typing_s=3.0, **hk.plan_kw())
    fr = torch.full((H, W, 3), 60, device=DEV, dtype=torch.half)
    fr = hk.overlay(float(sys.argv[2]), fr, P)
    Image.fromarray(fr.clamp(0, 255).byte().cpu().numpy()).save(sys.argv[1])
    print(hk.boxes)
