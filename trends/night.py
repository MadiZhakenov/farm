"""Утренняя сводка ночного поиска: что нового популярного нашлось под наши продукты (юзер 24.12: вместо рекламы брендов).

Ночью машина читает только текст с экрана (процессор). Название, монтаж и идею дописывает чат: <день>/night_cards.json
{id: {name, onscreen, structure, why, idea, fits}} → `make_trends.py --night --skip-collect --no-tg`.

build(day, picked, stat) → output/_work/trends/<день>/night.json (вкладка «📈 Тренды» → «Новое»), text(d) → сообщение в Телеграм.
"""
from __future__ import annotations

import html
import json
import re
import time

from . import find, lib
from .common import WORK, short

KEEP = ("id", "site", "url", "handle", "plays", "likes", "shares", "saves", "followers", "created", "sec", "desc", "product",
        "music", "music_author", "music_original", "words")
FROM = ("name", "hook", "type", "onscreen", "structure", "why", "idea", "fits", "source", "music_fact")


def _cut(s, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(" ,;:—-«(") + "…"


def build(day: str, picked: list[dict], stat: dict) -> dict:
    w = WORK / day
    ana = {a["item_id"]: a for a in lib.read(w / "night_analysis.json", [])}
    hand = lib.read(w / "night_cards.json", {})            # карточки, которые написал чат по кадрам: важнее машинного текста с экрана
    old = lib.read(w / "night.json", {})
    clips = {c["id"]: c for c in old.get("clips", [])}     # повторный запуск за день дополняет, а не затирает
    for v in picked:
        a = ana.get(v["id"]) or {}
        clips[v["id"]] = {k: v.get(k) for k in KEEP} | {k: a.get(k) for k in FROM} | (hand.get(v["id"]) or {}) | dict(day=day)
    view = lib.view()
    grew = sorted((dict(name=f["name"], grow=sum(max(0, c["grow"]) for c in f["clips"])) for f in view["formats"]), key=lambda x: -x["grow"])
    d = dict(day=day, created=time.time(), stat=stat or old.get("stat") or {}, clips=list(clips.values()), sounds=find.sounds(day),
             grew=[g for g in grew if g["grow"] >= 50_000][:4])
    lib.save(w / "night.json", d)
    return d


def recent(sign=None, media=None, n: int = 10) -> list[dict]:
    """Последние ночи для вкладки: свежие первыми, со ссылками на видео."""
    out = []
    for f in sorted(WORK.glob("20??-??-??/night.json"), reverse=True)[:n]:
        d = lib.read(f, {})
        for c in d.get("clips", []):
            for key, ext in (("video", "mp4"), ("cover", "jpg")):
                name = f"{c['id']}.{ext}"
                if media and media(f"{d['day']}/{name}"):
                    c[key] = sign("trv", d["day"], name) if sign else f"/trv/{d['day']}/{name}"
        d["clips"] = [c for c in d.get("clips", []) if c.get("video") or not media]
        out.append(d)
    return out


def _e(s) -> str:
    return html.escape(str(s or ""), quote=False)


def text(d: dict, site: str = "") -> str:
    P = lib.read(lib.PRODUCTS, {})
    names = [(g["id"], g["name"]) for g in P.get("products", []) + ([P["memes"]] if P.get("memes") else [])]
    good = [c for c in d["clips"] if c.get("fits") is not False]
    st = d.get("stat") or {}
    out = [f"🌙 <b>Новое под наши продукты · {d['day'][8:10]}.{d['day'][5:7]}</b>",
           f"Ночью посмотрел {st.get('seen', 0)} роликов, выбрал самые быстрые: {len(good)}."]
    for i, name in names:
        cs = sorted((c for c in good if c["product"] == i), key=lambda c: -(c["plays"] or 0))[:2]
        if not cs:
            continue
        out += ["", f"<b>{_e(name)}</b>"]
        for c in cs:
            title = _cut(c.get("name"), 60) or ("«" + _cut(re.sub(r"#\S+", "", c.get("onscreen") or c["desc"]), 60) + "»")
            out.append(f"• <a href=\"{_e(c['url'])}\">{_e(title)}</a> · {short(c['plays'])}" + (f" · {c['sec']} с" if c.get("sec") else ""))
            if c.get("onscreen") and c.get("name"):
                out.append(f"   Текст: «{_e(_cut(c['onscreen'], 90))}»")
            if c.get("idea"):
                out.append(f"   У нас: {_e(_cut(c['idea'], 170))}")
    snd = [s for s in d.get("sounds", []) if s["name"]][:3]
    if snd:
        out += ["", "🎵 <b>Один звук у разных авторов</b>"]
        out += [f"• <a href=\"{_e(s['url'])}\">{_e(_cut(s['name'], 45))}</a> · авторов: {s['authors']}" for s in snd]
    if d.get("grew"):
        out += ["", "📈 <b>Растут в библиотеке</b>"] + [f"• {_e(g['name'])} · +{short(g['grow'])}" for g in d["grew"]]
    if site:
        out += ["", f"<a href=\"{site}/trends\">Посмотреть все ролики на вкладке «Тренды»</a>"]
    # Телеграм: до 4096 знаков видимого текста (ссылки не в счёт); режем идеи с конца, ссылки оставляем
    while len(html.unescape(re.sub(r"<[^>]+>", "", "\n".join(out)))) > 4000:
        k = max((i for i, x in enumerate(out) if x.startswith("   ")), default=None)
        out.pop(k if k is not None else -2)
    return "\n".join(out)


def load(day: str) -> dict:
    return json.loads((WORK / day / "night.json").read_text(encoding="utf-8"))
