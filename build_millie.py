#!/usr/bin/env python3
"""Millie Moon (Clip Influence, «памперс») — 200 единиц: 100 видео + 100 каруселей. Сначала тесты разных форматов.

Бриф (Guidelines + Strategy, Drive «Millie Moon Content»): Luxury Diaper Cake как ПОДАРОК — спокойно, тепло, без заявлений
о свойствах, рейтингов и чужих брендов; торт в первые 1–2 с, финал на целом торте (лучше с совой); текста минимум,
US English без ошибок; 9:16; ~6 с (ASMR длиннее можно); звук — ASMR или спокойная музыка; карусели — только из их фото;
подпись: @mymilliemoon + CTA + #milliemoon. AI-видео нельзя — только их клипы (downloads/millie_moon/drive).

  python build_millie.py --test     → output/_work/millie/test: 7 видео + 3 карусели + лист
"""
from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

WORK = ROOT / "output" / "_work" / "millie"
IDX = json.loads((WORK / "sheets" / "index.json").read_text(encoding="utf-8"))
STILLS = ROOT / "downloads" / "millie_moon" / "stills"
FONT = ROOT / "assets" / "fonts" / "CormorantGaramond-VF.ttf"
W, H, FPS = 1080, 1920, 30
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
MUSIC = {"piano": NOCID / "piano_508963.mp3", "acoustic": NOCID / "warm_acoustic_232912.mp3",
         "autumn": ROOT / "downloads" / "junes_journey_5" / "music" / "autumn_piano_621532.mp3",
         "jazz": ROOT / "downloads" / "junes_journey_5" / "music" / "chillhop_jazz_coffee_552792.mp3"}


def clip(k: str) -> Path:
    return Path(IDX[k]["path"])


def font(px: int, weight: str = "SemiBold") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), px)
    f.set_variation_by_name(weight)
    return f


NAVY = (28, 41, 66, 255)                     # тёмно-синий бренда (лента/логотип) — для светлого фона


def text_layer(lines: list[str], px: int, cy: int, size=(W, H), weight="SemiBold", italic_last=False,
               dark: bool = False) -> Image.Image:
    """Cormorant по центру (мягкий люкс: без плашек и обводки). Светлый фон → тёмно-синий текст с мягким светлым
    ореолом; тёмный → белый с мягкой тенью."""
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lh = int(px * 1.12)
    y = cy - lh * len(lines) // 2
    for i, ln in enumerate(lines):
        f = font(px if not (italic_last and i == len(lines) - 1) else int(px * 0.8), weight)
        w = d.textlength(ln, font=f)
        d.text(((size[0] - w) / 2, y), ln, font=f, fill=NAVY if dark else (255, 255, 255, 255))
        y += lh
    if size == (W, H) and (bad := check_overlay(img)):
        raise SystemExit(f"текст вне безопасной зоны: {lines} {bad}")
    if dark:                                         # светлый ореол вместо тени
        from PIL import ImageFilter
        a = img.split()[3].filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(10))
        glow = Image.new("RGBA", size, (255, 255, 255, 0))
        glow.putalpha(a.point(lambda v: int(v * 0.55)))
        return Image.alpha_composite(glow, img)
    return add_shadow(img, blur=8, opacity=0.6, offset=(0, 3), grow=2, pad=0)


def lum_at(path: Path, t: float, cy: int, half: int = 170) -> float:
    """Средняя яркость фона в полосе текста (x 140–940, cy±half) кадра клипа в момент t."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1", "-vf",
                          f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},scale=108:192,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(192, 108)
    return float(a[max(0, (cy - half) // 10):(cy + half) // 10, 14:94].mean())


# ---------------- видео: (клип, начало, длительность, наезд) + тексты (строки, с, по, cy) + звук ----------------
VIDEOS = {
    "v1_won_the_shower": dict(
        shots=[("v11", 0.3, 1.3, None), ("v05", 0.5, 2.2, None), ("v08", 0.4, 1.8, None), ("v17", 0.3, 1.9, None)],
        texts=[(["POV: you just won", "the baby shower"], 0.0, 3.4, 400)], music="piano",
        caption="POV: you just won the baby shower 🤍 Save this for the next one on your list. @mymilliemoon"),
    "v2_look_closer": dict(
        shots=[("v27", 8.6, 1.6, None), ("v25", 16.4, 1.4, None), ("v05", 0.3, 2.4, "pull"), ("v28", 18.6, 1.6, None)],
        texts=[(["This isn’t a cake."], 0.0, 1.6, 420), (["This isn’t a cake.", "Look closer."], 1.6, 3.0, 420)],
        music="acoustic",
        caption="This isn’t a cake. Look closer 👀 The Millie Moon Luxury Diaper Cake — the cutest baby shower gift. Send this to the friend who’s having a baby. @mymilliemoon"),
    "v3_wait_for_owl": dict(
        shots=[("v05", 0.2, 1.8, None), ("v06", 0.3, 1.5, None), ("v07", 0.3, 1.3, None), ("v08", 0.2, 2.4, None)],
        texts=[(["Wait for the owl"], 0.0, 2.6, 400)], music="autumn",
        caption="Wait for the owl 🦉 The Millie Moon Diaper Cake comes with an owl plushie and three storybooks. Gift guide for the mom-to-be. @mymilliemoon"),
    "v4_three_tiers": dict(
        shots=[("v20", 4.6, 2.4, None), ("v04", 0.2, 2.0, None), ("v08", 0.4, 2.6, None)],
        texts=[(["Three tiers,"], 0.0, 2.4, 400), (["Three tiers,", "50 diapers,"], 2.4, 4.4, 400),
               (["Three tiers,", "50 diapers,", "one very cute owl"], 4.4, 7.0, 420)], music="jazz",
        caption="Three tiers, 50 diapers, one very cute owl 🤍 Have a baby shower this season? Save this. @mymilliemoon"),
    "v5_send_to_friend": dict(
        shots=[("v09", 0.3, 2.2, None), ("v09", 6.3, 1.8, None), ("v09", 8.2, 2.0, None), ("v05", 0.5, 1.4, None)],
        texts=[(["Send this to the friend", "who’s having a baby"], 0.0, 3.4, 400)], music="acoustic",
        caption="Send this to the friend who’s having a baby 🎀 Millie Moon Luxury Diaper Cake = the gift everyone asks about. @mymilliemoon"),
    "v6_asmr_unboxing": dict(
        shots=[("v15", 2.8, 4.2, None), ("v15", 23.0, 3.6, None), ("v15", 33.5, 4.4, None)],
        texts=[(["Unboxing a diaper cake,", "slowly"], 0.0, 2.6, 400)], music=None,
        caption="Unboxing a diaper cake, slowly 🤍 What’s inside the Millie Moon diaper cake: three tiers, wipes, an owl plushie and storybooks. Save this. @mymilliemoon"),
    "v7_save_this": dict(
        shots=[("v17", 0.2, 2.0, None), ("v18", 0.3, 2.4, None), ("v14", 1.0, 2.2, None)],
        texts=[(["Have a baby shower", "this season?"], 0.0, 3.0, 400), (["Save this"], 3.0, 6.6, 400)], music="piano",
        caption="Have a baby shower this season? Save this 🧺 The Millie Moon Luxury Diaper Cake makes the sweetest new baby gift. @mymilliemoon"),
}


def render_video(name: str, spec: dict, out: Path) -> Path:
    shots, texts = spec["shots"], spec["texts"]
    dur = sum(s[2] for s in shots)
    ins, fc, labs = [], "", ""
    for i, (k, t, d, fx) in enumerate(shots):
        ins += ["-ss", f"{t:.2f}", "-t", f"{d + 0.3:.2f}", "-i", str(clip(k))]
        nf = int(round(d * FPS))
        zoom = ("scale=1458:2592,zoompan=z='1.35-0.35*min(on/45\\,1)':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"s={W}x{H}:fps={FPS}," if fx == "pull" else "")
        fc += (f"[{i}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,{zoom}"
               f"tpad=stop_mode=clone:stop_duration=0.3,trim=end_frame={nf},setpts=PTS-STARTPTS,format=yuv420p[s{i}];")
        labs += f"[s{i}]"
    n = len(shots)
    fc += f"{labs}concat=n={n}:v=1:a=0[bg];"
    cur = "bg"
    for j, (lines, a, b, cy) in enumerate(texts):
        png = WORK / "test" / f"{name}_t{j}.png"
        lums, t0 = [], 0.0
        for k, st, d, _ in shots:
            if t0 < b and t0 + d > a:
                lums.append(lum_at(clip(k), st + max(0.0, a - t0) + 0.2, cy))
            t0 += d
        text_layer(lines, 80, cy, dark=sum(lums) / len(lums) > 150).save(png)
        ins += ["-i", str(png)]
        fc += f"[{cur}][{n + j}:v]overlay=0:0:enable='between(t,{a:.2f},{b - 0.01:.2f})'[o{j}];"
        cur = f"o{j}"
    if spec["music"]:
        ins += ["-ss", "8", "-i", str(MUSIC[spec["music"]])]
        aid = f"{n + len(texts)}:a"
    else:                                              # ASMR: живой звук кадров
        aid = None
        fc += "".join(f"[{i}:a]atrim=0:{shots[i][2]:.2f},asetpts=PTS-STARTPTS[a{i}];" for i in range(n))
        fc += "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[araw];"
    src = f"[{aid}]" if aid else "[araw]"
    fc += (f"[{cur}]null[v];{src}atrim=0:{dur:.2f},asetpts=PTS-STARTPTS,afade=t=in:d=0.3,afade=t=out:st={dur - 0.6:.2f}:d=0.6,"
           f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                    "-t", f"{dur:.2f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(out)],
                   check=True)
    return out


# ---------------- карусели 3:4 из их фото ----------------
CW, CH = 1080, 1440


def fit(path: Path, fy: float = 0.5) -> Image.Image:
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return ImageOps.fit(im, (CW, CH), Image.LANCZOS, centering=(0.5, fy))


CAROUSELS = {
    "c1_gift_guide": [("IMG_2279_2.jpg", ["Gift guide", "for the mom-to-be"], 0.18, 0.5),
                      ("IMG_2286_2.jpg", ["a three-tier diaper cake"], 0.14, 0.55),
                      ("IMG_2288_2.jpg", ["an owl plushie"], 0.14, 0.5),
                      ("IMG_2263_2.jpg", ["storybooks + wipes"], 0.14, 0.5),
                      ("IMG_2258.jpg", ["all in one gift box"], 0.14, 0.45),
                      ("MIL_DC_NPD-4.jpg", ["Save this for", "the next baby shower"], 0.16, 0.6)],
    "c2_whats_inside": [("MIL_DC_NPD-4.jpg", ["What’s inside the", "Millie Moon diaper cake"], 0.16, 0.6),
                        ("IMG_2286_2.jpg", ["3 tiers"], 0.14, 0.55), ("IMG_2350.jpg", ["50 diapers"], 0.14, 0.55),
                        ("IMG_2289_2.jpg", ["wipes"], 0.14, 0.55), ("IMG_2288_2.jpg", ["1 owl plushie"], 0.14, 0.5),
                        ("IMG_2322.jpg", ["3 storybooks"], 0.14, 0.55)],
    "c3_not_a_onesie": [("IMG_2371.jpg", ["Baby shower gift", "that isn’t another onesie"], 0.16, 0.6),
                        ("IMG_2350.jpg", [], 0, 0.55), ("IMG_2322.jpg", [], 0, 0.55),
                        ("MIL_NPD-20.jpg", ["Send this to the friend", "who’s having a baby"], 0.14, 0.5)],
}


def render_carousel(name: str, slides: list, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    outs = []
    for i, (f, lines, cyf, fy) in enumerate(slides, 1):
        im = fit(STILLS / f, fy).convert("RGBA")
        if lines:
            import numpy as np
            cy = int(CH * max(cyf, 0.12))
            g = np.asarray(im.convert("L"))[max(0, cy - 120):cy + 120, 180:900]
            lay = text_layer(lines, 76 if i == 1 else 66, cy, size=(CW, CH), dark=float(g.mean()) > 150)
            im = Image.alpha_composite(im, lay)
        p = out_dir / f"{i:02d}.jpg"
        im.convert("RGB").save(p, quality=93)
        outs.append(p)
    return outs


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(7) as ex:
        vids = list(ex.map(lambda kv: render_video(kv[0], kv[1], out / f"millie_{kv[0]}.mp4"), VIDEOS.items()))
    cars = {k: render_carousel(k, v, out / f"millie_{k}") for k, v in CAROUSELS.items()}
    (out / "captions.txt").write_text("\n\n".join(f"{k}: {v['caption']} #milliemoon #diapercake #babyshowergift "
                                                  f"#babyshower #newbabygift #giftideas" for k, v in VIDEOS.items()),
                                      encoding="utf-8")
    for v in vids:
        print(v.name, subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(v)],
                                     capture_output=True, text=True).stdout.strip())
    for k, ps in cars.items():
        print(k, len(ps))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
