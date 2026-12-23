#!/usr/bin/env python3
"""POST-2560 v2 — основы для Flow: ЖИВЫЕ простые фото с айфона, а не «aesthetic» (юзер 23.12: «слишком стоковые фотки —
найди прям реальные фотки айфон снятые живые крч простые»).

Запросы — как люди подписывают свои фото: photo dump / pics / pov / my boyfriend, без «aesthetic». Отсев: листиклы, ИИ,
студийные/стоковые подписи. → downloads/2560/v2/<слот>/ + output/_work/2560/v2/real_<слот>.jpg (нумерованные листы)
"""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import harvest_2560 as H1  # noqa: E402
from core import harvester as hv  # noqa: E402

WORK = ROOT / "output" / "_work" / "2560" / "v2"
DL = ROOT / "downloads" / "2560" / "v2"

Q = {
    "s1": ["boyfriend pics", "my boyfriend photo dump", "couple photo dump", "boyfriend pov", "couple candid pics"],
    "s2": ["suitcase by the door", "packed suitcase photo dump", "luggage by the door", "packing pov"],
    "s3": ["paris photo dump", "boyfriend photo dump paris", "paris apartment window photo dump", "paris trip photo dump"],
    "s4": ["keys on counter", "house keys pic", "keys on kitchen counter", "spare key"],
    "s5": ["uber ride photo dump", "texting in the car", "in the uber", "back seat pov"],
    "s6": ["uber ride pov", "car ride photo dump", "back seat car window", "phone on lap car"],
    "s7": ["airport photo dump", "at the gate pov", "airport gate photo dump", "waiting at the airport pov"],
    "s8": ["airport window plane photo dump", "watching planes airport", "airport window pov", "solo travel airport photo dump"],
    "s9": ["boyfriend at the airport", "airport boyfriend pics", "boyfriend airport photo dump", "airport couple photo dump"],
    "s10": ["holding hands on the plane", "plane photo dump", "airplane seat pov", "on the plane with boyfriend"],
}
BAD = re.compile(r"^\s*\d+\s|outfit ideas|how to|best .* for|ideas|stock|wallpaper|aesthetic wallpaper|ai |midjourney|"
                 r"render|preset|lightroom|template|quote", re.I)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    import httpx
    h = hv.PinterestHarvester()
    h.warm_session(force=False)
    WORK.mkdir(parents=True, exist_ok=True)
    cl = httpx.Client(headers={"User-Agent": hv.HTML_HEADERS.get("User-Agent", "Mozilla/5.0")}, follow_redirects=True)

    def slot_job(item):
        slot, qs = item
        seen: dict[str, dict] = {}
        for q in qs:
            try:
                for r in H1.search(h, q, pages=3):
                    if "url" in r and not BAD.search(r.get("title") or ""):
                        seen.setdefault(r["pin_id"], r)
            except Exception as e:  # noqa: BLE001
                print(slot, q, "ошибка", e, flush=True)
        rows = sorted(seen.values(), key=lambda r: -(r["saves"] + r["likes"]))[:64]
        (WORK / f"pins_{slot}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        d = DL / slot
        d.mkdir(parents=True, exist_ok=True)
        files = []
        for i, r in enumerate(rows):
            f = d / f"{i:03d}_{r['pin_id']}.jpg"
            if not f.exists():
                b = H1.fetch(cl, r["url"], r["url"].replace("/originals/", "/736x/"))
                if not b:
                    continue
                f.write_bytes(b)
            files.append((i, f))
        make_sheet(files, WORK / f"real_{slot}.jpg")
        print(f"{slot}: {len(files)} фото", flush=True)

    with ThreadPoolExecutor(5) as ex:
        list(ex.map(slot_job, Q.items()))
    return 0


def make_sheet(files, out: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    f = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 22)
    cols, tw, th = 8, 180, 240
    rows = (len(files) + cols - 1) // cols
    sh = Image.new("RGB", (cols * tw, max(1, rows) * th), "black")
    d = ImageDraw.Draw(sh)
    for k, (i, p) in enumerate(files):
        try:
            im = ImageOps.fit(Image.open(p).convert("RGB"), (tw - 4, th - 4))
        except Exception:  # noqa: BLE001
            continue
        x, y = (k % cols) * tw, (k // cols) * th
        sh.paste(im, (x + 2, y + 2))
        d.rectangle([x + 2, y + 2, x + 40, y + 28], fill="black")
        d.text((x + 5, y + 3), str(i), font=f, fill="yellow")
    sh.save(out, quality=80)


if __name__ == "__main__":
    raise SystemExit(main())
