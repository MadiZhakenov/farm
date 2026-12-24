"""Дайджест трендов за день: что нового и что выросло со вчера, форматы топ-роликов, звуки, хештеги по нашим нишам.

build(day) → словарь (его же показывает вкладка «📈 Тренды»), telegram_text(d) → сообщение, send(d) → в Телеграм ботом
(через tg_notify.call; токен живёт только в output/_work/tg_bot.json).
"""
from __future__ import annotations

import html
import json
import time

from . import store
from .common import WORK, config, short
from .sources import METRICS, PERIOD_DIM

FLAG = {c: "".join(chr(0x1F1E6 + ord(x) - 65) for x in c) for c in
        ("US", "GB", "CA", "AU", "DE", "FR", "BR", "KR", "MX", "IT", "ES", "JP", "ID", "TR", "AR", "CO", "EG", "IL", "MY", "PH",
         "SA", "SG", "ZA", "TW", "TH", "AE", "VN")}


def _e(s) -> str:
    return html.escape(str(s or ""), quote=False)


def _cut(s, n: int) -> str:
    """Обрезка по слову с многоточием — не посреди слова."""
    s = " ".join(str(s or "").split())
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0].rstrip(" ,;:—-«(") + "…"


def _ru_day(day: str) -> str:
    return f"{day[8:10]}.{day[5:7]}"


def _hashtags(con, day: str, prev: str | None, cfg: dict) -> tuple[dict, list, int]:
    rows = [dict(r) for r in con.execute("SELECT * FROM hashtags WHERE day=?", (day,))]
    old: dict[tuple, dict] = {}
    old_names: set[tuple] = set()
    if prev:
        for r in con.execute("SELECT country, period, industry, name, posts, views, rank FROM hashtags WHERE day=?", (prev,)):
            old[(r["country"], r["period"], r["industry"], r["name"])] = dict(r)
            old_names.add((r["country"], r["name"]))
    ind = cfg["industries"]
    flat = []
    for r in rows:
        o = old.get((r["country"], r["period"], r["industry"], r["name"]))
        new = bool(prev) and (r["country"], r["name"]) not in old_names
        d = dict(name=r["name"], country=r["country"], period=r["period"], industry=r["industry"],
                 industry_name=ind.get(r["industry"], r["industry"]), rank=r["rank"], posts=r["posts"], views=r["views"],
                 growth=r["growth"], curve=json.loads(r["curve"] or "[]"), new=new,
                 posts_delta=(r["posts"] - o["posts"]) if o else None, views_delta=(r["views"] - o["views"]) if o else None,
                 rank_delta=(o["rank"] - r["rank"]) if o else None,
                 creators=[c["handle"] for c in json.loads(r["creators"] or "[]")][:3])
        pd = (d["posts_delta"] or 0) / max(1, o["posts"]) * 100 if o else 0
        d["score"] = round(r["growth"] + (40 if new else 0) + max(-30, min(60, pd)), 1)
        flat.append(d)
    # по нашим нишам: один хештег — одна строка (страны собраны), сначала свежий период (7 дней), потом рост
    niches: dict[str, list] = {}
    for niche, rule in cfg["niches"].items():             # ниша = отрасли TikTok и/или слова в самом хештеге
        ids, words = set(rule.get("industries") or []), [w.lower() for w in rule.get("keywords") or []]
        starts = tuple(w.lower() for w in rule.get("starts") or [])     # «love» с начала: не ловит «gloves»
        best: dict[str, dict] = {}
        for d in sorted((x for x in flat if x["industry"] in ids or any(w in x["name"].lower() for w in words)
                         or (starts and x["name"].lower().startswith(starts))),
                        key=lambda x: (x["period"], -x["score"])):
            b = best.get(d["name"])
            if b is None:
                best[d["name"]] = dict(d, countries=[d["country"]])
            elif d["country"] not in b["countries"]:
                b["countries"].append(d["country"])
                b["new"] = b["new"] or d["new"]
        lst = sorted(best.values(), key=lambda x: (x["period"] != 7, -x["score"], -x["views"]))
        niches[niche] = lst[:12]
    new_n = len({(d["country"], d["name"]) for d in flat if d["new"]})
    return niches, flat, new_n


def _videos(con, day: str, prev: str | None) -> tuple[list, int]:
    old = {r["item_id"]: r["v"] for r in con.execute(
        "SELECT item_id, MAX(views_life) v FROM videos WHERE day=? GROUP BY item_id", (prev,))} if prev else {}
    meta = {r["item_id"]: dict(r) for r in con.execute(
        "SELECT * FROM video_meta WHERE item_id IN (SELECT item_id FROM videos WHERE day=?)", (day,))}
    ana = {r["item_id"]: (r["day"], json.loads(r["json"])) for r in con.execute(
        "SELECT * FROM analysis WHERE item_id IN (SELECT item_id FROM videos WHERE day=?)", (day,))}
    by: dict[str, dict] = {}
    for r in con.execute("SELECT * FROM videos WHERE day=? ORDER BY rank", (day,)):
        v = by.get(r["item_id"])
        place = f"{PERIOD_DIM.get(r['period'], '?')} · {METRICS.get(r['metric'], '?')} #{r['rank']}" + (" · органика" if r["organic"] else "")
        if v is None:
            m, (aday, a) = meta.get(r["item_id"]) or {}, ana.get(r["item_id"]) or (None, None)
            v = by[r["item_id"]] = dict(
                item_id=r["item_id"], author=r["author"], nick=r["nick"], followers=r["followers"], title=r["title"],
                url=f"https://www.tiktok.com/@{r['author']}/video/{r['item_id']}", views=r["views"], views_life=r["views_life"],
                er=round(r["er"] * 100, 3), vtr6=round(r["vtr6"] * 100, 2), created=r["created"], organic=0, places=[],
                new=bool(prev) and r["item_id"] not in old,
                views_delta=(r["views_life"] - old[r["item_id"]]) if r["item_id"] in old else None,
                duration=m.get("duration"), likes=m.get("likes"), shares=m.get("shares"), comments=m.get("comments"),
                saves=m.get("saves"), is_ad=m.get("is_ad"), is_ai=m.get("is_ai"), music_title=m.get("music_title"),
                music_author=m.get("music_author"), music_original=m.get("music_original"),
                tags=json.loads(m.get("hashtags") or "[]")[:8], analysis=a, media_day=aday,
                fresh=bool(a) and aday == day)
        v["organic"] = max(v["organic"], r["organic"])
        v["views"] = max(v["views"], r["views"])
        if len(v["places"]) < 4:
            v["places"].append(place)
    lst = sorted(by.values(), key=lambda v: (not v["fresh"], v["analysis"] is None, -v["views"]))
    return lst, sum(1 for v in lst if v["new"])


def build(day: str) -> dict:
    cfg = config()
    con = store.connect()
    prev = store.prev_day(con, "hashtags", day)
    niches, flat, new_h = _hashtags(con, day, prev, cfg)
    videos, new_v = _videos(con, day, store.prev_day(con, "videos", day))
    # форматы: по разобранным роликам из сегодняшнего топа
    fm: dict[str, dict] = {}
    for v in videos:
        a = v["analysis"]
        if not a:
            continue
        f = fm.setdefault(a["type"], dict(type=a["type"], count=0, views=0, items=[], fits={}))
        f["count"] += 1
        f["views"] += v["views_life"] or v["views"]
        f["items"].append(v["item_id"])
        for x in a.get("fit") or []:
            f["fits"][x["project"]] = f["fits"].get(x["project"], 0) + 1
    formats = sorted(fm.values(), key=lambda f: (-f["count"], -f["views"]))
    for f in formats:
        f["fits"] = [p for p, _ in sorted(f["fits"].items(), key=lambda kv: -kv[1])]
    # звуки
    old_s = {r["music_id"] for r in con.execute("SELECT music_id FROM sounds WHERE day=?", (prev,))} if prev else set()
    srows = [dict(r) for r in con.execute("SELECT * FROM sounds WHERE day=? ORDER BY videos DESC, views DESC", (day,))]
    with_meta = sum(s["videos"] for s in srows)
    orig = sum(s["videos"] for s in srows if s["original"])
    sounds = [dict(s, new=bool(prev) and s["music_id"] not in old_s,
                   url=f"https://www.tiktok.com/music/x-{s['music_id']}") for s in srows if not s["original"]][:20]
    # авторы
    cr: dict[str, dict] = {}
    for v in videos:
        c = cr.setdefault(v["author"], dict(handle=v["author"], nick=v["nick"], followers=v["followers"], videos=0, views=0, tags=[]))
        c["videos"] += 1
        c["views"] += v["views_life"] or v["views"]
    for d in flat:
        if d["country"] == "US" and d["period"] == 7:
            for h in d["creators"]:
                c = cr.setdefault(h, dict(handle=h, nick="", followers=0, videos=0, views=0, tags=[]))
                if d["name"] not in c["tags"]:
                    c["tags"].append(d["name"])
    fol = {r["handle"]: r["f"] for r in con.execute("SELECT handle, MAX(followers) f FROM creators WHERE day=? GROUP BY handle", (day,))}
    for c in cr.values():
        c["followers"] = c["followers"] or fol.get(c["handle"], 0)
    creators = sorted(cr.values(), key=lambda c: (-c["videos"], -len(c["tags"]), -c["views"], -c["followers"]))[:24]
    run = con.execute("SELECT note FROM runs WHERE day=? AND finished IS NOT NULL ORDER BY started DESC LIMIT 1", (day,)).fetchone()
    note = json.loads(run["note"]) if run and run["note"] else {}
    end = ((note.get("videos") or {}).get("ends") or {}).get("1")
    con.close()
    return dict(
        day=day, prev=prev, created=time.time(), first=prev is None,
        data_until=time.strftime("%d.%m", time.gmtime(int(end))) if end else "",
        counts=dict(countries=len(cfg["countries"]), hashtags=len({(d["country"], d["name"]) for d in flat}),
                    videos=len(videos), analysed=sum(1 for v in videos if v["analysis"]),
                    fresh=sum(1 for v in videos if v["fresh"]), new_hashtags=new_h, new_videos=new_v,
                    sound_meta=with_meta, sound_original=orig),
        countries=cfg["countries"], industries=cfg["industries"], formats=formats, videos=videos[:80], sounds=sounds,
        niches=niches, hashtags=sorted(flat, key=lambda d: -d["score"]), creators=creators,
        limits=["Без входа в аккаунт TikTok отдаёт топ-3 хештега на срез (страна × период × отрасль) и топ-4 ролика на срез.",
                "Топ-ролики — только США и в основном партнёрские/рекламные (так устроен раздел Creative Center).",
                "Раздела песен в Creative Center больше нет: звуки берём из самих топ-роликов.",
                "Данные TikTok отстают на 1–3 дня."])


def save(d: dict) -> None:
    w = WORK / d["day"]
    w.mkdir(parents=True, exist_ok=True)
    (w / "digest.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    con = store.connect()
    old = con.execute("SELECT tg_mid FROM digests WHERE day=?", (d["day"],)).fetchone()
    con.execute("INSERT OR REPLACE INTO digests VALUES(?,?,?,?,?)",
                (d["day"], d["created"], telegram_text(d), json.dumps(d, ensure_ascii=False), old["tg_mid"] if old else None))
    con.commit()
    con.close()


def _arrow(g: float) -> str:
    return "↑" if g >= 20 else "↓" if g <= -20 else "→"


def telegram_text(d: dict, site: str = "") -> str:
    c = d["counts"]
    out = [f"📈 <b>Тренды TikTok · {_ru_day(d['day'])}</b>",
           f"стран: {c['countries']} · хештегов: {c['hashtags']} · топ-роликов (США): {c['videos']}"
           + (f" · данные TikTok по {d['data_until']}" if d["data_until"] else "")]
    out.append("Первый сбор: сравнение «что выросло со вчера» появится со второго дня, пока — рост по кривой TikTok за 7 дней."
               if d["first"] else f"Со вчера ({_ru_day(d['prev'])}): новых хештегов {c['new_hashtags']}, новых роликов в топе {c['new_videos']}.")
    vids = [v for v in d["videos"] if v["analysis"]]
    if vids:
        out += ["", "🎬 <b>Форматы топ-роликов</b>",
                " · ".join(f"{_e(f['type'])} ×{f['count']}" for f in d["formats"][:6])]
        out.append("<i>Разбор делает локальная модель — идеи «как повторить» черновые.</i>")
        top = sorted(vids, key=lambda v: (not v["fresh"], -(v["views_delta"] or 0), -v["views"]))[:5]
        for i, v in enumerate(top, 1):
            a = v["analysis"]
            dur = v.get("duration") or a.get("duration")
            head = (f"{i}. <a href=\"{_e(v['url'])}\">@{_e(v['author'])}</a> · <b>{_e(a['type'])}</b>"
                    + (f" · {round(float(dur))} с" if dur else "") + f" · {short(v['views'])} просм."
                    + (f" (+{short(v['views_delta'])} за день)" if (v.get("views_delta") or 0) > 0 else "")
                    + (" · 🆕" if v["new"] else ""))
            out.append(head)
            out.append(f"   Хук: {_e(_cut(a['hook'], 190))}")
            if a.get("onscreen"):
                out.append(f"   Текст: «{_e(_cut(a['onscreen'], 80))}»")
            if v.get("music_title") and not v.get("music_original"):     # свой голос автора — не пишем, только трек
                out.append(f"   Звук: {_e(_cut(a.get('music_fact') or '', 80))}")
            for f in [f for f in a.get("fit") or [] if f.get("idea")][:1]:       # без идеи строка пустая — не пишем
                out.append(f"   → <b>{_e(f['project'])}</b>" + (f": {_e(_cut(f['idea'], 170))}" if f.get("idea") else ""))
    out += ["", "🎵 <b>Звуки в топ-роликах</b>"]
    snd = [s for s in d["sounds"] if s["videos"] >= 1][:5]
    if snd:
        out += [f"• «{_e(s['title'][:50])}» — {_e(s['author'][:30])}" + (f" · в {s['videos']} роликах" if s["videos"] > 1 else "")
                + (" · 🆕" if s["new"] else "") for s in snd]
    if c["sound_meta"]:
        out.append(f"На оригинальном звуке автора — {round(c['sound_original'] / c['sound_meta'] * 100)} % топа.")
    out += ["", "#️⃣ <b>Хештеги, которые растут</b>"]
    for niche, lst in d["niches"].items():
        best = [h for h in lst if h["period"] == 7][:4] or lst[:3]
        if not best:
            continue
        out.append(f"<b>{_e(niche)}</b>: " + " · ".join(
            f"#{_e(h['name'])} {''.join(FLAG.get(x, x) for x in h['countries'][:3])}{_arrow(h['growth'])}"
            + (f" {short(h['posts'])} постов" if h["posts"] else "") + ("🆕" if h["new"] else "") for h in best))
    cr = [x for x in d["creators"] if x["videos"]][:6]
    if cr:
        out += ["", "👤 <b>Авторы топа</b>: " + ", ".join(
            f"@{_e(x['handle'])}" + (f" ({short(x['followers'])})" if x["followers"] else "") for x in cr)]
    if site:
        out += ["", f"Все ролики с разбором, страны и отрасли: <a href=\"{site}/trends\">вкладка «📈 Тренды»</a>"]
    txt = "\n".join(out)
    while len(txt) > 4000 and len(out) > 8:                 # Телеграм: до 4096 знаков — режем с хвоста списков
        out.pop(-3 if site else -1)
        txt = "\n".join(out)
    while "\n\n\n" in txt:                                   # после обрезки мог остаться двойной пропуск
        txt = txt.replace("\n\n\n", "\n\n")
    return txt


def send(d: dict, resend: bool = False, text: str = "") -> dict:
    """Одно сообщение на день. Повторно — только с resend. text — готовая сводка (ночной поиск, trends/night.py)."""
    import tg_notify
    con = store.connect()
    row = con.execute("SELECT tg_mid FROM digests WHERE day=?", (d["day"],)).fetchone()
    if row and row["tg_mid"] and not resend:
        con.close()
        return dict(ok=True, skipped=True, msg="дайджест за этот день уже отправлен (повтор — --resend)")
    c = tg_notify.conf()
    if not c or not c.get("chat_id"):
        con.close()
        return dict(ok=False, msg="бот Телеграма не настроен или не привязан (output/_work/tg_bot.json)")
    text = text or telegram_text(d, getattr(tg_notify, "SITE", ""))
    con.execute("INSERT OR IGNORE INTO digests VALUES(?,?,?,?,NULL)", (d["day"], time.time(), text, "{}"))   # сводка уходит раньше общего топа
    con.commit()
    for pause in (10, 30, 0):                              # связь оборвалась (23.12: ConnectionReset) — ещё две попытки
        r = tg_notify.call("sendMessage", data=dict(chat_id=c["chat_id"], text=text, parse_mode="HTML",
                                                   disable_web_page_preview="true"))
        if r.get("ok") or r.get("error_code") or not pause:    # error_code = Телеграм ответил отказом, повтор не поможет
            break
        time.sleep(pause)
    if r.get("ok"):
        con.execute("UPDATE digests SET tg_mid=?, text=? WHERE day=?", ((r.get("result") or {}).get("message_id"), text, d["day"]))
        con.commit()
        tg_notify.log(f"тренды {d['day']}: дайджест отправлен")
    con.close()
    return dict(ok=bool(r.get("ok")), msg=str(r.get("description") or "отправлено"), chars=len(text))
