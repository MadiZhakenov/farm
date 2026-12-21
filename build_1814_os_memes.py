#!/usr/bin/env python3
"""1814 OneState KR Memes (POST-1814, ТЗ 26.11): ~6 с мема + 2,5 с промокода STATEDQVH. 1080×1920, 30 к/с (наши правила).

  • Футаж — реальный геймплей клиента (downloads/1814/foot: cop1 Parkour, cop2 обновление 1.4, work групповые анимации),
    под каждый текст ТЗ свой момент (TEXTS[i]["pieces"]); горизонтальные 2560×1440 → окно 9:16 по месту действия.
  • Мем — чёрный кот с зелёного фона (Shorts _RvrEwbGCcc), вырезан заранее: output/_work/1814/cat_stack.mp4
    (кот сверху, маска снизу, 648×1152 30 к/с) — внизу сбоку поверх футажа, со своим звуком.
  • Подпись — 예능 자막: Black Han Sans, крупно, толстая чёрная обводка, цветные строки, эмодзи; строки «выпрыгивают»
    по очереди (масштаб 0,6 → 1,12 → 1). Тексты ТЗ дословно, переносы по смыслу. Сверху, в безопасной зоне.
  • Конец 2,5 с: геймплей затемнён + промобаннер клиента (OneState_PromoBanner…STATEDQVH.mov, «쿠폰 코드 STATEDQVH»)
    + «→ $10,000 게임머니».

  python build_1814_os_memes.py --test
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
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.safe_zones import check_overlay  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 48000
D = ROOT / "downloads" / "1814"
WORK = ROOT / "output" / "_work" / "1814"
FONT = ROOT / "fonts" / "ko" / "BlackHanSans-Regular.ttf"
EMOJI = ROOT / "assets" / "emoji_apple_64"
CAT = WORK / "cat_stack.mp4"                       # 648×(1152×2): кот + маска
CAT_WAV = WORK / "cat.wav"
CW, CH = 648, 1152
BANNER = D / "banner" / "OneState_PromoBanner_V2_Loop_NoAmount_KO_04_STATEDQVH.mov"
BANNER_CROP = WORK / "banner_crop.mov"             # тот же баннер, только его полоса 984×252 (x 42, y 834), qtrle — без ProRes 1080×1920
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
BEDS = [NOCID / f for f in ("funk_503900.mp3", "funk_527077.mp3", "funk_614901.mp3", "hiphop_525029.mp3", "phonk_633169.mp3")]
MEME_NF = 180                                       # 6 с мема
END_NF = 75                                         # 2,5 с промокода
TEXT_Y = 230

C1 = D / "foot" / "cop1" / "Parkour.mp4"
C2 = D / "foot" / "cop2"
WK = D / "foot" / "work"
WI1, WI2 = WK / "OS_VP_World_Interaction_02_1080x1920_30s.mp4", WK / "OS_VP_World_Interaction2_02_1080x1920_37s.mp4"
# куски: (файл, начало с, длина с, центр окна 9:16 по x для горизонтальных — доля ширины)
TEXTS = [
    dict(lines=['엄마가 "성적표 보여줘" 해서', '"편의점 다녀올게" 하고', '3일째 안 돌아오는 중 🚗💨'],
         pieces=[(C2 / "OS_DocumentCheckOverhaul_v1.4.mp4", 0.0, 4.8, 0.42), (C1, 18.0, 1.2, 0.62)]),
    dict(lines=['"야근수당 포함이에요~"', '포함 ✔ 지급 ✖ 💀'],
         pieces=[(WI1, 2.0, 3.0, None), (WI2, 20.5, 3.0, None)]),
    dict(lines=['다이소 천 원짜리 하나만', '사러 갔다가', '53,400원 결제함 🧾'],
         pieces=[(C2 / "OS_ATMRaid_v1.4.mp4", 0.0, 6.0, 0.30)]),
    dict(lines=['🔁 읽씹 당했는데', '쿨한 척 하는 나'],
         pieces=[(C2 / "OS_Fishing_v1.4.mp4", 0.6, 6.0, 0.66)]),
    dict(lines=['💥 갓생 시작 3일 차', '→ 포기'],
         pieces=[(WI2, 20.5, 3.0, None), (WI2, 14.0, 3.0, None)]),
    dict(lines=['평소엔 CCTV로 감시하다가', '지나가는 순간만', '열일하는 척하는 나 🎥'],
         pieces=[(WI1, 10.0, 2.6, None), (WI2, 20.0, 3.4, None)]),
]
PALETTES = [((255, 255, 255), (255, 226, 60)), ((255, 255, 255), (120, 230, 255)), ((255, 236, 80), (255, 255, 255)),
            ((255, 255, 255), (255, 120, 170))]


# ---------------- 예능 자막 ----------------
def emoji_img(e: str, px: int) -> Image.Image | None:
    cps = [f"{ord(c):x}" for c in e]
    for name in ("-".join(cps), "-".join(c for c in cps if c != "fe0f"), "-".join(c for c in cps if c != "fe0f") + "-fe0f"):
        p = EMOJI / f"{name}.png"
        if p.exists():
            return Image.open(p).convert("RGBA").resize((px, px), Image.Resampling.LANCZOS)
    return None


def is_emoji(ch: str) -> bool:
    o = ord(ch)
    return o >= 0x1F300 or 0x2600 <= o <= 0x27BF


FALLBACK = Path("C:/Windows/Fonts/malgunbd.ttf")    # → и прочие знаки, которых нет в Black Han Sans


def _has(f: ImageFont.FreeTypeFont, ch: str) -> bool:
    return ch == " " or f.getmask(ch).getbbox() is not None


def line_img(s: str, px: int, fill, stroke: int) -> Image.Image:
    f = ImageFont.truetype(str(FONT), px)
    fb = ImageFont.truetype(str(FALLBACK), round(px * 0.92))
    runs, cur, cur_fb = [], "", False          # (вид, текст): вид 1 — эмодзи, 2 — запасной шрифт, 0 — основной
    for ch in s:
        if ch == "\ufe0f":
            continue
        if is_emoji(ch):
            if cur:
                runs.append((2 if cur_fb else 0, cur)); cur = ""
            runs.append((1, ch))
            continue
        fbk = not _has(f, ch)
        if cur and fbk != cur_fb:
            runs.append((2 if cur_fb else 0, cur)); cur = ""
        cur_fb = fbk
        cur += ch
    if cur:
        runs.append((2 if cur_fb else 0, cur))
    ws = [round(px * 1.1) if e == 1 else (fb if e == 2 else f).getlength(t) for e, t in runs]
    w, h = int(sum(ws)) + 2 * stroke + 20, round(px * 1.35) + 2 * stroke
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x, base = stroke + 10, stroke + round(px * 1.05)
    for (e, t), wd in zip(runs, ws):
        if e == 1:
            em = emoji_img(t, round(px * 1.0))
            if em:
                img.alpha_composite(em, (round(x + px * 0.05), round(base - px * 0.9)))
        else:
            d.text((x, base), t, font=fb if e == 2 else f, anchor="ls", fill=fill, stroke_width=stroke,
                   stroke_fill=(10, 10, 10))
        x += wd
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sh.putalpha(img.getchannel("A").point(lambda v: v * 120 // 255).filter(ImageFilter.GaussianBlur(5)))
    out = Image.new("RGBA", (w, h + 6), (0, 0, 0, 0))
    out.alpha_composite(sh, (0, 6))
    out.alpha_composite(img, (0, 0))
    return out


def caption_frames(ti: int, pal: int, px: int, dest: Path, y0: int = TEXT_Y) -> int:
    """Кадры появления подписи (по строке, пружина 0,6 → 1,12 → 1) в RGBA PNG; возвращает число кадров анимации."""
    dest.mkdir(parents=True, exist_ok=True)
    lines = TEXTS[ti]["lines"]
    cols = PALETTES[pal]
    while True:
        imgs = [line_img(s, px, cols[i % 2], max(7, px // 9)) for i, s in enumerate(lines)]
        if max(i.width for i in imgs) <= 790 or px < 50:
            break
        px -= 4
    gap = -round(px * 0.12)
    ys, y = [], y0
    for im in imgs:
        ys.append(y)
        y += im.height + gap
    final = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for im, yy in zip(imgs, ys):
        final.alpha_composite(im, ((W - im.width) // 2, yy))
    if bad := check_overlay(final):
        raise SystemExit(f"подпись {ti} вне безопасной зоны: {bad}")
    stagger, dur = 5, 9
    n = stagger * (len(imgs) - 1) + dur + 1
    top = max(0, y0 - 40)                          # кадры — только полоса подписи (не весь 1080×1920): дешевле наложение
    bot = min(H, ys[-1] + imgs[-1].height + 40)
    (dest / "top.txt").write_text(str(top))

    def spring(t):
        if t <= 0:
            return 0.0
        if t >= 1:
            return 1.0
        return 1 + 0.12 * np.sin(t * np.pi) - (1 - t) ** 3 * 0.4 if t > 0.35 else 0.6 + t / 0.35 * 0.52
    for k in range(n):
        fr = Image.new("RGBA", (W, bot - top), (0, 0, 0, 0))
        for j, (im, yy) in enumerate(zip(imgs, ys)):
            t = (k - j * stagger) / dur
            if t <= 0:
                continue
            s = spring(t)
            a = min(1.0, t * 3)
            w2, h2 = max(1, round(im.width * s)), max(1, round(im.height * s))
            sc = im.resize((w2, h2), Image.Resampling.BILINEAR)
            if a < 1:
                sc.putalpha(sc.getchannel("A").point(lambda v: int(v * a)))
            fr.alpha_composite(sc, ((W - w2) // 2, yy - top + (im.height - h2) // 2))
        fr.save(dest / f"f{k:03d}.png", compress_level=1)
    return n


def end_text(dest: Path) -> tuple[Path, int, int]:
    p = dest / "end.png"
    im = line_img("→ $10,000 게임머니", 92, (255, 214, 60), 10)
    im.save(p)
    return p, im.width, im.height


# ---------------- звук ----------------
def load_audio(path: Path, t0: float = 0.0, dur: float | None = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-i", str(path)] + (["-t", f"{dur:.3f}"] if dur else []) + \
          ["-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, np.float32).reshape(-1, 2).copy()


def loud(a: np.ndarray) -> float:
    return 20 * np.log10(np.sqrt(np.mean(a ** 2)) + 1e-9)


def build_audio(v: dict, dest: Path) -> None:
    n = (MEME_NF + END_NF) * SR // FPS
    cat = load_audio(CAT_WAV)[:n]
    out = np.zeros((n, 2), np.float32)
    cat *= 10 ** ((-14 - loud(cat)) / 20)
    fo = int(0.4 * SR)
    e = min(len(cat), MEME_NF * SR // FPS + fo)
    cat = cat[:e]
    cat[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out[:len(cat)] += cat
    bed = load_audio(Path(v["bed"]), v["bed_t"], n / SR)[:n]
    if len(bed) < n:
        bed = np.concatenate([bed, np.zeros((n - len(bed), 2), np.float32)])
    bed *= 10 ** ((-30 - loud(bed)) / 20)
    g = np.ones(n, np.float32)
    k = MEME_NF * SR // FPS
    g[k:] = 10 ** (12 / 20)
    r = int(0.4 * SR)
    g[k - r:k] = np.linspace(1, 10 ** (12 / 20), r)
    out += bed * g[:, None]
    fe = int(0.5 * SR)
    out[-fe:] *= np.linspace(1, 0, fe, dtype=np.float32)[:, None]
    out *= 10 ** ((-14 - loud(out)) / 20)
    out = (0.9 * np.tanh(out / 0.9)).astype(np.float32)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------- план / сборка ----------------
def src_wh(p: Path) -> tuple[int, int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of",
                        "csv=p=0", str(p)], capture_output=True, text=True).stdout.strip().split(",")
    return int(r[0]), int(r[1])


def variant(rng: random.Random, ti: int) -> dict:
    side = rng.choice("LR")
    sc = rng.uniform(1.0, 1.25)
    return dict(ti=ti, pal=rng.randrange(len(PALETTES)), px=rng.choice([104, 110, 116]), side=side, cat_sc=sc,
                cat_mirror=(side == "L") ^ (rng.random() < 0.3), jitter=rng.uniform(-0.04, 0.04),
                bed=str(rng.choice(BEDS)), bed_t=round(rng.uniform(5, 40), 2), zoom=rng.uniform(1.0, 1.1))


FOLDER = {"TT": "1814_onestate_STATEDQVH_TT_500", "YT": "1814_onestate_STATEDQVH_YT_500"}


def render(v: dict, dest: Path) -> None:
    from core.farm_node import local_dir
    keep = local_dir(WORK / "tmp") / dest.stem
    keep.mkdir(parents=True, exist_ok=True)
    build_audio(v, keep / "a.wav")
    from core.farm_node import local_dir
    cap = local_dir(WORK / "capcache") / f"t{v['ti']}_p{v['pal']}_s{v['px']}"
    if not (cap / "done").exists():                # 72 сочетаний подписи — рисуем один раз на машину
        caption_frames(v["ti"], v["pal"], v["px"], cap)
        (cap / "done").write_text("1")
    cap_top = int((cap / "top.txt").read_text())
    ep, ew, eh = end_text(keep)
    ins, fc, labels = [], [], []
    pieces = list(TEXTS[v["ti"]]["pieces"])
    # последний кусок продолжается под промокодом (+2,5 с)
    total = sum(p[2] for p in pieces)
    for k, (src, t0, dur, cx) in enumerate(pieces):
        nf = round(dur * FPS) + (END_NF if k == len(pieces) - 1 else 0)
        if k == len(pieces) - 1:
            nf += MEME_NF - round(total * FPS)
        sw, sh = src_wh(src)
        z = v["zoom"]
        if sw > sh:                               # горизонтальный → окно 9:16
            ch_ = int(sh / z) // 2 * 2
            cw_ = int(ch_ * 9 / 16) // 2 * 2
            x = int(min(max((cx + v["jitter"]) * sw - cw_ / 2, 0), sw - cw_)) // 2 * 2
            crop = (x, (sh - ch_) // 2 // 2 * 2, cw_, ch_)
        else:
            cw_, ch_ = int(sw / z) // 2 * 2, int(sh / z) // 2 * 2
            crop = ((sw - cw_) // 2 // 2 * 2, (sh - ch_) // 2 // 2 * 2, cw_, ch_)
        ins += ["-ss", f"{t0:.3f}", "-t", f"{nf / FPS + 0.3:.3f}", *G.gpu_input(src, crop=crop, resize=(W, H))]
        fc.append(f"[{k}:v]fps={FPS},setpts=PTS-STARTPTS,setsar=1,tpad=stop_mode=clone:stop={nf},trim=end_frame={nf},"
                  f"setpts=PTS-STARTPTS,format=yuv420p[p{k}]")
        labels.append(f"[p{k}]")
    nf_all = MEME_NF + END_NF
    fc.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0,setpts=N/{FPS}/TB[base]")
    i_cat = len(pieces)
    s = v["cat_sc"]
    cw2, ch2 = round(CW * s / 2) * 2, round(CH * s / 2) * 2
    ins += ["-i", str(CAT)]
    flip = ",hflip" if v["cat_mirror"] else ""
    fc.append(f"[{i_cat}:v]setpts=PTS-STARTPTS,scale={cw2}:{2 * ch2},trim=end_frame={MEME_NF},split=2[ct][cb]")
    fc.append(f"[ct]crop={cw2}:{ch2}:0:0{flip},format=yuv420p[cf]")
    fc.append(f"[cb]crop={cw2}:{ch2}:0:{ch2}{flip},format=gray[cm]")
    fc.append("[cf][cm]alphamerge[cat]")
    # кот в своём кадре правее центра (x≈0.6); ставим так, чтобы кот был у края, ноги — у низа кадра
    cat_cx = (1 - 0.6 if v["cat_mirror"] else 0.6) * cw2
    tx = 250 if v["side"] == "L" else W - 250
    cx = int(tx - cat_cx) // 2 * 2
    cy = int(H - 0.86 * ch2) // 2 * 2
    fc.append(f"[base][cat]overlay={cx}:{cy}:eof_action=pass:format=yuv420[b1]")
    i_cap = i_cat + 1
    ins += ["-framerate", str(FPS), "-i", str(cap / "f%03d.png")]
    fc.append(f"[{i_cap}:v]format=rgba,tpad=stop_mode=clone:stop={MEME_NF},trim=end_frame={MEME_NF},setpts=PTS-STARTPTS[cap]")
    fc.append(f"[b1][cap]overlay=0:{cap_top}:eof_action=pass:format=yuv420[b2]")
    # промокод: затемнение + баннер + «→ $10,000 게임머니»
    i_ban = i_cap + 1
    ins += ["-i", str(BANNER_CROP), "-i", str(ep)]
    fc.append(f"[b2]drawbox=x=0:y=0:w={W}:h={H}:color=black@0.55:t=fill:enable='gte(n,{MEME_NF})'[b3]")
    fc.append(f"[{i_ban}:v]fps={FPS},format=yuva420p,trim=end_frame={END_NF},setpts=PTS-STARTPTS+{MEME_NF}/{FPS}/TB[ban]")
    fc.append(f"[b3][ban]overlay=42:{834 - 40}:eof_action=pass:format=yuv420[b4]")
    fc.append(f"[{i_ban + 1}:v]format=rgba[et];[b4][et]overlay={(W - ew) // 2}:1060:enable='gte(n,{MEME_NF + 6})',"
              f"format=yuv420p[v]")
    (keep / "graph.txt").write_text(";".join(fc), encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *ins, "-i", str(keep / "a.wav"), "-filter_complex_script", str(keep / "graph.txt"),
           "-map", "[v]", "-map", f"{i_ban + 2}:a", "-frames:v", str(nf_all), *G.NVENC, "-c:a", "aac", "-b:a", "160k",
           "-ar", str(SR), "-t", f"{nf_all / FPS:.3f}", *G.CLEAN, str(tmp)]
    from core.gpu_slots import gpu_slot
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])
    got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(tmp)],
                         capture_output=True, text=True).stdout.strip().strip(",")
    if got != str(nf_all):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"кадров {got} из {nf_all}")
    tmp.replace(dest)


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(int(time.time()))

    def one(ti):
        v = variant(rng, ti)
        dest = out / f"1814_t{ti + 1}.mp4"
        render(v, dest)
        return dest, v
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, range(len(TEXTS))))
    for dest, v in res:
        print(dest.name, Path(v["bed"]).stem, "кот", v["side"], f"{v['cat_sc']:.2f}", "брак", len(G.bad_frames(dest)), flush=True)
    return 0


def batch(tt: int, yt: int, jobs: int, reverse: bool = False) -> int:
    import shutil
    from core.farm_node import Claims, Progress
    rows = [(p, i) for p, n in (("TT", tt), ("YT", yt)) for i in range(n)]
    cl = Claims(WORK / "claims")
    prog = Progress("build_1814_os_memes.py")
    made, t0 = [0], time.time()

    def one(row):
        plat, i = row
        key = f"{plat}_{i:04d}"
        dest = ROOT / "output" / FOLDER[plat] / f"onestate_{plat.lower()}_{i + 1:03d}_1814.mp4"
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(hash((plat, i, 1814)) & 0xFFFFFFFF)
        ti = (i + (3 if plat == "YT" else 0)) % len(TEXTS)
        for _ in range(5):
            try:
                render(variant(rng, ti), dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", key, str(e)[-200:], flush=True)
        else:
            cl.drop(key)
            return
        from core.farm_node import local_dir
        shutil.rmtree(local_dir(WORK / "tmp") / dest.stem, ignore_errors=True)
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово, {made[0] / max((time.time() - t0) / 60, 0.01):.1f}/мин", flush=True)
        prog("1814 OneState KR memes: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
