"""Ноутбук, только чтение: скопировать названные файлы с NAS на ПК для просмотра.  python nas_pick.py <tag>
Вход output/_work/nas_jobs/<tag>.json = ["папка/файл", …]; файлы → output/_work/qa_night/_pick/; итог <tag>.pick.json."""
import json, shutil, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
B = chr(92)
PC = Path(B * 2 + "192.168.11.39" + B + "farm" + B + "output" + B + "_work")
NAS = Path(B * 2 + "192.168.11.87" + B + "Madi")
tag = sys.argv[1]
L = json.loads((PC / "nas_jobs" / f"{tag}.json").read_text(encoding="utf-8"))
out = PC / "qa_night" / "_pick"
out.mkdir(parents=True, exist_ok=True)


def one(n):
    a = NAS / n.replace("/", B)
    try:
        s = a.stat()
        shutil.copyfile(a, out / a.name)
        return [n, s.st_size, time.strftime("%d.%m %H:%M", time.localtime(s.st_mtime)), "ok"]
    except OSError as e:
        return [n, -1, "", str(e)[:120]]


with ThreadPoolExecutor(1 if "nas_pick" in __file__ else 2) as ex:
    R = list(ex.map(one, L))
(PC / "nas_jobs" / f"{tag}.pick.json").write_text(json.dumps(R, ensure_ascii=False, indent=0), encoding="utf-8")
