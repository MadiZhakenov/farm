#!/usr/bin/env python3
"""POST-2658 June's Journey · «супер залетела айди» (то же ТЗ и тот же реф, что 2617: наш 2557 YT №417, YouTube -xvdKfaRyHM,
«мама: не звони после 9») — 5000 (разбить на несколько папок) + 10 IG × 7 с.

Формат 2617 без изменений (build_2617_jj: сцена C чаще, белый текст с чёрной обводкой, треки без Content ID). Тексты: 10
вариантов 2617 + 20 новых, в каждом 2–4 слова заменены; название игры и концовка не меняются (ТЗ: «в текстах нельзя менять
название игры»). Ролики — сразу по папкам по 500 без названия соцсети (юзер 28.12: «не указывай соц сеть»):
2658_junes_journey_500_p1 … p10 + 2658_junes_journey_IG_10.
  python build_2658_jj.py --test             → output/_work/2658/test (6 роликов) + лист
  python build_2658_jj.py --batch --jobs 7   (ноутбук: --reverse; заявки output/_work/2658/claims)
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2617_jj as P  # noqa: E402  (настраивает build_2557_jj и 2453)

J, B = P.J, P.B
ID = "2658"
COUNTS = {"YT": 5000, "IG": 10}
CHUNK = 500

BASE = dict(plans="i have plans", years="five", who="sister", dur="two whole days", day="thursday", outfit="pajamas",
            drink="cup of tea", obj="a candlestick")
ALT = dict(plans=["i have a date", "i’m busy", "i have company"], years=["six", "seven", "four", "three"],
           who=["brother", "aunt", "best friend", "cousin"], dur=["the whole weekend", "three whole days", "two full days"],
           day=["friday", "saturday", "sunday", "tuesday"], outfit=["her robe", "fuzzy socks", "her old sweater"],
           drink=["mug of cocoa", "cup of chamomile", "mug of tea"],
           obj=["a pocket watch", "a teapot", "a magnifying glass", "an old lantern", "a music box", "a brass key"])
TPL = ("my mom texted me “please don’t call after 9, {plans}.” she’s been single for {years} years so obviously i called my "
       "{who}. we spent {dur} trying to figure out who she was dating. i went over on {day} and caught her in {outfit} with a "
       "{drink}, looking for {obj} in june’s journey. she looked up and said “you could’ve called before 9.”")


def new_texts(n: int = 20) -> list[str]:
    rng, out, keys = random.Random(2658), [], list(ALT)
    while len(out) < n:
        k = rng.choice((2, 3, 3, 4))
        v = dict(BASE)
        for key in rng.sample(keys, k):
            v[key] = rng.choice(ALT[key])
        t = TPL.format(**v)
        if t not in out and t not in P.T:
            out.append(t)
    return out


T = P.T + new_texts()
assert all("june’s journey" in t and t.endswith("“you could’ve called before 9.”") for t in T)

J.ID, J.COUNTS = ID, COUNTS
J.WORK = ROOT / "output" / "_work" / ID
B.T, B.COUNTS = T, COUNTS
B.LAY = J.WORK / "layers"
B.layout.cache_clear()
B.wrap.cache_clear()


def folder(v: dict) -> str:
    if v["plat"] == "IG":
        return f"{ID}_junes_journey_IG_{COUNTS['IG']}"
    return f"{ID}_junes_journey_{CHUNK}_p{v['n'] // CHUNK + 1}"


def out_path(v: dict) -> Path:
    tag = "ig_" if v["plat"] == "IG" else ""
    return ROOT / "output" / folder(v) / f"{ID}_junes_journey_{tag}{v['n'] + 1:04d}_1.mp4"


# 28.12 (юзер: «го хотя бы 2500 из 5000 сначала, остальные 2500 в очередь на потом»): --parts 1,2,3,9,10,IG — собирать только эти папки
PARTS: set[str] | None = None
if "--parts" in sys.argv:
    _i = sys.argv.index("--parts")
    PARTS = set(sys.argv[_i + 1].split(","))
    del sys.argv[_i:_i + 2]


def part(v: dict) -> str:
    return "IG" if v["plat"] == "IG" else str(v["n"] // CHUNK + 1)


def plan() -> list[dict]:
    rows = B.plan(seed=2658)
    for v in rows:
        v["game"]["push"] = False
        v["mirror"] = v["mirror"] or (v["n"] % 7 == 3)
    if PARTS:
        rows = [v for v in rows if part(v) in PARTS]
    return rows


J.plan, J.out_path = plan, out_path

if __name__ == "__main__":
    if len(sys.argv) == 1:
        from collections import Counter
        rows = plan()
        print("роликов", len(rows), "· текстов", len(T), "· сцены", sorted(Counter(v["scene"] for v in rows).items()))
        print("папки", sorted(Counter(folder(v) for v in rows).items()))
        for t in T[10:13]:
            print("—", t)
        raise SystemExit(0)
    raise SystemExit(J.main())
