"""Перенос тяжёлых папок farm на NAS (\\\\192.168.11.87\\Madi\\_farm_archive) — без удаления данных.

Каждая папка: robocopy → сверка (повторный robocopy /L: 0 к копированию, 0 расхождений, 0 ошибок) → только потом
локальная папка убирается. Структура путей та же, что в farm (output/_work/…, downloads/…), чтобы вернуть было просто:
    robocopy \\\\192.168.11.87\\Madi\\_farm_archive\\<путь> C:\\Users\\user\\Documents\\GitHub\\farm\\<путь> /E /MT:32

    python archive_to_nas.py list.txt        # в файле — пути относительно farm, по одному в строке
                                             # «output\\1309_500_tt=>1309_500_tt» — в уже готовую папку Madi\\1309_500_tt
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

ROOT = Path(__file__).resolve().parent
NAS = Path(r"\\192.168.11.87\Madi\_farm_archive")
LOG = ROOT / "output" / "_work" / "_archive_nas.log"
PROG = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def robo(src: Path, dst: Path, *extra: str) -> tuple[int, str]:
    cmd = ["robocopy", str(src), str(dst), "/E", "/COPY:DAT", "/DCOPY:T", "/MT:32", "/R:2", "/W:2",
           "/NFL", "/NDL", "/NP", "/BYTES", *extra]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="cp866", errors="replace")
    return r.returncode, r.stdout


def summary(out: str, what: str) -> tuple[int, ...] | None:
    # итог robocopy: строки «Каталогов / Файлов / Байт» (или Dirs / Files / Bytes — язык зависит от консоли) —
    # берём по порядку, а не по слову
    rows = re.findall(r"^\s*\S+\s*:\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*$", out, re.M)
    i = {"Dirs": 0, "Files": 1, "Bytes": 2}[what]
    return tuple(map(int, rows[i])) if len(rows) >= 3 else None


def tree_size(p: Path) -> tuple[int, int]:
    # scandir: размер приходит вместе со списком папки (на Windows без отдельного запроса на файл) —
    # прежний getsize по каждому файлу на NAS шёл минутами на папках с десятками тысяч файлов
    n = b = 0
    stack = [str(p)]
    while stack:
        for e in os.scandir(stack.pop()):
            if e.is_dir(follow_symlinks=False):
                stack.append(e.path)
            else:
                n += 1
                b += e.stat().st_size
    return n, b


def free_gb() -> float:
    return shutil.disk_usage("C:\\").free / 2**30


def main() -> int:
    rels = [ln.strip().replace("/", "\\") for ln in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")]
    PROG.parent.mkdir(parents=True, exist_ok=True)
    moved_gb = 0.0
    log(f"start: {len(rels)} folders, C: free {free_gb():.1f} GB")
    for i, rel in enumerate(rels):
        PROG.write_text(json.dumps({"stage": f"Перенос на NAS: {rel} (перенесено {moved_gb:.0f} ГБ)",
                                    "done": i, "total": len(rels)}, ensure_ascii=False), encoding="utf-8")
        if "=>" in rel:                                  # «output\X=>X»: готовая партия, которая уже лежит в Madi\X
            rel, to = (s.strip() for s in rel.split("=>", 1))
            src, dst = ROOT / rel, NAS.parent / to
        else:
            src, dst = ROOT / rel, NAS / rel
        if not src.is_dir():
            log(f"skip (no folder): {rel}")
            continue
        t0 = time.time()
        rc, out = robo(src, dst)
        if rc >= 8:
            log(f"FAIL copy rc={rc}: {rel}\n{out[-1500:]}")
            continue
        rc2, out2 = robo(src, dst, "/L")
        f, b = summary(out2, "Files"), summary(out2, "Bytes")
        # (Total, Copied, Skipped, Mismatch, FAILED, Extras): к копированию 0, расхождений 0, ошибок 0
        if rc2 >= 8 or not f or f[1] or f[3] or f[4]:
            log(f"FAIL verify rc={rc2} files={f}: {rel} — local copy kept")
            continue
        nd, bd = tree_size(dst)                        # вторая проверка: на NAS столько же файлов и байт
        if not b or nd != f[0] or bd != b[0]:
            log(f"FAIL verify NAS {nd} files / {bd} B vs local {f[0]} / {b and b[0]}: {rel} — local copy kept")
            continue
        gb = b[0] / 2**30
        subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(src)], capture_output=True)
        left = src.exists()
        moved_gb += gb
        log(f"ok {rel}: {f[0]} files, {gb:.1f} GB, {time.time() - t0:.0f} s"
            f"{' (some local files locked — left)' if left else ''}; C: free {free_gb():.1f} GB")
    PROG.write_text(json.dumps({"stage": f"Перенос на NAS готов: {moved_gb:.0f} ГБ", "done": len(rels),
                                "total": len(rels)}, ensure_ascii=False), encoding="utf-8")
    log(f"done: moved {moved_gb:.1f} GB, C: free {free_gb():.1f} GB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
