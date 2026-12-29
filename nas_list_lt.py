"""Ноутбук: списки папок NAS (имя → размер, дата) + отпечатки выборки файлов. Только чтение, один поток.
  python nas_list_lt.py <tag>  — папки из nas_jobs/<tag>.json → nas_jobs/<tag>.list.jsonl"""
import hashlib, json, os, random, sys
from pathlib import Path
JD = Path(__file__).resolve().parent / "output" / "_work" / "nas_jobs"
N = chr(92) * 2 + "192.168.11.87" + chr(92) + "Madi"
def ls(p):
    r, st = {}, [p]
    while st:
        with os.scandir(st.pop()) as it:
            for e in it:
                if e.is_dir(): st.append(e.path)
                else: x = e.stat(); r[os.path.relpath(e.path, p)] = [x.st_size, x.st_mtime]
    return r
def fp(p, s):
    m = hashlib.blake2b(digest_size=16)
    with open(p, "rb", buffering=0) as f:
        for o in (0, s // 4, s // 2, s * 3 // 4, max(0, s - 131072)): f.seek(o); m.update(f.read(131072))
    return m.hexdigest()
if __name__ == "__main__":
    t = sys.argv[1]
    with (JD / f"{t}.list.jsonl").open("w", encoding="utf-8") as f:
        for n in json.loads((JD / f"{t}.json").read_text(encoding="utf-8")):
            d = {"n": n}
            try:
                d["f"] = ls(os.path.join(N, n)); random.seed(n)
                d["fp"] = {k: fp(os.path.join(N, n, k), d["f"][k][0]) for k in random.sample(sorted(d["f"]), min(6, len(d["f"])))}
            except OSError as e: d["err"] = str(e)[:120]
            f.write(json.dumps(d, ensure_ascii=False) + "\n"); f.flush()
        f.write('{"n": "", "end": 1}\n')
