#!/usr/bin/env python3
"""2705: записи клиента (Car thefts, ATM) → 1920×1080, 30 к/с, каждый кадр один раз (трейлер 24 к/с идёт кадр в кадр)."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import core.qos  # noqa: F401

R = Path(__file__).resolve().parent
D, P = R / "downloads" / "2705" / "drive", R / "downloads" / "2705" / "px"
T = R / "output" / "_work" / "2705" / "sheets"


def one(k):
    d = P / f"{k}.mp4"
    if not d.exists():
        t = d.with_suffix(".part.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(D / f"{k}.mp4"), "-an", "-vf", "setpts=N/(30*TB),scale=1920:1080:flags=lanczos,format=yuv420p", "-r", "30",
                        "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "15", "-g", "15", "-bf", "0", str(t)], check=True)
        t.replace(d)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(d), "-vf", "select='not(mod(n,9))',scale=256:-2,tile=10x6", "-frames:v", "1", "-fps_mode", "passthrough", str(T / f"px_{k}.jpg")], check=True)
    return k


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    with ThreadPoolExecutor(2) as ex:
        for r in ex.map(one, ["theft_trailer", "theft_8", "theft_16", "theft_15", "atm", "theft_1"]):
            print(r, flush=True)
