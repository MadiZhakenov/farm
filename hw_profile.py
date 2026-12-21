#!/usr/bin/env python3
"""Профиль железа один раз (письмо юзера 24.11): потолки NVENC / NVDEC / канала python→ffmpeg на ПК → hw_profile.json.
Движок (farm_engine) берёт отсюда число кодировщиков и потоков; ручной подбор на каждый запуск больше не нужен.
  python hw_profile.py"""
import json, os, re, subprocess, time, threading
from pathlib import Path
import numpy as np, psutil
ROOT = Path(__file__).resolve().parent
W, H, FR = 1080, 1920, 300


def enc_fps(sessions, preset):
    def one(res):
        t0 = time.time()
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=30", "-frames:v", str(FR), "-c:v", "h264_nvenc",
                        "-preset", preset, "-cq", "23", "-f", "null", "-"], check=True)
        res.append(time.time() - t0)
    res = []
    th = [threading.Thread(target=one, args=(res,)) for _ in range(sessions)]
    t0 = time.time(); [t.start() for t in th]; [t.join() for t in th]
    return round(sessions * FR / (time.time() - t0))


def pipe_fps(sessions):
    frame = (np.random.rand(H * 3 // 2, W) * 255).astype(np.uint8).tobytes()
    def one():
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
                              "-c:v", "h264_nvenc", "-preset", "p1", "-cq", "23", "-f", "null", "-"], stdin=subprocess.PIPE)
        for _ in range(FR): p.stdin.write(frame)
        p.stdin.close(); p.wait()
    th = [threading.Thread(target=one) for _ in range(sessions)]
    t0 = time.time(); [t.start() for t in th]; [t.join() for t in th]
    return round(sessions * FR / (time.time() - t0))


def dec_fps(src):
    t0 = time.time()
    r = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "h264_cuvid", "-i", str(src), "-f", "null", "-"], capture_output=True)
    n = int(float(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries", "stream=nb_read_packets",
                                  "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip().split(",")[0] or 0))
    return round(n / (time.time() - t0))


prof = dict(cpu_logical=psutil.cpu_count(), cpu_physical=psutil.cpu_count(logical=False), ram_gb=round(psutil.virtual_memory().total / 2 ** 30),
            gpu=subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip())
prof["nvenc_fps"] = {f"{p}x{s}": enc_fps(s, p) for p in ("p1", "p4") for s in (1, 2, 3)}
prof["pipe_yuv_fps"] = {str(s): pipe_fps(s) for s in (1, 2, 3, 4)}
src = next((p for p in (ROOT / "downloads/1818/wrong_twin").glob("ep*.mp4")), None)
prof["nvdec_fps_1080x1920"] = dec_fps(src) if src else None
best = max(prof["pipe_yuv_fps"], key=lambda k: prof["pipe_yuv_fps"][k])
prof["engine"] = dict(encoders=int(best), preset="p1", note="число кодировщиков = лучший замер канала python→NVENC")
(ROOT / "hw_profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(prof, ensure_ascii=False, indent=1))
