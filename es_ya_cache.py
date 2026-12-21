"""Яндекс «ES YA»: экраны телефона для каждого ответа — один раз, дальше из кэша (output/_work/es_ya/phone_cache/<ключ>.pkl).
  python es_ya_cache.py warm [процессов=2]   — заготовить экраны всех ответов параллельно (низкий приоритет)."""
from __future__ import annotations

import hashlib
import json
import os
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "output/_work/es_ya/phone_cache"
ANS = ROOT / "output/_work/es_ya/es_ya_answers.json"


def key(a: dict) -> str:
    return hashlib.sha1(json.dumps([a["q"], a.get("blocks"), a.get("src"), a.get("org")], ensure_ascii=False).encode()).hexdigest()[:16]


def path(a: dict) -> Path:
    return CACHE / f"{key(a)}.pkl"


def states(a: dict, ph=None) -> dict:
    p = path(a)
    if p.exists():
        import es_ya_home
        return es_ya_home.patch_states(pickle.loads(p.read_bytes()))
    from es_ya_phone import Phone
    own = ph is None
    ph = ph or Phone()
    st = ph.states(a)
    if own:
        ph.close()
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(pickle.dumps(st))
    os.replace(tmp, p)
    import es_ya_home
    return es_ya_home.patch_states(st)


def _worker(part: list[int]):
    import psutil
    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    from es_ya_phone import Phone
    ans = [a for a in json.loads(ANS.read_text(encoding="utf-8")) if a.get("status") == "ok"]
    ph = Phone()
    for i in part:
        if not path(ans[i]).exists():
            states(ans[i], ph)
    ph.close()


if __name__ == "__main__" and sys.argv[1:2] == ["warm"]:
    from multiprocessing import Pool
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    ans = [a for a in json.loads(ANS.read_text(encoding="utf-8")) if a.get("status") == "ok"]
    todo = [i for i, a in enumerate(ans) if not path(a).exists()]
    print(f"экранов заготовить: {len(todo)} из {len(ans)}", flush=True)
    with Pool(n) as pool:
        pool.map(_worker, [todo[k::n] for k in range(n)])
    print("готово", flush=True)
