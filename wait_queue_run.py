"""Очередь ожидания (юзер 11.12: «запуск проектов поменяй полностью на очередь, которую мы делаем, когда я на вечер
оставляю»). Список — output/_work/wait_queue.json, вкладка «Очередь» на дашборде http://localhost:8767/launch.

Проекты идут строго по очереди сверху вниз: сборка на ПК + ноутбуке (заявки) → проверка каждого файла (preflight) →
NAS кусками (папки сразу с размером и _p<k>) → примеры + подпись.txt → следующий. Пропускаются: «нужен я» (blocked),
«отложен» (skip) и уже сданные. Ошибка в одном проекте не останавливает очередь.
Логика сборки и сдачи — та же, что у вечерней очереди 10.12 (evening_queue_1210.build / deliver).

  python wait_queue_run.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import evening_queue_1210 as E  # noqa: E402

Q = ROOT / "output" / "_work" / "wait_queue.json"
E.LOG = ROOT / "output" / "_work" / "wait_queue.log"
BS = chr(92)


def load() -> dict:
    return json.loads(Q.read_text(encoding="utf-8"))


def save_item(iid: str, **kw) -> None:
    """Перечитываем файл перед записью: юзер мог поменять порядок на дашборде, пока шла сборка."""
    q = load()
    for it in q["items"]:
        if it["id"] == iid:
            it.update(kw)
    Q.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")


def pre_rename(it: dict) -> None:
    """ЗАПРЕЩЕНО (юзер 14.12): сданные папки не переименовываем и не дополняем. Было: …_50_p2 → …_200_p2 и +150 роликов
    в уже сданную папку. Добор идёт в НОВЫЕ папки со следующего номера: сдано _200_p1 + _50_p2 → добор _200_p3 … ."""
    if it.get("pre_rename"):
        raise RuntimeError("pre_rename запрещён: сданные папки не трогаем, добор — в новые папки со следующего _p<k>")


def next_item() -> dict | None:
    for it in load()["items"]:
        if it.get("status") in ("сдан",) or it.get("blocked") or it.get("skip") or not it.get("pc"):
            continue
        if it.get("status", "").startswith("ошибка") and it.get("tried"):
            continue
        if it.get("wait_files") and not all(any(ROOT.glob(g)) for g in it["wait_files"]):   # ждёт файлы (2450: фото после Flow)
            continue
        return it
    return None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    E.log("=== очередь ожидания: старт")
    while (it := next_item()) is not None:
        iid = it["id"]
        save_item(iid, status="идёт", started=time.strftime("%d.%m %H:%M"))
        E.log(f"=== {iid}: старт — {it['title']}")
        try:
            pre_rename(it)
            E.build(iid, it)
            links, bads = E.deliver(iid, it)
        except Exception as e:  # noqa: BLE001
            E.log(f"{iid}: ОШИБКА {e!r} — дальше по очереди")
            save_item(iid, status=f"ошибка: {str(e)[:160]}", tried=True)
            continue
        save_item(iid, status="сдан", links=links, bad=bads, at=time.strftime("%d.%m %H:%M"))
        E.log(f"{iid}: СДАН → " + " | ".join(links))
    E.log("очередь пройдена")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
