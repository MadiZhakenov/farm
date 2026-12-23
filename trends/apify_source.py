"""Платный источник (ВЫКЛЮЧЕН, пока юзер не скажет «да»): ролики по нашим нишевым хештегам и словам через Apify.

Зачем: бесплатный Creative Center без входа даёт только топ-3 хештега и топ-4 ролика на срез и не умеет «покажи ролики
по хештегу #mobilegame». Apify-актор clockworks/tiktok-scraper отдаёт ролики по хештегу/поиску со звуком и цифрами.

Цена (сайт Apify, 23.12.2026): от $1.70 за 1000 роликов на платном тарифе, ~$3.70 за 1000 на бесплатном.
  6 хештегов × 30 роликов в день ≈ 5 400 в месяц ≈ $9–20/мес; на бесплатном тарифе ($5 кредитов в месяц) — ~45 роликов в день.

Включается только так:
  1. юзер сам заводит аккаунт Apify и кладёт в .env строку APIFY_TOKEN=…  (мы не регистрируемся и ключи не вводим);
  2. запуск с флагом:  python make_trends.py --apify   (без флага этот файл не вызывается, даже если ключ есть).
На живом ключе НЕ проверялось — ключа нет. Список хештегов и слов: trends/config.json → "apify".
"""
from __future__ import annotations

import json

import requests

from . import store
from .common import env_key, log, num

SCHEMA = """
CREATE TABLE IF NOT EXISTS niche_videos(
  day TEXT, query TEXT, item_id TEXT, author TEXT, followers INT, descr TEXT, url TEXT, created TEXT, duration INT,
  plays INT, likes INT, shares INT, comments INT, saves INT, music_id TEXT, music_title TEXT, music_author TEXT,
  music_original INT, hashtags TEXT, PRIMARY KEY(day, query, item_id));
"""


def enabled() -> bool:
    return bool(env_key("APIFY_TOKEN"))


def fetch(day: str, cfg: dict) -> dict:
    token = env_key("APIFY_TOKEN")
    a = cfg.get("apify") or {}
    if not token:
        return dict(ok=False, msg="нет APIFY_TOKEN в .env — платный источник выключен")
    body = dict(hashtags=a.get("hashtags") or [], searchQueries=a.get("keywords") or [],
                resultsPerPage=int(a.get("results_per_query") or 30), shouldDownloadVideos=False,
                shouldDownloadCovers=False, shouldDownloadSubtitles=False, shouldDownloadSlideshowImages=False)
    try:
        r = requests.post(f"https://api.apify.com/v2/acts/{a.get('actor', 'clockworks~tiktok-scraper')}/run-sync-get-dataset-items",
                          json=body, headers={"Authorization": f"Bearer {token}"}, timeout=600)
        items = r.json() if r.status_code in (200, 201) else None
    except (requests.RequestException, ValueError) as e:
        return dict(ok=False, msg=f"Apify не ответил ({type(e).__name__})")
    if not isinstance(items, list):
        return dict(ok=False, msg=f"Apify вернул HTTP {r.status_code}")
    con = store.connect()
    con.executescript(SCHEMA)
    n = 0
    for it in items:
        if not isinstance(it, dict) or not it.get("id"):
            continue
        au, mu = it.get("authorMeta") or {}, it.get("musicMeta") or {}
        con.execute("INSERT OR REPLACE INTO niche_videos VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            day, str(it.get("searchHashtag", {}).get("name") if isinstance(it.get("searchHashtag"), dict) else it.get("input") or ""),
            str(it["id"]), str(au.get("name") or ""), num(au.get("fans")), str(it.get("text") or "")[:1000],
            str(it.get("webVideoUrl") or ""), str(it.get("createTimeISO") or ""), num((it.get("videoMeta") or {}).get("duration")),
            num(it.get("playCount")), num(it.get("diggCount")), num(it.get("shareCount")), num(it.get("commentCount")),
            num(it.get("collectCount")), str(mu.get("musicId") or ""), str(mu.get("musicName") or ""),
            str(mu.get("musicAuthor") or ""), int(bool(mu.get("musicOriginal"))),
            json.dumps([h.get("name") for h in it.get("hashtags") or [] if isinstance(h, dict)], ensure_ascii=False)))
        n += 1
    con.commit()
    con.close()
    log(f"  Apify: {n} роликов по нишам")
    return dict(ok=True, rows=n)
