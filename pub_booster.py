"""Прогон фото через движок Photo Unique Booster без кликов (юзер 26.11: «прогонять через PUB скриптом, нули убирать»).

Программа (PySide6) на каждый файл запускает свой ffmpeg (extensions/ffmpeg.exe) — команда перехвачена 26.11:
  ffmpeg -y -i IN -filter_complex [0:v]eq=brightness=B:contrast=C,unsharp=13:13:S,
         drawgrid=width=GW:height=GH:thickness=1:color=black@A[vout] -map [vout] OUT_0.jpg
Диапазоны — из её файла settings (яркость/контраст/резкость ±N %, сетка min–max % прозрачности), размер ячейки сетки
20–200 px, резкость ×0,03 на 1 % (по 7 перехваченным командам). Отключённые в settings эффекты не применяются.
Имена — как у исходника (без «_0»), метаданные убираются (strip_jpeg_meta).

Качество (23.12, 2560: «паб оч сильно сжимает»): сама программа сохраняет JPEG с настройкой ffmpeg по умолчанию —
~130 КБ на слайд, SSIM 0,90 к тому же кадру без сжатия. Юзер: «пусть больше не сжимает качество» → по умолчанию
-qmin 1 -q:v 1 (максимум у ffmpeg): ~560 КБ — как у исходника, SSIM 0,991, PSNR 46,5 (q 2: 410 КБ, 0,984). Эффекты и
отпечаток (dHash от исходника ~3 бита) те же — уникальность даёт фильтр, а не сжатие. --q 0 — как в программе.

  python pub_booster.py <папка_вход> <папка_выход> [--jobs 16] [--seed N]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PUB = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Photo Unique Booster"
FFMPEG = PUB / "extensions" / "ffmpeg.exe"


def settings() -> dict:
    return json.loads((PUB / "settings").read_text(encoding="utf-8-sig"))["general"]


def chain(g: dict, rng: random.Random) -> str:
    f = []
    b = g["brightness"]
    c = g["contrast"]
    eq = []
    if b["status"]:
        eq.append(f"brightness={rng.uniform(b['min'], b['max']) / 100}")
    if c["status"]:
        eq.append(f"contrast={1 + rng.uniform(c['min'], c['max']) / 100}")
    if eq:
        f.append("eq=" + ":".join(eq))
    s = g["sharpness"]
    if s["status"]:
        f.append(f"unsharp=13:13:{rng.uniform(s['min'], s['max']) * 0.03}")
    if g.get("horizontal_flip", {}).get("current_text") in ("Да", "Yes") or \
            (g.get("horizontal_flip", {}).get("current_text") == "Случайно" and rng.random() < 0.5):
        f.append("hflip")
    n = g.get("add_noise", {})
    if n.get("status"):
        f.append(f"noise=alls={rng.uniform(n['min'], n['max']):.2f}:allf=t")
    gr = g["add_grid"]
    if gr["status"]:
        f.append(f"drawgrid=width={rng.uniform(20, 200)}:height={rng.uniform(20, 200)}:thickness=1:"
                 f"color={gr.get('color', 'black')}@{rng.uniform(gr['min'], gr['max']) / 100}")
    return "[0:v]" + ",".join(f or ["null"]) + "[vout]"


def run(src: Path, dst: Path, jobs: int, seed: int | None, q: int = 1) -> int:
    g = settings()
    dst.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in src.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    rng0 = random.Random(seed)
    tasks = [(p, chain(g, random.Random(rng0.random()))) for p in files]

    def one(t):
        p, fc = t
        out = dst / (p.stem + ".jpg")
        qa = ["-qmin", "1", "-q:v", str(q)] if q else []
        r = subprocess.run([str(FFMPEG), "-v", "error", "-y", "-i", str(p), "-filter_complex", fc, "-map", "[vout]",
                            *qa, str(out)], capture_output=True, text=True, cwd=str(PUB))
        return p.name, r.returncode, r.stderr[-200:]

    bad = 0
    with ThreadPoolExecutor(jobs) as ex:
        for i, (name, rc, err) in enumerate(ex.map(one, tasks), 1):
            if rc:
                bad += 1
                print("ошибка", name, err, flush=True)
            if i % 500 == 0:
                print(f"  {i}/{len(tasks)}", flush=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "strip_jpeg_meta.py"), str(dst)])
    print(f"готово {len(tasks) - bad}/{len(tasks)} → {dst}")
    return 1 if bad else 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--jobs", type=int, default=16)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--q", type=int, default=1, help="качество JPEG у ffmpeg: 1 — максимум (по умолчанию), 0 — как в PUB")
    a = ap.parse_args()
    return run(Path(a.src).resolve(), Path(a.dst).resolve(), a.jobs, a.seed, a.q)


if __name__ == "__main__":
    raise SystemExit(main())
