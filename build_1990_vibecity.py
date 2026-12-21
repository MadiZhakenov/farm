#!/usr/bin/env python3
"""1990 Vibe City · Cars & Drift (pt-BR, VRAUUU) — 12 с, 250 TT + 250 YT (марафон 27→28.11, ТЗ output/_work/marathon_1128/TZ_ALL.md).

ТЗ: моменты с машинами (езда / треш / дрифт / аварии), одна плашка-подпись, на 7–8 с «VRAUUU · Código na descrição 👇»;
12 текстов клиента (дословно). Повтор 1693/1835 с другим концептом: пара моментов ПО СМЫСЛУ текста — завязка
(автосалон / тачка в огнях / меню тюнинга / колонна банды) → развязка (авария / дрифт / застрял), склейка на 5,2–6,6 с
(у 1835 — случайные «спокойно → хаос» с нашими текстами); тайтл — чёрный текст на жёлтой плашке (или белой),
промо — красная плашка с белым текстом ВНИЗУ окна (у 1835 — оранжевая вверху). Общий движок — vc_pov.py.
Моменты — заготовки 1693 v2 (downloads/night_1122/1693_proxy_v2) + автосалон/территории (vc_pov.NEW).

  python build_1990_vibecity.py --test                         # 6 тестов → output/_work/marathon_1128/tests/1990 (+ QA)
  python build_1990_vibecity.py --batch --tt 250 --yt 250 --jobs 8 [--reverse]
"""
from __future__ import annotations

import vc_pov as V
from vc_pov import Text

SHOW = ["rr_show", "tu_neon", "dt_flames", "rr_flame"]
CRASH = ["rr_flip", "pc_crash4", "g_fence", "hr_barrier", "c3_climb", "pc_post", "rr_hit", "pc_ram2", "pc_box"]
DRIFT = ["cl_drift1", "cl_drift2", "rr_donut", "rr_spin1", "pc_donut", "pc_drift", "rr_slide", "rr_smoke", "rr_burn"]
RIDE = ["ra_park", "cl_plaza", "c3_start", "dt_park", "rr_swerve"]

C = V.Cfg(
    id="1990", code="VRAUUU", n=250, mode="pair", dur=(12.0, 12.0),
    styles=["plate_yellow", "plate_yellow", "plate_white"],
    pill_bg=(228, 30, 42), pill_fg=(255, 255, 255), pill_pos="bottom", promo_t=(7.0, 7.6), promo_len=1.6,
    px=(64, 70, 76),
    texts=[
        Text(["POV: você finalmente", "conseguiu comprar", "a nave dos seus sonhos"],
             [["shop_menu", "shop_walk", "rr_show", "tu_neon"], ["cl_drift1", "rr_donut", "rr_burn", "rr_spin1", "pc_donut"]]),
        Text(["POV: o dia seguinte", "depois de comprar", "a nave dos seus sonhos"],
             [["shop_menu", "rr_show", "tu_neon", "dt_flames"], CRASH]),
        Text(["eu: não vou gastar", "mais nada no carro", "também eu:"],
             [RIDE, ["cu_wrap", "cu_wrap2", "tu_neon", "rr_flame"]]),
        Text(["POV: a gangue inteira", "resolveu dar um rolê", "pela cidade"],
             [["c3_start", "g_terr", "c3_push"], ["c3_stack", "c3_ram", "c3_climb", "pc_cops", "pc_chase"]]),
        Text(["só mais uma modificação", "e eu paro..."],
             [["cu_wrap", "cu_wrap2"], ["tu_neon", "rr_flame", "dt_flames", "rr_burn"]]),
        Text(["POV: seu carro tem", "mais personalidade", "que você"],
             [["rr_flame", "dt_flames", "tu_neon", "rr_show"], ["rr_burn", "rr_donut", "rr_smoke", "cl_drift1", "rr_spin1"]]),
        Text(["foi amor", "à primeira vista 🥹"],
             [["shop_menu", "shop_walk", "rr_show", "tu_neon"], ["rr_burn", "rr_flame", "cl_drift1", "rr_spin1"]]),
        Text(["POV: seu amigo pediu", "só uma voltinha", "na sua nave"],
             [RIDE + ["rr_show"], CRASH]),
        Text(["POV: a gangue deixou", "o novato dirigir", "pela primeira vez 😭"],
             [["c3_start", "dt_park", "cl_plaza", "g_terr"], ["hr_runover", "hr_stuck", "c3_climb", "c3_stack", "g_fence", "rr_flip"]]),
        Text(["aparência de milionário,", "saldo de estagiário"],
             [["rr_show", "tu_neon", "shop_menu", "dt_flames"], ["g_smoke", "hr_stuck", "dt_park", "pc_crash4"]]),
        Text(["virei o chefe", "não só da gangue,", "mas também das ruas 😎"],
             [["rr_burn", "dt_flames", "rr_flame", "g_terr"], DRIFT]),
        Text(["O chefão da gangue", "e das ruas 😎"],
             [["rr_show", "tu_neon", "g_terr", "rr_burn"], ["rr_donut", "rr_slide", "rr_smoke", "pc_drift2", "cl_drift2", "rr_spin1"]]),
    ],
)

if __name__ == "__main__":
    raise SystemExit(V.main(C, picks=[0, 1, 2, 3, 7, 10], script="build_1990_vibecity.py"))
