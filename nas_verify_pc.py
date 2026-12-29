"""Сверка папки на NAS с самого ПК: sha256 каждого файла на NAS против локального. Только чтение, 2 потока, под общим
замком записи (рядом с пишущим NAS не читаем — 29.12 12:24 он зависал).
  python nas_verify_pc.py <папка> [маска]   → output/_work/nas_jobs/fix_<папка>.json (как у nas_fix_files)
Локальные sha берёт из nas_jobs/sha_<папка>.json (размер и дата те же), иначе считает сам. Файл не прочитался за 90 с —
«timeout»; 3 таких подряд → связь ПК с NAS висит, код 3 (сверяй с ноутбука: nas_fix_files.py --sha)."""
import fnmatch, hashlib, json, os, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
B = chr(92)
NAS = B * 2 + "192.168.11.87" + B + "Madi"
JD = ROOT / "output" / "_work" / "nas_jobs"


def sha(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def limited(fn, limit: float, *a):
    out = {}

    def go():
        try:
            out["v"] = fn(*a)
        except OSError as e:
            out["v"] = f"ошибка {e}"
    th = threading.Thread(target=go, daemon=True)
    th.start(); th.join(limit)
    return out.get("v", "timeout")


def main(folder: str, pat: str = "*.mp4") -> int:
    src, dst = str(ROOT / "output" / folder), NAS + B + folder
    s = {e.name: e.stat() for e in os.scandir(src) if fnmatch.fnmatch(e.name, pat)}
    ls = limited(lambda: {e.name: e.stat().st_size for e in os.scandir(dst)}, 60)
    if not isinstance(ls, dict):
        print("NAS с ПК не отвечает:", ls); return 3
    try:
        P = json.loads((JD / f"sha_{folder}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        P = {}
    hung, bad, t0, done = [0], [], time.time(), [0]

    def one(n: str) -> None:
        if hung[0] >= 3:
            return
        st, v = s[n], P.get(n)
        if ls.get(n) != st.st_size:
            bad.append(n); return
        a = v[2] if v and v[0] == st.st_size and abs(v[1] - st.st_mtime) < 1 else sha(src + B + n)
        b = limited(sha, 90, dst + B + n)
        hung[0] = hung[0] + 1 if b == "timeout" else 0
        if a != b:
            bad.append(n)
        done[0] += 1
        if done[0] % 200 == 0:
            print(f"{done[0]} из {len(s)}, {time.time() - t0:.0f} с, не совпало {len(bad)}", flush=True)
    from nas_write_lock import nas_lock
    with nas_lock(f"nas_verify_pc {folder}"):
        with ThreadPoolExecutor(2) as ex:
            list(ex.map(one, sorted(s)))
    if hung[0] >= 3:
        print("связь ПК с NAS висит"); return 3
    res = {"folder": folder, "pc": len(s), "nas_before": len(ls), "todo": sorted(bad), "files": {n: "не совпал" for n in bad},
           "nas_after_same_size": sum(1 for n in s if ls.get(n) == s[n].st_size), "leftover_part": [n for n in ls if n.endswith(".part")],
           "by": "pc", "sec": round(time.time() - t0)}
    if bad:
        print("не совпало", bad[:10]); return 2                # чинит nas_fix_files с ноутбука
    (JD / f"fix_{folder}.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False)); return 0


if __name__ == "__main__":
    c = main(*sys.argv[1:3])
    sys.stdout.flush()
    os._exit(c)                                                # зависшие чтения не держат процесс
