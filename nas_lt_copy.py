"""Копия на NAS с ноутбука (29.12: у ПК подключение к NAS медленное, ~2 МБ/с; ноутбук пишет нормально).
  python nas_lt_copy.py <папка_в_farm> <папка_на_NAS> <маска> <тег>
robocopy \\192.168.11.39\farm\<папка_в_farm> → \\192.168.11.87\Madi\<папка_на_NAS> (ОДИН поток + /IPG:2 — 29.12 12:24 NAS лёг под 4 потоками; только недостающее);
отчёт с числом файлов на NAS — output/_work/nas_jobs/<тег>.done.json (в общей папке ПК)."""
import fnmatch
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
B = chr(92)
PC = B * 2 + "192.168.11.39" + B + "farm"
NAS = B * 2 + "192.168.11.87" + B + "Madi"


def main(src_rel: str, name: str, pat: str, tag: str) -> None:
    src = PC + B + src_rel.replace("/", B)
    dst = NAS + B + name
    jd = ROOT / "output" / "_work" / "nas_jobs"
    jd.mkdir(parents=True, exist_ok=True)
    from nas_write_lock import nas_lock
    t0, rc = time.time(), -1
    with nas_lock(f"nas_lt_copy {name}"):                  # один писатель на NAS за раз
        for _ in range(2):
            rc = subprocess.run(["robocopy", src, dst, pat, "/IPG:2", "/R:3", "/W:5", "/NP", "/NFL", "/NDL"],
                                capture_output=True).returncode
            if rc < 8:
                break
    try:
        nas = len(fnmatch.filter(os.listdir(dst), pat))
    except OSError:
        nas = -1
    res = {"rc": rc, "nas": nas, "src": src, "dst": dst, "sec": round(time.time() - t0)}
    (jd / f"{tag}.done.json").write_text(json.dumps(res), encoding="utf-8")
    print(tag, res)


if __name__ == "__main__":
    main(*sys.argv[1:5])
