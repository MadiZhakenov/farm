#!/usr/bin/env python3
"""POST-2562 «тест»: 20 рождественских нарезок игровых стримов в стиле рефа (IG Dd1Ttg3AC2y).

Реф: чистый геймплей (CS 1.6, снежная карта, снежки), игра полосой 1080×924 по центру кадра 1080×1920 на чёрном,
без текста и вебки, ~20 с, звук игры около −14 LUFS.

  python build_2562_xmas.py            → все клипы из output/_work/2562/clips.json → output/2562_xmas/
  python build_2562_xmas.py 3 7        → только клипы 3 и 7
  python build_2562_xmas.py --test     → 4 первых клипа ещё и в output/_work/2562/test/

Каждый клип: распаковка cuvid с обрезкой/масштабом сразу в распаковщике (кадры в обычной памяти) → pad на чёрный →
NVENC; звук — статичное усиление до −14 LUFS + лимитер. Проверки: 1080×1920/30 к/с, bad_frames по полосе игры,
покадровая сверка с исходником (k−3…k+3), громкость −17…−12 LUFS, метаданные чистые.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import gpu_ffmpeg as G  # noqa: E402
from core.gpu_slots import gpu_slot  # noqa: E402

SRC = ROOT / "downloads" / "2562" / "seg"          # нарезанные куски источников (h264, 30 к/с)
WORK = ROOT / "output" / "_work" / "2562"
OUT = ROOT / "output" / "2562_xmas"
TEST = WORK / "test"
PROG = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
W, H, FPS = 1080, 1920, 30
ASPECT = 1080 / 924                                 # полоса игры как в рефе
TARGET_LUFS = -14.0


def progress(stage: str, done: int, total: int) -> None:
    PROG.parent.mkdir(parents=True, exist_ok=True)
    PROG.write_text(json.dumps({"project": "2562 рождественские стримы", "stage": stage, "done": done,
                                "total": total, "ts": time.time()}, ensure_ascii=False), encoding="utf-8")


def even(x: float) -> int:
    return int(round(x / 2)) * 2


def probe_full(p: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate:format=duration",
                        "-of", "json", str(p)], capture_output=True, text=True)
    return json.loads(r.stdout)


def loudness(p: Path, ss: float | None = None, t: float | None = None) -> float:
    cmd = ["ffmpeg", "-hide_banner", "-nostats"]
    if ss is not None:
        cmd += ["-ss", f"{ss:.3f}"]
    if t is not None:
        cmd += ["-t", f"{t:.3f}"]
    cmd += ["-i", str(p), "-vn", "-af", "ebur128", "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else -70.0


def geometry(c: dict, sw: int, sh: int) -> tuple[int, int, int, int, int]:
    """(x, y, cw, ch, band_h): обрезка исходника под полосу аспекта ASPECT (по высоте целиком, бока срезаются)."""
    aspect = c.get("aspect", ASPECT)
    bh = even(W / aspect)
    y = even(c.get("ytop", 0) * sh / 1080)           # срезать сверху (водяной знак/полоса записи), в px 1080p
    ch = even(sh - y - c.get("ybot", 0) * sh / 1080)
    cw = even(min(sw, ch * aspect))
    ch = even(cw / aspect) if cw < ch * aspect - 2 else ch
    cx = c.get("cx", 0.5) * sw
    x = even(max(0, min(sw - cw, cx - cw / 2)))
    return x, y, cw, ch, bh


def render(c: dict, dest: Path) -> dict:
    src = SRC / c["seg"]
    info = probe_full(src)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    sw, sh = int(vs["width"]), int(vs["height"])
    x, y, cw, ch, bh = geometry(c, sw, sh)
    t0, dur = float(c.get("t0", 0)), float(c["dur"])
    gain = TARGET_LUFS - loudness(src, t0, dur) + c.get("gain_fix", 0.0)   # gain_fix: поправка после лимитера
    gain = max(-20.0, min(28.0, gain))
    pad_y = even((H - bh) / 2)
    if vs["codec_name"] in ("h264", "hevc"):
        inp = G.gpu_input(src, crop=(x, y, cw, ch), resize=(W, bh), ss=t0 if t0 > 0 else None)
        vf = f"[0:v]fps={FPS},setsar=1,pad={W}:{H}:0:{pad_y}:black,format=yuv420p[v]"
    else:
        inp = (["-ss", f"{t0:.3f}"] if t0 > 0 else []) + ["-i", str(src)]
        vf = (f"[0:v]crop={cw}:{ch}:{x}:{y},scale={W}:{bh}:flags=lanczos,fps={FPS},setsar=1,"
              f"pad={W}:{H}:0:{pad_y}:black,format=yuv420p[v]")
    af = (f"[0:a]aresample=48000,volume={gain:.2f}dB,alimiter=limit=0.89:level=disabled,"
          f"afade=t=out:st={dur - 0.35:.3f}:d=0.35[a]")
    tmp = dest.with_suffix(".tmp.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", *inp, "-t", f"{dur:.3f}", "-filter_complex", vf + ";" + af,
           "-map", "[v]", "-map", "[a]", "-r", str(FPS), *G.NVENC, "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           *G.CLEAN, str(tmp)]
    with gpu_slot():
        r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    tmp.replace(dest)
    return {"x": x, "y": y, "cw": cw, "ch": ch, "bh": bh, "pad_y": pad_y, "gain": round(gain, 2), "sw": sw, "sh": sh}


def frames_gray(cmd_in: list, vf: str, w: int, h: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", *cmd_in, "-vf", vf + f",scale={w}:{h}:flags=area,format=gray",
                         "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)


def check(c: dict, dest: Path, g: dict) -> list:
    """Проверки готового клипа; пусто — ок."""
    bad = []
    info = probe_full(dest)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    aus = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if (int(vs["width"]), int(vs["height"])) != (W, H) or vs["r_frame_rate"] != f"{FPS}/1":
        bad.append(("формат", vs["width"], vs["height"], vs["r_frame_rate"]))
    if not aus or aus[0].get("sample_rate") not in ("44100", "48000"):
        bad.append(("звук", aus[0].get("sample_rate") if aus else None))
    dur = float(info["format"]["duration"])
    if abs(dur - c["dur"]) > 0.15:
        bad.append(("длительность", round(dur, 2)))
    lu = loudness(dest)
    if not -17.0 <= lu <= -12.0:
        bad.append(("громкость", lu))
    # bad_frames по полосе игры (чёрные поля не считаем)
    band = f"crop={W}:{g['bh']}:0:{g['pad_y']}"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", str(dest), "-vf", band + ",scale=54:96",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3)
    bf = G.bad_frames_arr(fr)
    if bf:
        bad.append(("bad_frames", bf[:10]))
    # покадровая сверка с исходником: тот же кроп/масштаб, сравнение с k−3…k+3
    w8, h8 = 108, even(g["bh"] / 10)
    out = frames_gray(["-i", str(dest)], band, w8, h8)
    src = SRC / c["seg"]
    t0 = float(c.get("t0", 0))
    exp = frames_gray((["-ss", f"{t0:.3f}"] if t0 > 0 else []) + ["-i", str(src), "-t", f"{c['dur'] + 0.2:.3f}"],
                      f"crop={g['cw']}:{g['ch']}:{g['x']}:{g['y']},scale={W}:{g['bh']},fps={FPS}", w8, h8)
    n = min(len(out), len(exp))
    if len(out) < round(c["dur"] * FPS) - 2:
        bad.append(("кадров", len(out)))
    flags = []
    for f in range(n):
        d = {dk: float(np.abs(out[f] - exp[f + dk]).mean()) for dk in range(-3, 4) if 0 <= f + dk < len(exp)}
        best = min(d, key=d.get)
        if d[best] > 16:
            flags.append((f, "мусор", round(d[best], 1)))
        elif best != 0 and d[0] - d[best] > 0.8:
            flags.append((f, best, round(d[0] - d[best], 2)))
    if flags:
        bad.append(("сверка", flags[:8], len(flags)))
    tags = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json",
                           str(dest)], capture_output=True, text=True).stdout
    tg = json.loads(tags)
    ft = {k: v for k, v in (tg.get("format", {}).get("tags") or {}).items()
          if k not in ("major_brand", "minor_version", "compatible_brands")}
    if ft:
        bad.append(("метаданные", ft))
    return bad


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    clips = json.loads((WORK / "clips.json").read_text(encoding="utf-8"))
    sel = [c for c in clips if not args or str(c["n"]) in args]
    OUT.mkdir(parents=True, exist_ok=True)
    rp = WORK / "report.json"
    report = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
    done = [0]

    def one(c: dict) -> None:
        dest = OUT / f"2562_xmas_{c['n']:02d}.mp4"
        for attempt in range(3):
            g = render(c, dest)
            bad = check(c, dest, g)
            if not bad:
                break
            lu = [v for k, v in bad if k == "громкость"]
            if lu:                                   # лимитер съел громкость пикового звука — добавляем разницу
                c = {**c, "gain_fix": c.get("gain_fix", 0.0) + TARGET_LUFS - lu[0]}
        report[str(c["n"])] = {"file": dest.name, "game": c.get("game"), "seg": c["seg"], "bad": bad, **g}
        done[0] += 1
        progress("сборка + проверка", done[0], len(sel))
        print(f"{c['n']:02d} {c.get('game','')[:28]:28s} {'OK' if not bad else bad}", flush=True)

    from concurrent.futures import ThreadPoolExecutor
    progress("сборка + проверка", 0, len(sel))
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, sel))
    progress("готово", len(sel), len(sel))
    rp.write_text(json.dumps(dict(sorted(report.items(), key=lambda kv: int(kv[0]))), ensure_ascii=False, indent=1,
                             default=str), encoding="utf-8")
    if "--test" in sys.argv:
        TEST.mkdir(parents=True, exist_ok=True)
        for c in sel[:4]:
            shutil.copy2(OUT / f"2562_xmas_{c['n']:02d}.mp4", TEST / f"2562_xmas_{c['n']:02d}.mp4")
    return 0 if all(not report[str(c["n"])]["bad"] for c in sel) else 1


if __name__ == "__main__":
    sys.exit(main())
