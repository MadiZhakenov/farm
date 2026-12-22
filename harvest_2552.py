#!/usr/bin/env python3
"""POST-2552 Inspoy тренд «звезда в Inspoy» — материалы с Pinterest (простые популярные запросы, по сохранениям/лайкам):
  hbc   — фото Хелены Бонэм Картер (уличный стиль, образы) → начало ролика, кадры по 0,6 с;
  vid   — видео-пины с ней (интервью, красная дорожка) → начало формата B;
  looks — образы в её духе (кружево, ботинки, whimsigoth / victorian) → «что предложил Inspoy».

  python harvest_2552.py                → output/_work/2552/pins_<слот>.json + картинки downloads/2552/<слот>/ + листы
"""
from __future__ import annotations

import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import harvester as hv  # noqa: E402

WORK = ROOT / "output" / "_work" / "2552"
DL = ROOT / "downloads" / "2552"
Q = {
    "hbc": ["helena bonham carter", "helena bonham carter street style", "helena bonham carter outfit",
            "helena bonham carter style", "helena bonham carter fashion", "helena bonham carter paparazzi"],
    "looks": ["whimsigoth outfit", "victorian goth outfit", "lace outfit", "goth outfit", "witchy outfit",
              "lace boots outfit", "eccentric outfit", "romantic goth outfit"],
}


def stats(o: dict) -> tuple[int, int]:
    likes = sum(int(v) for v in (o.get("reaction_counts") or {}).values() if str(v).isdigit())
    agg = ((o.get("aggregated_pin_data") or {}).get("aggregated_stats") or {})
    return likes, int(agg.get("saves") or 0)


def vid_url(o: dict) -> tuple[str, int, int, float] | None:
    vl = ((o.get("videos") or {}).get("video_list") or {})
    best = None
    for k, v in vl.items():
        u = (v or {}).get("url") or ""
        if not u.endswith(".mp4") or "hevc" in k.lower() or "H265" in k:
            continue
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        if best is None or abs(max(w, h) - 1280) < abs(max(best[1], best[2]) - 1280):
            best = (u, w, h, float(v.get("duration") or 0) / 1000)
    return best


def search(h, q: str, pages: int = 4, videos: bool = False) -> list[dict]:
    source = f"/search/{'videos' if videos else 'pins'}/?q={hv.quote_plus(q)}"
    page_url = f"https://www.pinterest.com{source}"
    h._client.get(page_url, headers=hv.HTML_HEADERS)
    h._csrf = h._client.cookies.get("csrftoken") or h._csrf
    out, bm = [], None
    for _ in range(pages):
        opts = {"query": q, "scope": "videos" if videos else "pins", "page_size": 25, "bookmarks": [bm] if bm else []}
        r = h._client.post("https://www.pinterest.com/resource/BaseSearchResource/get/", headers=h._api_headers(page_url),
                           data={"source_url": source, "data": json.dumps({"options": opts, "context": {}})})
        if r.status_code != 200 or r.content[:1] != b"{":
            break
        js = r.json()
        raw: list[dict] = []
        hv._walk_collect_pins(js, raw)
        for o in raw:
            if o.get("type") != "pin" or o.get("is_promoted"):
                continue
            likes, saves = stats(o)
            title = (o.get("grid_title") or o.get("title") or "")[:80]
            if o.get("videos"):
                v = vid_url(o)
                if v:
                    out.append({"pin_id": str(o.get("id")), "q": q, "likes": likes, "saves": saves, "video": v[0],
                                "w": v[1], "h": v[2], "dur": v[3], "title": title})
                continue
            if videos:
                continue
            m = hv._pin_from_obj(o)
            if not m or m.is_ai is True:
                continue
            out.append({"pin_id": m.pin_id, "q": q, "likes": likes, "saves": saves,
                        "url": m.image_url.replace("/236x/", "/originals/").replace("/474x/", "/originals/").replace("/736x/", "/originals/"),
                        "title": title})
        bm = (js.get("resource_response") or {}).get("bookmark")
        if not bm or bm == "-end-":
            break
        time.sleep(0.3)
    return out


def fetch(client, url: str, alt: str | None = None) -> bytes | None:
    for u in [url] + ([alt] if alt else []):
        try:
            r = client.get(u, timeout=60)
            if r.status_code == 200 and len(r.content) > 5000:
                return r.content
        except Exception:
            pass
    return None


def sheet(files: list[Path], out: Path, labels: list[str], w: int = 200, cols: int = 10) -> None:
    from PIL import Image, ImageDraw
    rows = (len(files) + cols - 1) // cols
    S = Image.new("RGB", (cols * w, rows * int(w * 1.5)), "white")
    d = ImageDraw.Draw(S)
    for i, f in enumerate(files):
        try:
            im = Image.open(f).convert("RGB")
        except Exception:
            continue
        im.thumbnail((w, int(w * 1.5)))
        x, y = (i % cols) * w, (i // cols) * int(w * 1.5)
        S.paste(im, (x, y))
        d.rectangle((x, y, x + 64, y + 16), fill="black")
        d.text((x + 2, y + 2), labels[i], fill="white")
    S.save(out, quality=85)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    import httpx
    h = hv.PinterestHarvester()
    h.warm_session(force=False)
    WORK.mkdir(parents=True, exist_ok=True)
    # ---- поиск
    res: dict[str, list[dict]] = {}
    for slot, qs in Q.items():
        seen: dict[str, dict] = {}
        for q in qs:
            for r in search(h, q):
                seen.setdefault(r["pin_id"], r)
        res[slot] = sorted(seen.values(), key=lambda r: -(r["saves"] + r["likes"]))
    vids: dict[str, dict] = {}
    for q in ["helena bonham carter", "helena bonham carter interview", "helena bonham carter red carpet", "helena bonham carter edit"]:
        for r in search(h, q, pages=3, videos=True) + [x for x in res["hbc"] if "video" in x]:
            if "video" in r:
                vids.setdefault(r["pin_id"], r)
    res["vid"] = sorted(vids.values(), key=lambda r: -(r["saves"] + r["likes"]))
    res["hbc"] = [r for r in res["hbc"] if "url" in r]
    res["looks"] = [r for r in res["looks"] if "url" in r]
    for slot, rows in res.items():
        (WORK / f"pins_{slot}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{slot}: {len(rows)} пинов, медиана сохранений {sorted(r['saves'] for r in rows)[len(rows) // 2] if rows else 0}", flush=True)
    # ---- скачивание: фото (originals → 736x), видео mp4
    cl = httpx.Client(headers={"User-Agent": hv.HTML_HEADERS.get("User-Agent", "Mozilla/5.0")}, follow_redirects=True)
    for slot, top in (("hbc", 160), ("looks", 200), ("vid", 60)):
        d = DL / slot
        d.mkdir(parents=True, exist_ok=True)
        rows = res[slot][:top]

        def job(ir):
            i, r = ir
            ext = "mp4" if slot == "vid" else "jpg"
            f = d / f"{i:03d}_{r['pin_id']}.{ext}"
            if f.exists():
                return f
            b = fetch(cl, r["video"]) if slot == "vid" else fetch(cl, r["url"], r["url"].replace("/originals/", "/736x/"))
            if not b:
                return None
            f.write_bytes(b)
            return f

        with ThreadPoolExecutor(16) as ex:
            got = list(ex.map(job, enumerate(rows)))
        ok = [(i, f) for i, f in enumerate(got) if f]
        print(f"{slot}: скачано {len(ok)} из {len(rows)}", flush=True)
        if slot != "vid":
            sheet([f for _, f in ok], WORK / f"sheet_{slot}.jpg", [f"{i}·{rows[i]['saves']}" for i, _ in ok])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
