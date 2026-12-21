#!/usr/bin/env python3
"""POST-2359 DateMyAge — повтор ТЗ 2172 «lessons after losing my husband at 56» с НОВЫМ визуалом и немного драмы (14.12).

ТЗ: «дублируем тз — потестируй сам поменять текста немного, визуал тоже меняем и добавляем немного драмы;
1000 каруселей + 1000 каруселей переделаем в видео». Юзер: «на слайд одна вариация» → 6 кадров Flow
(downloads/2359/flow/<слайд>a_*.jpg): обложка у окна с дождём в его рубашке, ужин на одного, его очки, тюльпаны в
саду, ноутбук (сайт DateMyAge перспективой, как 2172), его фото и цветы.
Тексты — output/_work/2359/TEXTS_2359.md: смысл и факты брифа, чуть больше драмы и под новые кадры, A/B/C на слайд.
Сборка — build_2172_datemyage (переносы по смыслу, тень/ореол, экран ноутбука), разница между каруселями: версии
текста (3⁶), шрифт, зеркало, кроп ≤ 1,3 (лимит каруселей 1,6), цвет/зерно, сдвиг текста; потом PUB.
Видео 9:16 из тех же слайдов (своя раскладка в безопасной рамке 9:16): обложка 2 с + 5 слайдов по 2,6 с = 15 с,
жёсткие склейки, грустное пианино −14 LUFS.

  python build_2359_datemyage.py --test                  → output/_work/2359/test (4 карусели + 4 видео)
  python build_2359_datemyage.py --carousels 1000        → output/2359_datemyage_carousel_1000 (после PUB)
  python build_2359_datemyage.py --videos --jobs 8 [--reverse]  → output/2359_datemyage_TT_200_p1…p5
"""
from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2172_datemyage as M  # noqa: E402

ID = "2359"
M.ID = ID
M.FLOW = ROOT / "downloads" / ID / "flow"
M.WORK = WORK = ROOT / "output" / "_work" / ID
SITES = sorted(p for p in M.SITE.glob("*") if p.suffix.lower() in M.IMG)       # скрины сайта из 2172
FPS = 30
SLIDE_NF = [60] + [78] * 5                       # обложка 2 с, слайды по 2,6 с
NF = sum(SLIDE_NF)
DUR = NF / FPS
NOCID = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
TREND = ROOT / "downloads" / "drops_ghost" / "music"
# видео — TikTok: трендовые звуки под настроение (юзер 14.12: «в тт и инсте ставь подходящие трендовые песни, ютуб как всегда»)
TRACKS = [TREND / "piano_hush_7673184751242676258.mp3", TREND / "paper_moon_static_7684150368565250075.mp3",
          TREND / "wyw_sweetie_7693157397116799762.mp3"]
COUNTS = {"TT": 1000}
CHUNK = 200


def texts() -> dict[int, list[tuple[str, str]]]:
    src = (WORK / "TEXTS_2359.md").read_text(encoding="utf-8")
    out: dict[int, list[tuple[str, str]]] = {}
    for blk in re.split(r"\n## ", src)[1:]:
        k = int(blk.split()[0])
        vs = re.findall(r"^([ABC]): (.+?)(?:\n   (.+?))?$", blk, re.M)
        out[k] = [(h.strip(), (b or "").strip()) for _, h, b in vs]
        assert len(out[k]) == 3, (k, out[k])
    assert sorted(out) == [1, 2, 3, 4, 5, 6]
    return out


M.TX = texts()
M.KEEP = M.KEEP + ("for two", "his chair", "his glasses", "his photo", "his favorite tulips", "every week",
                   "the tears", "this kind of grief")


def bg(p: Path, rng: random.Random, mirror: bool, top: bool = False) -> Image.Image:
    """Кадр один на слайд → разнообразие кропом: зум 1,0–1,3 (лимит каруселей 1,6), окно в любом месте;
    top — окно у верхнего края (экран ноутбука ниже текста)."""
    im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
    if mirror:
        im = ImageOps.mirror(im)
    z = rng.uniform(1.06, 1.22) if top else rng.uniform(1.0, 1.3)
    im = ImageOps.fit(im, (M.W, M.H), Image.Resampling.LANCZOS)
    cw, ch = M.W / z, M.H / z
    x0, y0 = rng.uniform(0, M.W - cw), (rng.uniform(0, 0.15) if top else rng.uniform(0, 1)) * (M.H - ch)
    assert z <= 1.6
    return im.resize((M.W, M.H), Image.Resampling.LANCZOS, box=(x0, y0, x0 + cw, y0 + ch))


M.bg = bg
_mask0 = M.B49._screen_mask


def _mask_soft(a):
    """Экран 5b (кухня, лампа над столом) чуть темнее и холоднее, чем у 2172: R≈230, B−R≈14 → прежний порог (R>232 или
    B−R>22) его не видит. Сначала прежняя маска, потом мягче: светлый холодно-белый, крупное пятно ≥ 5 % кадра."""
    m = _mask0(a)
    if m is not None:
        return m
    from scipy import ndimage
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    m = (r > 212) & (g > 222) & (b > 228) & (b - r < 30)
    m = ndimage.binary_fill_holes(ndimage.binary_opening(m, iterations=3))
    lab, n = ndimage.label(m)
    if not n:
        return None
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    k = int(sizes.argmax()) + 1
    return (lab == k) if sizes[k - 1] >= m.size * 0.05 else None


M.B49._screen_mask = _mask_soft
FRAMES = [M.pool(k)[0] for k in range(1, 7)]


def frames(n: int, seed: int) -> list[Path]:
    """Вариации кадров (<слайд>a, b, …): у каждой карусели/видео своё сочетание, поровну по кругу со сдвигом."""
    rng = random.Random(f"{seed}-{n}-frames")
    out = []
    for k in range(1, 7):
        pl = M.pool(k)
        out.append(pl[(n + rng.randrange(len(pl))) % len(pl)])
    return out


def safe_carousel(n: int, seed: int, rng: random.Random, vers: list[int], fam: int) -> list:
    """Экран ноутбука не нашёлся на выбранном кадре слайда 5 (после кропа) → тот же ролик с другим кадром/кропом."""
    fr = frames(n, seed)
    for att in range(4):
        try:
            return M.carousel(fr, SITES[n % len(SITES)], random.Random(f"{seed}-{n}-{att}") if att else rng, vers, fam)
        except RuntimeError as e:
            if "экран" not in str(e) or att == 3:
                raise
            pl = M.pool(5)
            fr = fr[:4] + [pl[(pl.index(fr[4]) + 1) % len(pl)]] + fr[5:]
    raise RuntimeError("не собралась")


def vertical() -> None:
    """Раскладка 9:16 для видео: безопасная рамка рилсов x 140–940, y 200–1540."""
    M.W, M.H = 1080, 1920
    M.X0, M.X1, M.Y0, M.Y1 = 140, 940, 200, 1540


def square() -> None:
    """Раскладка каруселей 3:4 (как в 2172): x 180–900, y 6–78 %."""
    M.W, M.H = 1080, 1440
    M.X0, M.X1, M.Y0, M.Y1 = 180, 900, round(1440 * 0.06) + 6, round(1440 * 0.78) - 6


# ---------------- карусели ----------------
def one_carousel(args) -> int:
    n, out, seed = args
    square()
    rng = random.Random(seed * 1000 + n)
    vers = [rng.randrange(3) for _ in range(6)]
    fam = rng.randrange(len(M.FONTS))
    for k, im in enumerate(safe_carousel(n, seed, rng, vers, fam), 1):
        im.convert("RGB").save(out / f"sort_{k}_{n}_{ID}.jpg", quality=94)
    return n


def carousels(total: int, out: Path, seed: int, jobs: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(jobs) as ex:
        list(ex.map(one_carousel, [(n, out, seed) for n in range(1, total + 1)]))


# ---------------- видео ----------------
def music_starts(path: Path) -> list[float]:
    import numpy as np
    cache = WORK / f"music_{path.stem}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    sec = len(x) // 8000
    db = 20 * np.log10(np.sqrt((x[:sec * 8000].reshape(sec, 8000) ** 2).mean(1)) + 1e-6)
    top = np.percentile(db, 90)
    n = int(DUR) + 1
    out = [float(s) for s in range(0, int(sec - DUR - 1)) if db[s:s + n].min() > top - 20 and db[s:s + n].mean() > top - 9]
    cache.write_text(json.dumps(out or [0.0]))
    return out or [0.0]


def audio(track: Path, ss: float, dest: Path) -> None:
    af = f"atrim=0:{DUR:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.3,afade=t=out:st={DUR - 1.2:.3f}:d=1.2"
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{ss:.2f}", "-i", str(track), "-vn", "-af",
                        f"{af},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_LRA={m['input_lra']}:"
          f"measured_TP={m['input_tp']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.2f}", "-i", str(track), "-vn", "-af",
                    f"{af},{ln},aresample=44100", "-ac", "2", str(dest)], check=True)


def video(n: int, dest: Path, seed: int = 23595) -> Path:
    from core import gpu_ffmpeg as G
    from core.farm_node import local_dir
    vertical()
    rng = random.Random(seed * 1000 + n)
    vers = [rng.randrange(3) for _ in range(6)]
    fam = rng.randrange(len(M.FONTS))
    slides = safe_carousel(n, seed, rng, vers, fam)
    tdir = local_dir(WORK / "tmp")
    tdir.mkdir(parents=True, exist_ok=True)
    stem = tdir / f"{dest.stem}.{random.randrange(10 ** 9)}"
    ins, fc = [], []
    for k, im in enumerate(slides):
        p = Path(f"{stem}_{k}.jpg")
        im.convert("RGB").save(p, quality=95)
        ins += ["-i", str(p)]
        fc.append(f"[{k}:v]loop=loop={SLIDE_NF[k] - 1}:size=1:start=0,setpts=N/{FPS}/TB,setsar=1,format=yuv420p[s{k}]")
    fc.append("".join(f"[s{k}]" for k in range(6)) + "concat=n=6:v=1:a=0[v]")
    tr = TRACKS[(n + rng.randrange(len(TRACKS))) % len(TRACKS)]
    wav = Path(f"{stem}.wav")
    audio(tr, rng.choice(music_starts(tr)) + round(rng.uniform(0, 0.9), 2), wav)
    part = Path(f"{stem}.part.mp4")
    try:
        for att in range(3):
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(wav), "-filter_complex", ";".join(fc),
                                "-map", "[v]", "-map", "6:a", "-t", f"{DUR:.3f}", "-r", str(FPS),
                                *[("p2" if x == "p5" else x) for x in G.NVENC], "-c:a", "aac", "-b:a", "160k",
                                *G.CLEAN, str(part)], capture_output=True, text=True, timeout=300)
            if r.returncode == 0:
                break
            time.sleep(2 + 3 * att)
        else:
            raise RuntimeError(r.stderr[-300:])
        nb = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v",
                             "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(part)],
                            capture_output=True, text=True).stdout.strip()
        if nb != str(NF):
            raise RuntimeError(f"кадров {nb} из {NF}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        import build_2127_motion as M2
        M2.put(part, dest)
    finally:
        for k in range(6):
            Path(f"{stem}_{k}.jpg").unlink(missing_ok=True)
        wav.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
    return dest


def nas_carousels(dest: Path) -> None:
    """Карусели — одной папкой на NAS (не делим по 200). Сданную целиком папку не трогаем."""
    import evening_queue_1210 as E
    nas = E.MADI + chr(92) + dest.name
    was = len(list(Path(nas).glob("*.jpg"))) if Path(nas).is_dir() else 0
    if was >= 6000:
        print("NAS: карусели уже сданы", nas, was, flush=True)
        return
    r = subprocess.run(["robocopy", str(dest), nas, "*.jpg", "/MT:32", "/R:3", "/W:3", "/NFL", "/NDL", "/NJH", "/NP"],
                       capture_output=True)
    print("NAS карусели:", nas, len(list(Path(nas).glob("*.jpg"))), "robocopy", r.returncode, flush=True)


def vpath(n: int) -> Path:
    k = (n - 1) // CHUNK
    size = min(CHUNK, COUNTS["TT"] - k * CHUNK)
    return ROOT / "output" / f"{ID}_datemyage_TT_{size}_p{k + 1}" / f"{ID}_datemyage_tt_{n:04d}_1.mp4"


def _vjob(n: int) -> str:
    from core.farm_node import Claims
    cl = Claims(WORK / "claims")
    key = f"TT_{n:04d}"
    dest = vpath(n)
    if dest.exists() or not cl.take(key):
        return ""
    for att in range(3):
        try:
            video(n, dest, 23595 + 7919 * att)
            cl.done(key)
            return "ok"
        except Exception as e:  # noqa: BLE001
            print("ошибка", key, att, str(e)[-200:], flush=True)
    cl.drop(key)
    return "bad"


def videos(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    ns = list(range(1, COUNTS["TT"] + 1))
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_datemyage.py")
    t0, made = time.time(), 0
    with ProcessPoolExecutor(jobs) as ex:
        for r in ex.map(_vjob, ns[::-1] if reverse else ns):
            if r == "ok":
                made += 1
                if made % 25 == 0:
                    print(f"  {made} готово здесь, {made / ((time.time() - t0) / 60):.1f}/мин", flush=True)
            prog(f"POST-{ID} DateMyAge видео: сборка", len(list(cl.d.glob("*.done"))), len(ns))
    prog.close()
    print(f"эта машина собрала {made} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def _tvid(n: int) -> str:
    return video(n, WORK / "test" / f"{ID}_video_{n}.mp4").name


def test() -> int:
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in list(out.glob("*.jpg")) + list(out.glob("*.mp4")):
        f.unlink()
    t0 = time.time()
    with ProcessPoolExecutor(8) as ex:
        fc = ex.map(one_carousel, [(n, out, 23590) for n in range(1, 5)])
        fv = ex.map(_tvid, range(1, 5))
        list(fc), print(list(fv), flush=True)
    print(f"тест за {time.time() - t0:.0f} с", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--carousels", type=int, default=0)
    ap.add_argument("--videos", action="store_true")
    ap.add_argument("--all", action="store_true", help="карусели 1000 → PUB → NAS, потом видео (для очереди)")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    print("кадров по слайдам:", [len(M.pool(k)) for k in range(1, 7)], "скринов сайта:", len(SITES), flush=True)
    if a.test:
        return test()
    if a.carousels:
        raw = WORK / f"raw_{a.carousels}"
        carousels(a.carousels, raw, 23590, 14)
        dest = ROOT / "output" / f"{ID}_datemyage_carousel_{a.carousels}"
        subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(dest), "--jobs", "16"], check=True)
        print("PUB:", dest, len(list(dest.glob("*.jpg"))), flush=True)
    if a.all:
        dest = ROOT / "output" / f"{ID}_datemyage_carousel_1000"
        if len(list(dest.glob("*.jpg"))) < 6000:
            raw = WORK / "raw_1000"
            carousels(1000, raw, 23590, 12)
            subprocess.run([sys.executable, str(ROOT / "pub_booster.py"), str(raw), str(dest), "--jobs", "16"], check=True)
        n = len(list(dest.glob("*.jpg")))
        print("карусели после PUB:", n, flush=True)
        if n >= 6000:
            nas_carousels(dest)
        return videos(a.jobs, a.reverse)
    if a.videos:
        return videos(a.jobs, a.reverse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
