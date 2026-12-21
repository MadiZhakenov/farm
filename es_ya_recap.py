"""Яндекс «ES YA»: переснять в кэше только экраны набора (input + find) после правки строки поиска.
  python es_ya_recap.py [процессов=6]"""
import json, os, pickle, sys, time
from multiprocessing import Pool
from pathlib import Path
import es_ya_cache as C

PROG = Path(__file__).resolve().parent / "output/_work/_qa_progress"


def work(part):
    import psutil
    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)      # сборки роликов важнее
    from es_ya_phone import Phone
    ph = Phone()
    ph.shot = lambda js, arg=None: (ph.pg.evaluate(js, arg) if arg is not None else ph.pg.evaluate(js),
                                    ph.pg.screenshot(type="jpeg", quality=95))[1]   # JPEG в разы быстрее PNG
    for a in part:
        p = C.path(a)
        if not p.exists():
            continue
        st = pickle.loads(p.read_bytes())
        if st.get("inp_v") == 2:
            continue
        q = a["q"]
        st["input"] = [ph.shot("([t, k]) => stInput(t, k, false)", [q[:i], q[i - 1].lower() if i else None]) for i in range(len(q) + 1)]
        st["find"] = ph.shot("([t]) => stInput(t, null, true)", [q])
        st["inp_v"] = 2
        tmp = p.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(pickle.dumps(st))
        os.replace(tmp, p)
    ph.close()
    return len(part)


if __name__ == "__main__" and sys.argv[1:2] == ["tests"]:          # сначала вопросы 20 тестов
    import es_ya_v3 as V, es_ya_ya as Y
    qs = {Y.load(v[1])["q"]: Y.load(v[1]) for v in V.CONCEPTS.values()}
    al = list(qs.values())
    with Pool(4) as pool:
        pool.map(work, [al[k::4] for k in range(4)])
    print("тесты: готово", len(al), flush=True)
elif __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    ans = [a for a in json.loads(C.ANS.read_text(encoding="utf-8")) if a.get("status") == "ok"]
    t = time.time()
    PROG.mkdir(parents=True, exist_ok=True)
    (PROG / f"{os.getpid()}.json").write_text(json.dumps({"name": "ES YA: пересъёмка строки поиска", "stage": "кадры набора", "done": 0, "total": len(ans)}), encoding="utf-8")
    with Pool(n) as pool:
        pool.map(work, [ans[k::n] for k in range(n)])
    (PROG / f"{os.getpid()}.json").unlink(missing_ok=True)
    print(f"готово: {len(ans)} вопросов за {time.time() - t:.0f} с", flush=True)
