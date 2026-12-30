#!/usr/bin/env python3
"""POST-2707 Inspoy «5 outfits for running into your ex in your 30s» — образы с Pinterest: живые зеркальные селфи в полный рост,
короткие популярные запросы, порядок — по сохранениям и лайкам. Отбор — глазами по листам.

  python harvest_2707.py   → output/_work/2707/pins_<слот>.json + downloads/2707/<слот>/*.jpg + листы output/_work/2707/sheet_<слот>_<n>.jpg
"""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import harvest_2552 as H  # noqa: E402
from core import harvester as hv  # noqa: E402

WORK = ROOT / "output" / "_work" / "2707"
DL = ROOT / "downloads" / "2707"
Q = {
    "s2": ["mirror selfie outfit", "casual chic outfit", "outfit mirror selfie jeans", "blazer and jeans outfit"],
    "s3": ["classy outfit mirror selfie", "night out outfit", "going out outfit", "chic outfits"],
    "s4": ["red dress mirror selfie", "dress mirror selfie", "satin dress outfit", "red dress outfit"],
    "s5": ["old money outfit", "elegant outfit mirror selfie", "midi dress outfit", "knit dress outfit"],
    "s6": ["black dress mirror selfie", "date night outfit", "black dress outfit", "little black dress"],
}
BAD = re.compile(r"\b\d+\+?\s+(outfit|look|idea|way|best|style)|how to|\btips\b|guide|amazon|shein|temu", re.I)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    import httpx
    h = hv.PinterestHarvester()
    h.warm_session(force=False)
    WORK.mkdir(parents=True, exist_ok=True)
    cl = httpx.Client(follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
    used: set[str] = set()
    for slot, qs in Q.items():
        seen: dict[str, dict] = {}
        for q in qs:
            rs = H.search(h, q, pages=5)
            print(slot, q, len(rs), flush=True)
            for r in rs:
                if "url" in r and r["pin_id"] not in used and not BAD.search(r["title"] or ""):
                    seen.setdefault(r["pin_id"], r)
        rows = sorted(seen.values(), key=lambda r: -(r["saves"] + r["likes"]))[:140]
        used |= {r["pin_id"] for r in rows}
        (WORK / f"pins_{slot}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        d = DL / slot
        d.mkdir(parents=True, exist_ok=True)

        def get(ir):
            i, r = ir
            f = d / f"{i:03d}_{r['pin_id']}.jpg"
            if not f.exists():
                b = H.fetch(cl, r["url"], r["url"].replace("/originals/", "/736x/"))
                if b:
                    f.write_bytes(b)
            return f if f.exists() else None
        with ThreadPoolExecutor(12) as ex:
            files = [f for f in ex.map(get, enumerate(rows)) if f]
        for k in range(0, len(files), 40):
            part = files[k:k + 40]
            H.sheet(part, WORK / f"sheet_{slot}_{k // 40 + 1}.jpg", [f.stem[:3] for f in part], w=240, cols=10)
        print(slot, "скачано", len(files), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
