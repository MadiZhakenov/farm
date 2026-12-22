"""2520 June's Journey · текстволлы (16 новых текстов ТЗ дословно), 500 TT + 500 YT + 20 IG, 7 с.

Как 2453 (юзер 21.12: «как 2453 + клипы Arwen»): бабушка/мама → её телефон с игрой (снято камерой) → она же.
Текст — тот же: белый с чёрной обводкой, стена на стороне без телефона. Вставки игры (карточка, сплит, весь экран) — отклонены.
Разнообразие только фоном: + вторая креаторша клиента Arwen (сцены H диван, I оранжевая блузка, телефон на столе/пледе),
свой момент и ракурс в каждом ролике, зеркало, неподвижный зум (без наезда — zoompan дёргался), 5 цветокоров + лёгкое зерно,
разные склейки, 9 треков без Content ID.
  python build_2520_jj_walls.py --test             → output/_work/2520/test (8 роликов) + лист
  python build_2520_jj_walls.py --batch --jobs 7   → output/2520_junes_journey_{TT_500,YT_500,IG_20} (ноутбук: --reverse)
"""
from __future__ import annotations

import argparse
import functools
import json
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_2453_jj_granny as B  # noqa: E402  (стена текста, place(), проверки — как в 2453)
from core import gpu_ffmpeg as G  # noqa: E402

ID = "2520"
WORK = ROOT / "output" / "_work" / ID
SRC = B.SRC
W, H, FPS, DUR = B.W, B.H, B.FPS, B.DUR
NF = B.NF
COUNTS = {"TT": 500, "YT": 500, "IG": 20}            # POST-2520: 500 + 500 + 20
FOLDER = {p: f"{ID}_junes_journey_{p}_{c}" for p, c in COUNTS.items()}   # одна папка на площадку

T = [  # ТЗ 2520 дословно (номера убраны)
    'my mom told my sister i’d canceled on her. i hadn’t. i went over ready to ask what her problem was and found two cups of tea and june’s journey already open. she said “you looked exhausted yesterday. i figured you might want to come over without having to be good company.” i sat down. would you have been annoyed or relieved?',
    'my grandma came over to get the glasses she’d left at my place. i put them by the door and kept my coat on because i’d had the kind of day where i wanted everyone to go home so i could sit in silence. an hour later we were still on the couch playing June’s Journey. then she reached into her bag and pulled out the glasses she actually wears. i said “so whose are those by the door?” she said “mine. i left them there last week in case you sounded like you did today.” would you have called her out or asked her to stay for dinner?',
    'my mom said “don’t come over after nine anymore” and i spent the whole day wondering what i’d done. then she texted “come at eight if you can. you always have to leave halfway through our round.” she meant june’s journey. apparently my mom was trying to get MORE time with me and chose the scariest way to say it. would you have read that text the same way?',
    'my mom texted me a picture of my empty childhood drawer with “finally dealt with this.” i drove over fully prepared to ask if she’d at least kept my letters. she was in the middle of June’s Journey and told me to check under the coffee table. there was a box for every school year, including the note i’d slid under her door after our worst fight. i’d signed it “don’t tell anyone i apologized.” she’d folded it so that was the only line you could see. are you opening the note or putting it straight back?',
    'my mom wouldn’t let me take the blue suitcase to college and i was so mad i stopped speaking to her for the entire drive. years later, after a round of june’s journey, i asked why. she pulled out the suitcase and showed me what was in the front pocket. a passport application and an envelope marked “paris.” she’d been saving it for our first trip together. would you still remember being mad?',
    'my mom just admitted that every time we “lost” the tv remote growing up, she’d sit on it and help us look. i only found out because we were playing June’s Journey and she said “you’ve always been good at finding stuff. remember the remote?” i asked why she went through all that. she said “i’d ask you to sit with me and everyone was busy. i’d lose the remote and suddenly all three of you were in my room.” my brother still thinks he found it behind the couch. do i tell him?',
    'my mom took a picture of me losing at june’s journey and sent it to the FAMILY CHAT. i was about to tell her to delete it when i read what she wrote underneath. “first time we’ve spent a whole sunday together in months.” my sister replied “can i come next week?” okay. would you still make her delete it?',
    'my mom said “you can go now” while i was still holding her phone with June’s Journey open. i put my shoes on so fast she asked if i was mad. i said “you do this every sunday. i get it.” she goes “you tell me every sunday you’ve got stuff to do. i thought you were waiting for me to let you leave.” my big sunday plan was putting the laundry in. hers was folding towels. how many weeks would you two have kept doing this before somebody said something?',
    'my grandma said she was coming over for her glasses. i’d had a long day, so i left them by the door. she walked straight past them and sat down. we played june’s journey for an hour before she pulled another pair out of her bag. i asked why she’d come over. she said “you sounded tired on the phone.” would you have figured it out sooner?',
    'my sister texted “you really left mom sitting there with dinner for two?” i’d never made plans with my mom. i went over ready to ask why she’d told my sister i canceled, and found two cups of tea and June’s Journey open on the couch. mom said “you sounded exhausted. if i ask you to come over, you clean my kitchen. if i say i already made tea, sometimes you just sit down.” i sat down. would you still ask her to clear it up with your sister?',
    'my mom emptied the drawer i’d been using since i was a kid. i saw it open and went “you threw all my stuff out?” she said “go look by the couch.” there was a box with my name on it. she’d sorted everything by year so we could go through it together after june’s journey. she’d even kept the spelling test i got three out of ten on. what would you have opened first?',
    'my mom texted “don’t come over after nine anymore” at 8:57. i was already in her driveway. i drove home and spent the whole night trying to figure out what i’d said the week before. next morning she called and went “why didn’t you come in? i had June’s Journey open.” apparently she wanted me there at eight so we could actually finish a scene before i went home. be honest, would you have knocked or driven off too?',
    'my mom admitted she used to hide the remote and then HELP US LOOK FOR IT. i asked why she didn’t just tell us to turn the tv off. she said “because when you gave up looking, you came and sat with me.” she told me this while we were playing june’s journey at the same kitchen table. be honest, would you call that sneaky or sweet?',
    'my mom let me leave for college with my clothes in trash bags because she refused to let me take her blue suitcase. i was mad about it for YEARS. last sunday, after a round of June’s Journey, i finally asked her what was so special about it. she pulled out two luggage tags and an envelope marked “paris.” each year she’d put a little more in it. one of the tags had my name on it. would you tell her she still owed you an explanation for the trash bags?',
    'my mom said “you can go now” before i’d even closed june’s journey. i grabbed my keys and asked if she was okay. she said “yeah, you always say you have stuff to do after this.” i’d been saying it every week because i thought SHE wanted her evening back. we played two more rounds. how long would it have taken you two to figure that out?',
    'my mom sent the family chat a picture of me losing at June’s Journey. mouth open, hair doing whatever it wanted. i typed “delete that right now” and was about to hit send when my sister replied “can i come next sunday?” so i went back and actually read what mom wrote under the photo. “first time she’s stayed long enough for me to make a second pot of tea in months.” i deleted my message. would you still ask her to take the photo down?',
]
B.T = T
B.LAY = WORK / "layers"
B.COUNTS = COUNTS
B.STYLES = ("stroke",)                                # белый + чёрная обводка, без тени (как 2128/2186/2453)
GRAIN = ",format=yuv420p,noise=alls=3:allf=t+u"       # лёгкое зерно; noise на gbrp чернит правые 8 px (22.12) → сначала yuv
B.GRADES = {k: v + GRAIN for k, v in dict(
    B.GRADES, cool="eq=brightness=-0.06:saturation=0.95,colorbalance=rs=-0.02:bs=0.03:bm=0.02",
    soft="eq=brightness=-0.05:contrast=0.93:saturation=0.92:gamma=1.03").items()}
_NC = ROOT / "downloads" / "yt_music_fix_1119" / "noCID"
B.M.TRACKS = B.M.TRACKS[:6] + [str(_NC / f) for f in ("lofi_568156.mp3", "lofi_568164.mp3", "lofi_573883.mp3")
                               if (_NC / f).exists()]  # 9 треков без Content ID

# Arwen (клиент, downloads/1815/pool/broll_Video_Nov_17_2026,_<время>_PM.mp4): окна и центр телефона — лист
# output/_work/2520/arwen/grid.jpg (21.12). H — диван, шарф; I — оранжевая блузка. Стена сверху (телефон внизу).
B.SIDE.update({"H": "top", "I": "top"})
B.SCENE_W.update({"H": 2.5, "I": 1.2})
B.GRAN += [("H", "4_21_25", 0.0, 34.0, .70), ("H", "4_22_28", 7.75, 35.75, .71), ("H", "4_53_52", 4.75, 23.0, .66),
           ("I", "5_51_35", 0.0, 4.25, .53), ("I", "5_47_04", 0.0, 21.75, .73)]
B.GAME += [("4_38_36", 0.0, 24.0, .53, .09, "H"), ("4_45_04", 9.0, 41.5, .78, .06, "H"), ("4_46_05", 15.25, 77.0, .68, .08, "H"),
           ("4_54_32", 0.0, 11.75, .72, .12, "H"), ("4_54_56", 0.0, 31.0, .43, .12, "H"), ("4_55_41", 0.0, 38.0, .37, .12, "H"),
           ("5_47_04", 0.0, 21.75, .73, .07, "I"),
           # телефон с игрой лежит на столе / пледе / листьях — к любой сцене
           ("5_00_59", 0.0, 5.25, .63, .10, None), ("5_09_29", 0.0, 4.75, .58, .08, None), ("5_10_01", 0.0, 10.25, .58, .05, None),
           ("5_11_38", 0.0, 6.75, .65, .06, None), ("5_12_35", 0.0, 10.0, .67, .05, None), ("5_12_58", 0.0, 5.5, .70, .05, None),
           ("5_30_02", 0.0, 7.0, .75, .05, None), ("5_30_34", 0.0, 9.25, .56, .05, None),
           ("5_33_09", 0.0, 12.75, .74, .05, None), ("5_09_11", 0.0, 12.75, .72, .04, None)]
_kristie_clip = B.clip


def clip(n: str) -> Path:
    return SRC / f"broll_Video_Nov_17_2026,_{n}_PM.mp4" if "_" in n else _kristie_clip(n)


B.clip = clip


def plan() -> list[dict]:
    rows = B.plan(seed=2520)
    for v in rows:
        v["game"]["push"] = False                    # без наезда: zoompan двигает кадр целыми пикселями — дрожь
        v["mirror"] = v["mirror"] or (v["n"] % 7 == 3)  # зеркало чаще (~40 %)
    return rows


def out_path(v: dict) -> Path:
    return ROOT / "output" / FOLDER[v["plat"]] / f"{ID}_junes_journey_{v['plat'].lower()}_{v['n'] + 1:03d}_1.mp4"


def render(v: dict, dest: Path) -> None:
    B.render(v, dest)


def test() -> int:
    rows = plan()
    out = WORK / "test"
    out.mkdir(parents=True, exist_ok=True)
    pick, seen, gseen = [], {}, set()
    for k in range(8):                                     # 8 разных текстов; сцены (в т.ч. Arwen H/I) — вперемешку
        cand = [v for v in rows if v["k"] == k * 2 + (k % 2)]
        want_arwen = k in (1, 4, 6)
        v = min(cand, key=lambda v: ((v["scene"] in "HI") != want_arwen, seen.get(v["scene"], 0),
                                     v["game"]["clip"] in gseen, v["n"]))
        seen[v["scene"]] = seen.get(v["scene"], 0) + 1
        gseen.add(v["game"]["clip"])
        pick.append(v)
    jobs = [(v, out / f"{ID}_t{i + 1}_{v['scene']}_{v['grade']}.mp4") for i, v in enumerate(pick)]
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda j: render(*j), jobs))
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
        print(d.name, v["k"] + 1, v["side"], v["g1"]["clip"][6:30], "→", v["game"]["clip"][6:30], "→", v["g3"]["clip"][6:30])
    return 0


def batch(jobs: int, reverse: bool) -> int:
    from core.farm_node import Claims, Progress
    rows = plan()
    cl = Claims(WORK / "claims")
    prog = Progress("build_2520_jj_walls.py")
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
        prog("2520 June's Journey: сборка", len(list(cl.d.glob("*.done"))), len(rows))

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
