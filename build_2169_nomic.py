#!/usr/bin/env python3
"""POST-2169 OneState · мем №2 «POV: Your teammate with no mic is trying to communicate 💀💀» (США, 6 с, ONESTATE13).

Мем @mandoquando 7489867528987004215: фон — кадр игры на весь экран, по центру поверх него — вырезанные без фона герои
сцены (старик с колокольчиком и мужчина в очках), сверху подпись TikTok. У нас фон — движ OneState 1.3 (дрон над городом,
машины, улицы — 9:16 из 2560×1440), герои вырезаны из мема (RVM, output/_work/2169nomic/matte_meme.py) и стоят на том же
месте; звук мема — как в оригинале, 0–6 с. Баннер ONESTATE13 с 1 с до конца, последние 2 с — закрывающая
надпись (одна из трёх по брифу) между подписью и окном. ТЗ: 500 + 500, по 250 в папке.

  python build_2169_nomic.py --test            # 4 ролика → output/_work/2169nomic/test
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2143_ibt_genz as B  # noqa: E402
import build_2169_cortisol as C  # noqa: E402
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_box  # noqa: E402

ID, CODE = "2169", "ONESTATE13"
W, H, FPS, DUR = 1080, 1920, 30, 6.0
NF = round(DUR * FPS)
MEME = ROOT / "downloads" / ID / "meme2" / "meme.mp4"
BOX_Y, BOX_H = 656, 608                                 # герои сцены в меме: строки 656–1263
WORK = ROOT / "output" / "_work" / "2169nomic"
BOX_V, BOX_A = WORK / "meme2_box.mp4", WORK / "meme2_a.mp4"   # сцена 30 к/с с 0 с + её маска (matte_meme.py)
LAY = WORK / "layers"
BANNER = ROOT / "output" / "_work" / ID / "layers" / "banner.mov"     # плашка ONESTATE13 800×198 (из 2169)
BAN_Y, BAN_T = 1300, 1.0
FONT_P = ROOT / "fonts" / "TikTokSans" / "TikTokSans-v4.000" / "fonts" / "ttf" / "TikTokSans16pt-Bold.ttf"
CAPTION = ["POV:", "Your teammate with no mic is", "trying to communicate 💀💀"]
CLOSE = C.CLOSE                                          # «OneState — free on iOS and Android» / «Code ONESTATE13» / «your turn 👀»
RN, SRC = C.RN, C.SRC
# фон: имя → (файл, t0, t1) — движ 1.3: город с дрона, суперкары, улицы
# (Movie_1690 не берём: в записи повтор кадра каждые ~6 кадров на 30 к/с)
BACK = {"drone": (RN / "Movie_998.mp4", 0.5, 12.9), "city901": (RN / "Movie_901_f.mp4", 0.2, 14.4),
        "cars": (SRC / "Cars.mp4", 0.2, 34.2), "mansion": (RN / "Movie_900_f.mp4", 0.1, 14.2),
        "green960": (RN / "Movie_960.mp4", 0.1, 9.1)}


def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_P), px)


B.font = font


def caption(style: str) -> Image.Image:
    """Подпись мема. label — как в оригинале: белые скруглённые плашки по строкам, чёрный текст;
    outline — белый текст с чёрной обводкой (как на остальных наших роликах)."""
    px = 54
    while max(B.lw(t, px) for t in CAPTION) + 44 > 790:
        px -= 1
    lh = round(px * 1.32)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y0 = 232
    asc, desc = font(px).getmetrics()
    if style == "label":
        k = 4                                            # плашки ×4 → ровные скругления
        pl = Image.new("RGBA", (W * k, H * k), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pl)
        for i, t in enumerate(CAPTION):
            w = B.lw(t, px) + 40
            y = y0 + i * lh
            pd.rounded_rectangle([int((W - w) / 2 * k), int((y - 6) * k), int((W + w) / 2 * k), int((y + lh + 6) * k)],
                                 radius=16 * k, fill=(255, 255, 255, 255))
        img = pl.resize((W, H), Image.Resampling.LANCZOS)
        d = ImageDraw.Draw(img)
    for i, t in enumerate(CAPTION):
        w = B.lw(t, px)
        base = y0 + i * lh + (lh - asc - desc) / 2 + asc
        if style == "label":
            B.draw_line(img, d, (W - w) / 2, base, t, px, (0, 0, 0, 255))
        else:
            B.draw_line(img, d, (W - w) / 2, base, t, px, (255, 255, 255, 255), max(3, round(px * 0.075)))
    return img


def closing(i: int) -> Image.Image:
    """Закрывающая надпись последние 2 с — между подписью и окном сцены, белая с чёрной обводкой."""
    text = CLOSE[i]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if " — " in text:
        head, sub = text.split(" — ")
        for t, px, cy in ((head, 64, 528), (sub, 42, 590)):
            w = B.lw(t, px)
            B.draw_line(img, d, (W - w) / 2, cy + px * 0.36, t, px, (255, 255, 255, 255), max(3, round(px * 0.08)))
    else:
        px = 58
        w = B.lw(text, px)
        B.draw_line(img, d, (W - w) / 2, 560 + px * 0.36, text, px, (255, 255, 255, 255), 4)
    return img


def layers() -> None:
    LAY.mkdir(parents=True, exist_ok=True)
    import numpy as np                                   # низ героев (обрез окна в меме) — плавно, 28 px
    col = np.clip((BOX_H - 1 - np.arange(BOX_H)) / 28, 0, 1)
    Image.fromarray(np.tile((col[:, None] * 255).astype(np.uint8), (1, W)), "L").save(LAY / "box_fade.png")
    for st in ("label", "outline"):
        im = caption(st)
        if bad := check_box(W, H, im.getbbox()):
            raise SystemExit(f"подпись {st}: вне безопасной зоны {bad}")
        im.save(LAY / f"cap_{st}.png")
    for i in range(len(CLOSE)):
        im = closing(i)
        bb = im.getbbox()
        if bad := check_box(W, H, bb):
            raise SystemExit(f"закрывающая {i}: вне безопасной зоны {bad}")
        if bb[3] > BOX_Y - 6:
            raise SystemExit(f"закрывающая {i}: заходит на окно сцены {bb}")
        im.save(LAY / f"close{i}.png")


def dupmap(name: str) -> list[int]:
    """Кадры фона (30 к/с от t0 файла), повторяющие предыдущий, — в записи игры бывают; окна с ними не берём."""
    import json
    import numpy as np
    cache = WORK / f"dups_{name}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    src, t0, t1 = BACK[name]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i",
                          str(src), "-vf", f"fps={FPS},scale=96:96,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 96, 96).astype(np.int16)
    d = np.abs(np.diff(f, axis=0)).mean((1, 2))
    out = [int(i + 1) for i, x in enumerate(d) if x < 0.08]
    WORK.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


def ok_window(name: str, t: float) -> bool:
    src, t0, t1 = BACK[name]
    a = round((t - t0) * FPS)
    return t >= t0 and t + DUR + 0.3 <= t1 and not any(a - 1 <= k <= a + NF + 1 for k in dupmap(name))


def render(v: dict, dest: Path) -> Path:
    src, _, _ = BACK[v["back"]]
    _, sw, sh = G.probe(src)
    cw = round(sh * W / H / 2) * 2                       # 9:16 из 16:9: 810×1440
    x0 = round((sw - cw) * (0.5 + v["dx"] / 2) / 2) * 2
    ins = ["-ss", f"{v['t']:.3f}", "-t", f"{DUR + 0.4:.2f}", *G.gpu_input(src, crop=(x0, 0, cw, sh), resize=(W, H)),
           "-t", f"{DUR + 0.4:.2f}", *G.gpu_input(BOX_V), "-t", f"{DUR + 0.4:.2f}", *G.gpu_input(BOX_A),
           "-i", str(LAY / "box_fade.png"),
           "-i", str(LAY / f"cap_{v['cap']}.png"), "-i", str(LAY / f"close{v['close']}.png"), "-i", str(BANNER),
           "-t", f"{DUR:.3f}", "-i", str(MEME)]
    tail = f"trim=end_frame={NF},setpts=PTS-STARTPTS,settb=1/{FPS},setpts=N"
    fc = (f"[0:v]fps={FPS},setsar=1{',hflip' if v['flip'] else ''},{tail}[bg];"
          f"[1:v]fps={FPS},setsar=1,{tail},format=yuva420p[bx];[2:v]fps={FPS},setsar=1,{tail},format=gray[ba0];"
          f"[3:v]format=gray,loop=loop={NF}:size=1:start=0,{tail}[bf];[ba0][bf]blend=all_mode=multiply[ba];"
          f"[bx][ba]alphamerge[hero];[bg][hero]overlay=0:{BOX_Y}[v0];[v0][4:v]overlay=0:0[v1];"
          f"[6:v]setpts=PTS-STARTPTS+{BAN_T}/TB[bn];[v1][bn]overlay=140:{BAN_Y}:eof_action=pass[v2];"
          f"[v2][5:v]overlay=0:0:enable='gte(t,{DUR - 2})',format=yuv420p[v];"
          f"[7:a]asetpts=PTS-STARTPTS,afade=t=out:st={DUR - 0.25}:d=0.25,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
    dest.parent.mkdir(parents=True, exist_ok=True)
    err = ""
    for att in range(4):
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                            "-t", f"{DUR:.3f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                            *G.CLEAN, str(dest)], capture_output=True, text=True)
        err = r.stderr[-400:]
        if r.returncode == 0 and C.valid(dest):
            return dest
        dest.unlink(missing_ok=True)
        time.sleep(2 + 3 * att)
    raise RuntimeError(f"{dest.name}: не собрался: {err}")


TESTS = [dict(back="drone", t=2.0, dx=0.0, flip=False, cap="label", close=0),
         dict(back="mansion", t=2.0, dx=0.0, flip=False, cap="label", close=1),
         dict(back="cars", t=14.0, dx=0.0, flip=True, cap="outline", close=2),
         dict(back="city901", t=3.0, dx=-0.2, flip=False, cap="outline", close=0)]


def test() -> int:
    layers()
    for v in TESTS:                                      # окно фона без повторов кадров
        while not ok_window(v["back"], v["t"]):
            v["t"] = round(v["t"] + 0.5, 2)
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        f.unlink()
    jobs = [(v, out / f"2169nomic_{i + 1}_{v['back']}_{v['cap']}.mp4") for i, v in enumerate(TESTS)]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda jb: render(*jb), jobs))
    for v, d in jobs:
        print(d.name, "битых:", G.bad_frames(d), flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    return test() if a.test else 0


if __name__ == "__main__":
    raise SystemExit(main())
