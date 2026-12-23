#!/usr/bin/env python3
"""
POST-2559 Live Translator — «эксперт по соло-путешествиям делится приложениями». Фоны слайдов с Pinterest:
популярные пины по коротким запросам, только вертикальные живые фото (без коллажей/каталога/ИИ/листиклов).

  python harvest_2559.py                 # поиск → output/_work/2559/pins_<слот>.json
  python harvest_2559.py dl [слоты]      # картинки 736px → output/2559_pool/<слот>/ + manifest.json + листы
"""
from __future__ import annotations

import io
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import harvester as hv  # noqa: E402
from harvest_2450 import search  # noqa: E402

OUT = ROOT / "output" / "2559_pool"
WORK = ROOT / "output" / "_work" / "2559"
Q = {
    "girl": ["solo travel aesthetic", "solo female travel", "travel girl aesthetic", "airport outfit aesthetic"],
    "airport": ["airport aesthetic", "airplane window aesthetic", "airport night aesthetic"],
    "train": ["train window aesthetic", "train travel aesthetic", "japan train aesthetic"],
    "food": ["cafe aesthetic", "street food aesthetic", "japanese food aesthetic", "paris cafe aesthetic"],
    "city": ["tokyo night aesthetic", "paris street aesthetic", "italy aesthetic", "seoul aesthetic"],
    "hotel": ["hotel room aesthetic", "hotel view aesthetic", "hotel balcony view"],
    "phone": ["phone in hand aesthetic travel", "holding phone street aesthetic", "taking photo with phone aesthetic"],
}
LISTICLE = re.compile(r"^\s*\d+\s|outfit ideas|how to|best .* for|tips|guide|itinerary|things to do|\bwallpaper\b", re.I)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    slots = [a for a in sys.argv[1:] if not a.startswith("--")] or list(Q)
    h = hv.PinterestHarvester()
    h.warm_session(force=False)
    WORK.mkdir(parents=True, exist_ok=True)

    def one(slot):
        seen: dict[str, dict] = {}
        for q in Q[slot]:
            for r in search(h, q, pages=5):
                if r["pin_id"] in seen or LISTICLE.search(r["title"] or ""):
                    continue
                seen[r["pin_id"]] = r
        rows = sorted(seen.values(), key=lambda r: -(r["saves"] + r["likes"]))
        (WORK / f"pins_{slot}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{slot}: пинов {len(rows)}", flush=True)
    for s in slots:
        one(s)
    return 0


KINDS = ["a travel photo of a place, street, landscape or interior with no people",
         "a woman seen from behind or from the side, face not visible, travel photo",
         "a woman's face clearly visible, portrait or selfie",
         "food or drinks on a table, cafe",
         "a hand holding a phone",
         "text, a poster, a collage, a screenshot, a drawing or a graphic design",
         "a man"]
KN = ["scene", "back", "face", "food", "phone", "junk", "man"]


def download(slot: str, emb, top: int = 160) -> None:
    import httpx
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    import harvest_carousel_pool as HP
    import harvest_1390_pins as HPins
    rows = json.loads((WORK / f"pins_{slot}.json").read_text(encoding="utf-8"))
    rows = sorted(rows, key=lambda r: -(r["likes"] + r["saves"]))[:top]
    jobs = [(r, r["url"], 0) for r in rows]
    cli = httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.pinterest.com/"})

    def get(j):
        try:
            x = cli.get(j[1])
            return ImageOps.exif_transpose(Image.open(io.BytesIO(x.content))).convert("RGB") if x.status_code == 200 else None
        except Exception:
            return None
    with ThreadPoolExecutor(12) as ex:
        ims = list(ex.map(get, jobs))
    keep, fps, why = [], [], {"none": 0, "wide": 0, "small": 0, "collage": 0, "dup": 0}
    for j, im in zip(jobs, ims):
        if im is None:
            why["none"] += 1; continue
        if im.height / im.width < 1.2:
            why["wide"] += 1; continue
        if im.width < 560:
            why["small"] += 1; continue
        if HPins.is_collage(im):
            why["collage"] += 1; continue
        fp = HP.dhash(im)
        if any(bin(fp ^ f).count("1") <= 8 for f in fps):
            why["dup"] += 1; continue
        fps.append(fp)
        keep.append((j, im))
    T = emb.embed_texts(KINDS)
    E = emb.embed_images([im for _, im in keep])
    kind = (E @ T.T).argmax(1)
    d = OUT / slot
    d.mkdir(parents=True, exist_ok=True)
    man = []
    for n, ((r, u, k), im) in enumerate(keep, 1):
        name = f"{n:03d}_{r['pin_id'][:20]}.jpg"
        im.save(d / name, quality=94)
        man.append({"file": name, "pin_id": r["pin_id"], "likes": r["likes"], "saves": r["saves"], "q": r["q"],
                    "title": r["title"], "kind": KN[int(kind[n - 1])], "px": list(im.size)})
    (d / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    font = ImageFont.truetype("arial.ttf", 18)
    tw, th, cols, per = 220, 330, 8, 40
    for k0 in range(0, len(man), per):
        part = man[k0:k0 + per]
        s = Image.new("RGB", (cols * tw, ((len(part) + cols - 1) // cols) * (th + 24)), (25, 25, 25))
        dr = ImageDraw.Draw(s)
        for jj, r in enumerate(part):
            x, y = (jj % cols) * tw, (jj // cols) * (th + 24)
            s.paste(ImageOps.fit(Image.open(d / r["file"]), (tw - 4, th)), (x, y + 24))
            dr.text((x + 3, y + 2), f"{r['file'][:3]} {r['kind'][:5]} L{r['likes']}", fill=(255, 230, 80), font=font)
        s.save(d / f"_sheet_{k0 // per + 1:02d}.jpg", quality=80)
    print(f"{slot}: {len(jobs)} → оставлено {len(man)}; отсев {why}", flush=True)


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
