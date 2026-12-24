#!/usr/bin/env python3
"""POST-2600 OneState KR · уникализация 3 готовых роликов клиента (прятки, код STATEDQVH) → 200 TT + 200 YT.

Подход как в Яндексе (2417/2550/2561): готовый ролик клиента целиком (его звук, подписи, плашка кода) внутри разных
макетов-обёрток и монтажей. Своей музыки нет. Концепции:
  A  예능-рамка: цветной фон с узором, ролик карточкой, заголовок-крючок сверху (белый + жёлтый, чёрная обводка)
  B  сплит: залипалка сверху, ролик снизу (центральная полоса с подписями и плашкой), заголовок на залипалке
  C  ответ на комментарий: карточка комментария сверху, ролик карточкой ниже
  D  телефон: ролик в рамке телефона поверх размытого геймплея OneState, заголовок «폰으로 이게 된다고?»
  E  до конца: ролик сверху, залипалка снизу, на стыке полоса прогресса + обратный таймер
  F  перемонтаж ~22 с: крючок → правила → 2 момента поиска → «찾았다» → карточка кода; наезды со сменой сторон
  G  стрим: ролик карточкой, LIVE + зрители, чат снизу (сообщения сменяются)
  H  тизер: 2 с концовки «찾았다!!!» с надписью → белая вспышка → ролик целиком (лёгкий зум)
Сборка: cuvid (crop/resize в распаковщике) → кадры в памяти → обычные overlay → NVENC; текст — в безопасной рамке 9:16.

  python build_2600_os_wraps.py test        → output/_work/2600/test/*.mp4 + info.json
"""
from __future__ import annotations

import json
import math
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

W, H, FPS = 1080, 1920, 30
ID = "2600"
WORK = ROOT / "output" / "_work" / ID
LAY = WORK / "layers"
TEST = WORK / "test"
SRCD = ROOT / "downloads" / "2600_src" / "x"
SRC0 = {k: SRCD / f"UGC_Ninja_OneState_KR_F8_V{k}_STATEDQVH_1080x1920.mp4" for k in (1, 2, 3)}
# 24.12: сборка — с копий 30 к/с (те же кадры, что fps=30 брал из 60 к/с; декодер видеокарты был 88 % → вдвое меньше)
SRC = {k: ROOT / "downloads" / "2600_src" / "p30" / f"V{k}.mp4" for k in (1, 2, 3)}
GP540 = ROOT / "downloads" / "2600_src" / "gp540"            # геймплей 960×540 (фон всё равно размыт)
DUR = {1: 39.5, 2: 40.0, 3: 39.8}
ENDC = {1: 35.4, 2: 36.6, 3: 36.4}                      # начало карточки с кодом
TEASE = {1: (31.4, 33.4), 2: (31.4, 33.9), 3: (34.3, 36.2)}   # «찾았다!!!» + реакция
FOUND = {1: 31.5, 2: 31.5, 3: 32.0}
TEASE_Y = {1: 1250, 2: 1000, 3: 1250}                    # надпись тизера — мимо подписей ролика в этом куске                     # момент «찾았다» в исходнике
# перемонтаж F: куски между склейками исходника (склейки найдены по кадрам, куски не пересекают их)
RECUT = {1: [(0.0, 3.5), (4.1, 7.2), (14.62, 16.88), (21.52, 24.72), (29.52, 35.35), (35.42, 39.5)],
         2: [(0.0, 4.0), (4.26, 7.85), (12.22, 14.85), (21.42, 25.45), (29.2, 36.45), (36.6, 40.0)],
         3: [(0.0, 3.4), (3.66, 8.45), (14.62, 17.55), (21.22, 22.92), (31.22, 36.15), (36.4, 39.8)]}
SLIME = ROOT / "downloads" / "2417" / "slime_px"
SLIMES = ["ejHLysj6Mlw.mp4", "gq1dACGWzV8.mp4", "mix_a.mp4", "mix_b.mp4"]
GAMEPLAY = ROOT / "downloads" / "2591_proxy"
FB = ROOT / "fonts" / "ko" / "BlackHanSans-Regular.ttf"
FJ = ROOT / "fonts" / "ko" / "Jua-Regular.ttf"
YEL = (255, 222, 40)

TITLES_A = [["원스테이트", "숨바꼭질 레전드"], ["판돈 걸고", "숨바꼭질 해봄"], ["3분 안에", "친구 찾기 챌린지"],
            ["이 게임에서 숨바꼭질 하면", "생기는 일"], ["도시 전체에서", "친구 찾기 가능?"]]
TITLES_B = [["숨바꼭질 3분 챌린지"], ["못 찾으면 게임머니 전부"], ["친구 찾기 실패각"]]
TITLES_D = [["폰으로", "이게 된다고?"], ["모바일 게임", "맞냐 이거"]]
TEASE_T = [["결말 실화냐…"], ["마지막에 찾음 ㅋㅋ"], ["이걸 찾네"]]
COMMENTS = ["이거 무슨 게임이에요?? 숨바꼭질 맵 미쳤다", "친구랑 하고 싶은데 게임 이름 알려주세요",
            "폰으로 되는 거 맞아요? ㅋㅋ", "3분 안에 찾은 거 실화임?", "판돈 게임머니 걸고 하는 거 개웃기네 ㅋㅋ"]
CHAT = [("하늘색고래", "ㅋㅋㅋㅋ 이게 숨바꼭질이냐"), ("민트초코", "트럭 뒤 아님?"), ("달빛토끼", "컨테이너 수상한데"),
        ("준호123", "왼쪽 왼쪽!!"), ("감자튀김", "이거 무슨 게임임?"), ("뀨뀨", "원스테이트임 ㅋㅋ"),
        ("새벽감성", "판돈 게임머니 실화냐"), ("코코넛", "3분 안에 못 찾음 ㅋㅋ"), ("별빛", "바로 옆에 있는데 ㅋㅋㅋ"),
        ("도토리", "숨 참아 ㅋㅋ"), ("pinkmoon", "찾았다!!!"), ("호랑이", "코드 STATEDQVH 쓰면 됨?"),
        ("라떼", "나도 친구랑 해봐야지"), ("우주먼지", "ㅋㅋㅋㅋㅋ 개웃김"), ("고구마", "끝까지 봤다 ㅋㅋ"), ("소금빵", "판돈 얼마였음?")]
NICK_COL = [(120, 200, 255), (255, 150, 200), (150, 255, 170), (255, 200, 110), (200, 160, 255), (255, 120, 110)]
PALETTES = [((255, 92, 141), (255, 190, 90)), ((40, 60, 160), (120, 70, 200)), ((20, 170, 150), (90, 220, 120)),
            ((255, 200, 40), (255, 120, 40)), ((30, 30, 40), (80, 40, 110))]


def font(p: Path, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(p), px)


def tw(f: ImageFont.FreeTypeFont, s: str) -> int:
    return int(f.getlength(s))


def even(x: float) -> int:
    return int(round(x / 2)) * 2


def text_block(lines: list[str], px: int, cols: list[tuple], fp: Path = FB, maxw: int = 780,
               stroke: float = 0.13, lh: float = 1.18) -> Image.Image:
    """Строки по центру, белый/жёлтый с чёрной обводкой; не шире maxw (уменьшаем кегль)."""
    while px > 30 and max(tw(font(fp, px), s) for s in lines) + 2 * int(px * stroke) > maxw:
        px -= 2
    f = font(fp, px)
    sw = max(2, int(px * stroke))
    wd = max(tw(f, s) for s in lines) + 2 * sw + 8
    adv = int(px * lh)
    im = Image.new("RGBA", (wd, adv * len(lines) + 2 * sw + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, s in enumerate(lines):
        d.text(((wd - tw(f, s)) / 2, sw + 2 + i * adv), s, font=f, fill=cols[i % len(cols)] + (255,),
               stroke_width=sw, stroke_fill=(0, 0, 0, 255))
    return im.crop(im.getbbox())


def put(canvas: Image.Image, im: Image.Image, cx: int, y: int, name: str) -> tuple[int, int, int, int]:
    x = int(cx - im.width / 2)
    canvas.alpha_composite(im, (x, y))
    box = (x, y, x + im.width, y + im.height)
    safe(box, name)
    return box


def safe(box: tuple, name: str) -> None:
    bad = check_box(W, H, tuple(int(v) for v in box))
    if bad:
        raise ValueError(f"{name}: текст вне безопасной рамки: {bad}")


def rr_mask(w: int, h: int, r: int, S: int = 3) -> Image.Image:
    m = Image.new("L", (w * S, h * S), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=r * S, fill=255)
    return m.resize((w, h), Image.Resampling.LANCZOS)


def gradient(c0: tuple, c1: tuple, diag: bool = True) -> Image.Image:
    import numpy as np
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    t = (yy / H * 0.75 + xx / W * 0.25) if diag else yy / H
    a = np.array(c0, np.float32)[None, None] * (1 - t[..., None]) + np.array(c1, np.float32)[None, None] * t[..., None]
    return Image.fromarray(a.clip(0, 255).astype("uint8"), "RGB").convert("RGBA")


def pattern(im: Image.Image, kind: str, seed: int) -> None:
    rng = random.Random(seed)
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    if kind == "dots":
        step = rng.choice([46, 54, 62])
        for yy in range(0, H + step, step):
            for xx in range(0, W + step, step):
                o = step // 2 if (yy // step) % 2 else 0
                d.ellipse([xx + o - 6, yy - 6, xx + o + 6, yy + 6], fill=(255, 255, 255, 46))
    elif kind == "stripes":
        step = rng.choice([70, 90])
        for k in range(-H, W + H, step):
            d.polygon([(k, 0), (k + step // 2, 0), (k + step // 2 - H, H), (k - H, H)], fill=(255, 255, 255, 26))
    else:                                                     # «конфетти» — короткие штрихи
        for _ in range(140):
            x, y, a = rng.randint(0, W), rng.randint(0, H), rng.uniform(0, math.pi)
            ln = rng.randint(14, 26)
            d.line([x, y, x + ln * math.cos(a), y + ln * math.sin(a)], fill=(255, 255, 255, 70), width=6)
    im.alpha_composite(ov)


def card_frame(bg: Image.Image, x: int, y: int, cw: int, ch: int, r: int, ring: int, ring_col=(255, 255, 255)) -> Image.Image:
    """Слой поверх ролика: углы карточки закрыты фоном + рамка-кольцо (фон статичный)."""
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    m = rr_mask(cw, ch, r)
    inv = Image.eval(m, lambda v: 255 - v)
    corner = bg.crop((x, y, x + cw, y + ch)).copy()
    corner.putalpha(inv)
    top.alpha_composite(corner, (x, y))
    if ring:
        R = Image.new("RGBA", (cw + 2 * ring, ch + 2 * ring), ring_col + (255,))
        rm = rr_mask(cw + 2 * ring, ch + 2 * ring, r + ring)
        inner = Image.new("L", rm.size, 0)
        inner.paste(m, (ring, ring))
        R.putalpha(Image.fromarray(__import__("numpy").clip(__import__("numpy").array(rm, "int16")
                                                             - __import__("numpy").array(inner, "int16"), 0, 255).astype("uint8")))
        top.alpha_composite(R, (x - ring, y - ring))
    return top


def shadow(bg: Image.Image, x: int, y: int, cw: int, ch: int, r: int, blur: int = 26, alpha: int = 120) -> None:
    sh = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x + 6, y + 18, x + cw + 6, y + ch + 18], radius=r, fill=(0, 0, 0, alpha))
    bg.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))


def save_crop(im: Image.Image, path: Path) -> tuple[int, int]:
    """Сохранить только непрозрачную часть слоя → (x, y) смещения (overlay меньшего слоя быстрее)."""
    bb = im.getbbox() or (0, 0, 2, 2)
    bb = (bb[0] // 2 * 2, bb[1] // 2 * 2, min(W, (bb[2] + 1) // 2 * 2), min(H, (bb[3] + 1) // 2 * 2))
    im.crop(bb).save(path)
    return bb[0], bb[1]


# ---------------- концепции: слои + граф ffmpeg ----------------
def lay_A(v: dict, d: Path) -> dict:
    c0, c1 = PALETTES[v["pal"]]
    bg = gradient(c0, c1)
    pattern(bg, v["pat"], v["seed"])
    cw, ch = even(W * v["s"]), even(H * v["s"])
    x, y = (W - cw) // 2, v["cy"]
    shadow(bg, x, y, cw, ch, 40)
    bg.convert("RGB").save(d / "bg.png")
    top = card_frame(bg, x, y, cw, ch, 40, 10)
    t = text_block(TITLES_A[v["title"]], 84, [(255, 255, 255), YEL], maxw=800)
    put(top, t, W // 2, max(214, (y - t.height) // 2 + 8), "A")
    ox, oy = save_crop(top, d / "top.png")
    return dict(card=(x, y, cw, ch), top=(ox, oy))


def lay_C(v: dict, d: Path) -> dict:
    dark = v["look"] == "dark"
    bgc = (14, 14, 16) if dark else (242, 242, 245)
    bg = Image.new("RGBA", (W, H), bgc + (255,))
    cw, ch = even(W * v["s"]), even(H * v["s"])
    x = (W - cw) // 2
    card = comment_card(v, dark)
    cy0 = 214
    y = cy0 + card.height + 22
    shadow(bg, x, y, cw, ch, 34, 20, 90 if not dark else 160)
    bg.convert("RGB").save(d / "bg.png")
    top = card_frame(bg, x, y, cw, ch, 34, 0)
    top.alpha_composite(card, ((W - card.width) // 2, cy0))
    safe(((W - card.width) // 2, cy0, (W + card.width) // 2, cy0 + card.height), "C")
    ox, oy = save_crop(top, d / "top.png")
    return dict(card=(x, y, cw, ch), top=(ox, oy))


def comment_card(v: dict, dark: bool) -> Image.Image:
    rng = random.Random(v["seed"])
    fg, sub, cardc, edge = ((245, 245, 247), (150, 152, 158), (34, 34, 38), (58, 58, 64)) if dark else \
        ((12, 12, 14), (120, 124, 130), (255, 255, 255), (222, 222, 228))
    cw, pad, av = 800, 26, 84
    text = COMMENTS[v["cm"]]
    px = 54
    f = font(FB, px)
    tx = pad + av + 22
    maxw = cw - tx - pad
    words, lines, cur = text.split(" "), [], ""
    for wd in words:
        nxt = (cur + " " + wd).strip()
        if tw(f, nxt) <= maxw:
            cur = nxt
        else:
            lines.append(cur)
            cur = wd
    lines.append(cur)
    adv = int(px * 1.3)
    h = pad + 46 + len(lines) * adv + 8 + pad
    S = 3
    base = Image.new("RGBA", (cw * S, h * S), (0, 0, 0, 0))
    ImageDraw.Draw(base).rounded_rectangle([0, 0, cw * S - 1, h * S - 1], radius=26 * S, fill=cardc + (255,),
                                           outline=edge + (255,), width=2 * S)
    im = base.resize((cw, h), Image.Resampling.LANCZOS)
    a = Image.new("RGB", (av * 2, av * 2), tuple(rng.randint(60, 200) for _ in range(3)))
    ad = ImageDraw.Draw(a)
    for _ in range(6):
        col = tuple(rng.randint(20, 240) for _ in range(3))
        x, y, r = rng.randint(0, av * 2), rng.randint(0, av * 2), rng.randint(20, 60)
        ad.ellipse([x - r, y - r, x + r, y + r], fill=col)
    a = a.filter(ImageFilter.GaussianBlur(16)).resize((av, av), Image.Resampling.LANCZOS)
    im.paste(a, (pad, pad), rr_mask(av, av, av // 2))
    d = ImageDraw.Draw(im)
    nick = rng.choice(["minji", "jun", "haru", "seoyeon", "dohyun", "yuna"]) + str(rng.randint(10, 99))
    nm = Image.new("RGBA", (300, 44), (0, 0, 0, 0))
    ImageDraw.Draw(nm).text((0, 4), nick, font=font(FJ, 32), fill=sub + (255,))
    im.alpha_composite(nm.filter(ImageFilter.GaussianBlur(5)), (tx, pad - 2))
    d.text((tx + 170, pad), "님의 댓글에 답글", font=font(FJ, 32), fill=sub)
    y = pad + 46
    for s in lines:
        d.text((tx, y), s, font=f, fill=fg)
        y += adv
    return im


def lay_D(v: dict, d: Path) -> dict:
    sw, sh = even(v["sw"]), even(v["sw"] * 16 / 9)
    bz = 20
    pw, ph = sw + 2 * bz, sh + 2 * bz
    px, py = (W - pw) // 2, v["py"]
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    body = Image.new("RGBA", (pw, ph), tuple(v["body"]) + (255,))
    body.putalpha(rr_mask(pw, ph, 92))
    hole = rr_mask(sw, sh, 72)
    a = body.getchannel("A")
    A = np.array(a, "int16")
    Hh = np.zeros_like(A)
    Hh[bz:bz + sh, bz:bz + sw] = np.array(hole, "int16")
    body.putalpha(Image.fromarray(np.clip(A - Hh, 0, 255).astype("uint8")))
    dd = ImageDraw.Draw(body)
    dd.rounded_rectangle([pw // 2 - 70, bz + 18, pw // 2 + 70, bz + 58], radius=20, fill=(0, 0, 0, 255))   # «остров»
    edge = Image.new("RGBA", (pw + 8, ph + 8), (90, 90, 96, 255))
    edge.putalpha(rr_mask(pw + 8, ph + 8, 96))
    sh_ = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh_).rounded_rectangle([px + 10, py + 30, px + pw + 10, py + ph + 30], radius=96, fill=(0, 0, 0, 150))
    sh_ = sh_.filter(ImageFilter.GaussianBlur(30))
    sh_.save(d / "shadow.png")
    frame = Image.new("RGBA", (pw + 8, ph + 8), (0, 0, 0, 0))
    frame.alpha_composite(edge)
    frame.alpha_composite(body, (4, 4))
    FA = np.array(frame.getchannel("A"), "int16")
    FA[4 + bz:4 + bz + sh, 4 + bz:4 + bz + sw] -= np.array(hole, "int16")      # экран — прозрачный (ролик под рамкой)
    frame.putalpha(Image.fromarray(np.clip(FA, 0, 255).astype("uint8")))
    frame.save(d / "phone.png")
    title = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    t = text_block(TITLES_D[v["title"]], 80, [(255, 255, 255), YEL], maxw=780)
    put(title, t, W // 2, max(214, (py - t.height) // 2 + 10), "D")
    ox, oy = save_crop(title, d / "title.png")
    return dict(screen=(px + bz + 4, py + bz + 4, sw, sh), phone=(px, py), title=(ox, oy))


def lay_B(v: dict, d: Path) -> dict:
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(top).rectangle([0, v["split"] - 3, W, v["split"] + 3], fill=(255, 255, 255, 255))
    t = text_block(TITLES_B[v["title"]], 78, [(255, 255, 255)], maxw=780)
    put(top, t, W // 2, 232, "B")
    ox, oy = save_crop(top, d / "top.png")
    return dict(top=(ox, oy))


def lay_E(v: dict, d: Path) -> dict:
    sy = v["split"]
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(top).rectangle([0, sy - 9, W, sy + 9], fill=(20, 20, 24, 255))
    t = text_block(["끝까지 보면 찾음"], 46, [(255, 255, 255)], maxw=520)
    put(top, t, 380, sy + 26, "E")
    ox, oy = save_crop(top, d / "top.png")
    bar = Image.new("RGBA", (W, 18), (255, 210, 30, 255))
    bar.save(d / "bar.png")
    return dict(top=(ox, oy), label_y=sy + 26)


def lay_G(v: dict, d: Path) -> dict:
    bg = gradient((12, 12, 18), (34, 22, 52), diag=False)
    cw, ch = even(W * v["s"]), even(H * v["s"])
    x, y = (W - cw) // 2, v["cy"]
    shadow(bg, x, y, cw, ch, 28, 22, 160)
    bg.convert("RGB").save(d / "bg.png")
    if v.get("bg") == "gp":                                   # фон движется — без скруглений, тонкая рамка
        top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(top).rectangle([x - 5, y - 5, x + cw + 4, y + ch + 4], outline=(0, 0, 0, 170), width=5)
    else:
        top = card_frame(bg, x, y, cw, ch, 28, 0)
    dd = ImageDraw.Draw(top)
    lx, ly = 150, 220                                         # LIVE + зрители (в безопасной рамке)
    dd.rounded_rectangle([lx, ly, lx + 112, ly + 48], radius=10, fill=(235, 30, 50, 255))
    dd.text((lx + 16, ly + 6), "LIVE", font=font(FB, 34), fill=(255, 255, 255))
    vt = f"시청자 {v['viewers']}"
    fv = font(FJ, 32)
    dd.rounded_rectangle([lx + 124, ly, lx + 124 + tw(fv, vt) + 30, ly + 48], radius=10, fill=(0, 0, 0, 150))
    dd.text((lx + 139, ly + 7), vt, font=fv, fill=(255, 255, 255))
    ox, oy = save_crop(top, d / "top.png")
    # чат: состояния (последние 4 сообщения), по одному каждые step секунд
    rng = random.Random(v["seed"])
    msgs = CHAT[:]
    rng.shuffle(msgs)
    n = int(DUR[v["src"]] / v["step"]) + 1
    box_w, box_h = 790, 262
    states = []
    for i in range(n):
        im = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle([0, 0, box_w - 1, box_h - 1], radius=22, fill=(0, 0, 0, 150))
        dr = ImageDraw.Draw(im)
        show = [msgs[j % len(msgs)] for j in range(max(0, i - 3), i + 1)]
        for k, (nk, tx) in enumerate(show):
            yy = 18 + k * 60
            fn, ft = font(FB, 36), font(FJ, 39)
            col = NICK_COL[sum(map(ord, nk)) % len(NICK_COL)]
            dr.text((24, yy), nk, font=fn, fill=col, stroke_width=2, stroke_fill=(0, 0, 0))
            dr.text((24 + tw(fn, nk) + 16, yy + 1), tx, font=ft, fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
        p = d / f"chat_{i:02d}.png"
        im.save(p)
        states.append(p)
    cx, cy = (W - box_w) // 2, 1540 - box_h
    safe((cx, cy, cx + box_w, cy + box_h), "G")
    return dict(card=(x, y, cw, ch), top=(ox, oy), chat=states, chat_xy=(cx, cy))


def lay_H(v: dict, d: Path) -> dict:
    top = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    t = text_block(TEASE_T[v["title"]], 96, [YEL], maxw=800)
    put(top, t, W // 2, TEASE_Y[v["src"]], "H")
    ox, oy = save_crop(top, d / "top.png")
    return dict(top=(ox, oy))


def loop_png(i: int) -> str:
    """Картинка-слой на всё видео: в формат видео — ОДИН раз (до loop), а не на каждом кадре в overlay."""
    return f"[{i}:v]format=yuva420p,loop=loop=-1:size=1:start=0,settb=1/{FPS},setpts=N"


def build(v: dict, dest: Path) -> list[str]:
    """Команда ffmpeg для варианта v (слои рисуются здесь же, в папку layers/<имя>)."""
    k, src = v["c"], SRC[v["src"]]
    D = DUR[v["src"]]
    d = LAY / dest.stem
    d.mkdir(parents=True, exist_ok=True)
    ins, fc = [], []
    au = "[0:a]aresample=48000,asetpts=PTS-STARTPTS"
    if k in ("A", "C", "G"):
        L = {"A": lay_A, "C": lay_C, "G": lay_G}[k](v, d)
        x, y, cw, ch = L["card"]
        ins += G.gpu_input(src, resize=(cw, ch))
        if v.get("bg") == "gp":
            ins += gp_input(v) + ["-i", str(d / "top.png")]
            bgf = (f"[1:v]fps={FPS},setpts=PTS-STARTPTS,format=yuv420p,boxblur=6:1,eq=brightness=-0.22:saturation=1.1,"
                   f"scale={W}:{H}:flags=bilinear[bg]")
        else:
            ins += ["-i", str(d / "bg.png"), "-i", str(d / "top.png")]
            bgf = loop_png(1) + "[bg]"
        fc += [f"[0:v]fps={FPS},setpts=PTS-STARTPTS[ad]", bgf, loop_png(2) + "[tp]",
               f"[bg][ad]overlay={x}:{y}:eof_action=endall[v1]", f"[v1][tp]overlay={L['top'][0]}:{L['top'][1]}[v2]"]
        last = "v2"
        if k == "G":                                         # чат: состояния одной лентой (ffconcat) → один overlay
            step = v["step"]
            Image.new("RGBA", Image.open(L["chat"][0]).size, (0, 0, 0, 0)).save(d / "chat_blank.png")
            lines = ["ffconcat version 1.0", "file 'chat_blank.png'", "duration 1.0"]
            for p in L["chat"]:
                lines += [f"file '{Path(p).name}'", f"duration {step:.3f}"]
            lines += [f"file '{Path(L['chat'][-1]).name}'"]
            (d / "chat.ffconcat").write_text("\n".join(lines) + "\n", encoding="utf-8")
            ins += ["-f", "concat", "-safe", "0", "-i", str(d / "chat.ffconcat")]
            fc += [f"[3:v]fps={FPS},format=yuva420p,setpts=PTS-STARTPTS[ch]",
                   f"[{last}][ch]overlay={L['chat_xy'][0]}:{L['chat_xy'][1]}:eof_action=pass[g0]"]
            last = "g0"
        fc += [f"[{last}]format=yuv420p[vo]"]
    elif k == "D":
        L = lay_D(v, d)
        sx, sy, sw, sh = L["screen"]
        ins += G.gpu_input(src, resize=(sw, sh))
        bcr = ((v["bgx"], v["bgy"], even(W / v["bgz"]), even(H / v["bgz"])) if "bgz" in v else
               (v["bgdx"], v["bgdy"], W - 2 * abs(v["bgdx"]) - 2, H - 2 * abs(v["bgdy"]) - 2))
        if v.get("bg") == "gp":                              # фон — геймплей OneState, кусок 9:16, размыт
            ins += gp_input(v)
        else:
            ins += G.gpu_input(src, crop=bcr, resize=(288, 512))   # фон — сам ролик, увеличен и размыт
        ins += ["-i", str(d / "phone.png"), "-i", str(d / "shadow.png"), "-i", str(d / "title.png")]
        bob = f"{v['py']}+6*sin(2*PI*t/{v['bob']:.2f})"
        fc += [f"[0:v]fps={FPS},setpts=PTS-STARTPTS[ad]",
               f"[1:v]fps={FPS},setpts=PTS-STARTPTS,format=yuv420p,boxblur=6:1,eq=brightness=-0.16:saturation=1.1,"
               f"scale={W}:{H}:flags=bilinear[bg]",
               loop_png(2) + "[ph]", loop_png(3) + "[sd]", loop_png(4) + "[tt]",
               "[bg][sd]overlay=0:0[b1]",
               f"[b1][ad]overlay={sx}:'{sy - v['py']}+{bob}':eof_action=endall[b2]",
               f"[b2][ph]overlay={L['phone'][0]}:'{bob}'[b3]",
               f"[b3][tt]overlay={L['title'][0]}:{L['title'][1]}[b4]", "[b4]format=yuv420p[vo]"]
    elif k in ("B", "E"):
        L = (lay_B if k == "B" else lay_E)(v, d)
        sp = v["split"]
        sl = SLIME / v["slime"]
        y0, rh, aw = v["rows"][0], v["rows"][1], v["aw"]
        band = H - sp if k == "B" else sp                    # высота полосы ролика
        ay = sp if k == "B" else 0                           # где полоса ролика
        sy = 0 if k == "B" else sp                           # где слайм
        sh_ = H - band
        sly = (H - sh_) // 2 + v["sldy"]
        ins += G.gpu_input(src, crop=(0, y0, W, rh), resize=(aw, band))                       # 0: ролик
        ins += ["-ss", f"{v['slss']:.2f}"] + G.gpu_input(sl, crop=(0, sly, W, sh_))           # 1: слайм
        fc += [f"[0:v]fps={FPS},setpts=PTS-STARTPTS[ad]", f"[1:v]fps={FPS},setpts=PTS-STARTPTS[sl]",
               f"color=c=black:s={W}x{H}:r={FPS}[cv]", f"[cv][sl]overlay=0:{sy}:shortest=0[c1]"]
        nxt = 2
        if aw < W:                                           # бока полосы — тот же ролик, размыт и затемнён
            ins += G.gpu_input(src, crop=(0, y0, W, rh), resize=(270, even(band / 4)))
            fc += [f"[2:v]fps={FPS},setpts=PTS-STARTPTS,format=yuv420p,boxblur=5:1,eq=brightness=-0.18,"
                   f"scale={W}:{band}:flags=bilinear[fl]", f"[c1][fl]overlay=0:{ay}[c1f]"]
            nxt, base = 3, "c1f"
        else:
            base = "c1"
        fc += [f"[{base}][ad]overlay={(W - aw) // 2}:{ay}:eof_action=endall[c2]"]
        ins += ["-i", str(d / "top.png")]
        fc += [loop_png(nxt) + "[tp]", f"[c2][tp]overlay={L['top'][0]}:{L['top'][1]}[c3]"]
        last = "c3"
        if k == "E":
            ins += ["-i", str(d / "bar.png")]
            fc += [loop_png(nxt + 1) + "[br]", f"[c3][br]overlay='-w+w*t/{D:.2f}':{sp - 9}[c4]",
                   f"[c4]drawtext=fontfile=fonts/ko/BlackHanSans-Regular.ttf:text='00\\:%{{eif\\:max(0\\,{D:.1f}-t)\\:d\\:2}}':"
                   f"fontsize=52:fontcolor=white:borderw=5:bordercolor=black:x=660:y={L['label_y'] - 2}[c5]"]
            last = "c5"
        fc += [f"[{last}]format=yuv420p[vo]"]
    elif k == "F":
        segs = RECUT[v["src"]]
        ins += ["-c:v", "h264_cuvid", "-i", str(src)]
        n = len(segs)
        fc.append(f"[0:v]fps={FPS},split={n}" + "".join(f"[s{i}]" for i in range(n)))
        fc.append(f"[0:a]aresample=48000,asplit={n}" + "".join(f"[a{i}]" for i in range(n)))
        zs = v["zooms"]
        for i, (a, b) in enumerate(segs):
            z, side = zs[i]
            cwz, chz = even(W / z), even(H / z)
            xo = {"c": (W - cwz) // 2, "l": int((W - cwz) * 0.18), "r": int((W - cwz) * 0.82)}[side]
            yo = (H - chz) // 2
            ff = f"[s{i}]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS"
            if z > 1.001:
                ff += f",crop={cwz}:{chz}:{xo}:{yo},scale={W}:{H}:flags=bicubic"
            fc.append(ff + f",setsar=1[v{i}]")
            fc.append(f"[a{i}]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={b - a - 0.03:.3f}:d=0.03[x{i}]")
        fc.append("".join(f"[v{i}][x{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][au0]")
        fc.append("[vc]format=yuv420p[vo]")
        au = None
    elif k == "H":
        L = lay_H(v, d)
        a, b = TEASE[v["src"]]
        z = v["z"]
        cwz, chz = even(W / z), even(H / z)
        ins += ["-c:v", "h264_cuvid", "-i", str(src), "-i", str(d / "top.png")]
        crop = f",crop={cwz}:{chz}:{(W - cwz) // 2}:{(H - chz) // 2},scale={W}:{H}:flags=bicubic" if z > 1.001 else ""
        fc += [f"[0:v]fps={FPS},split=2[p][q]", "[0:a]aresample=48000,asplit=2[pa][qa]",
               f"[p]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS{crop},setsar=1[t0]",
               loop_png(1) + "[tp]", f"[t0][tp]overlay={L['top'][0]}:{L['top'][1]}:shortest=1[t1]",
               f"[q]setpts=PTS-STARTPTS{crop},setsar=1,fade=t=in:st=0:d=0.22:color=white[m0]",
               f"[pa]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={b - a - 0.05:.3f}:d=0.05[ta]",
               "[qa]asetpts=PTS-STARTPTS[ma]", "[t1][ta][m0][ma]concat=n=2:v=1:a=1[vc][au0]", "[vc]format=yuv420p[vo]"]
        au = None
    if au:
        fc.append(au + "[au0]")
    fc.append("[au0]anull[ao]")                          # ролики клиента уже −16,3…−16,7 LUFS (норма −17…−12)
    out_d = (sum(b - a for a, b in RECUT[v["src"]]) if k == "F" else
             D + (TEASE[v["src"]][1] - TEASE[v["src"]][0] if k == "H" else 0))
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[vo]", "-map", "[ao]",
           "-t", f"{out_d:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *G.CLEAN, str(dest)]
    return cmd


SLDUR = {"ejHLysj6Mlw.mp4": 74.9, "gq1dACGWzV8.mp4": 54.0, "mix_a.mp4": 57.4, "mix_b.mp4": 57.4}
GP = {"Parkour.mp4": (2560, 1440, 155.3), "OS_VP_Map_Update_Compton_1920x1080.mp4": (1920, 1080, 46.5),
      "OS_VP_Map_Update_Countryside_1920x1080.mp4": (1920, 1080, 42.5),
      "OS_VP_Map_Update_Santa_Monica_1920x1080_48s.mp4": (1920, 1080, 44.5)}
AD_Y1 = 1600                                                    # низ подписей ролика клиента (строки до ~1570)


def pick_gp(rng: random.Random) -> dict:
    """Размытый фон из геймплея OneState: ролик, секунда начала, кусок 9:16 по ширине."""
    g = rng.choice(["Parkour.mp4", "Parkour.mp4", "OS_VP_Map_Update_Compton_1920x1080.mp4",
                    "OS_VP_Map_Update_Countryside_1920x1080.mp4", "OS_VP_Map_Update_Santa_Monica_1920x1080_48s.mp4"])
    gw0, gh0, gd = GP[g]
    return dict(bg="gp", gp=g, gss=rng.uniform(0, gd - 40.6), gx=even(rng.uniform(0, gw0 - gh0 * 9 / 16)))


def gp_input(v: dict) -> list:
    gw0, _gh0, _ = GP[v["gp"]]
    f = 960 / gw0
    return G.gpu_input(GP540 / v["gp"], crop=(even(v["gx"] * f), 0, 304, 540), resize=(288, 512), ss=v["gss"])


def fit_rows(band: int, y0: int) -> dict:
    """Полоса ролика высотой band: строки исходника [y0, AD_Y1] (плашка кода ~330–480, подписи до ~1570) целиком;
    не влезают — ролик уменьшается (ширина aw < W, бока — размытая копия)."""
    need = AD_Y1 - y0
    if band >= need:
        y = min(y0, H - band)
        return dict(rows=(even(y), band), aw=W)
    return dict(rows=(y0, even(need)), aw=even(W * band / need))


def title_h(lines: list[str], px: int, maxw: int) -> int:
    return text_block(lines, px, [(255, 255, 255)], maxw=maxw).height


def variant(c: str, src: int, seed: int) -> dict:
    """Параметры ролика. 24.12 (партия, сходство пар 0–1 %): разнообразие — геометрией (размер/место карточки и
    телефона, граница и полоса ролика у сплитов, слайм и его секунда, наезды F); заголовок всегда над роликом."""
    rng = random.Random(seed)
    v = dict(c=c, src=src, seed=seed)
    if c == "A":
        v.update(pal=rng.randrange(len(PALETTES)), pat=rng.choice(["dots", "stripes", "confetti"]),
                 title=rng.randrange(len(TITLES_A)))
        th = title_h(TITLES_A[v["title"]], 84, 800)
        cy0 = 214 + th + 16
        s = rng.uniform(0.58, min(0.78, (1910 - cy0) / H))
        ch = even(H * s)
        v.update(s=s, cy=even(rng.uniform(cy0, max(cy0, min(cy0 + 170, 1910 - ch)))))
    elif c == "B":
        sp = even(rng.uniform(600, 980))
        sl = rng.choice(SLIMES)
        v.update(split=sp, slime=sl, slss=rng.uniform(0.5, SLDUR[sl] - 41.5), title=rng.randrange(len(TITLES_B)),
                 sldy=even(rng.uniform(-sp / 2 + 4, sp / 2 - 4)))
        v.update(fit_rows(H - sp, even(rng.uniform(292, 322))))
    elif c == "C":
        v.update(look=rng.choice(["light", "dark"]), s=rng.uniform(0.76, 0.80), cm=rng.randrange(len(COMMENTS)))
    elif c == "D":
        v.update(title=rng.randrange(len(TITLES_D)), body=rng.choice([(18, 18, 20), (230, 230, 235), (40, 52, 80)]),
                 bob=rng.uniform(3.2, 4.4))
        th = title_h(TITLES_D[v["title"]], 80, 780)
        sw = rng.uniform(580, 720)
        ph = even(sw * 16 / 9) + 48
        py0 = 214 + th + 14
        v.update(sw=sw, py=int(rng.uniform(py0, max(py0, min(py0 + 150, 1900 - ph)))))
        bz = rng.uniform(1.0, 1.35)                             # фон — тот же ролик, увеличен и размыт
        bw, bh = even(W / bz), even(H / bz)
        v.update(bgz=bz, bgx=even(rng.uniform(0, W - bw)), bgy=even(rng.uniform(0, H - bh)))
        if rng.random() < 0.75:                                 # …или геймплей OneState (кусок 9:16)
            v.update(pick_gp(rng))
    elif c == "E":
        sp = even(rng.uniform(960, 1450))
        sl = rng.choice(SLIMES)
        v.update(split=sp, slime=sl, slss=rng.uniform(0.5, SLDUR[sl] - 41.5),
                 sldy=even(rng.uniform(-(H - sp) / 2 + 4, (H - sp) / 2 - 4)))
        v.update(fit_rows(sp, even(rng.uniform(150, 322))))
    elif c == "F":
        sides = ["l", "r"] if rng.random() < 0.5 else ["r", "l"]
        v.update(zooms=[(rng.uniform(1.0, 1.06), "c"), (rng.uniform(1.0, 1.06), "c"),
                        (rng.uniform(1.08, 1.25), sides[0]), (rng.uniform(1.08, 1.25), sides[1]),
                        (rng.uniform(1.04, 1.15), "c"), (rng.uniform(1.0, 1.05), "c")])
    elif c == "G":
        s = rng.uniform(0.60, 0.74)
        ch = even(H * s)
        v.update(s=s, cy=int(rng.uniform(90, max(92, min(270, 1272 - 0.83 * ch)))), step=rng.uniform(2.3, 2.9),
                 viewers=rng.choice(["1.2만", "8,431", "2.7만", "5,902", "1.6만"]))
        if rng.random() < 0.75:                                 # стрим поверх размытого геймплея OneState
            v.update(pick_gp(rng))
    elif c == "H":
        v.update(z=rng.uniform(1.04, 1.08), title=rng.randrange(len(TEASE_T)))
    return v


def render(v: dict, dest: Path) -> dict:
    tmp = dest.with_name(dest.stem + f".{os.getpid()}.tmp.mp4")
    cmd = build(v, tmp)
    t0 = time.time()
    from core.gpu_slots import gpu_slot
    with gpu_slot():                                       # видеопамять общая (другие чаты, ComfyUI) — ждём места
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT))
    if r.returncode or not tmp.exists():
        raise RuntimeError(f"{dest.name}: ffmpeg {r.returncode}: {r.stderr[-1500:]}")
    tmp.replace(dest)
    bad = G.bad_frames(dest)
    return dict(name=dest.name, sec=round(time.time() - t0, 1), bad=len(bad))


def test() -> int:
    TEST.mkdir(parents=True, exist_ok=True)
    plan = [("A", 1, 11), ("B", 2, 22), ("C", 3, 33), ("D", 1, 44), ("E", 2, 55), ("F", 3, 66), ("G", 1, 77), ("H", 2, 88)]
    jobs = [(variant(c, s, sd), TEST / f"2600_test_{c}_v{s}.mp4") for c, s, sd in plan]
    (WORK / "test_plans.json").write_text(json.dumps([j[0] for j in jobs], ensure_ascii=False, indent=1), encoding="utf-8")
    ok = 0
    with ThreadPoolExecutor(4) as ex:
        futs = {ex.submit(render, v, p): p for v, p in jobs}
        for f, p in futs.items():
            try:
                print(f.result(), flush=True)
                ok += 1
            except Exception as e:  # noqa: BLE001
                print("FAIL", p.name, e, flush=True)
    return 0 if ok == len(jobs) else 1


# ---------------- партия: 200 TT + 200 YT по plan.json (plan_2600.py) на ПК + ноутбуке ----------------
CODE = "STATEDQVH"
N_OUT = 400


def rows() -> list[dict]:
    """Строки партии: первые N_OUT из отбора, TT/YT через одну (у каждой площадки все концепции); дальше — запас."""
    pl = json.loads((WORK / "plan.json").read_text(encoding="utf-8"))["plan"]
    out = []
    for i, v in enumerate(pl):
        v = dict(v)
        if i < N_OUT:
            v.update(plat="TT" if i % 2 == 0 else "YT", n=i // 2)
        else:
            v.update(plat="RES", n=i - N_OUT)
        out.append(v)
    return out


def out_path(v: dict) -> Path:
    if v["plat"] == "RES":
        return WORK / "reserve" / f"{ID}_res_{v['n']:03d}.mp4"
    return ROOT / "output" / f"{ID}_onestate_{CODE}_{v['plat']}_{N_OUT // 2}" / f"{ID}_onestate_{v['plat'].lower()}_{v['n'] + 1:04d}.mp4"


def batch(jobs: int, reverse: bool, reserve: bool = False) -> int:
    from core.farm_node import Claims, Progress
    R = [v for v in rows() if (v["plat"] == "RES") == reserve]
    cl = Claims(WORK / ("claims_res" if reserve else "claims"))
    prog = Progress(f"build_{ID}_os_wraps.py")
    made, t0 = [0], time.time()

    def one(v):
        key = f"{v['plat']}_{v['n']:04d}"
        dest = out_path(v)
        if dest.exists():
            cl.done(key)
            return
        if not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        for att in range(3):
            try:
                r = render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-300:], flush=True)
        else:
            cl.drop(key)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 20 == 0:
            print(f"  {made[0]} готово, {made[0] / ((time.time() - t0) / 60):.1f}/мин; {r}", flush=True)
        prog(f"POST-{ID} OneState KR обёртки: сборка", len(list(cl.d.glob("*.done"))), len(R))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, R[::-1] if reverse else R))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин; всего готово "
          f"{len(list(cl.d.glob('*.done')))} из {len(R)}", flush=True)
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["batch"]:
        jobs = int(a[a.index("--jobs") + 1]) if "--jobs" in a else 4
        sys.exit(batch(jobs, "--reverse" in a, "--reserve" in a))
    if a[:1] == ["test"]:
        sys.exit(test())
    if a[:1] == ["one"]:
        c, s, sd = a[1], int(a[2]), int(a[3])
        TEST.mkdir(parents=True, exist_ok=True)
        print(render(variant(c, s, sd), TEST / f"2600_test_{c}_v{s}.mp4"))
        sys.exit(0)
    print(__doc__)
