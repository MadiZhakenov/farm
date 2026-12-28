#!/usr/bin/env python3
"""POST-2661 Bandle «guess it from the drums», вариант Faceless из ТЗ: «телефон с игрой на столе, рядом наушники, потом запись
экрана» — настоящие фото стола с телефоном и наушниками с Pinterest (популярные по сохранениям/лайкам; экран телефона потом
заменяем записью Bandle).
  python harvest_2661.py   → output/_work/2661/pins_desk.json + downloads/2661/desk/*.jpg + лист output/_work/2661/sheet_desk_*.jpg
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import harvest_2552 as H  # noqa: E402  (search / fetch / sheet)
from core import harvester as hv  # noqa: E402

WORK = ROOT / "output" / "_work" / "2661"
DL = ROOT / "downloads" / "2661" / "desk"
Q = ["phone and headphones on desk", "flat lay phone headphones", "headphones and phone aesthetic", "airpods max on desk",
     "desk flat lay headphones", "phone on desk top view", "headphones on desk aesthetic", "music desk setup headphones",
     "airpods max and iphone", "listening to music aesthetic desk"]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    import httpx
    h = hv.PinterestHarvester()
    h.warm_session(force=False)
    WORK.mkdir(parents=True, exist_ok=True)
    DL.mkdir(parents=True, exist_ok=True)
    seen: dict[str, dict] = {}
    for q in Q:
        rs = H.search(h, q, pages=3)
        print(q, len(rs), flush=True)
        for r in rs:
            if "url" in r:
                seen.setdefault(r["pin_id"], r)
    res = sorted(seen.values(), key=lambda r: -(r["saves"] + r["likes"]))[:200]
    (WORK / "pins_desk.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    cl = httpx.Client(follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})

    def get(ir):
        i, r = ir
        f = DL / f"{i:03d}_{r['pin_id']}.jpg"
        if not f.exists():
            b = H.fetch(cl, r["url"], r["url"].replace("/originals/", "/736x/"))
            if b:
                f.write_bytes(b)
        return f if f.exists() else None
    with ThreadPoolExecutor(12) as ex:
        files = [f for f in ex.map(get, enumerate(res)) if f]
    for k in range(0, len(files), 50):
        part = files[k:k + 50]
        H.sheet(part, WORK / f"sheet_desk_{k // 50 + 1}.jpg", [f.stem[:3] for f in part], w=200, cols=10)
    print("скачано", len(files), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
