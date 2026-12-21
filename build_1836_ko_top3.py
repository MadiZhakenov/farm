#!/usr/bin/env python3
"""1836 Korean OneState top-3 — формат 1669 (500 TT + 500 YT), НОВЫЙ ВИЗУАЛ ТЕКСТА по рефу
https://www.tiktok.com/@neha2850vonkaiserw/video/7709769091082439967 (#onestatemove6).

Обёртка над build_1669_ko_top3.py: те же куски, план, уникальность, две машины; меняется только отрисовка текста
(K.text_png). Стиль — переменная K1836_STYLE: A мягкая тень без обводки · B утолщённые буквы + тонкая обводка + тень ·
C плотная широкая тень. Данные — output/_work/k1836 (px-заготовки общие с 1669).

  K1836_STYLE=B python build_1836_ko_top3.py --test 3 --test-from 1
  K1836_STYLE=B python build_1836_ko_top3.py --tt 500 --yt 500 --jobs 6        (только по команде)
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

# --style A|B|C|D (в партии все четыре шрифта по очереди: каждому по 125 TT + 125 YT; нумерация роликов сдвинута)
if "--style" in sys.argv:
    _i = sys.argv.index("--style")
    os.environ["K1836_STYLE"] = sys.argv[_i + 1]
    del sys.argv[_i:_i + 2]
os.environ.setdefault("K69_BANNER_Y", "482")                  # баннер ниже: тень заголовка не должна его задевать

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1669_ko_top3 as B  # noqa: E402

STYLE = os.environ.get("K1836_STYLE", "A")
IDX = "ABCD".index(STYLE)
os.environ["K69_SEED"] = str(IDX)                              # разные планы у разных шрифтов
# 4 варианта = 4 РАЗНЫХ шрифта, без обводки и плашек, только тень (юзер 24.11). Шрифты — assets/fonts/ko (OFL).
FD = ROOT / "assets" / "fonts" / "ko"
CFG = {"A": dict(font=FD / "Pretendard-ExtraBold.otf", var=None, sh=(8, 5, 1.0), scale=1.0),    # современный, как в рефе
       "B": dict(font=FD / "NotoSansKR.ttf", var=900, sh=(8, 5, 1.0), scale=1.0),                # Noto Sans KR Black
       "C": dict(font=FD / "BlackHanSans.ttf", var=None, sh=(10, 6, 1.0), scale=1.0),            # плакатный
       "D": dict(font=FD / "DoHyeon.ttf", var=None, sh=(8, 5, 1.0), scale=1.06)}[STYLE]          # округлый
_FC: dict = {}


def kfont(px: int):
    if px not in _FC:
        ft = ImageFont.truetype(str(CFG["font"]), px)
        if CFG["var"]:
            ft.set_variation_by_axes([CFG["var"]])
        _FC[px] = ft
    return _FC[px]


W1836 = ROOT / "output" / "_work" / "k1836"
B.ID = "1836"
B.WORK, B.ACC, B.ASSET = W1836, W1836 / "acc", W1836 / f"assets_{STYLE}"
B.PX = ROOT / "output" / "_work" / "k1669" / "px"
B.JOBS_DIR = B.NODE.local_dir(W1836 / "jobs")
B.OLD_KO2 = W1836 / "old_ko2_hash.npz"
K = B.K


def _fb(px):                                              # тире «—» есть не во всех шрифтах → берём из Pretendard
    return ImageFont.truetype(str(FD / "Pretendard-ExtraBold.otf"), px)


def _segs(t, f, px):
    out = []
    for part in t.split("—"):
        if out:
            out.append(("—", _fb(px)))
        if part:
            out.append((part, f))
    return out


def _len(t, f, px):
    return sum(ff.getlength(x) for x, ff in _segs(t, f, px))


def _draw(d, x, y, t, f, px, fill):
    for x_, ff in _segs(t, f, px):
        d.text((x, y), x_, font=ff, fill=fill)
        x += ff.getlength(x_)


def text_png(lines, px, cy, dest, stroke=0.09):
    """Заголовок/подпись: белый (и жёлтый) корейский текст по центру, середина блока на cy, мягкая тень; шрифт — CFG."""
    px = int(px * CFG["scale"])
    blur, off, op = CFG["sh"]
    while max(_len(t, kfont(px), px) for t, _ in lines) > 800 - 2 * 3 * blur and px > 30:
        px -= 2
    f, step = kfont(px), int(px * 1.22)
    top = cy - step * len(lines) // 2
    m = Image.new("L", (K.W, K.H), 0)
    d = ImageDraw.Draw(m)
    for i, (t, _c) in enumerate(lines):
        _draw(d, (K.W - _len(t, f, px)) / 2, top + i * step, t, f, px, 255)
    sh = m.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: min(255, int(v * op * 2.0)))
    img = Image.new("RGBA", (K.W, K.H), (0, 0, 0, 255))
    img.putalpha(sh.transform((K.W, K.H), Image.AFFINE, (1, 0, 0, 0, 1, -off)))
    layer = Image.new("RGBA", (K.W, K.H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i, (t, col) in enumerate(lines):
        _draw(d, (K.W - _len(t, f, px)) / 2, top + i * step, t, f, px, col + (255,))
    img.alpha_composite(layer)
    img.save(dest)


K.text_png = text_png

_roll_os = B.roll_os


def roll_os_center(rng, A, sid=None):
    """OneState (№1, 5 с на весь кадр) — окно строго по центру: сдвиг по x 0.44–0.56 (юзер 24.11: «по уанстейт по центру»)."""
    p = _roll_os(rng, A, sid)
    p["ox"] = round(rng.uniform(0.44, 0.56), 3)
    return p


B.roll_os = roll_os_center
_out_name = B.out_name
B.out_name = lambda tag, i: _out_name(tag, i + 125 * IDX)      # A 1–125, B 126–250, C 251–375, D 376–500
_Claims = B.NODE.Claims
B.NODE.Claims = lambda p: _Claims(Path(str(p) + "_" + STYLE))   # заявки у каждого шрифта свои
B.out_dir = lambda tag: ROOT / "output" / f"1836_korean_onestate_STATEDQVH_{tag.upper()}_500"

if __name__ == "__main__":
    raise SystemExit(B.main())
