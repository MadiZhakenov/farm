#!/usr/bin/env python3
"""Matreshka RP, марафон 27→28.11 — общий сборщик проектов 1841 / 1919 / 1918 (POV-сцена без голоса) и 1916 / 1917
(войс игроков + субтитры). Настройки проекта (тексты ТЗ дословно, моменты, стиль) — в build_<ID>_matreshka.py.

Раскладка (правила юзера 27.11, как 1816 Vibe City / 1738 v2): чёрный 1080×1920, окно игры 1:1 (1080×1080) посередине,
хук/кэпшн на чёрном над окном; промокод — плашкой поверх ИДУЩЕГО видео (без стоп-кадра, без затемнения); 30 к/с.

  scene — один непрерывный кусок gta_video_1 (момент по смыслу текста); звук игры БЕЗ голосов (demucs, кэш на момент)
          + музыка; у 1918 на ударе — бум, музыка проседает, наезд ×1.12 на 1 с (общий зум ≤ 1.35).
  voice — моменты 1738 v2 / 1739 (окна по фразам, субтитры по словам demucs+whisper, мем-звуки) из build_1738_v2.

Рецепт видеокарты (CLAUDE.md): h264_cuvid crop+resize → кадры в памяти → обычные overlay → NVENC; громкость — в numpy
(−13.0 LUFS + мягкий предел, без loudnorm). Каждый ролик: кадров ровно N, bad_frames (повторы самой записи игры отделяются), покадровая
сверка полосы окна с исходником; надписи — только внутри безопасной рамки (assert при создании слоя).
Уникализация (банки/пары) ВЫКЛЮЧЕНА (правило 24.11) — разнообразие: момент, старт, кроп/зум, высота окна, трек.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

os.environ.setdefault("GPU_VRAM_MAX_MB", "5800")
os.environ.setdefault("GPU_STAGGER", "1")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box, check_overlay, draw_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
WS = 1080                                                   # окно 1:1
MW = ROOT / "output" / "_work" / "marathon_1128"
D = ROOT / "downloads" / "matryoshka"
G1 = D / "src" / "gta_video_1.mp4"                           # 2346×1080, 30 к/с, войс двух друзей
R3 = ROOT / "downloads" / "night_1122" / "1738_mat" / "raw3"   # RAW #3 креатора: 2532×1170, 50 к/с
SRCV = {"g1": G1, **{f"f{i}": R3 / f"f{i}.mp4" for i in range(1, 7)},
        "art": D / "src" / "Gameplay + Voice chat Artem.mp4",          # 2346×1080, 30 к/с (лесопилка, войс)
        "gon": D / "src" / "Gameplay only.MP4"}                         # 1206×2622 вертикально, 60 к/с, hevc
_SI: dict = {}


def src_info(key: str) -> tuple[int, int, float]:
    """(ширина, высота, к/с) записи."""
    if key not in _SI:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=width,height,r_frame_rate", "-of", "csv=p=0", str(SRCV[key])],
                             capture_output=True, text=True).stdout.strip().split(",")
        a_, b_ = out[2].split("/")
        _SI[key] = (int(out[0]), int(out[1]), float(a_) / float(b_))
    return _SI[key]
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
F_BLACK = FONTS / "TikTokSans12pt-Black.ttf"
F_XB = FONTS / "TikTokSans12pt-ExtraBold.ttf"
EMOJI = ROOT / "assets" / "emoji_apple_64"
FUNNY = D / "music_funny"                                    # Pixabay без Content ID (проверено 20.11)
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"   # Pixabay без Content ID (YT)
SFXD = ROOT / "downloads" / "drops_beats" / "sfx"
WHOOSH = [SFXD / "whoosh" / "swing_487667.mp3", SFXD / "whoosh" / "simple_382724.mp3"]
POP = [SFXD / "pop" / "pop_402323.mp3", SFXD / "pop" / "pop_402324.mp3"]
BOOM = (D / "sfx_meme" / "boom_392646.mp3", 0.10, 1.15)
ZMAX = 1.35

# моменты без голоса (листы 1 к/с, 27.11): чистый отрезок [lo, hi] записи src без меню/карты/загрузок и склеек,
# удар hit (кувырок до hit_end), теги для подбора к тексту, car — машина в кадре (1918 берёт только их).
# Теги: crash, drift, speed, offroad, parking, moto — машины; crowd, police, fight, fail, chaos, work — на ногах/прочее.
SCENES = {
    "flip":     dict(lo=1230.5, hi=1254.8, hit=1245.95, hit_end=1248.0, car=True, tags=("crash", "speed"),
                     note="трогается (до 20:30 стоит, «двигатель выключен») → обгон фуры на 160 → переворот (меню с 20:55)"),
    "crash184": dict(lo=1339.6, hi=1358.0, hit=1355.2, car=True, tags=("crash", "speed"),
                     note="разгон с места до 182 → влетел в красную машину"),
    "drift":    dict(lo=1322.0, hi=1340.0, hit=1327.6, car=True, tags=("drift", "speed"),
                     note="занос в дыму на повороте, разгон до 127"),
    "offroad":  dict(lo=1440.0, hi=1460.5, hit=1448.2, car=True, tags=("offroad", "drift"),
                     note="грунтовка, задел оранжевую, улетел в траву"),
    "bridge":   dict(lo=1560.0, hi=1577.6, hit=1566.3, car=True, tags=("drift", "offroad", "crash"),
                     note="мост, дрифт в дыму, вылет в поле (карта с 26:18)"),
    "highway":  dict(lo=2359.0, hi=2380.5, hit=2373.2, car=True, tags=("speed",),
                     note="трасса 182 км/ч → резкий тормоз в дыму"),
    "parking":  dict(lo=1172.6, hi=1190.0, hit=None, car=True, tags=("parking", "crash", "fail"),
                     note="парковка: розовая въехала в машины, на крыше (меню до 19:32)"),
    "parking2": dict(lo=1205.0, hi=1223.0, hit=None, car=True, tags=("parking", "crash"),
                     note="парковка: синяя таранит розовую, толкотня"),
    "office":   dict(lo=3248.5, hi=3267.0, hit=None, car=False, tags=("crowd", "chaos"),
                     note="офис битком: единорог, крылья, летят деньги"),
    "omon":     dict(lo=3301.0, hi=3320.0, hit=3307.5, car=False, tags=("police", "crowd", "chaos"),
                     note="бежит по улице → толпа ОМОНа и полиции"),
    # --- 27.11 вечер: пул ×4 (output/_work/marathon_1128/mat_index.py: SigLIP + движение + склейки, листы cand_*.jpg) ---
    # gta_video_1 (старый индекс 1647 + листы g1_events.jpg)
    "spin":     dict(lo=1419.0, hi=1436.0, hit=1421.6, car=True, tags=("crash", "speed"),
                     note="трасса: влетел в красную, крутит, дальше фура"),
    "bridge2":  dict(lo=1478.0, hi=1500.5, hit=1493.0, car=True, tags=("crash", "drift"),
                     note="съезд на мост, искры об отбойник (карта с 25:01)"),
    "donut":    dict(lo=2447.2, hi=2464.5, hit=None, car=True, tags=("drift", "parking"),
                     note="розовую крутит на площадке, толпа рядом"),
    "traffic":  dict(lo=3144.2, hi=3161.5, hit=None, car=True, tags=("speed", "parking"),
                     note="город: пробка из чёрных машин, розовая лавирует"),
    "omon2":    dict(lo=3344.4, hi=3359.6, hit=None, car=False, tags=("police", "crowd"),
                     note="ОМОН скручивает толпу у участка"),
    "police_run": dict(lo=3280.2, hi=3295.8, hit=None, car=False, tags=("police", "chaos"),
                       note="участок изнутри → выбегает к зелёному мотоциклу"),
    "carsteal": dict(lo=569.2, hi=585.8, hit=None, car=False, tags=("fail", "parking"),
                     note="у героя уводят розовую тачку (без меню багажника в начале)"),
    "pinkcar":  dict(lo=2652.2, hi=2683.8, hit=None, car=False, tags=("fail", "parking"),
                     note="розовая дымит, игроки лезут в неё и выскакивают"),
    # Artem (лесопилка, 2346×1080 30 к/с)
    "a_scoot1": dict(src="art", lo=73.2, hi=96.8, hit=None, car=False, tags=("moto", "speed"),
                     note="мопед по городу 40–50 км/ч"),
    "a_scoot2": dict(src="art", lo=104.2, hi=135.8, hit=None, car=False, tags=("moto", "speed"),
                     note="мопед 60 км/ч по проспекту"),
    "a_moped_field": dict(src="art", lo=779.2, hi=795.8, hit=None, car=False, tags=("moto", "fail", "chaos"),
                          note="толпа на мопедах в поле: падения, свалка"),
    "a_meet":   dict(src="art", lo=1093.2, hi=1124.8, hit=None, car=False, tags=("crowd", "moto"),
                     note="на мопеде к сходке: жёлтый суперкар, розовая, толпа"),
    "a_lumber": dict(src="art", lo=374.2, hi=405.8, hit=None, car=False, tags=("work",),
                     note="лесопилка: таскает брёвна (первая работа)"),
    # Gameplay only (gon) — убраны 27.11: в файле поворот 90° (display matrix), h264/hevc_cuvid отдаёт кадр без
    # поворота, а сверка процессором — с поворотом → «мусор»; плюс звук в файле кончается на 13:10.
    # RAW #3 креатора (2532×1170, 50 к/с → 30)
    "f1_moped": dict(src="f1", lo=232.2, hi=256.0, hit=247.6, car=False, tags=("moto", "fail"),
                     note="мопед ночью, слетел, снова поехал"),
    "f1_brawl": dict(src="f1", lo=256.0, hi=279.8, hit=None, car=False, tags=("fight", "chaos", "crowd"),
                     note="после падения — драка с тыквоголовыми"),
    "f1_brawl2": dict(src="f1", lo=289.2, hi=320.8, hit=None, car=False, tags=("fight", "chaos"),
                      note="массовая драка с костюмами (вид сверху)"),
    "f3_jump":  dict(src="f3", lo=232.2, hi=263.8, hit=253.0, hit_end=254.8, car=True, tags=("crash", "speed"),
                     note="ночная трасса: тачка улетает в воздух"),
    "f3_rail":  dict(src="f3", lo=706.2, hi=737.8, hit=727.5, car=True, tags=("crash",),
                     note="ночью влетел в отбойник у здания"),
    "f3_nightdrift": dict(src="f3", lo=605.2, hi=636.8, hit=None, car=True, tags=("drift", "speed"),
                          note="ночной дрифт, следы шин"),
    "f4_bike":  dict(src="f4", lo=348.2, hi=379.8, hit=None, car=False, tags=("moto", "chaos"),
                     note="мотоцикл, на него запрыгивает девочка-волшебница"),
    "f5_moped1": dict(src="f5", lo=217.2, hi=242.8, hit=221.5, car=False, tags=("moto", "fail"),
                      note="мопед в отбойник, дальше по траве"),
    "f5_moped2": dict(src="f5", lo=282.2, hi=305.8, hit=284.5, car=False, tags=("moto", "fail"),
                      note="мопед: падение и разгон до 60"),
    "f5_moped3": dict(src="f5", lo=321.2, hi=352.8, hit=331.9, car=False, tags=("moto", "fail"),
                      note="мопед влетел в ограждение"),
    "f5_moped4": dict(src="f5", lo=362.2, hi=388.8, hit=378.5, car=False, tags=("moto", "fail"),
                      note="мопед по двору → в машину"),
    "f5_exam":  dict(src="f5", lo=535.2, hi=564.8, hit=None, car=True, tags=("work",),
                     note="автошкола: экзаменационная площадка с метками"),
    "f6_street": dict(src="f6", lo=123.2, hi=142.0, hit=None, car=False, tags=("fight", "crowd"),
                      note="улица: толпа, драка, кто-то лежит"),
    "f6_brawl": dict(src="f6", lo=142.0, hi=165.8, hit=None, car=False, tags=("fight", "chaos"),
                     note="уличная драка (Хабиб)"),
    "f6_drift": dict(src="f6", lo=399.2, hi=418.0, hit=406.1, car=True, tags=("drift", "speed"),
                     note="камуфляжная тачка с неоном: занос, разворот"),
    "f6_crash": dict(src="f6", lo=418.0, hi=436.8, hit=427.5, car=True, tags=("crash", "drift"),
                     note="та же тачка: удар, обломки"),
}


def log(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------- текст ----------------
_FC: dict = {}
_EMO = re.compile("([\U0001F300-\U0001FAFF☀-➿]️?)")


def font(px: int, path: Path = F_BLACK) -> ImageFont.FreeTypeFont:
    k = (px, str(path))
    if k not in _FC:
        _FC[k] = ImageFont.truetype(str(path), px)
    return _FC[k]


def runs(s: str) -> list[tuple[bool, str]]:
    out, i = [], 0
    for m in _EMO.finditer(s):
        if m.start() > i:
            out.append((False, s[i:m.start()]))
        out.append((True, m.group(0)))
        i = m.end()
    if i < len(s):
        out.append((False, s[i:]))
    return out


def emoji_img(e: str, px: int) -> Image.Image:
    cps = [f"{ord(c):x}" for c in e]
    for name in ("-".join(cps), "-".join(c for c in cps if c != "fe0f")):
        p = EMOJI / f"{name}.png"
        if p.exists():
            return Image.open(p).convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)
    raise FileNotFoundError(f"нет эмодзи {cps}")


def line_w(f: ImageFont.FreeTypeFont, s: str) -> float:
    return sum(f.size * 1.1 if e else f.getlength(t) for e, t in runs(s))


def draw_line(img: Image.Image, cx: float, base: float, s: str, f, fill, stroke: int = 0, sfill=None) -> None:
    d = ImageDraw.Draw(img)
    px = f.size
    x = cx - line_w(f, s) / 2
    for e, t in runs(s):
        if e:
            img.alpha_composite(emoji_img(t, round(px * 1.0)), (round(x + px * 0.05), round(base - px * 0.84)))
            x += px * 1.1
        else:
            d.text((x, base), t, font=f, anchor="ls", fill=fill, stroke_width=stroke, stroke_fill=sfill)
            x += f.getlength(t)


def split_lines(text: str) -> list[str]:
    """Текст ТЗ с «|» в местах переноса (по смыслу) → строки."""
    return [s.strip() for s in text.split("|")]


def _fit(lines: list[str], px: int, max_w: int, max_h: int, lead: float, path: Path = F_BLACK) -> int:
    while px > 40:
        f = font(px, path)
        asc, desc = f.getmetrics()
        th = round(px * lead) * (len(lines) - 1) + asc + desc
        if max(line_w(f, s) for s in lines) <= max_w and th <= max_h:
            break
        px -= 2
    else:
        raise SystemExit(f"не влезает даже 40 px: {lines}")
    return px


def cap_layer(text: str, wy: int, style: str, px: int = 64, tilt: float = 0.0) -> Image.Image:
    """Кэпшн над окном на чёрном (полоса 205…wy−28), по центру: plate — тёмный текст на белой плашке (POV-кэпшн
    плашкой), white — белый TikTok Sans с мягкой тенью (1738 v2). tilt — наклон плашки (°)."""
    lines = split_lines(text)
    top, bot = 205, wy - 28
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if style == "plate":
        padx, pady = 26, 18
        px = _fit(lines, px, 716 - (22 if tilt else 0), bot - top - 2 * pady - (30 if tilt else 0), 1.18, F_XB)
        f = font(px, F_XB)
        asc, desc = f.getmetrics()
        adv = round(px * 1.18)
        th = adv * (len(lines) - 1) + asc + desc
        tw = max(line_w(f, s) for s in lines)
        bw, bh = round(tw + 2 * padx), th + 2 * pady
        pl = Image.new("RGBA", (bw + 60, bh + 60), (0, 0, 0, 0))
        sh = Image.new("RGBA", pl.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((30, 36, 30 + bw, 36 + bh), radius=26, fill=(0, 0, 0, 110))
        pl.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))
        ImageDraw.Draw(pl).rounded_rectangle((30, 30, 30 + bw, 30 + bh), radius=26, fill=(255, 255, 255, 250))
        for i, s in enumerate(lines):
            draw_line(pl, pl.width / 2, 30 + pady + i * adv + asc, s, f, (18, 18, 18, 255))
        if tilt:
            pl = pl.rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True)
        cy = (top + bot) // 2
        img.alpha_composite(pl, (W // 2 - pl.width // 2, cy - pl.height // 2 + 4))
    else:
        px = _fit(lines, px, 770, bot - top, 1.16)
        f = font(px)
        asc, desc = f.getmetrics()
        adv = round(px * 1.16)
        th = adv * (len(lines) - 1) + asc + desc
        y0 = top + (bot - top - th) // 2
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for i, s in enumerate(lines):
            draw_line(sh, W / 2, y0 + i * adv + asc + 4, s, f, (0, 0, 0, 170))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5)))
        for i, s in enumerate(lines):
            draw_line(img, W / 2, y0 + i * adv + asc, s, f, (255, 255, 255, 255))
    return img


def day_px(tag: str, text: str, wy: int) -> int:
    """Кегль кэпшна 1917 при окне на wy (0 — не влезает)."""
    ft = font(50)
    tag_h = sum(ft.getmetrics()) + 14
    try:
        return _fit(split_lines(text), 60, 770, wy - 50 - 205 - tag_h - 14, 1.14)
    except SystemExit:
        return 0


def eff_wys(cfg: dict, ti: int) -> list[int]:
    """Высоты окна для текста: длинный кэпшн 1917 (бирка + 3–4 строки) опускает окно, пока кегль не ≥ 46."""
    if not cfg.get("money"):
        return list(cfg["wys"])
    tag, text = cfg["texts"][ti][0], cfg["texts"][ti][1]
    need = next((w for w in range(min(cfg["wys"]), 640, 10) if day_px(tag, text, w) >= 46), 640)
    return sorted({max(w, need) for w in cfg["wys"]})


def cap_day_layer(tag: str, text: str, wy: int) -> Image.Image:
    """1917: «день N:» — жёлтая бирка (чёрный текст), ниже остальной кэпшн белым; над счётчиком на верхнем краю окна."""
    lines = split_lines(text)
    top, bot = 205, wy - 50
    tag_px = 50
    ft = font(tag_px)
    tasc, tdesc = ft.getmetrics()
    tag_h = tasc + tdesc + 14
    px = _fit(lines, 60, 770, bot - top - tag_h - 14, 1.14)
    f = font(px)
    asc, desc = f.getmetrics()
    adv = round(px * 1.14)
    th = adv * (len(lines) - 1) + asc + desc
    y0 = top + (bot - top - (tag_h + 14 + th)) // 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tw = ft.getlength(tag)
    box = (round(W / 2 - tw / 2 - 22), y0, round(W / 2 + tw / 2 + 22), y0 + tag_h)
    ImageDraw.Draw(img).rounded_rectangle(box, radius=14, fill=(255, 214, 10, 255))
    ImageDraw.Draw(img).text((W / 2, y0 + 7 + tasc), tag, font=ft, anchor="ms", fill=(12, 12, 12, 255))
    ty = y0 + tag_h + 14
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for i, s in enumerate(lines):
        draw_line(sh, W / 2, ty + i * adv + asc + 4, s, f, (0, 0, 0, 170))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5)))
    for i, s in enumerate(lines):
        draw_line(img, W / 2, ty + i * adv + asc, s, f, (255, 255, 255, 255))
    return img


def save_layer(img: Image.Image, path: Path, what: str) -> tuple[Path, int, int]:
    """Слой во весь кадр → проверка безопасной рамки → обрезка по себе (чётные x, y) → PNG атомарно. → (путь, x, y)."""
    bad = check_overlay(img)
    if bad and all(("снизу" in b or "сверху" in b) for b in bad):    # 27.11: вылет на ≤ 80 px — сдвинуть внутрь рамки
        bb0 = img.getbbox()
        dy = (1540 - bb0[3] - 2) if any("снизу" in b for b in bad) else (200 - bb0[1] + 2)
        if abs(dy) <= 80:
            moved = Image.new("RGBA", img.size, (0, 0, 0, 0))
            moved.alpha_composite(img, (0, dy)) if dy >= 0 else moved.alpha_composite(img.crop((0, -dy, img.width, img.height)))
            img, bad = moved, check_overlay(moved)
    if bad:
        raise SystemExit(f"{what}: вне безопасной зоны {bad}")
    bb = img.getbbox()
    x, y = bb[0] // 2 * 2, bb[1] // 2 * 2
    meta = path.with_suffix(".xy")
    if not (path.exists() and meta.exists()):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.stem}.{os.getpid()}_{threading.get_ident()}.png")
        img.crop((x, y, bb[2], bb[3])).save(tmp, compress_level=1)
        try:
            tmp.replace(path)
        except PermissionError:
            tmp.unlink(missing_ok=True)
        meta.write_text(f"{x} {y}")
    return path, x, y


def cached_layer(key: str, make, what: str) -> tuple[Path, int, int]:
    p = MW / "layers" / f"{hashlib.md5(key.encode()).hexdigest()[:14]}.png"
    if p.exists() and p.with_suffix(".xy").exists():
        x, y = (int(v) for v in p.with_suffix(".xy").read_text().split())
        return p, x, y
    return save_layer(make(), p, what)


# ---------------- плашка промокода ----------------
GRADS = {"yellow": ((255, 214, 10), (255, 140, 0), (120, 45, 0), (70, 30, 0)),
         "orange": ((255, 170, 0), (255, 84, 0), (110, 25, 0), (60, 14, 0))}


def promo_base(code: str, sub: str, grad: str) -> Image.Image:
    """Плашка «КОД / Промокод в описании 👇»: градиент жёлтый→оранжевый (клиент 18.11: не фиолетовым), белая рамка."""
    c0, c1, stroke, subc = GRADS[grad]
    pw, ph, m = 720, 300, 30
    img = Image.new("RGBA", (pw + 2 * m, ph + 2 * m), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m + 6, m + 12, m + pw + 6, m + ph + 12), radius=46, fill=(0, 0, 0, 120))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
    g = np.linspace(0, 1, ph, dtype=np.float32)[:, None]
    col = (np.array(c0, np.float32) * (1 - g) + np.array(c1, np.float32) * g)[:, None, :].repeat(pw, 1)
    pl = Image.fromarray(np.dstack([col, np.full(col.shape[:2], 255, np.float32)]).astype(np.uint8), "RGBA")
    mk = Image.new("L", pl.size, 0)
    ImageDraw.Draw(mk).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=46, fill=255)
    img.paste(pl, (m, m), mk)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((m, m, m + pw, m + ph), radius=46, outline=(255, 255, 255, 255), width=5)
    fpx = 150
    while font(fpx).getlength(code) > pw - 90:
        fpx -= 4
    d.text((img.width / 2, m + 158), code, font=font(fpx), anchor="ms", fill=(255, 255, 255, 255), stroke_width=7,
           stroke_fill=stroke + (255,))
    fs = 48
    while line_w(font(fs, F_XB), sub) > pw - 60:
        fs -= 2
    draw_line(img, img.width / 2, m + 246, sub, font(fs, F_XB), subc + (255,))
    return img


ANIM = {   # покадрово: (масштаб, сдвиг по y, поворот°, прозрачность) первых кадров; дальше — покой
    "pop":   [(0.6, 0, 0, 1), (0.85, 0, 0, 1), (1.04, 0, 0, 1), (1.08, 0, 0, 1), (1.03, 0, 0, 1)],
    "drop":  [(1.0, -80, 0, 0.35), (1.0, -48, 0, 0.7), (1.0, -16, 0, 1), (1.0, 10, 0, 1), (1.0, 14, 0, 1),
              (1.0, 6, 0, 1), (1.0, -2, 0, 1)],
    "swing": [(0.7, 0, -9, 1), (0.9, 0, -5, 1), (1.05, 0, 3, 1), (1.04, 0, 4, 1), (1.01, 0, 1.5, 1)],
}


def promo_seq(code: str, sub: str, grad: str, anim: str, tilt: float, cy: int, plen: float) -> tuple[Path, int]:
    """Кадры плашки (полоса 1080×560 вокруг cy) → (папка с p_%03d.png, y полосы). Кэш на машину/папку."""
    key = f"{code}|{sub}|{grad}|{anim}|{tilt}|{cy}|{plen}"
    dd = MW / "layers" / f"promo_{code}_{hashlib.md5(key.encode()).hexdigest()[:10]}"
    CH = 560
    y = (cy - CH // 2) // 2 * 2
    if (dd / "ok").exists():
        return dd, y
    base = promo_base(code, sub, grad)
    n = round(plen * FPS)
    tmp = dd.with_name(dd.name + f".tmp{os.getpid()}_{threading.get_ident()}")
    tmp.mkdir(parents=True, exist_ok=True)
    seq = ANIM[anim]
    for i in range(n):
        k, dy, ang, a = seq[i] if i < len(seq) else (1.0, 0, 0, 1.0)
        if i >= n - 4:                                       # уход: чуть меньше и прозрачнее
            j = i - (n - 4) + 1
            k, a = 1.0 - 0.04 * j, 1.0 - 0.24 * j
        im = base.resize((max(2, round(base.width * k)), max(2, round(base.height * k))), Image.Resampling.BILINEAR)
        if ang + tilt:
            im = im.rotate(ang + tilt, resample=Image.Resampling.BICUBIC, expand=True)
        if a < 1:
            im.putalpha(im.getchannel("A").point(lambda v, a_=a: round(v * a_)))
        fr = Image.new("RGBA", (W, CH), (0, 0, 0, 0))
        fr.alpha_composite(im, (W // 2 - im.width // 2, CH // 2 - im.height // 2 + dy))
        if i == len(seq):                                    # кадр покоя — в безопасной рамке
            full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            full.alpha_composite(fr, (0, y))
            if bad := check_overlay(full):
                shutil.rmtree(tmp, ignore_errors=True)
                raise SystemExit(f"плашка {code} вне безопасной зоны: {bad}")
        fr.save(tmp / f"p_{i:03d}.png", compress_level=1)
    (tmp / "ok").write_text("1")
    try:
        os.replace(tmp, dd)
    except OSError:                                          # соседний поток/машина успели первыми
        shutil.rmtree(tmp, ignore_errors=True)
    return dd, y


# ---------------- звук ----------------
def load_audio(path: Path, t0: float, dur: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t0):.3f}", "-t", f"{dur + 0.05:.3f}", "-i", str(path),
                          "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
    n = int(round(dur * SR))
    if len(a) < n:
        a = np.concatenate([a, np.zeros((n - len(a), 2), np.float32)])
    return a[:n]


def loud_db(a: np.ndarray) -> float:
    m = a.mean(1) if a.ndim == 2 else a
    w = int(0.4 * SR)
    n = len(m) // w
    if n < 1:
        return -70.0
    e = (m[: n * w].reshape(n, w) ** 2).mean(1)
    e = e[e > 1e-7]
    if not len(e):
        return -70.0
    e = e[e > e.mean() * 0.1]
    return float(10 * np.log10(e.mean() + 1e-12))


def lufs(a: np.ndarray) -> float:
    """Громкость по BS.1770 (K-фильтр, блоки 400 мс, пороги −70 и −10 LU) — та же мера, что loudnorm/ebur128."""
    from scipy.signal import lfilter
    x = a if a.ndim == 2 else a[:, None]
    x = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585],
                x, axis=0)
    x = lfilter([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621], x, axis=0)
    blk, hop = int(0.4 * SR), int(0.1 * SR)
    if len(x) < blk:
        return -70.0
    cs = np.concatenate([np.zeros((1, x.shape[1])), np.cumsum(x.astype(np.float64) ** 2, axis=0)])
    st = np.arange(0, len(x) - blk + 1, hop)
    z = ((cs[st + blk] - cs[st]) / blk).sum(1)
    lk = -0.691 + 10 * np.log10(z + 1e-12)
    z = z[lk > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


_MSS: dict = {}
_MSS_LOCK = threading.Lock()


def music_ss(track: Path, dur: float = 15.0) -> float:
    """Начало музыки: самый «живой» кусок длины dur, с сильной доли (как 1647)."""
    with _MSS_LOCK:
        if str(track) in _MSS:
            return _MSS[str(track)]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(track), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    hop = 400
    m = len(a) // hop
    rms = np.sqrt((a[:m * hop].reshape(m, hop) ** 2).mean(1) + 1e-9)
    win = round(dur / 0.05)
    cs = np.concatenate([[0], np.cumsum(rms)])
    mean = (cs[win:] - cs[:-win]) / win if len(cs) > win else np.array([0.0])
    lim = max(1, len(mean) - 60)
    start = int(np.argmax(mean[40:lim])) + 40 if lim > 40 else 0
    flux = np.maximum(0, np.diff(rms, prepend=rms[0]))
    lo, hi = max(0, start - 20), min(len(flux), start + 20)
    v = round((lo + int(np.argmax(flux[lo:hi]))) * 0.05, 2) if hi > lo else 0.0
    with _MSS_LOCK:
        _MSS[str(track)] = v
    return v


def write_wav(a: np.ndarray, dest: Path) -> None:
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())


_STEM_LOCK = threading.Lock()


def scene_stems(sids: list[str]) -> None:
    """Звук моментов без голосов войса: demucs htdemucs (сумма drums+bass+other) → wav в общей папке (один раз)."""
    todo = [s for s in sids if not stem_path(s).exists()]
    if not todo:
        return
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = get_model("htdemucs").to(dev).eval()
    for sid in todo:
        sc = SCENES[sid]
        t0, t1 = sc["lo"] - 1.0, sc["hi"] + 1.0
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i",
                              str(SRCV[sc.get("src", "g1")]), "-vn",
                              "-ac", "2", "-ar", str(model.samplerate), "-f", "f32le", "-"], capture_output=True).stdout
        a = torch.from_numpy(np.frombuffer(raw, np.float32).reshape(-1, 2).T.copy())
        p = stem_path(sid)
        p.parent.mkdir(parents=True, exist_ok=True)
        if a.shape[1] < model.samplerate:                    # запись без звука (Gameplay only) — тишина: игра молчит
            with wave.open(str(p), "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(model.samplerate)
                wf.writeframes(np.zeros((int((t1 - t0) * model.samplerate), 2), "<i2").tobytes())
            log(f"звук без голосов: {sid} — в записи нет звука, тишина")
            continue
        ref = a.mean(0)
        mu_, sd_ = ref.mean(), ref.std() + 1e-8
        with torch.no_grad():
            out = apply_model(model, ((a - mu_) / sd_)[None], device=dev, split=True, overlap=0.25, progress=False)[0]
        out = out * sd_ + mu_
        nov = sum(out[i] for i, n in enumerate(model.sources) if n != "vocals").cpu().numpy().T
        p = stem_path(sid)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.stem + f".{os.getpid()}.tmp.wav")
        with wave.open(str(tmp), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(model.samplerate)
            wf.writeframes((np.clip(nov, -1, 1) * 32767).astype("<i2").tobytes())
        tmp.replace(p)
        log(f"звук без голосов: {sid} ({t1 - t0:.0f} с)")
    del model
    if dev == "cuda":
        torch.cuda.empty_cache()


def stem_path(sid: str) -> Path:
    sc = SCENES[sid]
    return MW / "stems" / f"{sid}_{sc.get('src', 'g1')}_{sc['lo'] - 1.0:.1f}_{sc['hi'] + 1.0:.1f}.wav"


# ---------------- сцена (1841 / 1919 / 1918) ----------------
def snap(t: float, fps: float) -> float:
    """Старт на сетке кадров записи (−¼ кадра): видеокарта и процессор берут один и тот же кадр."""
    return (round(t * fps) - 0.25) / fps


def hit_ok(sc: dict, S: float, dur: float, P0: float, plen: float) -> bool:
    """Удар/кувырок не под плашкой промо: удар ≤ 5.5 с (и кувырок кончился до плашки) или ≥ 8.5 с."""
    if sc.get("hit") is None:
        return True
    h = sc["hit"] - S
    he = (sc.get("hit_end") or sc["hit"]) - S
    # запас 0.05 с: старт потом прилипает к сетке кадров записи (сдвиг < 1 кадра)
    return (2.0 <= h <= P0 - 1.55 and he <= P0 + 0.3) or (P0 + plen + 0.35 <= h <= dur - 1.2)


def valid_starts(sid: str, dur: float, P0: float, plen: float) -> list[float]:
    sc = SCENES[sid]
    out, s = [], sc["lo"]
    while s + dur <= sc["hi"] + 1e-6:
        if hit_ok(sc, s, dur, P0, plen):
            out.append(round(s, 2))
        s += 0.1
    return out


_POOL: dict = {}


def text_pool(cfg: dict, ti: int) -> list[str]:
    """Моменты текста: все моменты с общими тегами (1918 — только машины), у которых есть старт
    с ударом не под плашкой; порядок перемешан по тексту — разные тексты начинают с разных моментов."""
    key = (cfg["pid"], ti)
    if key not in _POOL:
        text, sel = cfg["texts"][ti]
        ids = [sid for sid, sc in SCENES.items() if set(sc.get("tags", ())) & set(sel)]   # sel — теги (не id)
        if cfg.get("car_only"):
            ids = [i for i in ids if SCENES[i].get("car")]
        ids = [i for i in ids if valid_starts(i, cfg["dur"], cfg["promo_t"], cfg["promo_len"])]
        random.Random(f"{cfg['pid']}-{ti}").shuffle(ids)
        if not ids:
            raise SystemExit(f"{cfg['pid']}: у текста {text} нет моментов")
        _POOL[key] = ids
    return _POOL[key]


def scene_plan(cfg: dict, ti: int, k: int, seed) -> dict:
    """План ролика: момент текста (по кругу k), старт (удар не на плашке промо), кроп/зум, окно, трек."""
    rng = random.Random(seed)
    text = cfg["texts"][ti][0]
    pool = text_pool(cfg, ti)
    sid = pool[k % len(pool)]
    sc = SCENES[sid]
    src = sc.get("src", "g1")
    sw, sh, sfps = src_info(src)
    dur = cfg["dur"]
    N = round(dur * FPS)
    P0, plen = cfg["promo_t"], cfg["promo_len"]
    S = snap(rng.choice(valid_starts(sid, dur, P0, plen)), sfps)
    hit = None if sc.get("hit") is None else round(sc["hit"] - S, 3)
    punch = bool(cfg.get("punch")) and hit is not None and 1.0 < hit < dur - 1.0
    zp = cfg.get("punch_z", 1.12) if punch else 1.0
    short = min(sw, sh)
    z = rng.uniform(1.06, min(1.30, ZMAX / zp))
    side = -(-int(short / z) // 2) * 2 + (2 if int(short / z) % 2 == 0 else 0)   # чётная сторона ≥ short/z
    z = round(short / side, 4)
    if sw >= sh:                                             # горизонтальная запись: окно по низу (чат сверху срезан)
        cx = sw * sc.get("cx", 0.5) + rng.uniform(-0.03, 0.03) * sw
        x0 = int(min(max(cx - side / 2, 0), sw - side)) // 2 * 2
        if sc.get("cy") is None:
            y0 = int(max(0, sh - side - rng.uniform(0, 0.037 * sh))) // 2 * 2
        else:
            y0 = int(min(max(sc["cy"] * sh - side / 2 + rng.uniform(-0.03, 0.03) * sh, 0), sh - side)) // 2 * 2
    else:                                                    # вертикальная запись: квадрат вокруг героя по высоте
        x0 = int(min(max((sw - side) / 2 + rng.uniform(-0.03, 0.03) * sw, 0), sw - side)) // 2 * 2
        y0 = int(min(max(sc.get("cy", 0.5) * sh - side / 2 + rng.uniform(-0.02, 0.02) * sh, 0), sh - side)) // 2 * 2
    wy = rng.choice(cfg["wys"])
    track = rng.choice(cfg["music"])
    return dict(pid=cfg["pid"], ti=ti, text=text, sid=sid, src=src, S=round(S, 4), N=N, dur=dur, fps=FPS, wy=wy,
                crop=[x0, y0, side, side], z=z, punch=punch, z_total=round(z * zp, 4), hit=hit, P0=P0, plen=plen,
                track=str(track), m_ss=round(max(0.0, music_ss(track) + rng.uniform(-3, 3)), 2), wi=rng.randrange(2),
                tilt=cfg["tilt"](ti) if callable(cfg.get("tilt")) else 0.0)


def scene_layers(cfg: dict, v: dict) -> tuple[tuple, tuple]:
    st = cfg["cap_style"]
    cap = cached_layer(f"cap|{cfg['pid']}|{v['text']}|{v['wy']}|{st}|{v['tilt']}",
                       lambda: cap_layer(v["text"], v["wy"], st, cfg.get("cap_px", 64), v["tilt"]), f"кэпшн {v['text']}")
    pr = promo_seq(cfg["code"], cfg["promo_sub"], cfg["grad"], cfg["anim"], cfg.get("promo_tilt", 0.0),
                   v["wy"] + cfg.get("promo_dy", 210), v["plen"])
    return cap, pr


def scene_audio(cfg: dict, v: dict, dest: Path) -> None:
    n = v["N"] * SR // FPS
    dur = n / SR
    sc = SCENES[v["sid"]]
    game = load_audio(stem_path(v["sid"]), v["S"] - (sc["lo"] - 1.0), dur)
    lg = lufs(game)
    if lg > -60:
        game *= 10 ** ((cfg["game_db"] - lg) / 20)
    mu = load_audio(Path(v["track"]), v["m_ss"], dur)
    mu *= 10 ** ((cfg["music_db"] - lufs(mu)) / 20)        # LUFS: игра ≈ −16, музыка ≈ −22 (юзер 27.11: игра громче)
    t = np.arange(n, dtype=np.float32) / SR
    env = np.ones(n, np.float32)
    env = np.minimum(env, np.clip(t / 0.15, 0, 1))
    env = np.minimum(env, np.clip((dur - t) / 0.6, 0, 1))
    sfx = np.zeros_like(game)
    if v["punch"]:                                           # на ударе: музыка проседает, бум
        h = v["hit"]
        duck = np.clip(np.minimum((t - (h - 0.1)) / 0.08, ((h + 1.3) - t) / 0.5), 0, 1)
        env *= 1 - 0.75 * duck
        p, st, ln = BOOM
        b = load_audio(p, st, ln)
        b *= 10 ** ((-12.5 - loud_db(b)) / 20)
        i0 = int(h * SR)
        k = min(len(b), n - i0)
        if k > 0:
            sfx[i0:i0 + k] += b[:k]
    mu *= env[:, None]
    for path, t_, ln, db in ((WHOOSH[v["wi"]], v["P0"] - 0.22, 0.9, -24.0), (POP[v["wi"]], v["P0"], 0.5, -19.0)):
        s_ = load_audio(path, 0.0, ln)
        s_ *= 10 ** ((db - loud_db(s_)) / 20)
        i0 = max(0, int(t_ * SR))
        k = min(len(s_), n - i0)
        sfx[i0:i0 + k] += s_[:k]
    mix = game + mu + sfx
    fo = int(0.4 * SR)
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    write_wav(finish_mix(mix), dest)


def finish_mix(mix: np.ndarray) -> np.ndarray:
    """Итог звука в numpy (27.11, вместо ffmpeg loudnorm — тот гонит 192 кГц и ест ~⅓ процессора сборки):
    −13.0 LUFS по BS.1770 и мягкий предел −2 dBFS (tanh) → после AAC ≈ −14…−13 LUFS, пик ≤ −1 dBTP."""
    mix = mix * 10 ** ((-13.0 - lufs(mix)) / 20)
    c = 10 ** (-2 / 20)
    return (c * np.tanh(mix / c)).astype(np.float32)


LOUD = ["-ar", str(SR), "-c:a", "aac", "-b:a", "160k"]          # громкость уже в numpy (finish_mix)


def win_input(path: Path, crop) -> tuple[list, str]:
    """Вход окна 1:1: h264_cuvid режет кроп; масштаб в распаковщике — только если кроп ≤ 1080 (увеличение).
    27.11 замер (1916 партия, RAW #3 2532×1170): -resize с уменьшением (кроп 1096–1104 → 1080) даёт другую картинку
    (разница с процессором 3,5–8,6 против 0,1) → сверка «сдвиги/мусор» у 80 % роликов. Уменьшение — обычным scale."""
    if crop[2] > WS:
        return G.gpu_input(path, crop=tuple(crop)), f"scale={WS}:{WS}:flags=area,"
    return G.gpu_input(path, crop=tuple(crop), resize=(WS, WS)), ""


def run_ff(cmd: list, timeout: int = 600) -> None:
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode:
        raise RuntimeError("ffmpeg: " + r.stderr[-800:])


def scene_render(cfg: dict, v: dict, dest: Path, keep: Path) -> None:
    keep.mkdir(parents=True, exist_ok=True)
    (cp, cx, cy), (pdir, py) = scene_layers(cfg, v)
    scene_audio(cfg, v, keep / "a.wav")
    N, dur = v["N"], v["N"] / FPS
    vin, sc_ = win_input(SRCV[v.get("src", "g1")], v["crop"])
    fc = f"[0:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={N},setpts=PTS-STARTPTS,{sc_}setsar=1,format=yuv420p[w0];"
    last = "w0"
    if v["punch"]:                                           # наезд на ударе (держим 1 с) — простой кроп центра
        c = int(WS / cfg.get("punch_z", 1.12)) // 2 * 2
        o = (WS - c) // 2
        f0, f1 = round(v["hit"] * FPS), round(v["hit"] * FPS) + FPS - 1
        fc += (f"[w0]split[wa][wb];[wb]crop={c}:{c}:{o}:{o},scale={WS}:{WS}:flags=bicubic,setsar=1[wz];"
               f"[wa][wz]overlay=0:0:enable='between(n,{f0},{f1})'[w1];")
        last = "w1"
    fc += (f"[{last}]pad={W}:{H}:0:{v['wy']}:black,setsar=1[bg];[bg][1:v]overlay={cx}:{cy}[o0];"
           f"[2:v]setpts=PTS-STARTPTS+{v['P0']:.3f}/TB[pr];[o0][pr]overlay=0:{py}:eof_action=pass,format=yuv420p[v]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['S']:.4f}", "-t", f"{dur + 0.4:.3f}",
           *vin, "-i", str(cp),
           "-framerate", str(FPS), "-i", str(pdir / "p_%03d.png"), "-i", str(keep / "a.wav"),
           "-filter_complex", fc, "-map", "[v]", "-map", "3:a", "-frames:v", str(N), "-r", str(FPS), *G.NVENC,
           *LOUD, "-t", f"{dur:.3f}", *G.CLEAN, str(tmp)]
    run_ff(cmd)
    tmp.replace(dest)


# ---------------- войс (1916 / 1917): моменты и субтитры 1738 v2 / 1739 ----------------
V = B = None
M39: dict = {}
_VLOCK = threading.Lock()


def voice_env():
    """build_1738_v2 (моменты 1738 + 1739, слова demucs+whisper) с настройками партий 1738 v2 / 1739 (23.11)."""
    global V, B, M39
    with _VLOCK:
        if V is not None:
            return V, B
        import build_1738_v2 as V_
        B_ = V_.B
        B_.out_fps = lambda key: FPS                         # правило 27.11: всегда 30 к/с (RAW #3 50 к/с → 30)
        B_.load_moments()
        for mid, w in V_.KEEP.items():                       # как build_1738_v2.main
            mm = B_.MOMENTS[mid]
            mm["w"] = w
            mm["k1"], mm["b"] = V_.ENDS[mid]
            if mid == "f6_habib":
                mm["k0"] = 151.9
            lo, hi = mm.get("dur") or B_.PROJ["1738"]["dur"]
            mm["dur"] = (min(lo, 10.6), max(hi, 16.5))
        M39 = json.loads((ROOT / "output" / "_work" / "1739f" / "moments_1739.json").read_text(encoding="utf-8"))
        for mid, d in M39.items():                           # как build_1739_fast.apply_review
            m = B_.MOMENTS[mid]
            for k in ("k0", "k1", "b", "a", "s0", "keys", "hx", "hy"):
                if k in d:
                    m[k] = d[k]
            m["w"] = d["w"]
            m["button"] = True
            m["dur"] = tuple(d.get("dur", (15.0, 19.0)))
            m["fix"] = list(m.get("fix") or []) + [tuple(x) for x in d.get("fix", [])]
            ws = V_.WV2.get(mid, [])
            for src_, dst_ in d.get("wfix", []):
                n_ = len(src_)
                for i in range(len(ws) - n_ + 1):
                    if [V_._nw(w[2]) for w in ws[i:i + n_]] == [V_._nw(s_) for s_ in src_]:
                        tail = ws[i + n_ - 1][2][len(ws[i + n_ - 1][2].rstrip(".,!?…")):]
                        for j, s_ in enumerate(dst_[:n_]):
                            ws[i + j][2] = s_ + (tail if j == n_ - 1 else "")
            m.pop("_sp2", None)
        V, B = V_, B_
        return V, B


def voice_crop(m: dict, rng: random.Random) -> tuple[list, float]:
    """Кроп 1:1: сторона 76–100 % высоты исходника (зум ≤ 1.32), герой по центру ±10 % и на 42–62 % высоты окна."""
    sw, sh, _ = B.src_info(m["src"])
    s = int(rng.uniform(0.76, 1.0) * sh) // 2 * 2
    cx = m["hx"] * sw + rng.uniform(-0.10, 0.10) * s
    x0 = int(min(max(cx - s / 2, 0), sw - s)) // 2 * 2
    hy = m["hy"] * sh
    lo, hi = max(0.0, hy - 0.62 * s), min(sh - s, hy - 0.42 * s)
    y0 = int(rng.uniform(lo, hi) if hi >= lo else min(max(hy - 0.5 * s, 0), sh - s)) // 2 * 2
    return [x0, y0, s, s], round(sh / s, 4)


def karaoke_items(m: dict, S: float, Dv: float) -> list:
    """Куски по 1–4 слова (как subs_v2) с началом каждого слова — для подсветки текущего слова."""
    ws = [w for w in V.words_v2(m) if S - 0.05 <= w[0] < S + Dv - 0.2 and w[0] <= m["k1"] + 0.05]
    chunks, cur = [], []
    for w in ws:
        if cur and (w[0] - cur[-1][1] > 0.3 or len(cur) >= 4 or len(" ".join(x[2] for x in cur + [w])) > 26
                    or cur[-1][2][-1:] in ".?!…"):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    fx = list(m.get("fix") or []) + V.FIX_V2.get(m["id"], [])
    items = []
    for c in chunks:
        txt = B.clean_sub(" ".join(x[2] for x in c), fx)
        if txt and re.search(r"\w", txt):
            s, e = V.snap_speech(m["id"], c[0][0], c[-1][1])
            words = txt.split(" ")
            wt = [max(s, x[0]) - S for x in c] if len(words) == len(c) else None
            items.append([max(0.0, s - S), e - S, txt, wt])
    for k in range(1, len(items)):
        items[k][0] = max(items[k][0], min(items[k - 1][1], items[k][0] + 0.15))
    out = []
    for k, (a, e, txt, wt) in enumerate(items):
        nb = items[k + 1][0] if k + 1 < len(items) else Dv
        b = min(max(e + 0.15, a + 0.45), nb - 0.03, Dv)
        if b - a > 0.15:
            if wt:
                wt = [min(max(a, t_), b - 0.05) for t_ in wt]
                wt[0] = a
            out.append((round(a, 3), round(b, 3), txt, [round(t_, 3) for t_ in wt] if wt else None))
    return out


def karaoke_imgs(txt: str, cy: int, px: int) -> list[Image.Image]:
    """Кусок субтитра: белый с чёрной обводкой; по картинке на каждое слово — текущее слово жёлтое."""
    words = txt.split(" ")
    f = font(px)
    st = max(4, round(px * 0.1))
    sp = f.getlength(" ")

    def width(ws):
        return sum(f.getlength(w_) for w_ in ws) + sp * (len(ws) - 1)
    lines = [list(range(len(words)))]
    if width(words) + 2 * st > 740 and len(words) > 1:
        k = min(range(1, len(words)), key=lambda i: abs(width(words[:i]) - width(words[i:])))
        lines = [list(range(k)), list(range(k, len(words)))]
        while px > 54 and max(width([words[i] for i in ln]) for ln in lines) + 2 * st > 740:
            px -= 2
            f = font(px)
            st = max(4, round(px * 0.1))
            sp = f.getlength(" ")
    while px > 50 and max(width([words[i] for i in ln]) for ln in lines) + 2 * st > 740:
        px -= 2
        f = font(px)
        st = max(4, round(px * 0.1))
        sp = f.getlength(" ")
    asc, desc = f.getmetrics()
    adv = round(px * 1.1)
    top = cy - (adv * (len(lines) - 1) + asc) // 2
    pos = {}
    for li, ln in enumerate(lines):
        x = W / 2 - width([words[i] for i in ln]) / 2
        for i in ln:
            pos[i] = (x, top + li * adv + asc)
            x += f.getlength(words[i]) + sp
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sh)
    for i, (x, y) in pos.items():
        ds.text((x, y + 5), words[i], font=f, anchor="ls", fill=(0, 0, 0, 150), stroke_width=st, stroke_fill=(0, 0, 0, 150))
    shb = sh.filter(ImageFilter.GaussianBlur(5))
    out = []
    for hi in range(len(words)):
        img = shb.copy()
        d = ImageDraw.Draw(img)
        for i, (x, y) in pos.items():
            d.text((x, y), words[i], font=f, anchor="ls", fill=(255, 225, 0, 255) if i == hi else (255, 255, 255, 255),
                   stroke_width=st, stroke_fill=(0, 0, 0, 255))
        out.append(img)
    return out


def money_pill(v_: int, cy: int, px: int = 48) -> Image.Image:
    """1917: счётчик «💰 6 500 ₽» — тёмно-зелёная «игровая» плашка с зелёными цифрами, на верхнем крае окна."""
    f = font(px)
    s = "💰 " + f"{v_:,}".replace(",", " ") + " ₽"
    tw = line_w(f, s)
    asc, desc = f.getmetrics()
    h = asc + desc + 18
    box = (round(W / 2 - tw / 2 - 28), cy - h // 2, round(W / 2 + tw / 2 + 28), cy - h // 2 + h)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + 6, box[2], box[3] + 6), radius=h // 2, fill=(0, 0, 0, 120))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(7)))
    ImageDraw.Draw(img).rounded_rectangle(box, radius=h // 2, fill=(14, 40, 22, 242), outline=(80, 230, 110, 255), width=3)
    draw_line(img, W / 2, box[1] + 9 + asc - 2, s, f, (110, 255, 140, 255))
    return img


def money_chip(txt: str, plus: bool, cy: int, px: int = 40) -> Image.Image:
    f = font(px)
    tw = line_w(f, txt)
    asc, desc = f.getmetrics()
    h = asc + desc + 14
    box = (round(W / 2 - tw / 2 - 24), cy - h // 2, round(W / 2 + tw / 2 + 24), cy - h // 2 + h)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle(box, radius=h // 2, fill=(34, 170, 74, 245) if plus else (222, 46, 46, 245))
    draw_line(img, W / 2, box[1] + 7 + asc - 2, txt, f, (255, 255, 255, 255))
    return img


def voice_plan(cfg: dict, ti: int, k: int, seed) -> dict:
    V_, B_ = voice_env()
    rng = random.Random(seed)
    ent = cfg["texts"][ti]
    mom = ent[-1][k % len(ent[-1])]
    mid = mom[0] if isinstance(mom, (tuple, list)) else mom
    m = B_.MOMENTS[mid]
    S, Dv, P0 = V_.choose_window(m, cfg["proj"], rng)
    N = round(Dv * FPS)
    crop, z = voice_crop(m, rng)
    wy = rng.choice(eff_wys(cfg, ti))
    v = dict(pid=cfg["pid"], ti=ti, mid=mid, src=m["src"], S=round(S, 4), N=N, fps=FPS, dur=round(N / FPS, 3), P0=P0,
             plen=B_.PROMO_LEN, crop=crop, z=z, wy=wy, sub_y=wy + rng.randrange(*cfg["sub_dy"], 2),
             sub_px=rng.choice([74, 78, 82]), track=rng.choice(V_.B.TRACKS), m_ss=round(rng.uniform(2.0, 40.0), 2),
             wi=rng.randrange(2), shade=rng.randrange(1 << 30),
             mus_db=round(cfg.get("music_db", V_.MUS_DB) + rng.uniform(-1.0, 1.0), 2),
             promo_cy=wy + rng.choice(cfg["promo_dys"]))
    if cfg.get("karaoke"):
        v["kara"] = karaoke_items(m, S, N / FPS)
    else:
        v["subs"] = V_.subs_v2(m, S, N / FPS)
    v["meme"] = V_.plan_meme(m, v)
    if cfg.get("money"):
        v0, v1, lab, ev = mom[1]
        t = None
        if v0 != v1:
            t = (ev - S) if ev is not None and 1.0 < ev - S < N / FPS - 2 else 1.6
            t = round(t, 3)
        v["money"] = dict(v0=v0, v1=v1, t=t, chip=(("+" if v1 > v0 else "−") + f"{abs(v1 - v0):,}".replace(",", " ")
                                                     + " ₽" + (f" {lab}" if lab else "")) if v0 != v1 else None,
                          plus=v1 > v0)
    return v


def voice_layers(cfg: dict, v: dict, work: Path) -> tuple[list, list]:
    """PNG-слои → (входы, наложения [(путь, x, y, t0, t1)])."""
    work.mkdir(parents=True, exist_ok=True)
    ovs = []
    ent = cfg["texts"][v["ti"]]
    if cfg.get("money"):
        tag, text = ent[0], ent[1]
        ovs.append((*cached_layer(f"day|{cfg['pid']}|{tag}|{text}|{v['wy']}", lambda: cap_day_layer(tag, text, v["wy"]),
                                  f"кэпшн {tag} {text}"), None, None))
    else:
        text = ent[0]
        ovs.append((*cached_layer(f"cap|{cfg['pid']}|{text}|{v['wy']}|white",
                                  lambda: cap_layer(text, v["wy"], "white", 68), f"хук {text}"), None, None))
    n = 0

    def add(img, t0, t1, what):
        nonlocal n
        n += 1
        ovs.append((*save_layer(img, work / f"l{n:03d}.png", what), t0, t1))
    if v.get("kara") is not None:
        for a, b, txt, wt in v["kara"]:
            if wt:
                ims = karaoke_imgs(txt, v["sub_y"], v["sub_px"])
                for i, im in enumerate(ims):
                    add(im, wt[i], wt[i + 1] if i + 1 < len(wt) else b, f"субтитр {txt}")
            else:
                add(B.sub_img(txt, v["sub_y"], v["sub_px"])[0], a, b, f"субтитр {txt}")
    for a, b, txt in v.get("subs") or []:
        add(B.sub_img(txt, v["sub_y"], v["sub_px"])[0], a, b, f"субтитр {txt}")
    mp = v.get("money")
    if mp:
        cy = v["wy"]
        intro = 0.8
        for k in range(1, 7):                                # счётчик «набегает» с нуля
            add(money_pill(round(mp["v0"] * k / 7 / 10) * 10, cy), (k - 1) * intro / 6, k * intro / 6, "счётчик")
        if mp["t"] is None:
            add(money_pill(mp["v0"], cy), intro, None, "счётчик")
        else:
            t = mp["t"]
            add(money_pill(mp["v0"], cy), intro, t, "счётчик")
            for k in range(1, 6):
                add(money_pill(round(mp["v0"] + (mp["v1"] - mp["v0"]) * k / 6), cy), t + (k - 1) * 0.1, t + k * 0.1,
                    "счётчик")
            add(money_pill(mp["v1"], cy), t + 0.5, None, "счётчик")
            add(money_chip(mp["chip"], mp["plus"], cy + 66), t, t + 1.8, "чип")
    return ovs


def voice_audio(v: dict, dest: Path) -> None:
    """Звук войс-ролика: голоса/игра записи (громкость по голосам demucs), музыка с эквалайзером, whoosh+pop промо,
    мем-звуки, «дзынь» счётчика — лёгким проходом ffmpeg (только звук) → numpy: −13.0 LUFS + мягкий предел."""
    V_, B_ = voice_env()
    N = v["N"]
    Dv = N / FPS
    P0 = v["P0"]

    def ms(t_: float) -> int:
        return max(0, round(t_ * 1000))
    gg = V_.game_gain(v)
    mg = B_.music_gain(v["track"], v["mus_db"])
    ins = ["-ss", f"{v['S']:.4f}", "-t", f"{Dv + 0.4:.3f}", "-i", str(B_.SRC[v["src"]]),
           "-ss", f"{v['m_ss']:.2f}", "-t", f"{Dv + 1:.2f}", "-i", str(B_.MUSIC / v["track"]),
           "-i", str(B_.WHOOSH[v["wi"]]), "-i", str(B_.POP[v["wi"]])]
    fc = (f"[0:a]asetpts=PTS-STARTPTS,aresample=48000,atrim=0:{Dv:.3f},asetpts=PTS-STARTPTS,"
          f"volume={gg}dB,alimiter=limit=0.9:attack=5:release=60[gn];"
          f"[1:a]aresample=48000,volume={mg}dB,{V_.MUS_EQ},"
          f"atrim=0:{Dv:.3f},afade=t=in:d=0.25,afade=t=out:st={Dv - 0.6:.3f}:d=0.6[mu];"
          f"[2:a]atrim=0:0.9,adelay={ms(P0 - 0.22)}|{ms(P0 - 0.22)},volume=0.42[wh];"
          f"[3:a]atrim=0:0.5,adelay={ms(P0)}|{ms(P0)},volume=0.55[pp];")
    mix = ["[gn]", "[mu]", "[wh]", "[pp]"]
    k = 4
    for j, e in enumerate(v.get("meme") or []):
        p, st, _ = V_.SFX[e["n"]]
        fo = max(0.05, e["ln"] - 0.22)
        fc += (f"[{k}:a]atrim={st:.3f}:{st + e['ln']:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
               f"aformat=channel_layouts=stereo,afade=t=out:st={fo:.3f}:d=0.2,volume={e['g']}dB,"
               f"adelay={ms(e['t'])}|{ms(e['t'])}[mm{j}];")
        mix.append(f"[mm{j}]")
        ins += ["-i", str(p)]
        k += 1
    mp = v.get("money")
    if mp and mp["t"] is not None:                           # «дзынь» счётчика
        fc += f"[{k}:a]atrim=0:0.5,adelay={ms(mp['t'])}|{ms(mp['t'])},volume=0.5[cn];"
        mix.append("[cn]")
        ins += ["-i", str(POP[1 - v["wi"]])]
    fc += f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,aresample=48000[a]"
    raw = subprocess.run(["ffmpeg", "-v", "error", *ins, "-filter_complex", fc, "-map", "[a]", "-ac", "2",
                          "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
    n = N * SR // FPS
    if len(a) < n:
        a = np.concatenate([a, np.zeros((n - len(a), 2), np.float32)])
    write_wav(finish_mix(a[:n]), dest)


def voice_render(cfg: dict, v: dict, dest: Path, keep: Path) -> None:
    V_, B_ = voice_env()
    N = v["N"]
    Dv = N / FPS
    ovs = voice_layers(cfg, v, keep / "l")
    pdir, py = promo_seq(cfg["code"], cfg["promo_sub"], cfg["grad"], cfg["anim"], cfg.get("promo_tilt", 0.0),
                         v["promo_cy"], v["plen"])
    vin, sc_ = win_input(B_.SRC[v["src"]], v["crop"])
    fc = (f"[0:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={N},setpts=PTS-STARTPTS,{sc_}setsar=1,format=yuv420p,"
          f"pad={W}:{H}:0:{v['wy']}:black[b0];")
    last = "b0"
    for j, (p, ox, oy, t0, t1) in enumerate(ovs):
        en = ""
        if t0 is not None:
            hi = Dv if t1 is None else t1
            en = f":enable='between(t,{t0:.3f},{hi - 0.001:.3f})'"
        fc += f"[{last}][{j + 1}:v]overlay={ox}:{oy}{en}[o{j}];"
        last = f"o{j}"
    pi = len(ovs) + 1
    P0 = v["P0"]
    fc += f"[{pi}:v]setpts=PTS-STARTPTS+{P0:.3f}/TB[pr];[{last}][pr]overlay=0:{py}:eof_action=pass,format=yuv420p[v];"
    voice_audio(v, keep / "a.wav")
    fcf = keep / "fc.txt"
    fcf.write_text(fc.rstrip(";"), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{v['S']:.4f}", "-t", f"{Dv + 0.4:.3f}", *vin]
    for p, *_ in ovs:
        cmd += ["-i", str(p)]
    cmd += ["-framerate", str(FPS), "-i", str(pdir / "p_%03d.png"), "-i", str(keep / "a.wav"),
            "-filter_complex_script", str(fcf), "-map", "[v]", "-map", f"{pi + 1}:a", "-frames:v", str(N),
            "-r", str(FPS), *G.NVENC, *LOUD, "-t", f"{Dv:.4f}", *G.CLEAN]
    tmp = dest.with_name(dest.stem + ".part.mp4")
    run_ff(cmd + [str(tmp)])
    tmp.replace(dest)


# ---------------- проверки ----------------
# распаковка для проверок — процессором: короткие куски под нагрузкой быстрее (27.11 замер: NVDEC 7,2 с против 2,6 с —
# запуск CUDA на каждый вызов). MR_CHK_GPU=1 — видеодекодером.
from core.gpu_slots import HW as _HW  # noqa: E402
CHK_DEC = [*_HW, "-threads", "2"] if os.environ.get("MR_CHK_GPU") == "1" and _HW else ["-threads", "4"]


def _gray(args: list, band: tuple[int, int]) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", *args, "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 40, 64).astype(np.float32)


def frame_check(v: dict, dest: Path, src: Path, band: tuple[int, int], skip: list[tuple[int, int]]) -> dict:
    """Каждый кадр полосы окна (без надписей) = кадр исходника по плану (лучше соседних ±3); повторы кадров ролика,
    которых нет в самой записи игры, — брак сборки; повторы записи (игра ~45 к/с в 30) — отдельно."""
    N = v["N"]
    b0, b1 = band
    x, y, s, _ = v["crop"]
    ref = _gray(["-ss", f"{v['S']:.4f}", "-t", f"{N / FPS + 0.4:.3f}", *CHK_DEC, "-i", str(src), "-vf",
                 f"fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={N},crop={s}:{s}:{x}:{y},scale={WS}:{WS}:flags=area,"
                 f"crop={WS}:{b1 - b0}:0:{b0},scale=64:40:flags=area"], band)
    out = _gray([*CHK_DEC, "-i", str(dest), "-vf",
                 f"crop={WS}:{b1 - b0}:0:{v['wy'] + b0},scale=64:40:flags=area"], band)
    res = dict(frames=len(out), shifts=[], junk=[], src_rep=0, own_rep=[])
    if len(out) != N or len(ref) < N:
        res["error"] = f"кадров {len(out)} / эталон {len(ref)} / план {N}"
        return res
    o = out - out.mean(axis=(1, 2), keepdims=True)
    e = ref - ref.mean(axis=(1, 2), keepdims=True)
    skipf = set()
    for a, b in skip:
        skipf.update(range(max(0, a), min(N, b + 1)))
    for f in range(N):
        if f in skipf:
            continue
        d = {k: float(np.abs(o[f] - e[f + k]).mean()) for k in range(-3, 4) if 0 <= f + k < N}
        best = min(d, key=d.get)
        if d[best] > 14:
            res["junk"].append(f)
        elif best != 0 and d[0] - d[best] > 0.8:
            res["shifts"].append((f, best))
    dr = np.abs(np.diff(ref, axis=0)).mean(axis=(1, 2))
    do = np.abs(np.diff(out, axis=0)).mean(axis=(1, 2))
    # повтор самой записи: кадр почти не меняется (< 0.35) ИЛИ резкий провал разницы относительно соседей (< ¼) —
    # iPhone-запись (RAW #3, VFR) дублирует кадр с шумом сжатия: 0.4–0.5 на полосе при движении 7–8 рядом (27.11)
    n_ = len(dr)
    src_rep = {i + 1 for i, x_ in enumerate(dr)
               if x_ < 0.35 or x_ < 0.25 * min(dr[max(0, i - 1)] if i else 99.0, dr[i + 1] if i + 1 < n_ else 99.0)}
    res["src_rep"] = len(src_rep)
    res["_src_rep"] = src_rep
    # свой повтор = кадр ролика стоит, а в исходнике на этом месте явное движение (почти статичные кадры — не в счёт)
    res["own_rep"] = [i + 1 for i, x_ in enumerate(do) if x_ < 0.35 and dr[i] > max(1.0, 4 * x_) and (i + 1) not in skipf]
    return res


def check_video(cfg: dict, v: dict, dest: Path) -> dict:
    """Ролик: кадров N, 1080×1920/30, bad_frames (с разбором повторов записи), покадровая сверка окна с исходником."""
    N = v["N"]
    p0, p1 = int(v["P0"] * FPS) - 1, int((v["P0"] + v["plen"]) * FPS) + 2
    skip = [(p0, p1)]
    if v.get("punch"):
        f0 = round(v["hit"] * FPS)
        skip.append((f0 - 1, f0 + FPS + 1))
    if cfg["kind"] == "scene":
        res = frame_check(v, dest, SRCV[v.get("src", "g1")], (380, 1060), skip)
    else:
        res = frame_check(v, dest, voice_env()[1].SRC[v["src"]], (300, 760), skip)
    bad = G.bad_frames(dest)
    res["bad_frames"] = len(bad)
    sr = res.pop("_src_rep", set())
    res["bad_own"] = [i for i in bad if i not in sr]          # пустые/зелёные/повторы, которых нет в самой записи
    res["ok"] = (not res.get("error") and not res["shifts"] and not res["junk"] and not res["own_rep"]
                 and not res["bad_own"])
    return res


# ---------------- QA ----------------
def grab(path: Path, t: float) -> Image.Image:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return Image.frombytes("RGB", (W, H), raw)


def qa_sheet(files: list[Path], plans: list[dict], out: Path) -> None:
    """Лист QA: по ролику строка — начало, середина до промо, промо, удар/реакция, конец — с безопасной рамкой."""
    rows = []
    for f, v in zip(files, plans):
        Dv = v["N"] / FPS
        hit = v.get("hit")
        ts = [0.5, max(0.8, v["P0"] - 2.0), v["P0"] + 0.5, (hit + 0.4) if hit and hit < Dv - 0.5 else Dv * 0.75, Dv - 0.4]
        ims = [draw_overlay(grab(f, t)).resize((270, 480), Image.Resampling.BOX) for t in ts]
        row = Image.new("RGB", (270 * len(ims), 500), "white")
        for k, im in enumerate(ims):
            row.paste(im, (k * 270, 0))
        ImageDraw.Draw(row).text((6, 482), f"{f.name}  {', '.join(f'{t:.1f}s' for t in ts)}", fill=(0, 0, 0),
                                 font=font(14, F_XB))
        rows.append(row)
    sheet = Image.new("RGB", (rows[0].width, 500 * len(rows)), "white")
    for i, r in enumerate(rows):
        sheet.paste(r, (0, i * 500))
    sheet.save(out, quality=86)


# ---------------- тесты и партия ----------------
def out_path(cfg: dict, plat: str, i: int) -> Path:
    pid, code, n = cfg["pid"], cfg["code"], cfg["n"]
    return ROOT / "output" / f"{pid}_matreshka_{code}_{plat}_{n}" / f"{pid}_matreshka_{plat.lower()}_{i + 1:03d}_1.mp4"


def plan_for(cfg: dict, ti: int, k: int, seed) -> dict:
    return scene_plan(cfg, ti, k, seed) if cfg["kind"] == "scene" else voice_plan(cfg, ti, k, seed)


def render_for(cfg: dict, v: dict, dest: Path, keep: Path) -> None:
    (scene_render if cfg["kind"] == "scene" else voice_render)(cfg, v, dest, keep)


def prepare(cfg: dict) -> None:
    """До сборки: звук моментов без голосов (scene), слои кэпшнов и плашек на все тексты и высоты окна — без гонок
    потоков и машин (ПК + ноутбук пишут одни и те же файлы)."""
    MW.mkdir(parents=True, exist_ok=True)
    if cfg["kind"] == "scene":
        scene_stems(sorted({sid for ti in range(len(cfg["texts"])) for sid in text_pool(cfg, ti)}))
        for t in cfg["music"]:
            music_ss(Path(t))
        for ti, (text, _) in enumerate(cfg["texts"]):
            for wy in cfg["wys"]:
                tilt = cfg["tilt"](ti) if callable(cfg.get("tilt")) else 0.0
                cached_layer(f"cap|{cfg['pid']}|{text}|{wy}|{cfg['cap_style']}|{tilt}",
                             lambda: cap_layer(text, wy, cfg["cap_style"], cfg.get("cap_px", 64), tilt), f"кэпшн {text}")
        for wy in cfg["wys"]:
            promo_seq(cfg["code"], cfg["promo_sub"], cfg["grad"], cfg["anim"], cfg.get("promo_tilt", 0.0),
                      wy + cfg.get("promo_dy", 210), cfg["promo_len"])
    else:
        V_, B_ = voice_env()
        for ti, ent in enumerate(cfg["texts"]):
            for wy in eff_wys(cfg, ti):
                if cfg.get("money"):
                    cached_layer(f"day|{cfg['pid']}|{ent[0]}|{ent[1]}|{wy}", lambda: cap_day_layer(ent[0], ent[1], wy),
                                 f"кэпшн {ent[0]} {ent[1]}")
                else:
                    cached_layer(f"cap|{cfg['pid']}|{ent[0]}|{wy}|white", lambda: cap_layer(ent[0], wy, "white", 68),
                                 f"хук {ent[0]}")
        for wy in sorted({w for ti in range(len(cfg["texts"])) for w in eff_wys(cfg, ti)}):
            for dy in cfg["promo_dys"]:
                promo_seq(cfg["code"], cfg["promo_sub"], cfg["grad"], cfg["anim"], cfg.get("promo_tilt", 0.0),
                          wy + dy, B_.PROMO_LEN)


def build_one(cfg: dict, ti: int, k: int, seed, dest: Path, keep_root: Path, tries: int = 3) -> tuple[dict, dict, float]:
    err = None
    for att in range(tries):
        v = plan_for(cfg, ti, k, f"{seed}-{att}")
        keep = keep_root / dest.stem
        shutil.rmtree(keep, ignore_errors=True)
        try:
            t0 = time.time()
            render_for(cfg, v, dest, keep)
            tr = time.time() - t0
            res = check_video(cfg, v, dest)
            if res["ok"]:
                shutil.rmtree(keep, ignore_errors=True)
                return v, res, tr
            err = f"проверка: {res}"
        except Exception as e:  # noqa: BLE001
            err = str(e)[-600:]
        dest.unlink(missing_ok=True)
        log(f"{dest.name} попытка {att}: {err[:300]}")
    raise RuntimeError(f"{dest.name}: {err}")


def test(cfg: dict, picks: list[tuple[int, int]], jobs: int = 2) -> int:
    """Тесты → output/_work/marathon_1128/tests/<ID>/ + qa_<ID>.jpg + preflight."""
    from core import preflight
    from core.farm_node import Progress
    out = MW / "tests" / cfg["pid"]
    out.mkdir(parents=True, exist_ok=True)
    prog = Progress(f"build_{cfg['pid']}_matreshka.py")
    prog(f"{cfg['pid']} Matreshka тесты: подготовка", 0, len(picks))
    prepare(cfg)
    done = [0]

    def one(j_p):
        j, (ti, k) = j_p
        v = plan_for(cfg, ti, k, f"t{cfg['pid']}-{j}")
        tag = v.get("sid") or v.get("mid")
        dest = out / f"{cfg['pid']}_test_{j + 1}_t{ti + 1}_{tag}.mp4"
        v, res, tr = build_one(cfg, ti, k, f"t{cfg['pid']}-{j}", dest, out / "_keep")
        done[0] += 1
        prog(f"{cfg['pid']} Matreshka тесты: сборка + проверка", done[0], len(picks))
        return dest, v, res, tr
    t0 = time.time()
    with ThreadPoolExecutor(jobs) as ex:
        res = list(ex.map(one, enumerate(picks)))
    files = [r[0] for r in res]
    plans = [r[1] for r in res]
    (out / "plans.json").write_text(json.dumps([dict(file=f.name, **v) for f, v in zip(files, plans)], ensure_ascii=False,
                                               indent=1, default=str), encoding="utf-8")
    qa_sheet(files, plans, out / f"qa_{cfg['pid']}.jpg")
    lo, hi = cfg["dur_ok"]
    pf = preflight.check_files(files, dur=(lo, hi), loud_sample=len(files))
    pf += preflight.check_plans([dict(z=v.get("z_total", v["z"])) for v in plans])
    pf += preflight.check_folder(out_path(cfg, "TT", 0).parent.name, cfg["code"])
    pf += preflight.check_folder(out_path(cfg, "YT", 0).parent.name, cfg["code"])
    prog.close()
    for f, v, r, tr in res:
        log(f"{f.name}: {v['N'] / FPS:.2f} с, зум {v.get('z_total', v['z']):.3f}, сборка {tr:.1f} с; сверка: сдвигов "
            f"{len(r['shifts'])}, мусор {len(r['junk'])}, свои повторы {len(r['own_rep'])}; bad_frames {r['bad_frames']} "
            f"(все — повторы самой записи игры: {r['src_rep']} в исходнике; не из записи: {len(r['bad_own'])})")
    log(f"{cfg['pid']}: тестов {len(files)} за {time.time() - t0:.0f} с; preflight: {pf or 'ок'}")
    log(f"лист QA: {out / ('qa_' + cfg['pid'] + '.jpg')}")
    return 0 if not pf else 1


def redo(cfg: dict, names: list[str], suffix: str = "_v2") -> int:
    """Пересборка тестов по сохранённым планам (tests/<ID>/plans.json) с текущими настройками звука; трек не из
    списка проекта — заменяется одобренным. → <имя><suffix>.mp4 + qa_<ID><suffix>.jpg + preflight."""
    from core import preflight
    out = MW / "tests" / cfg["pid"]
    plans = {d["file"]: d for d in json.loads((out / "plans.json").read_text(encoding="utf-8"))}
    prepare(cfg)
    res = []
    for name in names:
        v = {k: x for k, x in plans[name].items() if k != "file"}
        rng = random.Random(name + suffix)
        if cfg["kind"] == "scene" and Path(v["track"]).name not in {Path(t).name for t in cfg["music"]}:
            t = rng.choice(cfg["music"])
            v["track"], v["m_ss"] = str(t), round(max(0.0, music_ss(t) + rng.uniform(-3, 3)), 2)
        if cfg["kind"] == "voice" and cfg.get("music_db") is not None:
            v["mus_db"] = round(cfg["music_db"] + rng.uniform(-1.0, 1.0), 2)
        dest = out / f"{Path(name).stem}{suffix}.mp4"
        t0 = time.time()
        render_for(cfg, v, dest, out / "_keep" / dest.stem)
        tr = time.time() - t0
        r = check_video(cfg, v, dest)
        shutil.rmtree(out / "_keep" / dest.stem, ignore_errors=True)
        res.append((dest, v, r, tr))
        log(f"{dest.name}: трек {Path(v['track']).name}, сборка {tr:.1f} с, проверка {'ок' if r['ok'] else r}")
    files, pls = [r_[0] for r_ in res], [r_[1] for r_ in res]
    qa_sheet(files, pls, out / f"qa_{cfg['pid']}{suffix}.jpg")
    pf = preflight.check_files(files, dur=cfg["dur_ok"], loud_sample=len(files))
    log(f"preflight: {pf or 'ок'}; лист {out / ('qa_' + cfg['pid'] + suffix + '.jpg')}")
    return 0 if not pf and all(r_[2]["ok"] for r_ in res) else 1


def batch(cfg: dict, tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    """Партия: заявки Claims (ПК + ноутбук), прогресс на 8767; каждый ролик — проверка сразу, брак — пересборка."""
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(MW / "claims" / cfg["pid"])
    prog = Progress(f"build_{cfg['pid']}_matreshka.py")
    prog(f"{cfg['pid']} Matreshka: подготовка слоёв", 0, len(rows))
    prepare(cfg)
    keep_root = local_dir(MW / "jobs" / cfg["pid"])
    nt = len(cfg["texts"])
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = out_path(cfg, plat, i)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        ti = (i + (nt // 2 if plat == "YT" else 0)) % nt
        k = i // nt + (1 if plat == "YT" else 0)
        try:
            build_one(cfg, ti, k, f"{cfg['pid']}-{plat}-{i}", dest, keep_root)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            log("ошибка", key, str(e)[-300:])
            return
        cl.done(key)
        made[0] += 1
        rate = made[0] / max((time.time() - t0) / 60, 0.01)
        if made[0] % 25 == 0:
            log(f"  {made[0]} готово, {rate:.1f}/мин")
        prog(f"{cfg['pid']} Matreshka: сборка + сверка ({rate:.1f}/мин)", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    log(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин")
    return 0


def main(cfg: dict) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=f"{cfg['pid']} Matreshka {cfg['code']}")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=cfg["n"])
    ap.add_argument("--yt", type=int, default=cfg["n"])
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--redo", nargs="*", default=None, help="пересобрать тесты по plans.json (имена файлов)")
    ap.add_argument("--suffix", default="_v2")
    a = ap.parse_args()
    if a.redo:
        return redo(cfg, a.redo, a.suffix)
    if a.test:
        return test(cfg, cfg["test_picks"], jobs=2)
    if a.batch:
        return batch(cfg, a.tt, a.yt, a.jobs, a.reverse)
    ap.print_help()
    return 0
