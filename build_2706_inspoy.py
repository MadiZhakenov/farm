"""POST-2706 Inspoy (30.12): «мама после развода: научи меня снова быть красивой». ТЗ: 500 каруселей TT + 200 роликов YT.

Текст ТЗ дословно (8 слайдов, разбивка — чёрточки в документе). Кадры: 1, 2, 3, 5, 6, 7 — новые из Flow (output/2706_flow/<слайд>_*.jpg),
4 (телефон с Inspoy) — из 2384 (на старых фото 2384 девушка уже седая — к истории не подходит), 8 — переписка (ios/make_ios.py, 11:47 PM). Вёрстка и ролики — из build_2696_inspoy.py.

  python build_2706_inspoy.py test              → output/_work/2706/test
  python build_2706_inspoy.py batch [--procs N] → output/2706_inspoy_carousel_500, _YT_200
"""
from __future__ import annotations

import core.qos  # noqa: F401
import random
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image

import build_2384_inspoy as B
import build_2696_inspoy as V

ROOT = Path(__file__).resolve().parent
V.ID = ID = "2706"
V.WORK = WORK = ROOT / "output" / "_work" / ID
V.NAME = f"{ID}_inspoy"
V.CAR_N, V.VIDS, V.SEED = 500, (("YT", 200),), 27060
FLOW = ROOT / "output" / "2706_flow"
OLD = {4: 4}                                                          # слайд → слайд 2384

# «/» нет: каждая строка списка — строка на экране, перенос по смыслу; второй блок — внизу кадра
TEXT = {
    1: [["my dad left my mom", "for a 28 year old."], ["yesterday she asked me", "if i could teach her", "how to look pretty again."]],
    2: [["they were married for 26 years.", "she was 19 when she met him."], ["she literally doesn't remember", "being an adult without him."]],
    3: [["she hadn't bought herself", "anything nice in years."], ["every time i asked why she'd say", "“you kids needed things more.”"]],
    4: [["we spent two hours", "putting outfits together on Inspoy", "using clothes she already owned."],
        ["(btw if you've been meaning to try it,", "this month's a good time.", "they have a trial rn)"]],
    5: [["she looked at herself", "and started crying.", "i thought she hated the dress."], ["then she said", "“i used to look like this.”"]],
    6: [["while i was doing her makeup", "she asked me something that", "genuinely broke my heart."],
        ["“do you think someone could", "still fall in love with me?”"]],
    7: [["she made me promise", "not to wait up for her."], ["obviously i sat on the couch", "staring at my phone", "for the next 4 hours."]],
    8: [["at 11:47pm she finally texted me."]],
}
# (верх первого блока, низ второго блока) — по форматам
Y = {"34": {n: (110, 1105) for n in range(1, 9)}, "916": {n: (250, 1470) for n in range(1, 9)}}
Y["34"][4], Y["916"][4] = (96, 1118), (214, 1490)
Y["34"][8], Y["916"][8] = (440, 0), (470, 0)
Y["34"][1], Y["916"][1] = (100, 1112), (250, 1480)                                # подбородок и помада открыты
PX = {"34": 52, "916": 58}
V.CX.update({1: 0.5, 2: 0.48, 3: 0.44, 5: 0.5, 6: 0.55, 7: 0.51})              # центр кропа 9:16 по новым кадрам


@lru_cache(None)
def pool(n: int) -> tuple[Path, ...]:
    if n in OLD:
        return tuple(B.FLOW / f"{k}.jpg" for k in B.POOLS[OLD[n]])
    fs = tuple(sorted(p for p in FLOW.glob(f"{n}_*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")))
    assert fs, f"нет кадров слайда {n} в {FLOW}"
    return fs


@lru_cache(45)
def source(n: int, k: int) -> Image.Image:
    return Image.open(pool(n)[k]).convert("RGB")


def chat_file(fmt: str) -> Path:
    return WORK / "chat" / f"{fmt}.png"


def slide(fmt: str, j: dict, n: int) -> Image.Image:
    rng = random.Random(j["seed"] * 31 + n)
    img = Image.open(chat_file(fmt)).convert("RGBA") if n == 8 else V.photo(fmt, n, j["picks"][n - 1], rng)
    top, low = Y[fmt][n]
    b1 = V.put(img, fmt, TEXT[n][0], ("top", top), PX[fmt] - (6 if n == 4 else 0))
    if len(TEXT[n]) > 1:
        b2 = V.put(img, fmt, TEXT[n][1], ("bottom", low), PX[fmt] - (8 if n == 4 else 0))
        assert b2[1] - b1[3] > 200, (n, b1, b2)
    return img.convert("RGB")


def plan() -> list[dict]:
    rng = random.Random(V.SEED)
    units = [("CAR", i) for i in range(1, V.CAR_N + 1)] + [(p, i) for p, m in V.VIDS for i in range(1, m + 1)]
    return [dict(kind=k, i=i, story="mom", picks=tuple(rng.randrange(len(pool(n))) if n < 8 else 0 for n in range(1, 9)), trial=0,
                 seed=rng.randrange(1 << 30), track=rng.choice(V.TRACKS), ss=round(rng.uniform(0, 20), 2)) for k, i in units]


def noop(_) -> None:
    """переписка одна на всех — рисуется один раз до пула"""


def make_chats(_=None) -> None:
    """экраны iPhone рисует output/_work/2706/ios/make_ios.py (настоящая строка статуса, раскладка Сообщений Apple), заставку в кадр — make_lock.py"""
    assert all(chat_file(f).exists() for f in V.SIZE), "сначала make_ios.py и make_lock.py"


V.source, V.slide, V.plan, V.make_chat = source, slide, plan, noop
V.texts = lambda story: {n: [x for b in TEXT[n] for x in b] for n in TEXT}

if __name__ == "__main__":
    make_chats()
    raise SystemExit(V.main())
