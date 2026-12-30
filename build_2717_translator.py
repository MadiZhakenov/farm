#!/usr/bin/env python3
"""POST-2717 «переводчик дубль» (30.12). ТЗ: «1 вариант карусели с экспертом дублируем · 500 каруселей · 300 видео · 20 видео».
Формат 2665 как есть (2559 v2: Корея, Лили, эксперт перечисляет приложения, переводчик от QAS DOO с красным овалом), свой сид.
300 видео = YT, 20 = IG (как в 2665 и 2704). Рендер torch — не больше SLOTS сразу: рядом идёт партия 2700 (видеопамять ≤ 7,4 ГБ).

  python build_2717_translator.py plan
  python build_2717_translator.py batch [--threads 6] [--encode-only] [--reverse]
"""
import os
import sys
import threading

import core.qos  # noqa: F401  (процессы Claude не на одних E-ядрах)
import build_2665_translator as T

T.ID = "2717"
T.WORK = T.ROOT / "output" / "_work" / T.ID
T.CAR_N = 500
T.VIDS = [("YT", 300), ("IG", 20)]
T.SEED = 27170
T.OUT_CAR = T.ROOT / "output" / "2717_translator_carousel_500"
_gpu = threading.BoundedSemaphore(int(os.environ.get("SLOTS", "2")))


def car_files(out, n):
    return [out / f"sort_{k}_{n}_{T.ID}.jpg" for k in range(1, 7)]


def build_car(c, n, out):
    with _gpu:
        S = T.B.slides_for("34", c["style"])
        ts = T.B.render(S, c, "34")
        assert len(ts) == 6, len(ts)
        for k, t in enumerate(ts, 1):
            T.V1.save_ok(S, t, out / f"sort_{k}_{n}_{T.ID}.jpg", quality=94, grain=1.2, seed=c["seed"] + k)


_vf = T.vframes


def vframes(c, stem):
    with _gpu:
        return _vf(c, stem)


T.car_files, T.build_car, T.vframes = car_files, build_car, vframes

if __name__ == "__main__":
    raise SystemExit(T.main())
