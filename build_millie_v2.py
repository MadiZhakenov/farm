#!/usr/bin/env python3
"""Millie Moon, заход 2 (юзер 27.11: «невиральный говно контент — кто ЦА и как получить их внимание»).

ЦА: женщины 22–40 из США — гостьи бейби-шауэров (подруги, сёстры, коллеги, будущие тёти), будущие мамы и бабушки.
Их напряжение: «что подарить, чтобы не было 15-м боди», статус «лучший подарок на столе», семейные мелочи (свекровь,
мама-будущая бабушка, сестра), милота (сова, собака). Наши данные (docs/STATS_ANALYSIS_2026-11.md): в TikTok
карусель-ИСТОРИЯ про человека в 3–20 раз сильнее видео; демо продукта без людей — 67–69 % нулей; видео — только с
живым человеком/реакцией. Правила смешного (docs/HUMOR_ATTENTION.md): безобидное нарушение между людьми, удар в
последней строке, первая секунда — уже человек/движение, «отправь подруге».

Видео: человек/реакция в кадре, 2 такта текста (завязка → удар), нативный TikTok Sans. Карусели: истории про людей на
их фото (бриф: карусели только из их стоковых фото). Всё — как подарок, без заявлений о свойствах, без других брендов.

  python build_millie_v2.py      → output/_work/millie/test2
"""
from __future__ import annotations

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_millie as M  # noqa: E402  (клипы, фото, музыка)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402
from core.text_shadow import add_shadow  # noqa: E402

OUT = M.WORK / "test2"
W, H, FPS = 1080, 1920, 30
TT = ROOT / "fonts" / "TikTokSans-SemiBold.ttf"
CW, CH = 1080, 1440


import assemble_ugc_reels as A  # noqa: E402  (эмодзи Apple в строке)
from core import renderer as R  # noqa: E402

R.TEXT_FILL, R.SHADOW_FILL, R.TEXT_SHADOW_OFFSET = (17, 17, 17, 255), (0, 0, 0, 0), (0, 0)   # чёрный текст на плашке


def tt_layer(lines: list[str], px: int, cy: int, size=(W, H), wrap=800) -> Image.Image:
    """Нативный стиль TikTok «текст на фоне»: чёрный TikTok Sans на белых скруглённых плашках по строкам (читается на
    любом фоне — светлый диван/шторы, пикник), эмодзи Apple. Переносы по смыслу (строки заданы)."""
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def widths(p):
        f = ImageFont.truetype(str(TT), p)
        return f, [A._line_width_mixed(ln, f, p, 0) for ln in lines]
    f, ws = widths(px)
    while px > 40 and max(ws) + 0.9 * px > wrap:
        px -= 2
        f, ws = widths(px)
    padx, lh = int(px * 0.45), int(px * 1.34)
    y0 = cy - lh * len(lines) // 2
    for i, w in enumerate(ws):                            # плашки (соседние слегка заходят друг на друга, как в TikTok)
        x = (size[0] - w) / 2
        d.rounded_rectangle((x - padx, y0 + i * lh - 2, x + w + padx, y0 + (i + 1) * lh + 2), radius=int(px * 0.32),
                            fill=(255, 255, 255, 255))
    for i, (ln, w) in enumerate(zip(lines, ws)):
        A._draw_line_mixed(img, d, int((size[0] - w) / 2), y0 + i * lh + int(px * 0.12), ln, f, px, 0)
    if size == (W, H) and (bad := check_overlay(img)):
        raise SystemExit(f"вне безопасной зоны: {lines} {bad}")
    return img


# (клип, начало, длит.) ; тексты (строки, с, по) — cy 430 (над лицом/тортом) ; музыка
VIDEOS = {
    "a_onesies_dessert": dict(
        shots=[("v22", 0.3, 2.6), ("v28", 15.9, 1.9), ("v22", 51.0, 2.5)],
        texts=[(["everyone at the baby shower", "brought onesies"], 0.0, 2.6), (["I brought dessert 🎂"], 2.6, 4.5),
               (["(it’s 50 diapers)"], 4.5, 7.0)], music="jazz",
        caption="everyone brought onesies, I brought dessert 🎂 the Millie Moon Luxury Diaper Cake — send this to the friend who’s having a baby @mymilliemoon"),
    "b_its_diapers_linda": dict(
        shots=[("v22", 17.4, 2.8), ("v22", 28.2, 2.0), ("v22", 52.2, 2.4)],
        texts=[(["my mother-in-law asked", "who brought the cake"], 0.0, 2.8), (["it’s diapers, Linda 😭"], 2.8, 7.2)],
        music="jazz",
        caption="it’s diapers, Linda 😭 the Millie Moon diaper cake had everyone fooled. Have a baby shower this season? Save this @mymilliemoon"),
    "c_dog_not_for_him": dict(
        shots=[("v18", 0.05, 3.9), ("v18", 4.3, 1.6), ("v18", 8.0, 2.0)],
        texts=[(["my dog when he found out", "the cake isn’t for him"], 0.0, 3.9), (["(it’s a diaper cake 🤍)"], 3.9, 7.5)],
        music="piano",
        caption="sorry buddy, this one’s for the baby 🐶🤍 Millie Moon Luxury Diaper Cake = the cutest baby shower gift. Save this @mymilliemoon"),
    "d_guess_price": dict(
        shots=[("v25", 0.4, 2.6), ("v28", 11.8, 2.2), ("v28", 20.5, 2.6)],
        texts=[(["guess how much", "this diaper cake cost 👀"], 0.0, 5.0), (["$26.99"], 5.0, 7.4, 96)], music="acoustic",
        caption="guess before you scroll 👀 the Millie Moon Luxury Diaper Cake: 3 tiers, 50 diapers, wipes, an owl plushie and 3 storybooks. Gift guide for the mom-to-be @mymilliemoon"),
    "e_fun_aunt": dict(
        shots=[("v09", 0.3, 2.2), ("v09", 6.3, 1.8), ("v09", 8.2, 2.1), ("v08", 0.3, 1.5)],
        texts=[(["tell me you’re going to be", "the fun aunt"], 0.0, 4.0), (["without telling me"], 4.0, 7.6)],
        music="acoustic",
        caption="future fun aunt behavior 🎀 tag the friend who’s having a baby. Millie Moon Luxury Diaper Cake @mymilliemoon"),
    "f_mom_owl": dict(
        shots=[("v08", 0.2, 2.4), ("v23", 18.0, 1.8), ("v15", 24.5, 2.6)],
        texts=[(["my mom hasn’t put the owl down", "since the baby shower"], 0.0, 4.2),
               (["the baby isn’t due until June"], 4.2, 6.8)], music="piano",
        caption="future grandma already has a favorite 🦉 the owl plushie comes in the Millie Moon Luxury Diaper Cake. Save this for the next baby shower @mymilliemoon"),
}


SCENES = __import__("json").loads((M.WORK / "scenes.json").read_text(encoding="utf-8"))


def in_scene(k: str, t: float, d: float) -> tuple[float, float]:
    """Кусок [t, t+d] — целиком внутри одной сцены исходника (в UGC/монтажных клипах свои склейки; кусок через склейку
    даёт мелькание чужого кадра на 2–6 кадров — «25-й кадр», юзер 27.11). Сцена короче — ближайшая подходящая."""
    c = SCENES[k]
    edges = [0.0] + c["cuts"] + [c["dur"]]
    allsc = [(a + 0.05, b - 0.05) for a, b in zip(edges, edges[1:])]
    scenes = [(a, b) for a, b in allsc if b - a >= d]
    if not scenes:                                   # нет сцены нужной длины — самая длинная, кусок короче
        a, b = max(allsc, key=lambda ab: ab[1] - ab[0])
        return round(a, 3), round(b - a, 3)
    for a, b in scenes:
        if a <= t and t + d <= b:
            return t, d
    a, b = min(scenes, key=lambda ab: min(abs(ab[0] - t), abs(ab[1] - d - t)))
    return round(min(max(t, a), b - d), 3), d


def render_video(name: str, spec: dict, out: Path) -> Path:
    shots, texts = [(k, *in_scene(k, t, d)) for k, t, d in spec["shots"]], spec["texts"]
    for (k, t0, d0), (_, t1, d1) in zip(spec["shots"], shots):
        if abs(t0 - t1) > 1e-3 or abs(d0 - d1) > 1e-3:
            print(f"  {name}: {k} {t0}+{d0} → {t1}+{d1} (склейка исходника внутри куска)", flush=True)
    dur = sum(s[2] for s in shots)
    ins, fc, labs = [], "", ""
    for i, (k, t, d) in enumerate(shots):
        ins += ["-ss", f"{t:.2f}", "-t", f"{d + 0.3:.2f}", "-i", str(M.clip(k))]
        fc += (f"[{i}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
               f"tpad=stop_mode=clone:stop_duration=0.3,trim=end_frame={int(round(d * FPS))},setpts=PTS-STARTPTS,"
               f"format=yuv420p[s{i}];")
        labs += f"[s{i}]"
    n = len(shots)
    fc += f"{labs}concat=n={n}:v=1:a=0[bg];"
    cur = "bg"
    for j, (lines, a, b, *px) in enumerate(texts):
        png = OUT / f"{name}_t{j}.png"
        tt_layer(lines, px[0] if px else 58, 430).save(png)
        ins += ["-i", str(png)]
        fc += f"[{cur}][{n + j}:v]overlay=0:0:enable='between(t,{a:.2f},{min(b, dur) - 0.01:.2f})'[o{j}];"
        cur = f"o{j}"
    ins += ["-ss", "8", "-i", str(M.MUSIC[spec["music"]])]
    fc += (f"[{cur}]null[v];[{n + len(texts)}:a]atrim=0:{dur:.2f},asetpts=PTS-STARTPTS,afade=t=in:d=0.2,"
           f"afade=t=out:st={dur - 0.6:.2f}:d=0.6,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                    "-t", f"{dur:.2f}", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(out)],
                   check=True)
    return out


# ---------------- карусели-истории на их фото ----------------
STORIES = {
    "s1_sister_banned_onesies": [
        ("IMG_2371.jpg", ["my sister banned onesies", "at her baby shower 😭"], 0.55),
        ("MIL_NPD-20.jpg", ["so I showed up with this"], 0.5),
        ("IMG_2286_2.jpg", ["half the guests thought", "it was the actual cake"], 0.55),
        ("IMG_2350.jpg", ["it’s 50 diapers"], 0.55),
        ("IMG_2288_2.jpg", ["she named the owl", "before she named the baby"], 0.5),
        ("MIL_DC_NPD-4.jpg", ["send this to the friend", "who’s having a baby"], 0.6)],
    "s2_mom_took_the_owl": [
        ("IMG_2279_2.jpg", ["I got my sister a diaper cake", "for her baby shower"], 0.5),
        ("IMG_2288_2.jpg", ["my mom took the owl", "“just to hold it”"], 0.5),
        ("IMG_2322.jpg", ["that was three days ago"], 0.55),
        ("IMG_2263_2.jpg", ["now she reads it", "the storybooks"], 0.5),
        ("MIL_DC_NPD-3.jpg", ["the baby isn’t due", "until June"], 0.6),
        ("IMG_2258.jpg", ["save this for", "the next baby shower 🤍"], 0.45)],
    "s3_office_shower": [
        ("MIL_DC_NPD-2.jpg", ["my coworker said", "“just get something small”", "for the office baby shower"], 0.5),
        ("IMG_2258.jpg", ["so I got this"], 0.45),
        ("IMG_2286_2.jpg", ["three tiers"], 0.55),
        ("IMG_2289_2.jpg", ["wipes"], 0.55),
        ("IMG_2288_2.jpg", ["and one very cute owl"], 0.5),
        ("IMG_2279_2.jpg", ["now the whole office", "wants to know who brought it"], 0.5),
        ("MIL_DC_NPD-4.jpg", ["gift guide for the mom-to-be:", "save this"], 0.6)],
}


def render_story(name: str, slides: list) -> Path:
    d = OUT / f"millie_{name}"
    d.mkdir(parents=True, exist_ok=True)
    for i, (f, lines, fy) in enumerate(slides, 1):
        im = ImageOps.fit(ImageOps.exif_transpose(Image.open(M.STILLS / f)).convert("RGB"), (CW, CH), Image.LANCZOS,
                          centering=(0.5, fy)).convert("RGBA")
        lay = tt_layer(lines, 60 if i == 1 else 54, int(CH * 0.2), size=(CW, CH), wrap=720)
        Image.alpha_composite(im, lay).convert("RGB").save(d / f"{i:02d}.jpg", quality=93)
    return d


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as ex:
        vids = list(ex.map(lambda kv: render_video(kv[0], kv[1], OUT / f"millie_{kv[0]}.mp4"), VIDEOS.items()))
    for k, v in STORIES.items():
        render_story(k, v)
    (OUT / "captions.txt").write_text("\n\n".join(f"{k}: {v['caption']} #milliemoon #diapercake #babyshowergift "
                                                  "#babyshower #newbabygift #giftideas" for k, v in VIDEOS.items()),
                                      encoding="utf-8")
    print("\n".join(v.name for v in vids))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
