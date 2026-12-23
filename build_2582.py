#!/usr/bin/env python3
"""POST-2582 тестовый контент (23.12): 150 нарезок × 10 с из прогулки \\NAS\office\Прогулка\IMG_1072.MOV, только 10:00–49:00.

Юзер: «просто нарезки и всё, никакого текста»; «параметры наши: 1080×1920, 30 к/с и т. п.»; «нормальные качественные и по
кадрам нормальные». Звук — свой, громкость −14 LUFS. Без музыки, плашек, эффектов.

  1. анализ: видеокарта распаковывает весь отрезок (hevc_cuvid, сразу 320×180), 6 к/с — яркость, резкость, тряска;
  2. выбор: 150 непересекающихся окон по 10 с с лучшей суммой (динамика), без смазанных/тёмных/дёрганых кусков;
  3. сборка: hevc_cuvid → кадры в память (поворот, 60 → 30 к/с) → NVENC; громкость подгоняется точно;
  4. проверка каждого: 1080×1920, 30 к/с, 10 с, звук 48 кГц −17…−12 LUFS, bad_frames, метаданные.

  python build_2582.py plan | render [--jobs 4]
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402

SRC = ROOT / "downloads" / "2582" / "IMG_1072.MOV"
WORK = ROOT / "output" / "_work" / "2582"
OUT = ROOT / "output" / "2582_inspoy_150"
T0, T1, DUR, N = 600.0, 2940.0, 10.0, 150
MAX_OVERLAP, OV_PEN = float(__import__("os").environ.get("OV", 2.0)), 0.3
TRANS = float(__import__("os").environ.get("TRANS", 9))  # 9 = только крупное перекрытие; кончики перчатки у края — почти весь бег
DARK = 0.06                                                  # > 6 % кадра почти чёрное (тени и асфальт светлее) — объектив закрыт
AFPS, STEP = 6, 0.5                                          # кадров в секунду для анализа, шаг сетки окон


def analyse() -> np.ndarray:
    """(t, яркость, резкость, движение) на 6 к/с; 4 куска параллельно, распаковка на видеокарте."""
    cache = WORK / "analysis.npy"
    if cache.exists():
        return np.load(cache)
    parts = 4
    span = (T1 - T0) / parts

    def part(i: int) -> np.ndarray:
        ss = T0 + i * span
        raw = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "hevc_cuvid", "-resize", "320x180", "-ss", f"{ss:.3f}",
                              "-i", str(SRC), "-t", f"{span:.3f}", "-vf", f"fps={AFPS},format=gray", "-f", "rawvideo", "-"],
                             capture_output=True).stdout
        fr = np.frombuffer(raw, np.uint8)
        hw = fr.size // (320 * 180)
        fr = fr[:hw * 320 * 180].reshape(hw, 320, 180)       # после поворота (портрет) 180×320 → (h=320, w=180)
        f = fr.astype(np.float32)
        lap = (f[:, 1:-1, 1:-1] * 4 - f[:, :-2, 1:-1] - f[:, 2:, 1:-1] - f[:, 1:-1, :-2] - f[:, 1:-1, 2:])
        sharp = lap.reshape(hw, -1).var(axis=1)
        bri = f.reshape(hw, -1).mean(axis=1)
        mot = np.r_[0, np.abs(np.diff(f[:, ::4, ::4], axis=0)).reshape(hw - 1, -1).mean(axis=1)]
        dark = (fr.reshape(hw, -1) < 25).mean(axis=1)          # доля почти чёрного: рука/перчатка на объективе, человек вплотную
        blk = fr < 20                                            # перчатка заходит сбоку/сверху: чёрное у краёв кадра
        edge = np.maximum(np.maximum(blk[:, :, :22].mean((1, 2)), blk[:, :, -22:].mean((1, 2))), blk[:, :32, :].mean((1, 2)))
        t = ss + np.arange(hw) / AFPS
        return np.stack([t, bri, sharp, mot, dark, edge], 1)

    with ThreadPoolExecutor(parts) as ex:
        a = np.concatenate(list(ex.map(part, range(parts))))
    WORK.mkdir(parents=True, exist_ok=True)
    np.save(cache, a)
    return a


def choose(a: np.ndarray) -> list[float]:
    from scipy.ndimage import median_filter
    t, bri, sharp, mot, dark, edge = a.T
    ms, mm = np.median(sharp), np.median(mot)
    # рука/перчатка: много почти чёрного ИЛИ чёрное у края, которое появилось на миг (асфальт и тень держатся дольше)
    occl = (dark > DARK) | (edge - median_filter(edge, size=2 * AFPS + 1, mode="nearest") > TRANS)
    good = np.clip(sharp / ms, 0, 1.5)                       # резкость относительно обычной
    bad = (sharp < 0.45 * ms) | (bri < 35) | (bri > 225) | (mot > 3.0 * mm) | occl  # смаз, тьма, пересвет, рывок, перекрыт
    starts = np.arange(T0, T1 - DUR + 1e-6, STEP)
    score = np.empty(len(starts))
    for i, s in enumerate(starts):
        m = (t >= s) & (t < s + DUR)
        score[i] = good[m].mean() - 4.0 * bad[m].mean() - 2.0 * bad[m][:AFPS].mean() - 20.0 * occl[m].any()
    w = int(DUR / STEP)                                       # окно = 20 шагов сетки
    ov = int(MAX_OVERLAP / STEP)                               # соседние окна могут совпасть краем ≤ 2 с — только чтобы
    P = len(starts)                                            # обойти руку в кадре (штраф за каждые 0,5 с совпадения)
    F = np.full((N + 1, P), -np.inf)                           # F[j, s] — лучшая сумма из j окон, последнее начинается в s
    arg = np.full((N + 1, P), -1, int)
    F[1] = score
    for j in range(2, N + 1):
        prev = F[j - 1]
        pm = np.maximum.accumulate(prev)                       # лучший предыдущий старт ≤ s − w (без совпадения)
        pa = np.zeros(P, int)
        for i in range(1, P):
            pa[i] = i if prev[i] >= prev[pa[i - 1]] else pa[i - 1]
        best = np.full(P, -np.inf)
        ba = np.full(P, -1, int)
        best[w:] = pm[:-w]
        ba[w:] = pa[:-w]
        for k in range(w - ov, w):                             # совпадение (w − k) шагов
            c = np.full(P, -np.inf)
            c[k:] = prev[:-k] - OV_PEN * (w - k)
            upd = c > best
            best[upd] = c[upd]
            ba[upd] = (np.arange(P) - k)[upd]
        F[j] = best + score
        arg[j] = ba
    picks, e = [], int(np.argmax(F[N]))
    for j in range(N, 0, -1):
        picks.append(float(starts[e]))
        e = arg[j, e]
    picks.sort()
    sc = {float(s): float(v) for s, v in zip(starts, score)}
    print(f"выбрано {len(picks)} окон; оценка: мин {min(sc[p] for p in picks):.2f}, медиана "
          f"{np.median([sc[p] for p in picks]):.2f}; отброшено {len(starts)} → резерв {(T1 - T0 - N * DUR):.0f} с", flush=True)
    return picks


def lufs(p: Path) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])


def render(k: int, s: float) -> str:
    out = OUT / f"{k}_2582_inspoy.mp4"
    if out.exists() and out.stat().st_size > 200_000:
        return f"{out.name}: уже есть"
    tmp = out.with_name(out.stem + ".part.mp4")
    for _ in range(2):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-c:v", "hevc_cuvid", "-ss", f"{s:.3f}", "-i", str(SRC),
                        "-t", f"{DUR:.3f}", "-map", "0:v:0", "-map", "0:a:0",
                        "-vf", "fps=30,scale=1080:1920:flags=lanczos,setsar=1,format=yuv420p",
                        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,afade=t=in:d=0.05,"
                               f"afade=t=out:st={DUR - 0.15}:d=0.15",
                        *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", *G.CLEAN, str(tmp)], check=True)
        lu = lufs(tmp)
        if not -15.0 <= lu <= -13.0:                        # точная подгонка, видео без перекодирования
            fx = tmp.with_name(tmp.stem + ".v.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-map", "0", "-c:v", "copy", "-af",
                            f"volume={-14 - lu:.2f}dB,alimiter=limit=0.89", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                            *G.CLEAN, str(fx)], check=True)
            fx.replace(tmp)
            lu = lufs(tmp)
        st = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,"
                                        "r_frame_rate,sample_rate:format=duration", "-of", "json", str(tmp)],
                                       capture_output=True, text=True).stdout)
        v = next(x for x in st["streams"] if x["codec_type"] == "video")
        a = next(x for x in st["streams"] if x["codec_type"] == "audio")
        bad = []
        if (v["width"], v["height"], v["r_frame_rate"]) != (1080, 1920, "30/1"):
            bad.append(f"формат {v['width']}×{v['height']} {v['r_frame_rate']}")
        if abs(float(st["format"]["duration"]) - DUR) > 0.07:
            bad.append(f"длина {st['format']['duration']}")
        if a["sample_rate"] != "48000" or not -17 <= lu <= -12:
            bad.append(f"звук {a['sample_rate']} {lu}")
        fr = G.bad_frames(tmp)
        if fr:
            bad.append(f"кадры {fr[:5]}")
        if not bad:
            tmp.replace(out)
            return f"{out.name}: ок · {s / 60:.0f}:{s % 60:04.1f} · {lu:.1f} LUFS"
    return f"{out.name}: БРАК {bad}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    mode = sys.argv[1] if len(sys.argv) > 1 else "plan"
    plan_f = WORK / "plan.json"
    if mode == "plan" or not plan_f.exists():
        picks = choose(analyse())
        plan_f.write_text(json.dumps(picks), encoding="utf-8")
        if mode == "plan":
            return 0
    picks = json.loads(plan_f.read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 4
    with ThreadPoolExecutor(jobs) as ex:
        for r in ex.map(lambda ks: render(*ks), enumerate(picks, 1)):
            print(r, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
