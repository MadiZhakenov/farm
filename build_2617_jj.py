#!/usr/bin/env python3
"""POST-2617 June's Journey · «супер залетела айди» — повтор всей идеи, тексты чуть видоизменены: 500 YT + 10 IG × 7 с.

Залетел наш ролик 2557 YT №417 (YouTube -xvdKfaRyHM, «who else checks the edges first?»; копия — downloads/2617/ref):
история «мама: не звони после 9» (текст 2 из build_2557_jj), сцена C — Kristie под серым пледом → телефон с игрой на столе
с книгами и чаем → снова она; белый текст с чёрной обводкой сверху, по фразе в абзац; 7 с.
Повтор: та же история в 10 вариантах (первый — дословно залетевший, остальные — 2–4 изменённых слова, концовка та же),
тот же формат и набор сцен 2557 (C чаще), те же треки без Content ID.

  python build_2617_jj.py --test             → output/_work/2617/test (6 роликов) + лист
  python build_2617_jj.py --batch --jobs 7   → output/2617_junes_journey_{YT_500,IG_10} (ноутбук: --reverse)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2557_jj as J  # noqa: E402  (формат 2557 поверх 2520/2453)

B = J.B
ID = "2617"
COUNTS = {"YT": 500, "IG": 10}
T = [
    # 0 — дословно залетевший (2557 YT 417)
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for five years so obviously i called my "
    "sister. we spent two whole days trying to figure out who she was dating. i went over on thursday and caught her in "
    "pajamas with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called "
    "before 9.”",
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for six years so obviously i called my "
    "sister. we spent two whole days trying to figure out who she was dating. i went over on friday and caught her in "
    "pajamas with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called "
    "before 9.”",
    "my mom texted me “don’t call after 9 tonight, i have plans.” she’s been single for five years so obviously i called my "
    "brother. we spent the whole weekend trying to figure out who she was dating. i went over on sunday and caught her in "
    "her robe with a mug of tea, looking for a pocket watch in june’s journey. she looked up and said “you could’ve called "
    "before 9.”",
    "my mom texted me “please don’t call after 9, i’m busy.” she’s been single for seven years so obviously i called my "
    "sister. we spent two whole days guessing who she was seeing. i stopped by on thursday and found her in pajamas with a "
    "cup of tea, hunting for a candlestick in june’s journey. she didn’t even look up. “you could’ve called before 9.”",
    "my mom texted me “please don’t call after 9, i have plans.” she hasn’t dated in five years so obviously i called my "
    "sister. we spent two whole days trying to figure out who he was. i went over on thursday and caught her in fuzzy socks "
    "with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called before 9.”",
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for five years so obviously i called my "
    "aunt. we spent two whole days trying to figure out who she was dating. i went over on thursday and caught her in "
    "pajamas with a cup of cocoa, looking for a teapot in june’s journey. she looked up and said “you could’ve called "
    "before 9.”",
    "my mom texted me “no calls after 9, i have plans.” she’s been single for five years so obviously i called my sister. "
    "we spent two whole days trying to figure out who the lucky guy was. i went over on thursday and caught her in pajamas "
    "with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called before 9.”",
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for five years so obviously i called my "
    "best friend. we spent two whole days trying to figure out who she was dating. i went over on wednesday and caught her "
    "in pajamas with a cup of tea, looking for a magnifying glass in june’s journey. she looked up and said “you could’ve "
    "called before 9.”",
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for five years so obviously i called my "
    "sister. we spent two whole days checking every man she follows. i went over on thursday and caught her in pajamas "
    "with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called before 9.”",
    "my mom texted me “please don’t call after 9, i have a date.” she’s been single for five years so obviously i called my "
    "sister. we spent two whole days trying to figure out who he was. i went over on thursday and caught her in pajamas "
    "with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called before 9.”",
]

J.ID, J.COUNTS = ID, COUNTS
J.WORK = ROOT / "output" / "_work" / ID
J.FOLDER = {p: f"{ID}_junes_journey_{p}_{c}" for p, c in COUNTS.items()}
B.T, B.COUNTS = T, COUNTS
B.LAY = J.WORK / "layers"
B.SCENE_W = {**B.SCENE_W, "C": 3.0}                    # сцена залетевшего ролика — чаще
B.layout.cache_clear()
B.wrap.cache_clear()


def plan() -> list[dict]:
    rows = B.plan(seed=2617)
    for v in rows:
        v["game"]["push"] = False
        v["mirror"] = v["mirror"] or (v["n"] % 7 == 3)
    return rows


J.plan = plan

if __name__ == "__main__":
    raise SystemExit(J.main())
