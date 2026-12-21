#!/usr/bin/env python3
"""1833 Vibe City · POV (pt-BR, RPVIBE) — 15 с, 600 TT + 600 YT (марафон 27→28.11, ТЗ output/_work/marathon_1128/TZ_ALL.md).

ТЗ: POV-подпись одной плашкой сверху с 1-й секунды, забавная музыка, на 7–8 с «RPVIBE · Código na descrição 👇»;
тексты «Банда» — кадры из жизни банды (динамичные), «Разные» — любые подходящие футажи. Без голоса.
Повтор формулы 1835/1670 с другим концептом: не «спокойно → хаос» на машинах, а мини-история из 2–3 моментов жизни
банды по этапам сюжета (звонок босса / вход на дело → побег / разборка с LA MAFIA → без сознания / больница / участок);
тайтл — белая плашка TikTok с чёрным текстом (у 1835 — текст без плашки), промо — жёлтая плашка ВНИЗУ окна
(у 1835 — оранжевая вверху). Общий движок — vc_pov.py.

  python build_1833_vibecity.py --test                         # 6 тестов → output/_work/marathon_1128/tests/1833 (+ QA)
  python build_1833_vibecity.py --batch --tt 600 --yt 600 --jobs 8 [--reverse]
"""
from __future__ import annotations

import vc_pov as V
from vc_pov import Text

# этапы сюжета банды (моменты vc_pov.NEW + заготовки машин 1693)
CALL = ["g_call", "r_enter", "g_lambo", "m_street"]                      # завязка: звонок босса / выезд / вход на дело
ACT = ["r_search", "g_apart", "r_escape", "g_terr", "g_smoke", "pol_a"]  # дело: квартира, побег, территории, погоня
MESS = ["r_mafia", "r_ko", "pol_b", "r_stop", "m_ko"]                    # развязка: разборка, без сознания, копы

C = V.Cfg(
    id="1833", code="RPVIBE", n=600, mode="montage", dur=(15.0, 15.0),
    styles=["plate_white", "plate_white", "shadow_white"],
    pill_bg=(255, 214, 0), pill_fg=(12, 12, 12), pill_pos="bottom", promo_t=(7.0, 7.6), promo_len=1.6,
    px=(62, 66, 70),
    texts=[
        # Банда
        Text(["pov quando você acabou", "de entrar na empresa", "e já jogaram tudo", "nas suas costas"],
             [["g_call", "r_enter"], ["r_search", "g_apart", "r_escape"], ["r_mafia", "pol_b", "g_terr"]], "gang"),
        Text(["pov quando seu chefe fala", "que é só", "uma coisinha rápida"],
             [["g_call"], ["r_enter", "r_search", "g_apart"], ["r_mafia", "r_ko", "pol_b"]], "gang"),
        Text(["pov quando você tenta", "pagar de inocente", "depois da confusão"],
             [["r_mafia", "pol_b"], ["r_ko", "m_ko"], ["r_hosp", "p_station"]], "gang"),
        Text(["pov quando a gangue", "prometeu que hoje", "ia ser um dia tranquilo"],
             [["g_terr", "g_lambo", "m_street"], ["r_escape", "r_stop", "pol_a"], ["r_mafia", "pol_b", "r_ko"]], "gang"),
        Text(["quando seu amigo fala", "que teve", "uma ideia genial"],
             [["r_enter", "g_call"], ["r_search", "r_escape", "g_smoke"], ["r_mafia", "r_ko", "pol_b"]], "gang"),
        # Разные футажи
        Text(["pov quando você", "prometeu economizar,", "mas viu um carro novo"],
             [["shop_walk"], ["shop_menu"], ["rr_show", "tu_neon", "rr_burn", "cl_drift1"]], "various"),
        Text(["pov quando seu amigo", "pediu pra você entrar", "rapidinho pra ajudar", "e você deu de cara com ISSO"],
             [["r_enter", "m_street"], ["h_house", "r_search", "m_house", "m_house2", "g_apart"], ["rnd_tunnel", "r_mafia"]], "various"),
        Text(["pov quando você deixou", "seu personagem sozinho", "por um minuto"],
             [["rnd_scoot", "h_scoot"], ["rnd_scoot2", "rnd_stairs", "hr_stuck"], ["r_ko", "m_ko"]], "various"),
        Text(["pov quando você apertou", "o botão errado 😭"],
             [["rnd_scoot", "h_scoot", "rnd_tunnel"], ["rr_flip", "g_fence", "c3_climb", "pc_box"], ["r_ko", "m_ko", "pc_ram2"]],
             "various"),
        Text(["pov quando você conhece", "um jogador aleatório", "e já vira parceiro dele"],
             [["p_station", "m_street"], ["r_mafia", "c3_stack", "c3_push"], ["g_terr", "pol_a", "c3_start"]], "various"),
    ],
)

if __name__ == "__main__":
    raise SystemExit(V.main(C, picks=[0, 3, 4, 5, 6, 7], script="build_1833_vibecity.py"))
