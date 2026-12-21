#!/usr/bin/env python3
"""1919 Matreshka RP · POV 2 (марафон 27→28.11): 15 с, DVIJ на 7–8 с. 500 TT + 500 YT →
output/1919_matreshka_DVIJ_{TT,YT}_500. Сборка — matreshka_rp.py (сцена).

Повтор 1647 / вторая волна POV (1841). Формула та же: одна живая сцена + POV-текст + DVIJ поверх идущего видео.
Что по-другому (и от 1647, и от 1841):
  - текст — белый TikTok Sans с тенью на чёрном (без плашки, как одобренный 1738 v2), не тёмный на белой плашке;
  - голоса войса вырезаны (demucs), игра + музыка (как 1841);
  - DVIJ «падает» сверху окна с отскоком (drop), а не выпрыгивает/качается;
  - моменты по смыслу 11 новых текстов (дорога «недалеко» — грунтовка/мост, парковка, ОМОН, офис битком).

  python build_1919_matreshka.py --test
  python build_1919_matreshka.py --batch --tt 500 --yt 500 --jobs 6 [--reverse]
"""
from __future__ import annotations

import matreshka_rp as R

TEXTS = [   # ТЗ дословно, «|» — перенос по смыслу; теги моментов (matreshka_rp.SCENES)
    ("pov: когда друг говорит|«да тут недалеко»", ["offroad", "speed", "drift"]),
    ("pov: первый день|после обещания|начать новую жизнь", ["police", "crash", "fight", "fail"]),
    ("pov: когда на карте|осталось 47 рублей", ["fail", "parking", "crowd"]),
    ("pov: когда увидел|свободное парковочное|место в центре", ["parking"]),
    ("pov: когда начальник|пишет в выходной", ["speed", "crash"]),
    ("pov: пытаешься|выглядеть солидно|на первой работе", ["fail", "parking", "crowd", "work"]),
    ("pov: когда случайно|встретил бывшего|одноклассника на районе", ["crowd", "police", "fight"]),
    ("pov: когда тебе доверили|ответственное задание", ["crash", "fail", "work"]),
    ("pov: когда друг сел за руль|после просмотра форсажа", ["crash", "speed", "drift"]),
    ("pov: когда услышал слово|«бесплатно»", ["crowd", "police", "chaos"]),
    ("pov: обещал мамке,|что сегодня точно|без приключений", ["police", "crash", "fight", "fail"]),
]

CFG = dict(
    pid="1919", code="DVIJ", n=500, kind="scene", dur=15.0, dur_ok=(14.9, 15.1),
    texts=TEXTS, cap_style="white", cap_px=66, wys=(460, 480, 500),
    promo_t=7.0, promo_len=1.2, promo_sub="Промокод в описании 👇", grad="yellow", anim="drop", promo_dy=220,
    music=[R.FUNNY / f for f in ("dustytrail_315882.mp3", "quirky_616896.mp3", "silly_wobble_goofy_578470.mp3")],   # одобренные в 1738 v2
    game_db=-16.0, music_db=-22.0,                    # юзер 27.11: игра громче музыки
    test_picks=[(0, 0), (3, 0), (8, 0), (10, 0)],
)

if __name__ == "__main__":
    raise SystemExit(R.main(CFG))
