#!/usr/bin/env python3
"""POST-2560 переводчик · v5 (23.12): все кадры Flow заново (лицо F 1:1 → 1, 3, 9 держат одно лицо), без Пинтереста.

Кадры — output/_work/2560/v4/flow_dl17 + flow_dl18 (+ исправленный 10 с одним ключом). Сборка — как v2
(build_2560_v2: текст дословно из ТЗ, 2 стиля текста; 10 слайдов, как в ТЗ, без App Store), свои места текста
под новые кадры: мимо лица, ключа, экрана телефона.

  python build_2560_v5.py --prep        # кадры Flow → v4/final/<слайд>/ (лёгкая подгонка цвета к общему среднему)
  python build_2560_v5.py --test        # 2 карусели → output/_work/2560/test (вкладка «Тесты»)
  python build_2560_v5.py --batch 500   # → output/2560_translator_carousel_v2_500
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2560_v2 as V2  # noqa: E402

V4 = ROOT / "output" / "_work" / "2560" / "v4"
FINAL = V4 / "final"

SRC = {1: "flow_dl18/Man_holding_mug_in_apartment", 2: "flow_dl18/Suitcases_and_shoes_by_door",
       3: "flow_dl18/Man_talking_in_Paris_hallway", 4: "flow_dl17/Hand_dropping_key_on_counter",
       5: "flow_dl17/Woman_holding_phone_in_car", 6: "flow_dl17/Hand_resting_in_rideshare_car",
       7: "flow_dl17/Person_holding_translation_app", 8: "flow_dl17/Looking_out_airport_window",
       9: "flow_dl18/Man_walking_with_suitcase", 10: "flow_dl18/Hand_holding_key_on_plane_FIX"}

# место текста (доли высоты): лицо на 1/3 сверху → текст ниже лица; 5/7 — экран телефона ниже 0,27 → текст над ним
ZONE = {1: ("y", 0.39, 0.37), 2: ("top", 0.36), 3: ("y", 0.37, 0.40), 4: ("top", 0.45), 5: ("top", 0.21),
        6: ("top", 0.40), 7: ("top", 0.19), 8: ("top", 0.27), 9: ("bottom", 0.27), 10: ("top", 0.42)}


def prep() -> None:
    files = {s: sorted(V4.glob(p + "*.jpg")) for s, p in SRC.items()}
    assert all(files.values()), {s: len(f) for s, f in files.items()}
    small = [np.asarray(Image.open(f[0]).convert("RGB").resize((300, 400))) for f in files.values()]
    ref = np.mean(small, axis=0).astype(np.uint8)                 # общий вайб всех 10 кадров
    for s, fs in files.items():
        d = FINAL / str(s)
        d.mkdir(parents=True, exist_ok=True)
        for f in fs:
            a = np.asarray(Image.open(f).convert("RGB"))
            Image.fromarray(V2.grade(a, ref, 0.25)).save(d / (f.stem[-8:] + ".jpg"), quality=96)
        print(s, len(fs), flush=True)


if __name__ == "__main__":
    V2.FINAL, V2.ZONE, V2.LAST = FINAL, ZONE, 10      # 10 слайдов, как в ТЗ
    V2.OUT_NAME = "2560_translator_carousel_v2_{total}"  # v1 на NAS сдан — не трогаем, новая папка
    if "--prep" in sys.argv:
        prep()
        raise SystemExit(0)
    raise SystemExit(V2.main())
