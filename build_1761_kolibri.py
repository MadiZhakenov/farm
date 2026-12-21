#!/usr/bin/env python3
"""1761 Kolibri (Idle Bank Tycoon) — «I thought my boyfriend was cheating» ×1000: 500 TikTok-каруселей (8 слайдов 3:4)
+ 500 YouTube-видео (те же 8 сцен 9:16, ~22 с). Формат и тексты — Kolibri 5 (наш реф), кадры — НОВЫЕ из Flow
(downloads/1761/flow/s1…s8, можно s1_A, s1_B …).

Уникальность — заранее, по построению: каждый слайд — неподвижное фото, его отпечаток (dHash 16×17 + зеркало) считается
до сборки с тем же кадрированием и подписью. План (--plan) даёт каждому ролику/карусели на каждом слайде вариант
(фото × зум × сдвиг × кегль × высота подписи), который дальше ≥ THR+MARGIN бит от ВСЕХ принятых этой площадки и от
старых Kolibri 5 (банк output/_work/1761/old_tt.npy / old_yt.npy). Совпадений слайдов нет → пар с общими кадрами нет.

  python build_1761_kolibri.py --plan [--src old]      → ёмкость + план (--src old: проба на старых кадрах)
  python build_1761_kolibri.py --build TT|YT [--jobs 12] [--reverse]
"""
from __future__ import annotations

import argparse
import functools
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_kolibri4 as K4  # noqa: E402  (caption: белый TikTok-шрифт с тенью)
import build_kolibri5 as K5  # noqa: E402  (тексты, высоты подписей, длительности, музыка)
from core.safe_zones import check_box  # noqa: E402
import core.gpu_ffmpeg  # noqa: E402,F401  (на ноутбуке переводит h264_nvenc → Quick Sync)

W = 1080
WORK = ROOT / "output" / "_work" / "1761"
SRC = {"new": ROOT / "downloads" / "1761" / "flow", "old": ROOT / "output" / "kolibri5" / "slides"}
PLAT = {"TT": dict(h=1440, mode="c", n=500, old="old_tt.npy"), "YT": dict(h=1920, mode="v", n=500, old="old_yt.npy")}
OUT = {"TT": ROOT / "output" / "1761_kolibri_TT_500", "YT": ROOT / "output" / "1761_kolibri_YT_500"}
THR, MARGIN = 40, 6
PXS = (46, 49, 52, 55, 58, 61)
DYS = (-0.05, -0.033, -0.017, 0.0, 0.017, 0.033, 0.05)
Q = 4                                                    # план — в 1/4 разрешения (быстро), сборка — в полном


def pools(src: str) -> list[list[Path]]:
    base = SRC[src]
    out = []
    for k in range(1, 9):
        fs = []
        for d in sorted(base.glob(f"s{k}*")):
            if d.is_dir():
                fs += sorted(p for p in d.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
        out.append(fs)
    return out


@functools.lru_cache(maxsize=4096)
def cap_layer(k: int, mode: str, px: int, dy: float, scale: int, style: int = 0) -> tuple[Image.Image, list]:
    """Слой подписи (RGBA) слайда k: кегль px, сдвиг высоты dy; style 0 — белый текст с тенью (как реф),
    1 — тёмные плашки под каждой строкой, 2 — одна тёмная плашка под всем блоком (как текст TikTok); scale — делитель."""
    from PIL import ImageDraw
    h = 1440 if mode == "c" else 1920
    txt = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    boxes = K4.caption(txt, K5.TEXTS[k], K5.CY[mode][k] + dy, h, 720 if mode == "c" else 780, px=px)
    lay = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    if style:
        d = ImageDraw.Draw(lay)
        pad_x, pad_y, r = int(px * 0.38), int(px * 0.16), int(px * 0.32)
        if style == 1:
            for b in boxes:
                d.rounded_rectangle((b[0] - pad_x, b[1] - pad_y, b[2] + pad_x, b[3] + pad_y), r, fill=(0, 0, 0, 150))
        else:
            x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
            x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
            d.rounded_rectangle((x0 - pad_x, y0 - pad_y * 2, x1 + pad_x, y1 + pad_y * 2), r, fill=(0, 0, 0, 125))
    lay.alpha_composite(txt)
    if scale > 1:
        lay = lay.resize((W // scale, h // scale), Image.Resampling.BOX)
    return lay, boxes


@functools.lru_cache(maxsize=512)
def photo_src(p: str, scale: int) -> Image.Image:
    pp = Path(p)
    if not pp.exists():                                  # план записан с путями ПК — на ноутбуке корень другой (общая папка)
        s = str(pp).replace("\\", "/")
        i = s.lower().find("/downloads/")
        pp = ROOT / s[i + 1:] if i >= 0 else pp
    im = Image.open(pp).convert("RGB")
    if scale > 1:
        im = im.resize((max(1, im.width // scale * 2 // 2), max(1, im.height // scale)), Image.Resampling.BOX)
    return im


def crop_box(sw: int, sh: int, aspect: float, z: float, ux: float, uy: float) -> tuple[float, float, float, float]:
    """Окно на исходнике с пропорцией кадра: вписанное окно / z, центр (ux, uy) в долях свободного хода."""
    if sw / sh > aspect:
        bh, bw = sh, sh * aspect
    else:
        bw, bh = sw, sw / aspect
    cw, ch = bw / z, bh / z
    x0 = (sw - cw) * ux
    y0 = (sh - ch) * uy
    return x0, y0, x0 + cw, y0 + ch


def render_slide(v: dict, k: int, mode: str, scale: int, grain: bool) -> Image.Image:
    h = 1440 if mode == "c" else 1920
    tw, th = W // scale, h // scale
    src = photo_src(v["photo"], scale)
    box = crop_box(src.width, src.height, W / h, v["z"], v["ux"], v["uy"])
    rot = v.get("rot", 0.0)
    if abs(rot) > 0.01:                                  # поворот вокруг центра окна, окно ужато под углы
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        src = src.rotate(rot, resample=Image.Resampling.BICUBIC, center=(cx, cy))
        pad = 1 + 0.6 * abs(rot) / 10
        bw, bh = (box[2] - box[0]) / pad, (box[3] - box[1]) / pad
        box = (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)
    im = src.resize((tw, th), Image.Resampling.LANCZOS if scale == 1 else Image.Resampling.BILINEAR, box=box)
    im = ImageEnhance.Brightness(im).enhance(v["bri"])
    im = ImageEnhance.Contrast(im).enhance(v["con"])
    im = ImageEnhance.Color(im).enhance(v["col"])
    a = np.asarray(im).astype(np.float32)
    a[..., 0] += v["warm"]
    a[..., 2] -= v["warm"]
    if grain:
        a += (np.random.default_rng(v["gseed"]).standard_normal(a.shape[:2], dtype=np.float32) * v["grain"])[..., None]
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")
    lay, _ = cap_layer(k, mode, v["px"], v["dy"], scale, v.get("style", 0))
    im.alpha_composite(lay)
    return im.convert("RGB")


def hash01(im: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    c = np.asarray(im.convert("L").resize((17, 16), Image.Resampling.BOX), np.int16)
    h = (c[:, 1:] > c[:, :-1]).reshape(-1)
    m = (c[:, ::-1][:, 1:] > c[:, ::-1][:, :-1]).reshape(-1)
    return h.astype(np.uint8), m.astype(np.uint8)


ZMAX = {"c": 1.6, "v": 1.3}


def rand_variant(rng: random.Random, photo: Path, zmax: float = 1.3) -> dict:
    return dict(photo=str(photo), z=round(rng.uniform(1.0, zmax), 3), rot=round(rng.uniform(-3.5, 3.5), 2),
                ux=round(rng.uniform(0.1, 0.9), 3),
                uy=round(rng.uniform(0.25, 0.75), 3), px=rng.choice(PXS), dy=rng.choice(DYS), style=rng.randrange(3),
                bri=round(rng.uniform(0.95, 1.05), 3), con=round(rng.uniform(0.95, 1.06), 3),
                col=round(rng.uniform(0.93, 1.08), 3), warm=round(rng.uniform(-6, 6), 2),
                grain=round(rng.uniform(1.5, 3.5), 2), gseed=rng.randrange(1 << 30))


def _cand(args):
    """Кандидаты в отдельном процессе: варианты и их отпечатки (в 1/4)."""
    k, mode, photos, seed, n = args
    rng = random.Random(seed)
    out = []
    h_full = 1440 if mode == "c" else 1920
    for _ in range(n):
        v = rand_variant(rng, rng.choice(photos), ZMAX[mode])
        _, boxes = cap_layer(k, mode, v["px"], v["dy"], 1, v.get("style", 0))   # подпись только в безопасной зоне
        if any(check_box(W, h_full, b) for b in boxes):
            continue
        h, m = hash01(render_slide(v, k, mode, Q, False))
        out.append((v, h, m))
    return out


def _plan_one(args):
    """Один слайд одной площадки — в своём процессе (16 задач идут параллельно на всех ядрах)."""
    plat, k, src, margin = args
    cfg = PLAT[plat]
    photos = pools(src)[k]
    oldp = WORK / cfg["old"]
    bank = (np.unpackbits(np.load(oldp), axis=1)[:, :256].astype(np.int16) * 2 - 1) if oldp.exists() else np.zeros((0, 256), np.int16)
    lim = 256 - 2 * (THR + margin)
    acc_v, tries = [], 0
    seed = 1761 * 100 + k * 10 + (0 if plat == "TT" else 5)
    t0 = time.time()
    while len(acc_v) < cfg["n"] and tries < cfg["n"] * 60:
        before = len(acc_v)
        for v, h, m in _cand((k, cfg["mode"], photos, seed + tries, 400)):
            if len(acc_v) >= cfg["n"]:
                break
            hs, ms = h.astype(np.int16) * 2 - 1, m.astype(np.int16) * 2 - 1
            if len(bank) and ((bank @ hs).max() >= lim or (bank @ ms).max() >= lim):
                continue
            acc_v.append(v)
            bank = np.vstack([bank, hs[None]])
        tries += 400
        if len(acc_v) - before < 2:                      # ёмкость исчерпана (< 0.5 % новых)
            break
    return plat, k, acc_v, len(photos), tries, time.time() - t0


def plan(src: str, margin: int, only: list | None = None, base: dict | None = None) -> dict:
    from core.farm_node import Progress
    prog = Progress("build_1761_kolibri.py --plan")
    pl = pools(src)
    for k in range(8):
        if not pl[k]:
            raise SystemExit(f"нет кадров для слайда {k + 1}")
    res = {plat: dict((int(kk), vv) for kk, vv in (base or {}).get(plat, {}).items()) for plat in PLAT}
    tasks = [(plat, k, src, margin) for k in (0, 3, 5, 1, 2, 4, 6, 7) for plat in PLAT
             if only is None or (plat, k) in only]                                    # трудные слайды — первыми
    done = 0
    with ProcessPoolExecutor(14) as ex:
        for plat, k, acc_v, nph, tries, dt in ex.map(_plan_one, tasks):
            res[plat][k] = acc_v
            done += 1
            prog("1761 Kolibri: план уникальности (каждый слайд)", done, len(tasks))
            print(f"{plat} слайд {k + 1}: {len(acc_v)}/{PLAT[plat]['n']} вариантов, фото {nph}, попыток {tries}, {dt:.0f} с",
                  flush=True)
    prog.close()
    return res


def save_carousel(args) -> str:
    i, items, out = args
    for k, v in enumerate(items):
        im = render_slide(v, k, "c", 1, True)
        _, boxes = cap_layer(k, "c", v["px"], v["dy"], 1, v.get("style", 0))
        for b in boxes:
            if bad := check_box(W, 1440, b):
                raise SystemExit(f"{i}: текст вне безопасной зоны {bad}")
        im.save(Path(out) / f"sort_{k + 1}_{i}_1761.jpg", quality=93)
    return str(i)


def save_video(args) -> str:
    i, items, out = args
    fr = WORK / "frames" / f"v{i:03d}"
    fr.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1761_0000 + i)
    ins, fc, labels = [], [], []
    for k, v in enumerate(items):
        _, boxes = cap_layer(k, "v", v["px"], v["dy"], 1, v.get("style", 0))
        for b in boxes:                                  # план проверил зону на ПК; ±4 px — разница растеризации шрифта на ноутбуке
            if bad := check_box(W, 1920, (b[0] + 4, b[1] + 4, b[2] - 4, b[3] - 4)):
                raise RuntimeError(f"{i}: текст вне безопасной зоны {bad}")
        p = fr / f"{k + 1}.bmp"                          # без сжатия: быстрее PNG, ffmpeg читает один раз
        render_slide(v, k, "v", 1, True).save(p)
        n = round(K5.DUR[k] * rng.uniform(0.95, 1.06) * 30)
        ins += ["-i", str(p)]
        fc.append(f"[{k}:v]format=yuv420p,loop=loop={n - 1}:size=1:start=0,settb=1/30,setpts=N[s{k}]")
        labels.append((f"[s{k}]", n))
    total = sum(n for _, n in labels) / 30
    fc.append("".join(x for x, _ in labels) + f"concat=n={len(labels)}:v=1:a=0[v]")
    music = str(K5.MUSIC[(i - 1) % len(K5.MUSIC)])
    ss = rng.uniform(0.0, 6.0)
    ins += ["-ss", f"{ss:.2f}", "-t", f"{total + 0.3:.2f}", "-i", music]
    fc.append(f"[8:a]atrim=0:{total:.3f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,"
              f"loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=in:d=0.3,afade=t=out:st={total - 1.0:.3f}:d=1.0[a]")
    dest = Path(out) / f"1761_kolibri_yt_{i:03d}_1761.mp4"
    tmp = dest.with_name(dest.stem + ".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                    "-t", f"{total:.3f}", "-r", "30", "-c:v", "h264_nvenc", "-preset", "p1", "-rc", "vbr", "-cq", "27",
                    "-maxrate", "6M", "-bufsize", "12M", "-pix_fmt", "yuv420p", "-colorspace", "bt709",
                    "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "160k",
                    "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
                    "-metadata:s:v:0", "encoder=", "-metadata:s:v:0", "handler_name=", "-metadata:s:a:0", "handler_name=",
                    "-movflags", "+faststart", str(tmp)], check=True, timeout=300)
    tmp.replace(dest)
    for f in list(fr.glob("*.png")) + list(fr.glob("*.bmp")):
        f.unlink()
    fr.rmdir()
    return dest.name


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--src", default="new", choices=("new", "old"))
    ap.add_argument("--margin", type=int, default=MARGIN)
    ap.add_argument("--build", choices=("TT", "YT"))
    ap.add_argument("--jobs", type=int, default=12)
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--part", default="", help="i/k — взять каждую k-ю строку начиная с i (несколько процессов без пересечений)")
    ap.add_argument("--only", default="", help="TT:1,4,6;YT:4 — пересчитать только эти слайды и слить с планом")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    pj = WORK / f"plan_{a.src}.json"
    if a.plan:
        only, base = None, None
        if a.only:
            only = [(pp, int(x) - 1) for part in a.only.split(";") for pp, xs in [part.split(":")] for x in xs.split(",")]
            base = json.loads(pj.read_text(encoding="utf-8"))
        res = plan(a.src, a.margin, only, base)
        pj.write_text(json.dumps({pl: {str(kk): vv for kk, vv in d.items()} for pl, d in res.items()}), encoding="utf-8")
        for plat in res:
            n = min(len(res[plat][k]) for k in res[plat])
            print(f"ИТОГО {plat}: можно собрать {n} из {PLAT[plat]['n']} (мин. по слайдам)", flush=True)
        return 0
    if a.build:
        res = json.loads(pj.read_text(encoding="utf-8"))[a.build]
        n = min(len(res[str(k)]) for k in range(8))
        if a.limit:
            n = min(n, a.limit)
        out = OUT[a.build] if a.src == "new" else WORK / f"test_{a.build}"
        out.mkdir(parents=True, exist_ok=True)
        jobs = [(i + 1, [res[str(k)][i] for k in range(8)], str(out)) for i in range(n)]
        if a.part:
            pi, pk = map(int, a.part.split("/"))
            jobs = jobs[pi::pk]
        if a.reverse:
            jobs = jobs[::-1]
        fn = save_carousel if a.build == "TT" else save_video
        done = {p.name for p in out.glob("*")}
        jobs = [j for j in jobs if (f"sort_8_{j[0]}_1761.jpg" if a.build == "TT" else f"1761_kolibri_yt_{j[0]:03d}_1761.mp4") not in done]
        t0 = time.time()
        from core.farm_node import Progress
        prog = Progress(f"build_1761_kolibri.py --build {a.build}")
        with ProcessPoolExecutor(a.jobs if a.build == "TT" else min(a.jobs, 6)) as ex:
            for c, _ in enumerate(ex.map(fn, jobs), 1):
                prog(f"1761 Kolibri {a.build}: сборка", c, len(jobs))
                if c % 25 == 0:
                    print(f"  {a.build}: {c}/{len(jobs)}  {c / ((time.time() - t0) / 60):.0f}/мин", flush=True)
        prog.close()
        print(f"готово {a.build}: {len(jobs)} → {out} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
