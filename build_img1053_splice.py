#!/usr/bin/env python3
"""IMG_1053 (ТЗ 03.12): склейка из двух кусков одного видео — первый из первой половины, второй из второй, длина = 2 куска (n роликов без повторов кадров).
Исходник: downloads/img1053/IMG_1053.mp4 (720×1280, 100.9 с, прогулка по зимнему двору одним планом, без склеек).
Уникальность — бесплатное разнообразие (правило 24.11): у каждого ролика свои моменты (старты разнесены по исходнику
стратифицированно — пары не повторяются), зеркало, зум ≤ 1.15, лёгкая яркость/контраст.
Звук — родной (шаги/улица), −14 LUFS (numpy BS.1770), на стыке микро-фейд 30 мс.
Сборка: h264_cuvid кроп + масштаб до 1080×1920 → кадры в памяти → NVENC; проверка 300 кадров.

  python build_img1053_splice.py --test               → output/_work/img1053/test (5) + лист
  python build_img1053_splice.py --count 25 --jobs 8  → output/img1053_1_<сек>s_<N>
"""
from __future__ import annotations

import argparse
import functools
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402

SRC = ROOT / "downloads" / "img1053" / "IMG_1053.mp4"
WORK = ROOT / "output" / "_work" / "img1053"
SW, SH = 720, 1280
W, H, FPS = 1080, 1920, 30
DUR = 10.0
NF = int(DUR * FPS)                                        # 300
SRC_DUR = 100.9
HALF = SRC_DUR / 2
LUFS_T = -14.0


def lufs(x: np.ndarray, sr: int = 48000) -> float:
    from scipy.signal import lfilter
    y = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, 0.73248077421585], x, axis=0)
    y = lfilter([1.0, -2.0, 1.0], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    pw = (y.astype(np.float64) ** 2).sum(1)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    cs = np.concatenate([[0.0], np.cumsum(pw)])
    st = np.arange(0, len(pw) - blk + 1, hop)
    z = (cs[st + blk] - cs[st]) / blk
    z = z[-0.691 + 10 * np.log10(z + 1e-12) > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


@functools.lru_cache(maxsize=1)
def pcm() -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(SRC), "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def plan(n: int, seed: int = 1053) -> list[dict]:
    """n роликов без повторов кадров: каждая половина исходника режется на n кусков подряд, ролик = кусок i первой
    половины + кусок perm(i) второй (юзер 03.12: «нужно 20–30 штук → секунд меньше»). Длина ролика = 2 куска."""
    rng = random.Random(seed)
    slot = (HALF - 0.2) / n
    nf1 = int(slot * FPS) - 2                              # кадров в куске (запас 2 кадра на стык слотов)
    perm = list(range(n))
    rng.shuffle(perm)
    rows = []
    for i in range(n):
        a = 0.05 + i * slot + rng.uniform(0, slot - nf1 / FPS)
        b = HALF + 0.05 + perm[i] * slot + rng.uniform(0, slot - nf1 / FPS)
        z = rng.uniform(1.0, 1.15)
        cw, ch = G._even(SW / z), G._even(SH / z)
        cx, cy = G._even(rng.uniform(0, SW - cw)), G._even(rng.uniform(0, SH - ch))
        d = nf1 / FPS
        seg = np.concatenate([pcm()[int(a * 48000):int((a + d) * 48000)], pcm()[int(b * 48000):int((b + d) * 48000)]])
        gain = float(np.clip(LUFS_T - lufs(seg), -10, 24))
        rows.append(dict(i=i, a=round(a, 3), b=round(b, 3), n1=nf1, n2=nf1, crop=(cx, cy, cw, ch),
                         mir=rng.random() < 0.5, br=round(rng.uniform(-0.03, 0.04), 3),
                         ct=round(rng.uniform(0.97, 1.06), 3), sat=round(rng.uniform(0.95, 1.1), 3), gain=round(gain, 2)))
    return rows


def gin(crop: tuple, ss: float, t: float) -> list[str]:
    x, y, w, h = crop
    return ["-c:v", "h264_cuvid", "-crop", f"{y}x{SH - y - h}x{x}x{SW - x - w}", "-resize", f"{W}x{H}",
            "-ss", f"{ss:.3f}", "-t", f"{t + 0.4:.3f}", "-i", str(SRC)]


def nframes(p: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return int(r.stdout.strip().strip(",") or 0)


def render(v: dict, dest: Path) -> None:
    n1, n2 = v["n1"], v["n2"]
    nf, dur = n1 + n2, (n1 + n2) / FPS
    post = (",hflip" if v["mir"] else "") + f",eq=brightness={v['br']}:contrast={v['ct']}:saturation={v['sat']}"
    fc = (f"[0:v]settb=1/{FPS},setpts=N,trim=end_frame={n1},setpts=PTS-STARTPTS{post},setsar=1,format=yuv420p[v0];"
          f"[1:v]settb=1/{FPS},setpts=N,trim=end_frame={n2},setpts=PTS-STARTPTS{post},setsar=1,format=yuv420p[v1];"
          f"[v0][v1]concat=n=2:v=1:a=0[v];"
          f"[0:a]atrim=0:{n1 / FPS:.4f},asetpts=PTS-STARTPTS,afade=t=out:st={n1 / FPS - 0.03:.4f}:d=0.03[a0];"
          f"[1:a]atrim=0:{n2 / FPS:.4f},asetpts=PTS-STARTPTS,afade=t=in:d=0.03[a1];"
          f"[a0][a1]concat=n=2:v=0:a=1,volume={v['gain']:.2f}dB,afade=t=in:d=0.1,afade=t=out:st={dur - 0.25:.3f}:d=0.25,"
          f"alimiter=limit=0.84:level=0,aresample=44100[aud]")
    tmp = dest.with_name(dest.stem + ".part.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *gin(v["crop"], v["a"], n1 / FPS), *gin(v["crop"], v["b"], n2 / FPS),
           "-filter_complex", fc, "-map", "[v]", "-map", "[aud]", "-t", f"{dur:.4f}", "-r", str(FPS),
           *G.NVENC, "-c:a", "aac", "-b:a", "160k", *G.CLEAN, str(tmp)]
    err = ""
    for att in range(3):
        r = subprocess.run(cmd, capture_output=True, text=True)
        err = r.stderr[-400:]
        if r.returncode == 0 and nframes(tmp) == nf:
            tmp.replace(dest)
            return
        time.sleep(1 + att)
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: {err}")


def test() -> int:
    rows = plan(25)[:5]
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(v, out / f"img1053_test_{v['i'] + 1}_{v['a']:.0f}s+{v['b']:.0f}s.mp4") for v in rows]
    t0 = time.time()
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    print(f"5 тестов за {time.time() - t0:.1f} с")
    ins, fl = [], []
    for v, d in jobs:
        for t in (0.3, v["n1"] / FPS - 0.1, v["n1"] / FPS + 0.1, (v["n1"] + v["n2"]) / FPS - 0.3):
            ins += ["-ss", f"{t:.2f}", "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=180:320[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 4) * 180}_{(i // 4) * 320}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(out / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v)
    return 0


def batch(count: int, jobs: int) -> int:
    rows = plan(count)
    dur = round((rows[0]["n1"] + rows[0]["n2"]) / FPS)
    folder = ROOT / "output" / f"img1053_1_{dur}s_{count}"
    folder.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    def one(v):
        dest = folder / f"img1053_{v['i'] + 1:03d}_1.mp4"
        if not dest.exists():
            render(v, dest)

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows))
    print(f"{count} роликов за {(time.time() - t0) / 60:.1f} мин → {folder}", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--count", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    return test() if a.test else batch(a.count, a.jobs) if a.count else 0


if __name__ == "__main__":
    raise SystemExit(main())
