#!/usr/bin/env python3
"""POST-2552 Inspoy тренд «звезда в Inspoy» (Хелена Бонэм Картер) — 1000 TT + 1000 YT + 20 IG.

Референсы ТЗ (TikTok @victoria_200812):
  A — 7720689473343819041: её уличные фото сменяются каждые 0,6 с, кадр 3:4 (1080×1440) по центру 9:16 на чёрном,
      белый текст посередине;
  B — 7707958644599573792: сначала её видео (текст поверх), затем фото-образы.
Наши форматы:
  A — фото ХБК по 0,6 с (≈ 4,2 с) с текстом ТЗ → «загрузили в Inspoy»: запись экрана чата AI Stylist (фото + фраза из
      текста → «печатает» → ответ и карточка образа, листаются 3 образа). Экран Inspoy — тот же код, что 2534 (Geist/Martian,
      иконки APK, строка состояния iPhone с капсулой записи), уменьшен до 810×1440 в ту же рамку 3:4;
  B — её видео 3,6 с (кадр 4:3 по центру, текст поверх) → образы с Pinterest по 0,75 с в рамке 3:4 (приложение не
      показываем — ТЗ: «можно вообще не показывать прилу»).
Текст — 5 текстов ТЗ дословно, переносы по смыслу, TikTok Sans, белый с мягкой тенью, по центру кадра.
Музыка: TT/IG/YT — треки без Content ID (house/funk), громкость −14 LUFS.

  python build_2552_inspoy.py --test        → output/_work/2552/test (A ×3 + B ×3)
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS = 1080, 1920, 30
BY0, BY1 = 240, 1680                      # рамка 3:4 1080×1440 по центру
WORK = ROOT / "output" / "_work" / "2552"
DL = ROOT / "downloads" / "2552"
APP = WORK / "app"
CACHE = WORK / "cache"
FONT = ROOT / "assets" / "fonts" / "tiktoksans" / "TikTokSans16pt-SemiBold.otf"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
MUSIC = ["house_538759.mp3", "house_614889.mp3", "house_618587.mp3", "funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3"]

# ---- тексты ТЗ (дословно; переносы по смыслу)
TEXTS = [
    ["i asked inspoy to style", "helena bonham carter", "and said “whatever you do,", "don’t make her basic”"],
    ["uploaded", "helena bonham carter’s pic", "to inspoy and said", "“give her an outfit", "that comes with a backstory”"],
    ["i asked inspoy to dress", "helena bonham carter", "for brunch and said", "“she has a séance at noon”"],
    ["i gave inspoy one pic", "of helena bonham carter", "and said “lace, boots,", "and one thing that makes", "absolutely no sense”"],
    ["i let inspoy pick a fit", "for helena bonham carter", "and said “please respect", "her right to be overdressed", "at the grocery store”"],
]
TZ_RAW = [
    "i asked inspoy to style helena bonham carter and said “whatever you do, don’t make her basic”",
    "uploaded helena bonham carter’s pic to inspoy and said “give her an outfit that comes with a backstory”",
    "i asked inspoy to dress helena bonham carter for brunch and said “she has a séance at noon”",
    "i gave inspoy one pic of helena bonham carter and said “lace, boots, and one thing that makes absolutely no sense”",
    "i let inspoy pick a fit for helena bonham carter and said “please respect her right to be overdressed at the grocery store”",
]
CHAT = [   # (сообщение в чате Inspoy, ответ стилиста, название образа)
    ("style her. whatever you do, don’t make her basic", "Basic was never an option. Here’s her look:", "Not Basic"),
    ("give her an outfit that comes with a backstory", "Every piece here has a past. Here’s her look:", "The Heirloom"),
    ("dress her for brunch. she has a séance at noon", "Brunch first, séance after. Here’s her look:", "Séance Brunch"),
    ("lace, boots, and one thing that makes absolutely no sense", "Lace, boots, and a teacup brooch. Here’s her look:", "Lace & Boots"),
    ("pick a fit for her. please respect her right to be overdressed at the grocery store",
     "Respected. Aisle 5 isn’t ready. Here’s her look:", "Overdressed"),
]
for _t, _r in zip(TEXTS, TZ_RAW):
    assert " ".join(_t) == _r, (_t, _r)

# ---- отобранные кадры (номера на листах harvest_2552: label/10)
# убраны: 1/2/35/98 — надписи и водяные знаки, 102 = 96, 121 — сигарета
HBC = [12, 17, 18, 19, 22, 25, 30, 33, 34, 38, 39, 41, 42, 44, 47, 52, 57, 58, 60, 62, 63, 68, 69, 70, 71, 73, 76,
       77, 80, 82, 88, 89, 91, 92, 96, 97, 101, 103, 105, 106, 107, 110, 111, 113, 118, 119, 120, 122, 126, 127, 128,
       129, 133, 135, 137, 138, 139, 140, 142, 146, 147, 148]
LOOKS = [2, 11, 14, 22, 23, 28, 30, 31, 37, 48, 49, 50, 58, 61, 63, 64, 66, 71, 75, 76, 81, 82, 88, 89, 90, 92]
# видео ХБК (YouTube, чистые куски без титров/логотипов): (файл, начало, конец, кроп 4:3 по центру x (доля), y0 доля)
# Graham Norton (BBC, 2019): крупные планы ХБК одним дублем; кроп 1200×900 мимо логотипа BBC (лицо x≈1010, y≈450)
VIDS = [("lS10yR_zuio", a, b, 410, 60) for a, b in
        [(94.64, 101.28), (107.88, 114.24), (122.16, 135.0), (163.92, 174.24), (182.36, 191.32), (196.04, 202.04),
         (208.8, 215.16)]]
# Harper's Bazaar (2023, 1080p 25 к/с): крупные планы ХБК справа; кроп 840×630 (x ≥ 760 — без интервьюера и карточки BAZAAR),
# склейки и лицо — output/_work/2552/xo_shots.json; куски сужены там, где в кадр заходит рука/карточка/интервьюер (22.12)
VIDS += [("xoZVm4vwiEQ", a, b, x, y, 840) for a, b, x, y in
         [(0.0, 4.96, 824, 62), (8.72, 15.04, 818, 42), (19.96, 35.5, 760, 50), (51.08, 63.4, 892, 126), (63.4, 74.36, 822, 54),
          (74.36, 80.84, 932, 150), (82.0, 88.5, 890, 88), (94.4, 102.68, 884, 90), (102.68, 110.44, 908, 134),
          (117.0, 121.84, 760, 56), (127.48, 146.76, 806, 80), (146.76, 159.36, 818, 60), (159.36, 164.0, 830, 128)]]
VY = 690                                  # B: видео 1080×810 с y=690, текст над ним (лицо текстом не закрываем)
TXT_B = 445
TXT_A = 1030      # 22.12: фото после Flow — лица выше 850 (подбородок hbc_12), текст чуть ниже середины


# ---------------- подготовка кадров 3:4 ----------------
_SR = None


def to34(src: Path, out: Path, top_bias: float = 0.25, sr_below: int = 940) -> bool:
    """Фото → 1080×1440: кроп 3:4 (для вытянутых — срез в основном снизу: голова сверху остаётся). Мелкие (ширина
    кропа < 940) увеличиваются Real-ESRGAN на видеокарте (core/sr_esrgan), а не растягиваются."""
    global _SR
    if out.exists():
        return True
    im = Image.open(src).convert("RGB")
    w, h = im.size
    if min(w, h) < 300:
        return False
    if h / w > 4 / 3:
        nh = round(w * 4 / 3)
        y0 = round((h - nh) * top_bias)
        im = im.crop((0, y0, w, y0 + nh))
    else:
        nw = round(h * 3 / 4)
        x0 = (w - nw) // 2
        im = im.crop((x0, 0, x0 + nw, h))
    if im.width < sr_below:
        import torch
        from core.sr_esrgan import SR
        _SR = _SR or SR()
        a = torch.from_numpy(np.asarray(im).copy())[None]
        im = Image.fromarray(_SR.up(a, (1080, 1440))[0].cpu().numpy())
        torch.cuda.empty_cache()
    else:
        im = im.resize((1080, 1440), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=94)
    return True


def dhash(im: Image.Image) -> int:
    a = np.asarray(im.convert("L").resize((17, 16), Image.BILINEAR), np.int16)
    b = (a[:, 1:] > a[:, :-1]).flatten()
    return int("".join("1" if x else "0" for x in b), 2)


_CASC = None


def face_in_text(c: Path) -> bool:
    """Лицо на кадре 3:4 попадает в полосу текста (центр кадра 9:16, ±190 px) → фото не берём."""
    global _CASC
    import cv2
    if _CASC is None:
        _CASC = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    g = cv2.cvtColor(np.asarray(Image.open(c)), cv2.COLOR_RGB2GRAY)
    ty0, ty1 = H // 2 - 190 - BY0, H // 2 + 190 - BY0
    for x, y, w, h in _CASC.detectMultiScale(g, 1.1, 5, minSize=(50, 50)):
        if y < ty1 and y + h > ty0:
            return True
    return False


FLOW_DONE = DL / "flow_done"     # отредактированные во Flow (hbc_NN*, look_NN*): есть — берём только их


def flow_files(slot: str) -> list[Path]:
    d = FLOW_DONE / slot
    return sorted(p for p in d.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")) if d.exists() else []


def pool(slot: str, idx: list[int]) -> list[Path]:
    ff = flow_files(slot)
    if ff:
        files = dict(enumerate(ff))
        idx = list(files)
        cdir = CACHE / f"{slot}_flow"
    else:
        files = {int(p.name[:3]): p for p in (DL / slot).glob("*.jpg")}
        cdir = CACHE / slot
    out, seen = [], []
    for i in idx:
        p = files.get(i)
        if not p:
            continue
        c = cdir / f"{i:03d}_{p.stem[:20]}.jpg" if ff else cdir / f"{i:03d}.jpg"
        if not to34(p, c, 0.22 if slot == "hbc" else 0.35, 700 if ff else 940):   # после Flow чётко — Lanczos
            continue
        if slot == "hbc" and not ff and face_in_text(c):   # 8 фото после Flow юзер выбрал сам; лица — лист QA
            continue
        hsh = dhash(Image.open(c))
        if any(bin(hsh ^ s).count("1") < 40 for s in seen):
            continue
        seen.append(hsh)
        out.append(c)
    return out


# ---------------- текст ----------------
def px_all(limit: int = 780) -> int:
    """Один кегль на все тексты: самый крупный ≤ 60, при котором каждая строка ≤ limit px."""
    for px in range(60, 36, -1):
        f = ImageFont.truetype(str(FONT), px)
        if all(f.getlength(ln) <= limit for tx in TEXTS for ln in tx):
            return px
    return 36


@functools.lru_cache(maxsize=None)
def text_layer(k: int, px: int | None = None, cy: int = H // 2) -> np.ndarray:
    """RGBA 1080×1920: текст k с центром на высоте cy, белый + мягкая тень."""
    px = px or px_all()
    f = ImageFont.truetype(str(FONT), px)
    lines = TEXTS[k]
    lh = round(px * 1.22)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = round(cy - len(lines) * lh / 2)
    for ln in lines:
        tw = d.textlength(ln, font=f)
        assert tw <= 820, (ln, tw)
        d.text(((W - tw) / 2, y + f.getmetrics()[0]), ln, font=f, anchor="ls", fill=(255, 255, 255, 255),
               stroke_width=max(3, round(px * 0.08)), stroke_fill=(0, 0, 0, 255))   # юзер 22.12: чёрная обводка
        y += lh
    if bad := check_overlay(img):
        raise SystemExit(f"текст {k} вне безопасной зоны: {bad}")
    a = np.asarray(img).astype(np.float32)
    sh = Image.fromarray(a[..., 3].astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))
    s = np.asarray(sh).astype(np.float32) / 255 * 0.85
    s = np.roll(s, 3, axis=0)
    out = np.zeros_like(a)
    al = a[..., 3] / 255
    out[..., 3] = (al + s * (1 - al)) * 255
    out[..., :3] = a[..., :3] * (al / np.maximum(out[..., 3] / 255, 1e-6))[..., None]
    return out.clip(0, 255).astype(np.uint8)


def tight(rgba: np.ndarray) -> tuple[np.ndarray, int, int]:
    """RGBA во весь кадр → (кусок с непрозрачным, x, y): накладывать только его (в 5–10 раз быстрее)."""
    ys, xs = np.nonzero(rgba[..., 3])
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    return np.ascontiguousarray(rgba[y0:y1, x0:x1]), int(x0), int(y0)


def over(base: np.ndarray, rgba: np.ndarray, x: int = 0, y: int = 0) -> None:
    h, w = rgba.shape[:2]
    a = rgba[..., 3:4].astype(np.float32) / 255
    reg = base[y:y + h, x:x + w].astype(np.float32)
    base[y:y + h, x:x + w] = (reg * (1 - a) + rgba[..., :3].astype(np.float32) * a).astype(np.uint8)


# ---------------- экран чата Inspoy ----------------
class Chat:
    def __init__(self) -> None:
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.br = self.pw.chromium.launch(channel="msedge")
        self.pg = self.br.new_page(viewport={"width": 375, "height": 667}, device_scale_factor=1080 / 375)
        self.pg.goto((APP / "chat.html").as_uri())
        self.cdp = self.pg.context.new_cdp_session(self.pg)

    def render(self, d: dict) -> dict:
        return self.pg.evaluate("d => render(d)", d)

    def snap(self, **p) -> np.ndarray:
        """Кадр экрана 1080×1920: CDP-скриншот в масштабе 1080/375 (22.12: тот же кадр, что locator.screenshot, ×2 быстрее)."""
        import base64

        import cv2
        self.pg.evaluate("p => pose(p)", p)
        r = self.cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True,
                                                     "clip": {"x": 0, "y": 0, "width": 375, "height": 667, "scale": W / 375}})
        a = cv2.imdecode(np.frombuffer(base64.b64decode(r["data"]), np.uint8), cv2.IMREAD_COLOR)[:H, :, ::-1]
        if a.shape[:2] != (H, W):
            a = cv2.resize(a, (W, H), interpolation=cv2.INTER_AREA)
        return np.ascontiguousarray(a)

    def ribbon(self, **p) -> tuple[np.ndarray, dict]:
        """Лента сообщений целиком (без шапки/поля, фон ровный) → (кадр 1080×h, прямоугольники). Из неё собираются кадры
        прокрутки/проявления/листания сдвигом в numpy: 8 снимков на ролик вместо 57 (22.12, скорость партии)."""
        import base64

        import cv2
        self.pg.evaluate("p => pose(p)", {"ty": 0, **p})
        inf = self.pg.evaluate("() => cap(true)")
        hh = round(inf["h"] * W / 375)
        r = self.cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True, "captureBeyondViewport": True,
                                                     "clip": {"x": 0, "y": inf["top"], "width": 375, "height": inf["h"],
                                                              "scale": W / 375}})
        self.pg.evaluate("() => cap(false)")
        a = cv2.imdecode(np.frombuffer(base64.b64decode(r["data"]), np.uint8), cv2.IMREAD_COLOR)[:, :, ::-1]
        if a.shape[1] != W or abs(a.shape[0] - hh) > 1:
            a = cv2.resize(a, (W, hh), interpolation=cv2.INTER_AREA)
        return np.ascontiguousarray(a), inf

    def bottom(self) -> float:
        return float(self.pg.evaluate("() => document.getElementById('mi').getBoundingClientRect().bottom"))

    def top(self, i: int) -> float:
        return float(self.pg.evaluate("i => rowTop(i)", i))

    def shot(self, d: dict) -> np.ndarray:
        self.render(d)
        return self.snap()

    def close(self) -> None:
        self.br.close()
        self.pw.stop()


def status_bar(t: str) -> np.ndarray:
    import build_2534 as B34
    return B34.ios_status(t, False, False, rec=True)


def _io(x: float) -> float:          # плавно разогнаться и плавно остановиться
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def _out(x: float) -> float:
    return 1 - (1 - x) ** 3


def _swipe(x: float) -> float:       # палец тянет медленно (30 % времени — 12 % пути), отпустил — карточка доезжает сама
    return 0.12 * (x / 0.3) ** 2 if x < 0.3 else 0.12 + 0.88 * _out((x - 0.3) / 0.7)


CARD_IMW = 234                       # ширина картинки образа в chat.html (px экрана 375)


def _round_mask(w: int, h: int, r: int) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    cx = np.clip(xx, r, w - 1 - r)
    cy = np.clip(yy, r, h - 1 - r)
    return ((xx - cx) ** 2 + (yy - cy) ** 2 <= r * r)[..., None]


def app_frames(C: Chat, k: int, photo: Path, looks: list[Path], rng: random.Random) -> list[np.ndarray]:
    """Запись экрана чата, всё плавно, как живой человек (юзер 22.12: «резкий переход с нашего сообщения на ИИ»):
    набранное сообщение в поле → отправка: фото и сообщение выезжают снизу → «печатает…» → ответ приходит, лента
    плавно прокручивается вверх → листает 2 образа пальцем (медленный старт, доезд с торможением).
    Кадры движения собираются из снимков ленты сдвигом (тот же вид, что снимок каждого кадра, в 5 раз быстрее)."""
    msg, rep, title = CHAT[k]
    hh, mm = rng.choice([8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9]), rng.randrange(60)
    sb = status_bar(f"{hh}:{mm:02d}")
    coins = rng.choice(range(140, 990, 10))
    u = lambda p: p.resolve().as_uri()  # noqa: E731
    base = dict(coins=coins)
    lk = [u(p) for p in looks]
    s = W / 375
    m0, m1 = round(96 * s), round((667 - 86) * s)          # окно ленты (#msgs) в пикселях кадра
    fr: list[np.ndarray] = []

    def put(a: np.ndarray, n: int = 1) -> None:
        over(a, sb, 0, 0)
        fr.extend([a] * n)

    def comp(R: np.ndarray, ty: float) -> np.ndarray:  # лента R, низ у дна окна, сдвиг вниз на ty (px CSS)
        f = B0.copy()
        y = round((bot - R.shape[0] / s + ty) * s)
        d0, d1 = max(m0, y), min(m1, y + R.shape[0])
        if d1 > d0:
            f[d0:d1] = R[d0 - y:d1 - y]
        return f

    # 1) сообщение набрано в поле (0,33 с)
    C.render({**base, "draft": msg})
    put(C.snap(), 10)
    C.render(base)
    B0, bot = C.snap(), C.bottom()                         # пустая лента: шапка + поле, низ ленты
    # 2) отправка: фото + сообщение выезжают снизу (0,3 с) и стоят
    r = C.render({**base, "photo": u(photo), "msg": msg})
    hgt = r["h"] + 30
    Rs, _ = C.ribbon()
    for j in range(1, 10):
        put(comp(Rs, (1 - _out(j / 9)) * hgt))
    put(comp(Rs, 0), 11)
    # 3) «печатает…» (0,5 с)
    C.render({**base, "photo": u(photo), "msg": msg, "typing": True})
    t_old = C.top(1)
    Rt, _ = C.ribbon()
    put(comp(Rt, 0), 15)
    # 4) пришёл ответ: лента плавно едет вверх (0,6 с), ответ проявляется
    C.render({**base, "photo": u(photo), "msg": msg, "reply": rep, "looks": lk, "k": 0, "title": title})
    dy = t_old - C.top(1)
    R1, inf = C.ribbon(op=1, pg=0)
    R0, _ = C.ribbon(op=0, pg=0)
    R0f, R1f = R0.astype(np.float32), R1.astype(np.float32)
    for j in range(1, 19):
        op = min(1.0, j / 7)
        R = R1 if op >= 1 else (R0f + (R1f - R0f) * op).astype(np.uint8)
        put(comp(R, (1 - _io(j / 18)) * dy))
    put(comp(R1, 0), 20)
    # 5) листает образы пальцем: 0,4 с жест + 0,45 с смотрит
    Rp = [R1] + [C.ribbon(op=1, pg=g, sx=g * CARD_IMW)[0] for g in range(1, len(lk))]
    x0, y0, ww, wh = (round(v * s) for v in inf["im"])
    x0 = round(inf["im"][0] * s)
    mask = _round_mask(ww, wh, round(14 * s))
    win = lambda R: R[y0:y0 + wh, x0:x0 + ww]  # noqa: E731
    for tg in range(1, len(lk)):
        strip = np.concatenate([win(Rp[tg - 1]), win(Rp[tg])], axis=1)
        for j in range(1, 13):
            e = _swipe(j / 12)
            R = (Rp[tg] if e > 0.5 else Rp[tg - 1]).copy()
            off = min(ww, round(e * ww))
            R[y0:y0 + wh, x0:x0 + ww] = np.where(mask, strip[:, off:off + ww], win(R))
            put(comp(R, 0))
        put(comp(Rp[tg], 0), 14 if tg < len(lk) - 1 else 18)
    return fr


def box_frame(img34: np.ndarray) -> np.ndarray:
    f = np.zeros((H, W, 3), np.uint8)
    f[BY0:BY1] = img34
    return f


def app_in_box(scr: np.ndarray) -> np.ndarray:
    """Экран 1080×1920 → 810×1440 в рамку 3:4 по центру (в безопасной зоне по x 135–945)."""
    import cv2
    f = np.zeros((H, W, 3), np.uint8)
    f[BY0:BY1, 135:945] = cv2.resize(scr, (810, 1440), interpolation=cv2.INTER_AREA)
    return f


def video_frames(vid: tuple, rng: random.Random, n: int) -> list[np.ndarray]:
    """Кусок одного дубля (без склеек): кроп 4:3 (1200×900 или 840×630) → 1080×810, по центру по x, с y=VY."""
    name, t0, t1, x0, y0, *cw = vid
    cw = cw[0] if cw else 1200
    src = DL / "yt" / f"{name}.mp4"
    ss = rng.uniform(t0 + 0.15, max(t0 + 0.15, t1 - n / FPS - 0.2))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{ss:.3f}", "-i", str(src), "-frames:v", str(n),
                          "-vf", f"crop={cw}:{cw * 3 // 4}:{x0}:{y0},scale=1080:810:flags=lanczos,framerate=fps={FPS}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-fps_mode", "passthrough", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, 810, 1080, 3)
    out = []
    for fr in a:
        f = np.zeros((H, W, 3), np.uint8)
        f[VY:VY + 810] = fr
        out.append(f)
    if len(out) < n - 2:
        raise RuntimeError(f"{name} {ss:.2f}: {len(out)} кадров")
    while len(out) < n:
        out.append(out[-1])
    return out


# ---------------- звук и запись ----------------
def music(rng: random.Random, dur: float, dest: Path) -> Path:
    tr = NOCID / rng.choice(MUSIC)
    ss = rng.uniform(8, 40)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.2f}", "-t", f"{dur:.3f}", "-i", str(tr), "-af",
                    f"afade=t=out:st={dur - 0.35:.3f}:d=0.35,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100", "-ac", "2", str(dest)],
                   check=True)
    return dest


def encode(frames: list[np.ndarray], wav: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    import cv2
    # кадры в yuv420p переводит cv2 (0,8 мс/кадр, те же цвета, что swscale) — ffmpeg только кодирует (22.12, скорость)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(wav), "-map", "0:v", "-map", "1:a", *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-shortest",
           *G.CLEAN, str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    last, buf = None, b""
    for f in frames:
        if f is not last:                       # повторы одного кадра (фото, паузы) переводятся один раз
            last, buf = f, cv2.cvtColor(f, cv2.COLOR_RGB2YUV_I420).tobytes()
        p.stdin.write(buf)
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg")


def build(fmt: str, k: int, seed: int, out: Path, C: Chat | None, P: dict) -> None:
    rng = random.Random(seed)
    txt = tight(text_layer(k, cy=TXT_A))
    frames: list[np.ndarray] = []
    if fmt == "A":
        ph = rng.sample(P["hbc"], 7)
        for p in ph:
            f = box_frame(np.asarray(Image.open(p)))
            over(f, *txt)
            frames += [f] * 18
        looks = rng.sample(P["looks"], 3)
        for s in app_frames(C, k, rng.choice(ph), looks, rng):
            frames.append(app_in_box(s))
    else:
        txt = tight(text_layer(k, cy=TXT_B))
        vf = video_frames(rng.choice(VIDS), rng, 108)
        for f in vf:
            over(f, *txt)
        frames += vf
        for p in rng.sample(P["looks"], 8):
            frames += [box_frame(np.asarray(Image.open(p)))] * 22
    wav = out.with_suffix(".wav")
    music(rng, len(frames) / FPS, wav)
    encode(frames, wav, out)
    wav.unlink(missing_ok=True)


def test() -> int:
    t0 = time.time()
    P = {"hbc": pool("hbc", HBC), "looks": pool("looks", LOOKS)}
    print("фото ХБК:", len(P["hbc"]), "образов:", len(P["looks"]), flush=True)
    td = WORK / "test"
    td.mkdir(parents=True, exist_ok=True)
    C = Chat()
    plan = [("A", 0, 1), ("A", 2, 2), ("A", 3, 3), ("B", 1, 4), ("B", 4, 5), ("B", 0, 7)]   # B1 — Грэм Нортон, B2/B5 — Harper’s Bazaar
    for fmt, k, s in plan:
        out = td / f"{fmt}{k + 1}_{s}_2552.mp4"
        build(fmt, k, 25520 + s, out, C if fmt == "A" else None, P)
        print(out.name, f"{time.time() - t0:.0f} с", flush=True)
    C.close()
    return 0


# ---------------- партия: ПК + ноутбук, заявки на ролики ----------------
COUNTS = {"TT": 1000, "YT": 1000, "IG": 20}
FOLDER = {p: f"2552_inspoy_{p}_{c}" for p, c in COUNTS.items()}   # одна папка на площадку


def plan() -> list[dict]:
    rows = []
    for plat, c in COUNTS.items():
        for n in range(c):
            fmt = "A"                                   # юзер 22.12: «откажись от б концепции — чисто А»
            rows.append(dict(plat=plat, n=n, fmt=fmt, k=n % len(TEXTS),
                             seed=int(hashlib.md5(f"2552|{plat}|{n}".encode()).hexdigest()[:8], 16)))
    return sorted(rows, key=lambda r: ((r["n"] + 0.5) / COUNTS[r["plat"]], r["plat"]))


BENCH = Path(__import__("os").environ["B2552_BENCH"]) if __import__("os").environ.get("B2552_BENCH") else None   # замер скорости


def out_path(v: dict) -> Path:
    return (BENCH or ROOT / "output") / FOLDER[v["plat"]] / f"2552_inspoy_{v['plat'].lower()}_{v['n'] + 1:04d}_1.mp4"


_W: dict = {}


def _winit() -> None:
    import os

    import cv2
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    cv2.setNumThreads(1)                  # копий много: каждая — один поток (иначе 10 × 20 потоков дерутся за ядра)
    os.environ["GF_HWDEC"] = "1"          # проверка готового — распаковка видеодекодером, не процессором
    _W["P"] = {"hbc": pool("hbc", HBC), "looks": pool("looks", LOOKS)}
    try:
        _W["C"] = Chat()
    except Exception as e:  # noqa: BLE001  (нет браузера — эта копия собирает только B)
        print("чат не запустился, только B:", str(e)[-120:], flush=True)
        _W["C"] = None


def _wone(v: dict) -> int:
    from core.farm_node import Claims
    if v["fmt"] == "A" and _W["C"] is None:
        return 0
    cl = Claims((BENCH or WORK) / "claims")
    key = f"{v['plat']}_{v['n']:04d}"
    dest = out_path(v)
    if dest.exists() or not cl.take(key):
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.stem + ".part.mp4")
    for att in range(3):
        try:
            build(v["fmt"], v["k"], v["seed"] + 7919 * att, tmp, _W["C"] if v["fmt"] == "A" else None, _W["P"])
            bad = G.bad_frames(tmp)
            if bad:
                raise RuntimeError(f"плохие кадры {bad[:5]}")
            tmp.replace(dest)
            cl.done(key)
            return 1
        except Exception as e:  # noqa: BLE001
            print("ошибка", key, str(e)[-200:], flush=True)
            if v["fmt"] == "A":
                try:
                    _W["C"].close()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    _W["C"] = Chat()
                except Exception as e2:  # noqa: BLE001  (браузер не поднялся — заявку отдать, не держать)
                    print("чат не перезапустился:", str(e2)[-120:], flush=True)
                    _W["C"] = None
                    break
    tmp.unlink(missing_ok=True)
    cl.drop(key)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from concurrent.futures import ProcessPoolExecutor

    from core.farm_node import Claims, Progress
    rows = plan()
    if BENCH:
        rows = rows[:int(__import__("os").environ.get("B2552_N", "36"))]
    for k in range(len(TEXTS)):                      # проверка рамки текста до запуска
        text_layer(k, cy=TXT_A), text_layer(k, cy=TXT_B)
    P = {"hbc": pool("hbc", HBC), "looks": pool("looks", LOOKS)}   # кэш 3:4 (и SR) — один раз, до копий
    print("фото ХБК:", len(P["hbc"]), "образов:", len(P["looks"]), "| роликов:", len(rows), flush=True)
    cl = Claims((BENCH or WORK) / "claims")
    prog = Progress("build_2552_inspoy.py")
    t0, made = time.time(), 0
    with ProcessPoolExecutor(jobs, initializer=_winit) as ex:
        for r in ex.map(_wone, rows[::-1] if reverse else rows, chunksize=1):
            made += r
            if r and made % 25 == 0:
                print(f"  {made} готово здесь, {made / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
            prog("POST-2552 Inspoy селеба: сборка", len(list(cl.d.glob("*.done"))), len(rows))
    prog.close()
    print(f"эта машина собрала {made} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    if a.test:
        return test()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
