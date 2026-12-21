#!/usr/bin/env python3
"""1989 Vibe City · POV (pt-BR, RPVIBE) — 8–10 с, 250 TT + 250 YT (марафон 27→28.11, ТЗ output/_work/marathon_1128/TZ_ALL.md).

ТЗ: та же идея, что 1833, короче; RPVIBE на 7–8 с; 13 текстов (банда / разные футажи).
Другой концепт от 1835/1833: ОДИН момент по смыслу текста целиком (без склеек разных сцен) + «удар» зумом
(jump-cut punch-in ×1,14–1,2, итог ≤ 1,35) на кульминации ~40–55 % ролика — время идёт непрерывно, кадр просто
приближается. Тайтл — белый мем-текст с чёрной обводкой (или жёлтый), промо — оранжевая плашка поверх верха окна
(как 1670) — успевает за 7–8 с до конца ролика. Общий движок — vc_pov.py.

  python build_1989_vibecity.py --test                         # 6 тестов → output/_work/marathon_1128/tests/1989 (+ QA)
  python build_1989_vibecity.py --batch --tt 250 --yt 250 --jobs 8 [--reverse]
"""
from __future__ import annotations

import vc_pov as V
from vc_pov import Text

C = V.Cfg(
    id="1989", code="RPVIBE", n=250, mode="single", dur=(8.6, 9.8),
    styles=["stroke_white", "stroke_white", "stroke_yellow"],
    pill_bg=(255, 150, 0), pill_fg=(12, 12, 12), pill_pos="top", promo_t=(7.0, 7.4), promo_len=1.5,
    px=(66, 72, 78),
    texts=[
        # Банда
        Text(['POV: seu amigo fala', '"deixa comigo"', 'e você já sabe que deu ruim'],
             [["r_mafia", "r_escape", "pc_box", "pc_ram2", "g_smoke"]], "gang"),
        Text(["pov o trabalho é em grupo,", "mas só você", "faz alguma coisa"],
             [["r_search", "g_apart", "m_house", "m_house2"]], "gang"),
        Text(["POV: sua mãe pergunta", "quem são esses", "seus novos amigos"],
             [["r_mafia", "p_station", "pol_b"]], "gang"),
        Text(["POV: você tentando", "parecer confiante", "na primeira entrevista", "de emprego"],
             [["p_station", "p_station2", "r_hosp"]], "gang"),
        Text(["pov você já ia sair,", "mas seu amigo pediu", "só mais uma missão"],
             [["g_call", "g_terr", "g_lambo", "r_escape"]], "gang"),
        Text(["pov: tentando manter a paz", "no grupo da família"],
             [["r_mafia", "pol_b", "c3_stack"]], "gang"),
        Text(["POV: você mandou", "a mensagem", "no grupo errado 😭"],
             [["r_mafia", "pol_a", "pol_b"]], "gang"),
        # Разные футажи
        Text(["pov seu amigo disse", "que chegava em 5 minutos"],
             [["rnd_scoot", "rnd_scoot2", "h_scoot", "g_terr", "hr_stuck"]], "various"),
        Text(["POV: você dizendo", "que tá tudo bem", "depois de perder", "uma discussão"],
             [["r_stop", "r_hosp"]], "various"),
        Text(["POV: seus amigos", "prometeram", "uma noite tranquila"],
             [["rr_burn", "rr_donut", "rr_smoke", "h_scoot", "r_mafia"]], "various"),
        Text(["POV: você fala", "“o voip tá off”", "pra fugir da polícia"],
             [["pol_a", "pol_b", "pc_box"]], "various"),
        Text(["POV: o estagiário", "da polícia", "no primeiro dia"],
             [["p_station", "p_station2"]], "various"),
        Text(["POV: o dia seguinte", "depois de comprar", "a nave dos seus sonhos"],
             [["pc_box", "pc_ram2", "c3_stack", "hr_stuck", "g_smoke"]], "various"),
    ],
)

if __name__ == "__main__":
    raise SystemExit(V.main(C, picks=[0, 2, 6, 7, 10, 11], script="build_1989_vibecity.py"))
