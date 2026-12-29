"""Замена файлов в сданной папке NAS новыми (правка по сданному) — с ноутбука, когда у ПК связь с NAS висит (29.12, 2619).
  python nas_lt_replace.py <папка_в_output_ПК> <папка_на_NAS> [маска] [тег]
Источник — \\192.168.11.39\farm\output\<папка_в_output_ПК>, цель — \\192.168.11.87\Madi\<папка_на_NAS> (имена файлов те же).
Один поток. Файл другого размера (или того же размера, но другой sha256) пишется во временное имя <имя>.part с подсчётом
sha256 по ходу, читается обратно с NAS, sha256 сверяется, и только потом заменяет старый. Отчёт —
output/_work/nas_jobs/replace_<тег>.json (n совпавших по sha256 после, ошибки)."""
import fnmatch
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

from nas_write_lock import nas_lock  # один писатель на NAS за раз (общий замок с другими сессиями)

ROOT = Path(__file__).resolve().parent
B = chr(92)
PC = B * 2 + "192.168.11.39" + B + "farm" + B + "output"
NAS = B * 2 + "192.168.11.87" + B + "Madi"


def sha(p: str, limit: float = 120.0) -> str:
    out = {}

    def go():
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        out["h"] = h.hexdigest()
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(limit)
    return out.get("h", "timeout")


def copy_hash(a: str, tmp: str) -> str:
    h = hashlib.sha256()
    with open(a, "rb") as fi, open(tmp, "wb") as fo:
        for b in iter(lambda: fi.read(1 << 20), b""):
            h.update(b)
            fo.write(b)
    return h.hexdigest()


def main(src_folder: str, nas_folder: str, pat: str = "*.mp4", tag: str = "") -> None:
    tag = tag or nas_folder
    src, dst = PC + B + src_folder, NAS + B + nas_folder
    s = {e.name: e.stat().st_size for e in os.scandir(src) if fnmatch.fnmatch(e.name, pat)}
    d = {e.name: e.stat().st_size for e in os.scandir(dst) if fnmatch.fnmatch(e.name, pat)}
    res = {"src": src_folder, "nas": nas_folder, "pc": len(s), "nas_before": len(d), "t0": time.strftime("%H:%M:%S"),
           "ok": 0, "same": 0, "err": {}}
    rep = ROOT / "output" / "_work" / "nas_jobs" / f"replace_{tag}.json"
    for k, n in enumerate(sorted(s)):
        a, b, tmp = src + B + n, dst + B + n, dst + B + n + ".part"
        if d.get(n) == s[n] and sha(b) == sha(a):
            res["same"] += 1
            continue
        try:
            h = copy_hash(a, tmp)
            if sha(tmp) != h:
                os.remove(tmp)
                res["err"][n] = "sha256 после записи не совпал"
                continue
            try:
                os.replace(tmp, b)
            except OSError:
                os.remove(b)
                os.replace(tmp, b)
            res["ok"] += 1
        except OSError as e:
            res["err"][n] = f"ошибка: {e}"
            try:
                os.remove(tmp)
            except OSError:
                pass
        if k % 25 == 0:
            res["progress"] = f"{k + 1}/{len(s)} {time.strftime('%H:%M:%S')}"
            rep.with_suffix(".part.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    d2 = {e.name: e.stat().st_size for e in os.scandir(dst) if fnmatch.fnmatch(e.name, pat)}
    res["nas_after_same_size"] = sum(1 for n in s if d2.get(n) == s[n])
    res["extra_on_nas"] = sorted(set(d2) - set(s))[:20]
    res["leftover_part"] = [n for n in os.listdir(dst) if n.endswith(".part")]
    res["t1"] = time.strftime("%H:%M:%S")
    rep.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    a = sys.argv[1:5]
    try:
        with nas_lock(f"замена {a[1] if len(a) > 1 else '?'}"):
            main(*a)
    except Exception as e:  # noqa: BLE001  — отчёт об ошибке, чтобы цепочка на ПК не ждала 3 ч
        tag = a[3] if len(a) > 3 else a[1]
        (ROOT / "output" / "_work" / "nas_jobs" / f"replace_{tag}.json").write_text(json.dumps(
            {"ok": 0, "same": 0, "err": {"_": repr(e)}, "nas_after_same_size": 0, "leftover_part": [], "extra_on_nas": []},
            ensure_ascii=False), encoding="utf-8")
        raise
