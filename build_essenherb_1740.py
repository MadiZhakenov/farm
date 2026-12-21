"""1740 ESSENHERB — карусель 1577 (те же 7 слайдов, тексты ТЗ дословно, дизайн и уником те же), но:
новая героиня и новые кадры Flow (чтобы не повторять сданную 1577), продукт — Double Glow Set
(2 розовых Quick & Deep Bubble Essence 97ml + жёлтый мини Glow Niacin 32ml; юзер 22.11: «только Double Glow»).

Кадры юзера: downloads/essenherb_1740/photo_pool/<s1_before|s2_after|s3_brushes|s4_hair|s5_vanity|s6_bubbles|s7_set>/*.jpg
(промпты: output/_work/essenherb_1740/PROMPTS_1740.md). Без коллажей (клиент 22.11) — каждый слайд один живой кадр.

  python build_essenherb_1740.py --test 3                       → output/_work/essenherb_1740/_test.jpg
  python build_essenherb_1740.py --batch 200 --jobs 14          → output/essenherb_1740_{orig,uniq_min,uniq_max}_200
  (ноутбук: python farm_jobs.py run --hosts ttshop --copies 1 build_essenherb_1740.py --batch 200 --jobs 8 --reverse)
"""
import sys
from pathlib import Path

import build_essenherb as E

ID = "1740"
E.WORK = E.ROOT / "output" / "_work" / "essenherb_1740"
POOL = E.ROOT / "downloads" / "essenherb_1740" / "photo_pool"
# 22.11 (клиент): коллажей нет совсем — все 7 слайдов = живые кадры Flow во весь слайд, текст ТЗ поверх
SLOTS = ("s1_before", "s2_after", "s3_brushes", "s4_hair", "s5_vanity", "s6_bubbles", "s7_set")
# s1 — селфи крупно с повязкой; s3 — кисти на полотенце у раковины (кисти + полотенце в одном кадре); s4 — пучок + серьга;
# s6 — набор + пена на ладони (в 4 кадрах опечатки Flow в мелкой строке «пережаты» — output/_work/essenherb_1740/
# soften_labels.py); s7 — набор у входной двери («before i even leave the house»)
E.TEXTS[7] = ["the goal: feeling good", "before i even leave the house."]  # 23.11 клиент: без TikTok Shop / «где купить»
E.PHOTO_TEXT[3] = (48, 96)                 # слайд 3: текст сверху у раковины, не на кистях


def pool(name: str) -> list[Path]:
    d = POOL / name
    return sorted(p for p in d.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")) if d.exists() else []


def missing() -> list[str]:
    return [n for n in SLOTS if not pool(n)]


def carousel(rng, cut_all=None):
    return [E.photo_slide(rng.choice(pool(slot)), k, rng) for k, slot in enumerate(SLOTS, 1)]


E.carousel = carousel


def main() -> int:
    if "--id" not in sys.argv:
        sys.argv += ["--id", ID]
    if "--seed" not in sys.argv:
        sys.argv += ["--seed", "17400"]
    if "--batch" in sys.argv and (m := missing()):
        raise SystemExit(f"нет кадров Flow в downloads/essenherb_1740/photo_pool: {', '.join(m)}")
    return E.main()


if __name__ == "__main__":
    raise SystemExit(main())
