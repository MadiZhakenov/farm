#!/usr/bin/env python3
"""Gains, ID 1 (15.12) — UGC-текстволлы: 6 историй ТЗ дословно, 40 TT + 20 IG, до 6 с.

Основа — build_2185_gains_walls.py (тот же пул людей, звук ТЗ @sbarrier_, белый текст с мягкой тенью, переносы по смыслу,
один кегль на все истории). Отличия: 6 с = 2 куска по 3 с одного человека в одной одежде (наезд на склейке), весь текст
одним экраном. Истории 3, 4, 6 — только девушки (соседка / бойфренд).

  python build_gains1_walls.py --sheet        → output/_work/gains1/text_sheet.jpg (переносы)
  python build_gains1_walls.py --batch        → output/gains_1_TT_40 + output/gains_1_IG_20
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2185_gains_walls as B  # noqa: E402

TEXTS = {
    1: "btw my coworker asked for a raise and her manager said she needed to “show more initiative.” she said okay, went back to her desk and opened Gains. i asked what she was doing. “taking my actual lunch break for once.” the next day nobody ordered the supplies she’d been tracking, nobody sent the report she’d been fixing, and someone asked where the new hire was supposed to sit. she answered every question with “i’d check with whoever owns that.” by thursday her manager asked for a list of everything she usually did. she sent him the exact email she’d attached to her raise request.",
    2: "my manager asked me to stop “distracting the team” because two coworkers came over to look at a chart i had open on Gains at lunch. fair enough. then at 4:58 he asked if i could stay and show him how to use the spreadsheet i built. i said “wouldn’t want to distract the team.” he goes “this is for work.” i go “oh, perfect. can you put it on my calendar tomorrow then?” anyway he just sent me an invite for 12:30. guess whose lunch break suddenly has room for distractions 😭",
    3: "my roommate broke up with her boyfriend last night and said she needed a hobby that had nothing to do with him. i opened a chart on Gains and showed her what a candlestick was. she took notes. like actual notes. this morning i hear her explaining it in the kitchen and think wow, good for her. i walk in and SHE’S EXPLAINING IT TO HIM. he looks up and goes “wait, can you tell me if she’s right?” i gave this man a breakup speech by proxy eight hours ago and now he wants me to check his homework.",
    4: "my roommate asked me to change the wifi password because her ex “doesn’t live here anymore.” i did it while we were sitting on the couch looking at charts on Gains. today i get home and he’s at our kitchen table holding a bowl of cereal. i look at her. she goes “we talked.” i look at him. he goes “yeah, she’s giving me another chance.” then he asks for the wifi password. she goes “let’s see how the week goes.” so he’s back in the relationship but still on mobile data 😭 would you give him the password?",
    5: "i accidentally became the person who runs our little trading study group because i was the only one brave enough to ask what a wick was. the first week i kept a chart open on Gains and wrote down every word they said like it was going to be on a test. the second week someone asked for my notes. by week four they were texting “are we still on tonight?” directly to ME. last night a new guy joined and said he’d heard i was “the one who explains things.” i said “where did you hear that?” he goes “your dad.” my dad has never been to a single session.",
    6: "i joined my boyfriend’s group call to ask him where he put the charger. he wasn’t there yet, but one of his friends goes “wait, you’re the one who finally got him to explain what a candle is.” i had Gains open earlier and asked him one question. apparently he went away, looked it up, and spent the entire next call explaining it to THEM. anyway i stayed to ask my second question. he just joined and went “what are you doing here?” his friend goes “we invited her. last week was the first time you actually did the reading.” i still don’t have my charger.",
}

PH = {   # | — граница фразы (можно склеить в строку), || — конец фразы, ^ — запасной перенос, только если фраза не влезает
    1: 'btw my coworker ^ asked for a raise | and her manager said | she needed to ^ “show more initiative.” || she said okay, | went back to her desk | and opened Gains. || i asked ^ what she was doing. || “taking my actual ^ lunch break for once.” || the next day | nobody ordered the supplies | she’d been tracking, | nobody sent the report | she’d been fixing, | and someone asked | where the new hire ^ was supposed to sit. || she answered every question with | “i’d check with ^ whoever owns that.” || by thursday | her manager asked ^ for a list | of everything ^ she usually did. || she sent him ^ the exact email | she’d attached ^ to her raise request.',
    2: 'my manager asked me ^ to stop “distracting the team” | because two coworkers ^ came over | to look at a chart | i had open on Gains ^ at lunch. || fair enough. || then at 4:58 | he asked if i could stay | and show him how to use | the spreadsheet i built. || i said | “wouldn’t want ^ to distract the team.” || he goes | “this is for work.” || i go | “oh, perfect. | can you put it ^ on my calendar tomorrow then?” || anyway | he just sent me ^ an invite for 12:30. || guess whose lunch break | suddenly has room ^ for distractions 😭',
    3: 'my roommate broke up ^ with her boyfriend | last night | and said she needed a hobby | that had nothing ^ to do with him. || i opened a chart on Gains | and showed her | what a candlestick was. || she took notes. | like actual notes. || this morning | i hear her explaining it ^ in the kitchen | and think | wow, good for her. || i walk in | and SHE’S EXPLAINING IT ^ TO HIM. || he looks up and goes | “wait, can you tell me | if she’s right?” || i gave this man | a breakup speech by proxy | eight hours ago | and now he wants me | to check his homework.',
    4: 'my roommate asked me | to change the wifi password | because her ex | “doesn’t live here anymore.” || i did it | while we were sitting ^ on the couch | looking at charts on Gains. || today i get home | and he’s at our kitchen table | holding a bowl of cereal. || i look at her. | she goes “we talked.” || i look at him. | he goes | “yeah, she’s giving me ^ another chance.” || then he asks ^ for the wifi password. || she goes | “let’s see how ^ the week goes.” || so he’s back ^ in the relationship | but still on mobile data 😭 || would you give him ^ the password?',
    5: 'i accidentally became the person | who runs our little ^ trading study group | because i was the only one | brave enough to ask | what a wick was. || the first week | i kept a chart open on Gains | and wrote down ^ every word they said | like it was going to be ^ on a test. || the second week | someone asked for my notes. || by week four | they were texting | “are we still on tonight?” | directly to ME. || last night | a new guy joined | and said he’d heard i was | “the one who ^ explains things.” || i said | “where did you hear that?” | he goes “your dad.” || my dad has never been | to a single session.',
    6: 'i joined my boyfriend’s ^ group call | to ask him ^ where he put the charger. || he wasn’t there yet, | but one of his friends goes | “wait, you’re the one | who finally got him | to explain ^ what a candle is.” || i had Gains open earlier | and asked him ^ one question. || apparently he went away, | looked it up, | and spent the entire next call | explaining it to THEM. || anyway | i stayed to ask ^ my second question. || he just joined and went | “what are you doing here?” || his friend goes | “we invited her. | last week was the first time | you actually ^ did the reading.” || i still don’t have ^ my charger.',
}

# ---- перенастройка общего сборщика 2185 под это ТЗ ----
B.T, B.PH = TEXTS, PH
B.DUR, B.NF, B.SEG = 6.0, 180, (90, 90)
B.FEMALE = {3, 4, 6}
B.WORK = ROOT / "output" / "_work" / "gains1"
B.LAY = B.WORK / "layers"
for _f in (B.pack, B.pages, B.px_mode, B.people):
    _f.cache_clear()
for _k in TEXTS:                                                # слова и знаки — ровно как в ТЗ
    assert " ".join(B.words(p) for s in B.sentences(_k) for p in s).split() == TEXTS[_k].split(), _k

COUNTS = {"TT": 40, "IG": 20}
OUT = {p: ROOT / "output" / f"gains_1_{p}_{n}" for p, n in COUNTS.items()}


def plan() -> list[dict]:
    rng = random.Random(15121)
    use: dict = {}
    rows, i = [], 0
    for plat, n in COUNTS.items():
        for j in range(n):
            v = B.variant(rng, plat, j, i % 6 + 1, use, 1)
            v["out"] = str(OUT[plat] / f"gains_{plat.lower()}_{j + 1:03d}_1.mp4")
            rows.append(v)
            i += 1
    return rows


def sheet() -> Path:
    tiles = []
    for k in TEXTS:
        cy = B.cys(k, 1)[len(B.cys(k, 1)) // 2]
        png, x, y = B.layer(k, 1, 0, cy)
        bg = Image.new("RGB", (B.W, B.H), (70, 74, 80))
        im = Image.open(png)
        bg.paste(im, (x, y), im)
        tiles.append(bg.resize((B.W // 3, B.H // 3)))
    s = Image.new("RGB", (6 * B.W // 3, B.H // 3), (20, 20, 20))
    for i, t in enumerate(tiles):
        s.paste(t, (i * B.W // 3, 0))
    B.WORK.mkdir(parents=True, exist_ok=True)
    out = B.WORK / "text_sheet.jpg"
    s.save(out, quality=88)
    return out


def batch(jobs: int) -> int:
    from core.farm_node import Progress
    rows = plan()
    for k in TEXTS:                                             # все слои заранее — заодно проверка безопасной зоны
        for cy in B.cys(k, 1):
            B.layer(k, 1, 0, cy)
    prog = Progress("build_gains1_walls.py")
    made, t0 = [0], time.time()

    def one(v):
        dest = Path(v["out"])
        if dest.exists():
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(time.time_ns())
        for _ in range(4):
            try:
                B.render(v, dest)
                break
            except Exception as e:  # noqa: BLE001
                print("ошибка", dest.name, str(e)[-160:], flush=True)
                out = v["out"]
                v = B.variant(rng, v["plat"], v["n"], v["k"], {}, 1)
                v["out"] = out
        made[0] += 1
        prog("Gains ID 1 текстволлы: сборка", made[0], len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows))
    prog.close()
    print(f"собрано {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    print("кегль:", B.px_mode(1), "px; строк:", {k: len(B.pages(k, B.px_mode(1), 1)[0]) for k in TEXTS}, flush=True)
    if a.sheet:
        print(sheet())
    if a.batch:
        return batch(a.jobs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
