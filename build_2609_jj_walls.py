"""2609 June's Journey · текстволлы «повторяем топовые креативы и тексты, но везде должна быть игра», 500 TT + 500 YT + 20 IG.

ТЗ (Google Doc 25.12): 3 рилса-рефа (селфи-лицо + длинный текст по центру, 9,5 с, без игры) + «ещё два текстволла»;
тексты можно чуть видоизменять. Каждый текст — 4 варианта (первый — дословно), всего 16.
Формат — одобренный 2520 (она → её телефон с June's Journey → она), длительность как у рефов — 9,5 с.
Новая сцена J — селфи-лицо Arwen (как в рефах), текст по лицу, игра в телефоне в середине.
  python build_2609_jj_walls.py --test             → output/_work/2609/test (6 роликов) + лист
  python build_2609_jj_walls.py --batch --jobs 7   → output/2609_junes_journey_{TT_500,YT_500,IG_20} (ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2520_jj_walls as X  # noqa: E402  (настраивает build_2453_jj_granny: Kristie + Arwen, 9 треков, зерно)

B = X.B
ID = "2609"
WORK = ROOT / "output" / "_work" / ID
COUNTS = {"TT": 500, "YT": 500, "IG": 20}            # ТЗ: 500 + 500 + 20
FOLDER = {p: f"{ID}_junes_journey_{p}_{c}" for p, c in COUNTS.items()}   # одна папка на площадку

T = [
    # ── реф 1 (Dgc1OJ1NK-z / DgafVALtn7s) — дословно + 3 варианта ──
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for six years so obviously i called "
    "my sister. we spent two days trying to figure out who she was seeing. i went over on thursday and caught her in "
    "pajamas with a cup of tea, looking for a candlestick in june’s journey. she looked up and said “you could’ve called "
    "before 9.”",
    "my mom texted me “don’t call after 8 tonight, i have plans.” she hasn’t been on a date in years so obviously i called "
    "my brother. we spent the whole weekend guessing who it could be. i stopped by on sunday and found her under a "
    "blanket with hot cocoa, looking for a pocket watch in june’s journey. she looked up and said “you could’ve called "
    "before 8.”",
    "my mom texted the family group chat “no calls after 9, i have plans.” she’s been single since i was in high school "
    "so my sister and i lost it. two days of theories. i went over on friday and caught her in her robe with a cup of "
    "tea, looking for a candlestick in june’s journey. she looked up and said “i did say after 9.”",
    "my mom texted me “please don’t call after 9, i have plans.” she’s been single for six years so obviously i called "
    "my aunt. we spent two days trying to figure out who he was. i went over on thursday and caught her in fuzzy socks "
    "with a cup of tea, looking for a magnifying glass in june’s journey. she looked up and said “you could’ve called "
    "before 9.”",
    # ── реф 2 (Dgdi7TtRpIs) — дословно + 3 варианта ──
    "my grandma came over to drop off a casserole and said she could only stay five minutes. an hour later we’re both "
    "leaning over my phone looking for a pair of scissors in june’s journey. i finally spot them and she goes “i saw "
    "those ages ago. you were having such a nice time looking.” anyway she left without her casserole dish so i think "
    "we’re doing this again next week.",
    "my grandma stopped by to drop off cookies and said she couldn’t stay long. two hours later we’re both squinting at "
    "my phone looking for a teapot in june’s journey. i finally spot it and she goes “i saw that ages ago. you looked so "
    "happy searching.” anyway she left her cookie tin on my counter so i think we’re doing this again on sunday.",
    "my grandma came over to return my umbrella and said she’d only stay for one cup of tea. an hour later we’re both "
    "leaning over my phone looking for a pair of scissors in june’s journey. i finally spot them and she goes “i found "
    "those ages ago. i just liked watching you look.” anyway she forgot her reading glasses so i think we’re doing this "
    "again tomorrow.",
    "my grandma dropped off a pie and said she could only stay five minutes because her show was on. an hour later we’re "
    "both leaning over my phone looking for a pocket watch in june’s journey. i finally spot it and she goes “i saw that "
    "ages ago. you were having such a nice time looking.” anyway she left without her pie dish so i think we’re doing "
    "this again next week.",
    # ── ТЗ «ещё два текстволла», 1 — дословно + 3 варианта ──
    "i told my family i was working christmas eve. i was actually on my couch in pajamas. then my mom texted “can you "
    "give grandma a ride home after your shift? she’s working too.” my grandma retired in 2009. ten minutes later she "
    "showed up at my door with two slices of pie, opened June’s Journey on my couch and said “if anybody calls, we’re in "
    "a meeting.” at eight my mom sent a photo of her takeout. “next year can you two just tell me you don’t feel like "
    "doing dinner? i don’t either.” would you come clean or put next year’s meeting on the calendar?",
    "i told my family i had to work christmas eve. i was actually on my couch in pajamas. then my mom texted “can you "
    "drive grandma home after your shift? she’s working late too.” my grandma retired in 2009. twenty minutes later she "
    "was at my door with two slices of pie, opened June’s Journey on my couch and said “if anyone asks, we’re in a "
    "meeting.” at eight my mom sent a photo of her takeout. “next year can you two just say you don’t want to do "
    "dinner? i don’t either.” would you come clean or book next year’s meeting?",
    "i told my family i was working christmas eve. i was actually on my couch in my reindeer pajamas. then my mom texted "
    "“can you give grandma a ride home after your shift? she’s working too.” my grandma retired in 2009. half an hour "
    "later she showed up with hot cocoa and cookies, opened June’s Journey on my couch and said “if anybody calls, "
    "we’re in a meeting.” at eight my mom sent a photo of her takeout. “next year can you two just tell me you don’t "
    "feel like doing dinner? i don’t either.” would you come clean or put next year’s meeting on the calendar?",
    "i told my family i was working christmas eve. i was actually on my couch in pajamas. then my mom texted “can you "
    "give grandma a ride home after your shift? she’s working too.” my grandma retired in 2011. ten minutes later she "
    "showed up at my door with two slices of pie, opened June’s Journey on my couch and said “if anybody calls, we’re in "
    "a meeting.” at eight my mom sent a photo of her pizza. “next year can you two just tell me you don’t feel like "
    "cooking? i don’t either.” would you come clean or put next year’s meeting on the calendar?",
    # ── ТЗ «ещё два текстволла», 2 — дословно + 3 варианта ──
    "i took credit for a store-bought pie and now my aunt wants me to make it for her wedding. i was hiding in the "
    "kitchen playing June’s Journey when my grandma walked in and saw the bakery box i’d shoved behind the toaster. i "
    "begged her to keep it quiet. she looked at the label and went “you paid full price? i have their rewards card.” "
    "apparently she’s been buying the exact same pie for christmas since before i was born. my aunt calls it our family "
    "recipe. do i tell the bride or ask the bakery for a wedding discount?",
    "i said i baked the christmas pie myself and now my cousin wants it at her wedding. i was hiding in the pantry "
    "playing June’s Journey when my grandma came in and spotted the bakery box behind the flour. i begged her not to "
    "say anything. she read the label and went “you paid full price? i get ten percent off there.” apparently she’s "
    "been buying the exact same pie every christmas since the 80s. the whole family calls it grandma’s recipe. do i "
    "tell the bride or ask the bakery for a wedding discount?",
    "i took credit for a store-bought pie and now my aunt wants me to make it for her wedding. i was hiding in the "
    "kitchen playing June’s Journey when my grandma walked in and saw the bakery box i’d hidden in the oven. i begged "
    "her to keep it quiet. she looked at the label and went “you paid full price? i have their rewards card.” "
    "apparently she’s been buying the exact same pie for thanksgiving since before i was born. my aunt calls it our "
    "family recipe. do i tell the bride or ask the bakery for a wedding discount?",
    "i took credit for a store-bought cheesecake and now my aunt wants me to make it for her wedding. i was hiding in "
    "the kitchen playing June’s Journey when my grandma walked in and saw the bakery box i’d shoved behind the toaster. "
    "i begged her to keep it quiet. she looked at the label and went “you paid full price? i have their rewards card.” "
    "apparently she’s been buying the exact same cheesecake for christmas since before i was born. my aunt calls it our "
    "family recipe. do i tell the bride or ask the bakery for a wedding discount?",
]

DUR = 9.5                                            # как рефы (9,52 с)
B.T = T
B.LAY = WORK / "layers"                              # свои плашки текста (2520 ставит свою папку — не путать)
B.COUNTS = COUNTS
B.DUR, B.NF = DUR, int(DUR * B.FPS)
B.SEGS = ((3.0, 3.5, 3.0), (3.5, 3.0, 3.0))          # она → игра → она
B.AFX = f"atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=in:d=0.4,afade=t=out:st={DUR - 0.8}:d=0.8"
B.SCENE_W.pop("B", None)                             # белая рубашка: окна 2,9–5,5 с, на 9,5 с не хватает
# J — селфи-лицо Arwen, как в рефах (кардиган, веранда); в 4_33_39 склейка на 3,9 с → два окна. Стена — снизу:
# сверху стена закрывала лицо целиком, а внизу оставалась грудь (тест 25.12) → лицо открыто, текст по одежде.
# Только тексты рефов (k < 8): длинные «ещё два текстволла» в нижней рамке выходят мелкими.
B.SIDE["J"] = "bottom"
B.SCENE_W["J"] = 4.0
B.REGION["bottom"] = (860, 1536)                     # чуть ниже: лицу и телефону сверху больше места (рамка 9:16 — до 1540)
# центр лица по Haar (доля высоты): 4_33_39 0,48 (до склейки; после — мелко, 0,55 — не берём), 4_34_02 0,41, 4_34_34 0,42,
# 4_34_44 0,38. place() держит над стеной точку ±0,05 → даём точку на 0,08 ниже центра: над стеной всё лицо (±0,13).
B.GRAN += [("J", "4_33_39", 0.0, 3.7, .56), ("J", "4_34_02", 0.0, 12.7, .49), ("J", "4_34_34", 0.0, 5.5, .50),
           ("J", "4_34_44", 0.0, 4.4, .46)]
B.GAME += [("4_38_36", 0.0, 24.0, .53, .09, "J"), ("4_45_04", 9.0, 41.5, .78, .06, "J"),
           ("4_46_05", 15.25, 77.0, .68, .08, "J")]   # её руки с телефоном (те же окна, что в 2520 для H)
X.ID, X.WORK, X.COUNTS, X.FOLDER = ID, WORK, COUNTS, FOLDER
B.STYLES = ("stroke", "stroke", "shadow")              # тесты 25.12 одобрены с обоими: обводка (как 2520) ×2, тень (как рефы) ×1
B.PUSH = 0.0                                         # наезда нет → зум кадра игры до 1,35 (правило зума)
B.GZ = (1.15, 1.35)


# 25.12 юзер: «по центру текст (по высоте) и можно закрывать по высоте — это норм» → стена во всех сценах по центру
# кадра (середина ≈ 960 из 1920, внутри рамки 215–1536); лицо и телефон под текстом допустимы.
MID_CY, MID_HMAX, MID_PX = 960, 1080, 56
B.REGION["mid"] = (215, 1536)
for _sc in list(B.SIDE):
    B.SIDE[_sc] = "mid"
_layout = B.layout


def _layout_mid(k: int, side: str, width: int, style: str = "shadow") -> tuple:
    if side != "mid":
        return _layout(k, side, width, style)
    st = B.STY[style]
    y0, y1 = B.REGION["mid"]
    for px in range(MID_PX, 33, -2):
        lh, gap, pady = int(px * st["lh"]), int(px * st["gap"]), int(px * st["pady"])
        bl = [B.wrap(b, px, width) for b in B.blocks(k)]
        h = sum(len(b) * lh for b in bl) + gap * (len(bl) - 1)
        if h + 2 * pady <= MID_HMAX:
            break
    y = min(max(int(round(MID_CY - h / 2)), y0 + pady), y1 - pady - h)
    rows = []
    for b in bl:
        for ln in b:
            rows.append((y, ln))
            y += lh
        y += gap
    return px, lh, tuple(rows), (rows[0][0] - pady, rows[-1][0] + lh + pady)


B.layout = _layout_mid
_place = B.place


def _place_mid(py: float, half: float, side: str, wall: tuple, zlo: float, zhi: float, rng) -> tuple:
    """Текст по центру можно класть на лицо/телефон. Лицо (zlo = 1.0) — кроп по центру, лёгкий зум.
    Кадр игры: телефон из нижней половины уводим вниз (центр ≈ 0,84), чтобы экран игры выглядывал из-под стены."""
    if side != "mid":
        return _place(py, half, side, wall, zlo, zhi, rng)
    if zlo >= 1.1 and py >= 0.5:
        z = round(rng.uniform(max(zlo, zhi - 0.12), zhi), 3)
        yoff = min(max(int(round((py * z - 0.84) * H_)), 0), int(H_ * (z - 1))) // 2 * 2
        return z, yoff, True, round(py * z - yoff / H_, 3)
    z = round(rng.uniform(zlo, min(zhi, zlo + 0.12)), 3)
    yoff = int(H_ * (z - 1) / 2) // 2 * 2
    return z, yoff, True, round(py * z - (z - 1) / 2, 3)


H_ = B.H
B.place = _place_mid
_wall_frac = B.wall_frac


def _wf(k: int, side: str, width: int, style: str) -> tuple[float, float]:
    if side == "bottom" and k >= 8 and _PLAN_SC[0] == "J":
        return 0.0, 1.0                              # длинный текст + лицо: сцену J не брать
    return _wall_frac(k, side, width, style)


_PLAN_SC = [None]
_SIDE = B.SIDE


class _Side(dict):
    """B.plan перебирает сцены и спрашивает SIDE[сцена] — запоминаем сцену для _wf."""
    def __getitem__(self, sc):
        _PLAN_SC[0] = sc
        return dict.__getitem__(self, sc)


B.SIDE = _Side(_SIDE)
B.wall_frac = _wf


def plan() -> list[dict]:
    rows = B.plan(seed=2609)
    for v in rows:
        v["game"]["push"] = False                    # без наезда (2520: zoompan дрожит)
        v["mirror"] = v["mirror"] or (v["n"] % 7 == 3)
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_junes_journey_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def render(v: dict, dest: Path) -> None:
    B.render(v, dest)


def test() -> int:
    rows = plan()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    # 6 роликов: 4 исходных текста; сцена J (селфи-лицо как в рефах) ×3 + сцены 2520 ×3; 2 ролика — текст как в рефах
    want = [(0, "J", "stroke"), (4, "J", "shadow"), (8, None, "stroke"), (12, "J", "stroke"),
            (2, None, "stroke"), (5, None, "shadow")]
    pick, used = [], set()
    for k, sc, style in want:
        cand = [v for v in rows if v["k"] == k and (v["scene"] == "J") == (sc == "J")
                and v["g1"]["clip"] not in used and (sc == "J" or v["game"]["clip"] not in used)]
        v = dict(min(cand, key=lambda v: v["n"]), style=style)
        used |= {v["g1"]["clip"], v["game"]["clip"]}
        pick.append(v)
    jobs = [(v, out / f"{ID}_t{i + 1}_{v['scene']}_{v['style']}.mp4") for i, v in enumerate(pick)]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: render(*j), jobs))
    ins, fl = [], []
    for v, d in jobs:
        for t in (1.0, v["seg"][0] + 1.2, 8.5):
            ins += ["-ss", str(t), "-i", str(d)]
            fl.append(f"[{len(fl)}:v]scale=240:427[x{len(fl)}]")
    n = len(fl)
    lay = "|".join(f"{(i % 6) * 240}_{(i // 6) * 427}" for i in range(n))
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    ";".join(fl) + ";" + "".join(f"[x{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={lay}:fill=black",
                    "-frames:v", "1", str(WORK / "test_sheet.jpg")], check=True)
    for v, d in jobs:
        print(d.name, v["k"] + 1, v["side"], v["g1"]["clip"][-14:], "→", v["game"]["clip"][-14:], "→",
              v["g3"]["clip"][-14:], v["seg"], v["grade"], "mirror" if v["mirror"] else "")
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2609_jj_walls.py")
    t0, made = time.time(), [0]

    def one(v):
        key = f"{v['plat']}_{v['n']:03d}"
        dest = out_path(v)
        if dest.exists() or not cl.take(key):
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            render(v, dest)
        except Exception as e:  # noqa: BLE001
            cl.drop(key)
            print("ошибка", key, str(e)[-300:], flush=True)
            return
        cl.done(key)
        made[0] += 1
        if made[0] % 25 == 0:
            print(f"  {made[0]} готово здесь, {made[0] / max(1e-6, (time.time() - t0) / 60):.1f}/мин", flush=True)
        prog("2609 June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, rows[::-1] if reverse else rows))
    prog.close()
    print(f"эта машина собрала {made[0]} за {(time.time() - t0) / 60:.1f} мин", flush=True)
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--reverse", action="store_true")
    a = ap.parse_args()
    return test() if a.test else batch(a.jobs, a.reverse) if a.batch else 0


if __name__ == "__main__":
    raise SystemExit(main())
