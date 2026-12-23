#!/usr/bin/env python3
"""POST-2584 переводчик — тест: ОДНА карусель «от лица эксперта» (девушка, которая путешествует одна, делится приложениями;
переводчик — одно из них, остальные не конкурируют, а дополняют историю).

Кадры — Flow-серия Токио (героиня Ava, лицо одобрено юзером 23.12, в сдачу 2559 не входила: там Корея/Lily),
сборка — рендер 2559 v2 (иконки настоящих приложений, слайд переводчика — настоящая страница App Store).
Заголовок — дословно из примеров ТЗ. По рефу 2 (tanyas_travels) у каждого приложения оценка «10/10».

  python build_2584_test.py [layout]   → output/_work/2584/test/sort_<слайд>_1_2584.jpg + info.json
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2559_v2 as V2  # noqa: E402

V1 = V2.V1
T1 = ROOT / "output" / "_work" / "2559" / "v2" / "frames" / "T1"
TEST = ROOT / "output" / "_work" / "2584" / "test"


def car(layout: str) -> dict:
    f = lambda sc, n: str(T1 / sc / n)  # noqa: E731
    slides = [
        {"kind": "cover", "photo": f("P3", "345ea5d2.jpg"), "cy": 0.42,
         "lines": ["apps i actually use", "as a girl who travels solo"], "sub": "tokyo edition, zero japanese 🇯🇵"},
        {"kind": "app", "app": "airalo", "photo": f("P2", "c1fd5d24.jpg"), "cy": 0.5, "label": "airalo 10/10",
         "lines": ["esim set up at home,", "data the second the plane lands"]},
        {"kind": "tr", "photo": f("P4", "811cfc10.jpg"), "cy": 0.5, "label": "translator 1000/10",
         "lines": ["point the camera at a japanese menu", "and it's in english right on the screen"],
         "theme": "light", "crop": 1460},
        {"kind": "app", "app": "japan_transit", "photo": f("P5", "b7efdd26.jpg"), "cy": 0.5, "label": "navitime 9/10",
         "lines": ["tells me the line, the platform", "and which car stops by the exit"]},
        {"kind": "app", "app": "google_maps", "photo": f("P7", "247aee29.jpg"), "cy": 0.5, "label": "google maps 10/10",
         "lines": ["download the whole city offline", "before you fly. no signal, still works"]},
        {"kind": "close", "photo": f("P6", "f7e6b0c2.jpg"), "cy": 0.5, "lines": ["which one would you add? 👇"]},
    ]
    return {"i": 1, "trip": "T1", "slides": slides, "seed": 25840, "shared": 0, "layout": layout, "style": "outline",
            "icon_px": 144, "top_jit": 0}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    lay = sys.argv[1] if len(sys.argv) > 1 else "bottom"
    V1.APPS, V1.GROUP = V2.APPS, V2.GROUP
    V1._render_v1 = V1.render
    V1.render = V2.render
    V1.slides_obj = lambda fmt: V2.slides_for(fmt, "outline")
    tmp = TEST / "_build"
    V2.build_cars([car(lay)], tmp, threads=1)
    for k in range(1, 7):
        os.replace(tmp / f"sort_{k}_1_1.jpg", TEST / f"sort_{k}_1_2584.jpg")
    tmp.rmdir()
    (TEST / "info.json").write_text(json.dumps({
        "title": "POST-2584 переводчик · тест · карусель от лица эксперта (Токио, 6 слайдов)",
        "note": "Героиня путешествует одна и делится приложениями: Airalo, переводчик (настоящая страница App Store), "
                "Navitime, Google Maps. Остальные приложения не конкурируют с переводчиком. Заголовок дословно из ТЗ. "
                "Как в рефе, у каждого приложения оценка «10/10». Фото — наша Flow-серия Токио (в 2559 не использовалась).",
        "chat": "POST-2584 переводчик"}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("готово:", sorted(p.name for p in TEST.glob("*.jpg")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
