"""SQLite трекера трендов: output/_work/trends/trends.db. Каждая строка — с датой сбора (day, ГГГГ-ММ-ДД)."""
from __future__ import annotations

import json
import sqlite3
import time

from .common import DB, WORK

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(day TEXT, started REAL, finished REAL, note TEXT);
CREATE TABLE IF NOT EXISTS hashtags(
  day TEXT, country TEXT, period INT, industry TEXT, rank INT, hashtag_id TEXT, name TEXT, posts INT, views INT,
  curve TEXT, growth REAL, industries TEXT, creators TEXT,
  PRIMARY KEY(day, country, period, industry, rank));
CREATE INDEX IF NOT EXISTS hashtags_name ON hashtags(name, country, day);
CREATE TABLE IF NOT EXISTS videos(
  day TEXT, country TEXT, period INT, metric INT, label TEXT, organic INT, rank INT, item_id TEXT, author TEXT, nick TEXT,
  followers INT, title TEXT, views INT, views_life INT, organic_views INT, er REAL, vtr6 REAL, created INT,
  content_type INT, cover TEXT, video_url TEXT,
  PRIMARY KEY(day, country, period, metric, label, organic, rank));
CREATE INDEX IF NOT EXISTS videos_item ON videos(item_id, day);
CREATE TABLE IF NOT EXISTS video_meta(
  item_id TEXT PRIMARY KEY, fetched REAL, duration INT, music_id TEXT, music_title TEXT, music_author TEXT,
  music_original INT, plays INT, likes INT, shares INT, comments INT, saves INT, is_ad INT, is_ai INT, hashtags TEXT,
  descr TEXT, lang TEXT, photo INT);
CREATE TABLE IF NOT EXISTS creators(
  day TEXT, country TEXT, handle TEXT, nick TEXT, followers INT, source TEXT, ref TEXT,
  PRIMARY KEY(day, country, handle, source, ref));
CREATE TABLE IF NOT EXISTS sounds(
  day TEXT, music_id TEXT, title TEXT, author TEXT, original INT, videos INT, views INT,
  PRIMARY KEY(day, music_id));
CREATE TABLE IF NOT EXISTS analysis(
  item_id TEXT PRIMARY KEY, day TEXT, file TEXT, source TEXT, json TEXT);
CREATE TABLE IF NOT EXISTS digests(day TEXT PRIMARY KEY, created REAL, text TEXT, json TEXT, tg_mid INT);
"""


def connect() -> sqlite3.Connection:
    WORK.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def put_hashtags(con, day: str, rows: list[dict]) -> None:
    con.executemany(
        "INSERT OR REPLACE INTO hashtags VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(day, r["country"], r["period"], r["industry"], r["rank"], r["hashtag_id"], r["name"], r["posts"], r["views"],
          json.dumps(r["curve"]), r["growth"], json.dumps(r["industries"]), json.dumps(r["creators"], ensure_ascii=False))
         for r in rows])
    con.executemany(
        "INSERT OR REPLACE INTO creators VALUES(?,?,?,?,?,?,?)",
        [(day, r["country"], c["handle"], c["nick"], c["followers"], "hashtag", r["name"])
         for r in rows for c in r["creators"]])
    con.commit()


def put_videos(con, day: str, rows: list[dict]) -> None:
    con.executemany(
        "INSERT OR REPLACE INTO videos VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(day, r["country"], r["period"], r["metric"], r["label"], r["organic"], r["rank"], r["item_id"], r["author"],
          r["nick"], r["followers"], r["title"], r["views"], r["views_life"], r["organic_views"], r["er"], r["vtr6"],
          r["created"], r["content_type"], r["cover"], r["video_url"]) for r in rows])
    con.executemany(
        "INSERT OR REPLACE INTO creators VALUES(?,?,?,?,?,?,?)",
        [(day, r["country"], r["author"], r["nick"], r["followers"], "video", r["item_id"]) for r in rows if r["author"]])
    con.commit()


def put_meta(con, m: dict) -> None:
    con.execute(
        "INSERT OR REPLACE INTO video_meta VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (m["item_id"], time.time(), m["duration"], m["music_id"], m["music_title"], m["music_author"], m["music_original"],
         m["plays"], m["likes"], m["shares"], m["comments"], m["saves"], m["is_ad"], m["is_ai"],
         json.dumps(m["hashtags"], ensure_ascii=False), m["desc"], m["lang"], m["photo"]))


def prev_day(con, table: str, day: str) -> str | None:
    r = con.execute(f"SELECT MAX(day) d FROM {table} WHERE day < ?", (day,)).fetchone()
    return r["d"] if r and r["d"] else None


def days(con) -> list[str]:
    return [r["day"] for r in con.execute("SELECT day FROM digests ORDER BY day DESC")]
