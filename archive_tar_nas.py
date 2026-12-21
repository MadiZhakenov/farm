"""Быстрый перенос на NAS папок с тысячами мелких файлов (кадры, профили браузера).

archive_to_nas.py копирует по файлу — на NAS ~50 файлов/с, 84 тыс. кадров = часы. Здесь подпапки, где > TAR_MIN
файлов, пишутся на NAS одним файлом <подпапка>.tar (скорость сети), остальное — robocopy. Проверка: в tar на NAS
каждый локальный файл с тем же размером + robocopy /L по остальному = 0 к копированию → только тогда локальное
удаляется. Несколько папок параллельно.

    python archive_tar_nas.py list.txt [--par 3]      # в файле — пути относительно farm, по одному в строке
Вернуть: robocopy \\\\192.168.11.87\\Madi\\_farm_archive\\<путь> <farm>\\<путь> /E /MT:32, затем tar -xf <подпапка>.tar
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAS = Path(r"\\192.168.11.87\Madi\_farm_archive")
LOG = ROOT / "output" / "_work" / "_archive_nas.log"
PROG = ROOT / "output" / "_work" / "_qa_progress" / f"{os.getpid()}.json"
TAR_MIN = 500
_lk = threading.Lock()
state = {"done": 0, "total": 0, "gb": 0.0, "cur": set()}


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} tar {msg}"
    print(line, flush=True)
    with _lk, LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def progress() -> None:
    with _lk:
        cur = ", ".join(sorted(state["cur"])) or "—"
        PROG.parent.mkdir(parents=True, exist_ok=True)
        PROG.write_text(json.dumps({"stage": f"Перенос на NAS (tar): {cur} (перенесено {state['gb']:.0f} ГБ)",
                                    "done": state["done"], "total": state["total"]}, ensure_ascii=False),
                        encoding="utf-8")


def files_of(d: Path) -> dict[str, int]:
    out = {}
    for dp, _, fs in os.walk(d):
        for f in fs:
            p = Path(dp) / f
            out[p.relative_to(d).as_posix()] = p.stat().st_size
    return out


def tar_sub(sub: Path, dst_tar: Path) -> int:
    """sub → dst_tar (на NAS), проверка списка и размеров; возвращает байты."""
    local = files_of(sub)
    dst_tar.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst_tar.with_suffix(".tar.part")
    with open(tmp, "wb", buffering=8 << 20) as fh, tarfile.open(fileobj=fh, mode="w", format=tarfile.PAX_FORMAT) as t:
        t.add(str(sub), arcname=sub.name)
    got = {}
    with tarfile.open(tmp, "r") as t:
        sizes = {}
        for m in t:
            if m.isfile():
                sizes[m.name] = m.size
                got[m.name[len(sub.name) + 1:]] = m.size
            elif m.islnk() and m.linkname in sizes:          # жёсткая ссылка (одинаковые кадры): размер цели
                got[m.name[len(sub.name) + 1:]] = sizes[m.linkname]
    if got != local:
        miss = [k for k in local if got.get(k) != local[k]]
        raise RuntimeError(f"tar check {sub}: {len(miss)} of {len(local)} differ, e.g. {miss[:2]}")
    os.replace(tmp, dst_tar)
    return sum(local.values())


def robo(src: Path, dst: Path, *extra: str) -> str:
    cmd = ["robocopy", str(src), str(dst), "/E", "/COPY:DAT", "/DCOPY:T", "/MT:32", "/R:2", "/W:2",
           "/NFL", "/NDL", "/NP", "/BYTES", *extra]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="cp866", errors="replace")
    if r.returncode >= 8:
        raise RuntimeError(f"robocopy rc={r.returncode} {src}")
    return r.stdout


def one(rel: str) -> None:
    src = ROOT / rel
    if not src.is_dir():
        return
    dst = NAS / rel
    with _lk:
        state["cur"].add(Path(rel).name)
    progress()
    t0 = time.time()
    try:
        big = []
        for sub in src.iterdir():
            if sub.is_dir():
                n = sum(len(fs) for _, _, fs in os.walk(sub))
                if n > TAR_MIN:
                    big.append(sub)
        nb = 0
        for sub in big:
            nb += tar_sub(sub, dst / f"{sub.name}.tar")
        xd = ["/XD", *[str(s) for s in big]] if big else []
        robo(src, dst, *xd)
        chk = robo(src, dst, "/L", *xd)                       # повтор: должно быть 0 к копированию
        rest = {k: v for k, v in files_of(src).items() if not any(k.startswith(s.name + "/") for s in big)}
        bad = []
        for k, v in rest.items():
            try:
                if (dst / k).stat().st_size != v:
                    bad.append(k)
            except OSError:
                bad.append(k)
        if bad:
            raise RuntimeError(f"robocopy check {rel}: {len(bad)} differ, e.g. {bad[:2]}")
        nb += sum(rest.values())
        shutil.rmtree(src)
        with _lk:
            state["gb"] += nb / 1e9
        log(f"ok {rel}: {len(big)} tar ({', '.join(s.name for s in big)}) + {len(rest)} files, {nb/1e9:.1f} GB, "
            f"{time.time()-t0:.0f} s; C: free {shutil.disk_usage('C:/').free/1e9:.1f} GB")
    except Exception as e:                                    # локальное не трогаем
        log(f"FAIL {rel}: {e} — local copy kept")
    finally:
        with _lk:
            state["cur"].discard(Path(rel).name)
            state["done"] += 1
        progress()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("list")
    ap.add_argument("--par", type=int, default=3)
    a = ap.parse_args()
    rels = [s.strip().replace("/", "\\") for s in Path(a.list).read_text(encoding="utf-8-sig").splitlines()
            if s.strip() and "=>" not in s]
    rels = [r for r in rels if (ROOT / r).is_dir()]
    state["total"] = len(rels)
    log(f"start: {len(rels)} folders, par {a.par}, C: free {shutil.disk_usage('C:/').free/1e9:.1f} GB")
    progress()
    with ThreadPoolExecutor(a.par) as ex:
        list(ex.map(one, rels))
    log(f"done: {state['gb']:.1f} GB, C: free {shutil.disk_usage('C:/').free/1e9:.1f} GB")
    PROG.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
