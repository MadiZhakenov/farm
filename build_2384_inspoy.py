"""POST-2384 Inspoy ×600: карусель «помогла ей собраться на свидание», Inspoy в середине (слайды 4–6, текст ТЗ дословно).

Юзер 16.12: «докручиваем карусель @riley.and.vance 7708029419692068127: 1) вирусный визуал, 2) Inspoy не в конце, а в середине,
сторител любого формата; без PUB в конце».
Кадры — Flow (downloads/2384/flow_zip1), 8 слайдов 3:4 1080×1440:
  1 вспышка у двери с платьями · 2 старое фото · 3 ценники в шкафу · 4 Inspoy в руке · 5 жакет у зеркала · 6 зелёное платье
  · 7 из окна — уходят на свидание · 8 переписка iMessage с букетом («he brought me flowers!!»).
Текст — белый TikTok Sans с тонкой чёрной обводкой и мягкой тенью, внутри безопасной рамки 3:4 (x 180–900, y 6–78 %).

  python build_2384_inspoy.py --test        → output/_work/2384/test/<рассказчик>/01..08.jpg + лист
  python build_2384_inspoy.py --all         → 600 каруселей: output/2384_inspoy_carousel_600/sort_{слайд}_{n}_2384.jpg
                                              (плоско, без PUB) → strip_jpeg_meta → NAS одной папкой (вечерняя очередь)
  python build_2384_inspoy.py --all --limit 5 --out output/_work/2384/dry   → черновик без NAS
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
from multiprocessing import Pool
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_text_story as T  # noqa: E402  (разбор текста на буквы/эмодзи Apple)
import render_imessage as IM  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

A = T.A
W, H = 1080, 1440
FLOW = ROOT / "downloads" / "2384" / "flow_zip2"                           # 16.12 вторая пачка: 5 вариантов на слайд
WORK = ROOT / "output" / "_work" / "2384"
ID, N_ALL = 2384, 600
OUT = ROOT / "output" / f"{ID}_inspoy_carousel_{N_ALL}"
FONT = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "otf" / "TikTokSans12pt-SemiBold.otf"
_B = "Burst_mode_photograph_shifting_s\u2026_"
POOLS = {  # слайд → 5 кадров (основной + 4 «серийной съёмки» Flow)
    1: ["Neighbor_holding_dresses_in_hallway_764c7abd", "Camera_shift_in_burst_mode_72bc2893", "Camera_shift_in_burst_mode_ac078a63",
        "Camera_shift_in_burst_mode_b48b5667", "Camera_shift_in_burst_mode_cd405c31"],
    2: ["Woman_holding_old_printed_photo_89b36690", "Camera_shift_in_burst_mode_14c989bb", "Camera_shift_in_burst_mode_36eeed7d",
        "Camera_shift_in_burst_mode_39ca6c37", "Camera_shift_in_burst_mode_6068e5d0"],
    3: ["Woman_examining_dress_price_tag_9e1dcaaf", "Camera_shifted_in_burst_mode_3c5a5977", "Camera_shifted_in_burst_mode_c7e5465b",
        "Camera_shifted_in_burst_mode_edc2628e", "Camera_shifted_in_burst_mode_f9cec4e2"],
    4: ["Hand_holding_gold_iPhone_d2037c7e", "Burst_mode_scene_camera_shift_becff741", "Burst_mode_scene_camera_shift_c25ba5f8",
        "Burst_mode_scene_camera_shift_dc64cd11", "Burst_mode_scene_camera_shift_dfd46801"],
    5: ["Woman_laughing_in_bedroom_a8555997", "Camera_shift_burst_photo_267afab6", "Camera_shift_burst_photo_a6a4d4ec",
        "Camera_shift_burst_photo_ab5c7acf", "Camera_shift_burst_photo_deaa3a1f"],
    6: ["Woman_smiling_in_mirror_4fb526d9", _B + "3b8fa015", _B + "71e03d0e", _B + "d0062742", _B + "f089e789"],
    7: ["Woman_waving_on_city_street_7780c883", "Camera_shifted_in_burst_mode_14962c1c", "Camera_shifted_in_burst_mode_3d4b538d",
        "Camera_shifted_in_burst_mode_ba5f3f00", "Camera_shifted_in_burst_mode_f0f2186f"],
    8: ["Woman_holds_bouquet_of_peonies_6db25010", "Camera_shift_in_burst_mode_7c86e63a", "Camera_shift_in_burst_mode_cb9be63c",
        "Camera_shift_in_burst_mode_facc7556", "Camera_shift_in_burst_mode_53573bb0"],
}
# где текст: ("top", y верх) / ("bottom", y низ) — по кадрам (лица, телефон и зеркало свободны)
POS = {1: ("bottom", 1110), 2: ("top", 120), 3: ("top", 110), 4: ("top", 96), 5: ("top", 110), 6: ("top", 110),
       7: ("top", 110), 8: ("top", 405)}
ZOOM: dict[int, float] = {}

MID = [  # ТЗ дословно, разбито по смыслу на 3 слайда
    ["so we opened Inspoy", "for a few outfit ideas", "and started pulling things", "out of her closet."],
    ["we tried a couple of looks,", "then she put on", "the green dress."],
    ["she looked in the mirror", "and went, “okay…", "i think this is the one” 🥹"],
]
STORIES = {
    "neighbor": dict(
        s1=["my 62-year-old neighbor", "knocked on my door at 9pm", "holding three dresses"],
        s2=["she has a date tomorrow.", "her first in 20 years.", "she said “i don't know", "what women wear now”"],
        s3=["her closet was full", "of clothes she bought", "“for later”"],
        s7=["i watched them leave", "from my window.", "she turned around and waved"],
        s8=["later that night", "she texted me"], name="Margaret", bye="thank you sweetheart 💚"),
    "mom": dict(
        s1=["my mom showed up", "at my door at 9pm", "holding three dresses"],
        s2=["she has a date tomorrow.", "her first since the divorce.", "she said “i don't know", "what women wear now”"],
        s3=["so we went to her place.", "her closet was full of clothes", "she bought “for later”"],
        s7=["we watched them leave", "from the window.", "she turned around and waved", "like a teenager"],
        s8=["an hour later", "she texted me"], name="Mom", bye="love you sweetie 💚"),
    "aunt": dict(
        s1=["my 62-year-old aunt", "came over at 9pm", "with three dresses", "and a nervous smile"],
        s2=["she met someone.", "first date in 20 years.", "she said “i don't even know", "what women wear now”"],
        s3=["half her closet still", "had the price tags on.", "she was saving it", "“for later”"],
        s7=["i watched them leave", "from the window.", "he opened the car door for her"],
        s8=["later that night", "she sent me this"], name="Aunt Linda", bye="you were right about the dress 💚"),
    "mil": dict(
        s1=["my mother-in-law showed up", "at our door at 9pm", "holding three dresses"],
        s2=["she has a date tomorrow.", "her first in 20 years.", "she said “i have no idea", "what women wear now”"],
        s3=["her closet was full of clothes", "with the tags still on.", "all bought “for later”"],
        s7=["we watched them leave", "from the window.", "my husband was speechless"],
        s8=["later that night", "she texted me"], name="Carol", bye="best daughter-in-law ever 💚"),
    "friendmom": dict(
        s1=["my best friend's mom", "knocked on my door at 9pm", "holding three dresses"],
        s2=["she has a date tomorrow.", "her first in 20 years.", "she said “please don't tell", "my daughter yet”"],
        s3=["her closet was full", "of clothes she bought", "“for later”"],
        s7=["i watched them leave", "from my window.", "she turned around and waved"],
        s8=["an hour later", "she texted me"], name="Susan", bye="thank you honey 💚"),
    "grandma": dict(
        s1=["my grandma knocked", "on my door at 9pm", "holding three dresses"],
        s2=["she has a date tomorrow.", "her first since grandpa.", "she said “i don't know", "what women wear now”"],
        s3=["her closet was full", "of clothes she was saving", "“for later”"],
        s7=["i watched them leave", "from my window.", "she turned around and waved"],
        s8=["later that night", "she texted me"], name="Grandma", bye="thank you sweetheart 💚"),
    "downstairs": dict(
        s1=["the sweet lady from downstairs", "knocked on my door at 9pm", "holding three dresses"],
        s2=["she's 62 and has a date", "tomorrow. her first in 20 years.", "she asked me", "“what do women wear now?”"],
        s3=["her closet was full of clothes", "she'd been saving", "“for later”"],
        s7=["i watched them leave", "from my window.", "he opened the car door for her"],
        s8=["later that night", "she texted me"], name="Joan", bye="you're an angel 💚"),
}


# ── текст ───────────────────────────────────────────────────────────────────────────────────────────────
_F: dict[int, ImageFont.FreeTypeFont] = {}


def font(px: int) -> ImageFont.FreeTypeFont:
    if px not in _F:
        _F[px] = ImageFont.truetype(str(FONT), px)
    return _F[px]


def line_w(s: str, px: int) -> float:
    return sum(px * 1.08 if k == "emoji" else font(px).getlength(c) for k, c in A._tokenize_runs(s))


def text_layer(lines: list[str], px: int) -> Image.Image:
    """Белые строки по центру, тонкая чёрная обводка + мягкая тень (как TikTok-текст в карусели-образце)."""
    lh = round(px * 1.2)
    sw = max(3, round(px / 10))                                   # классическая обводка TikTok: читается и на белом экране
    wid = int(max(line_w(s, px) for s in lines)) + 4 * sw + 40
    hh = lh * len(lines) + 4 * sw + 40
    txt = Image.new("RGBA", (wid, hh), (0, 0, 0, 0))
    d = ImageDraw.Draw(txt)
    f = font(px)
    asc, _ = f.getmetrics()
    for i, s in enumerate(lines):
        x = (wid - line_w(s, px)) / 2
        base = 20 + 2 * sw + i * lh + asc
        for k, c in A._tokenize_runs(s):
            if k == "emoji":
                e = A._apple_emoji_rgba(c, int(px * 1.0))
                if e is not None:
                    txt.alpha_composite(e, (int(round(x + px * 0.04)), int(round(base - px * 0.86))))
                x += px * 1.08
            else:
                d.text((x, base), c, font=f, fill=(255, 255, 255, 255), anchor="ls", stroke_width=sw,
                       stroke_fill=(0, 0, 0, 255))
                x += f.getlength(c)
    sh = Image.new("RGBA", txt.size, (0, 0, 0, 0))
    sh.putalpha(txt.getchannel("A").point(lambda v: int(v * 0.45)).filter(ImageFilter.GaussianBlur(px / 7)))
    out = Image.new("RGBA", txt.size, (0, 0, 0, 0))
    out.alpha_composite(sh, (0, round(px / 16)))
    out.alpha_composite(txt)
    return out


def place(img: Image.Image, lines: list[str], where: tuple[str, int], px: int = 54) -> None:
    px = 46 if len(lines) >= 4 and where[1] < 100 else px          # слайд 4: 4 строки над телефоном
    while px > 30 and max(line_w(s, px) for s in lines) > 670:
        px -= 2
    lay = text_layer(lines, px)
    bb = lay.getchannel("A").getbbox()
    x = (W - lay.width) // 2
    y = where[1] - bb[1] if where[0] == "top" else where[1] - bb[3]
    box = (x + bb[0], y + bb[1], x + bb[2], y + bb[3])
    bad = check_box(W, H, box)
    assert not bad, (lines, box, bad)
    img.alpha_composite(lay, (x, y))


# ── кадры ───────────────────────────────────────────────────────────────────────────────────────────────
def photo(n: int, k: int = 0, zoom: float = 1.0, dx: float = 0.0, dy: float = 0.0) -> Image.Image:
    im = Image.open(FLOW / f"{POOLS[n][k]}.jpg").convert("RGB")
    z = ZOOM.get(n, 1.0) * zoom
    assert z <= 1.6
    w0, h0 = im.size
    cw, ch = w0 / z, h0 / z
    x0 = (w0 - cw) * (0.5 + dx)
    y0 = (h0 - ch) * (0.0 if n == 4 else 0.5 + dy)          # слайд 4: наезд от верха — телефон уходит вниз
    im = im.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.Resampling.LANCZOS)
    return im.convert("RGBA")


def bubble(img: Image.Image, d: ImageDraw.ImageDraw, text: str, y: int, last: bool) -> int:
    """Серый пузырь iMessage слева (как в render_imessage); возвращает низ пузыря."""
    s = IM.SS
    px = IM.FONT_PX * s
    lines = T.wrap(text, px, IM.MAX_W * s - 2 * IM.PAD_X * s)
    lh = round(px * IM.LINE_GAP)
    bw = int(max(T.text_w(ln, px) for ln in lines) + 2 * IM.PAD_X * s)
    bh = int(lh * len(lines) + 2 * IM.PAD_Y * s)
    bx0 = IM.SIDE * s
    r = min(bh / 2, (px * IM.LINE_GAP + 2 * IM.PAD_Y * s) / 2)
    d.rounded_rectangle((bx0, y, bx0 + bw, y + bh), radius=r, corners=(True, True, True, not last), fill=IM.C_THEM)
    if last:
        IM.tail(d, bx0, y + bh, False, IM.C_THEM, s, r)
    ty = y + IM.PAD_Y * s
    for ln in lines:
        T.draw_text(img, bx0 + IM.PAD_X * s, ty, ln, px)
        ty += lh
    return y + bh


def chat(st: dict, k: int = 0) -> Image.Image:
    """Переписка iMessage (тёмная): фото букета + 2 сообщения от неё; сверху подпись слайда."""
    s = IM.SS
    img = Image.new("RGBA", (W * s, H * s), IM.C_BG)
    y = (IM.STATUS_H + IM.HEADER_H + 26) * s + 150 * s                      # место под подпись слайда сверху
    lab = "Today 9:47 PM"
    T.draw_text(img, W * s / 2 - T.text_w(lab, 30 * s) / 2, y + 10 * s, lab, 30 * s, fill=IM.C_GRAY)
    y += 62 * s
    d = ImageDraw.Draw(img)
    y = bubble(img, d, "he brought me flowers!!", y, last=False) + 6 * s
    ph = Image.open(FLOW / f"{POOLS[8][k]}.jpg").convert("RGB")
    pw = int(0.40 * W * s)
    phh = int(pw * ph.height / ph.width)
    ph = ph.resize((pw, phh), Image.Resampling.LANCZOS)
    m = Image.new("L", (pw, phh), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, pw - 1, phh - 1), radius=44 * s, fill=255)
    img.paste(ph, (IM.SIDE * s, y), m)
    y += phh + 10 * s
    bubble(img, d, st["bye"], y, last=True)
    IM.header(img, s, st["name"])
    d.rectangle((0, 0, W * s, IM.STATUS_H * s), fill=IM.C_HEADER)
    IM.status_bar(img, s, "9:52")
    return img.resize((W, H), Image.Resampling.LANCZOS)


def carousel(story: str, dest: Path, picks: dict[int, int] | None = None, rng: random.Random | None = None,
             fname: str = "{n:02d}.jpg") -> list[Path]:
    picks = picks or {}
    st = STORIES[story]
    texts = {1: st["s1"], 2: st["s2"], 3: st["s3"], 4: MID[0], 5: MID[1], 6: MID[2], 7: st["s7"], 8: st["s8"]}
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for n in (2, 3, 4, 5, 6, 7, 8, 1):                     # слайд 1 последним: есть sort_1 → карусель целая
        if n == 8:
            img = chat(st, picks.get(8, 0))
        else:
            if rng is None:
                z, dx, dy = 1.0, 0.0, 0.0
            else:
                z = rng.uniform(1.0, 1.05 if n == 4 else 1.12)    # слайд 4: телефон не обрезать
                dx, dy = rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3)
            img = photo(n, picks.get(n, 0), z, dx, dy)
        place(img, texts[n], POS[n])
        p = dest / fname.format(n=n)
        tmp = p.with_name(p.stem + ".part.jpg")
        img.convert("RGB").save(tmp, quality=93)
        tmp.replace(p)
        out.append(p)
    return sorted(out)


def plan(n_all: int = N_ALL) -> list[tuple[str, dict[int, int], int]]:
    """Все сочетания разные: (рассказчик, кадр 0–4 на каждый слайд); рассказчики поровну; сид фиксированный."""
    rng = random.Random(ID)
    keys = list(STORIES)
    seen, out = set(), []
    while len(out) < n_all:
        story = keys[len(out) % len(keys)]
        picks = {n: rng.randrange(len(POOLS[n])) for n in range(1, 9)}
        key = (story, tuple(picks.values()))
        if key in seen:
            continue
        seen.add(key)
        out.append((story, picks, rng.randrange(1 << 30)))
    rng.shuffle(out)
    return out


def _one(job: tuple[int, str, dict[int, int], int, str]) -> int:
    i, story, picks, seed, dest = job
    d = Path(dest)
    if (d / f"sort_1_{i}_{ID}.jpg").exists() and all((d / f"sort_{n}_{i}_{ID}.jpg").exists() for n in range(2, 9)):
        return 0
    carousel(story, d, picks, random.Random(seed), fname="sort_{n}_" + f"{i}_{ID}.jpg")
    return 1


def nas_push(dest: Path, n_all: int) -> None:
    """Карусели — одной папкой на NAS (как nas_carousels 2359). Сданную целиком папку не трогаем."""
    import evening_queue_1210 as E
    nas = E.MADI + chr(92) + dest.name
    was = len(list(Path(nas).glob("sort_1_*.jpg"))) if Path(nas).is_dir() else 0
    if was >= n_all:
        print("NAS: уже сдана", nas, was, flush=True)
        return
    r = subprocess.run(["robocopy", str(dest), nas, "*.jpg", "/MT:32", "/R:3", "/W:3", "/NFL", "/NDL", "/NJH", "/NP",
                        "/XF", "*.part.jpg"], capture_output=True)
    print("NAS:", nas, len(list(Path(nas).glob("sort_1_*.jpg"))), "каруселей, robocopy", r.returncode, flush=True)
    if r.returncode >= 8:
        raise SystemExit(f"robocopy {r.returncode}")


def run_all(limit: int, dest: Path, procs: int, nas: bool) -> None:
    jobs = [(i + 1, st, pk, sd, str(dest)) for i, (st, pk, sd) in enumerate(plan())][:limit]
    dest.mkdir(parents=True, exist_ok=True)
    for f in dest.glob("*.part.jpg"):
        f.unlink()
    t0, made = time.time(), 0
    with Pool(procs) as pool:
        for k, r in enumerate(pool.imap_unordered(_one, jobs, chunksize=2), 1):
            made += r
            if k % 50 == 0 or k == len(jobs):
                print(f"{k}/{len(jobs)} ({made} новых) {time.time() - t0:.0f} с", flush=True)
    got = len(list(dest.glob("sort_1_*.jpg")))
    assert got >= len(jobs), (got, len(jobs))
    subprocess.run([sys.executable, str(ROOT / "strip_jpeg_meta.py"), str(dest)], check=True)
    if nas and len(jobs) == N_ALL:
        nas_push(dest, N_ALL)


def sheet(dirs: list[Path], dest: Path) -> None:
    tw, th = 270, 360
    im = Image.new("RGB", (tw * 8, th * len(dirs)), "black")
    for r, d in enumerate(dirs):
        for c in range(8):
            im.paste(Image.open(d / f"{c + 1:02d}.jpg").resize((tw, th)), (c * tw, r * th))
    im.save(dest, quality=90)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--all", action="store_true", help="600 каруселей → strip_jpeg_meta → NAS (для вечерней очереди)")
    ap.add_argument("--limit", type=int, default=N_ALL)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--procs", type=int, default=12)
    ap.add_argument("--no-nas", action="store_true")
    a = ap.parse_args()
    if a.all:
        out = a.out if a.out.is_absolute() else ROOT / a.out
        run_all(a.limit, out, a.procs, nas=not a.no_nas and out == OUT)
    if a.test:
        ds = []
        for i, k in enumerate(STORIES):
            carousel(k, WORK / "test" / k, picks={n: (i * 2 + n) % 5 for n in range(1, 9)})
            ds.append(WORK / "test" / k)
        sheet(ds, WORK / "test" / "sheet.jpg")
        print("ok", [str(d) for d in ds])
