#!/usr/bin/env python3
"""POST-2534 Inspoy · новый скринкаст (повтор 2395): 200 TT × 10 с — реакция (лицо UGC, как в 2395) → вместо кадра
«телефон в руке» запись экрана: человек листает Inspoy. Текст — истории 2395 тёмной полосой D на весь ролик.

Монтаж (как 2395): A — реакция 2,5 с → запись экрана 7,5 с; B — то же, экран въезжает снизу (8 кадров);
C — реакция 2 с → экран 6,5 с → снова реакция 1,5 с (другой момент того же человека).
Экраны Inspoy (APK 3.28: тексты/цвета/шрифты и НАСТОЯЩИЕ иконки из кода приложения) — HTML `output/_work/2534/app/app.html`
+ данные `screens_2534.py` → слои (шапка / лента / низ) по 1080 px. Кадры собираются на видеокарте (torch):
  • скролл пальцем — физика iOS (протяжка, инерция .998/мс ≈ τ 0,5 с, отскок у края), паузы, иногда назад;
  • тап — подсветка нажатой карточки 0,13 с, только ниже полосы текста; переходы: push справа, вкладки, растворение;
  • Analyzing / Searching — полоса и галочки шагов идут по времени;
  • строка состояния iOS — вырезана с настоящего скриншота iPhone (сеть, LTE, батарея), время — в красной капсуле записи.
Реакция: распаковка h264_cuvid (кроп/зум ≤ 1,08 в распаковщике) → кадры в обычной памяти → torch. Сырые кадры NV12 → NVENC.
Звук: голос реакции −12,5 + трек без Content ID −14,5, amix + limiter (как 2395).
Проверка каждого ролика: кадры готового = кадры плана (сверка 54×96), bad_frames, 300 кадров.

  python build_2534.py --test                     # 8 тестов → output/_work/2534/test
  python build_2534.py --batch --jobs 4           # 200 TT → output/2534_inspoy_TT_200
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import screens_2534 as S  # noqa: E402
import build_2395_inspoy as B95  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402

W, H, FPS, NF = 1080, 1920, 30, 300
DSF = 1080 / 375
from core import hw as _hw  # noqa: E402
DEV = _hw.device() if hasattr(_hw, "device") else "cuda"      # ПК — cuda, ноутбук — xpu/cpu
WORK = ROOT / "output" / "_work" / "2534"
MUSIC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TRACKS = ["funk_503900.mp3", "house_538759.mp3", "hiphop_525029.mp3", "funk_527077.mp3", "house_614889.mp3",
          "funk_614901.mp3", "house_618587.mp3", "hiphop90s_617537.mp3", "lofi_568156.mp3", "trap_512482.mp3"]
OM = 11.0                    # отскок у края: критическое затухание, ω = 11 → выход за край ≈ v/(ω·e)
BRAND = (117, 90, 255)
PAD = 420                    # запас строк фона сверху/снизу ленты под отскок

# сценарии записи экрана (7,5 с в A/B, 6,5 с в C): экран, сколько стоит (с), листает ли, тап, переход к следующему
FLOWS = {
    "check":      [dict(k="style", still=(0.5, 0.8), tap=("feat", 3)), dict(tr="push"),
                   dict(k="analyzing", anim=(1.7, 2.1)), dict(tr="fade"), dict(k="report")],
    "check_peek": [dict(k="style", browse=(1.3, 1.7), top=True, tap=("feat", 3)), dict(tr="push"),
                   dict(k="analyzing", anim=(1.5, 1.8)), dict(tr="push"), dict(k="report")],
    "similar":    [dict(k="style", still=(0.5, 0.8), tap=("feat", 0)), dict(tr="push"),
                   dict(k="searching", anim=(1.5, 1.8)), dict(tr="fade"), dict(k="matches")],
    "similar_item": [dict(k="searching", anim=(1.2, 1.5)), dict(tr="push"),
                     dict(k="matches", browse=(0.8, 1.1), tap=("prod", None)), dict(tr="push"), dict(k="item")],
    "ward":       [dict(k="style", still=(0.4, 0.6), tap=("tab", 2)), dict(tr="tab"),
                   dict(k="wardrobe", browse=(1.0, 1.4), tap=("cell", None)), dict(tr="push"),
                   dict(k="item", still=(0.5, 0.7), tap=("hts", 0)), dict(tr="push"), dict(k="howto")],
    "ward2":      [dict(k="wardrobe", browse=(1.4, 1.9), tap=("cell", None)), dict(tr="push"),
                   dict(k="item", still=(0.6, 0.8), tap=("hts", 0)), dict(tr="push"), dict(k="howto")],
    "color":      [dict(k="style", still=(0.5, 0.8), tap=("feat", 2)), dict(tr="push"), dict(k="palette")],
    "color_peek": [dict(k="style", browse=(1.4, 1.9), top=True, tap=("feat", 2)), dict(tr="push"), dict(k="palette")],
}
FLOW_ORDER = ["check", "similar", "ward", "color", "check_peek", "similar_item", "ward2", "color_peek"]
SHORTER = {"ward": "ward2", "check_peek": "check", "color_peek": "color", "similar_item": "similar"}
MONT = "ABC"
SEG = {"A": (75, 225, 0), "B": (83, 225, 0), "C": (60, 195, 45)}    # кадры: реакция, запись экрана, реакция в конце
XU = 8                                                             # B: кадров въезда записи экрана снизу


# ---------------- физика скролла (1 кГц) ----------------
class Scroll:
    def __init__(self, M: float, y: float = 0.0) -> None:
        self.M, self.y, self.v, self.ys = max(0.0, M), y, 0.0, []

    def _out(self) -> bool:
        return self.y < 0 or self.y > self.M

    def _step(self, fv: float | None = None) -> None:
        dt = 0.001
        if fv is not None:                                   # палец ведёт ленту (за краем — с сопротивлением)
            self.y += fv * dt * (0.4 if self._out() else 1.0)
            self.v = fv
        elif self._out():                                    # отскок к краю
            b = 0.0 if self.y < 0 else self.M
            a = -OM * OM * (self.y - b) - 2 * OM * self.v
            self.v += a * dt
            self.y += self.v * dt
            if abs(self.y - b) < 0.4 and abs(self.v) < 6:
                self.y, self.v = b, 0.0
        elif self.v:                                         # инерция iOS: скорость × 0,998 за мс
            self.v *= 0.998
            self.y += self.v * dt
            if abs(self.v) < 24:
                self.v = 0.0
        self.ys.append(self.y)

    @property
    def t(self) -> float:
        return len(self.ys) / 1000

    def drag(self, td: float, v: float) -> None:
        for _ in range(max(1, int(td * 1000))):
            self._step(v)

    def coast(self, dur: float) -> None:
        for _ in range(max(0, int(round(dur * 1000)))):
            self._step()

    def settle(self, rng: random.Random) -> None:
        """Перед тапом: дождаться почти полной остановки; если ещё едет — палец ловит ленту (как живой человек)."""
        for _ in range(int(rng.uniform(0.3, 0.6) * 1000)):
            if (self.v == 0 or abs(self.v) < 120) and not self._out():
                break
            self._step()
        if not self._out():
            self.v = 0.0
        self.rest()

    def rest(self) -> None:
        for _ in range(5000):
            if self.v == 0 and not self._out():
                return
            self._step()

    def flick(self, rng: random.Random, d: float) -> None:
        td = rng.uniform(0.09, 0.17)
        self.drag(td, d / (td + 0.5))

    def slow(self, rng: random.Random, d: float) -> None:
        td = rng.uniform(0.35, 0.6)
        self.drag(td, d / td * 0.85)


def browse(sc: Scroll, rng: random.Random, until: float, view: float, first: bool = True) -> None:
    """Листает до момента until: броски на 0,45–0,95 экрана, паузы, иногда медленно или чуть назад."""
    if first:
        sc.coast(rng.uniform(0.35, 0.7))
    ups = 0
    while sc.t < until - 0.2:
        room, r = sc.M - sc.y, rng.random()
        if room < 80:
            left = until - sc.t                    # у дна и ещё > 1,3 с — назад вверх, а не стоять (замирание = «завис»)
            if sc.y > view * 0.6 and ((ups == 0 and r < 0.5) or (ups < 2 and left > 1.3)):
                ups += 1
                sc.flick(rng, -rng.uniform(0.3, 0.5) * view)
            else:
                sc.coast(until - sc.t)
                break
        elif ups == 0 and sc.y > view and r < 0.1:
            ups += 1
            sc.flick(rng, -rng.uniform(0.25, 0.4) * view)
        elif r < 0.25:
            sc.slow(rng, min(room, rng.uniform(0.15, 0.3) * view))
        else:
            d = rng.uniform(0.45, 0.95) * view
            sc.flick(rng, d if d < room - 150 else room + rng.uniform(40, 160))
        sc.coast(min(rng.uniform(0.45, 1.05), max(0.0, until - sc.t)))


# ---------------- слои экрана на видеокарте ----------------
def _hex(c: str) -> tuple[int, int, int]:
    c = c.strip().lstrip("#")
    if len(c) in (3, 4):
        c = "".join(ch * 2 for ch in c[:3])
    if len(c) < 6 or c.startswith("var"):
        c = "f4f4f4"
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _rgba(a: np.ndarray | None) -> torch.Tensor | None:
    return None if a is None else torch.from_numpy(np.array(a, copy=True)).to(DEV)


class Screen:
    def __init__(self, kind: str, L: dict, white: bool, variants: list[np.ndarray] | None = None) -> None:
        self.kind, self.white, self.taps, self.bar = kind, white, L["taps"], L["bar"]
        bg = self.bg = torch.tensor(_hex(L["bg"]), dtype=torch.float32, device=DEV)
        self.top = _rgba(L["top"])
        self.topH = 0 if self.top is None else self.top.shape[0]
        self.bot = _rgba(L["bottom"])
        self.botH = 0 if self.bot is None else self.bot.shape[0]
        self.view = H - self.topH
        srcs = variants or [L["scroll"]]
        self.scr = []
        for a in srcs:
            t = torch.from_numpy(np.ascontiguousarray(a[..., :3])).to(DEV).float()
            pad = bg.view(1, 1, 3).expand(PAD, W, 3)
            self.scr.append(torch.cat([pad, t, pad, bg.view(1, 1, 3).expand(max(0, self.view - t.shape[0]) + 2, W, 3)], 0))
        self.h = srcs[0].shape[0]
        self.M = max(0.0, self.h - self.view)
        if self.M < 6:
            self.M = 0.0
        if self.bar:
            x, y, w, h = (v * DSF for v in self.bar)
            self.bar_px = (x, y, w, h)

    def frame(self, y: float, done: int = 0, q: float | None = None, hl: tuple | None = None) -> torch.Tensor:
        src = self.scr[min(done, len(self.scr) - 1)]
        yi = math.floor(y)
        f = y - yi
        a = PAD + yi
        rows = src[a:a + self.view + 1]
        body = rows[:-1] * (1 - f) + rows[1:] * f if f > 1e-3 else rows[:-1]
        out = torch.empty((H, W, 3), dtype=torch.float32, device=DEV)
        out[self.topH:] = body
        if self.top is not None:
            out[:self.topH] = self.bg
            _over(out, self.top, 0)
        if q is not None and self.bar:
            _bar(out, self.bar_px, q, self.topH - y)
        if hl is not None:
            _dim(out, hl)
        if self.bot is not None:
            _over(out, self.bot, H - self.botH)
        return out


def _over(out: torch.Tensor, rgba: torch.Tensor, y0: int, x0: int = 0) -> None:
    h, w = rgba.shape[:2]
    a = rgba[..., 3:4].float() / 255
    reg = out[y0:y0 + h, x0:x0 + w]
    reg.mul_(1 - a).add_(rgba[..., :3].float() * a)


def _bar(out: torch.Tensor, b: tuple, q: float, dy: float) -> None:
    """Заливка полосы прогресса (капсула, сглаженные края) по q ∈ [0, 1]."""
    x, y, w, h = b
    y += dy
    r = h / 2
    fw = max(h, w * q)
    y0, y1, x0, x1 = int(y) - 1, int(y + h) + 2, int(x) - 1, int(x + fw) + 2
    yy = torch.arange(y0, y1, device=DEV).float().view(-1, 1) + 0.5
    xx = torch.arange(x0, x1, device=DEV).float().view(1, -1) + 0.5
    cx = xx.clamp(x + r, x + fw - r)
    d = torch.sqrt((xx - cx) ** 2 + (yy - (y + r)) ** 2)
    a = (r - d + 0.5).clamp(0, 1).unsqueeze(-1)
    reg = out[y0:y1, x0:x1]
    reg.mul_(1 - a).add_(torch.tensor(BRAND, device=DEV, dtype=torch.float32) * a)


def _dim(out: torch.Tensor, hl: tuple) -> None:
    x0, y0, x1, y1, rad, k = hl
    X0, Y0, X1, Y1 = max(0, int(x0)), max(0, int(y0)), min(W, int(math.ceil(x1))), min(H, int(math.ceil(y1)))
    if X1 <= X0 or Y1 <= Y0:
        return
    yy = torch.arange(Y0, Y1, device=DEV).float().view(-1, 1) + 0.5
    xx = torch.arange(X0, X1, device=DEV).float().view(1, -1) + 0.5
    cx = xx.clamp(x0 + rad, x1 - rad)
    cy = yy.clamp(y0 + rad, y1 - rad)
    d = torch.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    m = (rad - d + 0.5).clamp(0, 1) if rad > 0 else torch.ones_like(d)
    out[Y0:Y1, X0:X1] *= (1 - k * m).unsqueeze(-1)


# ---------------- план ролика ----------------
def _stem(src: str) -> str | None:
    m = re.search(r"(I\d{3})", src or "")
    return m.group(1) if m else None


def visible(scr: Screen, tp: dict, y: float, ymin: float = 0.0) -> tuple | None:
    x, ty, w, h = (v * DSF for v in tp["r"])
    if tp["layer"] == "scroll":
        sy, lo, hi = scr.topH + ty - y, scr.topH, H - scr.botH
    elif tp["layer"] == "top":
        sy, lo, hi = ty, 0, scr.topH
    else:
        sy, lo, hi = H - scr.botH + ty, H - scr.botH, H
    m = 8 if tp["layer"] == "scroll" else -2
    top_, bot_ = max(lo + m, ymin), hi - m
    seen = min(sy + h, bot_) - max(sy, top_)                 # видимая часть цели (ниже полосы текста)
    need = h if h < 400 else max(0.6 * h, 400)               # большую карточку тапают и когда она видна наполовину
    if w > 0 and seen >= need - 0.5 and sy + h * 0.25 >= top_:
        return (x, sy, x + w, sy + h, tp["rad"] * DSF)
    return None


def anim_curve(rng: random.Random, n: int) -> list[float]:
    """Прогресс анализа: рывками с остановками, 100 % за ~0,2 с до конца."""
    end = max(2, n - 6)
    k = rng.randint(3, 5)
    ts = sorted(rng.uniform(0.1, 0.9) for _ in range(k))
    vs = sorted(rng.uniform(0.12, 0.92) for _ in range(k))
    kt, kv = [0.0] + ts + [1.0], [0.04] + vs + [1.0]
    out = []
    for i in range(n):
        u = min(1.0, i / end)
        j = max(0, min(len(kt) - 2, next((m for m in range(len(kt) - 1) if kt[m] <= u <= kt[m + 1]), len(kt) - 2)))
        s = (u - kt[j]) / max(1e-6, kt[j + 1] - kt[j])
        s = 0.5 - 0.5 * math.cos(math.pi * s)
        out.append(kv[j] + (kv[j + 1] - kv[j]) * s)
    return out


def _done(q: float) -> int:
    return sum(q >= t for t in (0.22, 0.47, 0.72, 0.985))


def ease_push(p: float) -> float:
    return 1 - (1 - p) ** 3.2


def screencast(R: S.Renderer, rng: random.Random, flow: str, na: int, ymin: float, ctx: dict) -> tuple[list, list]:
    """Кадры записи экрана (na штук): экраны (слои на видеокарте), скролл, тапы ниже ymin, переходы."""
    steps = FLOWS[flow]
    frames: list[tuple] = []
    prev: tuple | None = None          # (screen, состояние последнего кадра)
    tr = None
    info = []
    for si, st in enumerate(steps):
        if "tr" in st:
            tr = st["tr"]
            continue
        kind = st["k"]
        last = si == len(steps) - 1
        d = S.data(kind, rng, ctx)
        d["nostatus"] = True
        if kind in ("analyzing", "searching"):
            d["p"] = 0
            variants = []
            for k in range(5):
                L = R.render(kind, {**d, "done": k})
                variants.append(L["scroll"])
            scr = Screen(kind, L, white=(kind == "analyzing"), variants=variants)
        else:
            L = R.render(kind, d)
            scr = Screen(kind, L, white=False)
        info.append(kind if kind not in ("item", "howto") else f"{kind}:{d.get('item')}")
        st0 = (0.0, 0, None if kind not in ("analyzing", "searching") else 0.0)   # y, done, q
        # переход от прошлого экрана
        if prev is not None:
            pa, sa = prev
            if tr == "tab":
                pass
            else:
                nt = round((0.42 if tr == "push" else 0.3) * FPS)
                for i in range(1, nt + 1):
                    p = i / nt
                    frames.append(("T", tr, (pa, *sa), (scr, *st0), ease_push(p) if tr == "push" else 0.5 - 0.5 * math.cos(math.pi * p)))
        left = na - len(frames)
        # сам экран
        if "anim" in st:
            n_a = round(rng.uniform(*st["anim"]) * FPS)
            qs = anim_curve(rng, n_a)
            for q in qs:
                frames.append(("S", scr, 0.0, _done(q) if q < 0.985 else 4, q, None))
            prev = (scr, (0.0, 4, 1.0))
            continue
        sc = Scroll(scr.M)
        if last:
            browse(sc, rng, max(0.5, left / FPS), scr.view)
            ys = sc.ys
        else:
            if "browse" in st:
                browse(sc, rng, rng.uniform(*st["browse"]), scr.view)
                if st.get("top") and sc.y > 2:
                    sc.rest()
                    sc.coast(rng.uniform(0.15, 0.35))
                    sc.flick(rng, -(sc.y + rng.uniform(250, 650)))
            else:
                sc.coast(rng.uniform(*st["still"]))
            sc.settle(rng)
            sc.coast(rng.uniform(0.12, 0.25))
            kind_t, idx = st["tap"]
            cand = []
            for tp in scr.taps:
                if tp["k"] != kind_t or (idx is not None and tp["i"] != idx):
                    continue
                box = visible(scr, tp, sc.y, ymin)
                if box:
                    cand.append((tp, box))
            if kind_t in ("cell", "prod"):
                main = [c for c in cand if _stem(c[0]["src"]) in S.HERO]
                cand = main or cand
            if not cand:                                   # цель уехала — назад к началу и тап
                sc.flick(rng, -(sc.y + 400))
                sc.rest()
                sc.coast(0.2)
                cand = [(tp, visible(scr, tp, sc.y, ymin)) for tp in scr.taps
                        if tp["k"] == kind_t and (idx is None or tp["i"] == idx) and visible(scr, tp, sc.y, ymin)]
            if not cand:
                raise RuntimeError(f"{flow}: нет цели {kind_t} на {kind}")
            tp, box = rng.choice(cand)
            stem = _stem(tp["src"])
            if kind_t in ("cell", "prod") and stem:
                ctx["item"] = stem
                ctx["pct"] = rng.choice(range(64, 97))
            if kind_t == "feat" and idx == 0:
                ctx["item"] = d["f1"]                 # ищем ту вещь, что на карточке Find Similar
            if kind_t == "feat" and idx == 3:
                ctx["photo"] = d["f4"]                # анализ — того же фото, что на карточке Style Check
            ys = sc.ys
            hl_from = len(ys) - 1
            sc.coast(0.13)
            ys = sc.ys
        nfr = left if last else int(math.ceil(len(ys) / 1000 * FPS))
        for k in range(nfr):
            y = ys[min(len(ys) - 1, int(round(k * 1000 / FPS)))]
            hl = None
            if not last and k * 1000 / FPS >= hl_from:
                rad = box[4]
                hl = (*box[:4], rad, 0.07 if kind_t == "cell" else 0.1)
                hl = None if kind_t == "tab" else hl
            frames.append(("S", scr, y, 0, None, hl))
        prev = (scr, (ys[-1], 0, None))
        if len(frames) >= na - 36 and not last:
            raise RuntimeError(f"{flow}: не хватает времени ({len(frames)} кадров до последнего экрана)")
    frames = frames[:na]
    if len(frames) != na:
        raise RuntimeError(f"кадров записи экрана {len(frames)} ≠ {na}")
    return frames, info


def ios_status(time_: str, white: bool, bell: bool, rec: bool = True, h: int = 127, cy: int = 76) -> np.ndarray:
    """Строка состояния iOS: значки сети/LTE/батареи вырезаны с настоящего скриншота iPhone (downloads/1329/inspoy,
    output/_work/2534/sb), время — Inter SemiBold в красной капсуле записи экрана. white — на тёмном фото."""
    from PIL import Image, ImageDraw, ImageFont
    sb = WORK / "sb"
    img = Image.new("RGBA", (W * 4, h * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(ROOT / "fonts" / "inter" / "Inter-SemiBold.ttf"), 47 * 4)
    x0 = 111 * 4
    bb = d.textbbox((0, 0), time_, font=f, anchor="ls")
    tw, capt = bb[2] - bb[0], -bb[1]
    if rec:
        ph, px_ = 54 * 4, 19 * 4
        d.rounded_rectangle((x0 - px_, cy * 4 - ph / 2, x0 + tw + px_, cy * 4 + ph / 2), radius=ph / 2, fill=(255, 59, 48, 255))
    d.text((x0, cy * 4 + capt / 2), time_, font=f, anchor="ls",
           fill=(255, 255, 255, 255) if (white or rec) else (0, 0, 0, 255))
    img = img.resize((W, h), Image.LANCZOS)

    def put(name: str, x: int) -> None:
        g = Image.open(sb / f"{name}.png").convert("RGBA")
        if white:
            a = np.asarray(g).copy()
            body_ = np.load(sb / "bat_body.npy") > 0.5 if name == "bat" else np.zeros(a.shape[:2], bool)
            a[..., :3] = np.where(body_[..., None], a[..., :3], 255)
            g = Image.fromarray(a, "RGBA")
        img.alpha_composite(g, (x, cy - g.height // 2))
    if bell:
        put("bell", int(round(111 + tw / 4 + (29 if rec else 6))))
    put("right", 761)
    put("bat", 913)
    return np.asarray(img)


def make(R: S.Renderer, n: int, flow: str, ti: int, mo: str, ri: int, seed: int = 25340) -> dict:
    """План ролика: реакция (лицо UGC 2395) + запись экрана Inspoy + полоса текста D на весь ролик."""
    rng = random.Random(seed * 1000 + n)
    hh, mm = rng.choice([7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]), rng.randrange(60)
    ctx = dict(time=f"{hh}:{mm:02d}", coins=rng.choice(range(120, 990, 10)), bat=round(rng.uniform(0.35, 0.95), 2),
               me=rng.choice(S.LOOKS), season=rng.choice(S.SEASONS))
    nr, na, nr2 = SEG[mo]
    ymin = B95.block_bottom(ti, "D") + 24                     # тап — только ниже полосы текста
    scr_frames, info = screencast(R, rng, flow, na, ymin, ctx)
    rk, r0, _ = B95.T.REACT[ri]
    rlen = B95.T.B_len(rk)
    rs = round(max(0.0, min(r0 + rng.uniform(-0.08, 0.12), rlen - nr / FPS - 0.3)), 3)
    rz, flip = round(rng.uniform(1.0, 1.08), 3), rng.random() < 0.5
    reacts = [dict(rk=rk, rs=rs, rz=rz, cy=0.5, flip=flip, n=nr, at=0.0)]
    if nr2:
        late = rs + 8.0
        rs2 = round(min(late if late + 1.65 <= rlen else rs + 2.1, rlen - 1.7), 3)
        reacts.append(dict(rk=rk, rs=rs2, rz=round(min(1.35, rz + 0.1), 3), cy=0.47, flip=flip, n=nr2, at=(NF - nr2) / FPS))
    xu = XU if mo == "B" else 0
    frames: list[tuple] = [("R", 0, k) for k in range(nr - xu)]
    for k in range(xu):                                       # B: запись экрана въезжает снизу, лицо уходит вверх
        frames.append(("U", 0, nr - xu + k, scr_frames[k], ease_push((k + 1) / (xu + 1))))
    frames += scr_frames[xu:]
    frames += [("R", 1, k) for k in range(nr2)]
    if len(frames) != NF:
        raise RuntimeError(f"кадров {len(frames)}")
    bell = rng.random() < 0.35
    st_layers = {w: _rgba(ios_status(ctx["time"], w, bell)) for w in (False, True)}
    png, bx, by = B95.layer(ti, "D")
    bd = dense_band(png)
    t = np.where(((bd[..., :3].min(-1) > 200) & (bd[..., 3] > 200)).any(1))[0]      # строки текста
    y0, y1 = max(0, t.min() - BAND_PAD), min(bd.shape[0], t.max() + 1 + BAND_PAD)   # поля сверху и снизу равные
    bd, by = bd[y0:y1], by + y0
    band = _rgba(bd)
    return dict(n=n, flow=flow, ti=ti, mo=mo, ri=ri, frames=frames, status=st_layers, band=band, bx=bx, by=by,
                reacts=reacts, ctx=ctx, screens=info, track=rng.choice(TRACKS), moff=round(rng.uniform(0, 20), 2),
                react_end=(nr - xu / 2) / FPS)


BAND_PAD = 24     # поле полосы над верхом букв и под низом (юзер 21.12: лишний отступ сверху — убрать)
BAND_A = 0.86     # полоса D 2395 (α 0,65) плотнее: сквозь полупрозрачную полосу просвечивали надписи приложения — каша


def dense_band(png: Path, a0: float = 165 / 255, a1: float = BAND_A, ink: float = 18.0) -> np.ndarray:
    """Полоса D той же вёрстки, но плотнее: пересчёт альфы (текст и эмодзи — как были, фон полосы a0 → a1)."""
    from PIL import Image
    x = np.asarray(Image.open(png).convert("RGBA")).astype(np.float32)
    a = x[..., 3:] / 255
    pm = x[..., :3] * a
    t = np.clip((a - a0) / (1 - a0), 0, 1)                 # доля текста/эмодзи в пикселе
    band = a > 0.5 * a0
    a2 = np.where(band, t + (1 - t) * a1, a)
    pm2 = np.where(band, pm - (1 - t) * a0 * ink + (1 - t) * a1 * ink, pm)
    c2 = np.where(a2 > 1e-4, pm2 / np.maximum(a2, 1e-4), 0)
    return np.dstack([c2, a2 * 255]).round().clip(0, 255).astype(np.uint8)


def screen_rgb(V: dict, fr: tuple) -> torch.Tensor:
    if fr[0] == "S":
        _, scr, y, done, q, hl = fr
        out = scr.frame(y, done, q, hl)
        white = scr.white
    else:
        _, mode, A, B_, p = fr
        fa = A[0].frame(A[1], A[2], A[3])
        fb = B_[0].frame(B_[1], B_[2], B_[3])
        if mode == "fade":
            out = fa * (1 - p) + fb * p
        else:
            out = torch.empty_like(fa)
            sa = int(round(0.3 * W * p))
            xb = int(round(W * (1 - p)))
            out[:, :W - sa] = fa[:, sa:] * (1 - 0.12 * p)
            if sa:
                out[:, W - sa:] = fa[:, -1:] * (1 - 0.12 * p)
            sw = 36
            if xb > 0:
                g = torch.linspace(0, 1, min(sw, xb), device=DEV).view(1, -1, 1)
                out[:, xb - g.shape[1]:xb] *= 1 - 0.22 * (1 - p) * g
            out[:, xb:] = fb[:, :W - xb]
        white = (A[0] if p < 0.5 else B_[0]).white
    _over(out, V["status"][white], 0)
    return out


def compose(V: dict, fr: tuple, RF: list) -> torch.Tensor:
    if fr[0] == "R":
        out = RF[fr[1]][fr[2]].to(DEV, non_blocking=True).float()
    elif fr[0] == "U":
        _, j, k, sf, e = fr
        a = RF[j][k].to(DEV, non_blocking=True).float()
        b = screen_rgb(V, sf)
        off = max(1, min(H - 1, int(round(H * e))))
        out = torch.empty_like(b)
        out[:H - off] = a[off:]
        out[H - off:] = b[:off]
    else:
        out = screen_rgb(V, fr)
    _over(out, V["band"], V["by"], V["bx"])
    return out


def react_frames(r: dict) -> torch.Tensor:
    """Кадры реакции: h264_cuvid режет/масштабирует в распаковщике → обычная память (rgb24, BT.709) → torch (CPU)."""
    rp = str(B95.PX / f"{r['rk']}.mp4")
    vf = ("hflip," if r["flip"] else "") + "scale=in_color_matrix=bt709:in_range=tv,format=rgb24"
    if DEV == "cuda":
        ins = B95.T.gin(rp, r["rz"], r["cy"], r["rs"], r["n"] / FPS + 0.5)
    else:                     # ноутбук (Intel): распаковка процессором, тот же кроп/масштаб первым фильтром
        cw, ch = G._even(W / r["rz"]), G._even(H / r["rz"])
        x, y = (W - cw) // 2, int(min(max(H * r["cy"] - ch / 2, 0), H - ch)) // 2 * 2
        ins = ["-ss", f"{r['rs']:.3f}", "-t", f"{r['n'] / FPS + 0.5:.3f}", "-i", rp]
        vf = f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos," + vf
    cmd = ["ffmpeg", "-v", "error", *ins, "-vf", vf,
           "-frames:v", str(r["n"]), "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, capture_output=True, timeout=120)
    a = np.frombuffer(raw.stdout, np.uint8)
    if a.size != r["n"] * H * W * 3:
        raise RuntimeError(f"реакция {r['rk']}@{r['rs']}: {a.size // (H * W * 3)} кадров из {r['n']} "
                           f"{raw.stderr.decode(errors='replace')[-200:]}")
    return torch.from_numpy(a.reshape(r["n"], H, W, 3).copy()).pin_memory() if DEV == "cuda" else \
        torch.from_numpy(a.reshape(r["n"], H, W, 3).copy())


def to_nv12(rgb: torch.Tensor) -> torch.Tensor:
    R, G_, B = rgb.unbind(-1)
    Y = 16 + 0.18259 * R + 0.61423 * G_ + 0.06201 * B
    s = F.avg_pool2d(rgb.permute(2, 0, 1)[None], 2)[0]
    r, g, b = s
    U = 128 - 0.10064 * r - 0.33857 * g + 0.43922 * b
    Vv = 128 + 0.43922 * r - 0.39894 * g - 0.04027 * b
    uv = torch.stack([U, Vv], -1).reshape(H // 2, W)
    return torch.cat([Y, uv], 0).round_().clamp_(0, 255).to(torch.uint8)


def thumb(rgb: torch.Tensor) -> torch.Tensor:
    return F.interpolate(rgb.permute(2, 0, 1)[None], size=(96, 54), mode="area")[0].permute(1, 2, 0)


def render(V: dict, dest: Path) -> dict:
    import build_inspoy_what as B
    RF = [react_frames(r) for r in V["reacts"]]
    mp = MUSIC / V["track"]
    ins, af, mix = [], "", []
    k = 1
    for j, r in enumerate(V["reacts"]):
        rp = str(B95.PX / f"{r['rk']}.mp4")
        if not B.has_audio(rp):
            continue
        d = V["react_end"] if j == 0 else r["n"] / FPS
        g = B.gain(rp, r["rs"], d, -12.5, -12, 8)
        ins += ["-ss", f"{r['rs']:.3f}", "-t", f"{d + 0.3:.3f}", "-i", rp]
        af += (f"[{k}:a]atrim=0:{d:.3f},asetpts=PTS-STARTPTS,volume={g:.2f}dB,afade=t=in:d=0.03,"
               f"afade=t=out:st={d - 0.06:.3f}:d=0.06,adelay={int(r['at'] * 1000)}:all=1[r{j}];")
        mix.append(f"[r{j}]")
        k += 1
    gm = B.gain(str(mp), V["moff"], 8.0, -14.5, -22, 14)
    ins += ["-ss", f"{V['moff']:.2f}", "-t", "10.6", "-i", str(mp)]
    af += (f"[{k}:a]atrim=0:10,asetpts=PTS-STARTPTS,volume={gm:.2f}dB,afade=t=in:d=0.15,"
           f"afade=t=out:st=9.5:d=0.5[ma];")
    mix.append("[ma]")
    af += (f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=longest,atrim=0:10,"
           f"alimiter=limit=0.89:level=false,aresample=48000[a]")
    dest.parent.mkdir(parents=True, exist_ok=True)
    from core.farm_node import local_dir
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}.part.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "nv12", "-s", f"{W}x{H}", "-framerate", str(FPS),
           "-i", "-", *ins, "-filter_complex", af, "-map", "0:v", "-map", "[a]", *G.NVENC,
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", "10", *G.CLEAN, str(tmp)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    thumbs = []
    with torch.no_grad():
        for k0 in range(0, NF, 10):
            batch = []
            for fr in V["frames"][k0:k0 + 10]:
                rgb = compose(V, fr, RF).clamp_(0, 255)
                thumbs.append(thumb(rgb))
                batch.append(to_nv12(rgb))
            p.stdin.write(torch.stack(batch).cpu().numpy().tobytes())
    p.stdin.close()
    err = p.stderr.read().decode(errors="replace")
    if p.wait() != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg: {err[-400:]}")
    own = torch.stack(thumbs).round().clamp(0, 255).cpu().numpy().astype(np.int16)
    chk = check(tmp, own)
    if chk["bad"]:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"проверка: {chk}")
    import build_2127_motion as M2
    M2.put(tmp, dest)
    return chk


def check(path: Path, own: np.ndarray) -> dict:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(path), "-vf",
                          "scale=54:96:flags=area:in_color_matrix=bt709:in_range=tv",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    bad = []
    if len(fr) != NF:
        bad.append(f"кадров {len(fr)}")
    n = min(len(fr), len(own))
    mae = np.abs(fr[:n].astype(np.int16) - own[:n]).mean(axis=(1, 2, 3))
    worst = int(mae.argmax()) if n else -1
    if n and mae.max() > 7:
        bad.append(f"кадр {worst} ≠ плана ({mae.max():.1f})")
    bf = G.bad_frames_arr(fr)
    if bf:
        bad.append(f"bad_frames {bf[:5]}")
    return dict(bad=bad, mae=round(float(mae.max()) if n else -1, 2))


def loud(path: Path) -> float:
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else 0.0


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    old = out / "_old"
    for f in list(out.glob("*.mp4")):
        old.mkdir(exist_ok=True)
        try:
            f.replace(old / f.name)
        except PermissionError:          # файл открыт (сайт/бот) — пусть останется, новые имена другие
            print(f"занят: {f.name}", flush=True)
    ver = time.strftime("%H%M")
    subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tests_tab.py"), "checking", "2534"], cwd=ROOT)
    R = S.Renderer()
    plan = [(0, "check", 0, "A"), (1, "ward", 3, "B"), (2, "similar_item", 5, "C"), (3, "color_peek", 7, "A"),
            (4, "check_peek", 11, "B"), (5, "ward2", 12, "C"), (6, "similar", 1, "A"), (7, "color", 9, "B")]
    for n, flow, ti, mo in plan:
        t0 = time.time()
        ok = B95.react_ok(ti, "D")
        V = make(R, n, flow, ti, mo, ok[n % len(ok)])
        dest = out / f"2534_{n + 1}_{mo}_{flow}_{ver}.mp4"
        chk = render(V, dest)
        print(f"{dest.name}: {time.time() - t0:.1f} с, текст {ti}, реакция {V['reacts'][0]['rk']}@{V['reacts'][0]['rs']}, "
              f"экраны {V['screens']}, сверка {chk['mae']}, {loud(dest):.1f} LUFS", flush=True)
        del V
        torch.cuda.empty_cache()
    R.close()
    return 0


TOTAL = 200
OUT = ROOT / "output" / "2534_inspoy_TT_200"


def spec(n: int) -> tuple[str, int, str, int]:
    """Сценарий — по кругу 8 видов; история 2395 — по кругу 15; монтаж A/B/C меняется на каждом круге историй;
    лицо — по кругу тех, что ниже полосы текста."""
    ti = n % len(B95.TEXTS)
    mo = MONT[(n // len(B95.TEXTS)) % len(MONT)]
    ok = B95.react_ok(ti, "D")
    return FLOW_ORDER[n % len(FLOW_ORDER)], ti, mo, ok[(n // len(B95.TEXTS)) % len(ok)]


def worker(wid: int) -> int:
    from core.farm_node import Claims, Progress
    cl = Claims(WORK / "claims" / "tt200")
    pr = Progress("build_2534.py")
    OUT.mkdir(parents=True, exist_ok=True)
    R = S.Renderer()
    order = list(range(TOTAL))
    random.Random(wid).shuffle(order) if wid else None
    made = 0
    for n in order:
        key = f"n{n:03d}"
        dest = OUT / f"2534_inspoy_{n + 1:03d}_1.mp4"
        if dest.exists() or not cl.take(key):
            continue
        flow, ti, mo, ri = spec(n)
        ok = False
        for att in range(3):
            try:
                V = make(R, n, flow, ti, mo, ri, seed=25340 + 7919 * att)
                chk = render(V, dest)
                ok = True
                break
            except Exception as e:  # noqa: BLE001
                print(f"{key} {mo} {flow} попытка {att + 1}: {e}", flush=True)
                if "не хватает времени" in str(e) or "нет цели" in str(e):
                    flow = SHORTER.get(flow, flow)
                torch.cuda.empty_cache() if DEV == "cuda" else None
        if ok:
            cl.done(key)
            made += 1
            done = len(list(OUT.glob("2534_inspoy_*_1.mp4")))
            pr("сборка 200 TT", done, TOTAL)
            print(f"{dest.name} {mo} {flow} текст {ti} сверка {chk['mae']}  всего {done}/{TOTAL}", flush=True)
        else:
            cl.drop(key)
    R.close()
    pr.close()
    print(f"готово этой копией: {made}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--worker", type=int, default=-1)
    a = ap.parse_args()
    if a.test:
        return test()
    if a.worker >= 0:
        return worker(a.worker)
    if a.batch:
        ps = []
        for k in range(a.jobs):
            ps.append(subprocess.Popen([sys.executable, "-X", "utf8", __file__, "--worker", str(k)],
                                       cwd=ROOT))
            time.sleep(1.5)
        return max(p.wait() for p in ps)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
