#!/usr/bin/env python3
"""
POST-2450 Inspoy «December fits» — копия карусели 1390 (обложка + 8 слайдов 2×2 «одна вещь в двух кадрах» + плашка),
слайды 2–9 = 8 зимних вещей (юзер 18.12). Поиск Pinterest простыми популярными запросами (лайки/сохранения), отдельно
пины-карусели (несколько фото одной вещи от одного автора = готовая пара, как в формуле 1390).

  python harvest_2450.py --dry                  # только поиск: сколько пинов/каруселей, без скачивания картинок
  python harvest_2450.py                        # + картинки 736px → output/2450_pool/<слот>/ + manifest.json + листы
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

OUT = ROOT / "output" / "2450_pool"
WORK = ROOT / "output" / "_work" / "2450"
Q = {
    "puffer": ["puffer jacket outfit", "black puffer jacket outfit", "puffer jacket outfit winter night"],
    "fur_hat": ["fur hat outfit", "faux fur hat outfit winter", "trapper hat outfit"],
    "wool_coat": ["long wool coat outfit", "long coat outfit winter", "wool coat outfit night"],
    "moon_boots": ["moon boots outfit", "snow boots outfit", "moon boot outfit winter"],
    "cover": ["winter outfit night", "december outfit", "going out outfit winter", "night out winter outfit"],
    "fur_coat": ["faux fur coat outfit", "fur coat outfit night", "fur coat aesthetic"],
    "leather_jacket": ["leather jacket outfit", "vintage leather jacket outfit", "leather bomber jacket outfit"],
    "ugg": ["ugg ultra mini outfit", "ugg tasman outfit", "uggs outfit"],
    "leopard": ["leopard coat outfit", "leopard print outfit winter", "leopard outfit"],
    "scarf": ["chunky scarf outfit", "scarf outfit winter", "big scarf outfit"],
    "boots": ["knee high boots outfit", "tall boots outfit winter", "knee high boots night out"],
    "shearling": ["shearling jacket outfit", "aviator jacket outfit", "shearling coat outfit"],
    "burgundy": ["burgundy outfit", "burgundy winter outfit", "cherry red outfit"],
}


def stats(o: dict) -> tuple[int, int]:
    likes = sum(int(v) for v in (o.get("reaction_counts") or {}).values() if str(v).isdigit())
    agg = ((o.get("aggregated_pin_data") or {}).get("aggregated_stats") or {})
    return likes, int(agg.get("saves") or 0)


def multi(o: dict) -> list[str]:
    """Все фото пина-карусели / идея-пина (одна вещь, один автор)."""
    urls = []
    for s in ((o.get("carousel_data") or {}).get("carousel_slots") or []):
        im = (s.get("images") or {})
        u = (im.get("736x") or im.get("originals") or {}).get("url")
        if u:
            urls.append(u)
    for p in (((o.get("story_pin_data") or {}).get("pages")) or []):
        for b in p.get("blocks") or []:
            im = ((b.get("image") or {}).get("images") or {})
            u = (im.get("736x") or im.get("originals") or {}).get("url")
            if u:
                urls.append(u)
    return urls


def search(h, q: str, pages: int = 4) -> list[dict]:
    source = f"/search/pins/?q={hv.quote_plus(q)}"
    page_url = f"https://www.pinterest.com{source}"
    h._client.get(page_url, headers=hv.HTML_HEADERS)
    h._csrf = h._client.cookies.get("csrftoken") or h._csrf
    out, bm = [], None
    for _ in range(pages):
        opts = {"query": q, "scope": "pins", "page_size": 25, "bookmarks": [bm] if bm else []}
        r = h._client.post("https://www.pinterest.com/resource/BaseSearchResource/get/", headers=h._api_headers(page_url),
                           data={"source_url": source, "data": json.dumps({"options": opts, "context": {}})})
        if r.status_code != 200 or r.content[:1] != b"{":
            break
        js = r.json()
        raw: list[dict] = []
        hv._walk_collect_pins(js, raw)
        for o in raw:
            if o.get("type") != "pin" or o.get("is_promoted") or o.get("videos"):
                continue
            m = hv._pin_from_obj(o)
            if not m or m.is_ai is True:
                continue
            likes, saves = stats(o)
            out.append({"pin_id": m.pin_id, "q": q, "likes": likes, "saves": saves,
                        "url": m.image_url.replace("/236x/", "/736x/").replace("/474x/", "/736x/"),
                        "multi": multi(o), "title": (o.get("grid_title") or o.get("title") or "")[:70]})
        bm = (js.get("resource_response") or {}).get("bookmark")
        if not bm or bm == "-end-":
            break
        time.sleep(0.3)
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    dry = "--dry" in sys.argv
    slots = [a for a in sys.argv[1:] if not a.startswith("--")] or list(Q)
    h = hv.PinterestHarvester()
    h.warm_session(force=False)
    WORK.mkdir(parents=True, exist_ok=True)
    tot_imgs = 0
    for slot in slots:
        seen: dict[str, dict] = {}
        for q in Q[slot]:
            for r in search(h, q):
                if r["pin_id"] in seen:
                    continue
                seen[r["pin_id"]] = r
        rows = sorted(seen.values(), key=lambda r: -(r["saves"] + r["likes"]))
        (WORK / f"pins_{slot}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        n_multi = sum(1 for r in rows if len(r["multi"]) >= 2)
        imgs = len(rows) + sum(len(r["multi"]) for r in rows)
        tot_imgs += imgs
        print(f"{slot}: пинов {len(rows)}, каруселей {n_multi}, картинок всего {imgs}, "
              f"медиана сохранений {sorted(r['saves'] for r in rows)[len(rows) // 2] if rows else 0}", flush=True)
    print("ИТОГО картинок:", tot_imgs, flush=True)
    return 0


ITEM = {"puffer": "a puffer jacket", "fur_hat": "a fluffy faux fur hat", "wool_coat": "a long wool coat", "moon_boots": "moon boots snow boots", "cover": "a winter going-out outfit", "fur_coat": "a faux fur coat", "leather_jacket": "a leather jacket",
        "ugg": "UGG boots", "leopard": "a leopard print coat or skirt", "scarf": "a big chunky scarf",
        "boots": "knee high boots", "shearling": "a shearling aviator jacket", "burgundy": "a burgundy outfit"}


def download(slot: str, emb, top: int = 120) -> None:
    import httpx
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    import harvest_carousel_pool as HP
    import harvest_1390_pins as HPins
    rows = json.loads((WORK / f"pins_{slot}.json").read_text(encoding="utf-8"))
    rows = sorted(rows, key=lambda r: -r["likes"])[:top]
    jobs = []
    for r in rows:
        jobs.append((r, r["url"], 0))
        for k, u in enumerate(r["multi"][:4], 1):
            jobs.append((r, u, k))
    cli = httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.pinterest.com/"})

    def get(j):
        try:
            x = cli.get(j[1])
            return ImageOps.exif_transpose(Image.open(io.BytesIO(x.content))).convert("RGB") if x.status_code == 200 else None
        except Exception:
            return None
    with ThreadPoolExecutor(12) as ex:
        ims = list(ex.map(get, jobs))
    keep, fps, why = [], [], {"none": 0, "wide": 0, "collage": 0, "catalog": 0, "dup": 0}
    for j, im in zip(jobs, ims):
        if im is None:
            why["none"] += 1; continue
        if im.height / im.width < 1.15:
            why["wide"] += 1; continue
        if HPins.is_collage(im):
            why["collage"] += 1; continue
        if HPins.is_catalog(im):
            why["catalog"] += 1; continue
        fp = HP.dhash(im)
        if any(bin(fp ^ f).count("1") <= 8 for f in fps):
            why["dup"] += 1; continue
        fps.append(fp)
        keep.append((j, im))
    item = ITEM[slot]
    kinds = [f"a photo of a woman wearing {item}, outfit photo", f"a close up detail photo of {item}",
             f"{item} alone, laid flat or hanging", "a man, menswear", "something unrelated: a room, food, text, a drawing"]
    T = emb.embed_texts(kinds)
    E = emb.embed_images([im for _, im in keep])
    kind = (E @ T.T).argmax(1)
    d = OUT / slot
    d.mkdir(parents=True, exist_ok=True)
    man = []
    for n, ((r, u, k), im) in enumerate(keep, 1):
        name = f"{n:03d}_{r['pin_id'][:20]}{'_m%d' % k if k else ''}.jpg"
        im.save(d / name, quality=92)
        man.append({"file": name, "pin_id": r["pin_id"], "likes": r["likes"], "q": r["q"], "url": u, "multi_idx": k,
                    "kind": ["worn", "detail", "alone", "man", "other"][int(kind[n - 1])], "px": list(im.size)})
    np.save(d / "_emb.npy", E.astype(np.float16))
    (d / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    font = ImageFont.truetype("arial.ttf", 18)
    tw, th, cols, per = 220, 330, 8, 32
    for k0 in range(0, len(man), per):
        part = man[k0:k0 + per]
        s = Image.new("RGB", (cols * tw, ((len(part) + cols - 1) // cols) * (th + 24)), (25, 25, 25))
        dr = ImageDraw.Draw(s)
        for jj, r in enumerate(part):
            x, y = (jj % cols) * tw, (jj // cols) * (th + 24)
            s.paste(ImageOps.fit(Image.open(d / r["file"]), (tw - 4, th)), (x, y + 24))
            dr.text((x + 3, y + 2), f"{r['file'][:3]} L{r['likes']} {r['kind'][:5]}{' M' if r['multi_idx'] else ''}", fill=(255, 230, 80), font=font)
        s.save(d / f"_sheet_{k0 // per + 1:02d}.jpg", quality=82)
    print(f"{slot}: {len(jobs)} картинок → оставлено {len(man)}; отсев {why}", flush=True)


def main_dl() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    from core.taste_embedder import get_embedder
    emb = get_embedder()
    emb.ensure()
    for slot in [a for a in sys.argv[2:] if not a.startswith("--")] or list(Q):
        download(slot, emb)
    return 0


if __name__ == "__main__":
    raise SystemExit(main_dl() if sys.argv[1:2] == ["dl"] else main())
