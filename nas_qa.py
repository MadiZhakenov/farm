"""Ноутбук: проверка сданных папок на NAS (только чтение). python nas_qa.py <tag>
nas_jobs/<tag>.json: [[папка, сколько_взять_на_просмотр], …] → <tag>.qa.jsonl: по папке число файлов, ГБ, плохие файлы, отпечатки;
выборка копируется на ПК в output/_work/qa_night/<папка>/."""
import hashlib, json, os, random, shutil, struct, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
R = Path(__file__).resolve().parent
JD = R / "output" / "_work" / "nas_jobs"
QA = R / "output" / "_work" / "qa_night"
N = chr(92) * 2 + "192.168.11.87" + chr(92) + "Madi"
def look(z):
    p, s = z
    try:
        if s < 5000: return "пустой/крошечный", ""
        m = hashlib.blake2b(digest_size=12); m.update(str(s).encode())
        with open(p, "rb", buffering=0) as f:
            h = f.read(65536); m.update(h)
            if p.lower().endswith((".jpg", ".jpeg")):
                f.seek(max(0, s - 65536)); e = f.read(65536); m.update(e)
                return ("" if h[:2] == b"\xff\xd8" and b"\xff\xd9" in e[-128:] else "обрезан jpg"), m.hexdigest()
            o, box = 0, []
            while o < s - 8 and len(box) < 12:
                f.seek(o); b = f.read(16); n, t = struct.unpack(">I4s", b[:8])
                if n == 1: n = struct.unpack(">Q", b[8:16])[0]
                if n == 0: n = s - o
                if n < 8 or not t.isalnum(): return f"сломана структура на {o}", ""
                box.append(t.decode()); o += n
            if o != s: return f"обрезан: {s} из {o}", ""
            if "moov" not in box or "mdat" not in box: return "нет moov/mdat " + ",".join(box), ""
            for k in (1, 2, 3, 4):
                f.seek(max(0, s * k // 4 - 65536)); x = f.read(65536); m.update(x)
                if not any(x[:4096]) and not any(x[-4096:]) and x.count(0) > 60000: return f"нули внутри {k}/4", ""
        return "", m.hexdigest()
    except OSError as e: return "не читается " + str(e)[:60], ""
if __name__ == "__main__":
    t = sys.argv[1]
    with (JD / f"{t}.qa.jsonl").open("w", encoding="utf-8") as f, ThreadPoolExecutor(1 if "nas_pick" in __file__ else 2) as ex:
        for n, k in json.loads((JD / f"{t}.json").read_text(encoding="utf-8")):
            t0, d = time.time(), {"n": n}
            try:
                L = [(e.path, e.stat().st_size) for e in os.scandir(os.path.join(N, n)) if e.is_file()]
                M = [x for x in L if x[0].lower().endswith((".mp4", ".jpg", ".jpeg", ".mov"))]
                d["other"] = [os.path.basename(p) for p, _ in L if (p, _) not in set(M)][:5]
                r = list(ex.map(look, M)); d["c"] = len(M); d["gb"] = round(sum(s for _, s in M) / 2**30, 2)
                d["bad"] = [(os.path.basename(M[i][0]), x[0]) for i, x in enumerate(r) if x[0]]
                g = {}
                for i, x in enumerate(r):
                    if x[1]: g.setdefault(x[1], []).append(os.path.basename(M[i][0]))
                d["dup"] = [v[:4] for v in g.values() if len(v) > 1][:20]; d["dupn"] = sum(len(v) - 1 for v in g.values())
                if k:
                    random.seed(n + "qa"); (QA / n).mkdir(parents=True, exist_ok=True)
                    for p, _ in random.sample(sorted(M), min(k, len(M))): shutil.copyfile(p, QA / n / os.path.basename(p))
            except OSError as e: d["err"] = str(e)[:150]
            d["sec"] = round(time.time() - t0); f.write(json.dumps(d, ensure_ascii=False) + "\n"); f.flush()
        f.write('{"n": "", "end": 1}\n')
