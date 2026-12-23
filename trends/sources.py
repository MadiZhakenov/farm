"""Откуда берём тренды — всё открытое, без входа в аккаунты TikTok.

1. TikTok Creative Center (теперь «TikTok One Creative Suite», ads.tiktok.com/creative/creativeCenter/trends):
   - хештеги: POST /CreativeOne/KnowledgeAPI/GetHashtagList — без входа отдаёт топ-3 на срез
     (страна × период 7/30/90 дней × отрасль), с числом постов, просмотров и кривой популярности;
   - топ-видео: GET ads.us.tiktok.com/CreativeOne/Report/CreativeCenterGetTopContentsList — без входа топ-4 на срез
     (период день/неделя/месяц × метрика × тема × «только органика»), только США; есть прямая ссылка на ролик.
   Раздел песен TikTok из Creative Center убрал, раздел авторов — «скоро».
2. Открытая страница ролика на tiktok.com: звук (название, автор, оригинальный ли), лайки/шеры, длина, метка рекламы.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests

from .common import UA, num

CC = "https://ads.tiktok.com/CreativeOne/KnowledgeAPI/GetHashtagList"
TOP = "https://ads.us.tiktok.com/CreativeOne/Report"
PERIOD_DIM = {1: "день", 3: "неделя", 2: "месяц"}          # periodDimension → слово
METRICS = {1: "просмотры", 2: "вовлечённость", 3: "досмотр 6 с"}


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"user-agent": UA, "accept": "application/json, text/plain, */*", "accept-language": "en-US,en;q=0.9"})
    ad = requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=16)
    s.mount("https://", ad)
    return s


def _json(s: requests.Session, method: str, url: str, tries: int = 3, **kw) -> dict:
    err = ""
    for i in range(tries):
        try:
            r = s.request(method, url, timeout=25, **kw)
            if r.status_code == 200:
                j = r.json()
                code = (j.get("BaseResp") or {}).get("StatusCode")
                if code in (0, None):
                    return j
                err = f"код {code} {(j.get('BaseResp') or {}).get('StatusMessage')}"
            else:
                err = f"HTTP {r.status_code}"
        except (requests.RequestException, ValueError) as e:
            err = type(e).__name__
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(err or "нет ответа")


def growth(curve: list[float]) -> float:
    """Рост по кривой популярности (0…100): среднее последней трети минус среднее первой. −100…+100.
    Последняя точка у TikTok часто неполный день (0) — её не берём, если она ниже половины предыдущей."""
    c = [float(x) for x in curve if x is not None]
    if len(c) >= 4 and c[-1] < c[-2] * 0.5:
        c = c[:-1]
    if len(c) < 3:
        return 0.0
    k = max(1, len(c) // 3)
    return round(sum(c[-k:]) / k - sum(c[:k]) / k, 1)


def hashtags(s: requests.Session, country: str, period: int, industry: str = "") -> list[dict]:
    body = {"timeRange": period, "countryCode": country, "page": 1, "limit": 20}
    if industry:
        body["industryID"] = industry
    j = _json(s, "POST", CC, json=body, headers={"content-type": "application/json", "agw-js-conv": "str",
                                                 "referer": "https://ads.tiktok.com/creative/creativeCenter/trends/hashtag"})
    out = []
    for i, it in enumerate(j.get("items") or [], 1):
        curve = [round(float(p.get("value") or 0), 1) for p in it.get("popularityCurve") or []]
        out.append(dict(
            country=country, period=period, industry=industry, rank=num(it.get("rankIndex")) or i,
            hashtag_id=str(it.get("hashtagID") or ""), name=str(it.get("hashtagName") or "").strip(),
            posts=num(it.get("publishCnt")), views=num(it.get("vv")), curve=curve, growth=growth(curve),
            industries=[str(x) for x in it.get("industryIDs") or []],
            creators=[dict(handle=str(c.get("handleName") or ""), nick=str(c.get("nickname") or ""),
                           followers=num(c.get("followedCnt")), country=str(c.get("countryCode") or ""))
                      for c in it.get("topCreators") or [] if c.get("handleName")]))
    return [h for h in out if h["name"]]


def overview(s: requests.Session) -> dict:
    j = _json(s, "GET", f"{TOP}/GetTopContentsOverview")
    return {1: num(j.get("lastDailyEndTimestamp")), 3: num(j.get("lastWeeklyEndTimestamp")),
            2: num(j.get("lastMonthlyEndTimestamp"))}


def top_videos(s: requests.Session, dim: int, end_ts: int, metric: int, label: str, organic: bool) -> list[dict]:
    q = dict(contentLabelIDs=label, countryCode="US", limit=20, orderByMetric=metric,
             organicOnly="true" if organic else "false", page=1, periodDimension=dim, periodEndTimestamp=end_ts)
    j = _json(s, "GET", f"{TOP}/CreativeCenterGetTopContentsList", params=q,
              headers={"referer": "https://ads.tiktok.com/creative/creativeCenter/trends/video"})
    out = []
    for i, e in enumerate(j.get("entityInfos") or [], 1):
        info, au, m = e.get("itemInfo") or {}, e.get("itemAuthorInfo") or {}, e.get("itemMetrics") or {}
        iid = str(info.get("itemID") or "")
        if not iid:
            continue
        cover = next((c.get("imageUrl") for c in info.get("coverURLList") or [] if c.get("format") == "jpeg"), None) \
            or info.get("coverURL") or ""
        out.append(dict(
            country="US", period=dim, metric=metric, label=label, organic=int(organic), rank=i, item_id=iid,
            author=str(au.get("handlerName") or ""), nick=str(au.get("nickName") or ""),
            followers=num((e.get("itemAuthorMetrics") or {}).get("followers")),
            title=str(info.get("title") or ""), views=num(m.get("videoViews")), views_life=num(m.get("videoViewsLifeTime")),
            organic_views=num(m.get("organicVideoViews")), er=float(m.get("engagementRate") or 0),
            vtr6=float(m.get("sixSecondsVTR") or 0), created=num(info.get("createTime")),
            content_type=num(info.get("contentType")), cover=cover, video_url=str(info.get("videoURL") or "")))
    return out


_UNI = re.compile(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">(.*?)</script>', re.S)


def video_page(s: requests.Session, handle: str, item_id: str) -> dict | None:
    """Открытая страница ролика: звук, лайки/шеры, длина, метки. None — страница не отдала данные."""
    try:
        r = s.get(f"https://www.tiktok.com/@{handle or 'x'}/video/{item_id}", timeout=30,
                  headers={"accept": "text/html,application/xhtml+xml"})
        m = _UNI.search(r.text) if r.status_code == 200 else None
        if not m:
            return None
        it = (((json.loads(m.group(1)).get("__DEFAULT_SCOPE__") or {}).get("webapp.video-detail") or {})
              .get("itemInfo") or {}).get("itemStruct") or {}
    except (requests.RequestException, ValueError):
        return None
    if not it.get("id"):
        return None
    mu, st, vi = it.get("music") or {}, it.get("statsV2") or it.get("stats") or {}, it.get("video") or {}
    return dict(
        item_id=str(it["id"]), duration=num(vi.get("duration")), music_id=str(mu.get("id") or ""),
        music_title=str(mu.get("title") or ""), music_author=str(mu.get("authorName") or ""),
        music_original=int(bool(mu.get("original"))), plays=num(st.get("playCount")), likes=num(st.get("diggCount")),
        shares=num(st.get("shareCount")), comments=num(st.get("commentCount")), saves=num(st.get("collectCount")),
        is_ad=int(bool(it.get("isAd"))), is_ai=int(bool(it.get("IsAigc"))),
        hashtags=[str(c.get("title") or "") for c in it.get("challenges") or [] if c.get("title")],
        desc=str(it.get("desc") or ""), lang=str(it.get("textLanguage") or ""),
        photo=int(bool(it.get("imagePost"))), play_url=str(vi.get("playAddr") or ""))


def download(s: requests.Session, url: str, dst: Path, max_mb: float, kinds: tuple[str, ...]) -> bool:
    """Файл в свою папку чужих роликов: по типу ответа и потолку размера. Пишем .part → переименование."""
    if not url.startswith("https://"):
        return False
    tmp = dst.with_suffix(dst.suffix + ".part")
    try:
        with s.get(url, stream=True, timeout=60, headers={"referer": "https://ads.tiktok.com/"}) as r:
            if r.status_code != 200 or not (r.headers.get("content-type") or "").startswith(kinds):
                return False
            size, cap = 0, int(max_mb * 1024 * 1024)
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 18):
                    size += len(chunk)
                    if size > cap:
                        raise ValueError("слишком большой")
                    f.write(chunk)
        if size < 2000:
            raise ValueError("пустой")
        tmp.replace(dst)
        return True
    except (requests.RequestException, OSError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
