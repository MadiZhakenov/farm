#!/usr/bin/env python3
"""POST-2557 June's Journey · текстволлы, копия 7 рилсов клиента (downloads/2557/ref): 500 YT + 20 IG × 7 с.

ТЗ: «копируем эти рилсы (текст) + немного видоизменяем пару тройку слов но меняем визуал на фоне; всегда лицо + игра».
  * 3 истории рефов (блокнот бабушки / «не звони после 9» / «не приходи после девяти») × 3 варианта с 2–3 изменёнными словами;
  * формат 2453/2520 (одобрен): она → её телефон с игрой (снято камерой) → она; белый текст с чёрной обводкой;
  * визуал не как в рефах: рефы сняты из клипов клиента (сверка отпечатков 22.12: Arwen 4_33–4_50 «у окна с книгой» = сцена H,
    Kristie A «джинсовая рубашка в бирюзовом кресле», D «серый плед», F «кепка у раковины», игра 8175) — эти сцены и кадры не
    берём; остаются Kristie B/C/E/E2/G + Arwen I (оранжевая блузка) и кадры игры, которых в рефах нет;
  * звук: 9 треков без Content ID (как 2520).
  python build_2557_jj.py --test             → output/_work/2557/test + лист
  python build_2557_jj.py --batch --jobs 7   → output/2557_junes_journey_{YT_500,IG_20} (ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2520_jj_walls as R  # noqa: E402  (настраивает 2453: Arwen, цветокоры, зерно, треки)

B = R.B
ID = "2557"
WORK = ROOT / "output" / "_work" / ID
COUNTS = {"YT": 500, "IG": 20}
FOLDER = {p: f"{ID}_junes_journey_{p}_{c}" for p, c in COUNTS.items()}

T = [
    # блокнот бабушки (рефы Dg1HXGgJi5d, DgvyjTPJrIn, DgypBfnpkyP)
    "i found a notebook on my grandma’s kitchen counter with a bunch of names crossed out and the words DO NOT TRUST written "
    "in red ink across the top. there were dates. there were circled words. there was a tiny drawing of a candlestick. i "
    "called her in a panic and she answered very calmly and said oh that’s just for june’s journey. i said grandma this "
    "looks like evidence. she said i know. i’ve been collecting it for three weeks.",
    # «не звони после 9» (DgafVALtn7s, Dgc1OJ1NK-z)
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for five years so obviously i called my "
    "sister. we spent two whole days trying to figure out who she was dating. i went over on thursday and caught her in "
    "pajamas with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called "
    "before 9.”",
    # «не приходи после девяти» (DhJufEwoE1n, DhMIfNvN-Qa)
    "my mom just texted “don’t come over after nine anymore.” i’m staring at it trying to figure out what i did wrong when "
    "the typing bubble pops up again. “come at eight. you always leave before we find the last item in june’s journey.” be "
    "honest, would you have read that as “don’t come over” too? 😭",
    "i found a notebook on my grandma’s kitchen table with a list of names crossed out and the words DO NOT TRUST written "
    "in red pen across the top. there were dates. there were circled words. there was a little drawing of a candlestick. "
    "i called her freaking out and she answered very calmly and said oh that’s just for june’s journey. i said grandma "
    "this looks like evidence. she said i know. i’ve been collecting it for two weeks.",
    "my mom texted me “don’t call after 9, i have plans.” she’s been single for six years so naturally i called my sister. "
    "we spent two days trying to figure out who she was seeing. i went over on friday and caught her in pajamas with a "
    "cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called before 9.”",
    "my mom just texted me “don’t come over after nine anymore.” i’m staring at my phone trying to figure out what i did "
    "when the typing bubble pops up again. “come at eight. you always leave before we find the last thing in june’s "
    "journey.” be honest, would you have read it as “don’t come over” too? 😭",
    "i found a notebook in my grandma’s kitchen with a bunch of names crossed out and DO NOT TRUST written in red pen "
    "across the top. there were dates. there were circled words. there was a small drawing of a candlestick. i called her "
    "in a panic and she said very calmly oh that’s just for june’s journey. i said grandma this looks like evidence. she "
    "said i know. i’ve been working on it for three weeks.",
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for six years so obviously i called my "
    "brother. we spent two days trying to figure out who she was seeing. i went over on thursday and found her in pajamas "
    "with a mug of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called before 9.”",
    "my mom just texted “don’t come by after nine anymore.” i’m staring at it trying to work out what i did when the "
    "typing bubble shows up again. “come at eight. you always leave before we find the last thing in june’s journey.” be "
    "honest, would you have read that as “don’t come over” too? 😭",
]

# ---- сцены и кадры рефов не берём (визуал другой)
DROP_SCENES = {"A", "D", "F", "H",
               "B", "G", "I"}   # «всегда лицо + игра»: B — спиной/боком, G — лицо под волосами, I — лицо вне кадра (лист 22.12)
REF_GAME = {"8175", "8164", "8355"}
B.T = T
B.LAY = WORK / "layers"
B.COUNTS = COUNTS
B.GRAN = [w for w in B.GRAN if w[0] not in DROP_SCENES]
B.GRAN = [("C", "8337", 9.0, 17.8, .62) if w[:3] == ("C", "8337", 7.0) else w for w in B.GRAN]   # 7–8,5 с волосы на лице
B.SCENE_W = {k: v for k, v in B.SCENE_W.items() if k not in DROP_SCENES}
B.GAME = [g for g in B.GAME if g[0] not in REF_GAME and g[5] not in DROP_SCENES]
B.layout.cache_clear()
B.wrap.cache_clear()


def plan() -> list[dict]:
    rows = B.plan(seed=2557)
    for v in rows:
        v["game"]["push"] = False                    # без наезда (как 2520): zoompan дрожит
        v["mirror"] = v["mirror"] or (v["n"] % 7 == 3)
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_junes_journey_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def test() -> int:
    rows = plan()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.mp4"):
        (out / "_old").mkdir(exist_ok=True)
        f.replace(out / "_old" / f.name)
    pick, seen, gseen = [], {}, set()
    for k in range(6):                                     # 6 текстов (все 3 истории × 2), сцены — вперемешку
        cand = [v for v in rows if v["k"] == k]
        v = min(cand, key=lambda v: (seen.get(v["scene"], 0), v["game"]["clip"] in gseen, v["n"]))
        seen[v["scene"]] = seen.get(v["scene"], 0) + 1
        gseen.add(v["game"]["clip"])
        pick.append(v)
    jobs = [(v, out / f"{ID}_t{i + 1}_text{v['k'] + 1}_{v['scene']}_{v['plat'].lower()}.mp4") for i, v in enumerate(pick)]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: B.render(*j), jobs))
    ins, fl = [], []
    for v, d in jobs:
        for t in (1.0, v["seg"][0] + 1.0, 6.2):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=240:427[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 6) * 240}_{(i // 6) * 427}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(WORK / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["side"], v["g1"]["clip"][6:30], "→", v["game"]["clip"][6:30], "→", v["g3"]["clip"][6:30], flush=True)
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress(f"build_{ID}_jj.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            B.render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog(f"{ID} June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.test:
        return test()
    return batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
