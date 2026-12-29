"""Сверка папок на NAS с копией на ПК по именам и размерам (запускается на ноутбуке, когда у ПК висит SMB к NAS).
  python nas_verify.py <tag>   — папки из output/_work/nas_jobs/<tag>.json → <tag>.verify.json: {папка: {"pc": N, "nas": N, "bad": [...]}}"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
B = chr(92)
PC = B * 2 + "192.168.11.39" + B + "farm" + B + "output"
NAS = B * 2 + "192.168.11.87" + B + "Madi"
JD = ROOT / "output/_work/nas_jobs"


def sizes(d: str) -> dict:
    try:
        with os.scandir(d) as it:
            return {e.name: e.stat().st_size for e in it if e.name.endswith(".mp4")}
    except OSError:
        return {}


def one(n: str):
    a, b = sizes(PC + B + n), sizes(NAS + B + n)
    bad = sorted(f for f in a if b.get(f) != a[f])
    return n, {"pc": len(a), "nas": len(b), "bad": bad}


if __name__ == "__main__":
    tag = sys.argv[1]
    names = json.loads((JD / f"{tag}.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(8) as ex:
        res = dict(ex.map(one, names))
    (JD / f"{tag}.verify.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print(tag, sum(len(v["bad"]) for v in res.values()), "плохих")
