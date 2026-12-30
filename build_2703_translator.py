#!/usr/bin/env python3
"""POST-2703 «Инста переводчик» (30.12). ТЗ: «+100 роликов допом по концепту 1 на инсту» = формат 2665 (2559 v2: Корея, Лили,
эксперт перечисляет приложения, переводчик от QAS DOO с красным овалом) — только 100 роликов 9:16 для Instagram.
Свой сид: сочетания фото/заголовков/приложений другие, чем в 2665.

  python build_2703_translator.py plan
  python build_2703_translator.py batch [--threads 6] [--encode-only] [--reverse]
"""
import sys

import core.qos  # noqa: F401  (процессы Claude не на одних E-ядрах)
import build_2665_translator as T

T.ID = "2703"
T.WORK = T.ROOT / "output" / "_work" / T.ID
T.CAR_N = 0                                      # каруселей в этом ТЗ нет
T.VIDS = [("IG", 100)]
T.SEED = 27030
T.OUT_CAR = T.WORK / "no_car"

if __name__ == "__main__":
    raise SystemExit(T.main())
