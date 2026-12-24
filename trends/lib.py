"""Библиотека форматов: популярные концепции TikTok под НАШИ продукты (вкладка «📈 Тренды», юзер 24.12).

Зачем: топ Creative Center — реклама брендов, повторять нечего. Здесь — форматы, которые реально залетают: хук дословно,
монтаж, звук, почему смотрят и как сделать у нас. Карточки пишет чат (посмотрел кадры), цифры обновляются сами и бесплатно.

    python -m trends.lib show [продукт]              форматы для продукта — читать ПЕРЕД концептом по новому ТЗ
    python -m trends.lib add <id:ник> …              скачать ролик, обложку, цифры (потом вписать id в trends/library.json)
    python -m trends.lib refresh                     обновить просмотры всех роликов (без кредитов) → рост за день
    python -m trends.lib search "слова" [--region US] поиск TikTok по словам; нужен FIRECRAWL_API_KEY в .env, 1 кредит
    python -m trends.lib check                       все ли ролики из библиотеки скачаны и с цифрами

Файлы: trends/products.json (продукты и слова поиска), trends/library.json (карточки форматов),
output/_work/trends/clips.json (цифры и история), downloads/trends/lib/… → ролики лежат в downloads/trends/<день>/.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from . import sources
from .common import DL, WORK, env_key, log, num, utf8_stdout

HERE = Path(__file__).resolve().parent
PRODUCTS = HERE / "products.json"
LIBRARY = HERE / "library.json"
CLIPS = WORK / "clips.json"
API = "https://api.firecrawl.dev/v2/scrape"
KEEP = ("plays", "likes", "shares", "comments", "saves", "duration", "music_title", "music_author", "music_original",
        "is_ad", "is_ai", "desc", "photo")


def read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix(f".{os.getpid()}.tmp")
    t.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    t.replace(p)


def page(handle: str, item: str, tries: int = 3) -> dict | None:
    """Открытая страница ролика; TikTok иногда отдаёт пустую — повторяем в новой сессии."""
    for k in range(tries):
        s = sources.session()
        m = sources.video_page(s, handle, item)
        if m:
            return m | {"_s": s}
        time.sleep(1.5 * (k + 1))
    return None


def put(clips: dict, item: str, handle: str, m: dict, day: str) -> dict:
    c = clips.setdefault(item, {"handle": handle, "added": day, "history": {}})
    c.update({k: m[k] for k in KEEP if k in m})
    c["url"] = f"https://www.tiktok.com/@{handle}/{'photo' if m.get('photo') else 'video'}/{item}"
    if m.get("plays"):
        c["history"][day] = m["plays"]
    c["seen"] = time.time()
    return c


def cover(mp4: Path, jpg: Path, at: float) -> bool:
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "1", "-ss", f"{at:.2f}", "-i", str(mp4), "-frames:v", "1",
                        "-vf", "scale=480:-2", "-q:v", "4", "-update", "1", str(jpg)], timeout=40, capture_output=True)
    return r.returncode == 0 and jpg.is_file() and jpg.stat().st_size > 2000


def add(pairs: list[str], threads: int = 5) -> int:
    day = time.strftime("%Y-%m-%d")
    clips = read(CLIPS, {})

    def one(x: str):
        item, _, handle = x.partition(":")
        m = page(handle, item)
        if not m:
            return item, handle, None, "страница не открылась"
        d = clips.get(item, {}).get("media_day") or day
        mp4, jpg = DL / d / f"{item}.mp4", DL / d / f"{item}.jpg"
        mp4.parent.mkdir(parents=True, exist_ok=True)
        ok = mp4.exists() or (not m["photo"] and sources.download(m["_s"], m["play_url"], mp4, 80, ("video/",)))
        if ok and not jpg.exists():
            cover(mp4, jpg, min(1.0, (m["duration"] or 4) * 0.2))
        return item, handle, m | {"media_day": d if ok else ""}, "ок" if ok else "без видео"

    good = 0
    with ThreadPoolExecutor(threads) as ex:
        for item, handle, m, msg in ex.map(one, pairs):
            if m:
                c = put(clips, item, handle, m, day)
                if m["media_day"]:
                    c["media_day"] = m["media_day"]
                good += msg == "ок"
            log(f"  {item} @{handle}: {msg}" + (f" · {m['plays']:,} просмотров".replace(",", " ") if m else ""))
    save(CLIPS, clips)
    return good


def refresh(threads: int = 4) -> tuple[int, int]:
    """Свежие просмотры роликов из библиотеки. Кредиты не тратит: читаем открытые страницы."""
    day, clips = time.strftime("%Y-%m-%d"), read(CLIPS, {})
    used = {str(i) for f in read(LIBRARY, {}).get("formats", []) for i in f.get("clips", [])}
    todo = [(i, c["handle"]) for i, c in clips.items() if i in used]
    ok = 0
    with ThreadPoolExecutor(threads) as ex:
        for (i, h), m in zip(todo, ex.map(lambda x: page(x[1], x[0]), todo)):
            if m:
                put(clips, i, h, m, day)
                ok += 1
    save(CLIPS, clips)
    log(f"библиотека форматов: обновлено {ok} из {len(todo)} роликов")
    return ok, len(todo)


def search(words: str, region: str = "US", months: int = 3) -> list[dict]:
    """Поиск TikTok по словам. Сортировке и датам источника верить нельзя (так написано у него самого) — режем сами."""
    key = env_key("FIRECRAWL_API_KEY")
    if not key:
        raise RuntimeError("нет FIRECRAWL_API_KEY в .env — поиск с сайта выключен, искать может только чат через коннектор")
    r = requests.post(API, timeout=90, headers={"Authorization": f"Bearer {key}"}, json={"alexandria": {
        "provider": "scrapecreators", "capability": "tiktok/search-videos",
        "options": {"query": words, "sort_by": "most-liked", "date_posted": "last-3-months", "region": region, "trim": True}}})
    if r.status_code != 200:
        raise RuntimeError(f"Firecrawl ответил HTTP {r.status_code}")
    res = ((r.json().get("data") or {}).get("alexandria") or [{}])[0]
    if res.get("error"):
        raise RuntimeError(f"Firecrawl: {res['error'].get('message')}")
    return top((res.get("data") or {}).get("search_item_list") or [], months)


def top(items: list[dict], months: int = 3, min_views: int = 200_000) -> list[dict]:
    edge, out = time.time() - months * 31 * 86400, {}
    for v in items:
        st, au = v.get("statistics") or {}, v.get("author") or {}
        if num(v.get("create_time")) < edge or num(st.get("play_count")) < min_views or v.get("is_ad"):
            continue
        out[str(v.get("aweme_id"))] = dict(id=str(v.get("aweme_id")), handle=str(au.get("unique_id") or ""), plays=num(st.get("play_count")),
                                           likes=num(st.get("digg_count")), followers=num(au.get("follower_count")),
                                           sec=num((v.get("video") or {}).get("duration")) // 1000, desc=str(v.get("desc") or "")[:160])
    return sorted(out.values(), key=lambda x: -x["plays"])


def growth(c: dict) -> int:
    """Прибавка просмотров с прошлого замера (0 — замер пока один)."""
    h = sorted((c.get("history") or {}).items())
    return h[-1][1] - h[-2][1] if len(h) > 1 else 0


def view(sign=None, media=None) -> dict:
    """Данные для вкладки: продукты → форматы → ролики с цифрами и подписанными ссылками на видео."""
    clips, lib = read(CLIPS, {}), read(LIBRARY, {})
    out = []
    for f in lib.get("formats", []):
        cs = []
        for i in f.get("clips", []):
            c = clips.get(str(i))
            if not c:
                continue
            v = {k: c.get(k) for k in ("handle", "url", "plays", "likes", "shares", "saves", "duration", "is_ad", "desc",
                                       "music_title", "music_author", "music_original")} | {"id": str(i), "grow": growth(c)}
            d = c.get("media_day")
            for key, ext in (("video", "mp4"), ("cover", "jpg")):
                n = f"{i}.{ext}"
                if d and media and media(f"{d}/{n}"):
                    v[key] = sign("trv", d, n) if sign else f"/trv/{d}/{n}"
            cs.append(v)
        out.append({**f, "clips": sorted(cs, key=lambda v: -(v["plays"] or 0))})
    seen = [c.get("seen", 0) for c in clips.values()]
    return dict(products=read(PRODUCTS, {}).get("products", []), formats=out, updated=lib.get("updated"), numbers=max(seen, default=0))


def show(product: str = "") -> None:
    v = view()
    names = {p["id"]: p["name"] for p in v["products"]}
    for f in v["formats"]:
        if product and product not in f.get("products", []) and product not in f.get("ours", {}):
            continue
        print(f"\n## {f['name']}  [{f.get('status', '')}]" + (f"  авторов за неделю: {f['authors']}" if f.get("authors") else ""))
        for k, t in (("hook", "текст"), ("montage", "монтаж"), ("sound", "звук"), ("why", "почему смотрят"), ("note", "важно")):
            if f.get(k):
                print(f"  {t}: {f[k]}")
        for p, idea in (f.get("ours") or {}).items():
            if not product or p == product:
                print(f"  у нас → {names.get(p, p)}: {idea}")
        for c in f["clips"]:
            print(f"    {(c['plays'] or 0) / 1e6:.1f} млн · {c['duration']} с · {c['url']}")


def check() -> int:
    clips, bad = read(CLIPS, {}), 0
    ids = {p["id"] for p in read(PRODUCTS, {}).get("products", [])}
    for f in read(LIBRARY, {}).get("formats", []):
        for p in set(f.get("products", [])) | set(f.get("ours", {})):
            if p not in ids:
                bad += 1
                print(f"{f['name']}: нет продукта {p}")
        for i in f.get("clips", []):
            c = clips.get(str(i)) or {}
            miss = [e for e in ("mp4", "jpg") if not (c.get("media_day") and (DL / c["media_day"] / f"{i}.{e}").is_file())]
            if not c or miss or not c.get("plays"):
                bad += 1
                print(f"{f['name']}: {i} — {'нет в clips.json' if not c else 'нет ' + ', '.join(miss) if miss else 'нет просмотров'}")
    print("проблем:", bad)
    return bad


def main() -> int:
    utf8_stdout()
    ap = argparse.ArgumentParser(description="Библиотека форматов")
    ap.add_argument("cmd", choices=["show", "add", "refresh", "search", "check"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--region", default="US")
    a = ap.parse_args()
    if a.cmd == "show":
        show(a.args[0] if a.args else "")
    elif a.cmd == "add":
        print("скачано:", add(a.args), "из", len(a.args))
    elif a.cmd == "refresh":
        refresh()
    elif a.cmd == "check":
        return int(check() > 0)
    else:
        for v in search(" ".join(a.args), a.region):
            print(f"{v['plays'] / 1e6:6.1f} млн · {v['followers']:>9} подп. · {v['sec']:>3} с · {v['id']}:{v['handle']} · {v['desc'][:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
