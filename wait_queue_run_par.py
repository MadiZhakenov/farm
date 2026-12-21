"""Очередь ожидания — все пункты ОДНОВРЕМЕННО (юзер 17.12: «выжми всё на максимальную скорость»).

  .venv/Scripts/python.exe -X utf8 -u wait_queue_run_par.py [id ...]

Та же сборка и сдача, что у wait_queue_run.py (evening_queue_1210.build / deliver), но каждый пункт — в своём потоке:
сборщики разных проектов идут на ПК параллельно, ноутбук подключается к пунктам с «lap». Без аргументов — все несданные.
"""
import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import evening_queue_1210 as E  # noqa: E402

Q = ROOT / "output" / "_work" / "wait_queue.json"
E.LOG = ROOT / "output" / "_work" / "wait_queue.log"
LOCK = threading.Lock()


def load() -> dict:
    return json.loads(Q.read_text(encoding="utf-8"))


def save_item(iid: str, **kw) -> None:
    with LOCK:
        q = load()
        for it in q["items"]:
            if it["id"] == iid:
                it.update(kw)
        Q.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")


def one(it: dict) -> None:
    iid = it["id"]
    save_item(iid, status="идёт", started=time.strftime("%d.%m %H:%M"))
    E.log(f"=== {iid}: старт (параллельно) — {it['title']}")
    try:
        if it.get("pre_rename"):
            raise RuntimeError("pre_rename запрещён: сданные папки не трогаем")
        E.build(iid, it)
        links, bads = E.deliver(iid, it)
    except Exception as e:  # noqa: BLE001
        E.log(f"{iid}: ОШИБКА {e!r}")
        save_item(iid, status=f"ошибка: {str(e)[:160]}", tried=True)
        return
    save_item(iid, status="сдан", links=links, bad=bads, at=time.strftime("%d.%m %H:%M"))
    E.log(f"{iid}: СДАН → " + " | ".join(links))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    want = set(sys.argv[1:])
    items = [it for it in load()["items"] if it.get("status") != "сдан" and it.get("pc") and not it.get("skip")
             and (not want or it["id"] in want)]
    order = sys.argv[1:]
    items.sort(key=lambda it: order.index(it["id"]) if it["id"] in order else 99)    # первым — самый большой пункт
    E.log("=== очередь ожидания: параллельный старт " + ", ".join(it["id"] for it in items))
    ths = []
    for it in items:
        t = threading.Thread(target=one, args=(it,), daemon=False)
        t.start()
        ths.append(t)
        time.sleep(25)                     # не все сразу: пик видеопамяти при старте
    for t in ths:
        t.join()
    E.log("параллельная очередь пройдена")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
