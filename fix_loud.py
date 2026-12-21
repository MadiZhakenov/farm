"""Громкость готовых роликов: замер каждого файла, вне −17…−12 LUFS → звук заново (видео копией), NAS обновить.

python fix_loud.py <папка в output> [...]   (файлы из output/_work/evening_bad/<папка> возвращаются на место)
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from core import gpu_ffmpeg as G  # noqa: E402

ROOT = Path(__file__).parent
OUT = ROOT / "output"
BAD = OUT / "_work" / "evening_bad"
NAS = Path(chr(92) * 2 + "192.168.11.87" + chr(92) + "Madi")
LO, HI = -17.0, -12.0


def lufs(f: Path) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-map", "0:a", "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else -99.0


def renorm(f: Path) -> float:
    tmp = f.with_name(f.stem + ".loud.mp4")
    ar = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate",
                         "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip() or "44100"
    v0 = lufs(f)
    gain, comp = -14.0 - v0, ""
    for att in range(5):                        # острые пики (ударные) упираются в ограничитель → поджать и добавить
        af = f"{comp}volume={gain:.2f}dB,alimiter=limit=0.89:level=0,aresample={ar}"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-map", "0:v", "-map", "0:a", "-c:v", "copy",
                        "-af", af, "-c:a", "aac", "-b:a", "192k", *G.CLEAN, str(tmp)], check=True)
        v = lufs(tmp)
        if LO + 0.5 <= v <= HI:
            break
        gain += -14.0 - v
        if att >= 1:
            comp = "acompressor=threshold=0.06:ratio=4:attack=3:release=120,"
    tmp.replace(f)
    return v


def main(folders: list[str]) -> None:
    for name in folders:
        d = OUT / name
        back = BAD / name
        if back.exists():
            for f in back.glob("*.mp4"):
                shutil.move(str(f), str(d / f.name))
        files = sorted(p for p in d.glob("*.mp4") if "part" not in p.name and ".loud" not in p.name)
        with ThreadPoolExecutor(16) as ex:
            vals = list(ex.map(lufs, files))
        bad = [f for f, v in zip(files, vals) if not LO <= v <= HI]
        with ThreadPoolExecutor(12) as ex:
            new = list(ex.map(renorm, bad))
        still = [f.name for f, v in zip(bad, new) if not LO <= v <= HI]
        for f in bad:
            shutil.copy2(f, NAS / name / f.name)
        n_nas = len(list((NAS / name).glob("*.mp4")))
        print(f"{name}: файлов {len(files)}, тихих/громких {len(bad)} → исправлено {len(bad) - len(still)}, "
              f"осталось {still}, на NAS {n_nas}, мин/макс {min(vals):.1f}/{max(vals):.1f}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
