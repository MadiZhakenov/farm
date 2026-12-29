"""Проверка NAS с машины: список \\192.168.11.87\Madi и запись маленького файла (с таймаутом)."""
import os, socket, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent
NAS = chr(92) * 2 + "192.168.11.87" + chr(92) + "Madi"
res = {}


def go():
    t = time.time()
    try:
        n = len(os.listdir(NAS))
        res["list"] = f"ok {n} папок за {time.time() - t:.1f} с"
        p = NAS + chr(92) + f"_probe_{socket.gethostname()}.txt"
        t = time.time()
        with open(p, "w") as f:
            f.write("probe")
        os.remove(p)
        res["write"] = f"ok за {time.time() - t:.1f} с"
    except Exception as e:  # noqa: BLE001
        res["err"] = repr(e)


th = threading.Thread(target=go, daemon=True)
th.start()
th.join(60)
out = ROOT / "output/_work" / f"nas_probe_{socket.gethostname()}.txt"
out.write_text(time.strftime("%H:%M:%S ") + (str(res) if res else "висит > 60 с"), encoding="utf-8")
print(out.read_text(encoding="utf-8"))
os._exit(0)
