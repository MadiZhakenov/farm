"""ESSENHERB 1644 v3 (22.11) — «3 skincare red flags» заново: те же кадры, БЕЗ коллажей, продукт из списка —
Day to Night Glow Set (розовый Quick & Deep Bubble Essence 97ml + тюбики день/ночь 30ml), размеры как в жизни.

  1 хук — кадры Flow s1 (как было);  2, 4 — кадры Flow s2 / s4 + плашка ошибки (как было);
  3 — ОДИН кадр ванной во весь слайд (раньше коллаж из трёх) — любой из s3a/s3b/s3c + плашка ошибки;
  5 — её полка (как на слайде 3, но пустая) + весь набор: v3_pool/s5;  6 — полка у зеркала + весь набор: v3_pool/s6.
  Набор на 5–6: макеты настоящих флаконов в точном размере → Flow → замер/подгонка (флакон = 0.854 высоты тюбика,
  Amazon 5.28/6.18 in); мелкий текст на упаковках «пережат», крупные логотипы целы.
Текст слайда 5: «ESSENHERB Day to Night Glow Set» (юзер 22.11), остальное — ТЗ дословно.

  python build_essenherb_1644_v3.py --test 3
  python build_essenherb_1644_v3.py --batch 200 --jobs 14 --seed 16443   # ноутбук: farm_jobs … --jobs 8 --reverse
  python build_essenherb_1644_v3.py --dedupe 200 --seed 16443
"""
import random
import sys
from pathlib import Path

import build_essenherb_1644 as B

V3 = B.D / "v3_pool"
B.TEXTS[5] = (B.TEXTS[5][0], ["ESSENHERB Day to Night", "Glow Set"])


def pool(slot: str) -> list[Path]:
    return sorted((V3 / slot).glob("*.jpg"))


def s3_frames() -> list[Path]:
    return B.flow_pool("s3a") + B.flow_pool("s3b") + B.flow_pool("s3c")


def carousel(rng: random.Random):
    s1 = B.full(B.flow("s1", rng), 0.45, rng)
    B.E.place_text(s1, B.TEXTS[1], 64, B.W // 2 + rng.randint(-10, 10), 96 + rng.randint(0, 14), 1)
    s2 = B.full(B.flow("s2", rng), 0.5, rng)
    B.mistake(s2, 2, rng=rng)
    s3 = B.full(rng.choice(s3_frames()), 0.5, rng)
    B.mistake(s3, 3, rng=rng)
    s4 = B.full(B.flow("s4", rng), 0.5, rng)
    B.mistake(s4, 4, rng=rng)
    s5 = B.full(rng.choice(pool("s5")), 0.45, rng)
    main, sub = B.TEXTS[5]
    box = B.E.place_text(s5, main, 58, B.W // 2 + rng.randint(-8, 8), 100 + rng.randint(-4, 8), 5)
    B.E.place_text(s5, sub, 42, B.W // 2, box[3] + 18, 5)
    s6 = B.full(rng.choice(pool("s6")), 0.5, rng)
    main, sub = B.TEXTS[6]
    box = B.E.place_text(s6, main, 64, B.W // 2 + rng.randint(-8, 8), 110 + rng.randint(-4, 10), 6)
    if sub:                                   # 23.11: строки «Search ESSENHERB on TikTok Shop» больше нет
        B.E.place_text(s6, sub, 42, B.W // 2, box[3] + 20, 6)
    return [s1, s2, s3, s4, s5, s6]


B.carousel = carousel

if __name__ == "__main__":
    if not pool("s5") or not pool("s6"):
        raise SystemExit("нет кадров v3_pool/s5 или v3_pool/s6")
    sys.exit(B.main())
