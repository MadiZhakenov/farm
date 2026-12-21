#!/usr/bin/env python3
"""1647 Матрёшка РП · POV (19.11).

ТЗ: TikTok 9:16, ровно 15 с, одна сцена из геймплея, один POV-текст сверху с первой секунды; на 7–8-й секунде короткая
перебивка «DVIJ · промокод в описании 👇», затем снова сцена. Юзер: окно геймплея 4:5 на всю ширину телефона (а не
9:16 по центру), промокод — в названии папки.

Раскладка 1080×1920: окно 1080×1350 (из исходника 2346×1080 — кусок 4:5 по центру, чуть ниже чата сверху).
  band  — белый текст на чёрной полосе над окном (мем-формат), окно ниже;
  plate — окно по центру, текст тёмный на белой плашке поверх верха окна (как одобренный хук Матрёшки 18.11).
Промокод — жёлто-оранжевая плашка поверх идущего ролика (клиент 18.11: без паузы, без затемнения, не фиолетовым),
с «выпрыгиванием» и whoosh + pop.

  python build_1647_matryoshka.py --test [--ratio 1x1]   → output/_work/1647_matryoshka_DVIJ_test[_1x1]
"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from core import gpu_ffmpeg as G
from core.safe_zones import check_box, draw_overlay

ROOT = Path(__file__).resolve().parent
D = ROOT / "downloads" / "matryoshka"
SRC = D / "src" / "gta_video.mp4"
SRC1 = D / "src" / "gta_video_1.mp4"          # то же, что gta_video, но длиннее: gta_video t = gta_video_1 t − 374.7
MUSIC = D / "music_funny"                      # Pixabay без Content ID (проверено ld+json 20.11)
MUS_DB = -11.0                                 # музыка на столько дБ тише игры — фоном, не перебивает
SFX = ROOT / "downloads" / "drops_beats" / "sfx"
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
FONT = FONTS / "TikTokSans12pt-Black.ttf"
FONT_B = FONTS / "TikTokSans12pt-ExtraBold.ttf"
EMOJI = ROOT / "assets" / "emoji_apple_64"

PROMO = "DVIJ"
W, H, FPS, DUR = 1080, 1920, 30, 15.0
WIN_W, WIN_H = 1080, 1350                     # окно геймплея 4:5 на всю ширину
PROMO_T0, PROMO_LEN = 7.0, 1.2                # перебивка на 7–8-й секунде

# тексты ТЗ дословно; переносы — по смыслу (фраза на строку)
TEXTS = {
    "woke":   ["пов: только проснулся,", "открыл игру, а там это"],
    "water":  ["пов: отошёл воды налить"],
    "look":   ["пов: просто подошёл", "посмотреть"],
    "sec":    ["пов: друг написал", "«зайди на секунду»"],
    "guy":    ["пов: тот самый тип,", "с которым ты познакомился", "пять минут назад"],
    "follow": ["пов: друг сказал", "«просто иди за мной»"],
    "drove":  ["пов: друг сказал", "«да я тут сто раз проезжал»"],
    "these":  ["пов: уже хотел выйти,", "но тут подъехали эти"],
    "work":   ["пов: тебе просто надо было", "доехать до работы"],
}

# тестовые сцены gta_video.mp4: (начало, с; текст; раскладка)
TEST = [
    (1207.5, "drove", "band"),     # 20:07 съезд с дороги в поле
    (825.0, "these", "plate"),     # 13:45 вышел из машины — подъезжают и бьются машины
    (2267.0, "woke", "band"),      # 37:47 розовую крутит, дым, бегущий (37:45 — меню инвентаря)
    (2830.0, "work", "plate"),     # 47:10 парковка, толкотня с чёрными машинами
]

# 20.11 юзер: «скучно» → смешная музыка фоном + самые зрелищные моменты (gta_video_1, отбор moments.py + глазами)
TEST2 = [
    (1240.0, "work", "bouncy_578469.mp3"),      # 20:40 разгон до 162 за фурой → переворот, дым
    (1342.0, "drove", "turnitup_195069.mp3"),   # 22:22 занос в дыму → 184 км/ч → авария в конце
    (3308.0, "these", "quirky_616896.mp3"),     # 55:08 ОМОН, полиция, толпа, мотоцикл
    (3251.0, "sec", "humor_634990.mp3"),        # 54:11 офис битком: единорог, деньги летят, ОМОН
    (1173.0, "look", "comedy_625697.mp3"),      # 19:33 парковка: розовая въехала в фургон, залез на крышу
    (1449.0, "water", "dustytrail_315882.mp3"), # 24:09 розовую крутит по траве в дыму
]

CROP = (773, 40, 800, 1000)        # x, y, w, h в 2346×1080: 4:5 по центру, верхняя строка чата срезана
# окно (высота при ширине 1080, кусок исходника): 1:1 — шире видно игру; 950 — между кнопками слева и справа
RATIOS = {"4x5": (1350, CROP), "1x1": (1080, (722, 40, 950, 950))}


def font(px: int, path: Path = FONT) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), px)


def fit_px(lines: list[str], px: int, max_w: int, path: Path = FONT) -> int:
    while px > 40 and max(font(px, path).getlength(ln) for ln in lines) > max_w:
        px -= 2
    return px


def win_y(style: str) -> int:
    return 430 if style == "band" else (H - WIN_H) // 2


def text_layer(lines: list[str], style: str) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Слой POV-текста 1080×1920 и рамка текста (для проверки безопасной зоны)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if style == "band":                                  # белый текст на чёрной полосе 200…(окно − 20)
        px = fit_px(lines, 66 if len(lines) < 3 else 58, 790)
        f = font(px)
        asc, desc = f.getmetrics()
        adv = round(px * 1.16)
        th = adv * (len(lines) - 1) + asc + desc
        y0 = 200 + (win_y(style) - 20 - 200 - th) // 2
        for i, ln in enumerate(lines):
            d.text((W / 2, y0 + i * adv + asc), ln, font=f, anchor="ms", fill=(255, 255, 255, 255))
        tw = max(f.getlength(ln) for ln in lines)
        return img, (round((W - tw) / 2), y0, round((W + tw) / 2), y0 + th)
    px = fit_px(lines, 56, 720)                          # plate: тёмный текст на белой плашке
    f = font(px)
    asc, desc = f.getmetrics()
    adv = round(px * 1.18)
    tw = max(f.getlength(ln) for ln in lines)
    padx, pady, top = 34, 22, 214
    box = (round((W - tw) / 2 - padx), top, round((W + tw) / 2 + padx), top + adv * (len(lines) - 1) + asc + desc + 2 * pady)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + 8, box[2], box[3] + 8), radius=26, fill=(0, 0, 0, 90))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, radius=26, fill=(255, 255, 255, 250))
    for i, ln in enumerate(lines):
        d.text((W / 2, top + pady + i * adv + asc), ln, font=f, anchor="ms", fill=(18, 18, 18, 255))
    return img, box


def promo_plate() -> Image.Image:
    """Жёлто-оранжевая плашка «DVIJ / промокод в описании 👇» (без фона вокруг, с тенью)."""
    pw, ph, m = 720, 300, 30
    img = Image.new("RGBA", (pw + 2 * m, ph + 2 * m), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m + 6, m + 12, m + pw + 6, m + ph + 12), radius=46, fill=(0, 0, 0, 120))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(12)))
    g = np.linspace(0, 1, ph, dtype=np.float32)[:, None]
    col = (np.array([255, 214, 10], np.float32) * (1 - g) + np.array([255, 140, 0], np.float32) * g)[:, None, :].repeat(pw, 1)
    plate = Image.fromarray(np.dstack([col, np.full(col.shape[:2], 255, np.float32)]).astype(np.uint8), "RGBA")
    mk = Image.new("L", plate.size, 0)
    ImageDraw.Draw(mk).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=46, fill=255)
    img.paste(plate, (m, m), mk)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((m, m, m + pw, m + ph), radius=46, outline=(255, 255, 255, 255), width=5)
    cx = img.width / 2
    d.text((cx, m + 150), PROMO, font=font(150), anchor="ms", fill=(255, 255, 255, 255), stroke_width=7,
           stroke_fill=(120, 45, 0, 255))
    f = font(50, FONT_B)
    s = "промокод в описании"
    e = Image.open(EMOJI / "1f447.png").convert("RGBA").resize((54, 54), Image.Resampling.LANCZOS)
    tw = f.getlength(s) + 12 + e.width
    x0 = cx - tw / 2
    d.text((x0, m + 238), s, font=f, anchor="ls", fill=(70, 30, 0, 255))
    img.alpha_composite(e, (round(x0 + f.getlength(s) + 12), m + 238 - 46))
    return img


def promo_frames(dest: Path, wy: int, rot: float = 0.0, scale: float = 1.0) -> tuple[int, int]:
    """Кадры выпрыгивания плашки (масштаб 0.6 → 1.08 → 1.0, в конце 1.0 → 0.85 с прозрачностью); → (x, y) слоя.
    rot/scale (20.11, уникальность): плашка наклонена на rot° и уменьшена/увеличена — у каждого ролика своя."""
    base = promo_plate()
    if scale != 1.0:
        base = base.resize((round(base.width * scale), round(base.height * scale)), Image.Resampling.LANCZOS)
    if rot:
        base = base.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True)
    n = round(PROMO_LEN * FPS)
    big = (round(base.width * 1.1) // 2 * 2, round(base.height * 1.1) // 2 * 2)
    pop = [0.6, 0.85, 1.04, 1.08, 1.03, 1.0]
    dest.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        k, a = 1.0, 1.0
        if i < len(pop):
            k = pop[i]
        elif i >= n - 4:
            j = i - (n - 4) + 1
            k, a = 1.0 - 0.04 * j, 1.0 - 0.25 * j
        fr = Image.new("RGBA", big, (0, 0, 0, 0))
        im = base.resize((max(2, round(base.width * k)), max(2, round(base.height * k))), Image.Resampling.BILINEAR)
        if a < 1:
            im.putalpha(im.getchannel("A").point(lambda v: round(v * a)))
        fr.alpha_composite(im, ((big[0] - im.width) // 2, (big[1] - im.height) // 2))
        fr.save(dest / f"p_{i:03d}.png", compress_level=1)
    x, y = (W - big[0]) // 2, (wy + WIN_H // 2 - big[1] // 2) // 2 * 2
    pw, ph = 720 * scale, 300 * scale
    box = (round(W / 2 - pw / 2), round(y + big[1] / 2 - ph / 2), round(W / 2 + pw / 2), round(y + big[1] / 2 + ph / 2))
    assert not check_box(W, H, box), check_box(W, H, box)
    (dest / "ok").write_text(f"{big[0]} {big[1]}", encoding="utf-8")
    return x, y


def music_ss(track: Path, dur: float = DUR) -> float:
    """Начало музыки: самый «живой» кусок длины dur (громкость), начиная с сильной доли (всплеска)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(track), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    hop = 400                                                      # 50 мс
    m = len(a) // hop
    rms = np.sqrt((a[:m * hop].reshape(m, hop) ** 2).mean(1) + 1e-9)
    win = round(dur / 0.05)
    cs = np.concatenate([[0], np.cumsum(rms)])
    mean = (cs[win:] - cs[:-win]) / win
    lim = max(1, len(mean) - round(3 / 0.05))
    start = int(np.argmax(mean[round(2 / 0.05):lim])) + round(2 / 0.05) if lim > round(2 / 0.05) else 0
    flux = np.maximum(0, np.diff(rms, prepend=rms[0]))
    lo, hi = max(0, start - 20), min(len(flux), start + 20)       # ±1 с — на сильную долю
    return round((lo + int(np.argmax(flux[lo:hi]))) * 0.05, 2)


def render(t0: float, key: str, style: str, dest: Path, work: Path, crop=CROP, src: Path = SRC,
           music: Path | None = None, m_ss: float = 0.0) -> None:
    work.mkdir(parents=True, exist_ok=True)
    wy = win_y(style)
    lay, box = text_layer(TEXTS[key], style)
    bad = check_box(W, H, box)
    assert not bad, (key, bad)
    tpng = work / f"text_{key}_{style}.png"
    bb = lay.getbbox()
    tx, ty = bb[0] // 2 * 2, bb[1] // 2 * 2
    lay.crop((tx, ty, bb[2], bb[3])).save(tpng, compress_level=1)
    pdir = work / f"promo_{wy}"
    px_, py_ = promo_frames(pdir, wy)
    wh = SFX / "whoosh" / "swing_487667.mp3"
    pop = SFX / "pop" / "pop_402323.mp3"
    fc = (f"[0:v]fps={FPS},setpts=PTS-STARTPTS,pad={W}:{H}:0:{wy}:black,setsar=1[bg];"
          f"[bg][1:v]overlay={tx}:{ty}[v1];"
          f"[2:v]setpts=PTS-STARTPTS+{PROMO_T0}/TB[pr];"
          f"[v1][pr]overlay={px_}:{py_}:eof_action=pass[v];"
          f"[0:a]asetpts=PTS-STARTPTS,aresample=48000,volume=1.0[ga];"
          f"[3:a]atrim=0:0.9,adelay={round((PROMO_T0 - 0.25) * 1000)}|{round((PROMO_T0 - 0.25) * 1000)},volume=0.55[wh];"
          f"[4:a]atrim=0:0.5,adelay={round(PROMO_T0 * 1000)}|{round(PROMO_T0 * 1000)},volume=0.7[pp];"
          + (f"[ga]loudnorm=I=-16:TP=-2:LRA=11,aresample=48000[gn];"
             f"[5:a]aresample=48000,loudnorm=I={-16 + MUS_DB}:TP=-6:LRA=7,aresample=48000,"
             f"afade=t=in:d=0.3,afade=t=out:st={DUR - 0.6}:d=0.6[mu];"
             f"[gn][mu][wh][pp]amix=inputs=4:duration=first:normalize=0,alimiter=limit=0.89,aresample=48000[a]"
             if music else
             "[ga][wh][pp]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"))
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{DUR + 0.5:.3f}",
           *G.gpu_input(src, crop=crop, resize=(WIN_W, WIN_H)),
           "-i", str(tpng),
           "-framerate", str(FPS), "-i", str(pdir / "p_%03d.png"),
           "-i", str(wh), "-i", str(pop),
           *(["-ss", f"{m_ss:.2f}", "-t", f"{DUR + 1:.2f}", "-i", str(music)] if music else []),
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(dest)]
    subprocess.run(cmd, check=True)


SFXM = D / "sfx_meme"                          # Pixabay без Content ID: скретч, бум, тромбон
# 20.11 юзер: «не виральный материал… можешь от себя отредачить — го». Мем-монтаж развязки:
# музыка до аварии → скретч пластинки (музыка обрывается) → бум + вспышка + резкий наезд с тряской → тромбон.
#   wait   — одна сцена, авария на ~10.6 с («ждём, чем кончится»; промо на 7–8 с в разгоне);
#   replay — авария на 4.6 с, после промо повтор той же аварии крупно («повтор»), второй бум + тромбон.
MEME = [   # (момент аварии в gta_video_1, текст, музыка)
    (1245.95, "work", "bouncy_578469.mp3"),      # 20:46 162 км/ч за фурой → переворот
    (1355.2, "drove", "turnitup_195069.mp3"),    # 22:35 184 км/ч → в красную машину, крутит
    (3007.6, "look", "quirky_616896.mp3"),       # 50:07 вышел из машины — сбило, летит кувырком
    (1571.4, "follow", "comedy_625697.mp3"),     # 26:11 с дороги в поле, кувырок по траве
]


RP = 8.25                                      # повтор после промо (7.0–8.2)


def meme_label(txt: str) -> Image.Image:
    f = font(46)
    tw = round(f.getlength(txt))
    im = Image.new("RGBA", (tw + 70, 80), (0, 0, 0, 0))
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((52, 62), txt, font=f, anchor="ls", fill=(0, 0, 0, 200))
    im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(4)))
    d = ImageDraw.Draw(im)
    d.ellipse((8, 28, 34, 54), fill=(235, 30, 40, 255))
    d.text((48, 58), txt, font=f, anchor="ls", fill=(255, 255, 255, 255))
    return im


def zoom_expr(segs: list[tuple[float, float, float]], pk_add: float = 0.42, cxo: float = 0.0,
              cyo: float = 0.0) -> tuple[str, str, str]:
    """segs: (момент удара в ролике, база до удара, база после) → выражения zoompan z/x/y по t=on/FPS.
    Наезд база→база+0.42 за 0.2 с, держим до +1.7 с, отпускаем к базе за 0.6 с; тряска 0.6 с после удара."""
    t = f"(on/{FPS})"
    z = None
    dx = dy = "0"
    for cv, b0, b1 in reversed(segs):
        pk = b1 + pk_add
        after = z if z is not None else f"{b1}"
        z = (f"if(lt({t},{cv - 0.04:.3f}),{b0},"
             f"if(lt({t},{cv + 0.16:.3f}),{b0}+({pk}-{b0})*({t}-{cv - 0.04:.3f})/0.2,"
             f"if(lt({t},{cv + 1.7:.3f}),{pk},"
             f"if(lt({t},{cv + 2.3:.3f}),{pk}-({pk}-{b1})*({t}-{cv + 1.7:.3f})/0.6,{after}))))")
        dx = f"if(between({t},{cv:.3f},{cv + 0.6:.3f}),16*exp(-({t}-{cv:.3f})*5)*sin({t}*61),{dx})"
        dy = f"if(between({t},{cv:.3f},{cv + 0.6:.3f}),11*exp(-({t}-{cv:.3f})*5)*cos({t}*47),{dy})"
    x = f"max(0,min(iw-iw/zoom,iw*{0.5 + cxo:.4f}-iw/zoom/2+{dx}))"
    y = f"max(0,min(ih-ih/zoom,ih*{0.5 + cyo:.4f}-ih/zoom/2+{dy}))"
    return z, x, y


def render_meme(tc: float, key: str, mode: str, dest: Path, work: Path, music: Path, m_ss: float,
                crop=(722, 40, 950, 950), src: Path = SRC1) -> list[tuple[float, float]]:
    """Мем-монтаж аварии → план кадров [(время исходника, наезд база)] для покадровой сверки."""
    work.mkdir(parents=True, exist_ok=True)
    wy = (H - WIN_H) // 2
    lay, box = text_layer(TEXTS[key], "plate")
    assert not check_box(W, H, box), check_box(W, H, box)
    bb = lay.getbbox()
    tx, ty = bb[0] // 2 * 2, bb[1] // 2 * 2
    tpng = work / f"text_{key}.png"
    lay.crop((tx, ty, bb[2], bb[3])).save(tpng, compress_level=1)
    lab = work / "label.png"
    meme_label("повтор").save(lab)
    assert not check_box(W, H, (170, wy + 30, 170 + 300, wy + 110))
    pdir = work / f"promo_{wy}"
    px_, py_ = promo_frames(pdir, wy)
    if mode == "wait":
        cv = 10.6
        segs_src = [(tc - cv, DUR)]
        z, x, y = zoom_expr([(cv, 1.0, 1.0)])
        flashes, booms = [cv], [cv]
    else:
        cv = 4.6
        segs_src = [(tc - cv, RP), (tc - 2.2, DUR - RP)]                # повтор — сразу после промо
        z, x, y = zoom_expr([(cv, 1.0, 1.0), (RP + 2.2, 1.28, 1.28)])
        z = f"if(lt(on/{FPS},{RP}),if(lt(on/{FPS},{cv + 2.3:.3f}),{z},1),{z})"
        flashes, booms = [cv, RP, RP + 2.2], [cv, RP + 2.2]
    # начало куска — на сетке кадров исходника (−¼ кадра), иначе разные распаковщики берут соседний кадр
    segs_src = [((round(s0 * FPS) - 0.25) / FPS, ln) for s0, ln in segs_src]
    vin = []
    for s0, ln in segs_src:
        vin += ["-ss", f"{s0:.3f}", "-t", f"{ln + 0.3:.3f}", *G.gpu_input(src, crop=crop, resize=(WIN_W, WIN_H))]
    n = len(segs_src)
    fc = ""
    for i, (s0, ln) in enumerate(segs_src):
        fc += (f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={round(ln * FPS)},setpts=PTS-STARTPTS,setsar=1[v{i}];"
               f"[{i}:a]asetpts=PTS-STARTPTS,aresample=48000,atrim=0:{ln:.3f},asetpts=PTS-STARTPTS[a{i}];")
    vcat = "".join(f"[v{i}]" for i in range(n))
    acat = "".join(f"[a{i}]" for i in range(n))
    fc += (f"{vcat}concat=n={n}:v=1:a=0[vc];{acat}concat=n={n}:v=0:a=1[gc];"
           f"[vc]zoompan=z='{z}':x='{x}':y='{y}':d=1:s={WIN_W}x{WIN_H}:fps={FPS},"
           f"pad={W}:{H}:0:{wy}:black,setsar=1[bg];")
    k = n                                          # дальше входы: текст, промо, лейбл, звуки, музыка
    fc += f"[bg][{k}:v]overlay={tx}:{ty}[v1];[{k + 1}:v]setpts=PTS-STARTPTS+{PROMO_T0}/TB[pr];"
    fc += f"[v1][pr]overlay={px_}:{py_}:eof_action=pass[v2];"
    fl = "+".join(f"between(t,{f_:.3f},{f_ + 0.07:.3f})" for f_ in flashes)
    fc += f"[v2]drawbox=x=0:y={wy}:w={W}:h={WIN_H}:color=white@0.55:t=fill:enable='{fl}'"
    if mode == "replay":
        fc += f"[v3];[v3][{k + 2}:v]overlay=170:{wy + 30}:enable='gte(t,{RP})'[v];"
    else:
        fc += "[v];"
    a0 = k + 3
    wh, pop = SFX / "whoosh" / "swing_487667.mp3", SFX / "pop" / "pop_402323.mp3"
    sc, bm, tb = SFXM / "scratch_108233.mp3", SFXM / "boom_392646.mp3", SFXM / "trombone_6347.mp3"
    sw = SFX / "whoosh" / "simple_382724.mp3"

    def ms(t_: float) -> int:
        return round(t_ * 1000)

    cut = cv - 0.12
    fc += (f"[gc]loudnorm=I=-16:TP=-2:LRA=11,aresample=48000[gn];"
           f"[{a0}:a]atrim=0:0.9,adelay={ms(PROMO_T0 - 0.25)}|{ms(PROMO_T0 - 0.25)},volume=0.5[wh];"
           f"[{a0 + 1}:a]atrim=0:0.5,adelay={ms(PROMO_T0)}|{ms(PROMO_T0)},volume=0.65[pp];"
           f"[{a0 + 2}:a]aresample=48000,loudnorm=I={-16 + MUS_DB}:TP=-6:LRA=7,aresample=48000,"
           f"atrim=0:{cut:.3f},afade=t=in:d=0.2,afade=t=out:st={cut - 0.08:.3f}:d=0.08[mu];"
           f"[{a0 + 3}:a]atrim=0:0.75,afade=t=out:st=0.55:d=0.2,adelay={ms(cv - 0.32)}|{ms(cv - 0.32)},volume=0.9[sc];")
    trom = booms[-1] + 0.9
    parts = ["[gn]", "[mu]", "[wh]", "[pp]", "[sc]"]
    fc += f"[{a0 + 4}:a]asplit={len(booms)}" + "".join(f"[bx{i}]" for i in range(len(booms))) + ";"
    for i, b_ in enumerate(booms):
        fc += f"[bx{i}]adelay={ms(b_ - 0.02)}|{ms(b_ - 0.02)},volume=1.0[bm{i}];"
        parts.append(f"[bm{i}]")
    fc += (f"[{a0 + 5}:a]atrim=0:{DUR - trom:.3f},afade=t=out:st={DUR - trom - 0.4:.3f}:d=0.4,"
           f"adelay={ms(trom)}|{ms(trom)},volume=0.55[tb];")
    parts.append("[tb]")
    if mode == "replay":
        fc += f"[{a0 + 6}:a]atrim=0:0.8,adelay={ms(RP - 0.15)}|{ms(RP - 0.15)},volume=0.45[sw];"
        parts.append("[sw]")
    fc += f"{''.join(parts)}amix=inputs={len(parts)}:duration=first:normalize=0,alimiter=limit=0.89,aresample=48000[a]"
    ins = ["-i", str(tpng), "-framerate", str(FPS), "-i", str(pdir / "p_%03d.png"),
           "-loop", "1", "-t", str(DUR), "-i", str(lab),
           "-i", str(wh), "-i", str(pop), "-ss", f"{m_ss:.2f}", "-t", f"{DUR + 1:.2f}", "-i", str(music),
           "-i", str(sc), "-i", str(bm), "-i", str(tb)] + (["-i", str(sw)] if mode == "replay" else [])
    cmd = ["ffmpeg", "-v", "error", "-y", *vin, *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
           "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(dest)]
    subprocess.run(cmd, check=True)
    plan = []
    for i in range(round(DUR * FPS)):
        t_ = i / FPS
        if mode == "wait" or t_ < RP:
            plan.append((segs_src[0][0] + t_, 1.0))
        else:
            plan.append((segs_src[1][0] + t_ - RP, 1.28))
    return plan


# 20.11 юзер: понравился test3_5_look_wait; «в "сто раз проезжал" 0 реакции у самих актёров… голоса не по контексту».
# → моменты, где сам войс-чат реагирует на событие (распознано whisper: output/_work/1647/words_win.json),
#   + крупные субтитры чата снизу (стиль одобренной Матрёшки 18.11), музыка тише и уходит под голос.
# VOICE: имя → (начало окна, момент удара, текст сверху, музыка, фразы [(t0, t1, текст)] по времени исходника)
VOICE = {
    "flip": (1234.4, 1245.95, "drove", "bouncy_578469.mp3", [
        (1234.5, 1235.0, "Ну что, ты готов?"), (1235.5, 1236.2, "Подожди."),
        (1236.4, 1237.8, "Только не врезайся никуда."), (1238.0, 1239.7, "Раз, два, три."), (1239.8, 1240.4, "Газ!"),
        (1245.3, 1246.6, "А ты меня не догонишь."), (1246.9, 1248.6, "О, догнал, понял?")]),
    "arrest": (3352.4, 3365.2, "these", "quirky_616896.mp3", [
        (3352.5, 3354.3, "Я от этих ментов уже в шоке просто."),
        (3354.7, 3355.6, "А где мой друг?"), (3356.6, 3357.4, "Опачки,"), (3357.7, 3359.2, "походу его приняли."),
        (3359.7, 3362.6, "Присаживаемся, присаживаемся,"), (3362.8, 3364.6, "ребятки, присаживаемся."),
        (3365.2, 3366.2, "Меня закрыли, братан."), (3366.4, 3367.2, "Да ладно.")]),
    "look": (2998.3, 3007.6, "look", "quirky_616896.mp3", [
        (2998.4, 3000.2, "Она закрыта, ты её открой."), (3000.4, 3003.1, "Открыть транспортное средство."),
        (3003.5, 3004.0, "Всё."), (3005.2, 3006.8, "Ну ты, конечно же, сел."),
        (3008.1, 3010.3, "Слышь, алё, ты не перепутал, браток?"), (3011.5, 3013.2, "Давай-ка, давай-ка.")]),
    "follow": (1561.5, 1571.4, "follow", "comedy_625697.mp3", [
        (1566.3, 1567.2, "Ну и где ты?"), (1567.5, 1568.4, "Ты упал вниз?"), (1568.7, 1569.7, "Я иду к тебе."),
        (1569.9, 1571.3, "Смотри, я выбираюсь просто."), (1573.2, 1573.9, "О, привет!"),
        (1574.9, 1576.0, "Давай, давай, газуй!")]),
    "stop": (2364.5, 2373.2, "work", "turnitup_195069.mp3", [
        (2365.4, 2366.8, "А, ты со мной едешь?"), (2367.0, 2367.8, "Я думал, ты за мной."),
        (2367.9, 2368.9, "Я с тобой еду, брат."), (2368.9, 2369.9, "Смотри, как я жёстко."),
        (2370.2, 2371.0, "В одной лодке."), (2371.3, 2372.4, "По кромке, по кромке."), (2372.5, 2373.1, "Вау."),
        (2378.6, 2379.5, "Ой-ой, я пропустил.")]),
    # 20.11 после разбора (понравились arrest + look): ещё два места, где герой сталкивается с другими людьми
    "cirk": (3254.6, 3260.0, "sec", "quirky_616896.mp3", [
        (3255.0, 3256.4, "Тут серьёзные дяди, конечно."), (3256.8, 3258.4, "Давайте, до свидания."),
        (3258.6, 3259.7, "Ёлки-палки,"), (3260.0, 3261.2, "это цирк,"), (3262.2, 3263.2, "это цирк."),
        (3264.9, 3266.6, "Так, куда дальше пойдём?"), (3267.4, 3269.5, "А давай проникнем куда-нибудь…")]),
    "cops": (3274.6, 3285.2, "follow", "quirky_616896.mp3", [
        (3275.2, 3276.1, "Я хочу подраться."), (3276.5, 3277.2, "Я захожу."),
        (3278.2, 3280.0, "Разрешите обратиться."), (3280.9, 3282.8, "Разрешите обратиться, товарищ."),
        (3285.2, 3286.3, "Слышь, ты что, глухой?"), (3286.4, 3287.4, "К тебе обращаемся."),
        (3287.9, 3288.8, "Подойди сюда."), (3289.0, 3289.6, "Сейчас мы разберёмся.")]),
}
SUB_TOP = 1250                                  # над спидометром игры (он в окне на 1341–1500)


def sub_chunks(lines: list[tuple[float, float, str]], t0: float) -> list[tuple[float, float, str]]:
    """Фразы → куски по 1–3 слова (ритм как в одобренной Матрёшке), время по доле символов; в секундах ролика."""
    out = []
    for a, b, txt in lines:
        ws = txt.split()
        groups, cur = [], []
        for w in ws:
            cur.append(w)
            if len(cur) >= 3 or w[-1] in ",.!?…" or len(" ".join(cur)) >= 18:
                groups.append(cur)
                cur = []
        if cur:
            if groups and len(cur) == 1 and len(cur[0]) <= 4:
                groups[-1] += cur
            else:
                groups.append(cur)
        tot = sum(len(" ".join(g)) for g in groups)
        x = a
        for g in groups:
            d = (b - a) * len(" ".join(g)) / tot
            out.append((round(x - t0, 3), round(x + d - t0, 3), " ".join(g)))
            x += d
    fixed = []                                     # без наложений: каждый кусок — до начала следующего
    for i, (a, b, txt) in enumerate(out):
        nb = out[i + 1][0] if i + 1 < len(out) else b + 0.4
        b = min(max(b + 0.25, a + 0.45), nb)
        fixed.append((max(0.0, a), min(DUR, b), txt))
    return [f for f in fixed if f[1] - f[0] > 0.1]


def sub_png(txt: str) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Белый субтитр с чёрной обводкой (как в Матрёшке 18.11), по центру, в безопасной зоне."""
    px = 80
    while px > 52 and font(px).getlength(txt) + 2 * round(px * 0.11) > 780:
        px -= 2
    f = font(px)
    st = max(3, round(px * 0.11))
    lines = [txt]
    if f.getlength(txt) + 2 * st > 780:
        ws = txt.split()
        k = min(range(1, len(ws)), key=lambda i: abs(f.getlength(" ".join(ws[:i])) - f.getlength(" ".join(ws[i:]))))
        lines = [" ".join(ws[:k]), " ".join(ws[k:])]
    asc, desc = f.getmetrics()
    adv = round(px * 1.12)
    top = SUB_TOP - (len(lines) - 1) * adv
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        d.text((W / 2, top + i * adv + asc), ln, font=f, anchor="ms", fill=(255, 255, 255, 255), stroke_width=st,
               stroke_fill=(0, 0, 0, 255))
    return img, img.getbbox()


def render_voice(name: str, dest: Path, work: Path, crop=(722, 40, 950, 950), src: Path = SRC1) -> list:
    """Мем-монтаж «wait» на одной сцене с войс-чатом + субтитры. → план кадров для сверки."""
    t0, tc, key, track, lines = VOICE[name]
    t0 = (round(t0 * FPS) - 0.25) / FPS                    # на сетку кадров
    cv = tc - t0
    music = MUSIC / track
    m_ss = music_ss(music)
    work.mkdir(parents=True, exist_ok=True)
    wy = (H - WIN_H) // 2
    lay, box = text_layer(TEXTS[key], "plate")
    assert not check_box(W, H, box), check_box(W, H, box)
    bb = lay.getbbox()
    tx, ty = bb[0] // 2 * 2, bb[1] // 2 * 2
    tpng = work / f"text_{key}.png"
    lay.crop((tx, ty, bb[2], bb[3])).save(tpng, compress_level=1)
    pdir = work / f"promo_{wy}"
    px_, py_ = promo_frames(pdir, wy)
    subs = sub_chunks(lines, t0)
    sins, sov = [], []
    for i, (a, b, txt) in enumerate(subs):
        im, sb = sub_png(txt)
        assert not check_box(W, H, sb), (txt, check_box(W, H, sb))
        sx, sy = sb[0] // 2 * 2, sb[1] // 2 * 2
        sp = work / f"sub_{i:02d}.png"
        im.crop((sx, sy, sb[2], sb[3])).save(sp, compress_level=1)
        sins += ["-i", str(sp)]
        sov.append((sx, sy, a, b))
    z, x, y = zoom_expr([(cv, 1.0, 1.0)])
    fc = (f"[0:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={round(DUR * FPS)},setpts=PTS-STARTPTS,setsar=1,"
          f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={WIN_W}x{WIN_H}:fps={FPS},pad={W}:{H}:0:{wy}:black,setsar=1[bg];"
          f"[bg][1:v]overlay={tx}:{ty}[v1];")
    last = "v1"
    for i, (sx, sy, a, b) in enumerate(sov):
        fc += f"[{last}][{3 + i}:v]overlay={sx}:{sy}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[s{i}];"
        last = f"s{i}"
    fc += (f"[2:v]setpts=PTS-STARTPTS+{PROMO_T0}/TB[pr];[{last}][pr]overlay={px_}:{py_}:eof_action=pass,"
           f"drawbox=x=0:y={wy}:w={W}:h={WIN_H}:color=white@0.55:t=fill:enable='between(t,{cv:.3f},{cv + 0.07:.3f})'[v];")
    a0 = 3 + len(sov)
    wh, pop = SFX / "whoosh" / "swing_487667.mp3", SFX / "pop" / "pop_402323.mp3"
    sc, bm, tb = SFXM / "scratch_108233.mp3", SFXM / "boom_392646.mp3", SFXM / "trombone_6347.mp3"

    def ms(t_: float) -> int:
        return round(t_ * 1000)

    cut = cv - 0.12
    trom = cv + 0.9
    fc += (f"[0:a]asetpts=PTS-STARTPTS,aresample=48000,atrim=0:{DUR:.3f},loudnorm=I=-15:TP=-2:LRA=11,"
           f"aresample=48000,asplit[gn][gk];"
           f"[{a0}:a]atrim=0:0.9,adelay={ms(PROMO_T0 - 0.25)}|{ms(PROMO_T0 - 0.25)},volume=0.45[wh];"
           f"[{a0 + 1}:a]atrim=0:0.5,adelay={ms(PROMO_T0)}|{ms(PROMO_T0)},volume=0.6[pp];"
           f"[{a0 + 2}:a]aresample=48000,loudnorm=I=-29:TP=-8:LRA=7,aresample=48000,"
           f"atrim=0:{cut:.3f},afade=t=in:d=0.2,afade=t=out:st={cut - 0.08:.3f}:d=0.08[mu0];"
           f"[mu0][gk]sidechaincompress=threshold=0.04:ratio=5:attack=20:release=400[mu];"
           f"[{a0 + 3}:a]atrim=0:0.75,afade=t=out:st=0.55:d=0.2,adelay={ms(cv - 0.32)}|{ms(cv - 0.32)},volume=0.8[sc];"
           f"[{a0 + 4}:a]adelay={ms(cv - 0.02)}|{ms(cv - 0.02)},volume=0.9[bm];"
           f"[{a0 + 5}:a]atrim=0:{max(0.5, DUR - trom):.3f},afade=t=out:st={max(0.1, DUR - trom - 0.4):.3f}:d=0.4,"
           f"adelay={ms(trom)}|{ms(trom)},volume=0.32[tb];"
           f"[gn][mu][wh][pp][sc][bm][tb]amix=inputs=7:duration=first:normalize=0,alimiter=limit=0.89,aresample=48000[a]")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.4f}", "-t", f"{DUR + 0.3:.3f}",
           *G.gpu_input(src, crop=crop, resize=(WIN_W, WIN_H)),
           "-i", str(tpng), "-framerate", str(FPS), "-i", str(pdir / "p_%03d.png"), *sins,
           "-i", str(wh), "-i", str(pop), "-ss", f"{m_ss:.2f}", "-t", f"{DUR + 1:.2f}", "-i", str(music),
           "-i", str(sc), "-i", str(bm), "-i", str(tb),
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(dest)]
    subprocess.run(cmd, check=True)
    return [(t0 + i / FPS, 1.0) for i in range(round(DUR * FPS))], cv


# 20.11 круг гипотез 1 (юзер: «ты ставишь тесты и гипотезы, я реагирую норм / не норм»)
VOICE.update({
    # H1: авария + живая реакция чата + последствие (экран «в критическом состоянии»)
    "medic": (1600.0, 1611.5, "drove", "bouncy_578469.mp3", [
        (1600.1, 1600.9, "Посмотри…"), (1601.2, 1602.3, "Посёлочная дорога."),
        (1602.4, 1603.9, "А, блин, меня захватило, бро!"), (1604.0, 1604.6, "Ой…"),
        (1609.0, 1610.4, "Прыжок, прыжок!"), (1610.5, 1612.2, "Ой-ой-ой-ой!"), (1612.5, 1614.4, "Давай, я еду…"),
        (1614.5, 1615.4, "Вызвать медика!")]),
    # H2: продолжение истории с ментами
    "run": (3287.6, 3291.6, "guy", "quirky_616896.mp3", [
        (3287.9, 3288.8, "Подойди сюда."), (3289.1, 3291.2, "У меня будут налоги, сейчас тебе платить."),
        (3291.6, 3292.6, "Он убегает!"), (3294.9, 3295.8, "Давай-давай."), (3296.2, 3297.3, "Давай-ка поговорим."),
        (3297.6, 3298.9, "Иди сюда, говори."), (3299.1, 3300.0, "Подойди."), (3300.7, 3301.6, "Отойди.")]),
})


def render_voice2(name: str, dest: Path, work: Path, cold: float = 0.0, meme: bool = True, with_music: bool = True,
                  crop=(722, 40, 950, 950), src: Path = SRC1):
    """Как render_voice, но с вариантами гипотез:
    cold > 0 — «холодный старт»: первые cold с — сама развязка (с удара), потом перемотка к началу истории;
    meme=False — без наезда/вспышки/скретча/бума/тромбона; with_music=False — только голоса чата."""
    t0, tc, key, track, lines = VOICE[name]
    t0 = (round(t0 * FPS) - 0.25) / FPS
    segs = []                                              # (начало в исходнике, длина)
    if cold:
        segs.append(((round((tc - 0.3) * FPS) - 0.25) / FPS, cold))
    segs.append((t0, DUR - cold))
    cv = cold + (tc - t0)
    work.mkdir(parents=True, exist_ok=True)
    wy = (H - WIN_H) // 2
    lay, box = text_layer(TEXTS[key], "plate")
    assert not check_box(W, H, box), check_box(W, H, box)
    bb = lay.getbbox()
    tx, ty = bb[0] // 2 * 2, bb[1] // 2 * 2
    tpng = work / f"text_{key}.png"
    lay.crop((tx, ty, bb[2], bb[3])).save(tpng, compress_level=1)
    pdir = work / f"promo_{wy}"
    px_, py_ = promo_frames(pdir, wy)
    subs = []
    off = 0.0
    for s0, ln in segs:                                    # субтитры каждого куска — в его время ролика
        for a, b, txt in sub_chunks(lines, s0):
            if a < ln - 0.1:
                subs.append((a + off, min(b, ln) + off, txt))
        off += ln
    vin = []
    for s0, ln in segs:
        vin += ["-ss", f"{s0:.4f}", "-t", f"{ln + 0.3:.3f}", *G.gpu_input(src, crop=crop, resize=(WIN_W, WIN_H))]
    n = len(segs)
    sins, sov = [], []
    for i, (a, b, txt) in enumerate(subs):
        im, sb = sub_png(txt)
        assert not check_box(W, H, sb), (txt, check_box(W, H, sb))
        sx, sy = sb[0] // 2 * 2, sb[1] // 2 * 2
        sp = work / f"sub_{i:02d}.png"
        im.crop((sx, sy, sb[2], sb[3])).save(sp, compress_level=1)
        sins += ["-i", str(sp)]
        sov.append((sx, sy, a, b))
    lab = None
    if cold:
        lab = work / "label_back.png"
        meme_label("10 секунд назад").save(lab)
    fc = ""
    for i, (s0, ln) in enumerate(segs):
        fc += (f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={round(ln * FPS)},setpts=PTS-STARTPTS,setsar=1[v{i}];"
               f"[{i}:a]asetpts=PTS-STARTPTS,aresample=48000,atrim=0:{ln:.3f},asetpts=PTS-STARTPTS[a{i}];")
    fc += ("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vc];"
           + "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[gc];")
    if meme:
        z, x, y = zoom_expr([(cv, 1.0, 1.0)])
        fc += f"[vc]zoompan=z='{z}':x='{x}':y='{y}':d=1:s={WIN_W}x{WIN_H}:fps={FPS},"
    else:
        fc += "[vc]"
    fc += f"pad={W}:{H}:0:{wy}:black,setsar=1[bg];[bg][{n}:v]overlay={tx}:{ty}[v1];"
    last = "v1"
    k = n + 2                                              # текст, промо, дальше субтитры
    for i, (sx, sy, a, b) in enumerate(sov):
        fc += f"[{last}][{k + i}:v]overlay={sx}:{sy}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[s{i}];"
        last = f"s{i}"
    k += len(sov)
    if lab is not None:
        fc += f"[{last}][{k}:v]overlay=170:{wy + 30}:enable='between(t,{cold:.3f},{cold + 1.6:.3f})'[lb];"
        last = "lb"
        k += 1
    flashes = ([cold] if cold else []) + ([cv] if meme else [])
    fc += f"[{n + 1}:v]setpts=PTS-STARTPTS+{PROMO_T0}/TB[pr];[{last}][pr]overlay={px_}:{py_}:eof_action=pass"
    if flashes:
        fl = "+".join(f"between(t,{f_:.3f},{f_ + 0.07:.3f})" for f_ in flashes)
        fc += f",drawbox=x=0:y={wy}:w={W}:h={WIN_H}:color=white@0.55:t=fill:enable='{fl}'"
    fc += "[v];"
    a0 = k
    wh, pop = SFX / "whoosh" / "swing_487667.mp3", SFX / "pop" / "pop_402323.mp3"
    sc, bm, tb = SFXM / "scratch_108233.mp3", SFXM / "boom_392646.mp3", SFXM / "trombone_6347.mp3"
    rw = SFXM / "needlerip_100415.mp3"

    def ms(t_: float) -> int:
        return round(t_ * 1000)

    music = MUSIC / track
    ains = ["-i", str(wh), "-i", str(pop)]
    fc += (f"[gc]loudnorm=I=-15:TP=-2:LRA=11,aresample=48000,asplit[gn][gk];"
           f"[{a0}:a]atrim=0:0.9,adelay={ms(PROMO_T0 - 0.25)}|{ms(PROMO_T0 - 0.25)},volume=0.45[wh];"
           f"[{a0 + 1}:a]atrim=0:0.5,adelay={ms(PROMO_T0)}|{ms(PROMO_T0)},volume=0.6[pp];")
    parts = ["[gn]", "[wh]", "[pp]"]
    j = a0 + 2
    if with_music:
        m_ss = music_ss(music)
        ains += ["-ss", f"{m_ss:.2f}", "-t", f"{DUR + 1:.2f}", "-i", str(music)]
        mstart = cold if cold else 0.0
        cut = (cv - 0.12) if meme else DUR
        fc += (f"[{j}:a]aresample=48000,loudnorm=I=-29:TP=-8:LRA=7,aresample=48000,atrim=0:{cut - mstart:.3f},"
               f"afade=t=in:d=0.2,afade=t=out:st={max(0.1, cut - mstart - (0.08 if meme else 0.5)):.3f}:d={0.08 if meme else 0.5},"
               f"adelay={ms(mstart)}|{ms(mstart)}[mu0];[mu0][gk]sidechaincompress=threshold=0.04:ratio=5:attack=20:release=400[mu];")
        parts.append("[mu]")
        j += 1
    else:
        fc += "[gk]anullsink;"
    if meme:
        trom = cv + 0.9
        ains += ["-i", str(sc), "-i", str(bm), "-i", str(tb)]
        fc += (f"[{j}:a]atrim=0:0.75,afade=t=out:st=0.55:d=0.2,adelay={ms(cv - 0.32)}|{ms(cv - 0.32)},volume=0.8[sc];"
               f"[{j + 1}:a]adelay={ms(cv - 0.02)}|{ms(cv - 0.02)},volume=0.9[bm];"
               f"[{j + 2}:a]atrim=0:{max(0.5, DUR - trom):.3f},afade=t=out:st={max(0.1, DUR - trom - 0.4):.3f}:d=0.4,"
               f"adelay={ms(trom)}|{ms(trom)},volume=0.32[tb];")
        parts += ["[sc]", "[bm]", "[tb]"]
        j += 3
    if cold:
        ains += ["-i", str(rw)]
        fc += f"[{j}:a]atrim=0:0.7,afade=t=out:st=0.5:d=0.2,adelay={ms(cold - 0.35)}|{ms(cold - 0.35)},volume=0.7[rw];"
        parts.append("[rw]")
        j += 1
    fc += f"{''.join(parts)}amix=inputs={len(parts)}:duration=first:normalize=0,alimiter=limit=0.89,aresample=48000[a]"
    cmd = ["ffmpeg", "-v", "error", "-y", *vin, "-i", str(tpng), "-framerate", str(FPS), "-i", str(pdir / "p_%03d.png"),
           *sins, *(["-loop", "1", "-t", str(DUR), "-i", str(lab)] if lab else []), *ains,
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(dest)]
    subprocess.run(cmd, check=True)
    plan = []
    off = 0.0
    for s0, ln in segs:
        plan += [(s0 + i / FPS, 1.0) for i in range(round(ln * FPS))]
    return plan, cv, [cold] if cold else []


# 20.11 круг 2 — по docs/HUMOR_ATTENTION.md (наука о смешном и внимании):
#  п.3/4  удар — живая реплика чата целиком и чисто: музыка уходит перед ней, никаких скретча/бума ПОВЕРХ голоса;
#         один мем-звук максимум и только ПОСЛЕ реакции;
#  п.7    «дерзкий → получил по заслугам» (dare: «хочу подраться» → «меня закрыли»);
#  п.11   на ударе наезд на героя (лицо/фигура крупно), без вспышки;
#  п.15   плашка DVIJ не закрывает героя и реакцию — в верхней части окна;
#  п.8    субтитр удара — вместе с голосом (не раньше).
# STORY: имя → (куски исходника [(начало, длина)], удар (время исходника), текст сверху, музыка, фразы,
#               мем-звук после реакции (время исходника) или None, подпись на стыке кусков или None)
STORY = {
    "dare": ([(3274.9, 6.1), (3359.6, 8.9)], 3365.2, "follow", "quirky_616896.mp3", [
        (3275.2, 3276.1, "Я хочу подраться."), (3276.5, 3277.2, "Я захожу."), (3278.2, 3280.0, "Разрешите обратиться."),
        (3359.7, 3362.6, "Присаживаемся, присаживаемся,"), (3362.8, 3364.6, "ребятки, присаживаемся."),
        (3365.2, 3366.2, "Меня закрыли, братан."), (3366.4, 3367.2, "Да ладно.")], 3367.35, "минуту спустя"),
    "look2": ([(2998.3, 15.0)], 3007.6, "look", "quirky_616896.mp3", VOICE["look"][4], 3013.3, None),
    "arrest2": ([(3352.4, 15.0)], 3365.2, "these", "quirky_616896.mp3", VOICE["arrest"][4], None, None),
    "cirk2": ([(3254.6, 15.0)], 3260.0, "sec", "quirky_616896.mp3", VOICE["cirk"][4], 3263.35, None),
    "cops2": ([(3274.6, 15.0)], 3285.2, "follow", "quirky_616896.mp3", VOICE["cops"][4], None, None),
}
# 20.11 после круга 2 (R2 look «реально смешно»): та же схема — другой игрок нарушил, герой наказан на экране, друг
# живо издевается. 9:31 у героя угоняют розовую тачку прямо из-под носа: «Он в неё сел!.. Вот ты допрыгался, дружок.
# Тебе кореш тачку купил, а ты её просто — вааа!»
STORY["stolen"] = ([(570.3, 15.0)], 576.8, "water", "quirky_616896.mp3", [
    (571.1, 572.0, "Он в неё сел!"), (573.3, 573.8, "Вот"), (576.8, 577.9, "ты допрыгался,"), (579.4, 580.1, "дружок."),
    (582.1, 583.6, "Тебе кореш тачку купил,"), (583.8, 584.9, "а ты её просто…"), (585.0, 585.6, "ВААА!")], None, None)
# 20.11 круг 3 (юзер: «ещё тестовые, ещё варианты»)
STORY["stolen_setup"] = ([(569.0, 15.0)], 576.8, "water", "quirky_616896.mp3", [
    (569.4, 570.4, "Ты не можешь продать эту тачку."), (571.1, 572.0, "Он в неё сел!"), (573.3, 573.8, "Вот"),
    (576.8, 577.9, "ты допрыгался,"), (579.4, 580.1, "дружок."), (582.1, 583.6, "Тебе кореш тачку купил,"),
    (583.8, 584.9, "а ты её просто…")], None, None)
STORY["arrest_opa"] = ([(3352.4, 15.0)], 3356.6, "these", "quirky_616896.mp3", VOICE["arrest"][4], None, None)
STORY["drive"] = ([(2655.2, 15.0)], 2663.3, "work", "humor_634990.mp3", [
    (2658.3, 2660.6, "А, ты ведёшь?"), (2661.1, 2661.9, "В смысле, я веду?"), (2662.2, 2662.9, "Ты ведёшь?"),
    (2663.3, 2664.2, "Нет, ты ведёшь."), (2666.6, 2668.8, "Братик, я вообще-то устал сегодня."),
    (2669.3, 2670.1, "Поведи ты.")], None, None)
PROMO_TOP = True                                           # плашка DVIJ в верхней трети окна (не на герое)


# 20.11 юзер: «музыки не слышно особо — настроить, чтоб не перебивала, по эквалайзеру». Было: −29 LUFS + жёсткое
# приглушение под голос (ratio 5) → почти пропадала. Теперь (MIX):
#   громче (−21 LUFS), из музыки вырезана полоса речи 300 Гц–3,5 кГц (голоса чата поверх неё разборчивы), чуть
#   добавлены низ и верх (музыку слышно «вокруг» голоса); приглушение под голос мягкое (ratio 2.5);
#   «drop» — перед ударом уходит (реплика чисто), после реакции возвращается; «cont» — играет весь ролик.
MIX = {"mode": "drop", "lufs": -21.0, "back": 2.6}


def music_filter(idx: int, cv: float) -> str:
    eq = ("equalizer=f=1700:t=q:w=1.1:g=-7,equalizer=f=450:t=q:w=1.2:g=-3,"
          "bass=g=2.5:f=110,treble=g=2:f=7500")
    if MIX["mode"] == "old":
        cut = cv - 0.35
        return (f"[{idx}:a]aresample=48000,loudnorm=I=-29:TP=-8:LRA=7,aresample=48000,atrim=0:{cut:.3f},"
                f"afade=t=in:d=0.2,afade=t=out:st={cut - 0.3:.3f}:d=0.3[mu0];"
                f"[mu0][gk]sidechaincompress=threshold=0.04:ratio=5:attack=20:release=400[mu];")
    if MIX["mode"] == "drop":
        c, b = cv - 0.35, cv + MIX["back"]
        vol = f"max(min(max(({c:.3f}-t)/0.3,0),1),min(max((t-{b:.3f})/0.8,0),1))"
    else:                                              # cont: весь ролик, на ударе лишь чуть тише
        vol = f"1-0.35*min(max(1-abs(t-{cv + 0.6:.3f})/1.2,0),1)"
    return (f"[{idx}:a]aresample=48000,loudnorm=I={MIX['lufs']}:TP=-6:LRA=7,aresample=48000,{eq},"
            f"atrim=0:{DUR:.3f},afade=t=in:d=0.2,afade=t=out:st={DUR - 0.5:.3f}:d=0.5,"
            f"volume='{vol}':eval=frame[mu0];"
            f"[mu0][gk]sidechaincompress=threshold=0.08:ratio=2.5:attack=15:release=250[mu];")


def render_story(name: str, dest: Path, work: Path, crop=(722, 40, 950, 950), src: Path = SRC1,
                 key: str | None = None, track: str | None = None, m_ss: float | None = None,
                 pdir: Path | None = None, pv=None, zv=None):
    segs0, tc, key0, track0, lines, sfx_at, joint = STORY[name]
    key, track = key or key0, track or track0
    segs = [((round(s0 * FPS) - 0.25) / FPS, ln) for s0, ln in segs0]
    assert abs(sum(ln for _, ln in segs) - DUR) < 1e-6

    def vt(t_src: float) -> float:                         # время исходника → время ролика
        off = 0.0
        for s0, ln in segs:
            if s0 - 0.05 <= t_src <= s0 + ln + 0.05:
                return off + (t_src - s0)
            off += ln
        raise ValueError(t_src)

    cv = vt(tc)
    work.mkdir(parents=True, exist_ok=True)
    wy = (H - WIN_H) // 2
    lay, box = text_layer(TEXTS[key], "plate")
    assert not check_box(W, H, box), check_box(W, H, box)
    bb = lay.getbbox()
    tx, ty = bb[0] // 2 * 2, bb[1] // 2 * 2
    tpng = work / f"text_{key}.png"
    lay.crop((tx, ty, bb[2], bb[3])).save(tpng, compress_level=1)
    if pdir is None:
        pdir = work / f"promo_{wy}"
        px_, py_ = promo_frames(pdir, wy)
    elif pv is None:                                       # партия: кадры промо готовы заранее (общие)
        px_, py_ = PROMO_XY[wy]
    else:                                                  # своя плашка: наклон/размер — общие кадры по паре
        dxp, dyp, rot, sc = pv
        pdir = pdir.parent / f"promo_{wy}_{rot:+.0f}_{sc:.2f}"
        with PROMO_LOCK:
            if not (pdir / "ok").exists():
                promo_frames(pdir, wy, rot, sc)
        bw, bh = (int(v) for v in (pdir / "ok").read_text(encoding="utf-8").split())
        px_, py_ = (W - bw) // 2 + dxp, wy + 40 + dyp
        px_, py_ = px_ // 2 * 2, py_ // 2 * 2
        pb = (px_ + (bw - 720 * sc) / 2, py_ + (bh - 300 * sc) / 2, px_ + (bw + 720 * sc) / 2, py_ + (bh + 300 * sc) / 2)
        assert not check_box(W, H, tuple(round(v) for v in pb)), ("промо вне зоны", pv, check_box(W, H, tuple(round(v) for v in pb)))
    if PROMO_TOP and pv is None:
        py_ = wy + 40                                      # верх окна: плашка 360 px → до wy+400, герой ниже
        assert not check_box(W, H, (px_ + 60, py_ + 30, W - px_ - 60, py_ + 360))
    subs = []
    off = 0.0
    for s0, ln in segs:
        for a, b, txt in sub_chunks([l_ for l_ in lines if s0 - 0.2 <= l_[0] <= s0 + ln], s0):
            if a < ln - 0.1:
                subs.append((a + off, min(b, ln) + off, txt))
        off += ln
    vin = []
    for s0, ln in segs:
        vin += ["-ss", f"{s0:.4f}", "-t", f"{ln + 0.3:.3f}", *G.gpu_input(src, crop=crop, resize=(WIN_W, WIN_H))]
    n = len(segs)
    sins, sov = [], []
    for i, (a, b, txt) in enumerate(subs):
        im, sb = sub_png(txt)
        assert not check_box(W, H, sb), (txt, check_box(W, H, sb))
        sx, sy = sb[0] // 2 * 2, sb[1] // 2 * 2
        sp = work / f"sub_{i:02d}.png"
        im.crop((sx, sy, sb[2], sb[3])).save(sp, compress_level=1)
        sins += ["-i", str(sp)]
        sov.append((sx, sy, a, b))
    lab = None
    if joint and n > 1:
        lab = work / "label_joint.png"
        meme_label(joint).save(lab)
    fc = ""
    for i, (s0, ln) in enumerate(segs):
        fc += (f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,trim=end_frame={round(ln * FPS)},setpts=PTS-STARTPTS,setsar=1[v{i}];"
               f"[{i}:a]asetpts=PTS-STARTPTS,aresample=48000,atrim=0:{ln:.3f},asetpts=PTS-STARTPTS[a{i}];")
    fc += ("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vc];"
           + "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[gc];")
    # наезд на героя на ударе (п.11), держим до реакции
    z, x, y = zoom_expr([(cv, 1.0, 1.0)], *(zv or (0.42, 0.0, 0.0)))
    fc += f"[vc]zoompan=z='{z}':x='{x}':y='{y}':d=1:s={WIN_W}x{WIN_H}:fps={FPS},pad={W}:{H}:0:{wy}:black,setsar=1[bg];"
    fc += f"[bg][{n}:v]overlay={tx}:{ty}[v1];"
    last = "v1"
    k = n + 2
    for i, (sx, sy, a, b) in enumerate(sov):
        fc += f"[{last}][{k + i}:v]overlay={sx}:{sy}:enable='between(t,{a:.3f},{b - 0.001:.3f})'[s{i}];"
        last = f"s{i}"
    k += len(sov)
    if lab is not None:
        jt = segs[0][1]
        fc += f"[{last}][{k}:v]overlay=170:{wy + 30}:enable='between(t,{jt:.3f},{jt + 1.6:.3f})'[lb];"
        last = "lb"
        k += 1
    fc += f"[{n + 1}:v]setpts=PTS-STARTPTS+{PROMO_T0}/TB[pr];[{last}][pr]overlay={px_}:{py_}:eof_action=pass[v];"
    a0 = k
    wh, pop = SFX / "whoosh" / "swing_487667.mp3", SFX / "pop" / "pop_402323.mp3"
    bm = SFXM / "boom_392646.mp3"

    def ms(t_: float) -> int:
        return round(t_ * 1000)

    music = MUSIC / track
    m_ss = music_ss(music) if m_ss is None else m_ss
    cut = cv - 0.35                                        # музыка уходит до удара: реплика звучит чисто
    fc += (f"[gc]loudnorm=I=-15:TP=-2:LRA=11,aresample=48000,asplit[gn][gk];"
           f"[{a0}:a]atrim=0:0.9,adelay={ms(PROMO_T0 - 0.25)}|{ms(PROMO_T0 - 0.25)},volume=0.45[wh];"
           f"[{a0 + 1}:a]atrim=0:0.5,adelay={ms(PROMO_T0)}|{ms(PROMO_T0)},volume=0.6[pp];"
           + music_filter(a0 + 2, cv))
    parts = ["[gn]", "[mu]", "[wh]", "[pp]"]
    ains = ["-i", str(wh), "-i", str(pop), "-ss", f"{m_ss:.2f}", "-t", f"{DUR + 1:.2f}", "-i", str(music)]
    if sfx_at is not None and vt(sfx_at) < DUR - 0.5:
        st_ = vt(sfx_at)
        ains += ["-i", str(bm)]
        fc += f"[{a0 + 3}:a]atrim=0:{min(1.3, DUR - st_):.3f},adelay={ms(st_)}|{ms(st_)},volume=0.75[bm];"
        parts.append("[bm]")
    fc += f"{''.join(parts)}amix=inputs={len(parts)}:duration=first:normalize=0,alimiter=limit=0.89,aresample=48000[a]"
    cmd = ["ffmpeg", "-v", "error", "-y", *vin, "-i", str(tpng), "-framerate", str(FPS), "-i", str(pdir / "p_%03d.png"),
           *sins, *(["-loop", "1", "-t", str(DUR), "-i", str(lab)] if lab else []), *ains,
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{DUR:.3f}", "-r", str(FPS),
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(dest)]
    subprocess.run(cmd, check=True)
    plan = []
    for s0, ln in segs:
        plan += [(s0 + i / FPS, 1.0) for i in range(round(ln * FPS))]
    cuts = []
    off = 0.0
    for s0, ln in segs[:-1]:
        off += ln
        cuts.append(off)
    return plan, cv, cuts


def story_audio(name: str, track: str, m_ss: float, dest_video: Path, src: Path = SRC1) -> None:
    """Только звук ролика партии заново (новая музыка MIX) → вшить в готовый ролик, видео копируется как есть
    (кадры, сверка и уникальность не меняются)."""
    segs0, tc, _, _, lines, sfx_at, _ = STORY[name]
    segs = [((round(s0 * FPS) - 0.25) / FPS, ln) for s0, ln in segs0]
    off, cv, sfx_v = 0.0, None, None
    for s0, ln in segs:
        if s0 - 0.05 <= tc <= s0 + ln + 0.05:
            cv = off + tc - s0
        if sfx_at is not None and s0 - 0.05 <= sfx_at <= s0 + ln + 0.05:
            sfx_v = off + sfx_at - s0
        off += ln
    n = len(segs)
    ins, fc = [], ""
    for i, (s0, ln) in enumerate(segs):
        ins += ["-ss", f"{s0:.4f}", "-t", f"{ln + 0.3:.3f}", "-i", str(src)]
        fc += f"[{i}:a]asetpts=PTS-STARTPTS,aresample=48000,atrim=0:{ln:.3f},asetpts=PTS-STARTPTS[a{i}];"
    fc += "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[gc];"
    a0 = n
    wh, pop = SFX / "whoosh" / "swing_487667.mp3", SFX / "pop" / "pop_402323.mp3"
    bm = SFXM / "boom_392646.mp3"

    def ms(t_: float) -> int:
        return round(t_ * 1000)

    ins += ["-i", str(wh), "-i", str(pop), "-ss", f"{m_ss:.2f}", "-t", f"{DUR + 1:.2f}", "-i", str(MUSIC / track)]
    fc += (f"[gc]loudnorm=I=-15:TP=-2:LRA=11,aresample=48000,asplit[gn][gk];"
           f"[{a0}:a]atrim=0:0.9,adelay={ms(PROMO_T0 - 0.25)}|{ms(PROMO_T0 - 0.25)},volume=0.45[wh];"
           f"[{a0 + 1}:a]atrim=0:0.5,adelay={ms(PROMO_T0)}|{ms(PROMO_T0)},volume=0.6[pp];" + music_filter(a0 + 2, cv))
    parts = ["[gn]", "[mu]", "[wh]", "[pp]"]
    if sfx_v is not None and sfx_v < DUR - 0.5:
        ins += ["-i", str(bm)]
        fc += f"[{a0 + 3}:a]atrim=0:{min(1.3, DUR - sfx_v):.3f},adelay={ms(sfx_v)}|{ms(sfx_v)},volume=0.75[bm];"
        parts.append("[bm]")
    fc += f"{''.join(parts)}amix=inputs={len(parts)}:duration=first:normalize=0,alimiter=limit=0.89,aresample=48000[a]"
    tmp = dest_video.with_name(dest_video.stem + ".remix.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(dest_video), *ins, "-filter_complex", fc,
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{DUR:.3f}",
                    *G.CLEAN, str(tmp)], check=True)
    tmp.replace(dest_video)


def remix_batch(jobs: int = 8) -> int:
    """Новая музыка во все ролики партии (по batch_log.jsonl), параллельно."""
    import json
    from concurrent.futures import ThreadPoolExecutor
    rows = [json.loads(l_) for l_ in (WORK / "batch_log.jsonl").read_text(encoding="utf-8").splitlines() if l_.strip()]
    last = {r["file"]: r for r in rows}                      # последняя запись на файл
    files = {f.name: f for d in ("YT", "TT") for f in (ROOT / "output" / f"1647_matryoshka_{PROMO}_{d}_{PACK}").glob("*.mp4")}
    done = [0]

    def one(r):
        story_audio(r["name"], r["track"], r["m_ss"], files[r["file"]])
        done[0] += 1
        if done[0] % 50 == 0:
            print("звук пересобран", done[0], flush=True)

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, [r for f_, r in last.items() if f_ in files]))
    print("звук пересобран всего", done[0], "из", len(files), flush=True)
    return 0


# ---------------- партия 1647: 200 YT + 200 TT (20.11) ----------------
# моменты по реакции юзера: look «реально смешно» (больше всех), stolen «норм», arrest «норм, не вау» (меньше всех)
QUOTA = {"look2": 170, "stolen": 130, "arrest2": 100}
KEYS = {"look2": ["look"], "stolen": ["water", "sec"], "arrest2": ["these", "follow"]}   # тексты ТЗ под ситуацию
TRACKS = ["quirky_616896.mp3", "humor_634990.mp3", "comedy_625697.mp3", "bouncy_578469.mp3"]
WORK = ROOT / "output" / "_work" / "1647"
PROMO_XY: dict[int, tuple[int, int]] = {}
import threading as _th  # noqa: E402
PROMO_LOCK = _th.Lock()
PACK = 200


def out_path(plat: str, n: int) -> Path:
    return ROOT / "output" / f"1647_matryoshka_{PROMO}_{plat}_{PACK}" / f"1647_matryoshka_{PROMO}_{plat.lower()}_{n + 1:03d}.mp4"


def batch_plan(seed: int = 16471) -> list[dict]:
    import json
    import random
    rng = random.Random(seed)
    var = json.loads((WORK / "variants.json").read_text(encoding="utf-8"))
    rows = []
    for name, q in QUOTA.items():
        vs = var[name][:]
        assert len(vs) >= q, (name, len(vs), q)
        rng.shuffle(vs)
        ss0 = {t: music_ss(MUSIC / t) for t in TRACKS}
        for i in range(q):
            t = TRACKS[len(rows) % len(TRACKS)]
            rows.append(dict(name=name, crop=vs[i], key=KEYS[name][i % len(KEYS[name])], track=t,
                             m_ss=round(max(0.0, ss0[t] + rng.uniform(-4, 4)), 2)))
    rng.shuffle(rows)
    for j, r in enumerate(rows):                           # моменты вперемешку по обеим площадкам
        r.update(j=j, plat="YT" if j % 2 == 0 else "TT", n=j // 2)
    return rows


def frame_check_story(dest: Path, plan: list, cv: float, crop) -> int:
    """Покадровая сверка: кадр ролика = кадр исходника с тем же номером (полоса окна без надписей; наезд и промо
    пропускаем). → число сдвигов."""
    x0, y0, sz = crop
    S_ = 64

    def rd(args):
        raw = subprocess.run(["ffmpeg", "-v", "error", *args, "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                             capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, S_, S_).astype(np.float32)

    o = rd(["-i", str(dest), "-vf", f"crop=1080:1080:0:{(H - WIN_H) // 2},scale={S_}:{S_}"])
    segs, st = [], 0
    for i in range(1, len(plan) + 1):
        if i == len(plan) or abs(plan[i][0] - plan[i - 1][0] - 1 / FPS) > 0.01:
            segs.append((st, i))
            st = i
    bad = 0
    R = slice(10, 46)
    for a, b in segs:
        s_ = rd(["-ss", f"{plan[a][0]:.4f}", "-t", f"{(b - a) / FPS + 0.3:.3f}", "-i", str(SRC1), "-vf",
                 f"fps={FPS},crop={sz}:{sz}:{x0}:{y0},scale={S_}:{S_}"])
        for i in range(a, b):
            t = i / FPS
            if cv - 0.1 <= t <= cv + 2.4 or 6.9 <= t <= 8.35 or i >= len(o):
                continue
            j = i - a
            oo = o[i][R] - o[i][R].mean()
            c = [(float(np.abs(oo - (s_[k][R] - s_[k][R].mean())).mean()), k - j)
                 for k in range(max(0, j - 3), min(len(s_), j + 4))]
            bb = min(c)
            d0 = float(np.abs(oo - (s_[j][R] - s_[j][R].mean())).mean()) if j < len(s_) else 99.0
            if bb[1] != 0 and d0 - bb[0] > 0.5:
                bad += 1
    return bad


def batch(jobs: int, reverse: bool, claims: str = "b400") -> int:
    import json
    from concurrent.futures import ThreadPoolExecutor
    from core.farm_node import Claims, Progress, local_dir
    global WIN_H
    WIN_H = RATIOS["1x1"][0]
    pj = WORK / "batch_plan.json"
    if not pj.exists():
        pj.write_text(json.dumps(batch_plan(), indent=0), encoding="utf-8")
    rows = json.loads(pj.read_text(encoding="utf-8"))
    cl = Claims(WORK / "claims" / claims)
    prog = Progress("build_1647_matryoshka.py")
    lw = local_dir(WORK / "layers_b400")
    wy = (H - WIN_H) // 2
    pdir = lw / f"promo_{wy}"
    PROMO_XY[wy] = promo_frames(pdir, wy)                  # один раз на машину
    log = WORK / "batch_log.jsonl"
    made = [0]

    def one(r):
        key = f"v{r['j']}"
        dest = out_path(r["plat"], r["n"])
        if dest.exists() or not cl.take(key):
            return
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            x0, y0, sz = r["crop"]
            tmp = dest.with_name(dest.stem + ".part.mp4")
            plan, cv, _ = render_story(r["name"], tmp, lw / key, crop=(x0, y0, sz, sz), key=r["key"],
                                       track=r["track"], m_ss=r["m_ss"], pdir=pdir, pv=r.get("pv"), zv=r.get("zv"))
            bad = frame_check_story(tmp, plan, cv, (x0, y0, sz))
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                        str(tmp)], capture_output=True, text=True).stdout or 0)
            if bad or abs(dur - DUR) > 0.05:
                raise RuntimeError(f"сверка: сдвигов {bad}, длина {dur:.3f}")
            tmp.replace(dest)
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(j=r["j"], file=dest.name, name=r["name"], crop=r["crop"], key=r["key"],
                                        track=r["track"], m_ss=r["m_ss"], cv=round(cv, 3), shifts=bad),
                                   ensure_ascii=False) + "\n")
        except Exception as e:                                 # один сбой не останавливает партию
            cl.drop(key)
            print("ошибка", key, dest.name, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        prog("1647 Матрёшка DVIJ: сборка + покадровая сверка", len(list(cl.d.glob("*.done"))), len(rows))

    order = rows[::-1] if reverse else rows
    with ThreadPoolExecutor(jobs) as ex:
        for _ in ex.map(one, order):
            pass
    prog.close()
    print("эта машина собрала", made[0], "| всего готово (все машины):", len(list(cl.d.glob("*.done"))), "из", len(rows),
          flush=True)
    return 0


def qa_sheet(files: list[Path], out: Path) -> None:
    """Кадры 1 с и 7.3 с каждого ролика + рамка безопасной зоны."""
    tiles = []
    for f in files:
        for t in (1.0, 7.3):
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(f), "-frames:v", "1", "-f", "rawvideo",
                                "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
            im = Image.fromarray(np.frombuffer(r.stdout, np.uint8).reshape(H, W, 3))
            tiles.append(draw_overlay(im.convert("RGBA")).convert("RGB").resize((360, 640)))
    sheet = Image.new("RGB", (360 * len(tiles), 640), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * 360, 0))
    sheet.save(out, quality=90)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--ratio", default="4x5", choices=list(RATIOS))
    ap.add_argument("--test2", action="store_true", help="20.11: смешная музыка + зрелищные моменты, 1:1 плашка")
    ap.add_argument("--test3", action="store_true", help="20.11: мем-монтаж аварий (wait / replay)")
    ap.add_argument("--test4", action="store_true", help="20.11: моменты с реакцией войс-чата + субтитры")
    ap.add_argument("--only", default="", help="имена сцен VOICE через запятую")
    ap.add_argument("--round1", action="store_true", help="20.11 круг гипотез 1")
    ap.add_argument("--round2", action="store_true", help="20.11 круг 2 по docs/HUMOR_ATTENTION.md")
    ap.add_argument("--batch", action="store_true", help="партия 200 YT + 200 TT (две машины, заявки)")
    ap.add_argument("--round3", action="store_true", help="20.11 круг 3")
    ap.add_argument("--mixtest", action="store_true", help="20.11 музыка: drop / cont на R2 и T2")
    ap.add_argument("--remix", choices=["drop", "cont"], help="новая музыка во все ролики партии (видео не трогаем)")
    ap.add_argument("--plan", action="store_true", help="только план партии → output/_work/1647/batch_plan.json")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--claims", default="b400", help="папка заявок (новая — для пересборки части партии)")
    ap.add_argument("--plan2", action="store_true", help="20.11: разнообразие — 120 роликов на T1–T4")
    ap.add_argument("--fix", default="", help="pairs.json проверки схожести → пересборка одного ролика из каждой пары > 1 %%")
    ap.add_argument("--fixtag", default="v2")
    a = ap.parse_args()
    global WIN_H, CROP
    WIN_H, CROP = RATIOS[a.ratio]
    sfx = "" if a.ratio == "4x5" else f"_{a.ratio}"
    if a.remix:
        MIX["mode"] = a.remix
        raise SystemExit(remix_batch())
    if a.mixtest:
        WIN_H, CROP = RATIOS["1x1"]
        out = ROOT / "output" / "_work" / f"1647_matryoshka_{PROMO}_mix"
        out.mkdir(parents=True, exist_ok=True)
        for mode in ("drop", "cont"):
            MIX["mode"] = mode
            for name, tag in (("look2", "look"), ("stolen", "stolen")):
                dest = out / f"1647_matryoshka_{PROMO}_music_{mode}_{tag}.mp4"
                render_story(name, dest, out / f"_l_{mode}_{tag}")
                print(dest.name)
        return
    if a.round3:
        WIN_H, CROP = RATIOS["1x1"]
        out = ROOT / "output" / "_work" / f"1647_matryoshka_{PROMO}_round3"
        out.mkdir(parents=True, exist_ok=True)
        import json
        from concurrent.futures import ThreadPoolExecutor
        jobs3 = [("T1_look_text_sec", "look2", "sec"), ("T2_stolen_with_setup", "stolen_setup", None),
                 ("T3_arrest_hit_on_omon", "arrest_opa", None), ("T4_who_drives", "drive", None)]

        def one3r(it):
            tag, name, key = it
            dest = out / f"1647_matryoshka_{PROMO}_{tag}.mp4"
            plan, cv, cuts = render_story(name, dest, out / f"_l_{tag}", key=key)
            dest.with_suffix(".plan.json").write_text(json.dumps(dict(plan=plan, cv=cv, cuts=cuts)), encoding="utf-8")
            return dest, plan, cv

        with ThreadPoolExecutor(2) as ex:
            res = list(ex.map(one3r, jobs3))
        for d_, plan, cv in res:
            print(d_.name, "удар на", round(cv, 2), "сдвигов", frame_check_story(d_, plan, cv, (722, 40, 950)))
        return
    if a.fix:
        import json
        import random
        import shutil
        from collections import Counter
        rng = random.Random(hash(a.fixtag) & 0xFFFF)
        pj = WORK / "batch_plan.json"
        rows = json.loads(pj.read_text(encoding="utf-8"))
        byfile = {out_path(r["plat"], r["n"]).name: r for r in rows}
        d = json.loads(Path(a.fix).read_text(encoding="utf-8"))
        bad = [(Path(x).name, Path(y).name, n) for x, y, n in d.get("pairs", []) if n / (DUR * FPS) > 0.01]
        hits = Counter(f for x, y, _ in bad for f in (x, y))
        victims = set()
        for x, y, _ in sorted(bad, key=lambda t: -t[2]):
            if x in victims or y in victims:
                continue
            victims.add(max((x, y), key=lambda f: (hits[f], f)))
        var = json.loads((WORK / "variants.json").read_text(encoding="utf-8"))
        base = {"look2": "look2", "stolen": "stolen", "stolen_setup": "stolen", "arrest2": "arrest2",
                "arrest_opa": "arrest2", "drive": "drive"}
        used = {tuple(r["crop"]) for r in rows}
        old = WORK / f"replaced_{a.fixtag}"
        old.mkdir(parents=True, exist_ok=True)
        newcrop = 0
        for f in sorted(victims):
            r = byfile[f]
            free = [c for c in var[base[r["name"]]] if tuple(c) not in used]
            if free and hits[f] >= 2:                         # в нескольких парах — ещё и другое окно
                c = rng.choice(free)
                used.add(tuple(c))
                r["crop"] = c
                newcrop += 1
            r["pv"] = [rng.choice([-50, 0, 50]), rng.choice([0, 50, 100]), rng.choice([-4, 0, 4]), rng.choice([0.88, 0.96])]
            r["zv"] = [round(rng.uniform(0.28, 0.58), 3), round(rng.uniform(-0.08, 0.08), 3), round(rng.uniform(-0.06, 0.06), 3)]
            r["redo"] = a.fixtag
            src_f = out_path(r["plat"], r["n"])
            if src_f.exists():
                shutil.move(str(src_f), str(old / src_f.name))
        pj.write_text(json.dumps(rows, indent=0), encoding="utf-8")
        print("пар > 1 %:", len(bad), "| пересобрать", len(victims), "| из них с новым окном", newcrop)
        return
    if a.plan2:
        import json
        import random
        import shutil
        from collections import Counter
        rng = random.Random(16472)
        pj = WORK / "batch_plan.json"
        rows = json.loads(pj.read_text(encoding="utf-8"))
        if not (WORK / "batch_plan_v1.json").exists():
            shutil.copy(pj, WORK / "batch_plan_v1.json")
        var = json.loads((WORK / "variants.json").read_text(encoding="utf-8"))
        drive_crops = var["drive"][:]
        rng.shuffle(drive_crops)
        by = {}
        for r in rows:
            by.setdefault(r["name"], []).append(r)
        for v in by.values():
            rng.shuffle(v)
        change = []
        for name, n in (("look2", 20), ("stolen", 10), ("arrest2", 10)):           # 40 → новая сцена «кто ведёт»
            for r in by[name][:n]:
                r.update(name="drive", key="work", crop=drive_crops.pop(), redo=True)
                change.append(r)
            by[name] = by[name][n:]
        for r in by["look2"][:20]:                                                # T1: другой текст ТЗ
            r.update(key="sec", redo=True)
            change.append(r)
        for r in by["stolen"][:30]:                                               # T2: с завязкой
            r.update(name="stolen_setup", redo=True)
            change.append(r)
        for r in by["arrest2"][:30]:                                              # T3: удар на ОМОНе
            r.update(name="arrest_opa", redo=True)
            change.append(r)
        old = WORK / "replaced_v1"
        old.mkdir(parents=True, exist_ok=True)
        moved = 0
        for r in change:
            f = out_path(r["plat"], r["n"])
            if f.exists():
                shutil.move(str(f), str(old / f.name))
                moved += 1
        pj.write_text(json.dumps(rows, indent=0), encoding="utf-8")
        print("пересобрать", len(change), "| убрано в", old, moved)
        print(Counter((r["name"], r["key"]) for r in rows))
        return
    if a.plan:
        import json
        from collections import Counter
        rows = batch_plan()
        (WORK / "batch_plan.json").write_text(json.dumps(rows, indent=0), encoding="utf-8")
        print("моменты", Counter((r["name"], r["plat"]) for r in rows))
        print("тексты", Counter((r["name"], r["key"]) for r in rows), "\nмузыка", Counter(r["track"] for r in rows))
        return
    if a.batch:
        raise SystemExit(batch(a.jobs, a.reverse, a.claims))
    if a.round2:
        WIN_H, CROP = RATIOS["1x1"]
        out = ROOT / "output" / "_work" / f"1647_matryoshka_{PROMO}_round2"
        out.mkdir(parents=True, exist_ok=True)
        import json
        from concurrent.futures import ThreadPoolExecutor
        tags = {"dare": "R1_dare_then_busted", "look2": "R2_look_science", "arrest2": "R3_arrest_science",
                "cirk2": "R4_cirk_science", "cops2": "R5_cops_science"}
        if a.only:
            tags = {"stolen": "R6_stolen_car"} if a.only == "stolen" else {k: v for k, v in tags.items() if k in a.only}

        def one_s(name):
            dest = out / f"1647_matryoshka_{PROMO}_{tags[name]}.mp4"
            plan, cv, cuts = render_story(name, dest, out / f"_l_{name}")
            dest.with_suffix(".plan.json").write_text(json.dumps(dict(plan=plan, cv=cv, cuts=cuts, meme=True)),
                                                      encoding="utf-8")
            return dest, cv

        with ThreadPoolExecutor(4) as ex:
            res = list(ex.map(one_s, list(tags)))
        for r, cv in res:
            print(r.name, "удар на", round(cv, 2))
        qa_sheet([r for r, _ in res], out / "_qa_safe_zones.jpg")
        return
    if a.round1:
        WIN_H, CROP = RATIOS["1x1"]
        out = ROOT / "output" / "_work" / f"1647_matryoshka_{PROMO}_round1"
        out.mkdir(parents=True, exist_ok=True)
        import json
        from concurrent.futures import ThreadPoolExecutor
        jobs = [("H1_medic_crash_reaction", "medic", {}), ("H2_cops_run", "run", {}),
                ("H3_look_cold_open", "look", {"cold": 2.5}), ("H4_arrest_clean", "arrest", {"meme": False, "with_music": False})]

        def one_r(it):
            tag, name, kw = it
            dest = out / f"1647_matryoshka_{PROMO}_{tag}.mp4"
            plan, cv, cuts = render_voice2(name, dest, out / f"_l_{tag}", **kw)
            dest.with_suffix(".plan.json").write_text(json.dumps(dict(plan=plan, cv=cv, cuts=cuts, meme=kw.get("meme", True))),
                                                      encoding="utf-8")
            return dest, cv

        with ThreadPoolExecutor(4) as ex:
            res = list(ex.map(one_r, jobs))
        for r, cv in res:
            print(r.name, "удар на", round(cv, 2))
        qa_sheet([r for r, _ in res], out / "_qa_safe_zones.jpg")
        return
    if a.test4:
        WIN_H, CROP = RATIOS["1x1"]
        out = ROOT / "output" / "_work" / f"1647_matryoshka_{PROMO}_test4_voice"
        out.mkdir(parents=True, exist_ok=True)
        import json
        from concurrent.futures import ThreadPoolExecutor

        def one4(it):
            i, name = it
            dest = out / f"1647_matryoshka_{PROMO}_test4_{i}_{name}.mp4"
            plan, cv = render_voice(name, dest, out / f"_layers{i}")
            dest.with_suffix(".plan.json").write_text(json.dumps(plan), encoding="utf-8")
            return dest, cv

        with ThreadPoolExecutor(3) as ex:
            names = [n for n in VOICE if not a.only or n in a.only.split(",")]
            res = list(ex.map(one4, [(list(VOICE).index(n) + 1, n) for n in names]))
        for r, cv in res:
            print(r.name, "удар на", round(cv, 2))
        qa_sheet([r for r, _ in res], out / "_qa_safe_zones.jpg")
        return
    if a.test3:
        WIN_H, CROP = RATIOS["1x1"]
        out = ROOT / "output" / "_work" / f"1647_matryoshka_{PROMO}_test3_meme"
        out.mkdir(parents=True, exist_ok=True)
        import json
        from concurrent.futures import ThreadPoolExecutor
        jobs = [(tc, key, track, mode) for tc, key, track in MEME for mode in ("wait", "replay")]

        def one3(it):
            i, (tc, key, track, mode) = it
            mus = MUSIC / track
            dest = out / f"1647_matryoshka_{PROMO}_test3_{i}_{key}_{mode}.mp4"
            plan = render_meme(tc, key, mode, dest, out / f"_layers{i}", mus, music_ss(mus))
            dest.with_suffix(".plan.json").write_text(json.dumps(plan), encoding="utf-8")
            return dest

        with ThreadPoolExecutor(3) as ex:
            res = list(ex.map(one3, enumerate(jobs, 1)))
        for r in res:
            print(r.name)
        qa_sheet(res, out / "_qa_safe_zones.jpg")
        return
    if a.test2:
        WIN_H, CROP = RATIOS["1x1"]
        out = ROOT / "output" / "_work" / f"1647_matryoshka_{PROMO}_test2_music"
        out.mkdir(parents=True, exist_ok=True)
        from concurrent.futures import ThreadPoolExecutor

        def one(it):
            i, (t0, key, track) = it
            mus = MUSIC / track
            ss = music_ss(mus)
            dest = out / f"1647_matryoshka_{PROMO}_test2_{i}_{key}_{track.split('_')[0]}.mp4"
            render(t0, key, "plate", dest, out / f"_layers{i}", crop=CROP, src=SRC1, music=mus, m_ss=ss)
            bf = G.bad_frames(dest)
            return dest, ss, bf

        with ThreadPoolExecutor(3) as ex:
            res = list(ex.map(one, enumerate(TEST2, 1)))
        for dest, ss, bf in res:
            print(dest.name, "музыка с", ss, "с; плохих кадров:", len(bf), bf[:8])
        qa_sheet([r[0] for r in res], out / "_qa_safe_zones.jpg")
        return
    if a.test:
        out = ROOT / "output" / "_work" / f"1647_matryoshka_{PROMO}_test{sfx}"
        out.mkdir(parents=True, exist_ok=True)
        files = []
        for i, (t0, key, style) in enumerate(TEST, 1):
            dest = out / f"1647_matryoshka_{PROMO}_test{sfx}_{i}_{style}.mp4"
            render(t0, key, style, dest, out / "_layers", crop=CROP)
            bf = G.bad_frames(dest)
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                        str(dest)], capture_output=True, text=True).stdout)
            print(dest.name, f"{dur:.3f} с", "плохих кадров:", len(bf), bf[:10])
            files.append(dest)
        qa_sheet(files, out / "_qa_safe_zones.jpg")


if __name__ == "__main__":
    main()
