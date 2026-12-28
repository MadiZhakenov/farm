#!/usr/bin/env python3
"""POST-2663 (28.12, ClickUp «повторяем айди, 500 тикток, 40 инста» + рилс instagram.com/reels/DhausmyRcMO — это 2589 p2):
повтор POST-2589 «Idle Bank Tycoon текстволлы» — те же 7 историй ТЗ, текст по центру, 6 с (лицо Влада 3 с → b-roll с игрой 3 с,
схемы A/B/C 2589 по кругу), свежие noCID-песни 2589. Новое — только свои сиды (другие лица/окна/песни/старты), папки 2663.
Уникализация не включена.

  python build_2663_ibt_walls.py --test
  python build_2663_ibt_walls.py --batch --jobs 4 [--reverse]      (ПК + ноутбук: заявки output/_work/2663/claims)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2589_ibt_walls as P  # noqa: E402

P.ID = "2663"
P.WORK = ROOT / "output" / "_work" / P.ID
P.PARTS = [("TT", 500), ("IG", 40)]
P.B.ID, P.B.WORK = P.ID, P.WORK            # слои текста — общие с 2589 (те же 7 историй): P.B.LAY не трогаем

if __name__ == "__main__":
    raise SystemExit(P.main())
