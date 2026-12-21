#!/usr/bin/env python3
"""1813 Idle Bank Tycoon «wtf is this mobile game ad» (ТЗ 26.11): 500 TT + 500 YT, 15–20 с, 1080×1920 30 к/с.

Исходники — 5 реклам клиента (downloads/1813/raw/x/IBT_WTF_2A_*): реакции людей вырезаны (в начале до кадра 51,
в конце — после зелёной концовки IDLE BANK TYCOON). Реклама уменьшена ×0,88 и прижата вниз; сверху — тёмная полоса
с белой TikTok-плашкой (как у клиента в 2B заголовок над рекламой, но без размытых полос), заголовки рекламы видны.

  A — «одна плашка»: реклама с первой секунды, сверху одна плашка (тексты ТЗ дословно) весь ролик.
  B — по рефу (vt.tiktok ZSs8qB5Yn): 3,5 с рекламы + «another stupid ad 🫠» → мем «Wait…» (needle rip) → 4,5 с рекламы →
      мем-кот с часами + «wait some more» → (пропуск вперёд) конец рекламы с концовкой → мем «NO WAY MAN» (boom).
Звук: звук рекламы + забавная подложка (noCID, без «детских»), мемы — свои эффекты. Трендовый звук клиент добавит сам.

  python build_1813_ibt_wtf.py --test
  python build_1813_ibt_wtf.py --batch --tt 500 --yt 500 --jobs 10
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1797_ibt as I  # noqa: E402  (белая TikTok-плашка с эмодзи, звук)
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
D = ROOT / "downloads" / "1813"
WORK = ROOT / "output" / "_work" / "1813"
FOLDER = {"TT": "1813_kolibri_wtf_TT_500", "YT": "1813_kolibri_wtf_YT_500"}
# юзер 26.11: сверху тёмная полоса под плашку (230), реклама на всю ширину без уменьшения и без боковых рамок —
# опущена на 230, ровно столько же срезано у неё снизу (заголовки рекламы под плашкой, не перекрыты)
BAND = 230                                                   # чёрные полосы сверху и снизу (юзер 26.11)
AW, AH = W, H - 2 * BAND
AX, AY = 0, BAND
CROP_Y = 60                                                  # из рекламы: верх −60 (её заголовки целы), остальное — снизу
PLATE_Y = 200
BG = "0x0b0b10"
# чистые рекламы: (файл, старт = после реакции, начало игры, начало концовки, конец концовки = начало реакции) — кадры
ADS = {
    "Ad1": ("IBT_WTF_2A_01_Ad1_wtf.mp4", 51, 412, 555, 615),
    "Ad2": ("IBT_WTF_2A_03_Ad2_grandpaPigeon.mp4", 51, 554, 743, 803),
    "Ad3": ("IBT_WTF_2A_05_Ad3_goose.mp4", 51, 570, 768, 828),
    "Ad4": ("IBT_WTF_2A_07_Ad4_potatoCEO.mp4", 51, 425, 569, 629),
    "Ad5": ("IBT_WTF_2A_09_Ad5_atm.mp4", 51, 489, 639, 699),
}
TEXTS = [
    ["man what is this game", "😭😭😭"],
    ["The game your friend", "begs you to play 🤡"],
    ["OMG TF IS", "THIS GAME….."],
    ["Genuinely wtf is", "this game bro…☠️"],
    ["rate this ad 1-10"],
    ["what could this", "mobile game ad", "possibly be about 🥀"],
    ["mobile game ads", "have lost their minds"],
    ["“bro i found the game”", "the game… 💀"],
    ["POV game ads 😭😭"],
]
B_TEXT = ["another stupid ad 🫠"]
MEMES = [D / "memes" / "meme1.png", D / "memes" / "meme2.jpg", D / "memes" / "meme3.jpg"]
SFX = {0: ROOT / "downloads" / "matryoshka" / "sfx_meme" / "needlerip_100415.mp3",
       2: ROOT / "downloads" / "matryoshka" / "sfx_meme" / "boom_392646.mp3"}
BOOM = ROOT / "downloads" / "matryoshka" / "sfx_meme" / "boom_392646.mp3"
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
BEDS = [NOCID / f for f in ("funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3", "hiphop90s_617537.mp3",
                            "hiphop_525029.mp3")]
MAX_NF = 600                                                 # 20 с
M1, M2, M3 = 33, 45, 42                                      # длины мемов в кадрах


# ---------------- слои ----------------
def plate_png(lines: list[str], px: int) -> tuple[Path, int, int]:
    d = WORK / "plates"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{abs(hash(tuple(lines))) % 10 ** 10}_{px}.png"
    if not p.exists():
        im = I.plate_layer(lines, px)
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.alpha_composite(im, ((W - im.width) // 2, PLATE_Y))
        if bad := check_overlay(full):
            raise SystemExit(f"плашка вне безопасной зоны: {lines} {bad}")
        im.save(p)
    with Image.open(p) as im:
        return p, im.width, im.height


def outline_png(lines: list[str], px: int) -> tuple[Path, int, int]:
    """Белый текст с тонкой чёрной обводкой (≈7 % кегля, обводка шрифта) + мягкая тень — юзер 26.11."""
    from PIL import ImageFilter
    d = WORK / "outline2"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{abs(hash(tuple(lines))) % 10 ** 10}_{px}.png"
    if not p.exists():
        while px > 40 and max(I.line_w(I.font(px), ln) for ln in lines) > 760:
            px -= 2
        f = I.font(px)
        asc, desc = f.getmetrics()
        adv = round(px * 1.16)
        tw = max(I.line_w(f, ln) for ln in lines)
        th = adv * (len(lines) - 1) + asc + desc
        sw = max(3, round(px * 0.07))
        pad = sw + 14
        img = Image.new("RGBA", (round(tw) + 2 * pad, th + 2 * pad), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        for i, ln in enumerate(lines):
            x = img.width / 2 - I.line_w(f, ln) / 2
            base = pad + i * adv + asc
            for e, t in I.runs(ln):
                if e:
                    img.alpha_composite(I.emoji_img(t, px), (round(x + px * 0.05), round(base - px * 0.84)))
                    x += px * 1.1
                else:
                    dr.text((x, base), t, font=f, anchor="ls", fill=(255, 255, 255, 255), stroke_width=sw,
                            stroke_fill=(0, 0, 0, 255))
                    x += f.getlength(t)
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sh.putalpha(img.getchannel("A").point(lambda v: v * 110 // 255).filter(ImageFilter.GaussianBlur(6)))
        out = Image.new("RGBA", img.size, (0, 0, 0, 0))
        out.alpha_composite(sh, (0, 4))
        out.alpha_composite(img)
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.alpha_composite(out, ((W - out.width) // 2, PLATE_Y))
        if bad := check_overlay(full):
            raise SystemExit(f"текст вне безопасной зоны: {lines} {bad}")
        out.save(p)
    with Image.open(p) as im:
        return p, im.width, im.height


def slim_plate(lines: list[str], px: int) -> tuple[Path, int, int]:
    """Белая TikTok-плашка потоньше (юзер 26.11: «в тот раз слишком толстая»): меньше поля, мягкая тень."""
    from PIL import ImageFilter
    d = WORK / "slim"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{abs(hash(tuple(lines))) % 10 ** 10}_{px}.png"
    if not p.exists():
        while px > 40 and max(I.line_w(I.font(px), ln) for ln in lines) > 760:
            px -= 2
        f = I.font(px)
        asc, desc = f.getmetrics()
        adv = round(px * 1.12)
        tw = max(I.line_w(f, ln) for ln in lines)
        th = adv * (len(lines) - 1) + asc + desc
        padx, pady, r = round(px * 0.4), round(px * 0.16), round(px * 0.3)
        bw, bh = round(tw + 2 * padx), round(th + 2 * pady)
        img = Image.new("RGBA", (bw + 30, bh + 34), (0, 0, 0, 0))
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((15, 19, 15 + bw, 19 + bh), radius=r, fill=(0, 0, 0, 60))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(7)))
        ImageDraw.Draw(img).rounded_rectangle((15, 15, 15 + bw, 15 + bh), radius=r, fill=(255, 255, 255, 252))
        for i, ln in enumerate(lines):
            I.draw_line(img, 15 + bw / 2, 15 + pady + i * adv + asc - round(px * 0.04), ln, f, (14, 14, 14, 255))
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.alpha_composite(img, ((W - img.width) // 2, PLATE_Y))
        if bad := check_overlay(full):
            raise SystemExit(f"плашка вне безопасной зоны: {lines} {bad}")
        img.save(p)
    with Image.open(p) as im:
        return p, im.width, im.height


CARD_W = 620                                                   # мем-карточка поверх рекламы
CARD_CY = 1020


def meme_card(k: int) -> tuple[Path, int, int, int]:
    """Кадры появления мем-карточки (белая рамка, тень, «пружина» 0,6 → 1,08 → 1), только её размер.
    Возвращает (папка кадров, ширина, высота, число кадров анимации)."""
    from PIL import ImageFilter
    d = WORK / "cards_sq" / f"m{k + 1}"
    if not (d / "done").exists():
        d.mkdir(parents=True, exist_ok=True)
        im = Image.open(MEMES[k]).convert("RGB")
        S0 = CARD_W                                            # все карточки — квадрат S0×S0, мем вписан целиком
        bd = 10
        cap = 92 if k == 1 else 0
        box_w, box_h = S0, S0 - cap
        sc0 = min(box_w / im.width, box_h / im.height)
        w, h = round(im.width * sc0), round(im.height * sc0)
        im = im.resize((w, h), Image.Resampling.LANCZOS)
        card = Image.new("RGBA", (S0 + 2 * bd, S0 + 2 * bd), (255, 255, 255, 255))
        inner = Image.new("RGB", (box_w, box_h), (14, 14, 18))
        inner.paste(im, ((box_w - w) // 2, (box_h - h) // 2))
        card.paste(inner, (bd, bd + cap))
        if k == 1:
            f = ImageFont.truetype(str(I.FONT_BLACK), 64)
            ImageDraw.Draw(card).text((card.width // 2, bd + cap // 2 + 4), "wait some more", font=f, anchor="mm",
                                      fill=(14, 14, 14))
        mask = Image.new("L", card.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, card.width - 1, card.height - 1), radius=22, fill=255)
        card.putalpha(mask)
        S = 1.1
        cw, ch = round(card.width * S) + 40, round(card.height * S) + 40
        n = 8
        for i in range(n + 1):
            t = i / n
            sc = 0.6 + 0.55 * t if t < 0.75 else 1.08 - 0.08 * (t - 0.75) / 0.25
            c2 = card.resize((max(1, round(card.width * sc)), max(1, round(card.height * sc))), Image.Resampling.BILINEAR)
            fr = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            shd = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            x, y = (cw - c2.width) // 2, (ch - c2.height) // 2
            shd.paste((0, 0, 0, 120), (x + 6, y + 10, x + 6 + c2.width, y + 10 + c2.height), c2.getchannel("A"))
            fr.alpha_composite(shd.filter(ImageFilter.GaussianBlur(10)))
            fr.alpha_composite(c2, (x, y))
            fr.save(d / f"f{i:03d}.png")
        (d / "size.txt").write_text(f"{cw} {ch} {n + 1}")
        (d / "done").write_text("1")
    cw, ch, n = map(int, (d / "size.txt").read_text().split())
    return d, cw, ch, n


def meme_png(k: int) -> Path:
    """Кадр мема 1080×1920: картинка во всю ширину на тёмном, у №2 — надпись «wait some more» (белая, обводка)."""
    p = WORK / f"meme{k + 1}_frame.png"
    if p.exists():
        return p
    im = Image.open(MEMES[k]).convert("RGB")
    w = 1000
    h = round(im.height * w / im.width)
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    fr = Image.new("RGB", (W, H), (11, 11, 16))
    y = (H - h) // 2
    fr.paste(im, ((W - w) // 2, y))
    if k == 1:
        f = ImageFont.truetype(str(I.FONT_BLACK), 96)
        d = ImageDraw.Draw(fr)
        d.text((W // 2, y - 40), "wait some more", font=f, anchor="ms", fill=(255, 255, 255), stroke_width=8,
               stroke_fill=(0, 0, 0))
    fr.save(p)
    return p


# ---------------- план ----------------
def ad_segments(ad: str, budget: int) -> list[tuple[int, int]]:
    """Реклама целиком ≤ budget кадров: история полностью, игра — сколько влезет (≥ 30), концовка целиком."""
    _, a0, g, e0, e1 = ADS[ad]
    story, end = g - a0, e1 - e0
    game = max(30, min(e0 - g, budget - story - end))
    return [(a0, g + game)] + [(e0, e1)] if g + game < e0 else [(a0, e1)]


def variant(rng: random.Random, fmt: str, ti: int, ad: str | None = None) -> dict:
    ad = ad or rng.choice(list(ADS))
    v = dict(fmt=fmt, ti=ti, ad=ad, px=rng.choice([52, 56, 60]), bed=str(rng.choice(BEDS)),
             bed_t=round(rng.uniform(5, 40), 2), zoom=round(rng.uniform(1.0, 1.06), 3))
    _, a0, g, e0, e1 = ADS[ad]
    if fmt == "A":
        v["segs"] = [("ad", a, b) for a, b in ad_segments(ad, MAX_NF)]
    else:
        # реклама идёт без остановок; мемы — карточкой поверх (юзер 26.11: «вставкой квадратом поверх»)
        s = 270                                                # 9 с подряд: «another stupid ad», мемы 1 и 2
        end = e1 - e0
        game = 45
        left = MAX_NF - s - end - game
        start3 = max(a0 + s, g - left)                        # под «wait some more» — пропуск вперёд
        mid = [("ad", start3, min(e0, g + game))] if start3 < min(e0, g + game) else []
        v["segs"] = [("ad", a0, a0 + s)] + mid + [("ad", e0, e1)]
    v["nf"] = sum((b - a) if k == "ad" else b for k, a, b in v["segs"])
    end_len = e1 - e0                                       # мемы — только ДО концовки со скачиванием (юзер 26.11)
    v["over"] = [(0, 105, M1), (1, 250, M2), (2, max(250 + M2 + 15, v["nf"] - end_len - M3), M3)] if fmt == "B" else []
    return v


# ---------------- звук ----------------
def build_audio(v: dict, dest: Path) -> None:
    src = D / "raw" / "x" / ADS[v["ad"]][0]
    n = v["nf"] * SR // FPS
    out = np.zeros((n, 2), np.float32)
    pos = 0
    ad_parts = []
    for kind, a, b in v["segs"]:
        nf = (b - a) if kind == "ad" else b
        k0, k1 = pos * SR // FPS, (pos + nf) * SR // FPS
        if kind == "ad":
            x = I.load_audio(src, a / FPS, nf / FPS)[:k1 - k0]
            f = min(int(0.03 * SR), len(x) // 4)
            if f:
                x[:f] *= np.linspace(0, 1, f, dtype=np.float32)[:, None]
                x[-f:] *= np.linspace(1, 0, f, dtype=np.float32)[:, None]
            ad_parts.append((k0, x))
        elif a in SFX:
            x = I.load_audio(SFX[a])[: k1 - k0 + SR]
            x *= 10 ** ((-13 - I.loud_db(x)) / 20)
            e = min(n, k0 + len(x))
            out[k0:e] += x[: e - k0]
        pos += nf
    for k, at, dur in v.get("over", []):                     # «бум» на каждое появление карточки (+ needle rip у «Wait…»)
        for sp, lv in [(BOOM, -13)] + ([(SFX[0], -16)] if k == 0 else []):
            x = I.load_audio(sp)[: (dur + 30) * SR // FPS]
            x *= 10 ** ((lv - I.loud_db(x)) / 20)
            k0 = at * SR // FPS
            e = min(n, k0 + len(x))
            out[k0:e] += x[: e - k0]
    if ad_parts:
        lv = I.loud_db(np.concatenate([x for _, x in ad_parts]))
        for k0, x in ad_parts:
            x = x * 10 ** ((-16 - lv) / 20) if lv > -60 else x
            out[k0:k0 + len(x)] += x
    bed = I.load_audio(Path(v["bed"]), v["bed_t"], n / SR)[:n]
    if len(bed) < n:
        bed = np.concatenate([bed, np.zeros((n - len(bed), 2), np.float32)])
    bed *= 10 ** ((-25 - I.loud_db(bed)) / 20)
    out += bed
    fo = int(0.4 * SR)
    out[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out *= 10 ** ((-14 - I.loud_db(out)) / 20)
    out = (0.9 * np.tanh(out / 0.9)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- сборка ----------------
def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    src = D / "raw" / "x" / ADS[v["ad"]][0]
    z = v["zoom"]
    cw, ch = int(W / z) // 2 * 2, int(AH / z) // 2 * 2       # окно рекламы от верха (низ срезан на BAND)
    crop = ((W - cw) // 2 // 2 * 2, CROP_Y, cw, ch)
    ins, fc, labels = [], [], []
    for j, (kind, a, b) in enumerate(v["segs"]):
        idx = sum(1 for x in ins if x == "-i")
        if kind == "ad":
            nf = b - a
            ins += ["-ss", f"{max(0.0, (a - 0.5) / FPS):.4f}", "-t", f"{nf / FPS + 0.3:.3f}", *G.gpu_input(src, crop=crop, resize=(AW, AH))]
            fc.append(f"[{idx}:v]setpts=PTS-STARTPTS,setsar=1,tpad=stop_mode=clone:stop=10,trim=end_frame={nf},"
                      f"setpts=PTS-STARTPTS,pad={W}:{H}:{AX}:{AY}:color={BG},format=yuv420p[s{j}]")
        else:
            nf = b
            ins += ["-loop", "1", "-framerate", str(FPS), "-t", f"{nf / FPS + 0.2:.3f}", "-i", str(meme_png(a))]
            # лёгкий наезд 1.0 → 1.06 + «удар» в первые кадры
            fc.append(f"[{idx}:v]format=yuv420p,trim=end_frame={nf},setpts=PTS-STARTPTS,"
                      f"scale=w='iw*(1.12-0.06*min(n/{nf},1))':h=-2:eval=frame,crop={W}:{H},setsar=1,format=yuv420p[s{j}]")
        labels.append(f"[s{j}]")
    fc.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0,setpts=N/{FPS}/TB[base]")
    lines = TEXTS[v["ti"]] if v["fmt"] == "A" else B_TEXT
    pp, pw, ph = slim_plate(lines, v["px"])
    cur = "[base]"
    for j, (k, at, dur) in enumerate(v.get("over", [])):    # мем-карточки поверх рекламы
        cd, cw2, ch2, na = meme_card(k)
        mi = sum(1 for x in ins if x == "-i")
        ins += ["-framerate", str(FPS), "-i", str(cd / "f%03d.png")]
        fc.append(f"[{mi}:v]format=rgba,tpad=stop_mode=clone:stop={dur},trim=end_frame={dur},"
                  f"setpts=PTS-STARTPTS+{at}/{FPS}/TB[mc{j}]")
        fc.append(f"{cur}[mc{j}]overlay={(W - cw2) // 2}:{CARD_CY - ch2 // 2}:eof_action=pass:"
                  f"enable='between(n,{at},{at + dur - 1})':format=yuv420[bm{j}]")
        cur = f"[bm{j}]"
    pi = sum(1 for x in ins if x == "-i")
    ins += ["-i", str(pp), "-i", str(keep / "a.wav")]
    if v["fmt"] == "A":
        en = f"lt(n,{v['nf']})"
    else:
        en = "lt(n,105)"                                       # плашка B — только первые 3,5 с
    fc.append(f"[{pi}:v]format=rgba[pl];{cur}[pl]overlay={(W - pw) // 2}:{PLATE_Y}:enable='{en}',format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    nf = v["nf"]
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex_script", str(keep / "graph.txt"), "-map", "[v]",
           "-map", f"{pi + 1}:a", "-frames:v", str(nf), *G.NVENC, "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
           "-t", f"{nf / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1000:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(nf):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf}")
    tmp.replace(dest)


def test() -> int:
    out = WORK / "test_band2"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(time.time()))
    jobs = [("A", 0, "Ad1"), ("A", 3, "Ad3"), ("A", 7, "Ad5"), ("B", 0, "Ad2"), ("B", 0, "Ad4"), ("B", 0, "Ad1")]

    def one(a):
        fmt, ti, ad = a
        v = variant(rng, fmt, ti, ad)
        dest = out / f"1813_{fmt}_{ad}_t{ti}.mp4"
        render(v, dest)
        return dest, v
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, jobs))
    for dest, v in res:
        print(dest.name, f"{v['nf'] / FPS:.1f} с", Path(v["bed"]).stem, "брак", len(G.bad_frames(dest)), flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    import shutil
    from core.farm_node import Claims, Progress, local_dir
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1813_ibt_wtf.py")
    made, t0 = [0], time.time()
    ads = list(ADS)

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"kolibri_wtf_{plat.lower()}_{i + 1:03d}_1813.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 1813)) & 0xFFFFFFFF)
        fmt = "A" if (i + (1 if plat == "YT" else 0)) % 2 == 0 else "B"
        ti = (i // 2 + (4 if plat == "YT" else 0)) % len(TEXTS)
        ad = ads[(i + (2 if plat == "YT" else 0)) % len(ads)]
        for _ in range(5):
            try:
                render(variant(rng, fmt, ti, ad), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        shutil.rmtree(local_dir(WORK / "tmp") / dest.stem, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog("1813 Kolibri wtf: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--tt", type=int, default=500)
    ap.add_argument("--yt", type=int, default=500)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    if a.batch:
        return batch(a.tt, a.yt, a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
