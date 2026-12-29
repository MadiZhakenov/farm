"""Проверка сдачи 2660 на NAS: число слайдов, размеры, по 6 слайдов на карусель (1..500)."""
import os, re, sys, json, time
B = chr(92)
NAS = B * 2 + "192.168.11.87" + B + "Madi"
res = {}
for v in (1, 2):
    d = NAS + B + f"2660_kolibri_workpov_v{v}_TT_500"
    t = time.time()
    fs = [(e.name, e.stat().st_size) for e in os.scandir(d) if e.name.endswith(".jpg")]
    car = {}
    for n, s in fs:
        m = re.match(r"sort_(\d)_(\d+)_2660\.jpg$", n)
        if m: car.setdefault(int(m.group(2)), set()).add(int(m.group(1)))
    sz = [s for _, s in fs]
    res[v] = {"files": len(fs), "carousels": len(car), "full6": sum(1 for x in car.values() if x == set(range(1, 7))),
              "ids_1_500": sorted(car) == list(range(1, 501)), "min_kb": round(min(sz) / 1024), "gb": round(sum(sz) / 1e9, 2),
              "sec": round(time.time() - t)}
print(json.dumps(res, ensure_ascii=False))
from pathlib import Path
import socket
(Path(__file__).resolve().parent / "output" / "_work" / "nas_jobs" / f"2660_verify_{socket.gethostname()}.json").write_text(
    json.dumps(res, ensure_ascii=False), encoding="utf-8")
