#!/usr/bin/env python3
"""1693 Vibe City · Cars & Drift (pt-BR) — 12 с 9:16, 200 TT + 200 YT (ночь 22→23.11).

ТЗ клиента: моменты, где герой едет на машине / возится с машиной (езда, дрифт, аварии, полёты, тюнинг — «трешовые»),
с первой секунды сверху одна плашка (тексты клиента pt-BR дословно, по кругу), фоном забавная музыка (обе версии),
на 7–8-й секунде короткая перебивка «VRAUUU · Código na descrição 👇», потом та же сцена дальше. Ровно 12 с.

Примеры клиента (downloads/night_1122/1693_examples/ex): кадр 9:16 во весь экран вокруг машины, подпись — белый текст
с обводкой на ~30 % высоты, промо — жёлто-оранжевая плашка «VRAUUU» с чёрным текстом поверх отдельного кадра машины.

Ролик (360 кадров, 30 к/с) = 2–4 куска с машинами из банка моментов (output/_work/1693/moments.json, отбор — индекс
кадров + глазами) + перебивка 0,8 с (другой кадр машины + выпрыгивающая плашка VRAUUU, whoosh + pop) на ~7,1 с,
после неё прерванный кусок идёт дальше с того же кадра. Подпись — в двух стилях (как у клиента / белая плашка).
Рецепт видеокарты (CLAUDE.md): заготовки кусков 30 к/с (полоса по x, GOP 15) → cuvid -crop -resize прямо в 1080×1920 →
кадры в памяти → concat → слои обычным overlay → NVENC. Проверка каждого ролика — одна распаковка: bad_frames +
покадровая сверка полосы BAND с планом + отпечатки → попарная приёмка (≤ 2 общих кадров, 40 бит, в обе стороны) с
принятыми и с прошлыми Vibe City (output/_work/vibecity/acc). Две машины: заявки Claims, банк acc/*.npy под замком.

  python build_1693_vibecity.py --index                 # индекс исходников (кадры 2 к/с, движение, звук)
  python build_1693_vibecity.py --prep                  # заготовки кусков из moments.json
  python build_1693_vibecity.py --test 6                # → output/_work/1693/test (+ QA-лист)
  python build_1693_vibecity.py --tt 200 --yt 200 --jobs 6
  python farm_jobs.py run --hosts ttshop --copies 3 build_1693_vibecity.py --tt 200 --yt 200 --jobs 1
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ID = "1693"
W, H, FPS, SR = 1080, 1920, 30, 48000
NF = 360                                                   # ровно 12 с
PROMO_N = 24                                               # перебивка 0,8 с
SRC = ROOT / "downloads" / "night_1122" / "1693_src"
OLD_SRC = ROOT / "downloads" / "vibecity" / "src"
WORK = ROOT / "output" / "_work" / "1693"
PROXY = ROOT / "downloads" / "night_1122" / "1693_proxy"
MOMENTS = WORK / "moments.json"
PX_INDEX = WORK / "proxy.json"
FONTS = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf"
FONT_BLACK = FONTS / "TikTokSans12pt-Black.ttf"
FONT_XB = FONTS / "TikTokSans12pt-ExtraBold.ttf"
FONT_B = FONTS / "TikTokSans12pt-Bold.ttf"
EMOJI = ROOT / "assets" / "emoji_apple_64"
SFX = ROOT / "downloads" / "drops_beats" / "sfx"
MUSIC = [ROOT / "downloads" / "matryoshka" / "music_funny" / f for f in
         ("bouncy_578469.mp3", "comedy_625697.mp3", "humor_634990.mp3", "quirky_616896.mp3", "turnitup_195069.mp3",
          "dustytrail_315882.mp3")] + \
        [ROOT / "downloads" / "yt_music_fix_1119" / "noCID" / f for f in
         ("funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3")]
BAND = (1200, 1528)                                         # полоса сверки: ниже подписи и плашки VRAUUU, выше низа
BH4 = (BAND[1] - BAND[0]) // 4

# Тексты клиента — дословно (переносы по смыслу; у 4 и 12 перенос клиента). cat — какие моменты подходят по смыслу.
# 21:35 (замечание: «текст мелковат, ≈ 54–64 px, 1–2 строки; больше треша»): строки короче → кегль крупнее;
# категории: первый кусок — по смыслу текста, дальше в основном аварии/хаос/занос, спокойная езда — связка ≤ 2 с.
TEXTS = [
    (["a cidade é sua", "pista de corrida"], ("drift", "chaos", "crash")),
    (["eu depois de gastar", "meu último centavo", "no carro"], ("show", "tune", "crash")),
    (["isso sim", "é estilo"], ("drift", "show", "chaos")),
    (["não é só um carro", "é um estilo de vida"], ("show", "drift", "tune")),
    (["freio é opcional", "KKK"], ("crash", "chaos", "drift")),
    (["meu tipo", "de terapia"], ("drift", "chaos", "crash")),
    (["rebaixado", "ou original?"], ("show", "tune", "drift")),
    (["POV você esqueceu", "que existe freio 💀"], ("crash", "chaos", "drift")),
    (["quando o nitro vira", "seu melhor amigo"], ("drift", "chaos", "crash")),
    (["respeita", "essa nave 😮‍💨"], ("show", "drift", "tune")),
    (["o que meu mecânico vê", "depois de dizer que preciso", "trocar os freios e gastar", "mais uma fortuna"],
     ("crash", "chaos", "show")),
    (["🗣️Onde você aprendeu", "a dirigir??😳", "Eu:"], ("crash", "chaos", "drift")),
    (["minha terapia"], ("drift", "chaos", "crash")),
    (["todo mundo conhece", "aquele motorista"], ("crash", "chaos", "drift")),
    (["aquele amigo", "dirigindo"], ("crash", "chaos", "drift")),
    (["aquele amigo"], ("crash", "chaos", "drift")),
    (["🗣️ “Vou dar uma volta", "de carro pra espairecer”"], ("crash", "chaos", "drift")),
]


# ---------------- текст с эмодзи Apple ----------------
_EMO_RE = re.compile(r"(\U0001F5E3️?|\U0001F62E‍\U0001F4A8|[\U0001F300-\U0001FAFF☀-➿]️?)")


def font(px: int, path: Path = FONT_XB) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), px)


def runs(s: str) -> list[tuple[bool, str]]:
    out, i = [], 0
    for m in _EMO_RE.finditer(s):
        if m.start() > i:
            out.append((False, s[i:m.start()]))
        out.append((True, m.group(0)))
        i = m.end()
    if i < len(s):
        out.append((False, s[i:]))
    return out


def emoji_img(e: str, px: int) -> Image.Image:
    cps = [f"{ord(c):x}" for c in e]
    for name in ("-".join(cps), "-".join(c for c in cps if c != "fe0f"), "-".join(cps + ["fe0f"])):
        p = EMOJI / f"{name}.png"
        if p.exists():
            return Image.open(p).convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)
    raise FileNotFoundError(f"нет эмодзи {cps}")


def line_w(f: ImageFont.FreeTypeFont, s: str) -> float:
    px = f.size
    return sum(px * 1.12 if e else f.getlength(t) for e, t in runs(s))


def draw_line(img: Image.Image, cx: float, base: float, s: str, f: ImageFont.FreeTypeFont, fill, stroke: int = 0,
              stroke_fill=(0, 0, 0, 255)) -> None:
    """Строка по центру cx, база base; эмодзи — картинки Apple в размер кегля."""
    d = ImageDraw.Draw(img)
    px = f.size
    x = cx - line_w(f, s) / 2
    cap = f.getbbox("H")[1]
    for e, t in runs(s):
        if e:
            em = emoji_img(t, round(px * 1.02))
            img.alpha_composite(em, (round(x + px * 0.05), round(base - px * 0.86)))
            x += px * 1.12
        else:
            d.text((x, base), t, font=f, anchor="ls", fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
            x += f.getlength(t)
    del cap


def caption_layer(lines: list[str], style: str, top: int, px: int) -> tuple[Image.Image, tuple]:
    """Подпись сверху 1080×1920 RGBA → (слой, рамка). style: «clean» — белый текст с тёмной обводкой и мягкой тенью
    (как в примерах клиента); «plate» — чёрный текст на белой плашке (одобренная плашка 1647)."""
    max_w = 780 if style == "clean" else 724
    fp = FONT_XB if style == "clean" else FONT_BLACK
    while px > 44 and max(line_w(font(px, fp), ln) for ln in lines) > max_w:
        px -= 2
    f = font(px, fp)
    asc, desc = f.getmetrics()
    adv = round(px * 1.18)
    tw = max(line_w(f, ln) for ln in lines)
    th = adv * (len(lines) - 1) + asc + desc
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if style == "clean":
        st = max(3, round(px * 0.075))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for i, ln in enumerate(lines):
            draw_line(sh, W / 2 + 3, top + i * adv + asc + 5, ln, f, (0, 0, 0, 170), st, (0, 0, 0, 170))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(7)))
        for i, ln in enumerate(lines):
            draw_line(img, W / 2, top + i * adv + asc, ln, f, (255, 255, 255, 255), st, (12, 12, 12, 255))
        box = (round((W - tw) / 2 - st), top - st, round((W + tw) / 2 + st), top + th + st)
    else:
        padx, pady = 34, 22
        box = (round((W - tw) / 2 - padx), top, round((W + tw) / 2 + padx), top + th + 2 * pady)
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + 8, box[2], box[3] + 8), radius=26, fill=(0, 0, 0, 90))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(10)))
        ImageDraw.Draw(img).rounded_rectangle(box, radius=26, fill=(255, 255, 255, 250))
        for i, ln in enumerate(lines):
            draw_line(img, W / 2, top + pady + i * adv + asc, ln, f, (18, 18, 18, 255))
    return img, box


def top_shade(img: Image.Image, y1: int, a0: float) -> Image.Image:
    """Мягкое затемнение сверху под подписью (чат и уведомления игры под текстом — каша): a0 → 0 к y1."""
    a = np.zeros((H, 1), np.float32)
    a[:y1, 0] = np.linspace(a0, 0.0, y1) ** 1.3
    sh = Image.fromarray(np.dstack([np.zeros((H, W, 3), np.uint8), (np.repeat(a, W, 1) * 255).astype(np.uint8)]), "RGBA")
    return Image.alpha_composite(sh, img)


def promo_plate(scale: float = 1.0) -> Image.Image:
    """Плашка VRAUUU в дизайне клиента: жёлто-оранжевый градиент со свечением, чёрное «VRAUUU»; ниже белым с обводкой
    «Código na descrição 👇» (ТЗ дословно)."""
    pw, ph, m = 700, 190, 40
    tot_h = ph + 120
    img = Image.new("RGBA", (pw + 2 * m, tot_h + 2 * m), (0, 0, 0, 0))
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle((m - 6, m - 6, m + pw + 6, m + ph + 6), radius=40, fill=(255, 170, 0, 170))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(16)))
    g = np.linspace(0, 1, ph, dtype=np.float32)[:, None]
    col = (np.array([255, 222, 40], np.float32) * (1 - g) + np.array([255, 150, 0], np.float32) * g)[:, None, :].repeat(pw, 1)
    plate = Image.fromarray(np.dstack([col, np.full(col.shape[:2], 255, np.float32)]).astype(np.uint8), "RGBA")
    mk = Image.new("L", plate.size, 0)
    ImageDraw.Draw(mk).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=34, fill=255)
    img.paste(plate, (m, m), mk)
    d = ImageDraw.Draw(img)
    f = font(150, FONT_BLACK)
    while f.getlength("VRAUUU") > pw - 70:
        f = font(f.size - 4, FONT_BLACK)
    cx = img.width / 2
    d.text((cx, m + ph / 2), "VRAUUU", font=f, anchor="mm", fill=(16, 16, 16, 255))
    f2 = font(54, FONT_XB)
    s = "Código na descrição 👇"
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw_line(sh, cx + 2, m + ph + 86, s, f2, (0, 0, 0, 190), 5, (0, 0, 0, 190))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(5)))
    draw_line(img, cx, m + ph + 82, s, f2, (255, 255, 255, 255), 5, (15, 15, 15, 255))
    if scale != 1.0:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.LANCZOS)
    return img


PROMO_CY = 910                                              # центр плашки VRAUUU по высоте


def promo_frames(dest: Path, scale: float = 1.0, rot: float = 0.0, cy: int = PROMO_CY) -> tuple[int, int]:
    """Кадры выпрыгивания (0.55 → 1.1 → 1.0, в конце 1.0 → 0.88 с прозрачностью), PROMO_N штук → (x, y) слоя."""
    if (dest / "ok").exists():
        x, y = (int(v) for v in (dest / "ok").read_text(encoding="utf-8").split())
        return x, y
    base = promo_plate(scale)
    if rot:
        base = base.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True)
    big = (round(base.width * 1.12) // 2 * 2, round(base.height * 1.12) // 2 * 2)
    pop = [0.55, 0.8, 1.0, 1.1, 1.06, 1.0]
    tmp = dest.with_name(dest.name + f".tmp{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    for i in range(PROMO_N):
        k, a = 1.0, 1.0
        if i < len(pop):
            k = pop[i]
        elif i >= PROMO_N - 3:
            j = i - (PROMO_N - 3) + 1
            k, a = 1.0 - 0.04 * j, 1.0 - 0.28 * j
        fr = Image.new("RGBA", big, (0, 0, 0, 0))
        im = base.resize((max(2, round(base.width * k)), max(2, round(base.height * k))), Image.Resampling.BILINEAR)
        if a < 1:
            im.putalpha(im.getchannel("A").point(lambda v: round(v * a)))
        fr.alpha_composite(im, ((big[0] - im.width) // 2, (big[1] - im.height) // 2))
        fr.save(tmp / f"p_{i:03d}.png", compress_level=1)
    x, y = (W - big[0]) // 2, (cy - big[1] // 2) // 2 * 2
    pw = 700 * scale * max(pop)                              # сама плашка на пике выпрыгивания (свечение — за краем)
    bb = (round(W / 2 - pw / 2), y + round(big[1] * 0.06), round(W / 2 + pw / 2), y + big[1] - round(big[1] * 0.06))
    assert not check_box(W, H, bb), check_box(W, H, bb)
    assert y + big[1] < BAND[0], ("плашка заходит в полосу сверки", y + big[1])
    (tmp / "ok").write_text(f"{x} {y}", encoding="utf-8")
    try:
        os.replace(tmp, dest)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
    return x, y


# ---------------- распаковщики видеокарты: не больше DEC_MAX одновременно на сборщик (COMMON_RULES п.17) ----------------
DEC_MAX = int(os.environ.get("DEC_MAX", "4"))            # п.18: ≤ 4 распаковок на сборщик


class dec_slots:
    """Межпроцессный счётчик распаковок cuvid этого сборщика (файлы-замки): берёт k мест сразу или ждёт.
    На ноутбуке/Intel (распаковка процессором) — ничего не ограничивает."""

    def __init__(self, k: int):
        self.k, self.fh = min(k, DEC_MAX), []

    def __enter__(self):
        if G.HW_MODE != "nvidia" or self.k <= 0:
            return self
        import msvcrt
        from core.farm_node import local_dir
        d = local_dir(WORK / "_dec_slots")
        d.mkdir(parents=True, exist_ok=True)
        while True:
            got = []
            for i in range(DEC_MAX):
                f = open(d / f"s{i}.lock", "a+")
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    got.append(f)
                except OSError:
                    f.close()
                if len(got) == self.k:
                    self.fh = got
                    return self
            for f in got:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                finally:
                    f.close()
            time.sleep(0.15 + random.random() * 0.3)

    def __exit__(self, *a):
        import msvcrt
        for f in self.fh:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            f.close()
        self.fh = []
        return False


# ---------------- индекс исходников и банк моментов ----------------
CAR_FILES = ["Vibe City_car_1.mp4", "Vibe City_car_3.mp4", "Vibe City_randome_1.mp4", "Vibe City_driving_test.mp4",
             "Vibe City_car_2+oil_well.mp4", "Vibe City_1st_car_tuning.mp4", "Vibe City_police_car_chase.mp4",
             "Vibe City_1st_car_roadrage.mp4", "Vibe City_driving_test_carcrash.mp4",
             "Vibe City_new_car_customisation_ride.mp4", "Vibe City_clothes_change_car_shopping.mp4",
             "Vibe City_gang_1st_mission.mp4", "Vibe City_ride_along_shootout.mp4",
             "Vibe City_house_robbery_gone_wrong.mp4"]
IX_W, IX_H, IX_FPS = 320, 148, 2
SW, SH = 2556, 1180


def index_one(name: str) -> str:
    """Кадры 2 к/с 320×148 RGB + звук 8 кГц моно — для поиска моментов (один раз)."""
    d = WORK / "index"
    d.mkdir(parents=True, exist_ok=True)
    stem = Path(name).stem.replace(" ", "_")
    rgb, aud = d / f"{stem}.rgb", d / f"{stem}.a8k"
    if rgb.exists() and aud.exists():
        return stem
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(SRC / name, resize=(IX_W, IX_H)),
                            "-vf", f"fps={IX_FPS}", "-f", "rawvideo", "-pix_fmt", "rgb24", str(rgb) + ".tmp",
                            "-map", "0:a", "-ac", "1", "-ar", "8000", "-f", "f32le", str(aud) + ".tmp"],
                           capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])
    os.replace(str(rgb) + ".tmp", rgb)
    os.replace(str(aud) + ".tmp", aud)
    return stem


def index_all() -> None:
    from concurrent.futures import ThreadPoolExecutor
    names = [n for n in CAR_FILES if (SRC / n).exists()]
    with ThreadPoolExecutor(3) as ex:
        for s in ex.map(index_one, names):
            n = (WORK / "index" / f"{s}.rgb").stat().st_size // (IX_W * IX_H * 3)
            print(f"  индекс {s}: {n} кадров ({n / IX_FPS / 60:.1f} мин)", flush=True)


def moments() -> list[dict]:
    """Банк моментов (отбор глазами по листам индекса): id, src, t0, t1 (окно в исходнике, с), x (центр машины, доля
    ширины), cat (speed/drift/crash/air/chaos/show/tune), hot (самый «трешовый» миг, с), promo (годится фоном перебивки)."""
    return json.loads(MOMENTS.read_text(encoding="utf-8"))


ZMIN, ZMAX = 1.0, 1.32                                      # зум окна 9:16 (1.0 = вся высота кадра игры)
XJ = 0.035                                                  # сдвиг центра по x (доля ширины) — у ролика свой


def crop_w(z: float) -> tuple[int, int]:
    return G._even(SH * 9 / 16 / z), G._even(SH / z)


def prep_proxies() -> None:
    """Заготовка на каждый момент: 30 к/с, полоса по x под все окна (зум ≥ ZMIN, сдвиг ±XJ), GOP 15, звук aac."""
    PROXY.mkdir(parents=True, exist_ok=True)
    ms = moments()
    cw_max = crop_w(ZMIN)[0]
    old = json.loads(PX_INDEX.read_text(encoding="utf-8")) if PX_INDEX.exists() else {}

    def one(m):
        t0 = max(0.0, m["t0"] - 0.3)
        dur = m["t1"] + 0.6 - t0
        x0 = int(max(0, SW * (m["x"] - XJ - 0.006) - cw_max / 2)) // 2 * 2
        x1 = min(SW, int(SW * (m["x"] + XJ + 0.006) + cw_max / 2 + 2))
        w_ = (x1 - x0) // 2 * 2
        name = f"{m['id']}.mp4"
        e = dict(file=name, t0=round(t0, 3), x0=x0, w=w_, dur=round(dur, 3), src=m["src"])
        if old.get(m["id"]) == e and (PROXY / name).exists():
            return m["id"], e
        from core.gpu_slots import gpu_slot
        with gpu_slot():
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-hwaccel", "cuda",
                                "-i", str(SRC / m["src"]), "-vf", f"fps={FPS},crop={w_}:{SH}:{x0}:0",
                                "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "15", "-g", "15", "-bf", "0",
                                "-c:a", "aac", "-b:a", "256k", "-ar", str(SR), "-ac", "2", "-map_metadata", "-1",
                                str(PROXY / name)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr[-800:])
        return m["id"], e
    from concurrent.futures import ThreadPoolExecutor
    idx = {}
    with ThreadPoolExecutor(3) as ex:
        for k, e in ex.map(one, ms):
            idx[k] = e
    PX_INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"заготовок {len(idx)} → {PROXY}", flush=True)


_PXI: dict = {}
_MS: dict = {}


def pxi() -> dict:
    if not _PXI:
        _PXI.update(json.loads(PX_INDEX.read_text(encoding="utf-8")))
    return _PXI


def mom() -> dict:
    if not _MS:
        _MS.update({m["id"]: m for m in moments()})
    return _MS


# ---------------- план ролика ----------------
def window(mid: str, z: float, xc: float, yf: float) -> tuple[int, int, int, int]:
    """Окно 9:16 в координатах заготовки: зум z, центр xc (доля ширины исходника), yf — место по высоте (0..1 запаса)."""
    e = pxi()[mid]
    cw, ch = crop_w(z)
    x = SW * xc - cw / 2 - e["x0"]
    x = G._even(min(e["w"] - cw, max(0, x)))
    y = G._even((SH - ch) * yf)
    return x, y, cw, ch


def _clash(usage: dict, mid: str, a: float, b: float) -> list:
    """Принятые куски того же момента, пересекающиеся по времени с [a, b): [(доля пересечения, x, z, y)]."""
    out = []
    for u in usage.get(mid, ()):
        ov = min(b, u[1]) - max(a, u[0])
        if ov > 0:
            out.append((ov / (b - a), u[2], u[3], u[4] if len(u) > 4 else 0.5))
    return out


def _pick_place(rng: random.Random, usage: dict, mid: str, a: float, b: float, x0: float, z_lo: float, z_hi: float,
                yb: float) -> tuple[float, float, float, float]:
    """Место окна (x, z, y) подальше от уже принятых кусков на тех же кадрах: сдвиг x на 0,02 ширины уже даёт
    > 100 бит отпечатка из 256, зум ±0,05 — < 45 (замер 22.11). → (x, z, y, штраф)."""
    cl = _clash(usage, mid, a, b)
    best = None
    for _ in range(14):
        xc = x0 + rng.uniform(-XJ, XJ)
        z = rng.uniform(z_lo, z_hi)
        yf = min(1.0, max(0.0, yb + rng.uniform(-0.25, 0.25)))
        pen = 0.0
        for fr, ux, uz, uy in cl:                            # «близкое» окно = мало отличий по x, z и y сразу
            d = abs(xc - ux) / 0.016 + abs(z - uz) / 0.12 + abs(yf - uy) / 0.35
            pen += fr * max(0.0, 1.5 - d)
        if best is None or pen < best[3]:
            best = (xc, z, yf, pen)
        if pen == 0:
            break
    return best


def plan(rng: random.Random, ti: int, usage: dict | None = None) -> dict:
    """Ролик: подпись (текст ti), 2–4 куска моментов подходящих категорий, перебивка VRAUUU на 7,0–7,2 с, музыка.
    usage — принятые куски (момент → [(от, до, x, z, y)] во времени заготовки): берём меньше занятые моменты и
    места, окно ставим подальше от принятых на тех же кадрах (иначе отпечатки совпадают — брак «похож»)."""
    usage = usage or {}
    ms = {k: m for k, m in mom().items() if k in pxi()}       # только моменты с готовой заготовкой
    lines, cats = TEXTS[ti]
    # 21:40: роли кусков. trash — авария/хаос/занос вокруг «горячей» секунды (2,5–4 с); show — машина/тюнинг (2–3 с);
    # link — спокойная езда, не больше одной связки ≤ 2 с. Первый кусок — категория текста (cats[0]).
    LEN = {"trash": (75, 120), "show": (60, 90), "link": (36, 60)}
    TRASH = ("crash", "chaos", "drift")
    show_text = cats[0] in ("show", "tune")
    roles, left = [], NF - PROMO_N
    while left > 0:
        if not roles:
            r = "show" if show_text else "trash"
        elif "link" not in roles and rng.random() < 0.4 and len(roles) < 3:
            r = "link"
        elif show_text and roles.count("show") < 2 and rng.random() < 0.3:
            r = "show"
        else:
            r = "trash"
        lo_, hi_ = LEN[r]
        n = rng.randint(lo_, hi_)
        if left - n < 60:                                    # хвост короче 2 с — отдать этому куску
            n = left if left <= hi_ + 50 else left - 75
        n = min(n, left)
        roles.append(r)
        left -= n
        roles[-1] = (r, n)
        roles = [x if isinstance(x, tuple) else x for x in roles]
    roles = [x for x in roles]
    if roles[-1][0] == "link":                               # кончаем действием, а не спокойной ездой
        roles[-1] = ("trash", roles[-1][1])
    zb = rng.uniform(ZMIN + 0.02, ZMAX - 0.1)
    yb = rng.uniform(0.25, 0.75)

    def wt(m_):
        ln = m_["t1"] - m_["t0"]
        used_s = sum(u[1] - u[0] for u in usage.get(m_["id"], ()))
        k_ = {"crash": 1.3, "chaos": 1.15, "drift": 1.0}.get(m_["cat"], 1.0)
        return k_ * m_.get("w", 1.0) * ln ** 0.5 / (1.0 + 1.5 * used_s / ln)

    def pool_of(role: str, j: int) -> list:
        if role == "link":
            return [m for m in ms.values() if m["cat"] == "speed"]
        if role == "show":
            c = (cats[0],) if j == 0 and cats[0] in ("show", "tune") else ("show", "tune")
            return [m for m in ms.values() if m["cat"] in c and m.get("hots")]
        c = (cats[0],) if j == 0 and cats[0] in TRASH else TRASH
        return [m for m in ms.values() if m["cat"] in c and m.get("hots")]
    used, pcs = set(), []
    for j, (role, n) in enumerate(roles):
        pool = [m for m in pool_of(role, j) if m["id"] not in used and (m["t1"] - m["t0"]) * FPS >= n + 4
                and not (j == 0 and m.get("nohook"))]
        if not pool:
            pool = [m for m in pool_of("trash", 1) if m["id"] not in used and (m["t1"] - m["t0"]) * FPS >= n + 4]
        m = rng.choices(pool, weights=[wt(m_) for m_ in pool])[0]
        used.add(m["id"])
        e = pxi()[m["id"]]
        span = max(0.0, (m["t1"] - m["t0"]) - (n + 2) / FPS)
        z_lo = min(ZMAX, max(ZMIN, zb - 0.1))
        z_hi = min(ZMAX, max(ZMIN, zb + 0.1))
        if m.get("z"):                                       # дальняя камера (шоссе) — машину крупнее
            z_lo, z_hi = max(z_lo, m["z"] - 0.03), min(1.48, max(z_hi, m["z"] + 0.15))
        best = None
        for _ in range(8):                                   # начало: «горячая» секунда на 20–60 % куска, меньше пересечений
            if m.get("hots"):
                h = rng.choice(m["hots"])
                st = h - (n / FPS) * rng.uniform(0.2, 0.6)
                st = min(m["t0"] + span, max(m["t0"], st))
            else:
                st = m["t0"] + rng.uniform(0, span)
            a = st - e["t0"]
            cand = _pick_place(rng, usage, m["id"], a, a + n / FPS, m["x"], z_lo, z_hi, yb)
            if best is None or cand[3] < best[1][3]:
                best = (st, cand)
            if cand[3] == 0:
                break
        st, (xc, z, yf, _pen) = best
        pcs.append(dict(mid=m["id"], t=round(st - e["t0"], 3), n=n, win=window(m["id"], z, xc, yf), z=round(z, 3),
                        xc=round(xc, 4), yf=round(yf, 3), role=role))
    pf = rng.randint(210, 216)                               # перебивка: 7,0–7,2 с … 7,8–8,0 с
    promo_pool = [m for m in ms.values() if m.get("promo") and m["id"] not in used]
    promo_pool = promo_pool or [m for m in ms.values() if m["id"] not in used] or list(ms.values())
    pm = rng.choices(promo_pool, weights=[wt(m_) for m_ in promo_pool])[0]
    e = pxi()[pm["id"]]
    best = None
    for _ in range(6):
        pst = pm["t0"] + rng.uniform(0, max(0.0, pm["t1"] - pm["t0"] - 1.0))
        a = pst - e["t0"]
        cand = _pick_place(rng, usage, pm["id"], a, a + PROMO_N / FPS, pm["x"], 1.05, 1.32, 0.5)
        if best is None or cand[3] < best[1][3]:
            best = (pst, cand)
        if cand[3] == 0:
            break
    pst, (pxc, pz, pyf, _pen) = best
    promo = dict(mid=pm["id"], t=round(pst - e["t0"], 3), n=PROMO_N, win=window(pm["id"], pz, pxc, pyf),
                 z=round(pz, 3), xc=round(pxc, 4), yf=round(pyf, 3))
    style = "clean" if rng.random() < 0.5 else "plate"
    shade = rng.choice([0.5, 0.56, 0.62, 0.68]) if style == "clean" else rng.choice([0.0, 0.2, 0.3, 0.4])
    return dict(ti=ti, pcs=pcs, promo=promo, pf=pf, style=style, shade=shade,
                pscale=rng.choice([0.92, 0.96, 1.0]), pcy=rng.choice([880, 910, 940]),
                top=(rng.choice([232, 258, 284, 310, 336]) if len(lines) <= 2 else rng.choice([222, 240, 258])),
                px=(rng.choice([92, 98, 104]) if style == "clean" else rng.choice([82, 88, 94])),
                music=str(rng.choice(MUSIC)), m_frac=round(rng.random(), 4),
                sfx=rng.choice(["swing_487667.mp3", "simple_382724.mp3", "effect_382717.mp3"]),
                game_db=round(rng.uniform(-21.0, -18.5), 2), mus_db=round(rng.uniform(-19.5, -17.5), 2))


def timeline(pp: dict) -> list[tuple]:
    """Кадры ролика по порядку: [(«scene»|«promo», индекс куска, кадр куска)]; перебивка режет кусок на pf."""
    out, f = [], 0
    for j, p in enumerate(pp["pcs"]):
        for i in range(p["n"]):
            if f == pp["pf"]:
                out += [("promo", -1, q) for q in range(PROMO_N)]
            out.append(("scene", j, i))
            f += 1
    return out


# ---------------- звук ----------------
_ACACHE: dict = {}


def load_audio(path: Path, t0: float = 0.0, dur: float | None = None) -> np.ndarray:
    a = _ACACHE.get(str(path))
    if a is None:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le",
                              "-"], capture_output=True).stdout
        a = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
        if len(_ACACHE) > 40:
            _ACACHE.pop(next(iter(_ACACHE)))
        _ACACHE[str(path)] = a
    i0 = max(0, int(round(t0 * SR)))
    i1 = len(a) if dur is None else i0 + int(round(dur * SR))
    out = a[i0:i1].copy()
    if dur is not None and len(out) < int(round(dur * SR)):
        out = np.concatenate([out, np.zeros((int(round(dur * SR)) - len(out), 2), np.float32)])
    return out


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


_MLIVE: dict = {}


def music_live(track: str) -> tuple[float, float]:
    """Где в треке «живая» часть (без тихого вступления и конца): (от, до) для начала 12-с куска."""
    r = _MLIVE.get(track)
    if r is None:
        a = load_audio(Path(track)).mean(1)
        hop = SR // 10
        n = len(a) // hop
        rms = np.sqrt((a[: n * hop].reshape(n, hop) ** 2).mean(1) + 1e-9)
        thr = np.percentile(rms, 60) * 0.5
        loud = np.nonzero(rms > thr)[0]
        lo, hi = loud[0] / 10 + 0.5, loud[-1] / 10 - 13.0
        r = (lo, max(lo, hi))
        _MLIVE[track] = r
    return r


def build_audio(pp: dict, dest: Path) -> None:
    """Звук игры по кускам (мотор, удары; тишина на перебивке) + смешная музыка фоном + whoosh/pop на VRAUUU."""
    n_total = NF * SR // FPS
    game = []
    tl_promo = pp["pf"] * SR // FPS
    for p in pp["pcs"]:
        e = pxi()[p["mid"]]
        g = load_audio(PROXY / e["file"], p["t"], p["n"] / FPS)[: round(p["n"] / FPS * SR)]
        fd = min(240, len(g) // 4)
        g[:fd] *= np.linspace(0, 1, fd, dtype=np.float32)[:, None]
        g[-fd:] *= np.linspace(1, 0, fd, dtype=np.float32)[:, None]
        game.append(g)
    game = np.concatenate(game)
    pn = PROMO_N * SR // FPS
    game = np.concatenate([game[:tl_promo], np.zeros((pn, 2), np.float32), game[tl_promo:]])[:n_total]
    if len(game) < n_total:
        game = np.concatenate([game, np.zeros((n_total - len(game), 2), np.float32)])
    gl = loud_db(game)
    if gl > -60:
        game *= 10 ** (min(12.0, pp["game_db"] - gl) / 20)
    game = (0.5 * np.tanh(game / 0.5)).astype(np.float32)
    lo, hi = music_live(pp["music"])
    m_ss = lo + (hi - lo) * pp["m_frac"]
    mu = load_audio(Path(pp["music"]), m_ss, NF / FPS)
    mu *= 10 ** ((pp["mus_db"] - loud_db(mu)) / 20)
    fi, fo = int(0.08 * SR), int(0.5 * SR)
    mu[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    mu[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    mix = game + mu[:n_total]
    wh = load_audio(SFX / "whoosh" / pp["sfx"])[:SR]
    pop = load_audio(SFX / "pop" / "pop_402323.mp3")[: SR // 2]
    a0 = max(0, tl_promo - int(0.22 * SR))
    mix[a0:a0 + len(wh)] += wh[: max(0, n_total - a0)] * 0.55
    b0 = tl_promo + int(0.06 * SR)
    mix[b0:b0 + len(pop)] += pop[: max(0, n_total - b0)] * 0.6
    # громкость ~−14 и мягкий предел пиков — в numpy (loudnorm в ffmpeg ел ~6 с на ролик под нагрузкой)
    mix *= 10 ** ((-16.5 - loud_db(mix)) / 20)
    mix = (0.86 * np.tanh(mix / 0.86)).astype(np.float32)
    import wave
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- сборка ----------------
def layer_cache_dir() -> Path:
    from core.farm_node import local_dir
    d = local_dir(WORK / "layer_cache")
    d.mkdir(parents=True, exist_ok=True)
    return d


def caption_png(pp: dict) -> tuple[Path, int, int]:
    """Слой подписи — только непрозрачная часть, в кэше этой машины (один текст/стиль/место — один файл)."""
    import hashlib
    shade = pp.get("shade", 0.0)
    key = f"cap|v2|{pp['ti']}|{pp['style']}|{pp['top']}|{pp['px']}|{shade}"
    d = layer_cache_dir()
    h = hashlib.md5(key.encode("utf-8")).hexdigest()[:16]
    png, meta = d / f"{h}.png", d / f"{h}.json"
    if png.exists() and meta.exists():
        x0, y0 = json.loads(meta.read_text(encoding="utf-8"))
        return png, x0, y0
    im, box = caption_layer(TEXTS[pp["ti"]][0], pp["style"], pp["top"], pp["px"])
    bad = check_box(W, H, box)
    assert not bad, ("подпись вне зоны", pp["ti"], bad)
    if shade:
        im = top_shade(im, min(BAND[0] - 60, box[3] + 200), shade)
    bb = im.getbbox()
    assert bb[3] < BAND[0] - 40, ("подпись заходит в полосу сверки", bb)
    x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
    tag = f".{os.getpid()}_{random.randrange(10 ** 6)}"
    tp, tm = png.with_name(png.name + tag + ".png"), meta.with_name(meta.name + tag)
    im.crop((x0, y0, bb[2], bb[3])).save(tp, compress_level=1)
    tm.write_text(json.dumps([x0, y0]), encoding="utf-8")
    for a_, b_ in ((tm, meta), (tp, png)):
        try:
            os.replace(a_, b_)
        except OSError:
            a_.unlink(missing_ok=True)
    return png, x0, y0


def seg_input(p: dict, size: tuple[int, int], extra: int = 0) -> list:
    """Вход куска: заготовка 30 к/с с нужного кадра (−½ кадра: ровно на сетке), cuvid режет окно и масштабирует."""
    e = pxi()[p["mid"]]
    k0 = round(p["t"] * FPS) - extra
    ss = max(0.0, (k0 - 0.5) / FPS)
    return ["-ss", f"{ss:.4f}", "-t", f"{(p['n'] + extra) / FPS + 0.5:.4f}",
            *G.gpu_input(PROXY / e["file"], crop=p["win"], resize=size)]


def render(pp: dict, dest: Path, keep: Path) -> Path:
    """cuvid режет окно 9:16 и масштабирует до 1080×1920 → кадры в памяти → куски + перебивка (concat) → подпись и
    плашка VRAUUU обычным overlay → NVENC (CLAUDE.md, рецепт видеокарты)."""
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(pp, keep / "a.wav")
    cap, cx, cy = caption_png(pp)
    ps, pc = pp.get("pscale", 1.0), pp.get("pcy", PROMO_CY)
    pdir = layer_cache_dir() / f"promo_v1_{ps}_{pc}"
    px_, py_ = promo_frames(pdir, scale=ps, cy=pc)
    ins, fc = [], []
    pcs = pp["pcs"]
    n_gpu = 0

    def one_in(p: dict, idx: int, n: int, label: str) -> None:
        """Кусок: первые DEC_MAX — распаковщик видеокарты (cuvid crop/resize), остальные и перебивка — процессором
        (п.18: ≤ 4 распаковок на сборщик; перебивка — 24 кадра)."""
        nonlocal ins, n_gpu
        pre = ""
        if G.HW_MODE == "nvidia" and n_gpu < DEC_MAX and label != "pr":
            ins += seg_input(p, (W, H))
            n_gpu += 1
        else:
            e = pxi()[p["mid"]]
            x, y, cw, ch = (G._even(v) for v in p["win"])
            ins += ["-ss", f"{max(0.0, (round(p['t'] * FPS) - 0.5) / FPS):.4f}", "-t", f"{n / FPS + 0.5:.4f}",
                    "-i", str(PROXY / e["file"])]
            pre = f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=bicubic,"
        fc.append(f"[{idx}:v]{pre}setpts=PTS-STARTPTS,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop={n + 2},"
                  f"trim=end_frame={n},setpts=PTS-STARTPTS[{label}]")
    for i, p in enumerate(pcs):
        one_in(p, i, p["n"], f"s{i}")
    k = len(pcs)
    one_in(pp["promo"], k, PROMO_N, "pr")
    order, f = [], 0                                         # кусок, который режет перебивка, — на две части
    for i, p in enumerate(pcs):
        if f < pp["pf"] < f + p["n"]:
            a = pp["pf"] - f
            fc.append(f"[s{i}]split[s{i}a0][s{i}b0];[s{i}a0]trim=end_frame={a},setpts=PTS-STARTPTS[s{i}a];"
                      f"[s{i}b0]trim=start_frame={a},setpts=PTS-STARTPTS[s{i}b]")
            order += [f"[s{i}a]", "[pr]", f"[s{i}b]"]
        elif f == pp["pf"]:
            order += ["[pr]", f"[s{i}]"]
        else:
            order.append(f"[s{i}]")
        f += p["n"]
    fc.append("".join(order) + f"concat=n={len(order)}:v=1:a=0,setpts=N/{FPS}/TB,format=yuv420p[b0]")
    ins += ["-i", str(keep / "a.wav"), "-i", str(cap), "-framerate", str(FPS), "-i", str(pdir / "p_%03d.png")]
    fc.append(f"[{k + 2}:v]format=rgba[cap];[b0][cap]overlay={cx}:{cy}[v1]")
    fc.append(f"[{k + 3}:v]format=rgba,setpts=PTS-STARTPTS+{pp['pf']}/{FPS}/TB[pp];[v1][pp]overlay={px_}:{py_}:"
              f"eof_action=pass,format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{k + 1}:a", "-frames:v", str(NF), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-t", f"{NF / FPS:.3f}",
           *G.CLEAN, str(dest)]
    from core.gpu_slots import gpu_slot
    with dec_slots(n_gpu), gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    return dest


# ---------------- проверка: одна распаковка готового ----------------
B8W, B8H = W // 8, (BAND[1] - BAND[0]) // 8                 # полоса сверки в 1/8: 135×47


def decode_checks(path: Path, keep: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ОДНА распаковка: полоса BAND серым в 1/8 (сверка), RGB 54×96 (bad_frames), 17×16 (отпечатки по всему кадру)."""
    g, r, h = keep / "g.raw", keep / "r.raw", keep / "h.raw"
    y0, y1 = BAND
    from core.gpu_slots import gpu_slot
    # п.17: порог видеопамяти — только для старта новой сборки (render); проверки уже собранного ролика малы (1/4 кадра)
    with dec_slots(1):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *G.gpu_input(path, resize=(W // 4, H // 4)), "-filter_complex",
                        f"[0:v]split=3[a][b][c];[a]crop={W // 4}:{(y1 - y0) // 4}:0:{y0 // 4},scale={B8W}:{B8H}:flags=area,"
                        f"format=gray[g];[b]scale=54:96,format=rgb24[r];[c]scale=17:16:flags=area,format=gray[h]",
                        "-map", "[g]", "-f", "rawvideo", str(g), "-map", "[r]", "-f", "rawvideo", str(r),
                        "-map", "[h]", "-f", "rawvideo", str(h)], capture_output=True, timeout=300)
    return (np.fromfile(g, np.uint8).reshape(-1, B8H, B8W).astype(np.float32),
            np.fromfile(r, np.uint8).reshape(-1, 96, 54, 3),
            np.fromfile(h, np.uint8).reshape(-1, 16, 17).astype(np.int16))


PRE = 3                                                     # запас эталона до начала куска (поиск сдвига)
REF_CPU = os.environ.get("REF_CPU", "1") == "1"


def reference(pp: dict, keep: Path) -> list[np.ndarray]:
    """Эталон: каждый кусок (и перебивка) — тем же распаковщиком с тем же окном в 1/4, полоса BAND серым в 1/8,
    ОДИН ffmpeg на все; с запасом PRE кадров до начала. Кадр куска i ↔ эталон [PRE + i]."""
    qw, qh = W // 4, H // 4
    y0, y1 = BAND[0] // 4, BAND[1] // 4
    ins, fc, outs = [], [], []
    allp = pp["pcs"] + [pp["promo"]]
    cpu = REF_CPU and G.HW_MODE == "nvidia"
    for i, p in enumerate(allp):
        pre = min(PRE, round(p["t"] * FPS))
        p["_pre"] = pre
        if cpu:                                              # 22:55: распаковщик видеокарты занят на 99 % всеми партиями —
            e = pxi()[p["mid"]]                              # эталон сверки читаем процессором (заготовка 900 px, 1/4)
            k0 = round(p["t"] * FPS) - pre
            x, y, cw, ch = (G._even(v) for v in p["win"])
            ins += ["-ss", f"{max(0.0, (k0 - 0.5) / FPS):.4f}", "-t", f"{(p['n'] + 6 + pre) / FPS + 0.5:.4f}",
                    "-i", str(PROXY / e["file"])]
            fc.append(f"[{i}:v]setpts=PTS-STARTPTS,crop={cw}:{ch}:{x}:{y},scale={qw}:{qh}:flags=bilinear,"
                      f"crop={qw}:{y1 - y0}:0:{y0},scale={B8W}:{B8H}:flags=area,format=gray[r{i}]")
        else:
            ins += seg_input(dict(p, n=p["n"] + 6), (qw, qh), extra=pre)
            fc.append(f"[{i}:v]setpts=PTS-STARTPTS,crop={qw}:{y1 - y0}:0:{y0},scale={B8W}:{B8H}:flags=area,format=gray[r{i}]")
        outs += ["-map", f"[r{i}]", "-f", "rawvideo", str(keep / f"ref{i}.raw")]
    with dec_slots(0 if cpu else len(allp)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), *outs],
                       capture_output=True, timeout=300)
    refs = []
    for i in range(len(allp)):
        a = np.fromfile(keep / f"ref{i}.raw", np.uint8)
        refs.append(a.reshape(-1, B8H, B8W).astype(np.float32) if len(a) else np.zeros((0, B8H, B8W), np.float32))
    return refs


def frame_check(pp: dict, G_: np.ndarray, keep: Path, margin: float = 1.5, junk: float = 16.0) -> tuple[list, np.ndarray]:
    """КАЖДЫЙ кадр ролика (полоса BAND — без подписи и плашки) = кадр заготовки по плану (окно, зум), перебивка — тоже.
    Сдвиг ищется в ±3 кадрах: соседний кадр исходника заметно ближе — брак. → (флаги, эталон каждого кадра)."""
    exp = np.zeros((NF, B8H, B8W), np.float32)
    if len(G_) != NF:
        return [("кадров", len(G_), NF)], exp
    refs = reference(pp, keep)
    allp = pp["pcs"] + [pp["promo"]]
    flags = []
    for oj, (kind, j, i) in enumerate(timeline(pp)):
        jj = len(allp) - 1 if kind == "promo" else j
        src, pre = refs[jj], allp[jj]["_pre"]
        if not len(src):
            return [("эталон не прочитался", kind, j)], exp
        kk = min(pre + i, len(src) - 1)
        lo, hi = max(0, kk - 3), min(len(src), kk + 4)
        exp[oj] = src[kk]
        d = np.abs(src[lo:hi] - G_[oj]).mean((1, 2))
        best = int(np.argmin(d))
        if d[best] > junk:
            flags.append((oj, "мусор", round(float(d[best]), 1)))
        elif best != kk - lo and d[kk - lo] - d[best] > margin:
            flags.append((oj, best - (kk - lo), round(float(d[kk - lo] - d[best]), 2)))
    return flags, exp


def real_bad(bad: list, R_: np.ndarray, exp: np.ndarray) -> list:
    """bad_frames без ложных «повторов»: повтор — брак, только если по плану кадры разные (игра 60 к/с сама
    повторяет кадры). Пустые/зелёные/чёрные — всегда брак."""
    out = []
    for b in bad:
        m = R_[b].reshape(-1, 3).mean(0)
        if (m[1] > 50 and m[0] < 12 and m[2] < 12) or (m.mean() < 8 and (b >= len(exp) or exp[b].mean() > 14)) \
                or b == 0 or b >= len(exp):
            out.append(b)
        elif float(np.abs(exp[b] - exp[b - 1]).mean()) > 1.5:
            out.append(b)
    return out


def hash01(H_: np.ndarray) -> np.ndarray:
    """(кадры, 512) 0/1: прямые 256 | зеркальные 256 (как core.uniq_fast.real_hash)."""
    h = (H_[:, :, 1:] > H_[:, :, :-1]).reshape(len(H_), -1)
    m = (H_[:, :, ::-1][:, :, 1:] > H_[:, :, ::-1][:, :, :-1]).reshape(len(H_), -1)
    return np.concatenate([h, m], 1).astype(np.uint8)


def work(key: str, ti: int, seed: int, keep: str, usage: dict | None = None) -> dict:
    """Один кандидат — в ОТДЕЛЬНОМ процессе: план → сборка → одна распаковка → bad_frames + покадровая сверка →
    отпечатки. Банк — в главном процессе."""
    t0 = time.time()
    keep = Path(keep)
    shutil.rmtree(keep, ignore_errors=True)
    keep.mkdir(parents=True, exist_ok=True)
    tmp = keep / "out.mp4"
    try:
        pp = plan(random.Random(seed), ti, usage)
        render(pp, tmp, keep)
        t1 = time.time()
        G_, R_, H_ = decode_checks(tmp, keep)
        t2 = time.time()
        fr, exp = frame_check(pp, G_, keep)
        t3 = time.time()
        bad = real_bad(G.bad_frames_arr(R_), R_, exp) if len(R_) == NF else ["кадров"]
        for f_ in keep.glob("*.raw"):
            f_.unlink(missing_ok=True)
        pp = {k_: v for k_, v in pp.items()}
        if fr or bad:
            return dict(key=key, ok=False, why=f"bad {bad[:4]} кадры {fr[:4]} (всего {len(fr)})", tmp=str(tmp),
                        t=time.time() - t0)
        return dict(key=key, ok=True, tmp=str(tmp), h=np.packbits(hash01(H_), axis=1), t=time.time() - t0,
                    t_render=t1 - t0, tt=f"сборка {t1 - t0:.0f} + распаковка {t2 - t1:.0f} + сверка {t3 - t2:.0f}", plan=pp)
    except Exception as e:  # noqa: BLE001
        return dict(key=key, ok=False, why=f"ошибка: {str(e)[-300:]} {traceback.format_exc()[-400:]}", tmp=str(tmp),
                    t=time.time() - t0)


# ---------------- банк отпечатков (видеокарта, главный процесс) ----------------
class Bank:
    """Прямые отпечатки ±1 (half), место выделяется один раз, куски ≤ 64 МБ (копия build_vibecity.Bank)."""
    CH = 131072

    def __init__(self, cap: int = 0):
        import torch
        from core import hw as HW
        self.torch, self.dev = torch, HW.device()
        if self.dev == "cuda":                               # COMMON_RULES п.14/19: видеопамять общая — не больше ~0,8 ГБ
            torch.cuda.set_per_process_memory_fraction(0.10)
        self.dt = torch.half if HW.half_ok() else torch.float32
        self.buf = torch.empty((max(cap, self.CH), 256), dtype=self.dt, device=self.dev)
        self.vid = torch.empty(max(cap, self.CH), dtype=torch.int64, device=self.dev)
        self.n = 0
        self.nv = 0
        self.names: list[str] = []

    def add(self, h01: np.ndarray, name: str = "") -> None:
        torch = self.torch
        h01 = np.asarray(h01)
        k = len(h01)
        if self.n + k > len(self.buf):
            cap = max(int(len(self.buf) * 1.25), self.n + k)
            nb = torch.empty((cap, 256), dtype=self.dt, device=self.dev)
            nv = torch.empty(cap, dtype=torch.int64, device=self.dev)
            for i in range(0, self.n, self.CH):
                nb[i:min(i + self.CH, self.n)] = self.buf[i:min(i + self.CH, self.n)]
            nv[:self.n] = self.vid[:self.n]
            self.buf, self.vid = nb, nv
            torch.cuda.empty_cache() if self.dev == "cuda" else None
        for i in range(0, k, self.CH):
            c = torch.from_numpy(h01[i:i + self.CH].astype(np.float16) * 2 - 1).to(self.dev).to(self.dt)
            self.buf[self.n + i:self.n + i + len(c)] = c
            del c
        self.vid[self.n:self.n + k] = self.nv
        self.n += k
        self.nv += 1
        self.names.append(name)

    def pair_hits(self, h01: np.ndarray, thr: int = 40, rev: bool = True) -> tuple[int, str]:
        """Худшая пара (как check_uniq_allframes): кадры кандидата, узнанные в ролике банка (прямые и зеркальные), +
        кадры ролика, узнанные в кандидате. h01 (n, 512) 0/1 → (кадров, имя)."""
        torch = self.torch
        n = len(h01)
        if not self.n:
            return 0, ""
        q = torch.from_numpy(np.concatenate([h01[:, :256], h01[:, 256:]]).astype(np.float16) * 2 - 1).to(self.dev).to(self.dt)
        js, vs = [], []
        rv = torch.zeros(self.nv, device=self.dev)
        with torch.no_grad():
            for i in range(0, self.n, 65536):
                b = self.buf[i:min(i + 65536, self.n)]
                m = (256 - q @ b.T) / 2 <= thr
                ma = m[:n] | m[n:]
                del m
                if bool(ma.any()):
                    nz = ma.nonzero()
                    js.append(nz[:, 0])
                    vs.append(self.vid[i + nz[:, 1]])
                    if rev:
                        rv.index_add_(0, self.vid[i:i + len(b)], ma.any(0).float())
                del ma
        if self.dev == "cuda":
            torch.cuda.empty_cache()
        if not js:
            return 0, ""
        j, v = torch.cat(js), torch.cat(vs)
        key = torch.unique(v * n + j)
        score = torch.bincount(key // n, minlength=self.nv).float() + rv
        return int(score.max().item()), self.names[int(score.argmax().item())]


def _save_npy(path: Path, a: np.ndarray) -> None:
    with open(path, "wb") as fh:
        np.save(fh, a)


def qa_sheet(files: list[Path], dest: Path, fps: float = 2) -> None:
    """QA-лист: каждый ролик — строка кадров через 0,5 с с зонами интерфейса (draw_overlay)."""
    from core.safe_zones import draw_overlay
    rows = []
    for f in files:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"fps={fps},scale=180:320", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, 320, 180, 3)
        rows.append([draw_overlay(Image.fromarray(x).resize((W, H))).resize((180, 320)) for x in fr])
    cols = max(len(r) for r in rows)
    sheet = Image.new("RGB", (cols * 180, len(rows) * 320), "black")
    for y, r in enumerate(rows):
        for x, im in enumerate(r):
            sheet.paste(im, (x * 180, y * 320))
    sheet.save(dest, quality=82)


# ---------------- партия: процессы + две машины ----------------
ACC_MAX = int(os.environ.get("ACC_MAX", "2"))                                              # ≤ 2 общих кадров на пару (40 бит), в обе стороны
OLD_MAX = 2
ACC_THR = int(os.environ.get("ACC_THR", "40"))           # пересборка худших пар: 48 бит (отпечатки сборщика и проверки чуть разные)
OLD_ACC = ROOT / "output" / "_work" / "vibecity" / "acc"   # прошлая партия Vibe City (те же записи)


def batch(slots: list, jobs: int, run: str, test: bool = False) -> int:
    """slots — [(ключ, текст, путь готового)]. Кандидаты — в ПРОЦЕССАХ (work); банк — на видеокарте в главном;
    приёмка по одному под общим замком двух машин (acc/.bank.lock); заявки — core.farm_node.Claims."""
    import torch
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
    from core import farm_node as NODE
    NODE.tee_remote_log(__file__)
    prog = NODE.Progress(Path(__file__).name)
    acc = WORK / ("acc" if run == "1" else f"acc_{run}")
    acc.mkdir(parents=True, exist_ok=True)
    cand = NODE.local_dir(WORK / "cand" / run)
    cand.mkdir(parents=True, exist_ok=True)
    (WORK / "plans" / run).mkdir(parents=True, exist_ok=True)
    claims = NODE.Claims(WORK / "claims" / run)
    t0 = time.time()
    prog("1693 Vibe City: подготовка — банк прошлых и принятых", 0, len(slots))
    old = Bank(300000)
    for f in sorted(OLD_ACC.glob("*.npy")):
        old.add(np.unpackbits(np.load(f), axis=1)[:, :256], f.name[:-4])
    bank = Bank(len(slots) * NF + 20000)
    loaded: set[str] = set()
    usage: dict = {}                                         # момент → принятые куски (от, до, x, z, y) — для плана
    seen_plans: set[str] = set()

    def use_plan(pp_: dict) -> None:
        for p_ in pp_.get("pcs", []) + ([pp_["promo"]] if pp_.get("promo") else []):
            if "xc" in p_:
                usage.setdefault(p_["mid"], []).append(
                    (p_["t"], p_["t"] + p_["n"] / FPS, p_["xc"], p_["z"], p_.get("yf", 0.5)))

    def sync_plans() -> None:
        for f in (WORK / "plans" / run).glob("*.json"):
            if f.name not in seen_plans:
                try:
                    use_plan(json.loads(f.read_text(encoding="utf-8")))
                    seen_plans.add(f.name)
                except (OSError, ValueError):
                    pass

    def sync() -> None:
        for f in acc.glob("*.npy"):
            if f.name not in loaded:
                try:
                    bank.add(np.unpackbits(np.load(f), axis=1)[:, :256], f.name[:-4])
                    loaded.add(f.name)
                except (OSError, ValueError):
                    pass
    sync()
    sync_plans()
    print(f"машина {NODE.HOST}: прошлых роликов {old.nv}, принятых в банке {bank.nv} ({time.time() - t0:.0f} с); "
          f"промежуточные — {cand}", flush=True)
    todo = [s for s in slots if not (Path(s[2]).exists() and (acc / f"{Path(s[2]).name}.npy").exists())]
    total, done0 = len(slots), len(slots) - len(todo)
    done = done0
    st = dict(cand=0, bad=0, sim=0, old=0, err=0)
    att: dict = {}
    rng = random.Random(int(time.time() * 1000) ^ os.getpid())
    queue = list(todo)
    live = {}
    t_build = time.time()
    last_ec = time.time()
    last_sp = time.time()
    last_sub = 0.0
    log_path = WORK / f"batch_{run}_{NODE.HOST}.log"

    def say(s: str) -> None:
        print(s, flush=True)
        try:
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%H:%M:%S ") + s + "\n")
        except OSError:
            pass
    ctx = __import__("multiprocessing").get_context("spawn")
    from concurrent.futures import ThreadPoolExecutor              # ноутбук: пул процессов там виснет — потоки
    with (ThreadPoolExecutor(jobs) if NODE.REMOTE else ProcessPoolExecutor(jobs, mp_context=ctx)) as ex:
        while queue or live:
            while queue and len(live) < jobs and time.time() - last_sub >= (3.0 if G.HW_MODE == "nvidia" else 0.0):
                key, ti, dest = queue.pop(0)
                if not test and key not in claims.held:
                    if Path(dest).exists() and (acc / f"{Path(dest).name}.npy").exists():
                        continue
                    if not claims.take(key):
                        continue
                k = att.get(key, 0)
                att[key] = k + 1
                st["cand"] += 1
                if time.time() - last_sp > 20:
                    sync_plans()
                    last_sp = time.time()
                live[ex.submit(work, key, ti, rng.randrange(10 ** 12), str(cand / f"{key}_{k}"), usage)] = (key, ti, dest)
                last_sub = time.time()                       # п.18: новая сборка не чаще раза в 3 с
            if not live:
                break
            fin, _ = wait(list(live), timeout=2.0, return_when=FIRST_COMPLETED)
            for fu in fin:
                key, ti, dest = live.pop(fu)
                dest = Path(dest)
                try:
                    r = fu.result()
                except Exception as e:  # noqa: BLE001
                    r = dict(ok=False, why=f"процесс: {e!r}"[:300], tmp="")
                retry = att[key] < 16
                if not r["ok"]:
                    st["err" if r["why"].startswith(("ошибка", "процесс")) else "bad"] += 1
                    say(f"  брак {key} (t{ti}, попытка {att[key]}): {r['why'][:400]}")
                    shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True) if r.get("tmp") else None
                    if retry:
                        queue.insert(0, (key, ti, str(dest)))
                    elif not test:
                        claims.drop(key)
                    continue
                h = np.unpackbits(r["h"], axis=1)[:, :512]
                with NODE.shared_lock(acc / ".bank.lock"):
                    sync()
                    nn, nm = bank.pair_hits(h, thr=ACC_THR)
                    no, om = old.pair_hits(h, rev=False)
                    if nn > ACC_MAX or no > OLD_MAX:
                        st["sim" if nn > ACC_MAX else "old"] += 1
                        say(f"  похож {key} (t{ti}, попытка {att[key]}): с новыми {nn} ({nm}), с прошлыми {no} ({om})")
                        shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                        if retry:
                            queue.insert(0, (key, ti, str(dest)))
                        elif not test:
                            claims.drop(key)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    part = Path(str(dest) + f".part_{NODE.HOST}")
                    shutil.move(r["tmp"], part)
                    os.replace(part, dest)
                    NODE.save_atomic(acc / f"{dest.name}.npy", lambda t_: _save_npy(t_, r["h"]))
                    loaded.add(f"{dest.name}.npy")
                    bank.add(h[:, :256], dest.name)
                (WORK / "plans" / run / f"{dest.stem}.json").write_text(
                    json.dumps(dict(r["plan"], host=NODE.HOST, t=round(r["t"], 1)), ensure_ascii=False), encoding="utf-8")
                seen_plans.add(f"{dest.stem}.json")
                use_plan(r["plan"])
                shutil.rmtree(Path(r["tmp"]).parent, ignore_errors=True)
                if not test:
                    claims.done(key)
                done += 1
                el = (time.time() - t_build) / 60
                rate = (done - done0) / max(el, 1e-3)
                say(f"  ✓ [{done}/{total}] {dest.name} (t{ti}, попытка {att[key]}, с новыми {nn}, с прошлыми {no}, "
                    f"{r.get('tt', '')} с) {el:.1f} мин, {rate:.1f}/мин {st}")
                prog(f"1693 Vibe City: сборка + проверка каждого кадра {st}", done, total)
            if time.time() - last_ec > 10:
                torch.cuda.empty_cache() if torch.cuda.is_available() else None
                last_ec = time.time()
            if not queue and not live and not test:            # чужие заявки: сосед бросил — забрать
                left = [s for s in slots if not claims.is_done(s[0]) and att.get(s[0], 0) < 16]
                if left and not all(claims.busy_elsewhere(s[0]) for s in left):
                    queue = [s for s in left if not claims.busy_elsewhere(s[0])]
                elif left:
                    prog(f"жду соседа: {len(left)} роликов собирает другая машина", done, total)
                    time.sleep(15)
                    queue = [s for s in left if not claims.busy_elsewhere(s[0]) and not claims.is_done(s[0])]
    n_all = sum(claims.is_done(s[0]) for s in slots) if not test else done
    say(f"ИТОГ 1693 ({NODE.HOST}): эта машина {done - done0}, всего готово {n_all} из {total}; {st}; "
        f"{(time.time() - t0) / 60:.1f} мин")
    prog.close()
    return n_all


def slots_of(tt: int, yt: int) -> list:
    out = []
    for tag, n in (("tt", tt), ("yt", yt)):
        d = ROOT / "output" / f"{ID}_vibecity_{tag.upper()}_{n}"
        off = 0 if tag == "tt" else 7                       # у YT тексты по кругу со сдвигом — свои пары текст/номер
        out += [(f"{tag}_{i + 1:04d}", (i + off) % len(TEXTS), str(d / f"vibecity_{tag}_{i + 1:04d}_{ID}.mp4"))
                for i in range(n)]
    out.sort(key=lambda s: (int(s[0][3:]), s[0][:2]))      # tt/yt вперемешку: обе папки растут вместе
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", action="store_true")
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--test", type=int, default=None)
    ap.add_argument("--texts", nargs="*", type=int, default=None, help="тексты тестов (номера 0–16)")
    ap.add_argument("--tt", type=int, default=0)
    ap.add_argument("--yt", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--run", default="1")
    a = ap.parse_args()
    if a.index:
        index_all()
        return 0
    if a.prep:
        prep_proxies()
        return 0
    if a.test is not None:
        tn = "test" if a.run == "1" else f"test{a.run}"             # своё имя теста: ПК и ноутбук не мешают друг другу
        out = WORK / tn
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(WORK / f"acc_{tn}", ignore_errors=True)
        shutil.rmtree(WORK / "plans" / tn, ignore_errors=True)
        tis = a.texts or [(k * 5) % len(TEXTS) for k in range(a.test)]
        slots = [(f"test_{k + 1:02d}", ti, str(out / f"vibecity_test_{k + 1:02d}_t{ti}_{ID}.mp4"))
                 for k, ti in enumerate(tis)]
        batch(slots, a.jobs, tn, test=True)
        files = sorted(out.glob("*.mp4"))
        if files:
            qa_sheet(files, WORK / f"{tn}_qa.jpg")
            print(f"QA-лист: {WORK / f'{tn}_qa.jpg'}", flush=True)
        return 0
    slots = slots_of(a.tt, a.yt)
    n = batch(slots, a.jobs, a.run)
    return 0 if n == len(slots) else 1


if __name__ == "__main__":
    raise SystemExit(main())
