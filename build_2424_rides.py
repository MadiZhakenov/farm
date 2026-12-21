"""POST-2424 (18.12): рождественские текстволлы на POV-поездках клиента — мотоцикл (7 историй про REVER) и машина
(12 историй про Notion). Текст ТЗ дословно, переносы по смыслу, шрифт TikTok Sans; один непрерывный кусок исходника на
ролик (без склеек, скорость 1); звук = только музыка (в исходниках клиента бывает своя песня); по желанию — лёгкий снег.
  python build_2424_rides.py --test   → output/_work/2424/test_v1/*.mp4 + sheet.jpg"""
from __future__ import annotations

import argparse
import functools
import json
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1812_walls as B  # noqa: E402  (переносы по смыслу: brk_cost)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

W, H, FPS = 1080, 1920, 30
DUR = 12.0
NF = int(DUR * FPS)
SRC = ROOT / "downloads" / "2424" / "src"
WORK = ROOT / "output" / "_work" / "2424"
TEXTS = json.loads((ROOT / "downloads" / "2424" / "texts.json").read_text(encoding="utf-8"))
FT = ROOT / "assets" / "fonts" / "tiktoksans"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TREND = ROOT / "downloads" / "drops_ghost" / "music"

# исходник: (длительность, ширина, высота, громкость LUFS); IMG_0973 (8,4 с) короче ролика — не берём
CLIPS = {
    "moto": {"62E7E894-420E-4217-9AF6-3BF52096F3E7.MOV": (36.28, 1080, 1920, -13.1),
             "ABD0F60D-DFE3-4416-8E70-FD706ABEB1B9.MOV": (25.05, 1076, 1428, -11.8),
             "IMG_1313.MOV": (33.0, 1080, 1920, -13.3),
             "IMG_2277.MOV": (33.0, 1080, 1920, -14.2),
             "IMG_2989.MOV": (29.30, 1080, 1920, -7.8)},
    "car": {"64D897F9-2C10-46B7-87EC-3C2823D3EF48.MOV": (17.43, 720, 1280, -15.8),
            "C22C170D-BFC3-4F18-9F67-29B94990960C.MOV": (16.77, 720, 1280, -13.6),
            "IMG_0135.MOV": (18.63, 720, 1280, -17.9)},
}
MUSIC = {"TT": [TREND / f for f in ("piano_hush_7673184751242676258.mp3", "paper_moon_static_7684150368565250075.mp3",
                                    "wyw_sweetie_7693157397116799762.mp3")],
         "YT": [NOCID / f for f in ("lofi_568156.mp3", "lofi_573883.mp3", "piano_508963.mp3", "warm_acoustic_232912.mp3")]}

TXT_TOP = 236                 # верх текста (рамка 9:16: y 200–1540)
TXT_BOT = 1250                # ниже — руль/приборка видны
MAXW = 770


@functools.lru_cache(maxsize=None)
def tt(style: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FT / f"TikTokSans{style}.otf"), px)


STYLE = {  # шрифт, межстрочный, обводка
    "native": ("16pt-SemiBold", 1.24, 0),
    "plates": ("16pt-SemiBold", 1.30, 0),
    "outline": ("36pt-Bold", 1.22, 4),
}
_M = ImageDraw.Draw(Image.new("L", (1, 1)))


def line_w(s: str, style: str, px: int) -> float:
    f, _, st = STYLE[style]
    return _M.textlength(s, font=tt(f, px)) + 2 * st + (36 if style == "plates" else 0)


def wrap(t: str, style: str, px: int) -> list[str] | None:
    """Весь текст одним потоком, переносы по смыслу (стоимость разрыва — из 1812)."""
    ws = t.split()
    n = len(ws)
    best = [0.0] + [float("inf")] * n
    back = [0] * (n + 1)
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            w = line_w(" ".join(ws[i:j]), style, px)
            if w > MAXW:
                break
            slack = (MAXW - w) / MAXW
            c = best[i] + slack * slack * (0 if j == n else 1) + (B.brk_cost(ws, j) if j < n else 0)
            c += 1.5 if j - i == 1 and n > 1 else 0
            c += 0.8 if j < n and w < 0.5 * MAXW else 0
            c += 1.0 if j < n and w < 0.62 * MAXW else 0
            if c < best[j]:
                best[j], back[j] = c, i
    if best[n] == float("inf"):
        return None
    out, j = [], n
    while j > 0:
        out.append(" ".join(ws[back[j]:j]))
        j = back[j]
    return out[::-1]


def fit(t: str, style: str) -> tuple[int, list[str]]:
    for px in range(54, 33, -1):
        ls = wrap(t, style, px)
        if ls and len(ls) * round(px * STYLE[style][1]) <= TXT_BOT - TXT_TOP:
            return px, ls
    raise SystemExit("текст не влезает: " + t[:40])


def layer(t: str, style: str, path: Path) -> int:
    """PNG во весь кадр: текст + подложка (затемнение сверху / белые плашки). Возвращает низ текста."""
    px, ls = fit(t, style)
    fname, lh_k, st = STYLE[style]
    f = tt(fname, px)
    lh = round(px * lh_k)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = TXT_TOP
    if style == "plates":                                # как «фон» у текста в TikTok: плашки строк сливаются
        pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pl)
        for k, s in enumerate(ls):
            w = d.textlength(s, font=f)
            x0 = (W - w) / 2 - 18
            pd.rounded_rectangle((x0, y + k * lh - 6, x0 + w + 36, y + (k + 1) * lh + 4), radius=14,
                                 fill=(255, 255, 255, 246))
        img.alpha_composite(pl)
        for k, s in enumerate(ls):
            w = d.textlength(s, font=f)
            d.text(((W - w) / 2, y + k * lh + lh * 0.08), s, font=f, fill=(12, 12, 12))
        out = img
    else:
        for k, s in enumerate(ls):
            w = d.textlength(s, font=f)
            d.text(((W - w) / 2, y + k * lh), s, font=f, fill=(255, 255, 255), stroke_width=st, stroke_fill=(0, 0, 0))
        out = (add_shadow(img, blur=7, opacity=0.6, offset=(0, 3), grow=2, pad=0) if st else
               add_shadow(img, blur=6, opacity=0.9, offset=(0, 3), grow=3, pad=0))
    bot = y + len(ls) * lh
    if bad := check_overlay(out):
        raise SystemExit(f"текст вне безопасной зоны: {bad}")
    if style != "plates":                                # мягкое затемнение под текстом (небо яркое)
        a0 = 0.50 if st == 0 else 0.30
        yy = np.arange(H, dtype=np.float32)
        al = np.clip(1 - (yy - (bot - 60)) / 220, 0, 1) * a0
        g = np.zeros((H, W, 4), np.uint8)
        g[..., 3] = (al * 255).astype(np.uint8)[:, None]
        base = Image.fromarray(g, "RGBA")
        base.alpha_composite(out)
        out = base
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path, compress_level=1)
    return bot


def snow_video(path: Path, seed: int = 2424) -> None:
    """Лёгкий снег 12 с (белые хлопья на чёрном, накладывается «экраном»): три слоя глубины, мягкие края."""
    if path.exists():
        return
    rng = np.random.default_rng(seed)
    n = 170
    sx, sy = rng.uniform(0, W, n), rng.uniform(-H, H, n)
    depth = rng.choice([0.45, 0.7, 1.0], n, p=[0.45, 0.35, 0.2])
    r = depth * rng.uniform(2.2, 4.2, n)
    vy = depth * rng.uniform(90, 150, n)                 # px/с
    ph, amp = rng.uniform(0, 6.28, n), rng.uniform(8, 26, n)
    br = (110 + 120 * depth).astype(int)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W // 2}x{H // 2}",
                          "-r", str(FPS), "-i", "-", "-vf", f"scale={W}:{H}:flags=bicubic,format=yuv420p",
                          "-c:v", "libx264", "-crf", "16", "-preset", "fast", str(path)], stdin=subprocess.PIPE)
    for i in range(NF):
        t = i / FPS
        im = Image.new("L", (W // 2, H // 2), 0)
        d = ImageDraw.Draw(im)
        y = (sy + vy * t) % (2 * H) - H / 2
        x = sx + amp * np.sin(ph + t * 0.9)
        for k in range(n):
            if 0 <= y[k] < H:
                cx, cy, rr = x[k] / 2, y[k] / 2, r[k] / 2
                d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=int(br[k]))
        p.stdin.write(im.filter(ImageFilter.GaussianBlur(0.8)).tobytes())
    p.stdin.close()
    assert p.wait() == 0


def geom(cw: int, ch: int, z: float, fx: float, fy: float) -> tuple[int, int, int, int]:
    """Кроп исходника под 9:16 с зумом z (1 = заполнить кадр) и положением окна fx/fy ∈ [0,1]."""
    base = min(cw / W, ch / H)                           # «заполнить»
    w = int(W * base / z) // 2 * 2
    h = int(H * base / z) // 2 * 2
    return w, h, int((cw - w) * fx) // 2 * 2, int((ch - h) * fy) // 2 * 2


def render(v: dict, dest: Path) -> None:
    dur_s, cw, ch, lufs = CLIPS[v["kind"]][v["clip"]]
    w, h, x, y = geom(cw, ch, v["z"], v["fx"], v["fy"])
    png = WORK / "layers" / f"{v['kind']}{v['k']}_{v['style']}.png"
    layer(TEXTS[v["kind"]][v["k"]], v["style"], png)
    snow = WORK / "snow_v1.mp4"
    if v["snow"]:
        snow_video(snow)
    ins = ["-ss", f"{v['ss']:.2f}", "-t", f"{DUR + 0.5:.2f}", "-i", str(SRC / v["clip"]), "-i", str(png),
           "-ss", f"{v['mss']:.2f}", "-i", str(v["music"])]
    if v["snow"]:
        ins += ["-i", str(snow)]
    fc = (f"[0:v]fps={FPS},crop={w}:{h}:{x}:{y},scale={W}:{H}:flags=lanczos,setsar=1,"
          f"eq=contrast={v['con']:.3f}:saturation={v['sat']:.3f}:brightness={v['bri']:.3f},format=yuv420p[b];")
    if v["snow"]:
        fc += "[3:v]format=yuv420p,setsar=1[s];[b][s]blend=c0_mode=screen:c0_opacity=0.85:c1_mode=normal:c2_mode=normal,format=yuv420p[b2];"
        fc += "[b2][1:v]overlay=0:0:format=auto,format=yuv420p[v];"
    else:
        fc += "[b][1:v]overlay=0:0:format=auto,format=yuv420p[v];"
    # только музыка: в части исходников клиента уже есть своя песня (t3 — «как будто 2 песни играют», юзер 18.12)
    fc += (f"[2:a]aresample=48000,{B.afx(DUR)},{B.loud(str(v['music']), v['mss'], DUR)},"
           f"afade=t=out:st={DUR - 0.5}:d=0.5,atrim=0:{DUR}[a]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                        "-frames:v", str(NF), "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
                        *G.CLEAN, str(tmp)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-600:]
    bad, _ = B.checks(tmp)
    if bad:
        raise RuntimeError(f"{dest.name}: брак {bad[:5]}")
    tmp.replace(dest)


TESTS = [  # (вид, история, исходник, стиль, снег)
    ("moto", 0, "62E7E894-420E-4217-9AF6-3BF52096F3E7.MOV", "native", True),
    ("moto", 1, "IMG_2989.MOV", "outline", False),
    ("moto", 4, "ABD0F60D-DFE3-4416-8E70-FD706ABEB1B9.MOV", "outline", True),
    ("car", 0, "64D897F9-2C10-46B7-87EC-3C2823D3EF48.MOV", "native", True),
    ("car", 8, "C22C170D-BFC3-4F18-9F67-29B94990960C.MOV", "native", False),
    ("car", 10, "IMG_0135.MOV", "outline", False),
]


def test() -> int:
    from concurrent.futures import ThreadPoolExecutor
    out = WORK / "test_v1"
    out.mkdir(parents=True, exist_ok=True)
    snow_video(WORK / "snow_v1.mp4")
    rng = random.Random(2424)
    jobs = []
    for i, (kind, k, clip, style, snow) in enumerate(TESTS, 1):
        dur_s = CLIPS[kind][clip][0]
        mus = MUSIC["TT"][i % len(MUSIC["TT"])]
        v = dict(kind=kind, k=k, clip=clip, style=style, snow=snow, ss=rng.uniform(0.3, max(0.4, dur_s - DUR - 0.6)),
                 z=rng.uniform(1.0, 1.12), fx=rng.uniform(0.3, 0.7), fy=rng.uniform(0.3, 0.7),
                 con=rng.uniform(1.03, 1.08), sat=rng.uniform(1.05, 1.15), bri=rng.uniform(-0.02, 0.01),
                 music=mus, mss=rng.uniform(5, 25))
        jobs.append((v, out / f"2424_t{i}_{kind}{k + 1}_{style}{'_snow' if snow else ''}.mp4"))
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda a: render(*a), jobs))
    ims = []
    for _, p in jobs:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "4", "-i", str(p), "-frames:v", "1", "-vf", "scale=360:640",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        ims.append(Image.frombytes("RGB", (360, 640), raw))
    sheet = Image.new("RGB", (360 * len(ims), 640))
    for i, im in enumerate(ims):
        sheet.paste(im, (i * 360, 0))
    sheet.save(out / "sheet.jpg", quality=88)
    print(out)
    return 0


OUT = ROOT / "output" / "2424_rever_notion_19"


def windows(d: float, n: int) -> list[float]:
    """n стартов по клипу длиной d: при d ≥ 12n + 0,2 куски не пересекаются, иначе — равномерно (повтор кадров)."""
    if n == 1:
        return [max(0.1, (d - DUR) / 2)]
    step = (d - 0.2 - DUR) / (n - 1)
    return [0.1 + i * step for i in range(n)]


def plan_all() -> list[tuple[dict, Path]]:
    """19 роликов = 19 текстов ТЗ, по одному. Мото: у каждого текста свой непоказанный кусок (11 кусков на 7 текстов).
    Машина: 3 клипа ≈ 53 с на 12 текстов — юзер 18.12 «пофиг переиспользуй»: по 4 текста на клип, разные начало,
    окно кадра и зум (зеркала нет — на приборке цифры), чередуются оформление и снег."""
    rng = random.Random(24240)
    moto_pick = [("62E7E894-420E-4217-9AF6-3BF52096F3E7.MOV", 0), ("IMG_2989.MOV", 0), ("ABD0F60D-DFE3-4416-8E70-FD706ABEB1B9.MOV", 0),
                  ("IMG_1313.MOV", 1), ("62E7E894-420E-4217-9AF6-3BF52096F3E7.MOV", 2), ("IMG_2277.MOV", 0), ("IMG_2989.MOV", 1)]
    nwin = {c: int((CLIPS["moto"][c][0] - 0.2) // DUR) for c in CLIPS["moto"]}
    jobs = []
    for k, (clip, wi) in enumerate(moto_pick):
        jobs.append(("moto", k, clip, windows(CLIPS["moto"][clip][0], nwin[clip])[wi], rng.uniform(1.0, 1.15)))
    cars = list(CLIPS["car"])
    zs = (1.0, 1.12, 1.24, 1.06)
    for k in range(12):
        clip = cars[k % 3]
        j = k // 3
        jobs.append(("car", k, clip, windows(CLIPS["car"][clip][0], 4)[(j + k % 3) % 4], zs[j]))
    out = []
    for i, (kind, k, clip, ss, z) in enumerate(jobs):
        style = ("native", "outline")[i % 2]
        snow = (i // 2) % 2 == 0
        fx, fy = ((0.5, 0.5) if z < 1.03 else (rng.choice((0.2, 0.5, 0.8)), rng.choice((0.3, 0.6))))
        v = dict(kind=kind, k=k, clip=clip, style=style, snow=snow, ss=ss, z=z, fx=fx, fy=fy,
                 con=rng.uniform(1.03, 1.08), sat=rng.uniform(1.05, 1.15), bri=rng.uniform(-0.02, 0.01),
                 music=MUSIC["TT"][i % len(MUSIC["TT"])], mss=rng.uniform(5, 25))
        brand = "rever" if kind == "moto" else "notion"
        out.append((v, OUT / f"2424_{brand}_{k + 1:02d}.mp4"))
    return out


def build_all() -> int:
    from concurrent.futures import ThreadPoolExecutor
    OUT.mkdir(parents=True, exist_ok=True)
    snow_video(WORK / "snow_v1.mp4")
    jobs = [j for j in plan_all() if not j[1].exists()]
    for v, d in plan_all():
        print(d.name, v["clip"][:8], f"ss {v['ss']:.1f} z {v['z']:.2f} {v['style']}{' snow' if v['snow'] else ''}")
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda a: render(*a), jobs))
    print("готово", len(list(OUT.glob("*.mp4"))))
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    return test() if a.test else build_all() if a.all else 0


if __name__ == "__main__":
    raise SystemExit(main())
