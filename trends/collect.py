"""Сбор трендов за день: хештеги и топ-видео из Creative Center → SQLite, звук/лайки со страниц роликов,
выбор и скачивание топ-роликов для разбора формата. Без входа в аккаунты TikTok.

Запуск отдельно: python -m trends.collect [--day ГГГГ-ММ-ДД] [--no-download]   (обычно — через make_trends.py)
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import sources, store
from .common import DL, WORK, config, log, tick, utf8_stdout

_tl = threading.local()


def _s():
    if not hasattr(_tl, "s"):
        _tl.s = sources.session()
    return _tl.s


def _run(jobs: list, fn, threads: int, what: str) -> tuple[list, int]:
    """Пул потоков по списку срезов. Возвращает (строки, сколько срезов не ответило)."""
    rows, bad = [], 0
    tick(what, total=len(jobs))
    with ThreadPoolExecutor(threads) as ex:
        futs = [ex.submit(fn, *j) for j in jobs]
        for f in as_completed(futs):
            try:
                rows += f.result()
            except Exception as e:                       # noqa: BLE001 — срез не ответил: считаем и идём дальше
                bad += 1
                if bad <= 3:
                    log(f"  {what}: срез не ответил ({e})")
            tick()
    return rows, bad


def collect_hashtags(con, day: str, cfg: dict) -> dict:
    jobs = [(c, p, i) for c in cfg["countries"] for p in cfg["hashtag_periods"] for i in cfg["industries"]]
    rows, bad = _run(jobs, lambda c, p, i: sources.hashtags(_s(), c, p, i), cfg["threads"], "тренды: хештеги")
    store.put_hashtags(con, day, rows)
    return dict(slices=len(jobs), failed=bad, rows=len(rows), unique=len({(r["country"], r["name"]) for r in rows}))


def collect_videos(con, day: str, cfg: dict) -> dict:
    try:
        ends = sources.overview(_s())
    except RuntimeError as e:
        log(f"  топ-видео: нет ответа ({e})")
        return dict(slices=0, failed=1, rows=0, unique=0)
    jobs = [(d, ends[d], m, lab, org) for d in (1, 3, 2) if ends.get(d) for m in (1, 2, 3)
            for lab in cfg["video_labels"] for org in (True, False)]
    rows, bad = _run(jobs, lambda d, e, m, lab, org: sources.top_videos(_s(), d, e, m, lab, org), cfg["threads"],
                     "тренды: топ-видео")
    store.put_videos(con, day, rows)
    return dict(slices=len(jobs), failed=bad, rows=len(rows), unique=len({r["item_id"] for r in rows}), ends=ends)


def collect_meta(con, day: str, cfg: dict) -> dict:
    """Страница ролика — один раз на ролик (звук, длина, лайки). Рост просмотров потом считаем по Creative Center."""
    todo = con.execute(
        "SELECT item_id, MAX(author) author, MAX(views) v FROM videos WHERE day=? AND item_id NOT IN "
        "(SELECT item_id FROM video_meta) GROUP BY item_id ORDER BY v DESC LIMIT ?", (day, cfg["meta_per_run"])).fetchall()
    ok, miss = 0, []
    tick("тренды: звук и цифры роликов", total=len(todo))

    def one(r, pause: float):
        time.sleep(pause)                                  # tiktok.com режет частые запросы: 6 потоков → 80 % пустых
        return r, sources.video_page(_s(), r["author"], r["item_id"])

    def save(m: dict | None) -> bool:
        if m:
            m.pop("play_url", None)
            store.put_meta(con, m)
            con.commit()                                   # сразу: долгая незакрытая запись держит базу закрытой для других
        return bool(m)

    with ThreadPoolExecutor(2) as ex:
        for r, m in ex.map(lambda r: one(r, 0.25), todo):
            if save(m):
                ok += 1
                tick()
            else:
                miss.append(r)
    for r in miss:                                         # кто не ответил — ещё раз по одному, с паузой
        if save(one(r, 1.0)[1]):
            ok += 1
        tick()
    con.commit()
    # звуки дня: сколько топ-роликов дня на каждом звуке
    con.execute("DELETE FROM sounds WHERE day=?", (day,))
    con.execute(
        "INSERT INTO sounds SELECT ?, m.music_id, MAX(m.music_title), MAX(m.music_author), MAX(m.music_original), "
        "COUNT(*), SUM(v.views) FROM (SELECT item_id, MAX(views_life) views FROM videos WHERE day=? GROUP BY item_id) v "
        "JOIN video_meta m ON m.item_id=v.item_id WHERE m.music_id<>'' GROUP BY m.music_id", (day, day))
    con.commit()
    return dict(asked=len(todo), ok=ok)


def pick(con, day: str, cfg: dict) -> list[dict]:
    """Топ-ролики на разбор: по кругу из срезов (сначала органика и свежее: день → неделя → месяц), без уже разобранных."""
    done = {r["item_id"] for r in con.execute("SELECT item_id FROM analysis")}
    rows = con.execute("SELECT * FROM videos WHERE day=?", (day,)).fetchall()
    order = {1: 0, 3: 1, 2: 2}
    slices: dict[tuple, list] = {}
    for r in rows:
        slices.setdefault((1 - r["organic"], order.get(r["period"], 9), r["label"] != "", r["metric"], r["label"]), []).append(r)
    meta = {r["item_id"]: r for r in con.execute("SELECT * FROM video_meta")}
    out, seen = [], set()
    for depth in range(4):
        for key in sorted(slices):
            lst = sorted(slices[key], key=lambda r: r["rank"])
            if depth >= len(lst):
                continue
            r = lst[depth]
            m = meta.get(r["item_id"])
            if r["item_id"] in seen or r["item_id"] in done or not r["video_url"]:
                continue
            if m and (m["photo"] or (m["duration"] or 0) > cfg["max_video_sec"]):
                continue
            seen.add(r["item_id"])
            out.append(dict(r) | ({k: m[k] for k in m.keys() if k not in ("item_id", "fetched")} if m else {}))
            if len(out) >= cfg["max_download"]:
                return out
    return out


def download(con, day: str, cfg: dict, picked: list[dict]) -> list[dict]:
    d = DL / day
    d.mkdir(parents=True, exist_ok=True)
    for p in picked:                                       # звук и длина нужны разбору: у кого страницы нет — берём сейчас
        if "music_title" not in p:
            time.sleep(0.6)
            m = sources.video_page(_s(), p["author"], p["item_id"])
            if m:
                m.pop("play_url", None)
                store.put_meta(con, m)
                p.update({k: (json.dumps(v, ensure_ascii=False) if k == "hashtags" else v) for k, v in m.items() if k != "item_id"},
                         descr=m["desc"])
    con.commit()
    tick("тренды: скачивание топ-роликов", total=len(picked))

    def one(p: dict) -> dict | None:
        f, c = d / f"{p['item_id']}.mp4", d / f"{p['item_id']}.jpg"
        ok = f.exists() or sources.download(_s(), p["video_url"], f, cfg["max_video_mb"], ("video/",))
        if ok and p.get("cover") and not c.exists():
            sources.download(_s(), p["cover"], c, 5, ("image/",))
        tick()
        return (p | dict(file=str(f), cover_file=str(c) if c.exists() else "")) if ok else None

    with ThreadPoolExecutor(min(6, cfg["threads"])) as ex:
        got = [p for p in ex.map(one, picked) if p]
    for p in got:
        p.pop("video_url", None)
        p.pop("cover", None)
    w = WORK / day
    w.mkdir(parents=True, exist_ok=True)
    try:                                                   # второй запуск за день дополняет список, а не затирает
        old = json.loads((w / "picked.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = []
    have = {p["item_id"] for p in got}
    allp = [p for p in old if p.get("item_id") not in have and Path(str(p.get("file") or "")).is_file()] + got
    (w / "picked.json").write_text(json.dumps(allp, ensure_ascii=False, indent=1), encoding="utf-8")
    return got


def main(day: str, do_download: bool = True, max_download: int | None = None) -> dict:
    cfg = config()
    if max_download is not None:
        cfg["max_download"] = max_download
    con = store.connect()
    t0 = time.time()
    con.execute("INSERT INTO runs VALUES(?,?,NULL,'')", (day, t0))
    con.commit()
    log(f"сбор трендов за {day}: страны {', '.join(cfg['countries'])}")
    h = collect_hashtags(con, day, cfg)
    log(f"  хештеги: {h['unique']} разных из {h['slices']} срезов ({h['failed']} не ответили)")
    v = collect_videos(con, day, cfg)
    log(f"  топ-видео: {v['unique']} разных из {v['slices']} срезов ({v['failed']} не ответили)")
    m = collect_meta(con, day, cfg)
    log(f"  страницы роликов: {m['ok']} из {m['asked']}")
    got = []
    if do_download:
        got = download(con, day, cfg, pick(con, day, cfg))
        log(f"  скачано на разбор: {len(got)} → downloads/trends/{day}/")
    con.execute("UPDATE runs SET finished=?, note=? WHERE day=? AND started=?",
                (time.time(), json.dumps(dict(hashtags=h, videos=v, meta=m, downloaded=len(got))), day, t0))
    con.commit()
    con.close()
    return dict(hashtags=h, videos=v, meta=m, downloaded=len(got), sec=round(time.time() - t0, 1))


if __name__ == "__main__":
    utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--no-download", action="store_true")
    a = ap.parse_args()
    from .common import done_progress
    try:
        print(json.dumps(main(a.day, not a.no_download), ensure_ascii=False))
    finally:
        done_progress()
