"""POST-2417: кадры 108×192 @10 к/с для тактов рекламы (wrap_2417.beats) — заранее, на ноутбуке, чтобы ПК не
распаковывал каждую рекламу второй раз. Пишет output/_work/2417/beats/<ролик>.npy (тот же вид, что и кэш в beats())."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output/_work/2417/beats"
JOBS = ROOT / "output/_work/2417/batch/jobs.json"
OUTS = {"p1": ROOT / "output/2417_yandex_p1_700", "p2": ROOT / "output/2417_yandex_p2_300"}
W, H = 108, 192


def frames(ad: Path) -> bytes:
    for hw in (["-hwaccel", "qsv"], ["-hwaccel", "auto"], []):
        r = subprocess.run(["ffmpeg", "-v", "error", *hw, "-i", str(ad), "-vf", f"fps=10,scale={W}:{H}", "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-"], capture_output=True)
        if r.stdout and len(r.stdout) % (W * H * 3) == 0:
            return r.stdout
    return b""


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = json.loads(JOBS.read_text(encoding="utf-8"))
    todo = []
    for j in jobs:
        if j["fmt"] not in ("BC", "D1", "D2") or (OUTS[j["part"]] / j["name"]).exists():
            continue
        if j["ad"] not in todo:
            todo.append(j["ad"])
    todo.reverse()                                    # ПК идёт с начала списка, ноутбук — с конца
    print(f"реклам: {len(todo)}", flush=True)
    for k, ad in enumerate(todo):
        cf = OUT / f"{Path(ad).stem}.npy"
        if cf.exists():
            continue
        raw = frames(ROOT / ad)
        if not raw:
            print(f"нет кадров: {ad}", flush=True)
            continue
        tmp = cf.with_suffix(f".{os.getpid()}.tmp.npy")
        np.save(tmp, np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3))
        try:
            os.replace(tmp, cf)
        except OSError:
            tmp.unlink(missing_ok=True)
        if k % 20 == 0:
            print(f"{k}/{len(todo)}", flush=True)
    print("готово", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
