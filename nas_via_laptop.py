"""Сдача на NAS с ноутбука (29.12 ~01:10 у ПК зависло SMB-подключение к NAS, ноутбук пишет нормально).
  python nas_via_laptop.py <tag>   — папки из output/_work/nas_jobs/<tag>.json: robocopy из общей папки ПК
  (\\\\192.168.11.39\\farm\\output\\<папка>) в \\\\192.168.11.87\\Madi\\<папка>, по одной папке, 6 потоков; отчёт с числами роликов на NAS —
  <tag>.part.json по ходу и <tag>.done.json в конце."""
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
B = chr(92)
PC = B * 2 + "192.168.11.39" + B + "farm" + B + "output"
NAS = B * 2 + "192.168.11.87" + B + "Madi"
JD = ROOT / "output/_work/nas_jobs"


def main(tag: str) -> None:
    names = json.loads((JD / f"{tag}.json").read_text(encoding="utf-8"))
    res, lk = {}, threading.Lock()

    def one(n: str) -> None:
        src, dst = PC + B + n, NAS + B + n
        rc = -1
        for _ in range(2):
            r = subprocess.run(["robocopy", src, dst, "*.mp4", "/MT:6", "/R:3", "/W:5", "/NP", "/NFL", "/NDL"],
                               capture_output=True)
            rc = r.returncode
            if rc < 8:
                break
        try:
            nas = len([f for f in os.listdir(dst) if f.endswith(".mp4")])
        except OSError:
            nas = -1
        with lk:
            res[n] = {"rc": rc, "nas": nas}
            (JD / f"{tag}.part.json").write_text(json.dumps(res), encoding="utf-8")

    with ThreadPoolExecutor(1) as ex:      # 29.12: NAS зависал под 4×16 потоков записи — по одной папке
        list(ex.map(one, names))
    (JD / f"{tag}.done.json").write_text(json.dumps(res), encoding="utf-8")
    print(tag, res)


if __name__ == "__main__":
    main(sys.argv[1])
