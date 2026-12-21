#!/usr/bin/env python3
"""1841 Matreshka RP · POV (марафон 27→28.11): 15 с, без голоса, POV-кэпшн плашкой, музыка, DVIJ на 7–8 с.
600 TT + 600 YT → output/1841_matreshka_DVIJ_{TT,YT}_600. Сборка — matreshka_rp.py (сцена).

Повтор 1647 (build_1647_matryoshka.py: окно 1:1, POV-плашка поверх верха окна, сцена с войсом + субтитры, DVIJ pop).
Что по-другому (формула успеха: одна живая сцена + POV-текст + DVIJ поверх идущего видео):
  - ТЗ «без голоса»: голоса войса вырезаны (demucs), звучат игра (мотор, удары, ≈ −16) + музыка тише (≈ −22);
  - сцена — зрелищный момент по смыслу текста (аварии, занос, парковка, ОМОН, офис битком), удар не под плашкой;
  - POV-плашка — на чёрном НАД окном (раскладка 1816 / 1738 v2), окно не закрыто; высота окна 440–480;
  - DVIJ «качается» (swing: поворот −9° → 0 с отскоком), а не просто выпрыгивает.
Кэпшн: ТЗ — «строчными» → «ПОВ:» → «пов:»; переносы по смыслу (тексты длиннее одной строки).

  python build_1841_matreshka.py --test
  python build_1841_matreshka.py --batch --tt 600 --yt 600 --jobs 6 [--reverse]
"""
from __future__ import annotations

import matreshka_rp as R

TEXTS = [   # ТЗ дословно (строчными), «|» — перенос; теги моментов по смыслу (matreshka_rp.SCENES)
    ("pov когда друг говорит|«я за рулём, не переживай»", ["crash", "fail", "drift"]),
    ("пов: когда мама сказала|вернуться до десяти", ["speed", "crash"]),
    ("пов: как ощущает себя кент|когда замутился среди игры|и включил музыку на фон", ["drift", "speed", "offroad"]),
    ("пов играешь в матрешку рп|перед мамой", ["crowd", "police", "fight", "chaos"]),
    ("пов: игра кооп с другом", ["parking", "crash", "fail", "fight"]),
    ("пов: ночевка с кентом ☠️☠️", ["police", "crowd", "fight", "fail", "chaos"]),
    ("пов кент на самокате|орёт дрифт,|а это просто поворот", ["drift", "moto", "offroad"]),
]

CFG = dict(
    pid="1841", code="DVIJ", n=600, kind="scene", dur=15.0, dur_ok=(14.9, 15.1),
    texts=TEXTS, cap_style="plate", cap_px=62, wys=(460, 480, 500),
    promo_t=7.0, promo_len=1.2, promo_sub="Промокод в описании 👇", grad="yellow", anim="swing", promo_dy=210,
    music=[R.FUNNY / f for f in ("dustytrail_315882.mp3", "quirky_616896.mp3", "silly_wobble_goofy_578470.mp3")],   # одобренные в 1738 v2
    game_db=-16.0, music_db=-22.0,                    # юзер 27.11 (1841 тест 4): игра громче музыки
    test_picks=[(0, 0), (1, 0), (3, 0), (6, 0)],
)

if __name__ == "__main__":
    raise SystemExit(R.main(CFG))
