"""POST-2451 Nextale — 5 наших роликов 2365 (они клиенту понравились) с новым брендингом и CTA (ТЗ 18.12):
  v1 «search» — в конце вводим «nextale» в поисковик (поиск в стиле Google, без чужих логотипов) → результат nextale.com;
  v2 «logo+search» — логотип NEXTALE весь ролик + тот же поиск в конце (как делали для Dramifly);
  v3 «logo+cta» — логотип весь ролик, в конце «Watch the full series on NEXTALE» без поисковика.
Ролик = исходник nextale_2365_NN без старой карточки CTA (последние 2,0 с) + новая концовка. Логотип и значок — из SVG
с nextale.com (контуры перерисованы, файлов не скачивали).
  python build_2451_nextale.py  → output/2451_nextale_5/2451_nextale_<NN>_<вариант>.mp4"""
from __future__ import annotations

import functools
import math
import re
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402

WORK = ROOT / "output" / "_work" / "2451"
SRC = WORK / "src"                       # копии с NAS: \\192.168.11.87\Madi\nextale_2365_30\nextale_2365_01…05.mp4
OUT = ROOT / "output" / "2451_nextale_5"
W, H, FPS = 1080, 1920, 30
LOGO_Y = 204                             # логотип весь ролик: сверху по центру, выше хуков (296+), субтитры внизу
OLD_CTA = 2.0                            # CTA_D в build_2365_series.py — старая карточка в конце
RED, DARK, WHITE = (225, 29, 72), (27, 16, 48), (248, 250, 252)
FONT = "C:/Windows/Fonts/segoeui.ttf"
FONT_SB = "C:/Windows/Fonts/seguisb.ttf"
FONT_B = "C:/Windows/Fonts/segoeuib.ttf"

JOBS = [  # (исходник, вариант, вопрос из старой карточки)
    ("01", "logo_search", "Will she get it all back?"),
    ("02", "search", "What will he see next?"),
    ("03", "logo_cta", "What happens next?"),
    ("04", "logo_search", "Will they beg on their knees?"),
    ("05", "search", "Who will get fired now?"),
]

# ---------------- логотип NEXTALE (SVG с nextale.com, viewBox 0 0 187.5 46) ----------------
LOGO_VB = (187.5, 46.0)
LOGO_PATHS = [
    ("w", "m29.9 11.7v22.9h-4.6l-11.6-13.7v13.7h-5.3v-22.9h4.7l11.4 13.6v-13.6h5.4z"),
    ("w", "m55.6 30.2v4.4h-18.2v-22.9h17.8v4.3h-12.2v4.6h10.7v4.3h-10.7v5.1h12.6v0.2z"),
    ("r", "m62.4 11.5 12.2 11.4-12.2 11.7v-23.1z"),
    ("w", "m78 11.7h5.7l-7.2 10-3.7-3.3 4.6-6.7h0.6zm-1.9 12.4 7.7 10.4h-6.4l-4.9-7.1 3.6-3.3z"),
    ("w", "m94 16.1h-7.5v-4.4h20.1v4.5h-7.3v18.4h-5.3v-18.5z"),
    ("w", "m125.8 29.7h-10.7l-2.1 4.8h-5.9l10.4-22.8h5.7l10.4 22.9h-5.9l-1.9-4.9zm-1.8-4.1-3.6-8.6-3.6 8.6h7.2z"),
    ("w", "m138.5 11.7h5.4v18.4h12v4.5h-17.4v-22.9z"),
    ("w", "m179 30.2v4.4h-17.9v-22.9h17.8v4.3h-12v4.6h10.7v4.3h-10.9v5.1h12.3v0.2z"),
]


def svg_subpaths(d: str) -> list[list[tuple[float, float]]]:
    """Только относительные m/l/h/v/z (так записан логотип)."""
    toks = re.findall(r"[a-zA-Z]|-?\d*\.?\d+", d)
    subs, pts, cur, start, cmd, i = [], [], (0.0, 0.0), (0.0, 0.0), "", 0
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd == "z":
                subs.append(pts)
                pts, cur = [], start
            continue
        if cmd == "m":
            cur = (cur[0] + float(t), cur[1] + float(toks[i + 1]))
            start, pts, cmd = cur, [cur], "l"
            i += 2
        elif cmd == "l":
            cur = (cur[0] + float(t), cur[1] + float(toks[i + 1]))
            pts.append(cur)
            i += 2
        elif cmd == "h":
            cur = (cur[0] + float(t), cur[1])
            pts.append(cur)
            i += 1
        elif cmd == "v":
            cur = (cur[0], cur[1] + float(t))
            pts.append(cur)
            i += 1
        else:
            raise ValueError(cmd)
    if pts:
        subs.append(pts)
    return subs


def logo(width: int, letters=WHITE, mark=RED, shadow: float = 0.0) -> Image.Image:
    ss = 4
    k = width * ss / LOGO_VB[0]
    size = (int(LOGO_VB[0] * k), int(LOGO_VB[1] * k))
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    for col, d in LOGO_PATHS:
        m = Image.new("1", size, 0)
        for sp in svg_subpaths(d):                      # чётно-нечётное заполнение: «дырка» в A
            t = Image.new("1", size, 0)
            ImageDraw.Draw(t).polygon([(x * k, y * k) for x, y in sp], fill=1)
            m = ImageChops.logical_xor(m, t)
        img.paste(Image.new("RGBA", size, (*(letters if col == "w" else mark), 255)), (0, 0), m.convert("L"))
    img = img.resize((width, int(round(size[1] / ss))), Image.LANCZOS)
    if shadow > 0:
        pad = 24
        out = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
        a = Image.new("L", out.size, 0)
        a.paste(img.getchannel("A"), (pad, pad + 3))
        sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
        sh.putalpha(a.filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * shadow)))
        out.alpha_composite(sh)
        out.alpha_composite(img, (pad, pad))
        return out
    return img


def badge(width: int = 232) -> Image.Image:
    """Логотип на весь ролик: NEXTALE на тёмной плашке их цвета (#1B1030, 78 %) — читается и на белом слайме, и на тёмном кадре."""
    lg = logo(width)
    lg = lg.crop(lg.getbbox())                       # только буквы, без пустых полей SVG
    px, py = 24, 15
    w, h = lg.width + 2 * px, lg.height + 2 * py
    ss = 4
    m = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=h * ss // 2, fill=(*DARK, 200))
    out = m.resize((w, h), Image.LANCZOS)
    out.alpha_composite(lg, (px, py))
    return out


def icon(size: int) -> Image.Image:
    ss = 4
    s = size * ss
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=s * 16 // 64, fill=(*DARK, 255))
    d.polygon([(25 * s / 64, 18 * s / 64), (25 * s / 64, 46 * s / 64), (47 * s / 64, 32 * s / 64)], fill=(*RED, 255))
    return im.resize((size, size), Image.LANCZOS)


# ---------------- кадры концовок (v2 18.12: шрифт TikTok Sans, клавиатура, лист поиска, карточка-кнопка) ----------------
FT = ROOT / "assets" / "fonts" / "tiktoksans"


def tt(style: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FT / f"TikTokSans{style}.otf"), px)


def font(path: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px)


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def out3(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def back(x: float) -> float:
    x = min(1.0, max(0.0, x))
    c = 1.4
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def ctext(d: ImageDraw.ImageDraw, y: int, s: str, f, fill, stroke=0, sfill=(0, 0, 0)):
    w = d.textlength(s, font=f)
    d.text(((W - w) / 2, y), s, font=f, fill=fill, stroke_width=stroke, stroke_fill=sfill)


def wrap(d: ImageDraw.ImageDraw, s: str, f, maxw: int) -> list[str]:
    lines, cur = [], ""
    for w_ in s.split():
        t = (cur + " " + w_).strip()
        if d.textlength(t, font=f) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w_
    return lines + [cur]


def shadow_text(img: Image.Image, xy, s: str, f, fill=(255, 255, 255, 255), blur=10, alpha=170, off=4):
    """Белый текст с мягкой тенью (без обводки); тень считается в маленьком окне вокруг текста."""
    x0, y0, x1, y1 = ImageDraw.Draw(img).textbbox(xy, s, font=f)
    m = 3 * blur
    bx, by = int(x0) - m, int(y0) - m + off
    sh = Image.new("RGBA", (int(x1 - x0) + 2 * m, int(y1 - y0) + 2 * m), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((xy[0] - bx, xy[1] + off - by), s, font=f, fill=(0, 0, 0, alpha))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)), (max(0, bx), max(0, by)),
                        (max(0, -bx), max(0, -by)))
    ImageDraw.Draw(img).text(xy, s, font=f, fill=fill)


def magnifier(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, col=(112, 117, 122), w=5):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=col, width=w)
    a = math.radians(45)
    d.line((cx + r * math.cos(a), cy + r * math.sin(a), cx + r * 1.9 * math.cos(a), cy + r * 1.9 * math.sin(a)),
           fill=col, width=w + 1)


def mic(d: ImageDraw.ImageDraw, cx: float, cy: float, col=(95, 99, 104)):
    d.rounded_rectangle((cx - 9, cy - 22, cx + 9, cy + 6), radius=9, fill=col)
    d.arc((cx - 17, cy - 12, cx + 17, cy + 16), 0, 180, fill=col, width=4)
    d.line((cx, cy + 16, cx, cy + 24), fill=col, width=4)


@functools.lru_cache(maxsize=64)
def _shadow_small(w: int, h: int, radius: int, blur: int, alpha: int) -> Image.Image:
    m = 3 * blur
    sh = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m, m, m + w, m + h), radius=radius, fill=(0, 0, 0, alpha))
    return sh.filter(ImageFilter.GaussianBlur(blur))


def put_shadow(img: Image.Image, box, radius, blur=18, alpha=40, dy=6) -> None:
    """Мягкая тень под скруглённым прямоугольником (считается один раз на размер)."""
    x0, y0, x1, y1 = map(int, box)
    sh = _shadow_small(x1 - x0, y1 - y0, int(radius), blur, alpha)
    m = 3 * blur
    img.alpha_composite(sh, (x0 - m, y0 - m + dy))


QUERY = "nextale"
# v3 (юзер 18.12: «интерфейс не похож на настоящий … копируй их код буквально», «странный глич», «шрифт в аутро»):
#  главная Google и подсказки — снимки настоящей mobile-страницы google.com (output/_work/2451/g_capture.py, подсказки
#  заменены на наши); выдача — копия их вёрстки (web/serp.html, их Google Sans); строка состояния + Chrome — HTML;
#  вопрос и карточка NEXTALE — HTML/CSS, шрифт Bricolage Grotesque (как у заголовков nextale.com), кадр за кадром
#  (output/_work/2451/web_assets.py). Переходы без наложений: всё меняется сменой страницы, двигается только клавиатура.
G4 = WORK / "g4"
WEBD = WORK / "web"
TOP_H, PAGE_H = 284, 1408                       # строка состояния + адресная строка Chrome | страница | нижняя панель
BOT_Y = TOP_H + PAGE_H
Q_HOLD = 1.0                                    # юзер 18.12: кадр с вопросом «не успеваешь увидеть» → +1 с
OPEN_T, TAP_BOX, FOCUS_T = (x + Q_HOLD for x in (1.05, 1.55, 1.65))   # Chrome → касание поля → поиск на весь экран
T_K0, T_CH = 2.00 + Q_HOLD, 0.11                # ввод «nextale»
TAP_S, KB_DOWN, SERP_T = (x + Q_HOLD for x in (2.95, 3.02, 3.28))     # касание подсказки → клавиатура уходит → выдача
SCROLL0, SCROLL1, TAP_T, REVEAL = (x + Q_HOLD for x in (3.75, 4.30, 4.55, 4.70))
OUT_D = 2.7                                     # карточка NEXTALE (web/outro)
CTA_REVEAL = 1.0 + Q_HOLD                       # вариант logo_cta: вопрос → карточка
T_TYPE0, T_TAP1, T_TAP2 = T_K0, TAP_S, TAP_T    # для звука

KB_H = 690
KB_PAD = 180                                    # прозрачный запас сверху: всплывающая буква верхнего ряда
ACC_H = 121                                     # панель над клавиатурой (Done)
KB_TOP = H - KB_H - ACC_H
KEY_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
F_KEY = "C:/Windows/Fonts/segoeui.ttf"


def key_boxes() -> dict:
    """Координаты клавиш iOS-клавиатуры (относительно верха клавиатуры)."""
    gap, side, kh, rg, top = 12, 8, 120, 26, 18
    kw = (W - 2 * side - 9 * gap) / 10
    boxes = {}
    for r, row in enumerate(KEY_ROWS):
        y = top + r * (kh + rg)
        x = side + (r == 1) * (kw + gap) / 2 + (r == 2) * (1.5 * kw + 1.5 * gap)
        for ch in row:
            boxes[ch] = (x, y, x + kw, y + kh)
            x += kw + gap
    y2 = top + 2 * (kh + rg)
    boxes["shift"] = (side, y2, side + 1.3 * kw, y2 + kh)
    boxes["back"] = (W - side - 1.3 * kw, y2, W - side, y2 + kh)
    y3 = top + 3 * (kh + rg)
    boxes["123"] = (side, y3, side + 2.45 * kw, y3 + kh)
    boxes["search"] = (W - side - 2.45 * kw, y3, W - side, y3 + kh)
    boxes["space"] = (side + 2.45 * kw + gap, y3, W - side - 2.45 * kw - gap, y3 + kh)
    return boxes


KEYS = key_boxes()


@functools.lru_cache(maxsize=16)
def keyboard(pressed: str | None = None) -> Image.Image:
    """iOS-клавиатура + панель Done (web/ui_acc.png) с прозрачным запасом KB_PAD сверху."""
    kb = Image.new("RGBA", (W, KB_H), (209, 212, 218, 255))
    d = ImageDraw.Draw(kb)
    f_k, f_s = font(F_KEY, 60), font(F_KEY, 40)
    for k, (x0, y0, x1, y1) in KEYS.items():
        gray = k in ("shift", "back", "123")
        col = (0, 122, 255) if k == "search" else (171, 176, 186) if gray else (255, 255, 255)
        d.rounded_rectangle((x0, y0 + 3, x1, y1 + 3), radius=14, fill=(137, 139, 143))
        d.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=col)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if len(k) == 1:
            d.text((cx, cy - 6), k, font=f_k, fill=(0, 0, 0), anchor="mm")
        elif k == "shift":
            d.polygon([(cx, cy - 22), (cx - 22, cy + 2), (cx - 10, cy + 2), (cx - 10, cy + 20), (cx + 10, cy + 20),
                       (cx + 10, cy + 2), (cx + 22, cy + 2)], outline=(0, 0, 0), width=3)
        elif k == "back":
            d.polygon([(cx - 30, cy), (cx - 14, cy - 18), (cx + 26, cy - 18), (cx + 26, cy + 18), (cx - 14, cy + 18)],
                      outline=(0, 0, 0), width=3)
            d.line((cx - 4, cy - 8, cx + 12, cy + 8), fill=(0, 0, 0), width=3)
            d.line((cx - 4, cy + 8, cx + 12, cy - 8), fill=(0, 0, 0), width=3)
        else:
            d.text((cx, cy - 2), k, font=f_s, fill=(255, 255, 255) if k == "search" else (0, 0, 0), anchor="mm")
    gy = 630                                                       # нижняя полоса iPhone: эмодзи слева, микрофон справа
    d.ellipse((78 - 27, gy - 27, 78 + 27, gy + 27), outline=(80, 80, 85), width=4)
    d.ellipse((66, gy - 10, 72, gy - 2), fill=(80, 80, 85))
    d.ellipse((84, gy - 10, 90, gy - 2), fill=(80, 80, 85))
    d.arc((64, gy - 6, 92, gy + 16), 20, 160, fill=(80, 80, 85), width=4)
    mx = W - 78
    d.rounded_rectangle((mx - 10, gy - 28, mx + 10, gy + 6), radius=10, fill=(80, 80, 85))
    d.arc((mx - 20, gy - 16, mx + 20, gy + 16), 0, 180, fill=(80, 80, 85), width=4)
    d.line((mx, gy + 16, mx, gy + 26), fill=(80, 80, 85), width=4)
    d.rounded_rectangle((W / 2 - 184, KB_H - 22, W / 2 + 184, KB_H - 8), radius=7, fill=(0, 0, 0))
    full = Image.new("RGBA", (W, KB_PAD + ACC_H + KB_H), (0, 0, 0, 0))
    full.paste(Image.open(WEBD / "ui_acc.png").convert("RGBA"), (0, KB_PAD))
    full.paste(kb, (0, KB_PAD + ACC_H))
    if pressed:                                                    # всплывающая буква над клавишей, как в iOS
        x0, y0, x1, y1 = KEYS[pressed]
        y0, y1 = y0 + KB_PAD + ACC_H, y1 + KB_PAD + ACC_H
        bx0, bx1 = x0 - 16, x1 + 16
        sh = max(0.0, bx1 - (W - 6)) - max(0.0, 6 - bx0)          # крайние клавиши: пузырь внутрь экрана, как в iOS
        bx0, bx1 = bx0 - sh, bx1 - sh
        pop = Image.new("RGBA", full.size, (0, 0, 0, 0))
        pd = ImageDraw.Draw(pop)
        pd.rounded_rectangle((bx0, y0 - 150, bx1, y0 - 10), radius=22, fill=(0, 0, 0, 60))
        pd.rounded_rectangle((x0, y0 - 40, x1, y1), radius=14, fill=(0, 0, 0, 60))
        pop = pop.filter(ImageFilter.GaussianBlur(6))
        pd = ImageDraw.Draw(pop)
        pd.rounded_rectangle((bx0, y0 - 152, bx1, y0 - 16), radius=22, fill=(255, 255, 255, 255))
        pd.rounded_rectangle((x0, y0 - 40, x1, y1), radius=14, fill=(255, 255, 255, 255))
        pd.text(((bx0 + bx1) / 2, y0 - 90), pressed, font=font(F_KEY, 84), fill=(0, 0, 0), anchor="mm")
        full.alpha_composite(pop)
    return full


def fade(im: Image.Image, a: float) -> Image.Image:
    if a >= 1:
        return im
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v, a=max(0.0, a): int(v * a)))
    return im


@functools.lru_cache(maxsize=None)
def _png(path: str) -> Image.Image:
    return Image.open(path).convert("RGBA")


def web_seq(name: str, i: int, n_max: int) -> Image.Image:
    return _png(str(WEBD / name / f"f_{min(i, n_max - 1):03d}.png"))


def ui_layers():
    return _png(str(WEBD / "ui_top.png")), _png(str(WEBD / "ui_bot.png"))


def caret_geo() -> dict:
    """Каретка по настоящим снимкам: x — сразу за последней буквой в поле, высота — по буквам «nextale»."""
    out = {}
    for k in range(1, len(QUERY) + 1):
        a = np.asarray(Image.open(G4 / f"typed{k}.png").convert("L"))[:130, 100:900]
        ys, xs = np.where(a < 120)
        out[k] = (100 + xs.max() + 8, ys.min(), ys.max())
    y0 = min(v[1] for v in out.values())
    y1 = max(v[2] for v in out.values())
    a = np.asarray(Image.open(G4 / "typed1.png").convert("L"))[:130, 100:900]
    out[0] = (100 + np.where(a < 120)[1].min() - 4, y0, y1)
    return {k: (x, y0 - 10, y1 + 12) for k, (x, _, _) in out.items()}


def sugg_row_y() -> int:
    """Середина первой подсказки на снимке (по тексту под полем ввода)."""
    a = np.asarray(Image.open(G4 / f"typed{len(QUERY)}.png").convert("L"))[150:500, 130:800]
    ys = np.where((a < 120).any(1))[0]
    first = ys[ys < ys.min() + 80]
    return int(150 + (first.min() + first.max()) / 2)


def tap(img: Image.Image, xy, k: float) -> None:
    """Касание, как в записи экрана с «касаниями»: серый круг, гаснет за 0,3 с."""
    if not 0 <= k < 1:
        return
    r = 44 + 10 * out3(k)
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).ellipse((xy[0] - r, xy[1] - r, xy[0] + r, xy[1] + r), fill=(110, 110, 115, int(130 * (1 - ease(k)))))
    img.alpha_composite(ov)


def phone(page: Image.Image, kb_y: float | None = None, pressed: str | None = None, prog: float | None = None,
          scroll: int = 0) -> Image.Image:
    """Экран телефона: строка состояния + Chrome сверху, страница, нижняя панель Chrome; клавиатура поверх."""
    top, bot = ui_layers()
    im = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    im.paste(page.crop((0, scroll, W, scroll + PAGE_H)), (0, TOP_H))
    im.alpha_composite(top, (0, 0))
    im.alpha_composite(bot, (0, BOT_Y))
    if prog is not None and prog > 0:
        d = ImageDraw.Draw(im)
        d.rectangle((0, TOP_H - 6, int(W * min(1.0, prog)), TOP_H - 1), fill=(26, 115, 232))
    if kb_y is not None and kb_y < H:
        im.alpha_composite(keyboard(pressed), (0, int(kb_y) - KB_PAD))
    return im


def circle_reveal(a: Image.Image, b: Image.Image, cx: float, cy: float, k: float) -> Image.Image:
    if k <= 0:
        return a
    if k >= 1:
        return b
    r = 2300 * ease(k)
    m = Image.new("L", (W * 2 // 4, H * 2 // 4), 0)
    ImageDraw.Draw(m).ellipse(((cx - r) / 2, (cy - r) / 2, (cx + r) / 2, (cy + r) / 2), fill=255)
    m = m.resize((W, H), Image.BILINEAR)
    out = a.copy()
    out.paste(b, (0, 0), m)
    return out


def question_bg(last: Image.Image):
    blur = Image.eval(last.convert("RGB").filter(ImageFilter.GaussianBlur(30)), lambda v: int(v * 0.42)).convert("RGBA")
    return last.convert("RGBA"), blur


def search_frames(num: str, last: Image.Image):
    """Концовка «поиск» v3: вопрос сериала (Bricolage) → открыли Chrome (настоящая главная Google) → касание поля →
    вводим «nextale» (настоящие подсказки Google) → касание подсказки → клавиатура уходит, полоса загрузки → выдача
    (копия Google) → касание nextale.com → карточка NEXTALE раскрывается кругом из точки касания."""
    meta = __import__("json").loads((WEBD / f"serp_{num}.json").read_text(encoding="utf-8"))
    home = _png(str(G4 / "home.png"))
    focus = _png(str(G4 / "focus.png"))
    typed = {k: _png(str(G4 / f"typed{k}.png")) for k in range(1, len(QUERY) + 1)}
    serp0, serp1 = _png(str(WEBD / f"serp_{num}_0.png")), _png(str(WEBD / f"serp_{num}_1.png"))
    car = caret_geo()
    sy = sugg_row_y()
    tx0, ty0, tx1, ty1 = meta["title"]
    scroll_max = max(0, min(int(meta["videos_y"] + 900 - PAGE_H), int(ty0) - 170, serp0.height - PAGE_H))
    sharp, blur = question_bg(last)
    n_q = len(list((WEBD / f"q_{num}").glob("f_*.png")))
    n = int(round((REVEAL + OUT_D) * FPS))
    for i in range(n):
        t = i / FPS
        bg = Image.blend(sharp, blur, out3(t / 0.32))
        if t < OPEN_T + 0.32:                                   # вопрос поверх размытого кадра
            qa = 1 - ease((t - OPEN_T + 0.05) / 0.25)
            if qa > 0:
                bg.alpha_composite(fade(web_seq(f"q_{num}", i, n_q), qa))
        if t < OPEN_T:
            yield bg.convert("RGB")
            continue
        # экран телефона
        scroll, kb_y, pressed, prog = 0, None, None, None
        if t < FOCUS_T:
            page = home.copy()
        elif t < SERP_T:
            nt = 0 if t < T_K0 else min(len(QUERY), int((t - T_K0) / T_CH) + 1)
            page = (typed[nt] if nt else focus).copy()
            kin = out3((t - FOCUS_T) / 0.28)
            kout = ease((t - KB_DOWN) / 0.24) if t >= KB_DOWN else 0
            kb_y = KB_TOP + (H - KB_TOP) * (1 - kin) + (H - KB_TOP) * kout
            typing = T_K0 <= t < T_K0 + len(QUERY) * T_CH + 0.08
            if typing and nt and (t - T_K0) % T_CH < 0.085:
                pressed = QUERY[nt - 1]
            if t < TAP_S and (typing or int((t - FOCUS_T) * 2.2) % 2 == 0):
                cx, c0, c1 = car[nt]
                ImageDraw.Draw(page).rounded_rectangle((cx, c0, cx + 5, c1), radius=2, fill=(26, 115, 232))
            if TAP_S <= t < TAP_S + 0.25:                           # подсветка нажатой подсказки
                ov = Image.new("RGBA", page.size, (0, 0, 0, 0))
                ImageDraw.Draw(ov).rectangle((0, sy - 58, W, sy + 58), fill=(0, 0, 0, 22))
                page.alpha_composite(ov)
            if t >= KB_DOWN:
                prog = 0.75 * out3((t - KB_DOWN) / 0.26)
        else:
            page = serp1 if t >= TAP_T + 0.08 else serp0
            scroll = int(scroll_max * ease((t - SCROLL0) / (SCROLL1 - SCROLL0))) if t >= SCROLL0 else 0
            if t < SERP_T + 0.2:
                prog = 0.75 + 0.25 * out3((t - SERP_T) / 0.12)
            if TAP_T <= t < TAP_T + 0.3:
                page = page.copy()
                ov = Image.new("RGBA", page.size, (0, 0, 0, 0))
                ImageDraw.Draw(ov).rounded_rectangle((tx0 - 12, ty0 - 6, tx1 + 12, ty1 + 6), radius=14, fill=(0, 0, 0, 26))
                page.alpha_composite(ov)
        scr = phone(page, kb_y, pressed, prog, scroll)
        if t < SERP_T:
            if t < FOCUS_T:
                tap(scr, (400, TOP_H + 549), (t - TAP_BOX) / 0.3)
            tap(scr, (420, TOP_H + sy), (t - TAP_S) / 0.3)
        else:
            tap_xy = ((tx0 + tx1) / 2 - 80, TOP_H + (ty0 + ty1) / 2 - scroll)
            tap(scr, tap_xy, (t - TAP_T) / 0.3)
        if t < OPEN_T + 0.3:                                    # Chrome открывается: из 0,9 с закруглёнными углами
            k = out3((t - OPEN_T) / 0.3)
            z = 0.9 + 0.1 * k
            sw, sh = int(W * z), int(H * z)
            s2 = scr.resize((sw, sh), Image.BICUBIC)
            m = Image.new("L", (sw, sh), 0)
            ImageDraw.Draw(m).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=int(70 * (1 - k)), fill=int(255 * min(1, k * 1.6)))
            bg.paste(s2, ((W - sw) // 2, (H - sh) // 2), m)
            yield bg.convert("RGB")
            continue
        if t >= REVEAL:
            out = web_seq("outro", int(round((t - REVEAL) * FPS)), int(round(OUT_D * FPS)))
            tx, ty = ((tx0 + tx1) / 2 - 80, TOP_H + (ty0 + ty1) / 2 - scroll_max)
            scr = circle_reveal(scr, out, tx, ty, (t - REVEAL) / 0.5)
        yield scr.convert("RGB")


def brand_frames(num: str, last: Image.Image):
    """Концовка без поиска (logo_cta): вопрос сериала (Bricolage) → карточка NEXTALE раскрывается кругом из центра."""
    sharp, blur = question_bg(last)
    n_q = len(list((WEBD / f"q_{num}").glob("f_*.png")))
    n = int(round((CTA_REVEAL + OUT_D) * FPS))
    for i in range(n):
        t = i / FPS
        bg = Image.blend(sharp, blur, out3(t / 0.32))
        bg.alpha_composite(web_seq(f"q_{num}", i, n_q))
        if t >= CTA_REVEAL:
            out = web_seq("outro", int(round((t - CTA_REVEAL) * FPS)), int(round(OUT_D * FPS)))
            bg = circle_reveal(bg, out, W / 2, 900, (t - CTA_REVEAL) / 0.5)
        yield bg.convert("RGB")


# ---------------- звук концовки: щелчки клавиш и касания ----------------
def clicks_wav(path: Path, total: float, t0: float, search: bool) -> None:
    sr = 48000
    y = np.zeros(int(total * sr) + sr, np.float32)
    rng = np.random.default_rng(2451)

    def put(t, dur, amp, decay, hp=True):
        n = int(dur * sr)
        s = rng.standard_normal(n).astype(np.float32) * np.exp(-np.arange(n) / (decay * sr)).astype(np.float32)
        if hp:
            s = np.diff(np.r_[0, s]).astype(np.float32)
        i = int(t * sr)
        y[i:i + n] += amp * s

    if search:
        for j in range(len(QUERY)):
            put(t0 + T_TYPE0 + j * T_CH, 0.03, 0.22, 0.004)
        put(t0 + TAP_BOX, 0.06, 0.25, 0.008, hp=False)
        put(t0 + T_TAP1, 0.06, 0.25, 0.008, hp=False)
        put(t0 + T_TAP2, 0.06, 0.25, 0.008, hp=False)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())


# ---------------- сборка ----------------
def probe_dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def build(num: str, var: str, q: str) -> Path:
    src = SRC / f"nextale_2365_{num}.mp4"
    nf_src = int(round(probe_dur(src) * FPS))
    nt = nf_src - int(round(OLD_CTA * FPS))                        # кадров сериала без старой карточки
    T = nt / FPS
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vf", f"select=eq(n\\,{nt - 1})", "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    last = Image.frombytes("RGB", (W, H), raw[: W * H * 3])
    search = "search" in var
    frames = list(search_frames(num, last) if search else brand_frames(num, last))
    cta = len(frames) / FPS
    total = T + cta
    WORK.mkdir(parents=True, exist_ok=True)
    wav = WORK / f"clicks_{num}.wav"
    clicks_wav(wav, total, T, search)
    lg = WORK / "logo_badge_v2.png"
    if not lg.exists():
        badge().save(lg)
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"2451_nextale_{num}_{var}.mp4"
    tmp = dest.with_suffix(".part.mp4")
    lw, lh = Image.open(lg).size
    vchain = f"[0:v]trim=end_frame={nt},setpts=PTS-STARTPTS,format=yuv420p[c0];"
    if var.startswith("logo"):                                    # логотип весь ролик: внизу по центру, над краем рамки
        vchain += f"[c0][1:v]overlay=x={(W - lw) // 2}:y={LOGO_Y}:format=auto,format=yuv420p[c];"
    else:
        vchain += "[c0]null[c];"
    fc = (vchain + "[2:v]format=yuv420p,setsar=1[e];[c][e]concat=n=2:v=1:a=0[v];"
          f"[0:a]aresample=48000,apad=whole_dur={total:.3f},afade=t=out:st={total - 1.0:.3f}:d=1.0[a0];"
          f"[3:a]aresample=48000,volume=1.0[a1];[a0][a1]amix=inputs=2:normalize=0:duration=first,"
          f"atrim=0:{total:.3f}[a]")
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-i", str(lg),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav),
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", "-r", str(FPS), *G.NVENC,
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *G.CLEAN, str(tmp)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fr in frames:
        p.stdin.write(fr.tobytes())
    p.stdin.close()
    assert p.wait() == 0, dest.name
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp), "-vf", "scale=54:96", "-fps_mode", "passthrough",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    arr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    bad = G.bad_frames_arr(arr)
    print(dest.name, f"{total:.2f} с, кадров {len(arr)}, брак {bad[:6]}", flush=True)
    tmp.replace(dest)
    return dest


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(lambda j: build(*j), JOBS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
