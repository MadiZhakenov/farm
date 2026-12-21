#!/usr/bin/env python3
"""
1661 (20.11) — Drops «whimsical websites to train your ear» (реф = наш 1609/1582, дизайн 1389: фон + адресная строка +
iMac + белая карточка). ТЗ: «уникалим новый визуал, 100 тт, 100 ют».

Новый визуал = другая семья фонов при том же дизайне: карусели — на НЕБЕ (output/1391_pool/bg_sky, 29 фонов; у 1582
карусели были на воде), видео — на ВОДЕ (output/1389_pool/bg_water, 16; у 1582 видео были на небе). Фон — большая часть
кадра, поэтому слайды далеки от 1582; внутри партии приёмка как у build_drops_ear (ни один слайд не ближе 48 бит).

  python build_1661_drops.py car -n 100      → output/1661_drops_ear_TT_100/sort_<слайд>_<n>_1661.jpg
  python build_1661_drops.py video -n 100    → output/1661_drops_ear_YT_100/drops_ear_yt_NNN_1661.mp4
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_drops_ear as E  # noqa: E402

ID = "1661"
E.B.BG = ROOT / "output" / "1391_pool" / "bg_sky"
E.V.BG = ROOT / "output" / "1389_pool" / "bg_water"
E.WORK = ROOT / "output" / "_work" / "1661"


def main() -> int:
    mode = sys.argv[1]
    rest = sys.argv[2:]
    video = mode == "video"
    out = ROOT / "output" / f"{ID}_drops_ear_{'YT' if video else 'TT'}_100"
    if "--test" in rest:
        out = E.WORK / ("test_video" if video else "test_car")
    sys.argv = ["build_drops_ear.py", *(["--video"] if video else []), "--out", str(out), "--seed", "1661", *rest]
    code = E.main()
    for f in out.glob("*_1.jpg"):                         # имена с ID
        f.rename(f.with_name(f.name[:-6] + f"_{ID}.jpg"))
    for f in out.glob("*_1.mp4"):
        f.rename(f.with_name(f.name[:-6] + f"_{ID}.mp4"))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
