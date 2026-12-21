#!/usr/bin/env python3
"""
POST-2450 Inspoy «December fits» — повтор нашего 1390 (реф tiktok @josephineavery_ 7705299420497153310, подпись «01390»):
обложка с хуком про Inspoy → 8 зимних вещей, каждая коллажем 2×2 (одна вещь — два кадра: A B / B A) + плашка по центру;
последний слайд — «btw Inspoy has a trial right now 👀» + карточка App Store. Новые образы (ТЗ: «попросили сделать новые»).

Фото: output/2450_flow (после правок Flow, имена 1_cover.jpg, 2_fur_coat_A.jpg …) или SRC2450=output/2450_flow_in
(сырые пины — только тест формата). Типографика, плашки, склейки и звук — как у 1390 (build_1390_reels / _carousels).

  python build_2450_inspoy.py car -n 2 --flat output/_work/2450/test           # карусели sort_<слайд>_<n>_2450.jpg
  python build_2450_inspoy.py vid -n 1 --out output/_work/2450/test [--short]   # ролик 14,14 с (или 8 с)
  python build_2450_inspoy.py all --jobs 8 --no-pub      # очередь: 500 каруселей (БЕЗ PUB — юзер 18.12), потом 500 TT × 14 с + 500 YT × 8 с
  python build_2450_inspoy.py videos --jobs 3 --reverse  # ноутбук: те же ролики с конца (заявки core.farm_node.Claims)

Партия: TT — звук рефа 1390 (14,14 с, склейки под такт), YT — 8 с, треки без Content ID (yt_music_fix_1119/noCID).
Папки: output/2450_inspoy_carousel_500 (2450 — без PUB, юзер 18.12: «2450 не делай паб»), 2450_inspoy_TT_500, 2450_inspoy_YT_500 → NAS одной папкой на площадку.
Разнообразие: текст обложки (2 варианта ТЗ), порядок A/B в паре, зеркало плиток, окно/зум плиток ≤ 1,12, звук YT.
Обложка: лицо ищется (Haar), блок текста встаёт над лицом или под ним, всегда в безопасной рамке.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_1390_reels as R  # noqa: E402

ID = "2450"
SRC = Path(os.environ.get("SRC2450") or ROOT / "output" / "2450_flow")
NL = "\n"
# ТЗ дословно; переносы первого — как в ТЗ, второго — по смыслу
COVERS = [NL.join(["DECEMBER FITS", "I FOUND ON INSPOY", "THAT GO", "STUPID HARD"]),
          NL.join(["DECEMBER FITS", "I’M STEALING", "FROM INSPOY"])]
SLOTS = [("fur_coat", "faux fur coat"), ("puffer", "puffer jacket"), ("ugg", "ugg ultra mini"),
         ("leopard", "leopard print"), ("scarf", "chunky scarf"), ("moon_boots", "moon boots"),
         ("shearling", "shearling jacket"), ("burgundy", "burgundy")]
R.SLIDES = [("cover", COVERS[0])] + SLOTS
R.CAPTION = NL.join(["btw Inspoy has a trial", "right now 👀"])
# раскладка обложки: окно кадра (ox/oy/z) и центр текста — текст над головой, человек ниже
LAYOUT = json.loads((SRC / "_layout.json").read_text(encoding="utf-8")) if (SRC / "_layout.json").exists() else {
    "v": {"ox": 0.1, "oy": 0.5, "cx": 0.5, "cy": 0.245}, "c": {"ox": 0.0, "oy": 0.5, "cx": 0.5, "cy": 0.24}}
R.cover_layout = lambda src, fmt: LAYOUT.get(fmt, {})
FEET = ("ugg", "moon_boots")                    # обувь: окно плитки ниже, чтобы ботинки не срезало


MIRROR: dict = {}                               # на ролик/карусель: какие фото зеркалим (обе плитки одного фото — одинаково)
ZMAX = 0.07


def tile(src: Path) -> Image.Image:
    z = 1 + R.JIT.uniform(0, ZMAX)
    cy = 0.85 if any(f in src.stem for f in FEET) else 0.45
    big = R.fit_hq(src, (round(R.W / 2 * z), round(R.H / 2 * z)), centering=(0.5, cy))
    x = R.JIT.randint(0, big.width - R.W // 2)
    y = big.height - R.H // 2 if cy > 0.5 else R.JIT.randint(0, big.height - R.H // 2)
    t = big.crop((x, y, x + R.W // 2, y + R.H // 2))
    return t.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if MIRROR.get(src.name) else t


R.tile = tile


def find(stem: str) -> Path:
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".JPG", ".PNG"):
        if (SRC / f"{stem}{ext}").exists():
            return SRC / f"{stem}{ext}"
    return SRC / f"{stem}.jpg"


def photos() -> tuple[Path, list[tuple[Path, Path]]]:
    cover = find("1_cover")
    pairs = [(find(f"{k}_{s}_A"), find(f"{k}_{s}_B")) for k, (s, _t) in enumerate(SLOTS, 2)]
    miss = [p for p in [cover, *[f for t in pairs for f in t]] if not p.exists()]
    if miss:
        raise SystemExit(f"нет фото: {[m.name for m in miss]}")
    return cover, pairs


def plan(n: int, seed: int, start: int) -> list[dict]:
    cover, pairs = photos()
    out = []
    for i in range(start, start + n):
        rng = random.Random(seed * 1000 + i)
        out.append({"i": i, "cover": cover, "text": COVERS[(i - 1) % len(COVERS)],
                    "pairs": [(a, b) if rng.random() < 0.5 else (b, a) for a, b in pairs]})
    return out


def check(boxes, i, k):
    from core.safe_zones import check_box
    for b in boxes:
        if bad := check_box(R.W, R.H, b):
            raise SystemExit(f"{i} слайд {k + 1}: текст вне безопасной зоны {b} — {bad}")


def qa(im: Image.Image, boxes, dest: Path) -> None:
    from core.safe_zones import draw_overlay
    q = draw_overlay(im.copy())
    for b in boxes:
        ImageDraw.Draw(q).rectangle(b, outline=(255, 200, 0), width=4)
    dest.parent.mkdir(parents=True, exist_ok=True)
    q.convert("RGB").save(dest, quality=80)


def carousels(a) -> None:
    import build_1390_carousels as C          # переводит R в 1080×1440 и кегли каруселей
    import strip_jpeg_meta
    a.flat.mkdir(parents=True, exist_ok=True)
    for p in plan(a.n, a.seed, a.start):
        i = p["i"]
        R.JIT = random.Random(a.seed * 7919 + i)
        for k in range(9):
            if k == 0:
                im, boxes = C.cover(p["cover"], p["text"])
            else:
                x, y = p["pairs"][k - 1]
                im, boxes = R.collage(x, y, SLOTS[k - 1][1], k == 8, card=k == 8)
            check(boxes, i, k)
            im.save(a.flat / f"sort_{k + 1}_{i}_{ID}.jpg", quality=93)
            if a.qa:
                qa(im, boxes, ROOT / "output" / "_work" / ID / "qa" / f"car{i}_{k + 1}.jpg")
        print(f"  карусель {i}", flush=True)
    sys.argv = ["strip", str(a.flat)]
    strip_jpeg_meta.main()


def videos(a) -> None:
    if a.short:
        R.CUTS, R.END = R.SHORT_CUTS, R.SHORT_END
    cap_from = 6 if a.short else 7             # подпись + карточка ≈ последние 2,3–2,9 с
    sound = ROOT / "output" / "_work" / ("1390_music_8s_bass1st.wav" if a.short else "1390_music_bars.wav")
    work = ROOT / "output" / "_work" / ID / "frames"
    work.mkdir(parents=True, exist_ok=True)
    a.out.mkdir(parents=True, exist_ok=True)
    for p in plan(a.n, a.seed, a.start):
        i = p["i"]
        R.JIT = random.Random(a.seed * 7919 + i)
        frames = []
        for k in range(9):
            if k == 0:
                im, boxes = R.cover(p["cover"], p["text"])
            else:
                x, y = p["pairs"][k - 1]
                im, boxes = R.collage(x, y, SLOTS[k - 1][1], k >= cap_from, card=k >= cap_from)
            check(boxes, i, k)
            f = work / f"{i}_{k + 1}.png"
            im.save(f)
            frames.append(f)
            if a.qa:
                qa(im, boxes, ROOT / "output" / "_work" / ID / "qa" / f"vid{i}_{k + 1}.jpg")
        dest = a.out / f"{'v8' if a.short else 'v14'}_{i}_{ID}.mp4"
        R.render(frames, sound, dest)
        print(f"  {dest.name}", flush=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["car", "vid", "all", "videos", "carousels"])
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--no-pub", action="store_true", help="карусели без PUB (2450: юзер 18.12 «не делай паб»)")
    ap.add_argument("-n", type=int, default=2)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--seed", type=int, default=2450)
    ap.add_argument("--flat", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--short", action="store_true")
    ap.add_argument("--qa", action="store_true")
    a = ap.parse_args()
    if a.mode == "all":
        return run_all(a.jobs, not a.no_pub)
    if a.mode == "videos":
        return batch_videos(a.jobs, a.reverse)
    if a.mode == "carousels":
        return batch_carousels(a.jobs, not a.no_pub)
    carousels(a) if a.mode == "car" else videos(a)
    return 0





# ======================= партия =======================
import subprocess  # noqa: E402
import time  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from functools import lru_cache  # noqa: E402

WORK = ROOT / "output" / "_work" / ID
N_CAR, N_TT, N_YT = 500, 500, 500
CAR_DIR = ROOT / "output" / f"{ID}_inspoy_carousel_{N_CAR}"
VDIR = {"TT": ROOT / "output" / f"{ID}_inspoy_TT_{N_TT}", "YT": ROOT / "output" / f"{ID}_inspoy_YT_{N_YT}"}
TT_SOUND = ROOT / "output" / "_work" / "1390_music_bars.wav"          # звук рефа 1390, −14 LUFS, 14,14 с
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
YT_TRACKS = ["house_538759.mp3", "house_614889.mp3", "house_618587.mp3", "funk_503900.mp3", "funk_527077.mp3",
             "hiphop_525029.mp3"]
R.store_card = lru_cache(None)(R.store_card)                           # карточка App Store — одна на процесс


def variant(i: int, plat: str) -> dict:
    """Набор для карусели/ролика: текст обложки по очереди, порядок A/B и зеркало каждого фото — своё."""
    cover, pairs = photos()
    rng = random.Random(f"{ID}-{plat}-{i}")
    MIRROR.clear()
    for a, b in pairs:
        for f in (a, b):
            MIRROR[f.name] = rng.random() < 0.5
    R.JIT = random.Random(f"{ID}-jit-{plat}-{i}")
    return {"i": i, "cover": cover, "text": COVERS[(i - 1) % len(COVERS)],
            "pairs": [(a, b) if rng.random() < 0.5 else (b, a) for a, b in pairs]}


@lru_cache(None)
def face_box(src: str, fmt: str, w: int, h: int):
    """Лицо на фоне обложки (в пикселях кадра): Haar анфас + профиль; нет — None."""
    import cv2
    import numpy as np
    bg = np.asarray(R.cover_bg(Path(src), fmt).convert("L").resize((w, h)))
    found = []
    for name in ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml"):
        cc = cv2.CascadeClassifier(cv2.data.haarcascades + name)
        for g in (bg, bg[:, ::-1]):
            for (x, y, fw, fh) in cc.detectMultiScale(g, 1.1, 8, minSize=(w // 11, w // 11)):
                if g is not bg:
                    x = w - x - fw
                found.append((x, y, x + fw, y + fh))
    if not found:
        return None
    return max(found, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))


def cover_safe(src: Path, text: str, fmt: str):
    """Обложка: фон как у 1390, белый Bebas с двойной тенью; блок над лицом (или под ним), в безопасной рамке."""
    W, H = R.W, R.H
    x0s, x1s, y0s, y1s = (140, 940, 200, 1540) if fmt == "v" else (180, 900, round(0.06 * H), round(0.78 * H))
    im = R.cover_bg(src, fmt).convert("RGBA")
    lay = R.cover_layout(src, fmt)
    cap = round(R.COVER_CAP * H * lay.get("s", 1.0))
    lines = [R.bebas(ln, cap, R.COVER_COLOR) for ln in text.split(R.NL)]
    step = round(cap * R.COVER_STEP)
    blk = Image.new("RGBA", (max(l.width for l in lines), step * (len(lines) - 1) + lines[-1].height), (0, 0, 0, 0))
    for k, ln in enumerate(lines):
        blk.alpha_composite(ln, ((blk.width - ln.width) // 2, k * step))
    tw, th = blk.size
    blk = R.add_shadow(R.add_shadow(blk, blur=2.5, opacity=0.8, offset=(0, 2), grow=1), blur=18, opacity=0.55, offset=(0, 0), grow=10)
    pad = (blk.width - tw) // 2
    tx = min(max(x0s, round(lay.get("cx", 0.5) * W - tw / 2)), x1s - tw)
    ty = max(y0s, round(lay.get("cy", 0.245) * H - th / 2))
    fb = face_box(str(src), fmt, W, H)
    if fb is not None:
        fx0, fy0, fx1, fy1 = fb
        if ty < fy1 + 20 and ty + th > fy0 - 20 and tx < fx1 and tx + tw > fx0:   # задевает лицо
            up = fy0 - 30 - th
            ty = up if up >= y0s else min(fy1 + 30, y1s - th)
    ty = min(max(y0s, ty), y1s - th)
    im.alpha_composite(blk, (tx - pad, ty - pad))
    return im.convert("RGB"), [(tx, ty, tx + tw, ty + th)]


# ---------- карусели ----------
def one_carousel(args) -> int:
    i, out = args
    import build_1390_carousels  # noqa: F401  (R → 1080×1440, кегли каруселей)
    global ZMAX
    ZMAX = 0.12
    p = variant(i, "car")
    for k in range(9):
        if k == 0:
            im, boxes = cover_safe(p["cover"], p["text"], "c")
        else:
            x, y = p["pairs"][k - 1]
            im, boxes = R.collage(x, y, SLOTS[k - 1][1], k == 8, card=k == 8)
        check(boxes, i, k)
        im.save(out / f"sort_{k + 1}_{i}_{ID}.jpg", quality=94)
    return i


def batch_carousels(jobs: int, pub: bool = True) -> int:
    if len(list(CAR_DIR.glob("sort_*.jpg"))) >= 9 * N_CAR:
        print("карусели уже готовы:", CAR_DIR, flush=True)
        return 0
    from core.farm_node import Progress
    prog = Progress(f"build_{ID}_inspoy.py")
    raw = WORK / f"raw_{N_CAR}" if pub else CAR_DIR          # без PUB — сразу в папку выдачи
    raw.mkdir(parents=True, exist_ok=True)
    todo = [i for i in range(1, N_CAR + 1) if not (raw / f"sort_9_{i}_{ID}.jpg").exists()]
    t0 = time.time()
    with ProcessPoolExecutor(jobs) as ex:
        for n, _ in enumerate(ex.map(one_carousel, [(i, raw) for i in todo], chunksize=4), 1):
            if n % 25 == 0:
                prog(f"POST-{ID} Inspoy карусели: сборка", N_CAR - len(todo) + n, N_CAR)
    print(f"карусели {len(todo)} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    if pub:
        prog(f"POST-{ID} Inspoy карусели: PUB", N_CAR, N_CAR)
        subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(CAR_DIR), "--jobs", "16"], check=True)
    import strip_jpeg_meta
    sys.argv = ["strip", str(CAR_DIR)]
    strip_jpeg_meta.main()
    print("карусели" + (" после PUB:" if pub else " (без PUB):"), len(list(CAR_DIR.glob("sort_1_*.jpg"))), flush=True)
    prog.close()
    return 0


# ---------- ролики ----------
def music_starts(path: Path, dur: float) -> list[float]:
    import numpy as np
    cache = WORK / f"music_{path.stem}_{dur:g}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    sec = len(x) // 8000
    db = 20 * np.log10(np.sqrt((x[:sec * 8000].reshape(sec, 8000) ** 2).mean(1)) + 1e-6)
    top = np.percentile(db, 90)
    n = int(dur) + 1
    out = [float(t) for t in range(5, int(sec - dur - 1)) if db[t:t + n].min() > top - 20 and db[t:t + n].mean() > top - 9]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out or [0.0]))
    return out or [0.0]


def yt_audio(track: Path, ss: float, dur: float, dest: Path) -> None:
    af = f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.15,afade=t=out:st={dur - 0.8:.3f}:d=0.8"
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", str(track), "-vn", "-af",
                        f"{af},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
          f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.2f}", "-i", str(track), "-vn", "-af",
                    f"{af},{ln},aresample=44100", "-ac", "2", str(dest)], check=True)


def vpath(plat: str, i: int) -> Path:
    return VDIR[plat] / f"{ID}_inspoy_{plat.lower()}_{i:04d}.mp4"


def one_video(plat: str, i: int, dest: Path) -> None:
    from core import gpu_ffmpeg as G
    from core.farm_node import local_dir
    short = plat == "YT"
    cuts, end = (R.SHORT_CUTS, R.SHORT_END) if short else (R.CUTS, R.END)
    marks = [round(t * R.FPS) for t in cuts] + [round(end * R.FPS)]
    nf = marks[-1]
    cap_from = 6 if short else 7
    p = variant(i, plat)
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    stem = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}"
    ins, fc, tmp = [], [], []
    for k in range(9):
        if k == 0:
            im, boxes = cover_safe(p["cover"], p["text"], "v")
        else:
            x, y = p["pairs"][k - 1]
            im, boxes = R.collage(x, y, SLOTS[k - 1][1], k >= cap_from, card=k >= cap_from)
        check(boxes, i, k)
        f = Path(f"{stem}_{k}.jpg")
        im.convert("RGB").save(f, quality=95)
        tmp.append(f)
        ins += ["-i", str(f)]
        nk = marks[k + 1] - marks[k]
        fc.append(f"[{k}:v]loop=loop={nk - 1}:size=1:start=0,setpts=N/{R.FPS}/TB,setsar=1,format=yuv420p[s{k}]")
    fc.append("".join(f"[s{k}]" for k in range(9)) + f"concat=n=9:v=1:a=0,tpad=stop=2:stop_mode=clone[v]")
    if short:
        rng = random.Random(f"{ID}-music-{i}")
        tr = NOCID / YT_TRACKS[(i + rng.randrange(len(YT_TRACKS))) % len(YT_TRACKS)]
        wav = Path(f"{stem}.wav")
        tmp.append(wav)
        yt_audio(tr, rng.choice(music_starts(tr, end)) + round(rng.uniform(0, 0.9), 2), end, wav)
    else:
        wav = TT_SOUND
    part = Path(f"{stem}.part.mp4")
    tmp.append(part)
    try:
        for att in range(3):
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(wav), "-filter_complex", ";".join(fc),
                                "-map", "[v]", "-map", "9:a", "-frames:v", str(nf), "-t", f"{end:.3f}", "-r", str(R.FPS), *G.NVENC,
                                "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(part)],
                               capture_output=True, text=True, timeout=300)
            if r.returncode == 0:
                break
            time.sleep(2 + 3 * att)
        else:
            raise RuntimeError(r.stderr[-300:])
        nb = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v",
                             "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(part)],
                            capture_output=True, text=True).stdout.strip()
        if nb != str(nf):
            raise RuntimeError(f"кадров {nb} из {nf}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        import build_2127_motion as M2
        M2.put(part, dest)
    finally:
        for f in tmp:
            f.unlink(missing_ok=True)


def _vjob(job) -> str:
    plat, i = job
    from core.farm_node import Claims
    cl = Claims(WORK / "claims")
    key = f"{plat}_{i:04d}"
    dest = vpath(plat, i)
    if dest.exists() or not cl.take(key):
        return ""
    for att in range(3):
        try:
            one_video(plat, i, dest)
            cl.done(key)
            return "ok"
        except Exception as e:  # noqa: BLE001
            print("ошибка", key, att, str(e)[-200:], flush=True)
    cl.drop(key)
    return "bad"


def batch_videos(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    photos()
    jl = [(pl, i) for i in range(1, max(N_TT, N_YT) + 1) for pl in ("TT", "YT") if i <= (N_TT if pl == "TT" else N_YT)]
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_inspoy.py")
    t0, made = time.time(), 0
    with ProcessPoolExecutor(jobs) as ex:
        for r in ex.map(_vjob, jl[::-1] if reverse else jl):
            if r == "ok":
                made += 1
                if made % 25 == 0:
                    print(f"  {made} готово здесь, {made / ((time.time() - t0) / 60):.1f}/мин", flush=True)
            prog(f"POST-{ID} Inspoy ролики: сборка", len(list(cl.d.glob("*.done"))), len(jl))
    prog.close()
    print(f"эта машина собрала {made} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def run_all(jobs: int, pub: bool = True) -> int:
    """Очередь (ПК): карусели (→ PUB, если не --no-pub) отдельным процессом — модуль каруселей меняет размеры R; потом ролики."""
    photos()
    subprocess.run([sys.executable, "-X", "utf8", "-u", str(Path(__file__)), "carousels", "--jobs", str(jobs + 4),
                    *([] if pub else ["--no-pub"])], check=True)
    return batch_videos(jobs, False)


if __name__ == "__main__":
    raise SystemExit(main())
