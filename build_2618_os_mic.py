#!/usr/bin/env python3
"""POST-2618 «сша ванстейт» (25.12, юзер: «мем с микрофоном уникалим на 1 процент, 400») — повтор 1576:
«bro laughed SO HARD his mic glitched», квадрат геймплея OneState на чёрном, подпись посередине, промокод STATE9CNL.
200 TT + 200 YT, схожесть ≤ 1 % между всеми роликами И с прошлыми партиями этого мема (1576 = 400, 1312 = 300) —
их отпечатки берём из кэша (output/_work/onestate_mic: hash30_51116_200_200 = 1576, refs3/refs6 = 1312_300).
Новое против 1576: ещё 4 записи OneState (шахта, драка с бандой, механик, кристаллы), зум ≤ 1,35 (правило 23.11),
шире разброс окна по горизонтали.

  python build_2618_os_mic.py --test --seed 2618
  python build_2618_os_mic.py --tt 200 --yt 200 --seed 2618
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_onestate_mic as M  # noqa: E402

M.NAME = "2618_onestate_STATE9CNL"
NEW = {   # окна без склеек (поиск склеек 25.12)
    "mn_0": ("os3", "Mines_job", 0.1, 2.7, "mine_a", "hud"),
    "mn_1": ("os3", "Mines_job", 4.2, 9.5, "mine_b", "hud"),
    "mn_2": ("os3", "Mines_job", 9.65, 17.5, "mine_c", "hud"),
    "fg_2": ("os3", "Police_job_fight_with_Gang", 4.4, 7.7, "fight", "hud"),
    "mc_1": ("os3", "Mechanic_job", 0.1, 3.0, "mech_a", "hud"),
    "mc_2": ("os3", "Mechanic_job", 13.85, 16.85, "mech_b", "hud"),
    "cr_1": ("os3", "Crystals", 0.1, 5.5, "cryst_a", "hud"),
    "cr_2": ("os3", "Crystals", 6.8, 10.25, "cryst_b", "hud"),
    "cr_3": ("os3", "Crystals", 27.0, 31.4, "cryst_c", "hud"),
}
M.SPANS.update(NEW)
M.OTHER.extend(NEW)


def geo(rng, rule: str, big: bool) -> dict:
    """Зум ≤ 1,35 (юзер 23.11); разнообразие — окном: по горизонтали квадрат ходит по всей ширине 16:9."""
    if rule == "hud":
        return dict(z=round(rng.uniform(1.12, 1.35), 3), ox=round(rng.uniform(0.3, 0.7), 3),
                    oy=round(rng.uniform(0.55, 0.78), 3))
    return dict(z=round(rng.uniform(1.0, 1.35), 3), ox=round(rng.uniform(0.25, 0.75), 3),
                oy=round(rng.uniform(0.4, 0.6), 3))


M.geo = geo
_OLD = M.WORK


class PreBank(M.UF.Bank):
    """Банк сразу с прошлыми партиями этого мема: 1576 (каждый кадр, 400 роликов) + 1312_300 (6 и 3 к/с)."""
    def __init__(self):
        super().__init__()
        n = 0
        for f in ("hash30_51116_200_200.npz", "refs6.npz", "refs3.npz"):
            p = _OLD / f
            if p.exists():
                for h, _mt in np.load(p, allow_pickle=True)["d"].item().values():
                    self.add(h[:, 0], h[:, 1])
                    n += 1
        print(f"банк прошлых партий мема: {n} наборов отпечатков (1576 + 1312_300)", flush=True)


M.Bank = PreBank

if __name__ == "__main__":
    if "--seed" not in sys.argv:
        sys.argv += ["--seed", "2618"]
    raise SystemExit(M.main())
