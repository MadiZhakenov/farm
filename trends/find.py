"""Ночной поиск популярных роликов по словам наших продуктов. Бесплатно: без ключей, аккаунтов и эмуляторов (юзер 24.12).

Откуда:
- TikTok: открытые страницы подборок tiktok.com/discover/<слова> через скрытый Edge с пустым временным профилем (Playwright;
  браузер юзера не трогаем). На странице 26–52 ролика с просмотрами, датой, звуком. Страница есть не для каждой фразы: рабочие
  слова лежат в products.json → topics, пустые за ночь пропускаем.
- YouTube Shorts: обычная страница поиска, фильтр «Shorts», просмотры и возраст написаны в карточке.
Капчу не решаем и не обходим: показали — на сегодня с TikTok закончили.

    python -m trends.find topics "слова" "слова"      есть ли подборка по словам и сколько в ней свежих популярных
    python -m trends.find run                         полный проход по всем продуктам → output/_work/trends/found.json
"""
from __future__ import annotations

import argparse
import json
import queue
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import lib, sources
from .common import DL, WORK, config, log, num, tick, utf8_stdout

FOUND = WORK / "found.json"
MONTHS = 4                                                 # старше — уже не тренд
SHORTS = "EgIQCQ=="                                        # фильтр поиска YouTube «только Shorts»
AGE = {"minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "month": 30.4, "year": 365}


LEAST = {"tiktok": 200_000, "youtube": 500_000}            # меньше — не «популярное»
AD = re.compile(r"#(ad|ads|affiliate|sponsored|tiktokshop\w*|\w*partner|реклама)\b", re.I)
ALIEN = re.compile(r"[\u0400-\u04ff\u0590-\u06ff\u0900-\u0eff\u3040-\u30ff]")      # не наши рынки: по подписи видно сразу
LANGS = {"", "un", "en", "es", "ko", "pt"}


class Captcha(RuntimeError):
    pass


def slug(words: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", words.lower().replace("'", "")).strip("-")


def _tt(v: dict) -> dict | None:
    st, au, mu = v.get("stats") or {}, v.get("author") or {}, v.get("music") or {}
    if not v.get("id") or not isinstance(au, dict) or not au.get("uniqueId"):
        return None
    return dict(id=str(v["id"]), site="tiktok", handle=au["uniqueId"], plays=num(st.get("playCount")), likes=num(st.get("diggCount")),
                shares=num(st.get("shareCount")), followers=num((v.get("authorStats") or {}).get("followerCount")),
                created=num(v.get("createTime")), sec=num((v.get("video") or {}).get("duration")), desc=str(v.get("desc") or "")[:300],
                music_id=str(mu.get("id") or ""), music=str(mu.get("title") or "")[:80], music_original=bool(mu.get("original")),
                is_ad=bool(v.get("isAd")), url=f"https://www.tiktok.com/@{au['uniqueId']}/video/{v['id']}")


def tiktok_topics(words: list[str], each=None) -> dict[str, list[dict]]:
    """Подборки по словам. each(слова, ролики, похожие) — по мере готовности. Одна вкладка, по очереди: нагрузка как у человека."""
    from playwright.sync_api import Error, sync_playwright
    out: dict[str, list[dict]] = {}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True)
        try:
            ctx = b.new_context(locale="en-US", viewport={"width": 1280, "height": 900})
            ctx.route("**/*", lambda r: r.abort() if r.request.resource_type in ("image", "media", "font") else r.continue_())
            pg, got = ctx.new_page(), []
            # только догруженные ответы: json() у недогруженного ждёт вечно (24.12 проход завис на третьем слове)
            pg.on("requestfinished", lambda q: got.append(q.response()) if "/api/seo/kap/" in q.url else None)
            for w in words:
                got.clear()
                try:
                    pg.goto("https://www.tiktok.com/discover/" + slug(w), wait_until="domcontentloaded", timeout=20000)
                    for k in range(9):                     # вторая порция приходит после прокрутки
                        pg.wait_for_timeout(700)
                        if sum("video_list" in r.url for r in got if r) >= 2:
                            break
                        if k >= 2:
                            pg.mouse.wheel(0, 3500)
                    text = pg.evaluate("document.body.innerText")
                except Error:
                    out[w] = []
                    if each:
                        each(w, [], [])
                    continue
                if "fit the puzzle" in text:
                    raise Captcha(w)
                items, near = {}, []
                for r in [r for r in got if r]:
                    try:
                        j = r.json()
                    except (Error, ValueError):
                        continue
                    for val in j.values():
                        for v in val if isinstance(val, list) else []:
                            if isinstance(v, dict) and (x := _tt(v)):
                                items[x["id"]] = x
                    if "related_keywords" in r.url:
                        near = re.findall(r'"(?:keyword|title|name|text)"\s*:\s*"([^"]{3,60})"', json.dumps(j, ensure_ascii=False))
                out[w] = list(items.values())
                if each:
                    each(w, out[w], near)
        finally:
            b.close()
    return out


def crawl(words: list[str], each, lanes: int = 2, quiet: float = 45) -> None:
    """Те же подборки в отдельных процессах под присмотром: молчит quiet секунд — убить и продолжить со следующего слова."""
    stop = threading.Event()

    def lane(todo: list[str]) -> None:
        for _ in range(6):
            if not todo or stop.is_set():
                return
            c = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "trends.find", "lines", *todo], cwd=lib.HERE.parent, encoding="utf-8",
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            q: queue.Queue = queue.Queue()
            threading.Thread(target=lambda: ([q.put(x) for x in c.stdout], q.put(None)), daemon=True).start()
            try:
                while (ln := q.get(timeout=quiet)) is not None:
                    j = json.loads(ln)
                    if j.get("captcha"):
                        log(f"  TikTok показал капчу на «{j['captcha']}» — на сегодня с ним закончили")
                        stop.set()
                        return
                    if j["w"] in todo:
                        todo = todo[todo.index(j["w"]) + 1:]
                        with lock:
                            each(j["w"], j["items"], j["near"])
                if c.wait(10) == 0:
                    return
                todo = todo[1:]                            # процесс упал на этом слове
            except queue.Empty:
                log(f"  TikTok «{todo[0]}»: завис — пропускаю")
                todo = todo[1:]
            finally:
                if c.poll() is None:                       # вместе со своим скрытым Edge
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(c.pid)], capture_output=True)

    lock = threading.Lock()
    with ThreadPoolExecutor(lanes) as ex:
        list(ex.map(lane, [words[i::lanes] for i in range(lanes)]))


def _views(s: str) -> int:
    m = re.search(r"([\d.,]+)\s*(thousand|million|billion)?\s+views?", s)
    return int(float(m.group(1).replace(",", "")) * {"thousand": 1e3, "million": 1e6, "billion": 1e9}.get(m.group(2), 1)) if m else 0


def _walk(x, out: list) -> list:
    if isinstance(x, dict):
        if "shortsLockupViewModel" in x:
            out.append(x["shortsLockupViewModel"])
        for v in x.values():
            _walk(v, out)
    elif isinstance(x, list):
        for v in x:
            _walk(v, out)
    return out


def shorts(words: str) -> list[dict]:
    t = sources.session().get("https://www.youtube.com/results", timeout=25,
                              params=dict(search_query=words, sp=SHORTS, hl="en", gl="US")).text
    m = re.search(r"ytInitialData\s*=\s*", t)
    if not m:
        return []
    d, _ = json.JSONDecoder().raw_decode(t[m.end():])
    out = {}
    for o in _walk(d, []):
        i, s = str(o.get("entityId") or "").replace("shorts-shelf-item-", ""), str(o.get("accessibilityText") or "")
        a = re.search(r"(\d+) (minute|hour|day|week|month|year)s? ago", s)
        if len(i) != 11 or not a:
            continue
        out[i] = dict(id=i, site="youtube", handle="", plays=_views(s), likes=0, shares=0, followers=0, sec=0, is_ad=False,
                      created=int(time.time() - int(a.group(1)) * AGE[a.group(2)] * 86400), music_id="", music="", music_original=False,
                      desc=re.sub(r",\s*[\d.,]+\s*(?:thousand|million|billion)?\s*views?.*$", "", s)[:300], url=f"https://www.youtube.com/shorts/{i}")
    return list(out.values())


def fresh(items: list[dict], least: int) -> list[dict]:
    edge = time.time() - MONTHS * 30.4 * 86400
    return sorted((v for v in items if v["created"] > edge and v["plays"] >= least and not v["is_ad"] and not AD.search(v["desc"])
                   and not ALIEN.search(v["desc"])), key=lambda v: -v["plays"])


def score(v: dict) -> float:
    """Просмотры в день; маленькому автору — больше веса: там сработал сам ролик, а не подписчики."""
    days = max(3.0, (time.time() - v["created"]) / 86400)
    small = 1.6 if 0 < v["followers"] < 50_000 else 0.6 if v["followers"] > 2_000_000 else 1.0
    return v["plays"] / days * small


def load() -> dict:
    return lib.read(FOUND, {})


def search(day: str) -> dict:
    """Все слова всех продуктов → found.json (что видели, когда впервые, просмотры по дням). Возвращает, сколько чего."""
    P = lib.read(lib.PRODUCTS, {})
    groups = P.get("products", []) + [P["memes"]] if P.get("memes") else P.get("products", [])
    found, stat = load(), dict(topics=0, shorts=0, seen=0, new=0)
    ids: set[str] = set()

    def put(v: dict, group: str, words: str) -> None:
        ids.add(v["id"])
        o = found.get(v["id"])
        if not o:
            o = found[v["id"]] = dict(first=day, products=[], words=[], hist={})
            stat["new"] += 1
        o.update(v)
        o["hist"][day] = v["plays"]
        if group not in o["products"]:
            o["products"].append(group)
        if words not in o["words"]:
            o["words"].append(words)

    where = [(g["id"], w) for g in groups for w in g.get("topics", [])]
    tick("тренды: поиск в TikTok", total=len(where))
    by = {w: g for g, w in where}

    def each(w: str, items: list[dict], _near: list) -> None:
        stat["topics"] += bool(items)
        for v in items:
            put(v, by[w], w)
        tick()

    try:
        crawl([w for _, w in where], each)
    except Exception as e:                                 # noqa: BLE001 — браузер не поднялся: YouTube всё равно соберём
        log(f"  поиск в TikTok не сработал: {type(e).__name__}: {str(e)[:120]}")
    ytw = [(g["id"], w) for g in groups for w in g.get("shorts", [])]
    tick("тренды: поиск в YouTube", total=len(ytw))

    def yt(x):
        try:
            return x, shorts(x[1])
        except Exception as e:                             # noqa: BLE001
            log(f"  YouTube «{x[1]}»: {type(e).__name__}")
            return x, []

    with ThreadPoolExecutor(3) as ex:
        for (g, w), items in ex.map(yt, ytw):
            stat["shorts"] += bool(items)
            for v in items:
                put(v, g, w)
            tick()
    stat["seen"] = len(ids)
    edge = time.strftime("%Y-%m-%d", time.localtime(time.time() - 60 * 86400))
    lib.save(FOUND, {k: v for k, v in found.items() if max(v["hist"]) >= edge})
    log(f"  поиск: просмотрено {stat['seen']} роликов ({stat['topics']} подборок TikTok, {stat['shorts']} поисков YouTube), впервые {stat['new']}")
    return stat


def pick(total: int) -> list[dict]:
    """Что разобрать сегодня: по кругу по продуктам, внутри — самые быстрые; без повторов авторов и уже показанного."""
    found, have = load(), set(lib.read(lib.CLIPS, {}))
    P = lib.read(lib.PRODUCTS, {})
    names = {g["id"]: g for g in P.get("products", []) + ([P["memes"]] if P.get("memes") else [])}
    rows = [v for v in found.values() if not v.get("used") and v["id"] not in have]
    rows = [v for site, least in LEAST.items() for v in fresh([x for x in rows if x["site"] == site], least)]
    lines = {g: sorted((v for v in rows if v["products"][0] == g), key=lambda v: -score(v)) for g in names}
    out, seen, authors = [], set(), set()
    for depth in range(12):
        for g, lst in lines.items():
            while lst and (lst[0]["id"] in seen or (lst[0]["handle"] and lst[0]["handle"] in authors)):
                lst.pop(0)
            if not lst or depth >= names[g].get("per_night", 3):
                continue
            v = lst.pop(0)
            seen.add(v["id"])
            authors.add(v["handle"])
            out.append(v | dict(product=g, product_name=names[g]["name"], product_about=names[g].get("about", "")))
            if len(out) >= total:
                return out
    return out


def _youtube(v: dict, dst) -> dict | None:
    import yt_dlp
    opt = dict(quiet=True, no_warnings=True, noprogress=True, outtmpl=str(dst), merge_output_format="mp4", max_filesize=80 * 2**20,
               format="bv*[height<=1280][vcodec^=avc1][ext=mp4]+ba[ext=m4a]/b[ext=mp4]")
    with yt_dlp.YoutubeDL(opt) as y:
        i = y.extract_info(v["url"], download=True)
    return dict(handle=str(i.get("uploader_id") or i.get("channel") or "").lstrip("@"), plays=num(i.get("view_count")) or v["plays"],
                likes=num(i.get("like_count")), sec=num(i.get("duration")), followers=num(i.get("channel_follower_count")),
                desc=str(i.get("title") or v["desc"])[:300])


def fetch(day: str, picked: list[dict]) -> list[dict]:
    """Ролик, обложка и точные цифры. Реклама и чужой язык отсеиваются здесь — страница ролика честнее подборки."""
    d = DL / day
    d.mkdir(parents=True, exist_ok=True)
    tick("тренды: скачивание найденного", total=len(picked))

    def one(v: dict) -> tuple[dict, str]:
        mp4, jpg = d / f"{v['id']}.mp4", d / f"{v['id']}.jpg"
        try:
            if v["site"] == "tiktok":
                m = lib.page(v["handle"], v["id"])
                if not m:
                    return v, "страница не открылась"
                if m["is_ad"]:
                    return v, "реклама"
                if (m["lang"] or "") not in LANGS or m["photo"]:
                    return v, "не наш язык" if not m["photo"] else "карусель"
                v = v | dict(plays=m["plays"] or v["plays"], likes=m["likes"], shares=m["shares"], saves=m["saves"], sec=m["duration"],
                             desc=m["desc"][:300], music=m["music_title"], music_author=m["music_author"], music_original=bool(m["music_original"]))
                if not mp4.exists() and not sources.download(m["_s"], m["play_url"], mp4, 80, ("video/",)):
                    return v, "не скачался"
            elif not mp4.exists():
                v = v | _youtube(v, mp4)
            if not jpg.exists():
                lib.cover(mp4, jpg, min(1.0, (v["sec"] or 4) * 0.2))
            return v, "" if mp4.exists() else "не скачался"
        except Exception as e:                             # noqa: BLE001 — один ролик не должен ронять ночь
            return v, type(e).__name__
        finally:
            tick()

    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(one, picked))
    found = load()
    for v, why in got:                                     # не показывать второй раз; не открылась страница — попробуем завтра
        if v["id"] in found and why not in ("страница не открылась", "не скачался"):
            found[v["id"]]["used"] = day if not why else why
        if why:
            log(f"  пропущен {v['id']}: {why}")
    lib.save(FOUND, found)
    return [v | dict(item_id=v["id"], file=str(d / f"{v['id']}.mp4"), author=v["handle"], descr=v["desc"], music_title=v.get("music", ""))
            for v, why in got if not why]


def sounds(day: str, least: int = 3) -> list[dict]:
    """Один звук у разных авторов за последние 6 недель — признак тренда. Считаем по всему, что видели."""
    edge, by = time.time() - 42 * 86400, {}
    for v in load().values():
        if v.get("music_id") and v["created"] > edge and v["plays"] >= 50_000 and v["handle"] and not ALIEN.search(v["desc"]):
            by.setdefault(v["music_id"], []).append(v)
    out = []
    for i, vs in by.items():
        people = {v["handle"] for v in vs}
        if len(people) >= least:
            vs.sort(key=lambda v: -v["plays"])
            out.append(dict(id=i, name=vs[0]["music"], original=vs[0]["music_original"], authors=len(people),
                            new=len({v["handle"] for v in vs if v["first"] == day}), plays=sum(v["plays"] for v in vs),
                            url=f"https://www.tiktok.com/music/x-{i}", clips=[v["url"] for v in vs[:3]]))
    return sorted(out, key=lambda x: (-x["authors"], -x["plays"]))[:8]


def main() -> int:
    utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["topics", "run", "lines"])
    ap.add_argument("words", nargs="*")
    a = ap.parse_args()
    if a.cmd == "lines":                                   # служебное: по строке JSON на слово, читает crawl()
        def line(w, items, near):
            print(json.dumps(dict(w=w, items=items, near=near), ensure_ascii=False), flush=True)
        try:
            tiktok_topics(a.words, line)
        except Captcha as e:
            print(json.dumps(dict(captcha=str(e))), flush=True)
    elif a.cmd == "topics":
        def each(w, items, near):
            f = fresh(items, 200_000)
            print(f"{len(items):3} роликов, свежих от 200К: {len(f):2} · {w} · "
                  + "; ".join(f"{v['plays'] / 1e6:.1f}М {v['desc'][:45]}" for v in f[:2]) + (f"\n      рядом: {near[:12]}" if near else ""), flush=True)
        crawl(a.words, each)
    else:
        day = time.strftime("%Y-%m-%d")
        print(search(day))
        for v in pick(config()["max_download"]):
            print(f"{v['product']:7} {v['plays'] / 1e6:6.1f}М {v['followers']:>9} {v['url']} {v['desc'][:60]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
